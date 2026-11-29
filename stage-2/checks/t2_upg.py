from runner import test
from lib import *
from drv import Driver
from t2_past import exp_order
import os, subprocess, sys, time, shutil, json

S1_REV = os.environ.get("STAGE1_REV", "5c2b1d3265c9b1f81c399a2fab3b468592eedf9d")
REPO = os.environ.get("RESULT_REPO", "/var/tmp/band-v7/result")
S1_PORT = int(os.environ.get("STAGE1_PORT", "19420"))
SCRATCH = "/var/tmp/dx-tester/upg"

class Stage1:
    """the accepted stage-1 build, started from `git archive` of its revision (run as its RUN.md says, without Docker)"""
    def __enter__(self):
        shutil.rmtree(SCRATCH, ignore_errors=True); os.makedirs(SCRATCH + "/src"); os.makedirs(SCRATCH + "/data")
        a = subprocess.run("git -C %s archive %s stage-1 | tar -x -C %s" % (REPO, S1_REV, SCRATCH + "/src"), shell=True, capture_output=True)
        if a.returncode != 0: raise Skip("cannot archive stage-1 at %s: %r" % (S1_REV, a.stderr[-200:]))
        py = shutil.which("python3.12") or sys.executable
        env = dict(os.environ, PORT=str(S1_PORT), DATA_DIR=SCRATCH + "/data")
        self.p = subprocess.Popen([py, "-m", "app.server"], cwd=SCRATCH + "/src/stage-1", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        svc = Svc("http://127.0.0.1:%d" % S1_PORT)
        svc.mon.observe = lambda *a, **k: None       # stage-1 shapes (no `routes`) are checked against the stage-1 text, not this one
        for _ in range(100):
            try:
                if svc.call("GET", "/health", monitor=False, timeout=2).status == 200: break
            except Exception: pass
            time.sleep(0.1)
        else:
            raise Fail("stage-1 build did not start")
        return svc
    def __exit__(self, *a):
        self.p.terminate()
        try: self.p.wait(10)
        except Exception: self.p.kill()

def s1_world():
    return {"restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600},
                            {"restaurant_id": "r9", "location": {"x": 399, "y": 0}, "prep_seconds": 60}],
            "couriers": [{"courier_id": "c1", "location": {"x": 12, "y": 14}, "token": "tc1"},
                         {"courier_id": "c2", "location": {"x": 14, "y": 12}, "token": "tc2"},
                         {"courier_id": "c3", "location": {"x": 16, "y": 16}, "token": "tc3"}],
            "customers": [{"customer_id": "u1", "token": "tu1"}, {"customer_id": "u2", "token": "tu2"}],
            "ops_token": "tops"}

def day_on_stage1(s1):
    """part of a day on the stage-1 build: orders, a refusal, a stale_time, a retried key, a pickup; returns every (who, path, body, key, resp)"""
    rec = []
    def post(who, path, body, key, token):
        r = s1.call("POST", path, token=token, body=body, key=key)
        rec.append((token, path, body, key, r)); return r
    s1.reset(s1_world())
    o1 = post("u1", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 30, "y": 18}, "price": 8400, "at": 100}, "k-o1", "tu1")
    o2 = post("u2", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 20, "y": 30}, "price": 9100, "at": 110}, "k-o2", "tu2")
    o3 = post("u1", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 25, "y": 25}, "price": 7700, "at": 120}, "k-o3", "tu1")
    ref = post("u1", "/orders", {"restaurant_id": "r9", "dropoff": {"x": 399, "y": 0}, "price": 5000, "at": 130}, "k-ref", "tu1")
    check(o1.status == 201 and o2.status == 201 and o3.status == 201, "stage-1 accepted orders: %r %r %r" % (o1, o2, o3))
    check(ref.status == 409, "stage-1 refused the unreachable order: %r" % ref)
    post("ops", "/ticks", {"at": 200}, "k-t1", "tops")
    stale = post("ops", "/ticks", {"at": 150}, "k-stale", "tops"); check(stale.status == 409, repr(stale))
    # pick up o1 (ready at 700)
    ord1 = o1.body["order"]["order_id"]; g = s1.get_order(ord1)
    pk = post("c", "/couriers/%s/reports" % g["courier_id"], {"event": "picked_up", "order_id": ord1, "at": 700}, "k-pk", "tc" + g["courier_id"][1:])
    check(pk.status == 200, repr(pk))
    # a retried key (same body again) is a replay on stage-1 too
    again = s1.call("POST", "/orders", token="tu1", body={"restaurant_id": "r1", "dropoff": {"x": 30, "y": 18}, "price": 8400, "at": 100}, key="k-o1")
    eq((again.status, again.raw), (o1.status, o1.raw), "stage-1 replay")
    return rec

@test("UPG.1-import-stage1-document", "Upgrades: POST /_test/import accepts a stage-1 export; every courier has capacity 1; the day continues where the export left it; responses completed before the export repeat exactly (byte for byte)")
def _(s):
    with Stage1() as s1:
        rec = day_on_stage1(s1)
        doc = s1.call("GET", "/_test/export"); eq(doc.status, 200)
        before_orders = s1.all_orders(); before_ledger = s1.all_ledger(); before_sum = s1.summary()
        couriers1 = {c["courier_id"]: s1.get_courier(c["courier_id"]) for c in s1_world()["couriers"]}
        # ---- into stage 2
        w1 = s1_world(); s.reset(solo_world())
        r = s.call("POST", "/_test/import", raw=doc.raw); eq(r.status, 204, "stage-2 import of the stage-1 document: %r" % r)
        s.world = w1
        eq(s.all_orders(), before_orders, "orders restored")
        eq(s.all_ledger(), before_ledger, "ledger restored")
        eq(s.summary(), before_sum, "summary restored (at, accepted, value)")
        # byte-for-byte replay of every earlier response, and key reuse still detected
        bad = []
        for token, path, body, key, r1 in rec:
            r2 = s.call("POST", path, token=token, body=body, key=key, monitor=False)
            if (r2.status, r2.raw) != (r1.status, r1.raw): bad.append("%s key %s: was %d %r, now %d %r" % (path, key, r1.status, r1.raw[:120], r2.status, r2.raw[:120]))
        check(not bad, "responses completed before the export must repeat exactly:\n       " + "\n       ".join(bad))
        t, p, b, k, r1 = rec[0]
        r2 = s.call("POST", p, token=t, body=dict(b, price=b["price"] + 1), key=k, monitor=False); eq((r2.status, r2.code), (409, "idempotency_key_reuse"))
        # courier records: capacity 1, held order, derived route, location kept
        for cid, c1 in couriers1.items():
            c2 = s.get_courier(cid)
            eq(c2["capacity"], 1, "capacity 1 for every courier"); eq(c2["location"], c1["location"], "location kept"); eq(c2["delivered_count"], c1["delivered_count"])
            held = [c1["order_id"]] if c1["order_id"] else []
            eq(c2["order_ids"], held, "order_ids = the held order")
            if c1["status"] == "to_pickup":
                eq(c2["route"], [{"order_id": held[0], "action": "pickup"}, {"order_id": held[0], "action": "dropoff"}], "dispatched order: [pickup, dropoff]")
            elif c1["status"] == "to_dropoff":
                eq(c2["route"], [{"order_id": held[0], "action": "dropoff"}], "picked-up order: [dropoff]")
            else:
                eq(c2["route"], [], "idle: empty route")
            eq((c2["status"], c2["order_id"]), (c1["status"], c1["order_id"]), "status derived from the first stop")
        # as_of on the imported day is derived from the stored times
        mx = s.summary()["at"]
        for o in before_orders:
            for t in (0, o["placed_at"], o["placed_at"] - 1, mx):
                if t < 0: continue
                e = exp_order(o, t); r = s.ops("GET", "/orders/%s?as_of=%d" % (o["order_id"], t))
                if e is None: eq(r.status, 404, "as_of before placed")
                else: eq(r.body, e, "as_of=%d on an imported order" % t)

@test("UPG.2-day-continues-after-import", "Upgrades: after importing a stage-1 document the day continues (reports for held orders, ticks, new orders) with valid routes and correct pay (600 + 10*blocks restaurant->drop-off for held orders)")
def _(s):
    with Stage1() as s1:
        rec = day_on_stage1(s1)
        doc = s1.call("GET", "/_test/export"); eq(doc.status, 200)
        w1 = s1_world(); s.reset(solo_world())
        eq(s.call("POST", "/_test/import", raw=doc.raw).status, 204); s.world = w1
        held = {c["courier_id"]: s.get_courier(c["courier_id"]) for c in w1["couriers"]}
        d = Driver(s)
        for cid, c in held.items():
            if c["route"]:
                o = s.get_order(c["order_id"])
                d.loc[cid] = (c["location"]["x"], c["location"]["y"])
                if c["route"][0]["action"] == "dropoff":
                    d.onboard[cid] = [c["order_id"]]; d.pay[c["order_id"]] = 0; d.leave[cid] = o["picked_up_at"]
                else:
                    d.leave[cid] = o["dispatched_at"]
        in_flight = [c["order_ids"][0] for c in held.values() if c["order_ids"]]
        check(in_flight, "scenario: orders in flight at the export")
        r = s.order("u2", "r1", {"x": 22, "y": 28}, 9000, s.hi + 100)
        check(r.status in (201, 409), repr(r))
        s.tick(s.hi + 60)
        d.run()
        # all accepted orders end delivered; held-at-export orders paid 600 + 10*blocks
        led = {e["order_id"]: e for e in s.all_ledger()}
        for o in s.all_orders():
            check(o["status"] == "delivered", "order %s ended %s" % (o["order_id"], o["status"]))
        for oid in in_flight:
            o = s.get_order(oid); e = led[oid]
            rl = [r_["location"] for r_ in w1["restaurants"] if r_["restaurant_id"] == o["restaurant_id"]][0]
            blocks = abs(rl["x"] - o["dropoff"]["x"]) + abs(rl["y"] - o["dropoff"]["y"])
            rest = o["price"] * 70 // 100
            eq((e["restaurant"], e["courier"]), (rest, min(600 + 10 * blocks, o["price"] - rest)), "pay of an order held at the export (R12: paid once)")
        ids = [o["order_id"] for o in s.all_orders()]; eq(len(ids), len(set(ids)), "no id collision after import")
