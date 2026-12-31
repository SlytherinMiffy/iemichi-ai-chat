"""Sarashinaへの通信をまとめる。APIキーはenv.localまたは環境変数から読む。"""

from http.client import HTTPException
import json
import math
import os
from pathlib import Path
import re
from time import monotonic, perf_counter, sleep

from connections import KeepAlive


EMBEDDING_MODEL = "sarashina3-embedding"
CHAT_MODEL = "sarashina3-nano"  # 速いモデル
THINKING_MODEL = "sarashina3.2-mini-thinking"  # くわしいモデル
GUARD_MODEL = "sarashina3-guard"  # 安全確認用のモデル
SERVICE = KeepAlive("api.sarashina.ai", timeout=45, idle_seconds=120)  # 170秒あけても使えた（12月26日）


class RagError(Exception):
    """利用者に表示してよい、キーや内部情報を含まないエラー。"""


_KEY_NAME = r"SARASHINA_API_KEY(?:S|_\d+)?"


def _env_local_entries(root=None):
    """env.localの SARASHINA_API_KEY / SARASHINA_API_KEY_2 … / SARASHINA_API_KEYS を順に返す。"""
    folder = Path(__file__).resolve().parent if root is None else Path(root)
    path = folder / "env.local"
    if not path.exists():
        return []
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        raise RagError(
            "env.localを読み取れません。UTF-8のテキストファイルとして保存してください。") from None
    entries = []
    for line in lines:
        match = re.fullmatch(
            r"\s*(?:export\s+)?(" + _KEY_NAME + r")\s*=\s*(.*?)\s*", line)
        if not match:
            if line.strip().startswith("SARASHINA_API_KEY") and "=" not in line:
                raise RagError(
                    "env.localにはSARASHINA_API_KEY=の右側にキーを書いてください。")
            continue
        name, value = match.groups()
        if value.startswith(('"', "'")):
            quoted = re.fullmatch(r'''(["'])(.*?)\1\s*(?:#.*)?''', value)
            if not quoted:
                raise RagError("env.localのAPIキーを囲む引用符を確認してください。")
            value = quoted.group(2)
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
        entries.append((name, value.strip()))
    return entries


def read_api_key(root=None):
    """env.localのキーを優先する。値を表示せず、環境変数も書き換えない。"""
    value = ""
    for name, item in _env_local_entries(root):
        if name == "SARASHINA_API_KEY":
            value = item
    if value:
        return value
    return os.environ.get("SARASHINA_API_KEY", "").strip()


def _ordered_keys(entries):
    def order(name):
        if name == "SARASHINA_API_KEY":
            return (0, 0)
        if name == "SARASHINA_API_KEYS":
            return (2, 0)
        return (1, int(name.rsplit("_", 1)[1]))
    keys = []
    for name, value in sorted(entries, key=lambda e: order(e[0])):
        parts = value.split(",") if name == "SARASHINA_API_KEYS" else [value]
        for part in parts:
            part = part.strip()
            if part and part not in keys:
                keys.append(part)
    return keys


def read_api_keys(root=None):
    """複数のキーを読む。env.localにあればそれを使い、なければ環境変数を使う。

    書き方（どれを混ぜてもよい）:
        SARASHINA_API_KEY=1本目
        SARASHINA_API_KEY_2=2本目
        SARASHINA_API_KEY_3=3本目
        SARASHINA_API_KEYS=4本目,5本目
    """
    keys = _ordered_keys(_env_local_entries(root))
    if keys:
        return keys
    names = [n for n in os.environ if re.fullmatch(_KEY_NAME, n)]
    return _ordered_keys([(n, os.environ.get(n, "")) for n in names])


# 待っているあいだに画面へ出す、今していること。ここにない短い確認では、前の文をそのままにする。
READING, CHECKING, THINKING = ("質問を読んでいるよ…", "書いてあることと合っているか、確かめているよ…", "話すことを考えているよ…")
STAGES = {"topic": READING, "how": READING, "question_route_and_answer": READING,
          "history_answer": "昔の本や資料を読んでいるよ…", "history_answer_review": CHECKING, "support_check": CHECKING,
          "web_check": CHECKING, "voice": THINKING, "chat": THINKING, "general_answer": THINKING, "web_answer": "見つけたページを読んでいるよ…",
          "voice_check": "まちがいがないか、見直しているよ…"}
CROWDED = "いま混み合っているよ。もう少し待ってね…"  # 1分あたりの上限に当たり、次の枠を待つとき

TEXT, INTEGER, BOOLEAN = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}


def json_object(**properties):
    """書かせる項目を並べた、JSONの形。項目は渡した順に、すべて書かせる。"""
    return {"type": "object", "additionalProperties": False, "required": list(properties), "properties": properties}


def json_list(items):
    return {"type": "array", "items": items}


def json_format(name, schema):
    return {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}}


def ask_json(client, model, system, request, name, schema, **options):
    """systemの指示とrequest（辞書）を渡し、schemaの形のJSONを受け取る。読めない返事はValueError。"""
    return json.loads(client.completion(model, [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(request, ensure_ascii=False)},
    ], response_format=json_format(name, schema), **options))


class _RateLimited(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after


class _Unauthorized(Exception):
    pass


class _Transient(Exception):
    """接続失敗・タイムアウト・サーバー側の一時的な障害。少し待てば成功しうる。"""

    def __init__(self, message):
        self.message = message


def _rate_limit_error(wait):
    hint = f"{int(wait)}秒後に" if wait else "時間を置いて"
    return RagError(
        f"APIの利用上限です。{hint}もう一度実行してください。途中の検索用データは保存されています。")


class Sarashina:
    # キープール使用時、空きキーを待つ最長秒数。上限の枠は1分ごとに切り替わるので、それより少し長くする。
    POOL_WAIT_SECONDS = 75.0
    # 一時的な通信障害の再試行までの待ち時間（秒）。回数＝要素数。
    RETRY_DELAYS = (1.0, 3.0)

    def __init__(self, api_key=None, pool=None):
        """api_key: 1本のキーで使う（従来通り）。pool: KeyPoolで複数キーを分散して使う。"""
        self.pool = pool
        if pool is None:
            self.key = (read_api_key() if api_key is None else api_key).strip()
            if not self.key:
                raise RagError(
                    "APIキーが未設定です。env.localのSARASHINA_API_KEY=の右側にキーを貼り付けて保存してください。")
        else:
            self.key = None  # 呼び出しごとにプールから借りる
        self.progress = None
        self.call_metrics = []

    def _send(self, key, endpoint, payload):
        try:
            status, headers, body = SERVICE.post(
                "/v1/" + endpoint, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                {"Authorization": "Bearer " + key, "Content-Type": "application/json",
                 "User-Agent": "EducationalChatPrototype/1.0"})
        except (OSError, HTTPException):
            raise _Transient(
                "Sarashinaに接続できませんでした。接続状態を確認し、時間を置いて再試行してください。") from None
        if status == 401:
            raise _Unauthorized()
        if status == 429:
            wait = headers.get("Retry-After", "")
            raise _RateLimited(int(wait) if wait.isdigit() else None)
        if not 200 <= status < 300:
            message = f"Sarashinaとの通信に失敗しました（HTTP {status}）。"
            raise _Transient(message) if status in (500, 502, 503, 504) else RagError(message)
        try:
            return json.loads(body)
        except ValueError:
            raise RagError("Sarashinaから読めない形式の応答が届きました。") from None

    def request(self, endpoint, payload):
        for delay in (*self.RETRY_DELAYS, None):
            try:
                return self._request_once(endpoint, payload)
            except _Transient as exc:
                if delay is None:
                    raise RagError(exc.message) from None
                sleep(delay)

    def _request_once(self, endpoint, payload):
        if self.pool is None:
            try:
                return self._send(self.key, endpoint, payload)
            except _Unauthorized:
                raise RagError("APIキーを確認してください。Sarashinaの認証に失敗しました。") from None
            except _RateLimited as exc:
                raise _rate_limit_error(exc.retry_after) from None
        return self._request_with_pool(endpoint, payload)

    def _request_with_pool(self, endpoint, payload):
        """429を受けたら、別のキーで送り直す。どのキーも上限なら、次の枠になるまで待って送り直す。"""
        from key_pool import NoKeyAvailable
        model, deadline = payload.get("model"), monotonic() + self.POOL_WAIT_SECONDS
        while True:
            if self.progress and self.pool.crowded(model):
                self.progress(CROWDED)
            try:
                lease = self.pool.acquire(deadline - monotonic(), model)
            except NoKeyAvailable as exc:
                if exc.reason == "disabled":
                    raise RagError("APIキーを確認してください。Sarashinaの認証に失敗しました。") from None
                if exc.reason == "busy":
                    raise RagError("混み合っています。少し待って、もう一度試してください。") from None
                raise _rate_limit_error(exc.wait_seconds) from None
            with lease:
                try:
                    return self._send(lease.value, endpoint, payload)
                except _RateLimited as exc:
                    lease.cooldown(exc.retry_after)
                except _Unauthorized:
                    lease.disable()

    def completion(self, model, messages, **options):
        if model == THINKING_MODEL:
            options.setdefault("reasoning_effort", "low")
        schema_name = options.get("response_format", {}).get(
            "json_schema", {}).get("name")
        if self.progress and schema_name in STAGES:
            self.progress(STAGES[schema_name])
        indexed = model == CHAT_MODEL and schema_name in (
            "history_answer", "history_answer_review")
        if indexed:
            from evidence_transport import encode_request
            messages, schema, references, is_review = encode_request(
                messages, schema_name)
            options = {**options, "response_format": json_format(schema_name, schema)}
        started = perf_counter()
        succeeded = False
        try:
            result = self.request(
                "chat/completions", {"model": model, "messages": messages, **options})
            succeeded = True
        finally:
            self.call_metrics.append({"model": model, "schema": schema_name,
                                      "seconds": round(perf_counter() - started, 3), "received": succeeded})
            # 質問本文やキーを記録しない。長時間起動しても履歴が増え続けない。
            del self.call_metrics[:-32]
        try:
            choice = result["choices"][0]
            if choice["finish_reason"] != "stop":
                raise RagError("AIの応答が途中で終了しました。回答は表示しません。")
            content = choice["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError
            if indexed:
                from evidence_transport import decode_answer
                content = decode_answer(content, references, is_review)
            return content
        except (KeyError, IndexError, TypeError, ValueError):
            raise RagError("AIの応答を確認できませんでした。回答は表示しません。") from None

    def embed(self, text, task_type):
        result = self.request("embeddings", {
            "model": EMBEDDING_MODEL, "input": text, "task_type": task_type,
        })
        try:
            vector = result["data"][0]["embedding"]
            if (not isinstance(vector, list) or len(vector) != 1536
                    or not all(type(x) in (int, float) and math.isfinite(x) for x in vector)
                    or not any(vector)):
                raise ValueError
            return vector
        except (KeyError, IndexError, TypeError, ValueError):
            raise RagError("検索用の数値を正しく受け取れませんでした。") from None

    def guard(self, text):
        result = self.completion(
            GUARD_MODEL, [{"role": "user", "content": text}], max_completion_tokens=128).strip()
        if result == "安全":
            return True
        if result == "有害" or result.startswith("有害\n"):
            return False
        raise RagError("安全性の確認結果を読み取れませんでした。処理を停止します。")

    def rerank(self, question, records):
        result = self.request("rerank", {
            "model": "sarashina3-rerank", "query": question,
            "documents": [r["title"] + "\n" + r["text"] for r in records],
            "task_type": "GENERAL_QA",
        })
        try:
            ranked = result["data"][0]["result"]
            ids = [row["document_id"] for row in ranked]
            if any(type(i) is not int for i in ids) or set(ids) != set(range(len(records))) or len(ids) != len(records):
                raise ValueError
            if any(type(row["score"]) not in (int, float) or not math.isfinite(row["score"]) for row in ranked):
                raise ValueError
            return [records[i] for i in ids]
        except (KeyError, IndexError, TypeError, ValueError):
            raise RagError("検索結果の並べ替えに失敗しました。") from None
