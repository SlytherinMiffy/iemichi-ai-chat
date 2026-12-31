from concurrent.futures import ThreadPoolExecutor
import gzip
from http.client import HTTPConnection
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2] / "Togashi-LLM"
sys.path.insert(0, str(ROOT))

import app_server
from lan_server import create_server, prepare_assets


class AvatarAssetTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        front = self.front = Path(temp.name)
        (front / "static" / "js").mkdir(parents=True)
        (front / "static" / "js" / "main.abc.js").write_text("ok", encoding="utf-8")
        (front / "avatars" / "3d").mkdir(parents=True)
        (front / "index.html").write_text("ok", encoding="utf-8")
        (front / "kaga-no-jin").mkdir()
        (front / "kaga-no-jin" / "index.html").write_text("ok", encoding="utf-8")
        (front / "avatars" / "3d" / "Iemichi-chat.glb").write_bytes(b"glTF-model")
        (front / "avatars" / "3d" / "other.glb").write_bytes(b"hidden")
        self.server = create_server(app_server, None, 0, ROOT, front, front / "scores.sqlite3")
        self.addCleanup(self.server.server_close)
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def get(self, path, host=None, **extra):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        self.addCleanup(connection.close)
        connection.request("GET", path, headers={**({"Host": host} if host else {}), **{key.replace("_", "-"): value for key, value in extra.items()}})
        response = connection.getresponse()
        return response, response.read()

    def test_the_model_is_served_only_from_its_published_path(self):
        response, body = self.get("/avatars/3d/Iemichi-chat.glb")
        self.assertEqual((200, b"glTF-model"), (response.status, body))
        self.assertEqual("model/gltf-binary", response.getheader("Content-Type"))
        self.assertEqual(404, self.get("/avatars/3d/other.glb")[0].status)
        self.assertEqual(403, self.get("/avatars/3d/Iemichi-chat.glb", host="example.com")[0].status)

    def test_the_page_may_read_images_embedded_in_the_model(self):
        for page in ("/", "/kaga-no-jin/index.html"):
            with self.subTest(page=page):
                policy = self.get(page)[0].getheader("Content-Security-Policy")
                self.assertIn("connect-src 'self' blob:", policy)
                self.assertIn("img-src 'self' blob: data:", policy)
                self.assertIn("script-src 'self';", policy)

    def test_an_unchanged_asset_is_not_sent_again(self):
        path = "/avatars/3d/Iemichi-chat.glb"
        first, _ = self.get(path)
        self.assertEqual("no-cache", first.getheader("Cache-Control"))
        seen = first.getheader("Last-Modified")
        again, body = self.get(path, If_Modified_Since=seen)
        self.assertEqual((304, b""), (again.status, body))
        model = self.front / "avatars" / "3d" / "Iemichi-chat.glb"
        model.write_bytes(b"glTF-model-2")
        os.utime(model, (0, 0))  # 控えから戻した古い日時のファイルでも送り直す。
        changed, body = self.get(path, If_Modified_Since=seen)
        self.assertEqual((200, b"glTF-model-2"), (changed.status, body))

    def test_the_model_is_compressed_for_browsers_that_accept_it(self):
        response, body = self.get("/avatars/3d/Iemichi-chat.glb", Accept_Encoding="gzip, deflate")
        self.assertEqual("gzip", response.getheader("Content-Encoding"))
        self.assertEqual("Accept-Encoding", response.getheader("Vary"))
        self.assertEqual(b"glTF-model", gzip.decompress(body))

    def test_the_still_picture_is_sent_as_it_is_and_kept_until_it_changes(self):
        (self.front / "avatars" / "standing-3d.webp").write_bytes(b"RIFF0000WEBP")
        response, body = self.get("/avatars/standing-3d.webp", Accept_Encoding="gzip")
        self.assertEqual((200, b"RIFF0000WEBP"), (response.status, body))
        self.assertEqual("image/webp", response.getheader("Content-Type"))
        self.assertEqual("no-cache", response.getheader("Cache-Control"))
        self.assertIsNone(response.getheader("Content-Encoding"))
        again, body = self.get("/avatars/standing-3d.webp", If_Modified_Since=response.getheader("Last-Modified"))
        self.assertEqual((304, b""), (again.status, body))

    def test_the_model_is_compressed_before_anyone_asks(self):
        with patch("lan_server.gzip.compress", wraps=gzip.compress) as compress:
            prepare_assets(self.front)
            self.assertIn(b"glTF-model", [call.args[0] for call in compress.call_args_list])
            compress.reset_mock()
            _, body = self.get("/avatars/3d/Iemichi-chat.glb", Accept_Encoding="gzip")
            self.assertEqual(b"glTF-model", gzip.decompress(body))
            compress.assert_not_called()

    def test_compressing_the_model_does_not_hold_up_the_screen(self):
        started, finish = Event(), Event()
        self.addCleanup(finish.set)

        def slow(data, *_args, **_options):
            if data == b"glTF-model":
                started.set()
                finish.wait(5)
            return data

        with patch("lan_server.gzip.compress", side_effect=slow) as compress, ThreadPoolExecutor(2) as pool:
            models = [pool.submit(self.get, "/avatars/3d/Iemichi-chat.glb", Accept_Encoding="gzip") for _ in range(2)]
            self.assertTrue(started.wait(5))
            self.assertEqual(b"ok", self.get("/static/js/main.abc.js", Accept_Encoding="gzip")[1])
            self.assertFalse(any(model.done() for model in models))
            finish.set()
            self.assertEqual([b"glTF-model"] * 2, [model.result(5)[1] for model in models])
        self.assertEqual(2, compress.call_count)  # モデルは、同時に頼まれても1回だけ圧縮する。

    def test_only_built_files_are_kept_without_asking(self):
        self.assertIn("immutable", self.get("/static/js/main.abc.js")[0].getheader("Cache-Control"))
        for path in ("/", "/api/status"):
            self.assertEqual("no-store", self.get(path)[0].getheader("Cache-Control"))
            self.assertIsNone(self.get(path)[0].getheader("Last-Modified"))
        self.assertEqual(403, self.get("/static/js/main.abc.js", host="example.com")[0].status)
        self.assertEqual(404, self.get("/static/../../app_server.js")[0].status)

    def test_many_phones_can_open_the_avatar_at_once(self):
        with ThreadPoolExecutor(60) as pool:
            results = list(pool.map(lambda _: self.get("/avatars/3d/Iemichi-chat.glb")[0].status, range(180)))
        self.assertEqual({200}, set(results))


if __name__ == "__main__":
    unittest.main()
