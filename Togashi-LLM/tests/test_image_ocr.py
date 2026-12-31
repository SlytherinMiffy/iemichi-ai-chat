import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from image_ocr import extract_images, make_records
from pipeline import validate_answer
from sarashina import RagError


class ImageOcrTests(unittest.TestCase):
    def test_ocr_records_are_unreviewed_and_not_assigned_book_pages(self):
        rows = make_records("図書館の動作確認用の本文です。", "テスト資料", "001.jpg", 1, "abc")
        self.assertFalse(rows[0]["reviewed"])
        self.assertEqual(rows[0]["kind"], "要確認")
        self.assertIsNone(rows[0]["printed_page"])
        self.assertIsNone(rows[0]["pdf_page"])
        self.assertEqual(rows[0]["source_image"], "001.jpg")

    def test_image_identity_does_not_depend_on_subset_order(self):
        first = make_records("テストの本文です。", "書名", "001.jpg", 1, "abc")
        second = make_records("テストの本文です。", "書名", "001.jpg", 10, "abc")
        self.assertEqual(first[0]["id"], second[0]["id"])

    def test_empty_ocr_does_not_create_fake_text(self):
        self.assertEqual(make_records("", "書名", "001.jpg", 1, "abc"), [])

    def test_image_source_remains_in_answer_metadata(self):
        row = make_records("図書館の動作確認用の本文です。", "テスト資料", "001.jpg", 1, "abc")[0]
        raw = json.dumps({"status": "answered", "answer": "テスト用です。", "source_ids": [row["id"]],
                          "evidence": [{"id": row["id"], "quote": row["text"]}]})
        output = validate_answer(raw, [row])
        self.assertEqual(output["sources"][0]["image"], "001.jpg")
        self.assertIn("本文ページ未確認", output["sources"][0]["page"])

    def test_extraction_is_a_draft_and_keeps_raw_ocr(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "input"
            folder.mkdir()
            (folder / "001.jpg").write_bytes(b"mock-image")
            raw = {"text": "図書館のテスト用本文です。", "lines": [{"text": "図書館のテスト用本文です。"}]}
            with patch("image_ocr.ROOT", root), patch("image_ocr.recognize_image", AsyncMock(return_value=raw)):
                data, review, count = asyncio.run(extract_images(folder, "テスト資料", report=lambda _: None))
                self.assertEqual(count, 1)
                row = json.loads(data.read_text(encoding="utf-8").strip())
                self.assertFalse(row["reviewed"])
                self.assertEqual(row["raw_text"], raw["text"])
                self.assertIn("001.jpg", review.read_text(encoding="utf-8"))
                self.assertFalse((root / "data" / "approved").exists())
                with self.assertRaises(RagError):
                    asyncio.run(extract_images(folder, "テスト資料", report=lambda _: None))


if __name__ == "__main__":
    unittest.main()
