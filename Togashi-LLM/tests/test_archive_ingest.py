import asyncio
import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from archive_ingest import extract_archive, ingest_archive, normalize_ocr
from book_review import create_review
from corpus import iter_index_records, iter_records
from knowledge_store import find, statistics, sync_index
from pipeline import ask
from registration import register
from sarashina import RagError


def quiet(*args, **kwargs):
    pass


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.zip = self.root / "試験資料.zip"
        (self.root / "data").mkdir()
        (self.root / "data" / "knowledge.jsonl").write_text("", encoding="utf-8")
        self.db = self.root / "data" / "index" / "test.sqlite3"

    def tearDown(self):
        self.temp.cleanup()

    def write_zip(self, entries):
        with zipfile.ZipFile(self.zip, "w") as archive:
            for name, data in entries:
                archive.writestr(name, data)

    def ingest(self, text="富 樫 氏 の 検 索 資 料 で す。"):
        raw = {"text": text, "lines": [{"text": text}], "reviewed": False}
        with patch("archive_ingest.recognize_image", AsyncMock(return_value=raw)) as ocr:
            summary = asyncio.run(ingest_archive(self.zip, self.root, quiet))
        return summary, ocr

    def rows(self):
        return list(iter_index_records(self.root))

    def test_extract_natural_order_duplicates_and_ignored_files(self):
        self.write_zip([("資料/10.jpg", b"same"), ("資料/2.jpg", b"same"),
                        ("資料/1.jpg", b"other"), ("__MACOSX/._1.jpg", b"meta"), ("readme.txt", b"note")])
        _, manifest = extract_archive(self.zip, self.root, quiet)
        self.assertEqual([r["archive_member"] for r in manifest["images"]], ["資料/1.jpg", "資料/2.jpg", "資料/10.jpg"])
        self.assertEqual(manifest["image_count"], 3)
        self.assertEqual(manifest["unique_images"], 2)
        self.assertEqual(manifest["images"][2]["duplicate_of"], 2)
        self.assertEqual(len(manifest["skipped"]), 2)

    def test_unsafe_paths_are_rejected_without_extracting(self):
        for name in ("../out.jpg", "/tmp/out.jpg", "C:/out.jpg", "a\\..\\out.jpg"):
            with self.subTest(name=name):
                self.write_zip([(name, b"unsafe")])
                with self.assertRaises(RagError):
                    extract_archive(self.zip, self.root, quiet)
        self.assertFalse((self.root / "data" / "books").exists())

    def test_zip_symlink_is_rejected(self):
        info = zipfile.ZipInfo("link.jpg")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        with zipfile.ZipFile(self.zip, "w") as archive:
            archive.writestr(info, "target")
        with self.assertRaises(RagError):
            extract_archive(self.zip, self.root, quiet)

    def test_changed_same_name_archive_is_not_silently_replaced(self):
        self.write_zip([("1.jpg", b"one")])
        extract_archive(self.zip, self.root, quiet)
        self.write_zip([("1.jpg", b"two")])
        with self.assertRaises(RagError):
            extract_archive(self.zip, self.root, quiet)

    def test_normalization_preserves_newlines_latin_spaces_and_misreadings(self):
        self.assertEqual(normalize_ocr("富 樫 氏\n1 4 8 8 年\nNew York\n冨 樫 氏"),
                         "富樫氏\n1488年\nNew York\n冨樫氏")

    def test_all_images_processed_raw_retained_and_repeat_uses_cache(self):
        self.write_zip([("1.jpg", b"first"), ("2.jpg", b"second")])
        first, ocr = self.ingest()
        self.assertEqual(ocr.await_count, 2)
        self.assertEqual(first["ocr"]["status"], "complete")
        self.assertEqual(first["ocr"]["chunks"], 2)
        rows = self.rows()
        self.assertEqual(rows[0]["text"], "富樫氏の検索資料です。")
        self.assertFalse(rows[0]["reviewed"])
        self.assertEqual(rows[0]["source_archive"], "試験資料.zip")
        self.assertIsNone(rows[0]["printed_page"])
        raw = json.loads((self.root / rows[0]["ocr_raw_file"]).read_text(encoding="utf-8"))
        self.assertIn("富 樫 氏", raw["text"])
        second, ocr2 = self.ingest()
        self.assertEqual(ocr2.await_count, 0)
        self.assertEqual(second["ocr"]["cache_reused"], 2)
        self.assertEqual(rows, self.rows())

    def test_identical_images_are_ocred_once_with_manifest_preserved(self):
        self.write_zip([("1.jpg", b"same"), ("2.jpg", b"same")])
        manifest, ocr = self.ingest()
        self.assertEqual(ocr.await_count, 1)
        self.assertEqual(len(manifest["images"]), 2)
        self.assertEqual(len(self.rows()), 1)

    def test_empty_image_is_recorded_without_fake_text(self):
        self.write_zip([("1.jpg", b"empty")])
        manifest, _ = self.ingest("")
        self.assertEqual(manifest["ocr"]["empty_images"], [1])
        self.assertEqual(self.rows(), [])

    def test_failure_preserves_finished_corpus_and_can_resume(self):
        self.write_zip([("1.jpg", b"first"), ("2.jpg", b"second")])
        first, _ = self.ingest()
        corpus = self.root / first["ocr"]["corpus_path"]
        previous = corpus.read_bytes()
        raw_path = self.root / self.rows()[1]["ocr_raw_file"]
        raw_path.unlink()
        with patch("archive_ingest.recognize_image", AsyncMock(side_effect=OSError("OCR stopped"))):
            with self.assertRaises(RagError):
                asyncio.run(ingest_archive(self.zip, self.root, quiet))
        self.assertEqual(corpus.read_bytes(), previous)
        resumed, ocr = self.ingest()
        self.assertEqual(ocr.await_count, 1)
        self.assertEqual(resumed["ocr"]["status"], "complete")

    def test_search_includes_ocr_but_answer_pipeline_excludes_it(self):
        self.write_zip([("1.jpg", b"first")])
        self.ingest()
        sync_index(iter_index_records(self.root), self.db, allow_unreviewed=True)
        self.assertEqual(len(find("富樫氏", path=self.db)), 1)
        self.assertEqual(find("富樫氏", path=self.db, trusted_only=True), [])
        self.assertEqual(find("富樫氏", path=self.db, source="別の資料"), [])
        self.assertEqual(statistics(self.db)["ocr_unreviewed"], 1)
        # APIクライアントが空でも、未確認の本文を使って回答しない。
        output = ask("富樫氏", None, object(), self.root / "unused.json", local_database=self.db)
        self.assertEqual(output["status"], "insufficient")
        self.assertEqual(list(iter_records(self.root)), [])
        with self.assertRaises(RagError):
            sync_index(self.rows(), self.db)

    def test_rotation_is_persisted_and_uses_distinct_cache(self):
        self.write_zip([("1.jpg", b"first")])
        self.ingest()
        raw = {"text": "回転後の動作確認です。", "lines": [{"text": "回転後の動作確認です。"}]}
        with patch("archive_ingest.recognize_image", AsyncMock(return_value=raw)) as ocr:
            summary = asyncio.run(ingest_archive(self.zip, self.root, quiet, rotation=90))
        self.assertEqual(ocr.await_args.kwargs["rotation"], 90)
        self.assertEqual(summary["ocr_rotation"], 90)
        self.assertTrue(self.rows()[0]["ocr_raw_file"].endswith("-r90.json"))
        summary, ocr = self.ingest()
        self.assertEqual(ocr.await_count, 0)
        self.assertEqual(summary["ocr_rotation"], 90)
        self.assertEqual(self.rows()[0]["text"], "回転後の動作確認です。")

    def test_review_page_contains_all_images_and_escapes_ocr_as_data(self):
        self.write_zip([("1.jpg", b"first"), ("2.jpg", b"second")])
        self.ingest("本文です。</script><img src=x>")
        page = create_review(self.root).read_text(encoding="utf-8")
        data = page.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
        books = json.loads(data)
        self.assertEqual(len(books[0]["images"]), 2)
        self.assertIn("</script>", books[0]["images"][0]["text"])
        self.assertNotIn("<img", data)
        for entry in books[0]["images"]:
            self.assertTrue((self.root / "data" / "books" / entry["path"]).is_file())

    def test_per_image_rotation_survives_repeat_and_is_used_in_review(self):
        self.write_zip([("1.jpg", b"first"), ("2.jpg", b"second")])
        raw = {"text": "本文の確認です。", "lines": [{"text": "本文の確認です。"}]}
        with patch("archive_ingest.recognize_image", AsyncMock(return_value=raw)) as ocr:
            asyncio.run(ingest_archive(self.zip, self.root, quiet, rotation_overrides={2: 270}))
        self.assertEqual([call.kwargs["rotation"] for call in ocr.await_args_list], [0, 270])
        _, ocr = self.ingest()
        self.assertEqual(ocr.await_count, 0)
        self.assertEqual([row["ocr_rotation"] for row in self.rows()], [0, 270])
        page = create_review(self.root).read_text(encoding="utf-8")
        data = page.split('<script id="data" type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertEqual([e["rotation"] for e in json.loads(data)[0]["images"]], [0, 270])

    def test_verified_revision_replaces_ocr_with_same_id(self):
        self.write_zip([("1.jpg", b"first")])
        self.ingest()
        row = self.rows()[0]
        row["text"] = "富樫氏の修正後のテスト本文です。"
        draft = self.root / "reviewed-excerpt.jsonl"
        draft.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
        register(draft, "試験確認者", True, "資料紹介", root=self.root, database=self.db)
        self.assertEqual(statistics(self.db)["chunks"], 1)
        self.assertEqual(statistics(self.db)["ocr_unreviewed"], 0)
        result = find("修正後", path=self.db, trusted_only=True)[0]["record"]
        self.assertTrue(result["reviewed"])
        self.assertEqual(result["ingestion_status"], "reviewed")
        self.assertEqual(result["reviewer"], "試験確認者")


if __name__ == "__main__":
    unittest.main()
