"""複数のAPIキーを順番に貸し出し、同時の質問を分散させる。

- キーごとに同時に使える数（per_key_limit）を決め、空いているキーの中で
  使用中の数が最も少ないものを貸し出す。
- 429（利用上限）を受けたキーは、そのモデルだけを Retry-After の秒数だけ休ませる。上限はモデルごとに数えられるため、
  ほかのモデルには使い続ける。空いた別のキーがなければ、acquire が休みの終わりまで待つ。
- 401（認証失敗）のキーは、そのサーバーの起動中は使わない。
- キーの値は表示・記録しない。状態の確認では「キー1」などの番号だけを返す。
"""

import threading
from time import monotonic


class NoKeyAvailable(Exception):
    """待っても貸し出せるキーがなかった。"""

    def __init__(self, reason, wait_seconds=None):
        super().__init__(reason)
        self.reason = reason            # "busy" / "cooldown" / "disabled"
        self.wait_seconds = wait_seconds


class _Key:
    __slots__ = ("value", "label", "in_flight", "resting", "disabled", "used", "limited")

    def __init__(self, value, label):
        self.value = value
        self.label = label
        self.in_flight = 0
        self.resting = {}  # モデル: 休ませる期限
        self.disabled = False
        self.used = 0
        self.limited = 0


class KeyLease:
    """貸し出し中のキー。with文で使い、終わったら自動で返す。"""

    def __init__(self, pool, key, model):
        self._pool = pool
        self._key = key
        self._model = model
        self._released = False

    @property
    def value(self):
        return self._key.value

    @property
    def label(self):
        return self._key.label

    def cooldown(self, seconds):
        self._pool._cooldown(self._key, self._model, seconds)

    def disable(self):
        self._pool._disable(self._key)

    def release(self):
        if not self._released:
            self._released = True
            self._pool._release(self._key)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()
        return False


class KeyPool:
    DEFAULT_COOLDOWN = 30.0

    def __init__(self, keys, per_key_limit=2, clock=monotonic):
        unique = []
        for key in keys:
            key = (key or "").strip()
            if key and key not in unique:
                unique.append(key)
        if not unique:
            raise ValueError("キーがありません。")
        if per_key_limit < 1:
            raise ValueError("per_key_limitは1以上にしてください。")
        self._keys = [_Key(value, f"キー{i}") for i, value in enumerate(unique, 1)]
        self.per_key_limit = per_key_limit
        self._clock = clock
        self._cond = threading.Condition()
        self._next = 0  # 同じ空き具合なら順番に回す

    def __len__(self):
        return len(self._keys)

    @property
    def capacity(self):
        """同時に送れるAPI呼び出しの上限。"""
        return len(self._keys) * self.per_key_limit

    def _pick(self, model):
        now = self._clock()
        best = None
        count = len(self._keys)
        for offset in range(count):
            key = self._keys[(self._next + offset) % count]
            if key.disabled or key.resting.get(model, 0.0) > now or key.in_flight >= self.per_key_limit:
                continue
            if best is None or key.in_flight < best.in_flight:
                best = key
        return best

    def _blocked_reason(self, model):
        usable = [k for k in self._keys if not k.disabled]
        if not usable:
            return "disabled", None
        wait = min(k.resting.get(model, 0.0) for k in usable) - self._clock()
        return ("cooldown", wait) if wait > 0 else ("busy", None)

    def crowded(self, model):
        """どのキーも上限で、modelに送るには次の枠を待つことになるか。"""
        with self._cond:
            return not self._pick(model) and self._blocked_reason(model)[0] == "cooldown"

    def acquire(self, timeout=60.0, model=None):
        """modelに送るためのキーを1つ借りる。timeout秒待っても空かなければ NoKeyAvailable。"""
        deadline = self._clock() + timeout
        with self._cond:
            while True:
                key = self._pick(model)
                if key:
                    key.in_flight += 1
                    key.used += 1
                    self._next = (self._keys.index(key) + 1) % len(self._keys)
                    return KeyLease(self, key, model)
                reason, wait = self._blocked_reason(model)
                remaining = deadline - self._clock()
                if reason == "disabled" or remaining <= 0:
                    raise NoKeyAvailable(reason, wait)
                if reason == "cooldown" and wait is not None and wait > remaining:
                    raise NoKeyAvailable(reason, wait)
                # 休止明けにも気づけるよう、最長1秒ごとに見直す。
                self._cond.wait(min(remaining, wait if wait else 1.0, 1.0))

    def _release(self, key):
        with self._cond:
            key.in_flight -= 1
            self._cond.notify_all()

    def _cooldown(self, key, model, seconds):
        # 0秒と言われても、すぐには送り直さない。
        seconds = self.DEFAULT_COOLDOWN if seconds is None else max(1.0, min(float(seconds), 600.0))
        with self._cond:
            key.limited += 1
            key.resting[model] = max(key.resting.get(model, 0.0), self._clock() + seconds)
            self._cond.notify_all()

    def _disable(self, key):
        with self._cond:
            key.disabled = True
            self._cond.notify_all()

    def status(self):
        """キーの値を含まない状態一覧。"""
        now = self._clock()
        with self._cond:
            return [{
                "label": k.label,
                "in_flight": k.in_flight,
                "used": k.used,
                "rate_limited": k.limited,
                "cooldown_seconds": round(max([now, *k.resting.values()]) - now, 1),
                "disabled": k.disabled,
            } for k in self._keys]
