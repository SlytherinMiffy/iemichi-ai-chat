import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from legacy_checks import disable_new_checks
from interactive import display_answer, run_chat
from knowledge_store import sync_index
from main import main
from sarashina import RagError, Sarashina


def row():
    return {"id": "web-one", "title": "家通と家国", "text": "家通は、家国の孫にあたる。",
            "kind": "人物紹介", "source_title": "確認用のWeb資料", "source_url": "https://example.org/history",
            "origin": "web"}


class InteractiveTests(unittest.TestCase):
    def setUp(self):
        disable_new_checks(self)
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "knowledge.sqlite3"
        sync_index([row()], self.db)

    def tearDown(self):
        self.temp.cleanup()

    def test_key_read_once_and_two_questions_reach_existing_pipeline(self):
        questions = iter(["家国と家通の関係は？", "家通は家国の孫？", "終了"])
        messages = []
        def completion(model, actual, **kwargs):
            messages.append(json.loads(actual[1]["content"]))
            return json.dumps({"status": "answered", "answer": "家通は家国の孫だよ。",
                               "source_ids": ["web-one"], "evidence": [{"id": "web-one", "quote": row()["text"]}]})
        client = SimpleNamespace(guard=lambda _: True, completion=completion)
        factory = Mock(return_value=client)
        output = []
        with patch("interactive.read_api_key", return_value="test-secret-not-a-real-key") as read_key:
            result = run_chat(input_fn=lambda _: next(questions), write=output.append,
                              database=self.db, client_factory=factory)
        self.assertEqual(result, 0)
        read_key.assert_called_once_with()
        factory.assert_called_once_with(api_key="test-secret-not-a-real-key")
        self.assertEqual(len(messages), 4)
        self.assertEqual(messages[0]["question"], "家国と家通の関係は？")
        self.assertTrue(all(m["documents"][0]["source_url"] == row()["source_url"] for m in messages))
        self.assertEqual(sum("僕は家国の孫だよ。" in line for line in output), 2)
        self.assertIn(row()["source_url"], output)
        self.assertNotIn("test-secret", "\n".join(output))

    def test_configured_key_goes_directly_to_question_prompt(self):
        factory = Mock(return_value=object())
        prompts = []
        def input_question(prompt):
            prompts.append(prompt)
            return "exit"
        with patch("interactive.read_api_key", return_value="environment-test-key"):
            result = run_chat(input_fn=input_question, write=lambda _: None,
                              database=self.db, client_factory=factory)
        self.assertEqual(result, 0)
        factory.assert_called_once_with(api_key="environment-test-key")
        self.assertEqual(prompts, ["あなた："])

    def test_empty_and_long_input_do_not_call_api_and_error_can_be_followed_by_next_question(self):
        questions = iter([" ", "あ" * 301, "家通", "家国", "quit"])
        output = []
        client = SimpleNamespace()
        with patch("interactive.answer_question", side_effect=[RagError("接続失敗のテスト"), {"status": "insufficient", "answer": "資料では分かりません。", "sources": []}]) as request:
            result = run_chat(client, input_fn=lambda _: next(questions), write=output.append, database=self.db)
        self.assertEqual(result, 0)
        self.assertEqual(request.call_count, 2)
        self.assertTrue(all(call.kwargs["web_only"] is False for call in request.call_args_list))
        self.assertIn("案内：接続失敗のテスト", output)
        self.assertTrue(any("資料では分かりません" in line for line in output))

    def test_blank_key_does_not_start_api_client(self):
        factory = Mock()
        output = []
        input_question = Mock()
        with patch("interactive.read_api_key", return_value=""):
            result = run_chat(input_fn=input_question, write=output.append,
                              database=self.db, client_factory=factory)
        self.assertEqual(result, 2)
        factory.assert_not_called()
        input_question.assert_not_called()
        self.assertTrue(any("env.local" in text for text in output))

    def test_general_question_works_without_database(self):
        questions = iter(["こんにちは", "終了"])
        output = []
        client = SimpleNamespace(guard=lambda _: True, completion=lambda *a, **kw:
                                 json.dumps({"mode": "general", "answer": "こんにちは！"}))
        result = run_chat(client, input_fn=lambda _: next(questions), write=output.append,
                          database=self.root / "missing.sqlite3")
        self.assertEqual(result, 0)
        self.assertTrue(any("家通：こんにちは！" in line for line in output))
        self.assertIn("回答方法：Sarashinaの一般知識（資料の参照なし）", output)

    def test_ctrl_c_and_eof_exit_without_traceback(self):
        for exception in (KeyboardInterrupt(), EOFError()):
            with self.subTest(exception=type(exception).__name__):
                output = []
                result = run_chat(object(), input_fn=Mock(side_effect=exception), write=output.append, database=self.db)
                self.assertEqual(result, 0)
                self.assertEqual(output[-1], "終了しました。")

    def test_bad_configuration_exits_before_question_or_api(self):
        factory = Mock()
        input_question = Mock()
        with patch("interactive.read_api_key", side_effect=RagError("env.localの書式を確認してください。")):
            result = run_chat(input_fn=input_question, write=lambda _: None, database=self.db, client_factory=factory)
        self.assertEqual(result, 2)
        factory.assert_not_called()
        input_question.assert_not_called()

    def test_direct_key_does_not_depend_on_or_modify_environment(self):
        with patch.dict(os.environ, {"SARASHINA_API_KEY": "existing-env"}):
            client = Sarashina(api_key=" pasted-key ")
            self.assertEqual(client.key, "pasted-key")
            self.assertEqual(os.environ["SARASHINA_API_KEY"], "existing-env")

    def test_default_main_starts_chat_and_explicit_chat_starts_chat(self):
        for arguments in (["main.py"], ["main.py", "chat"]):
            with self.subTest(arguments=arguments), patch.object(sys, "argv", arguments), patch("interactive.run_chat", return_value=0) as chat:
                self.assertEqual(main(), 0)
                chat.assert_called_once_with()

    def test_display_is_readable_and_deduplicates_citations(self):
        source = {"title": "公式資料", "url": "https://example.org/history", "page": ""}
        output = []
        display_answer({"status": "answered", "answer": "回答本文", "sources": [source, source]}, output.append)
        self.assertEqual(output.count(source["url"]), 1)
        self.assertTrue(any("家通：回答本文" in line for line in output))
        self.assertFalse(any("source_ids" in line for line in output))

    def test_book_excerpt_reaches_chat_but_unreviewed_ocr_does_not(self):
        reviewed = {"id": "book-reviewed", "title": "家通と家国の関係", "text": "家通は家国の孫と書かれています。",
                    "kind": "人物紹介", "source_title": "確認した書籍", "origin": "book", "reviewed": True,
                    "source_image": "page3.jpg", "source_image_path": "C:/books/page3.jpg", "printed_page": 3}
        raw = {**reviewed, "id": "book-unreviewed", "kind": "要確認", "reviewed": False,
               "ingestion_status": "ocr_unreviewed", "source_archive": "manifest.json", "image_hash": "hash",
               "ocr_raw_file": "page3.txt"}
        sync_index([reviewed, raw], self.db, allow_unreviewed=True)
        seen = []
        def completion(model, messages, **kwargs):
            documents = json.loads(messages[1]["content"])["documents"]
            seen.extend(documents)
            return json.dumps({"status": "answered", "answer": "この本では、家通は家国の孫と説明されています。",
                               "source_ids": ["book-reviewed"],
                               "evidence": [{"id": "book-reviewed", "quote": reviewed["text"]}]})
        client = SimpleNamespace(guard=lambda _: True, completion=completion)
        inputs = iter(["家通と家国の関係は？", "終了"])
        output = []
        self.assertEqual(run_chat(client, input_fn=lambda _: next(inputs), write=output.append,
                                  database=self.db, allow_unreviewed=False), 0)
        self.assertEqual([r["id"] for r in seen], ["book-reviewed", "book-reviewed"])
        self.assertEqual(seen[0]["printed_page"], 3)
        self.assertIn("出典：確認した書籍／本文 3ページ", output)
        self.assertIn("原画像：C:/books/page3.jpg", output)

    def test_default_chat_uses_ocr_without_changing_review_state(self):
        raw = {"id": "raw-history", "title": "富樫氏の資料", "text": "富樫氏の館から土器が見つかったという記載。",
               "kind": "要確認", "source_title": "試験用の書籍", "origin": "book", "reviewed": False,
               "ingestion_status": "ocr_unreviewed", "source_archive": "manifest.json", "image_hash": "hash",
               "source_image": "page8.jpg", "source_image_path": "C:/books/page8.jpg", "ocr_raw_file": "page8.txt",
               "temporary_sequence": 8}
        sync_index([raw], self.db, allow_unreviewed=True)
        seen = []
        def completion(model, messages, **kwargs):
            docs = json.loads(messages[1]["content"])["documents"]
            seen.extend(docs)
            return json.dumps({"status": "answered", "answer": "資料には土器の記載があります。",
                               "source_ids": [raw["id"]], "evidence": [{"id": raw["id"], "quote": raw["text"]}]})
        client = SimpleNamespace(guard=lambda _: True, completion=completion)
        inputs = iter(["富樫氏の館から何が見つかりましたか？", "終了"])
        output = []
        run_chat(client, input_fn=lambda _: next(inputs), write=output.append, database=self.db)
        self.assertEqual(seen[0]["id"], "raw-history")
        self.assertIs(seen[0]["reviewed"], False)
        self.assertIn("資料の状態：OCR本文未確認", output)
        self.assertIn("出典：試験用の書籍／画像 8（本文ページ未確認）", output)
        self.assertTrue(any(line.startswith("根拠：") for line in output))
        from knowledge_store import find
        self.assertIs(find("富樫", path=self.db)[0]["record"]["reviewed"], False)


if __name__ == "__main__":
    unittest.main()
