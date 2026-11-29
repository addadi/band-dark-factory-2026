from runner import test
from lib import *
from drv import Driver
from t3_upg import Stage1, strip3, strip_led, strip_sum
from t3_b2 import check_etas
from t2_past import exp_order
from t3_b1 import w3
import os

S3_REV = os.environ.get("STAGE3_REV", "903e78a0ed22bed570e0f28dc3e987add1abca9d")
S3_PORT = int(os.environ.get("STAGE3_PORT", "19422"))

class Stage3(Stage1):
    rev, folder, port = S3_REV, "stage-3", S3_PORT

def s3_world():
    return {"restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600},
                            {"restaurant_id": "r9", "location": {"x": 399, "y": 0}, "prep_seconds": 60}],
            "couriers": [{"courier_id": "c1", "location": {"x": 12, "y": 14}, "token": "tc1", "capacity": 2},
                         {"courier_id": "c2", "location": {"x": 14, "y": 12}, "token": "tc2", "shift": {"start": 0, "end": 50000}},
                         {"courier_id": "c3", "location": {"x": 16, "y": 16}, "token": "tc3", "capacity": 2}],
            "customers": [{"customer_id": "u1", "token": "tu1"}, {"customer_id": "u2", "token": "tu2"}],
            "traffic": [{"from": 0, "seconds_per_block": 20}, {"from": 1000, "seconds_per_block": 30}], "ops_token": "tops"}

def day_on_stage3(s3):
    rec = []
    def post(path, body, key, token):
        r = s3.call("POST", path, token=token, body=body, key=key); rec.append((token, path, body, key, r)); return r
    s3.reset(s3_world())
    ids = []
    for i, (tok, dr, price, at) in enumerate([("tu1", (30, 18), 8400, 100), ("tu2", (20, 30), 9100, 110), ("tu1", (25, 25), 7700, 120), ("tu2", (28, 22), 7300, 130)]):
        r = post("/orders", {"restaurant_id": "r1", "dropoff": {"x": dr[0], "y": dr[1]}, "price": price, "at": at}, "k-o%d" % i, tok)
        check(r.status == 201, "stage-3 accepted order %d: %r" % (i, r)); ids.append(r.body["order"]["order_id"])
    r = post("/orders", {"restaurant_id": "r1", "dropoff": {"x": 30, "y": 30}, "price": 9000, "at": 140, "scheduled_for": 4000}, "k-sch", "tu1")
    check(r.status in (201, 409), repr(r))
    ref = post("/orders", {"restaurant_id": "r9", "dropoff": {"x": 399, "y": 0}, "price": 5000, "at": 150}, "k-ref", "tu1"); check(ref.status == 409, repr(ref))
    post("/ticks", {"at": 200}, "k-t1", "tops")
    stale = post("/ticks", {"at": 160}, "k-stale", "tops"); check(stale.status == 409, repr(stale))
    # a late report: the highest at moves on, then a courier reports a stop it made earlier
    post("/ticks", {"at": 1500}, "k-t2", "tops")
    done = []
    for cid in ("c1", "c2", "c3"):
        rc = s3.get_courier(cid)
        if rc["route"] and rc["route"][0]["action"] == "pickup":
            oo = s3.get_order(rc["route"][0]["order_id"])
            r = post("/couriers/%s/reports" % cid, {"event": "picked_up", "order_id": oo["order_id"], "at": oo["ready_at"]}, "k-pk-" + cid, "t" + cid)
            check(r.status == 200, repr(r)); s3.leave[cid] = s3.hi; done.append((cid, oo["order_id"]))
    check(done, "scenario: some courier reported a stop")
    return rec, ids, done

def derive_state(s, w):
    d = Driver(s)
    for c in w["couriers"]:
        rc = s.get_courier(c["courier_id"]); d.loc[c["courier_id"]] = (rc["location"]["x"], rc["location"]["y"])
        d.onboard[c["courier_id"]] = [x["order_id"] for x in rc["route"] if x["action"] == "dropoff" and not any(y["order_id"] == x["order_id"] and y["action"] == "pickup" for y in rc["route"])]
    return d

@test("UPG.5-import-stage3-document", "Upgrades (stage 3 -> 4): the stage-3 export imports; orders (eta included), couriers (shift kept, offline false), ledger and summary restored; every earlier response repeats byte for byte; as_of reads follow the stored times")
def _(s):
    with Stage3() as s3:
        rec, ids, done = day_on_stage3(s3)
        doc = s3.call("GET", "/_test/export"); eq(doc.status, 200)
        before_orders, before_ledger, before_sum = s3.all_orders(), s3.all_ledger(), s3.summary()
        cs = {c["courier_id"]: s3.get_courier(c["courier_id"]) for c in s3_world()["couriers"]}
        w = s3_world(); s.reset(w3(caps=(1,)))
        r = s.call("POST", "/_test/import", raw=doc.raw); eq(r.status, 204, repr(r)); s.world = w
        got = s.all_orders()
        eq([{k: v for k, v in o.items() if k in before_orders[0]} for o in got], before_orders, "orders restored, eta included (stage-3 fields)")
        for o in got: eq((o["cancelled_at"], o["second_restaurant_id"], o["second_ready_at"], o["second_picked_up_at"]), (None, None, None, None))
        eq(strip_led(s.all_ledger()), before_ledger); eq(strip_sum(s.summary()), before_sum)
        for cid, c3 in cs.items():
            c4 = s.get_courier(cid)
            eq({k: v for k, v in c4.items() if k != "offline"}, c3, "courier record (shift kept) for " + cid); eq(c4["offline"], False)
        bad = []
        for token, path, body, key, r1 in rec:
            r2 = s.call("POST", path, token=token, body=body, key=key, monitor=False)
            if (r2.status, r2.raw) != (r1.status, r1.raw): bad.append("%s key %s: was %d %r, now %d %r" % (path, key, r1.status, r1.raw[:100], r2.status, r2.raw[:100]))
        check(not bad, "responses completed before the export must repeat exactly:\n       " + "\n       ".join(bad))
        mx = s.summary()["at"]
        for o in before_orders:
            for t in (0, o["placed_at"] - 1, o["placed_at"], o["ready_at"], mx):
                if t < 0 or t > mx: continue
                e = exp_order(o, t); r = s.ops("GET", "/orders/%s?as_of=%d" % (o["order_id"], t))
                if e is None: eq(r.status, 404)
                else: eq(strip3(r.body), strip3(e), "as_of=%d on an imported order" % t)

@test("UPG.6-day-continues-after-stage3-import", "Upgrades (stage 3 -> 4): the same reports after the import give the same orders, ledger and summary as the stage-3 service would; etas follow from the exported departures")
def _(s):
    import copy
    with Stage3() as s3:
        rec, ids, done = day_on_stage3(s3)
        doc = s3.call("GET", "/_test/export"); eq(doc.status, 200)
        w = s3_world()
        d3 = derive_state(s3, w)
        leave0, dep0 = dict(s3.leave), dict(d3.dep_from); loc0 = dict(d3.loc); on0 = copy.deepcopy(d3.onboard)
        d3.run()
        ref_o, ref_l, ref_s = s3.all_orders(), s3.all_ledger(), s3.summary()
        s.reset(w3(caps=(1,))); eq(s.call("POST", "/_test/import", raw=doc.raw).status, 204); s.world = w; s.hi = s.summary()["at"]
        d4 = derive_state(s, w); d4.loc = dict(loc0); d4.onboard = on0
        for c in w["couriers"]:
            if s.get_courier(c["courier_id"])["route"]: d4.leave[c["courier_id"]] = leave0[c["courier_id"]]
        check_etas(s, d4, "after the upgrade")
        d4.run()
        eq([{k: v for k, v in o.items() if k in ref_o[0]} for o in s.all_orders()], ref_o, "orders after the same reports")
        eq(strip_led(s.all_ledger()), ref_l, "ledger"); eq(strip_sum(s.summary()), ref_s, "summary")

@test("UPG.7-undo-and-cancel-after-import", "Upgrades (stage 3 -> 4): a report made before the export can be undone (R18: no earlier report -> located at the undone stop itself), and an order placed before the export can be cancelled")
def _(s):
    with Stage3() as s3:
        rec, ids, done = day_on_stage3(s3)
        doc = s3.call("GET", "/_test/export"); eq(doc.status, 200)
        w = s3_world()
        s.reset(w3(caps=(1,))); eq(s.call("POST", "/_test/import", raw=doc.raw).status, 204); s.world = w
        cid, oid = done[0]
        o = s.get_order(oid); check(o["picked_up_at"] is not None, "scenario: reported pickup before the export")
        at = s.summary()["at"] + 10
        r = s.cour(cid, "POST", "/couriers/%s/reports" % cid, {"event": "undo", "order_id": oid, "at": at}, key=s.key(), monitor=False); eq(r.status, 200, repr(r))
        c = r.body["courier"]
        eq(c["route"][0], {"order_id": oid, "action": "pickup"}, "the stop is the first stop again")
        eq(c["location"], {"x": 10, "y": 12}, "R18: no earlier report -> the location of the undone stop itself (the restaurant)")
        g = s.get_order(oid); eq((g["status"], g["picked_up_at"]), ("dispatched", None))
        r = s.cour(cid, "POST", "/couriers/%s/reports" % cid, {"event": "undo", "order_id": oid, "at": at + 1}, key=s.key(), monitor=False); eq((r.status, r.code), (409, "wrong_state"), "a second undo")
        placed = [x for x in s.all_orders() if x["status"] == "placed"]
        if placed:
            r = s.cancel(placed[0]["customer_id"], placed[0]["order_id"], at + 5, monitor=False); eq(r.status, 200, repr(r))
            eq(s.get_order(placed[0]["order_id"])["status"], "cancelled")
        dispatched = [x for x in s.all_orders() if x["status"] == "dispatched" and x["order_id"] != oid]
        if dispatched:
            r = s.cancel(dispatched[0]["customer_id"], dispatched[0]["order_id"], at + 6, monitor=False); eq((r.status, r.code), (409, "too_late"))
        s.mon.disable()
