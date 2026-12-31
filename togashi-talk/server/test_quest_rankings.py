from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from quest_rankings import InvalidScore, RankingRequests, Rankings, parse_score


class Page(RankingRequests, BaseHTTPRequestHandler):
    """ランキングの受付だけを持つサーバー。"""

    def valid_host(self):
        return True

    def log_message(self, *args):
        pass

    def send(self, status, data, cookie=None):
        self.send_response(status)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())


class QuestRankingTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "scores.sqlite3"
        self.rankings = Rankings(self.path)

    def test_only_the_best_score_survives_reopening_the_database(self):
        store = self.rankings
        self.assertTrue(store.save("one", ("slash", "一番目", 360, 0)))
        self.assertTrue(store.save("one", ("slash", "一番目", 270, 0)))
        self.assertFalse(store.save("one", ("slash", "古い記録", 320, 0)))
        store.save("two", ("slash", "二番目", 270, 0))
        store.save("three", ("slash", "三番目", 450, 0))

        entries = Rankings(self.path).list("slash")
        self.assertEqual([(1, 270), (1, 270), (3, 450)], [(row["rank"], row["score"]) for row in entries])
        self.assertEqual(["一番目", "二番目", "三番目"], [row["name"] for row in entries])
        self.assertEqual([], Rankings(self.path).list("tactics"))

    def test_clear_time_breaks_a_tie_in_kaga_scores(self):
        store = self.rankings
        store.save("one", ("kaga", "討伐", 21, 0))
        for player, name, tiebreak in [("two", "早い", 110000), ("three", "遅い", 120000)]:
            store.save(player, parse_score({"game": "kaga", "name": name, "score": 22, "tiebreak": tiebreak}))
        self.assertFalse(store.save("two", ("kaga", "早い", 22, 130000)))
        self.assertEqual(["早い", "遅い", "討伐"], [row["name"] for row in Rankings(self.path).list("kaga")])

    def test_marks_only_the_row_of_the_player_who_asks(self):
        for player, score in [("one", 300), ("one:child", 250), ("two", 280)]:
            self.rankings.save(player, ("slash", player, score, 0))
        for player, own in [("one", ["one"]), ("one:child", ["one:child"]), ("three", []), ("", [])]:
            entries = self.rankings.list("slash", player)
            self.assertEqual(own, [row["name"] for row in entries if row.get("mine")])
            self.assertNotIn("player", entries[0])

    def test_a_browser_sees_its_own_record_for_each_name(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
        server.rankings = self.rankings
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        host = f"127.0.0.1:{server.server_port}"
        child = {"X-Quest-Profile": "a" * 32}

        def request(method, body=None, headers=()):
            connection = HTTPConnection(host, timeout=5)
            self.addCleanup(connection.close)
            connection.request(method, "/api/quest/rankings" + ("" if body else "?game=slash"), json.dumps(body) if body else None,
                               {"Origin": f"http://{host}", "Content-Type": "application/json", **dict(headers)})
            response = connection.getresponse()
            return response.status, json.loads(response.read()), response.getheader("Set-Cookie")

        status, saved, cookie = request("POST", {"game": "slash", "name": "こはく", "score": 300})
        self.assertEqual((200, {"improved": True}), (status, saved))
        browser = {"Cookie": cookie.split(";")[0]}
        self.assertIsNone(request("POST", {"game": "slash", "name": "あおい", "score": 250}, {**browser, **child})[2])

        for headers, own in [(browser, ["こはく"]), ({**browser, **child}, ["あおい"]), (child, []), ({}, [])]:
            entries = request("GET", headers=headers)[1]["entries"]
            self.assertEqual(["あおい", "こはく"], [row["name"] for row in entries])
            self.assertEqual(own, [row["name"] for row in entries if row.get("mine")])
        self.assertEqual(400, request("GET", headers={"X-Quest-Profile": "../"})[0])

    def test_concurrent_writes_keep_the_best_tactics_score(self):
        def submit(score):
            self.rankings.save("one", ("tactics", "甲", score, 0))

        with ThreadPoolExecutor(max_workers=4) as workers:
            list(workers.map(submit, [9, 6, 8, 4, 5, 7]))
        self.assertEqual([{"rank": 1, "name": "甲", "score": 4, "tiebreak": 0}], self.rankings.list("tactics"))

    def test_invalid_scores_are_rejected(self):
        for payload in [
            {"game": "kaga", "name": "甲", "score": 23},
            {"game": "kaga", "name": "甲", "score": 22},
            {"game": "kaga", "name": "甲", "score": 21, "tiebreak": 1},
            {"game": "slash", "name": "甲", "score": -1},
            {"game": "slash", "name": "甲", "score": 1, "tiebreak": 3},
            {"game": "tactics", "name": "甲", "score": True},
            {"game": "tactics", "name": " ", "score": 2},
            {"game": "other", "name": "甲", "score": 2}
        ]:
            with self.subTest(payload=payload), self.assertRaises(InvalidScore):
                parse_score(payload)
