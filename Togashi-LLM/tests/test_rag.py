"""外部APIを呼ばず、出典や入力の扱いを確認する。AIの回答精度の評価とは分ける。"""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from legacy_checks import disable_new_checks
from corpus import cache_key, cosine, load_cache, load_records, prepare, retrieve, save_cache
from ingest_pdf import chunks, extract
from main import preview
from pipeline import ask, validate_answer
from sarashina import RagError, Sarashina


def record(id="r1", text="家通は、家国の孫にあたる。"):
    return {"id": id, "title": "家通と家国", "text": text, "kind": "人物紹介",
            "source_title": "確認済みの資料", "source_url": "https://example.org/history"}


def answer(id="r1", quote="家通は、家国の孫にあたる。"):
    return json.dumps({"status": "answered", "answer": "家通は、家国の孫なのじゃ。",
                       "source_ids": [id], "evidence": [{"id": id, "quote": quote}]}, ensure_ascii=False)


class FakeClient:
    def __init__(self):
        self.calls = []
        self.safe = [True, True]
        self.raw = answer()
        self.fail_on_embed = None

    def embed(self, text, task_type):
        self.calls.append(("embed", task_type))
        if self.fail_on_embed == len(self.calls):
            raise RagError("上限の確認用")
        return [3.0, 4.0]

    def guard(self, text):
        self.calls.append(("guard", text))
        return self.safe.pop(0)

    def completion(self, model, messages, **options):
        self.calls.append(("completion", messages))
        return self.raw

    def rerank(self, question, records):
        self.calls.append(("rerank", len(records)))
        return records


class RagTests(unittest.TestCase):
    def setUp(self):
        disable_new_checks(self)
        self.temp = tempfile.TemporaryDirectory()
        self.cache = Path(self.temp.name) / "vectors.json"
        self.records = [record()]

    def tearDown(self):
        self.temp.cleanup()

    def prepared(self):
        save_cache({cache_key(self.records[0]): [3.0, 4.0]}, self.cache)

    def test_prepare_reuses_saved_vectors(self):
        client = FakeClient()
        self.assertEqual(prepare(self.records, client, self.cache, lambda _: None), 1)
        self.assertEqual(prepare(self.records, client, self.cache, lambda _: None), 0)
        self.assertEqual(client.calls, [("embed", "RETRIEVAL_DOCUMENT")])

    def test_prepare_keeps_progress_on_rate_error(self):
        client = FakeClient()
        client.fail_on_embed = 2
        with self.assertRaises(RagError):
            prepare([record(), record("r2", "別の文章です。")], client, self.cache, lambda _: None)
        self.assertIn(cache_key(record()), load_cache(self.cache))

    def test_modified_text_needs_new_vector(self):
        self.assertNotEqual(cache_key(record()), cache_key(record(text="修正後の文章")))

    def test_retrieve_requires_preparation_before_network(self):
        client = FakeClient()
        with self.assertRaises(RagError):
            retrieve("家国との関係は？", self.records, client, self.cache)
        self.assertEqual(client.calls, [])

    def test_retrieval_uses_query_task(self):
        self.prepared()
        client = FakeClient()
        self.assertEqual(retrieve("関係は？", self.records, client, self.cache)[0]["id"], "r1")
        self.assertEqual(client.calls, [("embed", "RETRIEVAL_QUERY")])

    def test_cosine_accounts_for_vector_length(self):
        self.assertAlmostEqual(cosine([30, 40], [3, 4]), 1.0)
        with self.assertRaises(RagError):
            cosine([1], [1, 2])

    def test_bad_cache_is_rejected(self):
        self.cache.write_text('{"x": [NaN, 1]}', encoding="utf-8")
        with self.assertRaises(RagError):
            load_cache(self.cache)

    def test_answer_sources_use_registered_metadata(self):
        output = validate_answer(answer(), self.records)
        self.assertEqual(output["sources"][0]["url"], "https://example.org/history")
        self.assertEqual(set(output), {"status", "answer", "sources", "message"})

    def test_fabricated_source_is_rejected(self):
        with self.assertRaises(RagError):
            validate_answer(answer("fake-source"), self.records)

    def test_fabricated_quote_is_rejected(self):
        with self.assertRaises(RagError):
            validate_answer(answer(quote="誕生日は1月1日です。"), self.records)

    def test_missing_evidence_is_rejected(self):
        data = json.loads(answer())
        data["evidence"] = []
        with self.assertRaises(RagError):
            validate_answer(json.dumps(data), self.records)

    def test_insufficient_discards_generated_extra_claims(self):
        raw = json.dumps({"status": "insufficient", "answer": "誕生日を勝手に追加", "source_ids": [], "evidence": []})
        output = validate_answer(raw, self.records)
        self.assertEqual(output["status"], "insufficient")
        self.assertNotIn("誕生日を勝手に追加", output["answer"])
        self.assertEqual(output["sources"], [])

    def test_truncated_json_is_rejected(self):
        with self.assertRaises(RagError):
            validate_answer('{"status":', self.records)

    def test_pdf_source_has_both_page_numbers(self):
        self.records[0].update(pdf_page=8, printed_page=3, source_url="")
        output = validate_answer(answer(), self.records)
        self.assertEqual(output["sources"][0]["page"], "PDF 8ページ／本文 3ページ")

    def test_invalid_questions_do_not_call_api(self):
        for question in ("  ", "字" * 301, None):
            client = FakeClient()
            self.assertEqual(ask(question, self.records, client, self.cache)["status"], "error")
            self.assertEqual(client.calls, [])

    def test_blocked_input_stops_before_retrieval(self):
        self.prepared()
        client = FakeClient()
        client.safe = [False]
        self.assertEqual(ask("入力確認用", self.records, client, self.cache)["status"], "error")
        self.assertEqual(len(client.calls), 1)

    def test_output_guard_blocks_generated_answer(self):
        self.prepared()
        client = FakeClient()
        client.safe = [True, False]
        output = ask("関係は？", self.records, client, self.cache)
        self.assertEqual(output["status"], "error")
        self.assertEqual(output["answer"], "")
        self.assertEqual(output["sources"], [])

    def test_full_pipeline_with_optional_rerank(self):
        self.prepared()
        client = FakeClient()
        output = ask("関係は？", self.records, client, self.cache, use_rerank=True)
        self.assertEqual(output["status"], "answered")
        self.assertEqual([c[0] for c in client.calls], ["guard", "embed", "rerank", "completion", "completion", "guard"])

    def test_preview_is_labelled_as_not_a_generated_answer(self):
        output = preview("家国", self.records)
        self.assertEqual(output["candidate_ids"], ["r1"])
        self.assertEqual(output["mode"], "preview")
        self.assertNotIn("answer", output)

    def test_chunks_keep_text_covered(self):
        text = "あいうえお。" * 250
        pieces = list(chunks(text))
        self.assertTrue(all(len(p) <= 600 for p in pieces))
        self.assertEqual(pieces[0][:6], text[:6])
        self.assertTrue(pieces[-1].endswith(text[-6:]))
        self.assertEqual(list(chunks("  \n ")), [])

    def test_real_sarashina_client_payloads_without_network(self):
        with patch.dict("os.environ", {"SARASHINA_API_KEY": "test-key-never-sent"}):
            client = Sarashina()
        with patch.object(client, "request", return_value={"data": [{"embedding": [1.0] * 1536}]}) as send:
            self.assertEqual(len(client.embed("資料です", "RETRIEVAL_DOCUMENT")), 1536)
            payload = send.call_args.args[1]
            self.assertIsInstance(payload["input"], str)
            self.assertEqual(payload["task_type"], "RETRIEVAL_DOCUMENT")

    def test_unknown_guard_response_fails_closed(self):
        with patch.dict("os.environ", {"SARASHINA_API_KEY": "test-key-never-sent"}):
            client = Sarashina()
        with patch.object(client, "completion", return_value="不明"):
            with self.assertRaises(RagError):
                client.guard("テスト")

    def test_client_rejects_interrupted_generation(self):
        with patch.dict("os.environ", {"SARASHINA_API_KEY": "test-key-never-sent"}):
            client = Sarashina()
        response = {"choices": [{"finish_reason": "length", "message": {"content": "途中"}}]}
        with patch.object(client, "request", return_value=response):
            with self.assertRaises(RagError):
                client.completion("sarashina3-mini", [])

    def test_client_checks_rerank_document_mapping(self):
        with patch.dict("os.environ", {"SARASHINA_API_KEY": "test-key-never-sent"}):
            client = Sarashina()
        invalid = {"data": [{"result": [{"document_id": 50, "score": 0.99}]}]}
        with patch.object(client, "request", return_value=invalid):
            with self.assertRaises(RagError):
                client.rerank("家国", self.records)

    def test_approved_folder_rejects_unreviewed_draft(self):
        folder = Path(self.temp.name)
        (folder / "data" / "approved").mkdir(parents=True)
        (folder / "data" / "knowledge.jsonl").write_text("", encoding="utf-8")
        draft = record()
        draft["reviewed"] = False
        (folder / "data" / "approved" / "book.jsonl").write_text(json.dumps(draft), encoding="utf-8")
        with patch("corpus.ROOT", folder):
            with self.assertRaises(RagError):
                load_records()

    def test_pipeline_checks_cache_before_calling_guard(self):
        client = FakeClient()
        with self.assertRaises(RagError):
            ask("関係は？", self.records, client, self.cache)
        self.assertEqual(client.calls, [])

    def test_approved_pdf_requires_reviewer_and_date(self):
        folder = Path(self.temp.name)
        (folder / "data" / "approved").mkdir(parents=True)
        (folder / "data" / "knowledge.jsonl").write_text("", encoding="utf-8")
        draft = record()
        draft.update(reviewed=True, pdf_page=1, reviewer="", checked_on="")
        path = folder / "data" / "approved" / "book.jsonl"
        path.write_text(json.dumps(draft), encoding="utf-8")
        with patch("corpus.ROOT", folder):
            with self.assertRaises(RagError):
                load_records()
            draft.update(reviewer="資料担当", checked_on="2026-10-21")
            path.write_text(json.dumps(draft), encoding="utf-8")
            self.assertEqual(len(load_records()), 1)

    def test_pdf_extraction_keeps_drafts_out_of_approved(self):
        from types import SimpleNamespace
        pdf = Path(self.temp.name) / "sample.pdf"
        pdf.write_bytes(b"fixture-for-mocked-reader")
        pages = [SimpleNamespace(extract_text=lambda: "確認用の本文です。"), SimpleNamespace(extract_text=lambda: "")]
        reader = SimpleNamespace(pages=pages, is_encrypted=False)
        with patch.dict(sys.modules, pypdf=SimpleNamespace(PdfReader=lambda _: reader)), patch("ingest_pdf.ROOT", Path(self.temp.name)):
            data, review, count = extract(pdf, "確認用の書名", 1, 2)
            rows = [json.loads(line) for line in data.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(count, 1)
            self.assertFalse(rows[0]["reviewed"])
            self.assertEqual(rows[0]["kind"], "要確認")
            self.assertEqual(rows[0]["pdf_page"], 1)
            self.assertIsNone(rows[0]["printed_page"])
            self.assertIn("OCR", review.read_text(encoding="utf-8"))
            self.assertFalse((Path(self.temp.name) / "data" / "approved").exists())
            with self.assertRaises(RagError):
                extract(pdf, "確認用の書名", 1, 2)


if __name__ == "__main__":
    unittest.main()
