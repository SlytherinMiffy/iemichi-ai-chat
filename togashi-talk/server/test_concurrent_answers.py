from http.client import HTTPConnection
import json
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2] / "Togashi-LLM"
sys.path.insert(0, str(ROOT))

import app_server
from lan_server import create_server, share_keys


class Person:
    """画面のタブ一つ分。"""

    def __init__(self, port, **headers):
        self.host = f"127.0.0.1:{port}"
        self.headers = {"X-Chat-Tab": secrets.token_hex(16), "Origin": f"http://{self.host}", "Content-Type": "application/json", **headers}
        self.headers["X-CSRF-Token"] = self.call("GET", "/api/session")["csrf"]

    def call(self, method, path, body=None):
        connection = HTTPConnection(self.host, timeout=15)
        try:
            connection.request(method, path, json.dumps(body) if body else None, self.headers)
            response = connection.getresponse()
            if response.getheader("Set-Cookie"):
                self.headers["Cookie"] = response.getheader("Set-Cookie").split(";")[0]
            return json.loads(response.read())
        finally:
            connection.close()

    def ask(self, question):
        self.job = self.call("POST", "/api/ask", {"question": question})["id"]

    def result(self):
        return self.call("GET", f"/api/result?id={self.job}")

    def wait(self):
        for _ in range(200):
            result = self.result()
            if result.get("done"):
                return result["output"]
            Event().wait(0.02)
        raise AssertionError("答えが返らない")


class ConcurrentAnswerTests(unittest.TestCase):
    def start(self, answer=None, workers=2, scope=None, backend=app_server):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        front = Path(temp.name)
        (front / "env.local").write_text("SARASHINA_API_KEY=key-1\nSARASHINA_API_KEY_2=key-2\n", encoding="utf-8")
        pool = share_keys(backend, front, workers)
        server = create_server(backend, None, 0, ROOT, front, front / "scores.sqlite3", scope=scope, pool=pool, workers=workers)
        self.addCleanup(server.server_close)
        if answer:
            server.answer = answer
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        return server

    def test_questions_asked_together_are_answered_together(self):
        both = Barrier(2, timeout=5)  # 1件ずつ答えると、二つ目がそろわずに失敗する

        def answer(question, subject, progress):
            both.wait()
            return {"status": "answered", "answer": question}

        port = self.start(answer).server_port
        people = [Person(port), Person(port)]
        for person, question in zip(people, ("一つ目", "二つ目")):
            person.ask(question)
        self.assertEqual(["一つ目", "二つ目"], [person.wait()["answer"] for person in people])

    def test_a_question_over_the_limit_waits_for_its_turn(self):
        finish = Event()
        self.addCleanup(finish.set)

        def answer(question, subject, progress):
            finish.wait(5)
            return {"status": "answered", "answer": question}

        server = self.start(answer)
        people = [Person(server.server_port) for _ in range(3)]
        for person in people:
            person.ask("質問")
        for _ in range(200):
            if server.jobs.status()["running"] == 2 and people[2].result().get("progress") == "もうすぐ始めるよ…":
                break
            Event().wait(0.02)
        self.assertEqual({"running": 2, "waiting": 1, "workers": 2, "max_waiting": 16}, server.jobs.status())
        finish.set()
        self.assertEqual(["answered"] * 3, [person.wait()["status"] for person in people])

    def test_every_key_is_used_in_turn(self):
        pool, used = self.start().pool, []
        for _ in range(4):
            with pool.acquire() as lease:
                used.append(lease.value)
        self.assertEqual(["key-1", "key-2"] * 2, used)

    def test_the_source_study_shares_the_same_keys(self):
        used = []

        def answer(root, question, subject, progress, pool):
            used.append(pool)
            return {"status": "answered", "answer": question}

        server = self.start(scope=SimpleNamespace(answer=answer, answer_keys=[]))
        person = Person(server.server_port, **{"X-Chat-Mode": "source-study"})
        person.ask("質問")
        person.wait()
        self.assertEqual([server.pool], used)

    def test_the_version_before_the_fix_still_starts(self):
        """検証③で使う修正前の版は、poolとworkersを受け取れない。"""
        class ChatServer(app_server.ChatServer):
            def __init__(self, address, root, assets=None, answer=None):
                super().__init__(address, root, assets, answer)

        backend = SimpleNamespace(ChatServer=ChatServer, Handler=app_server.Handler)
        server = self.start(workers=5, backend=backend)
        self.assertEqual((None, 1), (server.pool, server.jobs.workers))


if __name__ == "__main__":
    unittest.main()
