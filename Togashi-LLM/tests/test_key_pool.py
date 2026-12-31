from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from key_pool import KeyPool, NoKeyAvailable
from sarashina import CROWDED, RagError, Sarashina, _RateLimited, _Unauthorized, read_api_key, read_api_keys
from app_server import JobQueue


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class ReadKeysTests(unittest.TestCase):
    def test_multiple_names_order_and_dedupe(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "env.local").write_text(
                "SARASHINA_API_KEYS=k4, k5,k1\nSARASHINA_API_KEY_3=k3\n"
                "SARASHINA_API_KEY_2=k2\nSARASHINA_API_KEY=k1\nSARASHINA_API_KEY_4=\n",
                encoding="utf-8")
            self.assertEqual(read_api_keys(folder), ["k1", "k2", "k3", "k4", "k5"])
            # 従来の1本読みは影響を受けない
            self.assertEqual(read_api_key(folder), "k1")

    def test_environment_fallback(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
                "os.environ", {"SARASHINA_API_KEY": "e1", "SARASHINA_API_KEY_2": "e2"}, clear=True):
            self.assertEqual(read_api_keys(folder), ["e1", "e2"])


class KeyPoolTests(unittest.TestCase):
    def test_spreads_load_and_respects_limit(self):
        pool = KeyPool(["a", "b"], per_key_limit=1)
        first, second = pool.acquire(), pool.acquire()
        self.assertEqual({first.value, second.value}, {"a", "b"})
        with self.assertRaises(NoKeyAvailable) as error:
            pool.acquire(timeout=0.05)
        self.assertEqual(error.exception.reason, "busy")
        first.release()
        self.assertEqual(pool.acquire(timeout=0.05).value, first.value)

    def test_waiting_thread_gets_released_key(self):
        pool = KeyPool(["a"], per_key_limit=1)
        lease = pool.acquire()
        got = []
        worker = threading.Thread(target=lambda: got.append(pool.acquire(timeout=2).value))
        worker.start()
        lease.release()
        worker.join(3)
        self.assertEqual(got, ["a"])

    def test_cooldown_and_disable(self):
        clock = FakeClock()
        pool = KeyPool(["a", "b"], per_key_limit=1, clock=clock)
        with pool.acquire() as lease:
            lease.cooldown(10)
            cooled = lease.value
        other = pool.acquire(timeout=0)
        self.assertNotEqual(other.value, cooled)
        other.disable()
        other.release()
        with self.assertRaises(NoKeyAvailable) as error:
            pool.acquire(timeout=0)
        self.assertEqual(error.exception.reason, "cooldown")
        clock.now = 11
        self.assertEqual(pool.acquire(timeout=0).value, cooled)

    def test_a_limit_rests_only_the_model_that_reached_it(self):
        clock = FakeClock()
        pool = KeyPool(["a"], clock=clock)
        with pool.acquire(model="slow") as lease:
            lease.cooldown(10)
        pool.acquire(timeout=0, model="fast").release()
        with self.assertRaises(NoKeyAvailable) as error:
            pool.acquire(timeout=0, model="slow")
        self.assertEqual((error.exception.reason, error.exception.wait_seconds), ("cooldown", 10))
        self.assertEqual(pool.status()[0]["cooldown_seconds"], 10)
        clock.now = 10
        pool.acquire(timeout=0, model="slow").release()

    def test_status_never_contains_key_values(self):
        pool = KeyPool(["secret-value-1", "secret-value-2"])
        self.assertNotIn("secret-value", repr(pool.status()))


class PoolFailoverTests(unittest.TestCase):
    def test_rate_limited_key_fails_over_to_next(self):
        pool = KeyPool(["a", "b"], per_key_limit=1)
        client = Sarashina(pool=pool)
        sent = []

        def send(key, endpoint, payload):
            sent.append(key)
            if key == sent[0]:
                raise _RateLimited(20)
            return {"ok": True}

        with patch.object(client, "_send", side_effect=send):
            self.assertEqual(client.request("x", {}), {"ok": True})
        self.assertEqual(len(set(sent)), 2)
        self.assertEqual(sum(k["rate_limited"] for k in pool.status()), 1)

    def test_the_only_key_waits_for_the_next_window(self):
        client = Sarashina(pool=KeyPool(["a"]))
        told = []
        client.progress = told.append
        with patch.object(client, "_send", side_effect=[_RateLimited(1), {"ok": True}]) as send:
            self.assertEqual(client.request("x", {"model": "slow"}), {"ok": True})
        self.assertEqual((send.call_count, told), (2, [CROWDED]))

    def test_nobody_is_told_to_wait_while_another_key_can_answer(self):
        client = Sarashina(pool=KeyPool(["a", "b"]))
        client.progress = self.fail
        with patch.object(client, "_send", side_effect=[_RateLimited(20), {"ok": True}]):
            self.assertEqual(client.request("x", {"model": "slow"}), {"ok": True})

    def test_all_rate_limited_reports_limit(self):
        client = Sarashina(pool=KeyPool(["a", "b"]))
        client.POOL_WAIT_SECONDS = 0
        with patch.object(client, "_send", side_effect=_RateLimited(5)):
            with self.assertRaises(RagError) as error:
                client.request("x", {})
        self.assertIn("利用上限", str(error.exception))

    def test_all_unauthorized_reports_auth(self):
        client = Sarashina(pool=KeyPool(["a", "b"]))
        with patch.object(client, "_send", side_effect=_Unauthorized()):
            with self.assertRaises(RagError) as error:
                client.request("x", {})
        self.assertIn("APIキーを確認", str(error.exception))
        with patch.object(client, "_send", return_value={}):
            with self.assertRaises(RagError):
                client.request("x", {})  # 無効化済みのキーは使わない


class JobQueueTests(unittest.TestCase):
    def test_limits_and_fifo(self):
        queue = JobQueue(workers=1, max_waiting=1)
        self.assertTrue(queue.try_enter("j1"))
        self.assertTrue(queue.try_enter("j2"))
        self.assertFalse(queue.try_enter("j3"))
        queue.wait_turn("j1", lambda ahead: None)
        waits, order = [], []
        worker = threading.Thread(target=lambda: (queue.wait_turn("j2", waits.append), order.append("j2")))
        worker.start()
        worker.join(0.3)
        self.assertEqual(order, [])
        self.assertEqual(waits, [0])
        queue.leave()
        worker.join(3)
        self.assertEqual(order, ["j2"])
        self.assertEqual(queue.status()["running"], 1)


if __name__ == "__main__":
    unittest.main()
