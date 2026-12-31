import os
import shutil
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sarashina import RagError, Sarashina, read_api_key
from knowledge_store import sync_index


class LocalConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / "env.local"

    def tearDown(self):
        self.temp.cleanup()

    def test_file_overrides_environment_without_mutating_it(self):
        self.path.write_text("SARASHINA_API_KEY=file-test-key\n", encoding="utf-8")
        with patch.dict(os.environ, {"SARASHINA_API_KEY": "environment-test-key"}):
            self.assertEqual(read_api_key(self.root), "file-test-key")
            self.assertEqual(os.environ["SARASHINA_API_KEY"], "environment-test-key")

    def test_utf8_bom_quotes_and_comments(self):
        self.path.write_text('# メモ\nSARASHINA_API_KEY = "test#key" # メモ\n', encoding="utf-8-sig")
        self.assertEqual(read_api_key(self.root), "test#key")
        self.path.write_text("SARASHINA_API_KEY=test-key # メモ\n", encoding="utf-8")
        self.assertEqual(read_api_key(self.root), "test-key")

    def test_blank_and_missing_file_fall_back_to_environment(self):
        with patch.dict(os.environ, {"SARASHINA_API_KEY": "env-test-key"}):
            self.assertEqual(read_api_key(self.root), "env-test-key")
            self.path.write_text("SARASHINA_API_KEY=\n", encoding="utf-8")
            self.assertEqual(read_api_key(self.root), "env-test-key")
        with patch.dict(os.environ, {"SARASHINA_API_KEY": ""}):
            self.assertEqual(read_api_key(self.root), "")

    def test_path_is_based_on_program_location_not_terminal_folder(self):
        self.path.write_text("SARASHINA_API_KEY=local-test-key\n", encoding="utf-8")
        with patch("sarashina.__file__", str(self.root / "sarashina.py")):
            self.assertEqual(read_api_key(), "local-test-key")

    def test_malformed_value_never_appears_in_error(self):
        self.path.write_text('SARASHINA_API_KEY="secret-test-value\n', encoding="utf-8")
        with self.assertRaises(RagError) as error:
            read_api_key(self.root)
        self.assertNotIn("secret-test-value", str(error.exception))
        self.path.write_bytes(b"\xff\xfe")
        with self.assertRaises(RagError):
            read_api_key(self.root)

    def test_client_uses_configuration_and_missing_key_has_file_instructions(self):
        with patch("sarashina.read_api_key", return_value="file-test-key"):
            self.assertEqual(Sarashina().key, "file-test-key")
        with patch("sarashina.read_api_key", return_value=""):
            with self.assertRaises(RagError) as error:
                Sarashina()
        self.assertIn("env.local", str(error.exception))

    def test_terminal_start_reads_file_and_only_prompts_for_question(self):
        source = Path(__file__).resolve().parents[1]
        for program in source.glob("*.py"):
            shutil.copy2(program, self.root / program.name)
        self.path.write_text("SARASHINA_API_KEY=local-cli-test-key\n", encoding="utf-8")
        sync_index([{"id": "test", "title": "テスト", "text": "テスト用の本文です。", "kind": "資料紹介", "source_title": "テスト"}], self.root / "data/index/knowledge.sqlite3")
        environment = {**os.environ, "PYTHONPATH": str(self.root), "PYTHONIOENCODING": "utf-8", "SARASHINA_API_KEY": ""}
        code = "from unittest.mock import patch\nfrom main import main\nwith patch('sarashina.Sarashina.request', side_effect=AssertionError('Unexpected network')):\n    raise SystemExit(main())\n"
        result = subprocess.run([sys.executable, "-B", "-c", code], input="exit\n", text=True, encoding="utf-8",
                                capture_output=True, timeout=15, env=environment, cwd=self.root.parent)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("あなた：", result.stdout)
        self.assertIn("終了しました。", result.stdout)
        self.assertNotIn("貼り付け", result.stdout)
        self.assertNotIn("local-cli-test-key", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
