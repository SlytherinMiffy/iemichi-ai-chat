"""会話アプリを、一つのプライベートIPv4アドレスで配信する。"""

import argparse
from errno import EADDRINUSE
import gzip
import json
from ipaddress import IPv4Address, IPv4Interface, IPv4Network
import mimetypes
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Lock, Thread, local
from urllib.parse import unquote, urlsplit

from iemichi_voice import MAX_TEXT_LENGTH, VOICES, synthesize
from quest_rankings import RankingRequests, Rankings
from verification_scope import VerificationScope


KAGA_GAME_PATH = "/kaga-no-jin/index.html"
VOICE_PATH = "/api/chat-voice"
STUDY_GRADE_PATH = "/api/verification/grade"
AVATAR_MODEL_PATH = "/avatars/3d/Iemichi-chat.glb"
VOICE_SAMPLE_PATHS = {"/verification/iemichi-voicevox.wav", "/verification/iemichi-verification-voicevox.wav",
                      *(f"/voice/{voice}.wav" for voice in VOICES)}
ASSET_TYPES = {".js", ".css", ".json", ".txt", ".png", ".jpg", ".jpeg", ".webp", ".svg", ".ico", ".woff", ".woff2"}
COMPRESSED_TYPES = {".js", ".css", ".json", ".svg", ".glb"}
PRIVATE_NETWORKS = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


WORKERS = 5  # 同時に答える質問の数。超えた分は順番を待つ
CALLS_AT_ONCE = 4  # 一つの質問に答えるとき、同時に送るAPI呼び出しの数の最大

voice_lock = Lock()  # 音声の合成は1件ずつ行う
VOICE_WAIT = 30  # ほかの人の音声ができるのを待つ秒数の上限


def prepare_voice():
    """最初の返事から声をすぐ流せるように、起動時に一度合成してモデルを読み込んでおく。"""
    with voice_lock:
        try:
            synthesize("僕は家通だよ。")
        except (OSError, ValueError, TypeError) as error:
            print(f"家通の音声を準備できませんでした。{error}", flush=True)


compressed_assets = {}  # ファイルの場所: (更新日時と大きさ, gzipにした中身)
compress_locks = {}  # 待たせるのは同じファイルだけ。モデルの圧縮中も、画面のプログラムは先に送る。


def compressed(file):
    name, stat = str(file), file.stat()
    version = stat.st_mtime_ns, stat.st_size
    with compress_locks.setdefault(name, Lock()):
        held = compressed_assets.get(name)
        if not held or held[0] != version:
            held = compressed_assets[name] = version, gzip.compress(file.read_bytes(), 6, mtime=0)
        return held[1]


def prepare_assets(folder):
    """最初に開いた人を待たせないように、素材を小さい順に圧縮しておく。"""
    mimetypes.init()  # Windowsでは、ファイルの種類の一覧を読むのに0.2〜0.4秒かかる。
    files = [file for file in folder.resolve().rglob("*") if file.suffix.lower() in COMPRESSED_TYPES and file.is_file()]
    for file in sorted(files, key=lambda file: file.stat().st_size):
        compressed(file)


def private_interface(value):
    try:
        interface = IPv4Interface(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Wi-FiのIPv4アドレスとプレフィックス長を指定してください。") from error
    if not any(interface.network.subnet_of(network) for network in PRIVATE_NETWORKS):
        raise argparse.ArgumentTypeError("LAN起動にはプライベートIPv4アドレスが必要です。")
    return interface


def share_keys(backend, root, workers):
    """env.localのキーを順番に貸し出すもの。何本あっても、同時に答える質問の数はworkersで決める。"""
    if not hasattr(backend, "JobQueue"):
        return None  # 検証③で使う修正前の版は、1本目のキーで1件ずつ答える。
    from key_pool import KeyPool
    from sarashina import read_api_keys
    return KeyPool(read_api_keys(root), per_key_limit=workers * CALLS_AT_ONCE)


def create_server(backend, interface, port, project_root, frontend_dir, ranking_db, scope=None, pool=None, workers=None):
    host = str(interface.ip) if interface else "127.0.0.1"
    rankings = Rankings(ranking_db)

    class LanHandler(RankingRequests, backend.Handler):
        timeout = 10
        asset_headers = None

        def do_GET(self):
            path = urlsplit(self.path).path
            asset = self.asset(path)
            if asset:
                if not self.valid_host():
                    return self.send(403, {"message": "接続先を確認してください。"})
                return self.send_asset(path, asset)
            if self.path in ("/api/verification/sources", "/api/verification/sources?summary=1") and scope is not None:
                if not self.valid_host():
                    return self.send(403, {"message": "接続先を確認してください。"})
                return self.send(200, scope.describe(include_text="?" not in self.path))
            return super().do_GET()

        def asset(self, path):
            root = self.server.assets.resolve()
            file = (root / unquote(path).lstrip("/")).resolve()
            published = path in VOICE_SAMPLE_PATHS or path == AVATAR_MODEL_PATH or file.suffix.lower() in ASSET_TYPES
            return file if published and file.is_relative_to(root) and file.is_file() else None

        def send_asset(self, path, file):
            # 変わっていない素材は、ブラウザーが保存した分を使ってもらう。
            stat = file.stat()
            suffix = file.suffix.lower()
            packed = suffix in COMPRESSED_TYPES and "gzip" in self.headers.get("Accept-Encoding", "")
            # 応答がHTTP/1.0のため、ブラウザーはETagでは確認しない。更新日時で比べる。
            modified = self.date_time_string(stat.st_mtime)
            # /static/ のファイル名は内容ごとに変わるため、確認なしで使い続けられる。
            fresh = "public, max-age=31536000, immutable" if path.startswith("/static/") else "no-cache"
            self.asset_headers = {"Cache-Control": fresh, "Last-Modified": modified, "Vary": "Accept-Encoding"}
            kind = {".glb": "model/gltf-binary", ".wav": "audio/wav", ".webp": "image/webp"}.get(suffix) or mimetypes.guess_type(file.name)[0] or "application/octet-stream"
            if suffix in (".js", ".css", ".json", ".txt"):
                kind += "; charset=utf-8"
            if self.headers.get("If-Modified-Since") == modified:
                return self.send(304, b"", kind)
            if not packed:
                return self.send(200, file.read_bytes(), kind)
            self.asset_headers["Content-Encoding"] = "gzip"
            return self.send(200, compressed(file), kind)

        def do_POST(self):
            if self.path == "/api/ask":
                # 資料限定は ?source-study=1 のタブだけ。通常のチャットは全資料で回答する。
                with self.server.state_lock:
                    session = self.session()
                    if session is not None:
                        session["source_study"] = self.headers.get("X-Chat-Mode") == "source-study"
            if self.path not in (VOICE_PATH, STUDY_GRADE_PATH):
                return super().do_POST()
            origin = self.headers.get("Origin")
            if not self.valid_host() or origin != "http://" + self.headers.get("Host", ""):
                return self.send(403, {"message": "チャット画面から操作してください。"})
            grading = self.path == STUDY_GRADE_PATH
            if grading and (scope is None or not scope.answer_keys):
                return self.send(404, {"message": "採点に対応した資料限定モードで起動してください。"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 16384 or self.headers.get_content_type() != "application/json":
                    raise ValueError
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError
                if grading:
                    return self.send(200, scope.grade(body))
                text, voice = body.get("text", ""), body.get("voice", VOICES[0])
                if not isinstance(text, str) or not 0 < len(text.strip()) <= MAX_TEXT_LENGTH or voice not in VOICES:
                    raise ValueError
            except (OSError, ValueError):
                message = "問題ごとの回答を確認してください。" if grading else "読み上げる本文と声を確認してください。"
                return self.send(400, {"message": message})
            if not voice_lock.acquire(timeout=VOICE_WAIT):
                return self.send(429, {"message": "ほかの人の声を先に作っています。少し待ってから、もう一度押してください。"})
            try:
                audio = synthesize(text.strip(), voice)
            except (OSError, ValueError, TypeError) as error:
                print(f"家通の音声を作れませんでした。READMEの「家通の声」を確認してください。{error}", flush=True)
                return self.send(503, {"message": "声を用意できませんでした。返事は文字で読めます。"})
            finally:
                voice_lock.release()
            return self.send(200, audio, "audio/wav")

        def send_header(self, keyword, value):
            if self.asset_headers is not None:
                if keyword == "Content-Length" and value == "0":
                    return  # 304には本文の長さを付けない。
                if keyword == "Cache-Control":
                    for item in self.asset_headers.items():
                        super().send_header(*item)
                    return
            if keyword == "Content-Security-Policy":
                page = urlsplit(self.path).path
                if page == KAGA_GAME_PATH:
                    value = value.replace("frame-ancestors 'none'", "frame-ancestors 'self'")
                if page in ("/", "/index.html", KAGA_GAME_PATH):
                    # 3Dモデルに埋め込んだ画像は、ブラウザー内のblob URLから読み込まれる。
                    value = value.replace("connect-src 'self'", "connect-src 'self' blob:").replace("img-src 'self'", "img-src 'self' blob:")
                    value += "; media-src 'self' blob:"
            super().send_header(keyword, value)

        def valid_host(self):
            if interface is None:
                return super().valid_host()
            value = self.headers.get("Host")
            port = self.server.server_port
            return value == f"{host}:{port}" or (port == 80 and value == host)

    class LanChatServer(backend.ChatServer):
        allow_reuse_address = not hasattr(socket, "SO_EXCLUSIVEADDRUSE")
        # 2.5D版は画像を47枚読み込む。既定の5件では、数人が同時に開くと接続を拒否される。
        request_queue_size = 128

        def server_bind(self):
            # Windowsでは、SO_REUSEADDR のままだと、同じポートを二重に開けてしまう。
            if not self.allow_reuse_address:
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

        def verify_request(self, request, client_address):
            return interface is None or IPv4Address(client_address[0]) in interface.network

        def run_job(self, session, question):
            job.source_study = bool(session.get("source_study"))
            super().run_job(session, question)

    job = local()

    def answer(question, subject, progress):
        if getattr(job, "source_study", False):
            return scope.answer(project_root, question, subject, progress, pool)
        return server.real_answer(question, subject, progress)

    together = {"pool": pool, "workers": workers} if pool else {}  # 修正前の版は、どちらも受け取れない
    server = LanChatServer((host, port), project_root, frontend_dir, answer=answer if scope else None, **together)
    server.rankings = rankings
    server.RequestHandlerClass = LanHandler
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--verification-sources", type=Path)
    parser.add_argument("--interface", type=private_interface)
    parser.add_argument("--ranking-db", type=Path, default=Path(__file__).resolve().parent.parent / "data" / "quest-rankings.sqlite3")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--frontend-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, choices=range(1, 21), default=WORKERS, metavar="1〜20", help="同時に答える質問の数")
    args = parser.parse_args()

    sys.path.insert(0, str(args.project_root.resolve()))
    import app_server
    from sarashina import RagError, read_api_key

    if not (args.frontend_dir / "index.html").is_file():
        parser.exit(1, "フロントをビルドしてから起動してください。\n")

    scope = None
    temporary = None
    try:
        if args.verification_sources:
            try:
                scope = VerificationScope(args.project_root, args.verification_sources)
                temporary = TemporaryDirectory(prefix="iemichi-verification-")
                scope.prepare(temporary.name)
            except (ValueError, OSError, RagError) as error:
                parser.exit(1, f"検証用の資料設定を読み込めません。{error}\n")
        if not read_api_key(root=args.project_root):
            parser.exit(1, "Togashi-LLMのenv.localにAPIキーを設定してください。\n")
        pool = share_keys(app_server, args.project_root, args.workers)
        server = create_server(app_server, args.interface, args.port, args.project_root, args.frontend_dir, args.ranking_db,
                               scope=scope, pool=pool, workers=args.workers)
    except RagError:
        parser.exit(1, "Togashi-LLMのAPIキー設定を確認してください。\n")
    except OSError as error:
        if error.errno == EADDRINUSE or getattr(error, "winerror", None) in (10013, 10048):
            parser.exit(1, f"{args.port}番ポートで起動できません。使用中のプレビューを終了するか、-Port で別の番号を指定してください。\n")
        parser.exit(1, f"LANアドレスに接続口を作れませんでした。IPとポートを確認してください。\n{error}\n")

    print(f"APIキー{len(pool)}本で、同時に{args.workers}件まで答えます。超えた分は順番に答えます。" if pool
          else "1本目のAPIキーで、1件ずつ答えます。", flush=True)
    if scope:
        print(f"検証用の資料設定: {scope.label} ({len(scope.records)}件)。チャット欄で /検証 を送ると検証画面に移ります。", flush=True)
    Thread(target=prepare_assets, args=(args.frontend_dir,), daemon=True).start()
    if (Path(__file__).parent / "voices" / "F.npz").is_file():
        Thread(target=prepare_voice, daemon=True).start()
    with server:
        if args.interface:
            print(f"スマホ用URL: http://{args.interface.ip}:{server.server_port}/", flush=True)
            print(f"接続範囲: {args.interface.network}。停止は Ctrl+C。", flush=True)
        else:
            print(f"いえみちAIチャット: http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    if temporary is not None:
        temporary.cleanup()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
