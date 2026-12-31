"""省略された人物を引き継ぎ、別の話題や複数人では決めつけないことを確認する。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from legacy_checks import disable_new_checks
from answering import answer_question
from conversation import next_subject, resolve_question
from interactive import run_chat
from knowledge_store import sync_index
from sarashina import RagError


class ConversationTests(unittest.TestCase):
    def setUp(self):
        disable_new_checks(self)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = self.root / "db.sqlite3"
        self.record = {"id": "rice", "title": "家通の記録", "text": "家通は一日に米を六升食べたという記載。",
                       "kind": "伝承", "source_title": "テスト用資料"}
        sync_index([self.record], self.db)
        self.client = Mock()
        self.client.guard.return_value = True
        self.rag = json.dumps({"status": "answered", "answer": "家通は米を六升食べたと伝えられています。",
                               "source_ids": ["rice"], "evidence": [{"id": "rice", "quote": self.record["text"]}]})

    def ask(self, question):
        return answer_question(question, None, self.client, self.root / "cache.json",
                               local_database=self.db, conversation_subject="富樫家通")

    def test_followup_reaches_search_and_generation_with_named_subject(self):
        self.client.completion.side_effect = [json.dumps({"mode": "rag", "answer": ""}), self.rag, self.rag]
        output = self.ask("食べた米の量を教えて")
        self.assertEqual(output["status"], "answered")
        self.assertEqual(output["context_subject"], "富樫家通")
        calls = self.client.completion.call_args_list
        route = json.loads(calls[0].args[1][1]["content"])
        self.assertEqual(route["conversation_subject"], "富樫家通")
        generation = json.loads(calls[1].args[1][1]["content"])
        self.assertIn("家通", generation["question"])
        self.assertIn("食べた米の量を教えて", generation["question"])
        self.assertEqual(generation["documents"][0]["id"], "rice")

    def test_empty_general_output_with_known_subject_uses_sources_not_blank_answer(self):
        self.client.completion.side_effect = [json.dumps({"mode": "general", "answer": ""}), self.rag, self.rag]
        output = self.ask("食べた米の量を教えて")
        self.assertEqual(output["mode"], "rag")
        self.assertEqual(output["status"], "answered")
        self.assertEqual(output["sources"][0]["id"], "rice")

    def test_independent_general_question_does_not_use_previous_subject_for_search(self):
        self.client.completion.return_value = json.dumps({"mode": "general", "answer": "2です。"})
        with patch("knowledge_store.find", side_effect=AssertionError("一般質問では検索しない")):
            output = self.ask("1+1はいくつ？")
        self.assertEqual(output["mode"], "general")
        self.assertEqual(output["sources"], [])
        self.assertNotIn("context_subject", output)

    def test_explicit_other_person_overrides_and_ambiguous_comparison_clears_subject(self):
        self.assertEqual(next_subject("家通について教えて", None), "富樫家通")
        self.assertEqual(next_subject("政親について教えて", "富樫家通"), "富樫政親")
        self.assertIsNone(next_subject("家通と家国の関係は？", "富樫家通"))
        self.assertIsNone(next_subject("富樫館跡を教えて", "富樫家通"))
        self.assertEqual(resolve_question("政親が亡くなった理由は？", "富樫家通"), "政親が亡くなった理由は？")

    def test_named_topic_is_preserved_after_first_answer_error(self):
        questions = iter(["家通について教えて", "食べた米の量を教えて", "終了"])
        success = {"status": "answered", "answer": "六升という記載があります。", "sources": [], "mode": "rag"}
        with patch("interactive.answer_question", side_effect=[RagError("最初の校閲が失敗"), success]) as ask:
            self.assertEqual(run_chat(object(), input_fn=lambda _: next(questions), write=lambda _: None,
                                      database=self.db), 0)
        self.assertEqual(ask.call_args_list[1].kwargs["conversation_subject"], "富樫家通")

    def test_general_answer_clears_topic_and_new_session_starts_without_memory(self):
        for questions, subjects in [(["家通について教えて", "こんにちは", "食べた米の量を教えて", "終了"],
                                     ["富樫家通", "富樫家通", None]),
                                    (["食べた米の量を教えて", "終了"], [None])]:
            inputs = iter(questions)
            def output(question, *a, **kw):
                return {"status": "answered", "answer": "試験回答", "sources": [],
                        "mode": "general" if question == "こんにちは" else "rag"}
            with patch("interactive.answer_question", side_effect=output) as ask:
                run_chat(object(), input_fn=lambda _: next(inputs), write=lambda _: None, database=self.db)
            self.assertEqual([c.kwargs["conversation_subject"] for c in ask.call_args_list], subjects)

    def test_a_question_without_any_words_to_look_up_is_asked_back(self):
        self.client.completion.return_value = json.dumps({"mode": "rag", "answer": ""})
        for question in ("あ", "教えて", "？"):
            output = answer_question(question, None, self.client, self.root / "cache.json", local_database=self.db)
            self.assertEqual(output["status"], "insufficient", question)
            self.assertIn("教えてくれたら", output["answer"], question)

    def test_long_followup_is_not_silently_truncated_or_sent_to_api(self):
        question = "長" * 300
        self.client.completion.return_value = json.dumps({"mode": "rag", "answer": ""})
        output = self.ask(question)
        self.assertEqual(output["status"], "error")
        self.assertIn("人の名前を入れて", output["message"])
        self.assertEqual(self.client.completion.call_count, 1)


if __name__ == "__main__":
    unittest.main()
