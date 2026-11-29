"""Upgrades + compatibility slice (stage 3): BOTH accepted earlier builds -- stage 1 (5c2b1d3) and stage 2
(2248b80) -- play part of a day, including a refusal, a stale_time refusal, a retried key and a courier mid-route
(stage 2: a multi-order route). Each export is imported into stage 3, which then
- repeats every earlier key and returns the earlier response byte for byte (§10, Upgrades);
- shows no scheduled order, no shift, default traffic; derives eta from the routes (Delivery estimates, R15);
- continues the day: reports, ticks and new orders, with valid routes and Shared-travel pay.
Earlier stages are never edited: they are extracted with `git archive` into a scratch directory."""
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
ACCEPTED_STAGE2 = "2248b80d0eb034905a221b2fc3222028d76cdd5a"
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OLD_PORT = 19290 + os.getpid() % 5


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
    # r1 next to c1; r2 far from every courier (its orders are refused); r3 next to c2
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


def blocks(a, b):
    return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])


def expected_etas(state_before, max_at):
    """Independent eta model for an upgraded day (20 s per block; R15 departure derived from the earlier build's
    record): per courier, set out at max(last report, earliest dispatch of held orders) from its location."""
    orders, couriers, rests = state_before["orders"], state_before["couriers"], state_before["restaurants"]
    out = {}
    for cid, c in couriers.items():
        if not c["route"]:
            continue
        reports = [t for o in orders.values() if o["courier_id"] == cid
                   for t in (o["picked_up_at"], o["delivered_at"]) if t is not None]
        t = min(orders[h]["dispatched_at"] for h in c["order_ids"])
        if reports:
            t = max(t, max(reports))
        loc = c["location"]
        for st in c["route"]:
            o = orders[st["order_id"]]
            dest = rests[o["restaurant_id"]]["location"] if st["action"] == "pickup" else o["dropoff"]
            t += 20 * blocks(loc, dest)
            if st["action"] == "pickup":
                t = max(t, o["ready_at"])
            t = max(t, max_at)
            loc = dest
            if st["action"] == "dropoff":
                out[st["order_id"]] = t
    return out


@unittest.skipUnless(shutil.which("git") and os.path.isdir(os.path.join(REPO, ".git")), "needs the result repository")
class Compat(unittest.TestCase):
    def start_build(self, rev, folder):
        """Start the accepted earlier build `rev`:`folder` (git archive, python3.12) on OLD_PORT."""
        os.makedirs("/var/tmp/dx-builder-a", exist_ok=True)
        self.tmp = tempfile.mkdtemp(prefix="compat-", dir="/var/tmp/dx-builder-a")
        arch = subprocess.run(["git", "-C", REPO, "archive", rev, folder], check=True, capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", self.tmp], input=arch, check=True)
        env = dict(os.environ, PORT=str(OLD_PORT), DATA_DIR=os.path.join(self.tmp, "data"))
        self.old = subprocess.Popen([sys.executable, "-m", "app.server"], cwd=os.path.join(self.tmp, folder),
                                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(300):
            try:
                if raw_call(OLD_PORT, "GET", "/health")[0] == 200:
                    return
            except OSError:
                time.sleep(0.05)
        self.fail("earlier build not healthy")

    def setUp(self):
        self.old = None
        self.s2 = None
        self.tmp = None

    def tearDown(self):
        if self.old:
            self.old.kill()
            self.old.wait()
        if self.s2:
            self.s2.close()
        if self.tmp:
            shutil.rmtree(self.tmp, ignore_errors=True)

    def check_upgraded(self, Q, doc, state_before, max_at):
        """Stage-3 view right after importing an earlier export: no schedule/shift, etas from the routes."""
        couriers = json.loads(raw_call(Q, "GET", "/couriers", token="op")[1])["couriers"]
        for c in couriers:
            self.assertIsNone(c["shift"])
            old = state_before["couriers"][c["courier_id"]]
            self.assertEqual(c["route"], old.get("route", c["route"]))
        want = expected_etas(state_before, max_at)
        for oid, o in state_before["orders"].items():
            got = json.loads(raw_call(Q, "GET", f"/orders/{oid}", token="op")[1])
            self.assertIsNone(got["scheduled_for"])
            if o["status"] in ("dispatched", "picked_up"):
                self.assertEqual(got["eta"], want[oid], oid)
            else:
                self.assertIsNone(got["eta"], oid)

    def test_stage1_export_continues_in_stage3(self):
        self.start_build(ACCEPTED_STAGE1, "stage-1")
        P = OLD_PORT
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
        before = json.loads(json.dumps(doc["state"]))  # a copy: the document itself is imported unchanged
        # the stage-1 record has no route: derive what stage 2/3 show (upgrade rule) for the eta model
        for cid, c in before["couriers"].items():
            oid = c["order_id"]
            c["order_ids"] = [] if oid is None else [oid]
            c["route"] = [] if oid is None else (
                [{"order_id": oid, "action": "pickup"}, {"order_id": oid, "action": "dropoff"}]
                if before["orders"][oid]["status"] == "dispatched" else [{"order_id": oid, "action": "dropoff"}])

        # ---- stage 2 imports the stage-1 document -------------------------------------------------
        self.s2 = Svc()
        Q = self.s2.port
        self.assertEqual(raw_call(Q, "POST", "/_test/import", doc)[0], 204)
        for method, path, body, token, key, st1, data1 in sent:  # every earlier key: same status, same bytes
            self.assertEqual(raw_call(Q, method, path, body, token, key), (st1, data1), (path, key))
        st, stale2 = raw_call(Q, "POST", "/ticks", {"at": 419}, "op", "new-stale")
        self.assertEqual(st, 409)  # highest accepted at travelled (420)
        self.check_upgraded(Q, doc, before, 420)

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

    def test_stage2_export_continues_in_stage3(self):
        self.start_build(ACCEPTED_STAGE2, "stage-2")
        P = OLD_PORT
        reset = json.loads(json.dumps(RESET))
        reset["couriers"][0]["capacity"] = 2  # c1 carries two orders at once
        self.assertEqual(raw_call(P, "POST", "/_test/reset", reset)[0], 204)
        sent = []

        def s2(method, path, body, token, key):
            st, data = raw_call(P, method, path, body, token, key)
            sent.append((method, path, body, token, key, st, data))
            return st, json.loads(data)

        st, a = s2("POST", "/orders", order_body("r1", 15, 15, 9000, 100), "t1", "a")
        self.assertEqual(st, 201)
        st, b = s2("POST", "/orders", order_body("r1", 12, 20, 8000, 110), "t2", "b")
        self.assertEqual(st, 201)
        st, c = s2("POST", "/orders", order_body("r3", 210, 210, 7000, 120), "t1", "c")
        self.assertEqual(st, 201)
        oa, ob, oc = a["order"]["order_id"], b["order"]["order_id"], c["order"]["order_id"]
        st, r = s2("POST", "/orders", order_body("r2", 0, 0, 5000, 130), "t1", "refused")
        self.assertEqual((st, r["error"]["code"]), (409, "no_capacity"))
        self.assertEqual(s2("POST", "/orders", order_body("r1", 15, 15, 9000, 100), "t1", "a")[0], 201)  # retry
        c1 = json.loads(raw_call(P, "GET", "/couriers/c1", token="op")[1])
        self.assertEqual(sorted(c1["order_ids"]), sorted([oa, ob]))  # a multi-order route
        self.assertEqual(len(c1["route"]), 4)
        first = c1["route"][0]
        self.assertEqual(first["action"], "pickup")
        st, rep = s2("POST", "/couriers/c1/reports", {"event": "picked_up", "order_id": first["order_id"], "at": 410},
                     "k1", "p1")
        self.assertEqual(st, 200)  # courier mid-route now
        self.assertEqual(s2("POST", "/ticks", {"at": 420}, "op", "t420")[0], 200)
        st, stale = s2("POST", "/ticks", {"at": 10}, "op", "stale")
        self.assertEqual((st, stale["error"]["code"]), (409, "stale_time"))
        st, doc = raw_call(P, "GET", "/_test/export")
        doc = json.loads(doc)
        self.assertEqual(doc["version"], 2)
        before = json.loads(json.dumps(doc["state"]))

        self.s2 = Svc()
        Q = self.s2.port
        self.assertEqual(raw_call(Q, "POST", "/_test/import", doc)[0], 204)
        for method, path, body, token, key, st1, data1 in sent:
            self.assertEqual(raw_call(Q, method, path, body, token, key), (st1, data1), (path, key))
        self.assertEqual(raw_call(Q, "POST", "/ticks", {"at": 419}, "op", "new-stale")[0], 409)
        self.check_upgraded(Q, doc, before, 420)

        # the day continues: c1 makes its remaining stops in route order, c2 its two stops
        def finish(cid, tok, start_at):
            at = start_at
            while True:
                c = json.loads(raw_call(Q, "GET", f"/couriers/{cid}", token="op")[1])
                if not c["route"]:
                    return at
                stop = c["route"][0]
                o = json.loads(raw_call(Q, "GET", f"/orders/{stop['order_id']}", token="op")[1])
                at = max(at + 300, o["ready_at"])
                ev = "picked_up" if stop["action"] == "pickup" else "delivered"
                st, data = raw_call(Q, "POST", f"/couriers/{cid}/reports",
                                    {"event": ev, "order_id": stop["order_id"], "at": at}, tok, f"{cid}-{at}")
                self.assertEqual(st, 200, data)
                body = json.loads(data)
                self.assertEqual(set(body), {"courier", "dispatches", "routes"})

        end = finish("c1", "k1", 420)
        end = finish("c2", "k2", end)
        st, n1 = raw_call(Q, "POST", "/orders", order_body("r1", 20, 25, 6000, end + 60), "t2", "n1")
        self.assertEqual(st, 201, n1)
        ledger = {e["order_id"]: e for e in json.loads(raw_call(Q, "GET", "/ledger", token="op")[1])["entries"]}
        self.assertEqual(set(ledger), {oa, ob, oc})
        for e in ledger.values():
            self.assertEqual(e["restaurant"] + e["courier"] + e["platform"], e["price"])
            self.assertGreaterEqual(e["courier"], min(600, e["price"] - e["restaurant"]))
        # oc rode alone from r3 to its drop-off: 600 + 10 x blocks (shared travel with n = 1)
        rest = 7000 * 70 // 100
        self.assertEqual(ledger[oc]["courier"], min(600 + 10 * blocks({"x": 200, "y": 200}, {"x": 210, "y": 210}),
                                                    7000 - rest))


if __name__ == "__main__":
    unittest.main()
