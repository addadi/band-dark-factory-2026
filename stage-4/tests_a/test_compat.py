"""Upgrades + compatibility slice (stage 4): ALL THREE accepted earlier builds -- stage 1 (5c2b1d3), stage 2
(2248b80) and stage 3 (903e78a) -- play part of a day: a refusal, a stale_time refusal, a retried key, a courier
mid-route (stage 2/3: a multi-order route; stage 3: a scheduled order). Each export is imported into stage 4, which
- repeats every earlier key and returns the earlier response byte for byte (§10, Upgrades);
- shows no cancelled order, no second restaurant, no offline courier; etas from the routes (v1/v2: R15 model; v3:
  the exporter's own etas);
- undoes a report made before the export (R18), cancels an order placed before it, and continues the day with valid
  routes and Shared-travel pay.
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
ACCEPTED_STAGE3 = "903e78a0ed22bed570e0f28dc3e987add1abca9d"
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
    def setUp(self):
        self.old = None
        self.new = None
        self.tmp = None

    def tearDown(self):
        if self.old:
            self.old.kill()
            self.old.wait()
        if self.new:
            self.new.close()
        if self.tmp:
            shutil.rmtree(self.tmp, ignore_errors=True)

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

    # ---- the earlier build's part of the day ----------------------------------------------------------------
    def play_old(self, stage):
        P = OLD_PORT
        reset = json.loads(json.dumps(RESET))
        if stage >= 2:
            reset["couriers"][0]["capacity"] = 2  # c1 carries two orders at once
        self.assertEqual(raw_call(P, "POST", "/_test/reset", reset)[0], 204)
        sent = []

        def call(method, path, body, token, key):
            st, data = raw_call(P, method, path, body, token, key)
            sent.append((method, path, body, token, key, st, data))
            return st, json.loads(data)

        ids = {}
        st, a = call("POST", "/orders", order_body("r1", 15, 15, 9000, 100), "t1", "a")
        self.assertEqual(st, 201)
        ids["a"] = a["order"]["order_id"]
        # stage 1 (capacity 1): b goes to c2 at r3, c queues behind a on c1; stage 2/3: a and b share c1, c to c2
        b_body = order_body("r1", 12, 20, 8000, 110) if stage >= 2 else order_body("r3", 210, 210, 8000, 110)
        c_body = order_body("r3", 210, 210, 7000, 120) if stage >= 2 else order_body("r1", 15, 35, 7000, 120)
        st, b = call("POST", "/orders", b_body, "t2", "b")
        self.assertEqual(st, 201)
        ids["b"] = b["order"]["order_id"]
        st, c = call("POST", "/orders", c_body, "t1", "c")
        self.assertEqual(st, 201)
        ids["c"] = c["order"]["order_id"]
        d_body = order_body("r1", 18, 14, 6000, 125)
        if stage >= 3:
            d_body["scheduled_for"] = 125 + 20000  # stage 3: far ahead, stays placed
        st, d = call("POST", "/orders", d_body, "t2", "d")  # c1 busy: stays placed (queued / planned)
        self.assertEqual(st, 201, d)
        ids["d"] = d["order"]["order_id"]
        st, r = call("POST", "/orders", order_body("r2", 0, 0, 5000, 130), "t1", "refused")
        self.assertEqual((st, r["error"]["code"]), (409, "no_capacity"))
        self.assertEqual(call("POST", "/orders", order_body("r1", 15, 15, 9000, 100), "t1", "a")[0], 201)  # retry
        c1 = json.loads(raw_call(P, "GET", "/couriers/c1", token="op")[1])
        oid = c1["order_id"]  # c1's first stop: a pickup at r1
        st, _ = call("POST", "/couriers/c1/reports", {"event": "picked_up", "order_id": oid, "at": 410}, "k1", "p1")
        self.assertEqual(st, 200)
        ids["picked"] = oid
        self.assertEqual(call("POST", "/ticks", {"at": 420}, "op", "t420")[0], 200)
        st, stale = call("POST", "/ticks", {"at": 10}, "op", "stale")
        self.assertEqual((st, stale["error"]["code"]), (409, "stale_time"))
        etas = {}
        if stage >= 3:
            for k, o in ids.items():
                etas[o] = json.loads(raw_call(P, "GET", f"/orders/{o}", token="op")[1])["eta"]
        st, doc = raw_call(P, "GET", "/_test/export")
        doc = json.loads(doc)
        self.assertEqual(doc["version"], stage)
        return sent, doc, ids, etas

    # ---- stage 4 continues it -------------------------------------------------------------------------------
    def continue_in_stage4(self, stage, sent, doc, ids, etas):
        before = json.loads(json.dumps(doc["state"]))  # a copy: the document itself is imported unchanged
        self.new = Svc()
        Q = self.new.port
        self.assertEqual(raw_call(Q, "POST", "/_test/import", doc)[0], 204)
        for method, path, body, token, key, st1, data1 in sent:  # every earlier key: same status, same bytes
            self.assertEqual(raw_call(Q, method, path, body, token, key), (st1, data1), (path, key))
        self.assertEqual(raw_call(Q, "POST", "/ticks", {"at": 419}, "op", "new-stale")[0], 409)

        couriers = json.loads(raw_call(Q, "GET", "/couriers", token="op")[1])["couriers"]
        for c in couriers:
            self.assertIs(c["offline"], False)
            self.assertIsNone(c["shift"])
        if stage == 1:  # the stage-1 record has no route: what the upgrade shows
            for cid, c in before["couriers"].items():
                oid = c["order_id"]
                c["order_ids"] = [] if oid is None else [oid]
                c["route"] = [] if oid is None else (
                    [{"order_id": oid, "action": "pickup"}, {"order_id": oid, "action": "dropoff"}]
                    if before["orders"][oid]["status"] == "dispatched" else [{"order_id": oid, "action": "dropoff"}])
        want = etas if stage >= 3 else expected_etas(before, 420)
        for oid, o in before["orders"].items():
            got = json.loads(raw_call(Q, "GET", f"/orders/{oid}", token="op")[1])
            for f in ("cancelled_at", "second_restaurant_id", "second_ready_at", "second_picked_up_at"):
                self.assertIsNone(got[f], (oid, f))
            if o["status"] in ("dispatched", "picked_up"):
                self.assertEqual(got["eta"], want[oid], oid)
            else:
                self.assertIsNone(got["eta"], oid)

        # undo the pickup c1 reported before the export (R18: no earlier report -> located at the undone stop)
        picked = ids["picked"]
        st, data = raw_call(Q, "POST", "/couriers/c1/reports", {"event": "undo", "order_id": picked, "at": 430},
                            "k1", "undo-1")
        self.assertEqual(st, 200, data)
        u = json.loads(data)
        self.assertEqual(set(u), {"courier", "dispatches", "routes"})
        self.assertEqual(u["courier"]["route"][0], {"order_id": picked, "action": "pickup"})
        self.assertEqual(u["courier"]["location"], {"x": 10, "y": 10})
        o = json.loads(raw_call(Q, "GET", f"/orders/{picked}", token="op")[1])
        self.assertEqual((o["status"], o["picked_up_at"], o["courier_id"]), ("dispatched", None, "c1"))
        self.assertEqual(raw_call(Q, "GET", f"/orders/{picked}?as_of=420", token="op")[0], 200)
        st, data = raw_call(Q, "POST", "/couriers/c1/reports", {"event": "undo", "order_id": picked, "at": 431},
                            "k1", "undo-2")
        self.assertEqual((st, json.loads(data)["error"]["code"]), (409, "wrong_state"))  # last report was undo

        # cancel the order placed before the export (still placed), and a dispatched one: too late
        dd = json.loads(raw_call(Q, "GET", f"/orders/{ids['d']}", token="op")[1])
        if dd["status"] == "placed":
            st, data = raw_call(Q, "POST", f"/orders/{ids['d']}/cancel", {"at": 440}, "t2", "cancel-d")
            self.assertEqual(st, 200, data)
            self.assertEqual(json.loads(data)["order"]["status"], "cancelled")
        st, data = raw_call(Q, "POST", f"/orders/{picked}/cancel", {"at": 440}, "t1" if picked == ids["a"] else "t2",
                            "cancel-late")
        self.assertEqual((st, json.loads(data)["error"]["code"]), (409, "too_late"))

        # the day continues: every courier makes its stops in route order
        def finish(cid, tok, at):
            for _ in range(20):
                c = json.loads(raw_call(Q, "GET", f"/couriers/{cid}", token="op")[1])
                if not c["route"]:
                    return at
                stop = c["route"][0]
                o = json.loads(raw_call(Q, "GET", f"/orders/{stop['order_id']}", token="op")[1])
                ready = o["second_ready_at"] if stop["action"] == "second_pickup" else o["ready_at"]
                at = max(at + 300, ready)
                ev = {"pickup": "picked_up", "second_pickup": "second_picked_up", "dropoff": "delivered"}[stop["action"]]
                st, data = raw_call(Q, "POST", f"/couriers/{cid}/reports",
                                    {"event": ev, "order_id": stop["order_id"], "at": at}, tok, f"{cid}-{at}")
                self.assertEqual(st, 200, data)
            self.fail("route did not finish")

        end = finish("c1", "k1", 440)
        end = finish("c2", "k2", end)
        end = finish("c1", "k1", end)
        st, n1 = raw_call(Q, "POST", "/orders", order_body("r1", 20, 25, 6000, end + 60), "t2", "n1")
        self.assertEqual(st, 201, n1)
        ledger = json.loads(raw_call(Q, "GET", "/ledger", token="op")[1])["entries"]
        self.assertGreaterEqual(len(ledger), 3)
        for e in ledger:
            self.assertEqual(e["restaurant"] + e["second_restaurant"] + e["courier"] + e["platform"], e["price"])
            self.assertIsNone(e["second_restaurant_id"])
        s = json.loads(raw_call(Q, "GET", "/summary", token="op")[1])
        self.assertEqual(s["delivered"], len(ledger))
        self.assertEqual(s["cancelled"], 1 if dd["status"] == "placed" else 0)

    def test_stage1_build(self):
        self.start_build(ACCEPTED_STAGE1, "stage-1")
        self.continue_in_stage4(1, *self.play_old(1))

    def test_stage2_build(self):
        self.start_build(ACCEPTED_STAGE2, "stage-2")
        self.continue_in_stage4(2, *self.play_old(2))

    def test_stage3_build(self):
        self.start_build(ACCEPTED_STAGE3, "stage-3")
        self.continue_in_stage4(3, *self.play_old(3))


if __name__ == "__main__":
    unittest.main()
