"""既存RAGをローカルのブラウザから使う。外部公開用サーバーではない。"""

import argparse
from collections import deque
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import re
import secrets
import sys
import threading
import traceback
from time import monotonic
from urllib.parse import unquote, urlsplit


KEPT_TURNS = 4  # 会話の続きを受けるために覚えておく、直近のやりとりの数
MAX_SESSIONS = 64
SESSION_SECONDS = 1800  # 使われていない会話を片付けるまでの秒数
MAX_BODY_BYTES = 4096
HOLD_SECONDS = 8  # 返事や経過が変わるまで、画面からの問い合わせを待たせる長さ
ASSET_TYPES = {".html", ".js", ".css", ".png", ".jpg", ".jpeg", ".svg", ".ico", ".json", ".txt", ".woff", ".woff2"}
TEXT_TYPES = {".html", ".js", ".css", ".json", ".txt"}
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; connect-src 'self'; img-src 'self' data:; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
NO_REPLY = "返事を作れませんでした。少し待ってから、もう一度送ってください。"


class JobQueue:
    """同時に回答する数を workers 件に抑え、超えた分は先着順に待たせる。"""

    def __init__(self, workers, max_waiting):
        self.workers = max(1, workers)
        self.max_waiting = max(0, max_waiting)
        self.running = 0
        self.waiting = deque()
        self.cond = threading.Condition()

    def try_enter(self, job_id):
        """受け付けられれば True。満員なら False（呼び出し側で429を返す）。"""
        with self.cond:
            if self.running + len(self.waiting) >= self.workers + self.max_waiting:
                return False
            self.waiting.append(job_id)
            return True

    def position(self, job_id):
        with self.cond:
            return self.waiting.index(job_id) + 1 if job_id in self.waiting else 0

    def wait_turn(self, job_id, on_wait):
        """順番が来たらTrue、待っているあいだに取り消されたらFalse。on_wait(前に待っている件数)は待ち順が変わった時だけ呼ぶ。"""
        reported = None
        while True:
            with self.cond:
                if job_id not in self.waiting:
                    return False
                if self.waiting[0] == job_id and self.running < self.workers:
                    self.waiting.popleft()
                    self.running += 1
                    self.cond.notify_all()
                    return True
                ahead = self.waiting.index(job_id)
                if ahead == reported:
                    self.cond.wait(1.0)
                    continue
            reported = ahead
            on_wait(ahead)  # state_lockを取るので、condを手放してから呼ぶ。

    def give_up(self, job_id):
        """まだ順番待ちなら、列から抜ける。"""
        with self.cond:
            if job_id in self.waiting:
                self.waiting.remove(job_id)
                self.cond.notify_all()

    def leave(self):
        with self.cond:
            self.running -= 1
            self.cond.notify_all()

    def status(self):
        with self.cond:
            return {"running": self.running, "waiting": len(self.waiting),
                    "workers": self.workers, "max_waiting": self.max_waiting}


class Canceled(Exception):
    """待っている人が、質問を取り消した。"""


def remembered(question, output):
    """会話の続きを受けるために覚えておく、一回のやりとり。"""
    web = output.get("answer_kind") == "web"
    # titlesは登録した資料の題名。ネットで見つけたページは入れない。
    titles = [] if web else [source["title"] for source in output.get("sources", []) if source.get("title")]
    return {"question": question, "answer": output["answer"], "web": web,
            "knowledge": web or output.get("answer_kind") == "knowledge",
            "weather": output.get("mode") == "weather", "titles": list(dict.fromkeys(titles))}


class ChatServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, root, assets=None, answer=None, pool=None, workers=None, max_waiting=16):
        self.root = Path(root)
        self.assets = Path(assets) if assets else self.root / "web"
        self.sessions = {}
        self.state_lock = threading.Condition()  # 会話の状態を読み書きするときに取る。経過や返事が変わったら知らせる。
        self.pool = pool
        self.turn = threading.local()  # 回答中の会話だけが見る、直前のやりとり
        # 既定の同時回答数は、キー本数×キーごとの同時数（プールなしなら1件）。
        self.jobs = JobQueue(workers or (pool.capacity if pool else 1), max_waiting)
        self.answer = answer or self.real_answer
        super().__init__(address, Handler)

    def real_answer(self, question, subject, progress):
        from answering import answer_question
        from sarashina import Sarashina, read_api_key
        from voice import converse
        client = Sarashina(pool=self.pool) if self.pool else Sarashina(api_key=read_api_key(root=self.root))
        client.progress = progress
        history = getattr(self.turn, "history", [])

        def answer(text, sources_only=False):
            return answer_question(text, None, client, self.root / ".cache/vectors.json",
                                   local_database=self.root / "data/index/knowledge.sqlite3", allow_unreviewed=True,
                                   conversation_subject=subject, history=history, sources_only=sources_only)
        return converse(question, history, client, answer, lambda text: answer(text, sources_only=True))

    def tell(self, job, **changes):
        """経過や返事を書きこみ、待っている問い合わせに知らせる。"""
        with self.state_lock:
            if job.get("canceled"):
                raise Canceled
            job.update(changes, version=job.get("version", 0) + 1)
            self.state_lock.notify_all()

    def run_job(self, session, question):
        """順番を待って回答し、結果を会話に残す。質問ごとに別のスレッドで動く。"""
        from sarashina import RagError
        job = session["job"]

        def tell_place(ahead):
            try:
                self.tell(job, progress=f"順番を待っているよ（前に{ahead}人）…" if ahead else "もうすぐ始めるよ…")
            except Canceled:
                pass  # 列からも抜けているので、すぐにwait_turnが終わる。

        if not self.jobs.wait_turn(job["id"], tell_place):
            return
        start = monotonic()
        # 取り消された質問は、次にAIへ頼むとき（progress）に止まる。会話には何も残さない。
        state = {}
        try:
            self.tell(job, progress="質問を読んでいるよ…")
            output = self.answer_in_session(session, state, question, lambda text: self.tell(job, progress=text))
        except Canceled:
            return
        except Exception as error:
            # 画面には次にすることだけを伝え、理由はこのサーバーを動かしている人に見せる。質問の内容は書かない。
            reason = str(error) if isinstance(error, RagError) else traceback.format_exc()
            print(f"返事を作れませんでした。{reason}", file=sys.stderr, flush=True)
            output = {"status": "error", "message": NO_REPLY, "retry": True}  # retryは、同じ質問を送り直せるとき
        finally:
            self.jobs.leave()
        with self.state_lock:
            if job.get("canceled"):
                return
            session.update(state, touched=monotonic())
            self.tell(job, done=True, output=output, seconds=round(monotonic() - start, 1))

    def answer_in_session(self, session, state, question, progress):
        """回答する。そのあとの会話の状態（話題の人物と、直前のやりとり）は、stateに入れる。"""
        from conversation import next_subject
        state["subject"] = next_subject(question, session["subject"])
        # 直近のやりとりだけを、起動中のメモリーに置く。ファイルには残さない。
        self.turn.history = list(session.get("history", ()))
        output = self.answer(question, state["subject"], progress)
        if output.get("mode") in ("general", "weather"):
            state["subject"] = None
        if output.get("answer"):
            state["history"] = [*self.turn.history, remembered(question, output)][-KEPT_TURNS:]
        return output

    def cancel(self, session, job_id):
        """答えを待っている質問を取り消す。もう答えが出ていたら、何もしない。"""
        with self.state_lock:
            job = session["job"]
            if not job or job["id"] != job_id or job.get("done"):
                return False
            job["canceled"] = True
            session["job"] = None
            self.state_lock.notify_all()
        self.jobs.give_up(job_id)
        return True

    def make_room(self):
        """使われていない会話を片付ける。いっぱいのときは、いちばん長く使われていないものから場所を空ける。"""
        # 答えを待っている会話は残す。片付けた画面も、次に質問したときに自動でつなぎ直す。
        idle = [key for key, session in self.sessions.items() if not session["job"] or session["job"].get("done")]
        for key in sorted(idle, key=lambda key: self.sessions[key]["touched"]):
            if len(self.sessions) >= MAX_SESSIONS or monotonic() - self.sessions[key]["touched"] > SESSION_SECONDS:
                del self.sessions[key]
        return len(self.sessions) < MAX_SESSIONS


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # 質問・認証情報をアクセスログへ残さない。

    def send(self, status, data, kind="application/json; charset=utf-8", cookie=None):
        body = json.dumps(data, ensure_ascii=False).encode() if isinstance(data, dict) else data
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def valid_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def tab(self):
        """画面のタブごとの番号。形が違えば空。"""
        value = self.headers.get("X-Chat-Tab", "")
        return value if re.fullmatch(r"[a-f0-9]{32}", value) else ""

    def session_cookie(self):
        try:
            return SimpleCookie(self.headers.get("Cookie", ""))["togashi_session"].value
        except (CookieError, KeyError, ValueError):
            return ""

    def session(self):
        session = self.server.sessions.get((self.session_cookie(), self.tab()))
        if session:
            session["touched"] = monotonic()
        return session

    def do_GET(self):
        if not self.valid_host():
            return self.send(403, {"message": "接続先を確認してください。"})
        if self.path == "/api/session":
            return self.open_session()
        if self.path == "/api/status":
            # 混雑とキーの状態を確認する。キーの値・質問本文は含めない。
            pool = self.server.pool
            return self.send(200, {"jobs": self.server.jobs.status(), "keys": pool.status() if pool else []})
        if self.path.startswith("/api/result?id="):
            return self.send_result(self.path.removeprefix("/api/result?id="))
        return self.send_file(unquote(urlsplit(self.path).path).lstrip("/") or "index.html")

    def open_session(self):
        """このタブの会話を返す。なければ始める。"""
        server = self.server
        with server.state_lock:
            session, cookie = self.session(), None
            if not session:
                if not self.tab():
                    return self.send(400, {"message": "画面を読み込み直してください。"})
                if not server.make_room():
                    return self.send(503, {"message": "使っている人が多くて、つながりませんでした。少し待ってから、画面を読み込み直してください。"})
                sid = self.session_cookie()
                if not re.fullmatch(r"[A-Za-z0-9_-]{43}", sid):
                    sid = secrets.token_urlsafe(32)
                session = {"csrf": secrets.token_urlsafe(32), "subject": None, "job": None, "touched": monotonic()}
                server.sessions[sid, self.tab()] = session
                cookie = f"togashi_session={sid}; HttpOnly; SameSite=Strict; Path=/"
            return self.send(200, {"csrf": session["csrf"], "job": session["job"]}, cookie=cookie)

    def send_result(self, job_id):
        """経過か返事を伝える。画面が知っている番号（X-Result-After）から変わっていなければ、変わるまで少し待つ。"""
        known = self.headers.get("X-Result-After", "")
        with self.server.state_lock:
            session = self.session()
            job = session and session["job"]
            found = bool(job) and job["id"] == job_id
            if found and known.isdecimal():
                self.server.state_lock.wait_for(
                    lambda: job["version"] > int(known) or job.get("canceled"), timeout=HOLD_SECONDS)
            answer = dict(job) if found and not job.get("canceled") else None
        if answer is None:
            return self.send(404, {"message": "前の質問が残っていませんでした。もう一度送ってください。"})
        return self.send(200, answer)

    def send_file(self, relative):
        root = self.server.assets.resolve()
        file = (root / relative).resolve()
        suffix = file.suffix.lower()
        if not file.is_relative_to(root) or suffix not in ASSET_TYPES or not file.is_file():
            return self.send(404, {"message": "ページが見つかりません。"})
        kind = mimetypes.guess_type(str(file))[0] or "application/octet-stream"
        return self.send(200, file.read_bytes(), kind + ("; charset=utf-8" if suffix in TEXT_TYPES else ""))

    def read_json(self):
        """届いた内容。大きさや形が違えばValueError。"""
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= MAX_BODY_BYTES or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            raise ValueError
        body = json.loads(self.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError
        return body

    def do_POST(self):
        if not self.valid_host():
            return self.send(403, {"message": "接続先を確認してください。"})
        origin = self.headers.get("Origin")
        if origin and origin != "http://" + self.headers.get("Host", ""):
            return self.send(403, {"message": "この画面から操作してください。"})
        try:
            body = self.read_json()
        except ValueError:
            return self.send(400, {"message": "入力を確認してください。"})
        with self.server.state_lock:
            session = self.session()
            if not session or not secrets.compare_digest(self.headers.get("X-CSRF-Token", ""), session["csrf"]):
                return self.send(403, {"message": "画面を読み込み直してください。"})
            if self.path not in ("/api/ask", "/api/reset", "/api/cancel"):
                return self.send(404, {"message": "操作が見つかりません。"})
            if self.path == "/api/cancel":
                return self.send(200, {"canceled": self.server.cancel(session, body.get("id"))})
            if session["job"] and not session["job"].get("done"):
                return self.send(409, {"message": "前の質問の返事を作っています。終わってから送ってください。"})
            if self.path == "/api/reset":
                session.update(subject=None, job=None, history=[])
                return self.send(200, {"ok": True})
            return self.start_job(session, body.get("question"))

    def start_job(self, session, question):
        if not isinstance(question, str) or not 1 <= len(question.strip()) <= 300:
            return self.send(400, {"message": "質問は1〜300文字で入力してください。"})
        question, job_id = question.strip(), secrets.token_urlsafe(24)
        if not self.server.jobs.try_enter(job_id):
            return self.send(429, {"message": "質問が混み合っています。少し待ってから、もう一度送ってください。"})
        session["job"] = {"id": job_id, "question": question, "done": False, "progress": "質問を送ったよ…", "version": 0}
        threading.Thread(target=self.server.run_job, args=(session, question), daemon=True).start()
        return self.send(202, {"id": job_id})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--frontend-dir", type=Path, required=True)
    parser.add_argument("--per-key-concurrency", type=int, default=2, help="1本のキーで同時に送るAPI呼び出しの上限")
    parser.add_argument("--workers", type=int, default=None, help="同時に回答する質問数（既定：キー本数×per-key-concurrency）")
    parser.add_argument("--max-waiting", type=int, default=16, help="順番待ちにできる質問数。超えたら429を返す")
    args = parser.parse_args()
    sys.path.insert(0, str(args.project_root))
    from key_pool import KeyPool
    from sarashina import RagError, read_api_keys
    try:
        keys = read_api_keys(root=args.project_root)
        if not keys:
            raise RagError("env.localにAPIキーを設定してください。")
        if not (args.frontend_dir / "index.html").is_file():
            raise RagError("フロントをビルドしてください。")
        pool = KeyPool(keys, per_key_limit=max(1, args.per_key_concurrency))
        server = ChatServer(("127.0.0.1", args.port), args.project_root, args.frontend_dir,
                            pool=pool, workers=args.workers, max_waiting=args.max_waiting)
    except (RagError, OSError):
        print("起動できませんでした。env.localの設定と、同じポートで起動中の画面がないか確認してください。")
        return 1
    print(f"富樫家通チャット：http://127.0.0.1:{server.server_port}\n"
          f"APIキー{len(pool)}本／同時回答{server.jobs.workers}件／順番待ち最大{server.jobs.max_waiting}件\n"
          "終了するには、このターミナルでCtrl+Cを押してください。", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
