from runner import test
from lib import *
from t_s3_s6 import body, post, D, audit_state

def start(s, world=None, rid="r1", drop=None, price=10000, at=0, cust="u1"):
    """place one easy order, get it dispatched; returns (order, at_now)."""
    if world is not False:
        s.reset(world or solo_world())
    o, ds = s.place(cust, rid, drop or {"x": 10, "y": 13}, price, at)
    cur = s.get_order(o["order_id"]); now = at
    if cur["status"] == "placed":
        cur, now = s.dispatch_order(o["order_id"], at)
    return cur, now

@test("S7.1-courier-record", "§7 GET /couriers/{id}: exact fields; seeded location, idle, order_id null, delivered_count 0; courier reads own, ops reads any")
def _(s):
    s.reset()
    for c in s.world["couriers"]:
        want = {"courier_id": c["courier_id"], "status": "idle", "location": c["location"], "order_id": None, "delivered_count": 0}
        eq(s.cour(c["courier_id"], "GET", "/couriers/" + c["courier_id"]).body, want, "own")
        eq(s.ops("GET", "/couriers/" + c["courier_id"]).body, want, "ops")

@test("S7.2-picked-up-effect", "§7 picked_up (to_pickup for this order, at ≥ ready_at): order picked_up with picked_up_at = at; courier to_dropoff located at the restaurant; returns 200 {courier, dispatches}")
def _(s):
    s.reset()
    o, now = start(s, False, rid="r2", drop={"x": 150, "y": 120}, price=20000, at=0) if False else (None, 0)
    o, ds = s.place("u1", "r2", {"x": 150, "y": 120}, 40000, 0)
    cur = s.get_order(o["order_id"])
    if cur["status"] == "placed": cur, now = s.dispatch_order(o["order_id"], 0)
    cid = cur["courier_id"]
    c = s.get_courier(cid); eq((c["status"], c["order_id"]), ("to_pickup", o["order_id"]), "courier after dispatch")
    at = max(cur["ready_at"], cur["dispatched_at"]) + 7
    r = s.report(cid, "picked_up", o["order_id"], at); eq(r.status, 200, repr(r))
    eq(r.body["courier"], {"courier_id": cid, "status": "to_dropoff", "location": {"x": 200, "y": 100}, "order_id": o["order_id"], "delivered_count": 0}, "courier in response")
    eq(r.body["dispatches"], [], "nothing to dispatch")
    g = s.get_order(o["order_id"]); eq(g["status"], "picked_up"); eq(g["picked_up_at"], at); eq(g["courier_id"], cid)
    eq(s.get_courier(cid), r.body["courier"], "GET agrees")

@test("S7.3-delivered-effect", "§7 delivered (to_dropoff for this order): order delivered with delivered_at = at; courier idle located at the drop-off, delivered_count +1; ledger entry")
def _(s):
    s.reset()
    o, ds = s.place("u1", "r2", {"x": 150, "y": 120}, 40000, 0)
    cur = s.get_order(o["order_id"])
    if cur["status"] == "placed": cur, now = s.dispatch_order(o["order_id"], 0)
    cid = cur["courier_id"]
    at = max(cur["ready_at"], cur["dispatched_at"])
    eq(s.report(cid, "picked_up", o["order_id"], at).status, 200)
    r = s.report(cid, "delivered", o["order_id"], at + 500); eq(r.status, 200, repr(r))
    eq(r.body["courier"], {"courier_id": cid, "status": "idle", "location": {"x": 150, "y": 120}, "order_id": None, "delivered_count": 1}, "courier in response")
    g = s.get_order(o["order_id"]); eq(g["status"], "delivered"); eq(g["delivered_at"], at + 500); eq(g["picked_up_at"], at)
    eq(s.get_courier(cid)["delivered_count"], 1)
    eq([e["order_id"] for e in s.all_ledger()], [o["order_id"]])
    eq(s.summary()["delivered"], 1)

@test("S7.4-not-ready", "§7 `picked_up` before `ready_at` is 409 not_ready, changing nothing; at = ready_at is allowed")
def _(s):
    o, now = start(s)
    cid = o["courier_id"]; ra = o["ready_at"]
    before = (s.get_order(o["order_id"]), s.get_courier(cid), s.summary())
    r = s.report(cid, "picked_up", o["order_id"], ra - 1); eq((r.status, r.code), (409, "not_ready"), repr(r))
    r = s.report(cid, "picked_up", o["order_id"], max(now, 0)); 
    if now < ra: eq((r.status, r.code), (409, "not_ready"), "early at")
    eq((s.get_order(o["order_id"]), s.get_courier(cid)), before[:2], "refusals change nothing")
    eq(s.summary()["at"], before[2]["at"], "refusal did not raise at")
    r = s.report(cid, "picked_up", o["order_id"], ra); eq(r.status, 200, "at == ready_at is allowed %r" % r)
    eq(s.get_order(o["order_id"])["picked_up_at"], ra)

@test("S7.5-wrong-order", "§7 `order_id` not this courier's current order (unknown id, courier with no order, another courier's order, a finished order) is 409 wrong_order, changing nothing")
def _(s):
    s.reset(wide_world(3))
    o, ds = s.place("u1", "r1", {"x": 10, "y": 13}, 10000, 0)
    cur = s.get_order(o["order_id"])
    if cur["status"] == "placed": cur, now = s.dispatch_order(o["order_id"], 0)
    mine = cur["courier_id"]; other = [c["courier_id"] for c in s.world["couriers"] if c["courier_id"] != mine][0]
    at = cur["ready_at"] + 1
    for ev in ("picked_up", "delivered"):
        r = s.report(other, ev, o["order_id"], at); eq((r.status, r.code), (409, "wrong_order"), "idle courier, other's order, " + ev)
        r = s.report(other, ev, "nope", at); eq((r.status, r.code), (409, "wrong_order"), "idle courier, unknown id, " + ev)
        r = s.report(mine, ev, "nope", at); eq((r.status, r.code), (409, "wrong_order"), "busy courier, unknown id, " + ev)
    eq(s.get_order(o["order_id"])["status"], "dispatched"); eq(s.get_courier(other)["status"], "idle")
    s.run_order(cur, at)
    r = s.report(mine, "delivered", o["order_id"], at + 100); eq((r.status, r.code), (409, "wrong_order"), "finished order is no longer current")
    r = s.report(mine, "picked_up", o["order_id"], at + 100); eq((r.status, r.code), (409, "wrong_order"), "finished order is no longer current")

@test("S7.6-wrong-state", "§7 courier not in the state the event needs is 409 wrong_state: `delivered` while to_pickup; `picked_up` while to_dropoff")
def _(s):
    o, now = start(s)
    cid = o["courier_id"]; at = max(o["ready_at"], now)
    r = s.report(cid, "delivered", o["order_id"], at); eq((r.status, r.code), (409, "wrong_state"), "delivered while to_pickup")
    eq(s.get_courier(cid)["status"], "to_pickup")
    eq(s.report(cid, "picked_up", o["order_id"], at).status, 200)
    r = s.report(cid, "picked_up", o["order_id"], at + 1); eq((r.status, r.code), (409, "wrong_state"), "picked_up while to_dropoff")
    eq(s.get_order(o["order_id"])["status"], "picked_up"); eq(s.get_courier(cid)["status"], "to_dropoff")

@test("S7.7-refusal-order", "§7 refusals in order: wrong_order, then wrong_state, then not_ready (wrong_order beats wrong_state; wrong_state beats not_ready)")
def _(s):
    s.reset(wide_world(3))
    o, ds = s.place("u1", "r1", {"x": 10, "y": 13}, 10000, 0)
    cur = s.get_order(o["order_id"])
    if cur["status"] == "placed": cur, now = s.dispatch_order(o["order_id"], 0)
    mine = cur["courier_id"]; at = cur["dispatched_at"]
    check(at < cur["ready_at"], "scenario assumes dispatch before ready_at")
    r = s.report(mine, "delivered", "nope", at); eq(r.code, "wrong_order", "wrong_order + wrong_state -> wrong_order")
    r = s.report(mine, "delivered", o["order_id"], at); eq(r.code, "wrong_state", "wrong_state, early at -> wrong_state (not not_ready)")
    r = s.report(mine, "picked_up", "nope", at); eq(r.code, "wrong_order", "wrong_order + not_ready -> wrong_order")
    r = s.report(mine, "picked_up", o["order_id"], at); eq(r.code, "not_ready")
    eq(s.report(mine, "picked_up", o["order_id"], cur["ready_at"]).status, 200)
    r = s.report(mine, "picked_up", o["order_id"], cur["ready_at"] + 1); eq(r.code, "wrong_state", "to_dropoff + picked_up -> wrong_state")

@test("S7.8-report-validation", "§4/§7 report body: event must be picked_up|delivered, order_id string, at integer ≥ 0, no unknown fields; header missing -> 422")
def _(s):
    s.reset(solo_world()); bad = []
    good = {"event": "picked_up", "order_id": "x", "at": 5}
    cases = [("no event", {"order_id": "x", "at": 5}), ("no order_id", {"event": "picked_up", "at": 5}), ("no at", {"event": "picked_up", "order_id": "x"}),
             ("bad event", dict(good, event="arrived")), ("event int", dict(good, event=1)), ("order_id int", dict(good, order_id=3)),
             ("order_id null", dict(good, order_id=None)), ("at -1", dict(good, at=-1)), ("at str", dict(good, at="5")), ("at float", dict(good, at=5.5)),
             ("at bool", dict(good, at=True)), ("extra field", dict(good, courier_id="c1")), ("empty obj", {})]
    for n, b in cases:
        r = s.cour("c1", "POST", "/couriers/c1/reports", b, key=s.key())
        if not (r.status == 422 and r.code == "validation_failed"): bad.append("%s -> %r" % (n, r))
    for raw in ["junk", "", "[]", "null"]:
        r = s.cour("c1", "POST", "/couriers/c1/reports", raw=raw, key=s.key())
        if not (r.status == 422 and r.code == "validation_failed"): bad.append("raw %r -> %r" % (raw, r))
    r = s.cour("c1", "POST", "/couriers/c1/reports", good)  # no key
    if not (r.status == 422 and r.code == "validation_failed"): bad.append("missing key -> %r" % r)
    check(not bad, "\n       ".join(bad))

@test("S7.9-delivered-dispatches-same-response", "§8/§1.4 a courier who reports `delivered` is idle from that moment and is dispatched in the same response when an accepted order is past its promised_by; shown as that response's dispatches leave it")
def _(s):
    s.reset(solo_world())
    o1, _d = s.place("u1", "r1", {"x": 10, "y": 13}, 10000, 0)
    o2, _d = s.place("u1", "r1", {"x": 10, "y": 14}, 10000, 0)
    cur = [s.get_order(o["order_id"]) for o in (o1, o2)]
    first = next((o for o in cur if o["status"] != "placed"), None); at = 0
    if first is None: first, at = s.dispatch_order(o1["order_id"], 0)
    other = o2 if first["order_id"] == o1["order_id"] else o1
    at = max(at, first["ready_at"])
    eq(s.report("c1", "picked_up", first["order_id"], at).status, 200)
    dat = max(at + 20, other["promised_by"] + 1)   # the other order is now past its promised_by
    r = s.report("c1", "delivered", first["order_id"], dat); eq(r.status, 200, repr(r))
    eq(r.body["dispatches"], [{"courier_id": "c1", "order_id": other["order_id"]}], "§1.4: the idle courier must be given the overdue order in this very response")
    eq(r.body["courier"]["status"], "to_pickup"); eq(r.body["courier"]["order_id"], other["order_id"])
    eq(r.body["courier"]["location"], {"x": 10, "y": 13}, "located at the drop-off")
    g = s.get_order(other["order_id"]); eq((g["status"], g["courier_id"], g["dispatched_at"]), ("dispatched", "c1", dat))

@test("S7.10-full-cycle-courier-reuse", "§7/§8 after delivering, the courier can carry the next order; delivered_count counts deliveries")
def _(s):
    s.reset(solo_world()); at = 0
    for i in range(3):
        o, _d = s.place("u1", "r1", {"x": 10, "y": 13}, 10000, at)
        cur = s.get_order(o["order_id"])
        if cur["status"] == "placed": cur, at = s.dispatch_order(o["order_id"], at)
        eq(cur["courier_id"], "c1")
        s.run_order(cur, at); at = max(at, cur["ready_at"]) + 20
        eq(s.get_courier("c1")["delivered_count"], i + 1)
    eq(len(s.all_ledger()), 3)
