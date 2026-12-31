"""質問の受け付け、経過の知らせ、取り消しを、実際の通信で確かめる。AIには接続しない。"""
from http.client import HTTPConnection
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app_server import ChatServer


class Tab:
    """画面のタブ一つ分。会話を始めて、質問を送る。"""

    def __init__(self, server, number):
        self.host = f"127.0.0.1:{server.server_port}"
        self.headers = {"X-Chat-Tab": f"{number:032x}"}
        _, session, cookie = self.call("GET", "/api/session")
        self.headers.update({"Cookie": cookie.split(";")[0], "X-CSRF-Token": session["csrf"]})

    def call(self, method, path, body=None, **headers):
        connection = HTTPConnection(self.host, timeout=20)
        try:
            connection.request(method, path, None if body is None else json.dumps(body),
                               {"Content-Type": "application/json", **self.headers, **headers})
            response = connection.getresponse()
            return response.status, json.loads(response.read()), response.headers.get("Set-Cookie", "")
        finally:
            connection.close()

    def ask(self, question):
        status, body, _ = self.call("POST", "/api/ask", {"question": question})
        return body["id"] if status == 202 else status

    def result(self, job_id, after=None):
        headers = {} if after is None else {"X-Result-After": str(after)}
        return self.call("GET", "/api/result?id=" + job_id, **headers)[:2]

    def cancel(self, job_id):
        return self.call("POST", "/api/cancel", {"id": job_id})[1].get("canceled")

    def finish(self, job_id):
        version = 0
        while True:
            status, job = self.result(job_id, version)
            if status != 200 or job["done"]:
                return job
            version = job["version"]


class ChatServerTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.gates = {}
        self.histories = {}

        def answer(question, _subject, progress):
            self.histories[question] = [turn["question"] for turn in self.server.turn.history]
            started, finish = self.gates.get(question, (None, None))
            if started:
                progress("読んでいるよ…")
                started.set()
                finish.wait(10)
                progress("考えているよ…")
            return {"status": "answered", "mode": "rag", "answer": question + "の答え", "sources": []}

        self.server = ChatServer(("127.0.0.1", 0), folder.name, answer=answer)
        self.addCleanup(self.server.server_close)
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def hold(self, question):
        self.gates[question] = started, finish = Event(), Event()
        self.addCleanup(finish.set)
        return started, finish

    def test_an_answer_is_returned_without_waiting_for_the_next_check(self):
        started, finish = self.hold("遅い質問")
        tab = Tab(self.server, 1)
        job_id = tab.ask("遅い質問")
        self.assertTrue(started.wait(5))
        _, job = tab.result(job_id)
        self.assertEqual((job["progress"], job["done"]), ("読んでいるよ…", False))

        waiting = []
        checker = Thread(target=lambda: waiting.append((tab.result(job_id, job["version"]), monotonic())))
        checker.start()
        checker.join(0.3)
        self.assertEqual(waiting, [])  # 変わるまで、返事を待たせている。
        finish.set()
        released = monotonic()
        checker.join(5)
        self.assertLess(waiting[0][1] - released, 1)
        self.assertGreater(waiting[0][0][1]["version"], job["version"])
        self.assertEqual(tab.finish(job_id)["output"]["answer"], "遅い質問の答え")

    def test_a_check_without_a_number_is_answered_at_once(self):
        started, _ = self.hold("遅い質問")
        tab = Tab(self.server, 1)
        job_id = tab.ask("遅い質問")
        started.wait(5)
        start = monotonic()
        for _ in range(3):
            self.assertEqual(tab.result(job_id)[0], 200)
        self.assertLess(monotonic() - start, 1)

    def test_a_canceled_question_leaves_nothing_and_the_next_one_can_be_sent(self):
        started, finish = self.hold("まちがえた質問")
        tab = Tab(self.server, 1)
        first = tab.ask("初めの質問")
        tab.finish(first)
        wrong = tab.ask("まちがえた質問")
        self.assertTrue(started.wait(5))
        self.assertEqual(tab.ask("先に送る質問"), 409)
        self.assertTrue(tab.cancel(wrong))
        self.assertEqual(tab.result(wrong)[0], 404)
        self.assertFalse(tab.cancel(wrong))
        right = tab.ask("正しい質問")
        finish.set()
        self.assertEqual(tab.finish(right)["output"]["answer"], "正しい質問の答え")
        self.assertEqual(self.histories["正しい質問"], ["初めの質問"])
        self.assertFalse(tab.cancel(right))  # 答えが出たあとは、取り消さない。
        self.assertEqual(self.server.jobs.status()["running"], 0)

    def test_canceling_while_waiting_frees_the_place_in_line(self):
        started, finish = self.hold("遅い質問")
        one, two, three = (Tab(self.server, number) for number in (1, 2, 3))
        slow = one.ask("遅い質問")
        self.assertTrue(started.wait(5))
        second, third = two.ask("二番目"), three.ask("三番目")
        version, place = 0, ""
        while "前に1人" not in place:
            job = three.result(third, version)[1]
            version, place = job["version"], job["progress"]
        self.assertTrue(two.cancel(second))
        while "もうすぐ" not in place:
            job = three.result(third, version)[1]
            version, place = job["version"], job["progress"]
        finish.set()
        self.assertEqual(three.finish(third)["output"]["answer"], "三番目の答え")
        self.assertEqual(one.finish(slow)["output"]["answer"], "遅い質問の答え")
        self.assertNotIn("二番目", self.histories)

    def test_another_tab_cannot_cancel_or_read_the_question(self):
        started, _ = self.hold("遅い質問")
        one, two = Tab(self.server, 1), Tab(self.server, 2)
        job_id = one.ask("遅い質問")
        started.wait(5)
        self.assertFalse(two.cancel(job_id))
        self.assertEqual(two.result(job_id)[0], 404)
        self.assertEqual(one.result(job_id)[0], 200)

    def test_a_full_house_gives_the_longest_unused_place_to_a_newcomer(self):
        started, finish = self.hold("遅い質問")
        with patch("app_server.MAX_SESSIONS", 2):
            asking, idle = Tab(self.server, 1), Tab(self.server, 2)
            job_id = asking.ask("遅い質問")
            started.wait(5)
            newcomer = Tab(self.server, 3)
            self.assertEqual(newcomer.finish(newcomer.ask("新しい質問"))["output"]["answer"], "新しい質問の答え")
            self.assertEqual(idle.ask("続きの質問"), 403)  # 画面は、これを受けてつなぎ直す。
            finish.set()
            self.assertEqual(asking.finish(job_id)["output"]["answer"], "遅い質問の答え")

    def test_a_newcomer_is_told_when_everyone_is_waiting_for_an_answer(self):
        started, _ = self.hold("遅い質問")
        with patch("app_server.MAX_SESSIONS", 1):
            asking = Tab(self.server, 1)
            asking.ask("遅い質問")
            started.wait(5)
            status, body, _ = asking.call("GET", "/api/session", **{"X-Chat-Tab": "f" * 32})
            self.assertEqual(status, 503)
            self.assertIn("少し待ってから", body["message"])


if __name__ == "__main__":
    unittest.main()
