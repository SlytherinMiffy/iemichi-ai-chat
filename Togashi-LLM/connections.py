"""外部のサービスとの通信で共通に使うもの。転送は追わず、同じ相手への接続は使い回す。"""

from http.client import BadStatusLine, HTTPSConnection
import ssl
import threading
from time import monotonic
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener, getproxies, proxy_bypass


class NoRedirect(HTTPRedirectHandler):
    # 認証ヘッダーや質問を、別の接続先へ送らない。
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class KeepAlive:
    """同じ相手へ何度もPOSTするとき、使い終わった接続を取っておいて次に使う。

    新しくつなぐと、1回ごとに約0.3秒余分にかかる。複数のスレッドから同時に使える。
    """

    def __init__(self, host, timeout, idle_seconds, connect=None):
        self.host, self.timeout, self.idle_seconds = host, timeout, idle_seconds
        self._connect = connect or self._open
        self._context = None
        self._idle = []  # （最後に使った時刻, 接続）。後ろほど新しい。
        self._lock = threading.Lock()

    def _open(self):
        if self._context is None:
            self._context = ssl.create_default_context()  # 証明書の読み込みは一度だけにする。
        return HTTPSConnection(self.host, timeout=self.timeout, context=self._context)

    def _take(self):
        """取っておいた接続のうち、いちばん新しいもの。なければNone。"""
        with self._lock:
            old = [item for item in self._idle if monotonic() - item[0] > self.idle_seconds]
            self._idle = [item for item in self._idle if item not in old]
            kept = self._idle.pop()[1] if self._idle else None
        for _, connection in old:
            connection.close()
        return kept

    def _exchange(self, connection, path, body, headers):
        try:
            connection.request("POST", path, body, headers)
            response = connection.getresponse()
            data = response.read()
        except BaseException:
            connection.close()
            raise
        if response.will_close:
            connection.close()
        else:
            with self._lock:
                self._idle.append((monotonic(), connection))
        return response.status, response.headers, data

    def post(self, path, body, headers):
        """（状態コード, ヘッダー, 本文）を返す。つながらないときはOSErrorかHTTPException。"""
        kept = self._take()
        if kept:
            try:
                return self._exchange(kept, path, body, headers)
            except (ConnectionError, ssl.SSLError, BadStatusLine):
                pass  # 休んでいるあいだに相手が閉じていた。つなぎ直して送る。
        if getproxies().get("https") and not proxy_bypass(self.host):
            return self._through_proxy(path, body, headers)
        return self._exchange(self._connect(), path, body, headers)

    def _through_proxy(self, path, body, headers):
        """学校などで代理サーバー（プロキシ）を通す設定のとき。接続の使い回しはしない。"""
        request = Request(f"https://{self.host}{path}", data=body, headers=headers, method="POST")
        try:
            with build_opener(NoRedirect()).open(request, timeout=self.timeout) as response:
                return response.status, response.headers, response.read()
        except HTTPError as error:
            with error:
                return error.code, error.headers, error.read()
