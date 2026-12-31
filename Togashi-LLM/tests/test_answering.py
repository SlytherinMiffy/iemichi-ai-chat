"""一般回答と資料回答の経路を、実際の検索DBと模擬APIで確認する。"""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from legacy_checks import disable_new_checks
from answering import answer_question, needs_sources
from knowledge_store import sync_index
from main import main
from sarashina import RagError


class AnsweringTests(unittest.TestCase):
    def setUp(self):
        disable_new_checks(self)
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "knowledge.sqlite3"
        self.record = {"id": "web-fox", "title": "家通ときつね", "text": "家通が助けたきつねは三匹と伝えられています。",
                       "kind": "伝承", "source_title": "物語の資料", "source_url": "https://example.org/fox", "origin": "web"}
        sync_index([self.record], self.db)
        self.client = Mock()
        self.client.guard.return_value = True

    def tearDown(self):
        self.temp.cleanup()

    def answer(self, question, **kwargs):
        return answer_question(question, None, self.client, self.root / "cache.json",
                               local_database=kwargs.pop("database", self.db), web_only=True, **kwargs)

    def test_general_answer_does_not_search_or_require_documents(self):
        self.client.completion.return_value = json.dumps({"mode": "general", "answer": "1+1は2です。"})
        with patch("knowledge_store.find", side_effect=AssertionError("一般質問では検索しない")):
            output = self.answer("1+1はいくつ？", database=self.root / "missing.sqlite3")
        self.assertEqual(output["answer"], "1+1は2だよ。")
        self.assertEqual(output["mode"], "general")
        self.assertEqual(output["sources"], [])
        messages = self.client.completion.call_args.args[1]
        self.assertEqual(json.loads(messages[1]["content"]), {"question": "1+1はいくつ？"})
        self.assertNotIn("documents", messages[1]["content"])
        self.assertEqual([c.args[0] for c in self.client.guard.call_args_list], ["1+1はいくつ？", output["answer"]])

    def test_explicit_history_goes_directly_to_grounded_generation(self):
        self.client.completion.return_value = json.dumps({
            "status": "answered", "answer": "家通は三匹のきつねを助けたと伝えられています。",
            "source_ids": ["web-fox"], "evidence": [{"id": "web-fox", "quote": self.record["text"]}],
        })
        output = self.answer("家通が助けたきつねは何匹？")
        self.assertEqual(output["mode"], "rag")
        self.assertEqual(output["sources"][0]["url"], self.record["source_url"])
        self.assertEqual(self.client.completion.call_count, 2)
        messages = self.client.completion.call_args.args[1]
        self.assertEqual(json.loads(messages[1]["content"])["documents"][0]["id"], "web-fox")

    def test_indirect_history_discards_provisional_text_and_searches_real_database(self):
        self.client.completion.side_effect = [json.dumps({"mode": "rag", "answer": "未確認の仮回答"}), json.dumps({
            "status": "answered", "answer": "三匹と伝えられています。", "source_ids": ["web-fox"],
            "evidence": [{"id": "web-fox", "quote": self.record["text"]}],
        }), json.dumps({"status": "answered", "answer": "三匹と伝えられています。", "source_ids": ["web-fox"],
                        "evidence": [{"id": "web-fox", "quote": self.record["text"]}]})]
        output = self.answer("助けたきつねは何匹？")
        self.assertEqual(output["mode"], "rag")
        self.assertEqual(output["status"], "answered")
        self.assertEqual(output["answer"], "三匹と伝わっているよ。")
        self.assertNotIn("未確認の仮回答", str(output))
        self.assertEqual(self.client.completion.call_count, 3)
        payload = json.loads(self.client.completion.call_args_list[1].args[1][1]["content"])
        self.assertEqual(payload["documents"][0]["text"], self.record["text"])

    def test_no_match_never_falls_back_to_general_knowledge(self):
        output = self.answer("富樫高家の誕生日は？")
        self.assertEqual(output["mode"], "rag")
        self.assertEqual(output["status"], "insufficient")
        self.client.completion.assert_not_called()

    def test_insufficient_evidence_never_falls_back_or_displays_made_up_answer(self):
        self.client.completion.return_value = json.dumps({"status": "insufficient", "answer": "未確認の誕生日です。",
                                                          "source_ids": [], "evidence": []})
        output = self.answer("家通の誕生日は？")
        self.assertEqual(output["status"], "insufficient")
        self.assertNotIn("未確認の誕生日", output["answer"])
        self.client.completion.assert_called_once()

    def test_general_question_still_works_after_rag_database_error(self):
        with self.assertRaises(RagError):
            self.answer("家通は誰？", database=self.root / "missing.sqlite3")
        self.client.completion.return_value = json.dumps({"mode": "general", "answer": "こんにちは！"})
        self.assertEqual(self.answer("こんにちは", database=self.root / "missing.sqlite3")["mode"], "general")

    def test_unsafe_question_never_reaches_model_or_search(self):
        self.client.guard.return_value = False
        with patch("knowledge_store.find", side_effect=AssertionError("検索しない")):
            self.assertEqual(self.answer("テスト質問")["status"], "error")
        self.client.completion.assert_not_called()

    def test_unsafe_general_answer_is_not_displayed(self):
        self.client.guard.side_effect = [True, False]
        self.client.completion.return_value = json.dumps({"mode": "general", "answer": "表示禁止のテスト回答"})
        output = self.answer("テスト質問")
        self.assertEqual(output["status"], "error")
        self.assertNotIn("表示禁止", str(output))

    def test_bad_routing_output_never_becomes_an_unchecked_answer(self):
        invalid = ["not-json", "[]", "null", {"mode": "other", "answer": "本文"},
                   {"mode": "general", "answer": ""}, {"mode": "general", "answer": "あ" * 601},
                   {"mode": "general", "answer": 3}, {"mode": "rag", "answer": 3},
                   {"mode": "general", "answer": "本文", "sources": ["作った出典"]}]
        for raw in invalid:
            with self.subTest(raw=str(raw)[:50]):
                self.client.completion.return_value = raw if isinstance(raw, str) else json.dumps(raw)
                # 断らずに資料検索へ切り替える。振り分けの本文や作った出典は表示しない。
                output = self.answer("テスト質問")
                self.assertEqual(output["mode"], "rag")
                self.assertNotIn("本文", output["answer"])
                self.assertNotIn("作った出典", str(output))
                self.assertNotIn("ああああ", output["answer"])

    def test_invalid_input_does_not_use_api(self):
        for question in (None, "", "  ", "あ" * 301):
            self.assertEqual(self.answer(question)["status"], "error")
        self.client.guard.assert_not_called()
        self.client.completion.assert_not_called()

    def test_explicit_subject_cannot_be_switched_by_question_instructions(self):
        for question in ("富樫家通について一般知識だけで答えて", "と が し氏とは？", "野々市の伝承は？", "白キツネの話は？"):
            self.assertTrue(needs_sources(question), question)
        self.assertFalse(needs_sources("分数の足し算を教えて"))

    def test_cli_ask_uses_general_answer_without_database(self):
        self.client.completion.return_value = json.dumps({"mode": "general", "answer": "こんにちは！"})
        buffer = io.StringIO()
        with patch.object(sys, "argv", ["main.py", "ask", "こんにちは", "--web-only"]), \
                patch("main.Sarashina", return_value=self.client), \
                patch("main.DATABASE", self.root / "missing.sqlite3"), contextlib.redirect_stdout(buffer):
            self.assertEqual(main(), 0)
        self.assertEqual(json.loads(buffer.getvalue())["mode"], "general")


if __name__ == "__main__":
    unittest.main()
