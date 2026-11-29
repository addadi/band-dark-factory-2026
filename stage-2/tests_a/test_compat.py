"""Upgrades + compatibility slice: the accepted stage-1 build (5c2b1d3) plays part of a day, including a refusal, a
stale_time refusal and a retried key; its export is imported into stage 2, which then
- repeats every earlier key and returns the stage-1 response byte for byte (§10, Upgrades);
- continues the day: reports for in-flight orders, ticks, new orders, with valid routes and §9/Shared-travel pay.
Stage 1 is never edited: it is extracted with `git archive` into a scratch directory."""
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from .helpers import Svc

ACCEPTED_STAGE1 = "5c2b1d3265c9b1f81c399a2fab3b468592eedf9d"
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
S1_PORT = 19290 + os.getpid() % 5


def raw_call(port, method, path, body=None, token=None, key=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    if key:
        h["Idempotency-Key"] = key
    c.request(method, path, body=None if body is None else json.dumps(body), headers=h)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, data


RESET = {
    # r1 next to c1/c2; r2 far from every courier (its orders are refused: impossible to deliver in time)
    "restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 10}, "prep_seconds": 300},
                    {"restaurant_id": "r2", "location": {"x": 399, "y": 399}, "prep_seconds": 60},
                    {"restaurant_id": "r3", "location": {"x": 200, "y": 200}, "prep_seconds": 300}],
    "couriers": [{"courier_id": "c1", "location": {"x": 10, "y": 12}, "token": "k1"},
                 {"courier_id": "c2", "location": {"x": 200, "y": 202}, "token": "k2"}],
    "customers": [{"customer_id": "u1", "token": "t1"}, {"customer_id": "u2", "token": "t2"}],
    "ops_token": "op",
}


def order_body(rid, x, y, price, at):
    return {"restaurant_id": rid, "dropoff": {"x": x, "y": y}, "price": price, "at": at}


@unittest.skipUnless(shutil.which("git") and os.path.isdir(os.path.join(REPO, ".git")), "needs the result repository")
class Compat(unittest.TestCase):
    def setUp(self):
        os.makedirs("/var/tmp/dx-builder-a", exist_ok=True)
        self.tmp = tempfile.mkdtemp(prefix="compat-", dir="/var/tmp/dx-builder-a")
        arch = subprocess.run(["git", "-C", REPO, "archive", ACCEPTED_STAGE1, "stage-1"], check=True,
                              capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", self.tmp], input=arch, check=True)
        env = dict(os.environ, PORT=str(S1_PORT), DATA_DIR=os.path.join(self.tmp, "data"))
        self.s1 = subprocess.Popen([sys.executable, "-m", "app.server"], cwd=os.path.join(self.tmp, "stage-1"),
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(300):
            try:
                if raw_call(S1_PORT, "GET", "/health")[0] == 200:
                    break
            except OSError:
                time.sleep(0.05)
        self.s2 = None

    def tearDown(self):
        self.s1.kill()
        self.s1.wait()
        if self.s2:
            self.s2.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_stage1_export_continues_in_stage2(self):
        P = S1_PORT
        self.assertEqual(raw_call(P, "POST", "/_test/reset", RESET)[0], 204)
        sent = []  # (method, path, body, token, key, status, raw bytes)

        def s1(method, path, body, token, key):
            st, data = raw_call(P, method, path, body, token, key)
            sent.append((method, path, body, token, key, st, data))
            return st, json.loads(data)

        st, a = s1("POST", "/orders", order_body("r1", 15, 15, 9000, 100), "t1", "a")
        self.assertEqual(st, 201)
        oa = a["order"]["order_id"]
        st, b = s1("POST", "/orders", order_body("r3", 210, 210, 7000, 110), "t2", "b")
        self.assertEqual(st, 201)
        ob = b["order"]["order_id"]
        st, c = s1("POST", "/orders", order_body("r1", 15, 35, 5000, 120), "t1", "c")  # queued behind oa on c1
        self.assertEqual(st, 201)
        oc = c["order"]["order_id"]
        st, r = s1("POST", "/orders", order_body("r2", 0, 0, 5000, 130), "t1", "refused")
        self.assertEqual((st, r["error"]["code"]), (409, "no_capacity"))
        self.assertEqual(s1("POST", "/orders", order_body("r1", 15, 15, 9000, 100), "t1", "a")[0], 201)  # retry
        held = {d["order_id"]: d["courier_id"] for d in a["dispatches"] + b["dispatches"]}
        self.assertEqual(set(held), {oa, ob})
        # the courier of oa picks it up (stage 1: courier at the restaurant afterwards)
        ca = held[oa]
        st, _ = s1("POST", f"/couriers/{ca}/reports", {"event": "picked_up", "order_id": oa, "at": 400},
                   "k" + ca[1:], "p1")
        self.assertEqual(st, 200)
        st, t = s1("POST", "/ticks", {"at": 420}, "op", "t420")
        self.assertEqual(st, 200)
        st, stale = s1("POST", "/ticks", {"at": 10}, "op", "stale")
        self.assertEqual((st, stale["error"]["code"]), (409, "stale_time"))
        st, doc = raw_call(P, "GET", "/_test/export")
        self.assertEqual(st, 200)
        doc = json.loads(doc)
        self.assertEqual(doc["version"], 1)

        # ---- stage 2 imports the stage-1 document -------------------------------------------------
        self.s2 = Svc()
        Q = self.s2.port
        self.assertEqual(raw_call(Q, "POST", "/_test/import", doc)[0], 204)
        for method, path, body, token, key, st1, data1 in sent:  # every earlier key: same status, same bytes
            self.assertEqual(raw_call(Q, method, path, body, token, key), (st1, data1), (path, key))
        st, stale2 = raw_call(Q, "POST", "/ticks", {"at": 419}, "op", "new-stale")
        self.assertEqual(st, 409)  # highest accepted at travelled (420)

        couriers = {c["courier_id"]: c for c in json.loads(raw_call(Q, "GET", "/couriers", token="op")[1])["couriers"]}
        cb = held[ob]
        self.assertEqual(couriers[ca]["capacity"], 1)
        self.assertEqual(couriers[ca]["order_ids"], [oa])
        self.assertEqual(couriers[ca]["route"], [{"order_id": oa, "action": "dropoff"}])
        self.assertEqual((couriers[ca]["status"], couriers[ca]["order_id"]), ("to_dropoff", oa))
        self.assertEqual(couriers[cb]["route"], [{"order_id": ob, "action": "pickup"},
                                                 {"order_id": ob, "action": "dropoff"}])
        self.assertEqual(json.loads(raw_call(Q, "GET", f"/orders/{oc}", token="op")[1])["status"], "placed")

        # ---- the day continues ----------------------------------------------------------------------
        def rep(cid, event, oid, at, key):
            st, data = raw_call(Q, "POST", f"/couriers/{cid}/reports", {"event": event, "order_id": oid, "at": at},
                                "k" + cid[1:], key)
            self.assertEqual(st, 200, data)
            return json.loads(data)

        d1 = rep(ca, "delivered", oa, 900, "d-a")
        self.assertEqual(set(d1), {"courier", "dispatches", "routes"})
        rep(cb, "picked_up", ob, 900, "p-b")
        d2 = rep(cb, "delivered", ob, 1500, "d-b")
        # the stage-1 queued order (oc) is dispatched by the policy (adopted queue), not left for the guard
        dispatched = [d["order_id"] for d in d1["dispatches"] + d2["dispatches"]]
        tick = json.loads(raw_call(Q, "POST", "/ticks", {"at": 1560}, "op", "t1560")[1])
        dispatched += [d["order_id"] for d in tick["dispatches"]]
        self.assertIn(oc, dispatched)
        # new orders after the upgrade
        st, n1 = raw_call(Q, "POST", "/orders", order_body("r1", 20, 25, 6000, 1600), "t2", "n1")
        self.assertEqual(st, 201, n1)
        self.assertIn("routes", json.loads(n1))

        # pay: one order on board for its whole drop-off leg → 600 + 10 × blocks(restaurant, dropoff), capped (§9)
        ledger = {e["order_id"]: e for e in json.loads(raw_call(Q, "GET", "/ledger", token="op")[1])["entries"]}
        for oid, (rx, ry, x, y, price) in ((oa, (10, 10, 15, 15, 9000)), (ob, (200, 200, 210, 210, 7000))):
            blocks = abs(rx - x) + abs(ry - y)
            rest = price * 70 // 100
            self.assertEqual(ledger[oid]["restaurant"], rest)
            self.assertEqual(ledger[oid]["courier"], min(600 + 10 * blocks, price - rest), oid)
            self.assertEqual(ledger[oid]["platform"], price - rest - ledger[oid]["courier"])
        # every route valid for the held orders
        for c in json.loads(raw_call(Q, "GET", "/couriers", token="op")[1])["couriers"]:
            need = []
            for oid in c["order_ids"]:
                o = json.loads(raw_call(Q, "GET", f"/orders/{oid}", token="op")[1])
                need += ([(oid, "pickup")] if o["status"] == "dispatched" else []) + [(oid, "dropoff")]
            got = [(s["order_id"], s["action"]) for s in c["route"]]
            self.assertEqual(sorted(got), sorted(need), c)
            for oid, act in got:
                if act == "pickup":
                    self.assertLess(got.index((oid, "pickup")), got.index((oid, "dropoff")))
        summary = json.loads(raw_call(Q, "GET", "/summary", token="op")[1])
        self.assertEqual(summary["delivered"], 2)
        self.assertEqual(summary["at"], 1600)


if __name__ == "__main__":
    unittest.main()
