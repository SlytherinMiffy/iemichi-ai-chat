from ast import literal_eval
from http.client import HTTPConnection
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent / "Togashi-LLM"
sys.path.insert(0, str(ROOT))

import app_server
from iemichi_voice import VOICES
from lan_server import create_server, prepare_voice


class ChatVoiceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        front = Path(temp.name)
        (front / "index.html").write_text("ok", encoding="utf-8")
        (front / "voice").mkdir()
        for name in (*VOICES, "draft"):
            (front / "voice" / f"{name}.wav").write_bytes(name.encode())
        self.server = create_server(app_server, None, 0, ROOT, front, front / "scores.sqlite3")
        self.addCleanup(self.server.server_close)
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        synthesize = patch("lan_server.synthesize", return_value=b"RIFF")
        self.synthesize = synthesize.start()
        self.addCleanup(synthesize.stop)

    def request(self, method, path, body=None):
        host = f"127.0.0.1:{self.server.server_port}"
        connection = HTTPConnection(host, timeout=5)
        self.addCleanup(connection.close)
        connection.request(method, path, json.dumps(body), {"Origin": f"http://{host}", "Content-Type": "application/json"})
        response = connection.getresponse()
        return response.status, response.read()

    def test_a_reply_is_read_in_the_chosen_voice(self):
        for voice in VOICES:
            self.assertEqual((200, b"RIFF"), self.request("POST", "/api/chat-voice", {"text": "こんにちは", "voice": voice}))
            self.synthesize.assert_called_with("こんにちは", voice)

    def test_a_client_that_names_no_voice_gets_the_first_one(self):
        self.assertEqual(200, self.request("POST", "/api/chat-voice", {"text": "こんにちは"})[0])
        self.synthesize.assert_called_once_with("こんにちは", "F")

    def test_an_unknown_voice_is_rejected(self):
        for voice in ("../F", "f", "", None, ["F"]):
            self.assertEqual(400, self.request("POST", "/api/chat-voice", {"text": "こんにちは", "voice": voice})[0])
        self.synthesize.assert_not_called()

    def test_requests_made_together_are_read_one_at_a_time(self):
        started, finish, running, results = Event(), Event(), [], []

        def slow(text, voice):
            running.append(text)
            self.assertEqual(1, len(running))
            started.set()
            finish.wait(5)
            running.remove(text)
            return text.encode()

        self.synthesize.side_effect = slow
        threads = [Thread(target=lambda text=text: results.append(self.request("POST", "/api/chat-voice", {"text": text})))
                   for text in ("one", "two", "three")]
        for thread in threads:
            thread.start()
        self.assertTrue(started.wait(5))
        finish.set()
        for thread in threads:
            thread.join(5)
        self.assertEqual([(200, b"one"), (200, b"three"), (200, b"two")], sorted(results))

    def test_the_voice_is_prepared_at_startup_and_a_failure_does_not_stop_the_chat(self):
        prepare_voice()
        self.synthesize.assert_called_once()
        self.synthesize.side_effect = FileNotFoundError("家通の音声が準備されていません。")
        with patch("builtins.print") as report:
            prepare_voice()
        self.assertIn("家通の音声が準備されていません。", report.call_args.args[0])
        self.synthesize.side_effect = None
        self.assertEqual(200, self.request("POST", "/api/chat-voice", {"text": "こんにちは"})[0])

    def test_only_the_published_samples_are_served(self):
        for voice in VOICES:
            self.assertEqual((200, voice.encode()), self.request("GET", f"/voice/{voice}.wav"))
        self.assertEqual(404, self.request("GET", "/voice/draft.wav")[0])

    def test_every_voice_has_a_name_files_and_a_way_of_speaking(self):
        screen = (APP / "src" / "chat" / "voices.js").read_text(encoding="utf-8")
        speaker = (APP / "server" / "iemichi_tts.py").read_text(encoding="utf-8")
        self.assertEqual(VOICES, tuple(re.findall(r"\bid: '([^']+)', label:", screen)))
        self.assertEqual(VOICES, tuple(literal_eval(re.search(r"^DELIVERY_COLUMNS = (.+)$", speaker, re.MULTILINE)[1])))
        # 音声はオプション。片方でも導入していたら全員分がそろっているか検査する。
        if not any(p.exists() for p in (APP / "server" / "voices", APP / "public" / "voice")):
            return
        for voice in VOICES:
            self.assertTrue((APP / "server" / "voices" / f"{voice}.npz").is_file(), voice)
            self.assertTrue((APP / "public" / "voice" / f"{voice}.wav").is_file(), voice)


if __name__ == "__main__":
    unittest.main()
