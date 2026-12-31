"""接続の使い回しと、転送を追わないことを、このパソコンの中だけで確かめる。"""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from connections import KeepAlive


class Echo(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.seen.append((self.client_address[1], self.path, body))
        self.send_response(302 if self.path == "/moved" else 200)
        if self.path == "/moved":
            self.send_header("Location", "/elsewhere")
        if self.path == "/last":
            self.send_header("Connection", "close")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        # 返事を終えてから、断りなく接続を切る（休んでいるあいだに切られたときと同じ）。
        self.close_connection = self.path in ("/hangup", "/last")

    def log_message(self, *_):
        pass


class KeepAliveTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Echo)
        self.server.daemon_threads = True
        self.server.seen = []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def service(self, idle_seconds=60):
        self.opened = opened = []

        def connect():
            opened.append(HTTPConnection("127.0.0.1", self.server.server_port, timeout=5))
            return opened[-1]

        self.addCleanup(lambda: [connection.close() for connection in opened])
        return KeepAlive("127.0.0.1", timeout=5, idle_seconds=idle_seconds, connect=connect)

    def test_second_request_uses_the_same_connection(self):
        service = self.service()
        for body in (b"one", b"two", b"three"):
            self.assertEqual(service.post("/x", body, {})[::2], (200, body))
        self.assertEqual(len(self.opened), 1)
        self.assertEqual(len({port for port, _, _ in self.server.seen}), 1)

    def test_reconnects_when_the_other_side_has_closed(self):
        for path in ("/hangup", "/last"):
            with self.subTest(path=path):
                service = self.service()
                service.post(path, b"first", {})
                self.assertEqual(service.post("/x", b"second", {})[::2], (200, b"second"))

    def test_connection_left_too_long_is_not_reused(self):
        service = self.service(idle_seconds=-1)
        service.post("/x", b"a", {})
        service.post("/x", b"b", {})
        self.assertEqual(len(self.opened), 2)
        self.assertIsNone(self.opened[0].sock)

    def test_requests_at_the_same_time_do_not_share_a_connection(self):
        service, answers = self.service(), []
        workers = [threading.Thread(target=lambda i=i: answers.append(service.post("/x", b"%d" % i, {})[2] == b"%d" % i))
                   for i in range(8)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self.assertEqual(answers, [True] * 8)

    def test_redirect_is_reported_and_not_followed(self):
        status, headers, _ = self.service().post("/moved", b"secret", {"Authorization": "Bearer test"})
        self.assertEqual((status, headers["Location"]), (302, "/elsewhere"))
        self.assertEqual([path for _, path, _ in self.server.seen], ["/moved"])

    def test_unreachable_service_raises_oserror(self):
        service = KeepAlive("127.0.0.1", timeout=1, idle_seconds=60,
                            connect=lambda: HTTPConnection("127.0.0.1", 1, timeout=1))
        with self.assertRaises(OSError):
            service.post("/x", b"", {})


if __name__ == "__main__":
    unittest.main()
