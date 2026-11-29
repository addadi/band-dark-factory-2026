"""§2: a restart that gives the process no chance to shut down (SIGKILL) while 50 requests are in flight;
every response the service has sent stays true after it (§10 replay of every one, §6 every accepted order)."""
import http.client
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest

STAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 19280 + os.getpid() % 10


def call(method, path, body=None, token=None, key=None, timeout=10):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=timeout)
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    if key:
        h["Idempotency-Key"] = key
    c.request(method, path, body=None if body is None else json.dumps(body), headers=h)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, (json.loads(data) if data else None)


def seed(n_rest=30, n_cour=20, n_cust=50):
    rnd = random.Random(7)
    loc = lambda: {"x": rnd.randrange(400), "y": rnd.randrange(400)}  # noqa: E731
    return {
        "restaurants": [{"restaurant_id": f"r{i}", "location": loc(), "prep_seconds": 300} for i in range(n_rest)],
        "couriers": [{"courier_id": f"c{i}", "location": loc(), "token": f"k{i}"} for i in range(n_cour)],
        "customers": [{"customer_id": f"u{i}", "token": f"t{i}"} for i in range(n_cust)],
        "ops_token": "op",
    }


class KillNine(unittest.TestCase):
    def start(self):
        env = dict(os.environ, PORT=str(PORT), DATA_DIR=self.dir)
        self.p = subprocess.Popen([sys.executable, "-m", "app.server"], cwd=STAGE, env=env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0 = time.time()
        while time.time() - t0 < 30:
            try:
                if call("GET", "/health", timeout=1)[0] == 200:
                    return
            except OSError:
                time.sleep(0.05)
        self.fail("not healthy within 30 s")

    def setUp(self):
        os.makedirs("/var/tmp/dx-builder-a", exist_ok=True)
        self.dir = tempfile.mkdtemp(prefix="kill-", dir="/var/tmp/dx-builder-a")
        self.start()

    def tearDown(self):
        if self.p.poll() is None:
            self.p.kill()
            self.p.wait()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_kill_with_50_in_flight(self):
        self.assertEqual(call("POST", "/_test/reset", seed())[0], 204)
        sent = []  # (method, path, body, token, key, status, response) — every response received
        lock = threading.Lock()
        stop = threading.Event()
        clock = [0]

        def worker(i):
            rnd = random.Random(i)
            n = 0
            while not stop.is_set():
                n += 1
                with lock:
                    clock[0] += 1
                    at = clock[0]
                if i == 0:
                    req = ("POST", "/ticks", {"at": at}, "op", f"tick-{n}")
                else:
                    req = ("POST", "/orders", {"restaurant_id": f"r{rnd.randrange(30)}",
                                               "dropoff": {"x": rnd.randrange(400), "y": rnd.randrange(400)},
                                               "price": rnd.randrange(1000, 100001), "at": at},
                           f"t{i}", f"o-{i}-{n}")
                try:
                    status, resp = call(*req)
                except OSError:
                    return  # the kill cut this one: no response was sent
                with lock:
                    sent.append(req + (status, resp))

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(50)]
        for t in threads:
            t.start()
        time.sleep(1.5)
        self.p.send_signal(signal.SIGKILL)  # no chance to shut down
        self.p.wait()
        stop.set()
        for t in threads:
            t.join()
        self.assertGreater(len(sent), 100)
        print(f"\n{len(sent)} responses before SIGKILL; {sum(1 for s in sent if s[5] == 201)} orders accepted", file=sys.stderr)
        self.start()

        created = 0
        for method, path, body, token, key, status, resp in sent:
            self.assertEqual(call(method, path, body, token, key), (status, resp), (path, key))
            if status == 201:
                created += 1
                o = resp["order"]
                got = call("GET", "/orders/" + o["order_id"], token="op")[1]
                for f in ("order_id", "customer_id", "restaurant_id", "dropoff", "price", "placed_at", "ready_at",
                          "promised_by"):
                    self.assertEqual(got[f], o[f])
        orders = []
        after = None
        while True:
            q = "/orders?limit=200" + (f"&after={after}" if after else "")
            page = call("GET", q, token="op")[1]
            orders += page["orders"]
            if not page["has_more"]:
                break
            after = page["orders"][-1]["order_id"]
        self.assertGreaterEqual(len(orders), created)
        self.assertEqual(len({o["order_id"] for o in orders}), len(orders))
        oks = [s for s in sent if s[5] in (200, 201)]
        top = max(s[2]["at"] for s in oks)
        self.assertGreaterEqual(call("GET", "/summary", token="op")[1]["at"], top)


if __name__ == "__main__":
    unittest.main()
