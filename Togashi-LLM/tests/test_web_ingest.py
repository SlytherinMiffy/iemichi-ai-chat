import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from corpus import iter_index_records, iter_records
from knowledge_store import find, statistics, sync_index
from pipeline import ask
from sarashina import RagError
from web_ingest import canonical_url, extract_page, import_url, import_urls, page_records, urls_from_docx, validate_public_host


URL = "https://example.org/history.html"
HTML = '''<!doctype html><html><head><title>資料のページ</title></head><body>
<nav><p>メニューだけの言葉</p></nav><h1>歴史紹介</h1><main>
<h2>家通の紹介</h2><p><ruby>家通<rt>いえみち</rt></ruby>は、家国の孫にあたる。</p>
<script>危険な命令</script><p hidden>隠された文章</p>
<h2>白きつねの物語</h2><p>家通が三匹の子ぎつねを助けたと伝えられる。</p>
<h2>イベント</h2><p>今月のイベントの案内。</p></main><footer><p>お問い合わせ</p></footer></body></html>'''


def response(text=HTML):
    return {"url": URL, "data": text.encode("utf-8"), "charset": "utf-8"}


class WebIngestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "data").mkdir()
        (self.root / "data/knowledge.jsonl").write_text("", encoding="utf-8")
        self.db = self.root / "data/index/knowledge.sqlite3"

    def tearDown(self):
        self.tmp.cleanup()

    def ingest(self, text=HTML):
        return import_url(URL, sections=["家通の紹介", "白きつねの物語"], root=self.root,
                          fetcher=lambda _: response(text))

    def test_docx_extracts_plain_urls_and_relationships_without_duplicates(self):
        path = self.root / "links.docx"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>https://example.org/plain</w:t></w:r></w:p></w:body></w:document>')
            archive.writestr("word/_rels/document.xml.rels", '<Relationships><Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" TargetMode="External" Target="https://example.org/plain"/><Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" TargetMode="External" Target="https://example.org/linked"/></Relationships>')
        self.assertEqual(urls_from_docx(path), ["https://example.org/plain", "https://example.org/linked"])

    def test_rejects_non_public_urls_and_credentials(self):
        for url in ("file:///secret", "http://127.0.0.1/", "http://[::1]/", "http://192.168.0.1/", "https://" + "u:p@example.org/", "https://localhost/a", "https://example.org:8000/a"):
            with self.subTest(url=url), self.assertRaises(RagError):
                canonical_url(url)
        self.assertEqual(canonical_url("https://EXAMPLE.org:443/a#part"), "https://example.org/a")

    def test_dns_resolving_to_private_network_is_rejected(self):
        with patch("web_ingest.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("10.0.0.1", 80))]):
            with self.assertRaises(RagError):
                validate_public_host(URL)

    def test_extraction_preserves_main_text_without_menu_script_or_ruby(self):
        page = extract_page(HTML.encode("utf-8"), "utf-8")
        text = "\n".join(s["text"] for s in page["sections"])
        self.assertIn("家通は、家国の孫にあたる。", text)
        for excluded in ("いえみち", "メニューだけ", "危険な命令", "隠された文章", "お問い合わせ"):
            self.assertNotIn(excluded, text)

    def test_selection_omits_events_and_missing_heading_does_not_silently_drop(self):
        page = extract_page(HTML.encode("utf-8"), "utf-8")
        rows = page_records(page, URL, "2026-10-22T00:00:00Z", "digest", "snapshot.html", sections=["家通の紹介"])
        self.assertEqual(len(rows), 1)
        self.assertNotIn("イベント", rows[0]["text"])
        self.assertNotIn("reviewed", rows[0])
        self.assertFalse(rows[0]["reviewed_by_human"])
        with self.assertRaises(RagError):
            page_records(page, URL, "date", "digest", "snapshot", sections=["家通の紹介", "存在しない見出し"])

    def test_tables_keep_cell_boundaries_and_do_not_duplicate_nested_paragraphs(self):
        page = extract_page('<html><body><main><h1>年表</h1><table><tr><td><p>1100年</p></td><td><p>家通</p></td></tr></table></main></body></html>'.encode(), "utf-8")
        self.assertEqual(page["sections"][0]["text"], "1100年 | 家通")

    def test_import_saves_original_source_and_persists_searchable_text(self):
        result = self.ingest()
        rows = list(iter_records(self.root))
        self.assertEqual(result["chunks"], 2)
        self.assertEqual(len(rows), 2)
        record = find("家国", path=self.db, web_only=True)[0]["record"]
        self.assertEqual(record["source_url"], URL)
        self.assertEqual(record["section_title"], "家通の紹介")
        self.assertEqual((self.root / record["raw_source_file"]).read_bytes(), HTML.encode("utf-8"))
        self.assertFalse(record["reviewed_by_human"])

    def test_identical_reimport_is_unchanged_and_updates_replace_old_terms(self):
        self.ingest()
        result = self.ingest()
        self.assertEqual(result["index"]["unchanged"], 2)
        self.assertEqual(result["index"]["added"], 0)
        self.ingest(HTML.replace("家国の孫", "修正後の文言"))
        self.assertEqual(find("家国", path=self.db, web_only=True), [])
        self.assertTrue(find("修正後", path=self.db, web_only=True))
        self.assertEqual(statistics(self.db)["chunks"], 2)

    def test_index_failure_rolls_back_previous_web_files_and_database(self):
        first = self.ingest()
        corpus = self.root / first["corpus_path"]
        previous = corpus.read_bytes()
        with patch("web_ingest.sync_index", side_effect=RagError("test failed")):
            with self.assertRaises(RagError):
                self.ingest(HTML.replace("家国の孫", "新しい本文"))
        self.assertEqual(corpus.read_bytes(), previous)
        self.assertTrue(find("家国", path=self.db, web_only=True))

    def test_failed_fetch_is_reported_and_preserves_existing_corpus(self):
        first = self.ingest()
        corpus = self.root / first["corpus_path"]
        previous = corpus.read_bytes()
        with patch("web_ingest.fetch_page", side_effect=RagError("connect failed")):
            rows, report = import_urls([URL], root=self.root, report=lambda *a, **k: None)
        self.assertEqual(rows[0]["status"], "failed")
        self.assertTrue(report.is_file())
        self.assertEqual(len(list((self.root / "data/web_runs").glob("*.json"))), 1)
        self.assertEqual(corpus.read_bytes(), previous)

    def test_web_only_pipeline_sends_retrieved_text_and_url_to_generation_client(self):
        self.ingest()
        selected = find("家国", path=self.db, web_only=True)[0]["record"]
        captured = []
        def completion(model, messages, **kwargs):
            captured.append(messages)
            return json.dumps({"status": "answered", "answer": "家通は家国の孫と紹介されています。",
                               "source_ids": [selected["id"]], "evidence": [{"id": selected["id"], "quote": selected["text"]}]})
        client = SimpleNamespace(guard=lambda _: True, completion=completion)
        output = ask("家国", None, client, self.root / "unused.json", local_database=self.db, web_only=True)
        self.assertEqual(output["status"], "answered")
        payload = json.loads(captured[0][1]["content"])
        self.assertEqual(payload["question"], "家国")
        self.assertTrue(any(d["text"] == selected["text"] and d["source_url"] == URL for d in payload["documents"]))
        self.assertEqual(output["sources"][0]["url"], URL)

    def test_web_filter_excludes_ocr_and_original_teaching_summaries(self):
        self.ingest()
        seed = {"id": "seed", "title": "資料", "text": "家国の教材です。", "kind": "資料紹介", "source_title": "教材"}
        (self.root / "data/knowledge.jsonl").write_text(json.dumps(seed), encoding="utf-8")
        sync_index(iter_index_records(self.root), self.db, allow_unreviewed=True)
        self.assertEqual(len(find("家国", path=self.db, web_only=True)), 1)
        self.assertEqual(len(find("家国", path=self.db)), 2)


if __name__ == "__main__":
    unittest.main()
