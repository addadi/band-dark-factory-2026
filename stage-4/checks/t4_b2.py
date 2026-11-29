from runner import test
from lib import *
from drv import Driver
from t2_cap import cap_world
from t2_pay import check_ledger
from t3_b1 import w3
from t3_b2 import check_etas, solo_two
from t4_b1 import tworest, two
from t_s3_s6 import body

def site2(caps=(2, 2)):
    """two couriers next to the same restaurant"""
    return w3(caps=caps)

def route_of(s, cid): return s.get_courier(cid)["route"]

# ------------------------------------------------------------------ offline
@test("OFF.1-offline-validation-roles", "Offline: no order_id (422 with one), `at` integer >= 0, no other fields; only the courier itself may send it (403 otherwise); Idempotency-Key required")
def _(s):
    s.reset(site2((1, 1)))
    P = "/couriers/c1/reports"
    for b in ({"event": "offline", "order_id": "x", "at": 5}, {"event": "offline"}, {"event": "offline", "at": -1}, {"event": "offline", "at": "5"}, {"event": "offline", "at": 5, "x": 1}):
        r = s.cour("c1", "POST", P, b, key=s.key()); eq((r.status, r.code), (422, "validation_failed"), repr(b))
    r = s.cour("c1", "POST", P, {"event": "offline", "at": 5}); eq((r.status, r.code), (422, "validation_failed"), "no key")
    r = s.cour("c2", "POST", P, {"event": "offline", "at": 5}, key=s.key()); eq((r.status, r.code), (403, "forbidden"), "another courier")
    r = s.ops("POST", P, {"event": "offline", "at": 5}, key=s.key()); eq(r.status, 403)
    r = s.cust("u1", "POST", P, {"event": "offline", "at": 5}, key=s.key()); eq(r.status, 403)
    eq(s.get_courier("c1")["offline"], False, "invalid requests changed nothing")

@test("OFF.2-offline-effect-and-second", "Offline: the record gains `offline` (boolean); the courier is offline for the rest of the day; a second offline report is 409 wrong_state; never late: at < highest accepted at is 409 stale_time")
def _(s):
    s.reset(site2((1, 1)))
    eq(s.get_courier("c1")["offline"], False)
    s.tick(500)
    r = s.offline("c1", 400); eq((r.status, r.code), (409, "stale_time"), "offline is never late")
    r = s.offline("c1", 500); eq(r.status, 200, repr(r))
    eq(set(r.body), {"courier", "dispatches", "routes"}); eq(r.body["courier"]["offline"], True)
    eq(s.get_courier("c1")["offline"], True); eq(s.get_courier("c2")["offline"], False)
    eq([c["offline"] for c in s.ops("GET", "/couriers").body["couriers"]], [True, False])
    r = s.offline("c1", 600); eq((r.status, r.code), (409, "wrong_state"), "second offline")
    eq(s.summary()["at"], 500, "the refusal did not raise the highest at")

@test("OFF.3-no-dispatch-to-offline", "Offline: no dispatch names an offline courier and invariant 4 does not count one (the other courier takes every later order)")
def _(s):
    s.reset(site2((1, 1)))
    eq(s.offline("c1", 10).status, 200)
    got = []
    for i in range(4):
        r = s.order("u1", "r1", {"x": 10, "y": 14 + i}, 30000, 20 + 5 * i); check(r.status in (201, 409), repr(r))
        if r.status == 201: got += r.body["dispatches"]
    for d in got: eq(d["courier_id"], "c2")
    eq(s.get_courier("c1")["order_ids"], [], "the offline courier holds nothing new")
    s.tick(s.hi + 20000)     # far past every promised_by: monitor checks invariant 4 only counts c2

@test("OFF.4-orders-without-pickup-return", "Offline: every held order with nothing picked up goes back to placed (courier_id and dispatched_at null again), its stops leave the route; it may be dispatched again, to another courier")
def _(s):
    s.reset(site2((3, 3)))
    ids = []
    for i in range(3):
        r = s.order("u1", "r1", {"x": 10 + i, "y": 15}, 30000, i); eq(r.status, 201); ids.append(r.body["order"]["order_id"])
    holder = [c for c in s.ops("GET", "/couriers").body["couriers"] if c["order_ids"]]
    check(holder, "scenario: orders dispatched")
    cid = holder[0]["courier_id"]; held = list(holder[0]["order_ids"]); other = "c2" if cid == "c1" else "c1"
    at = s.hi + 5
    r = s.offline(cid, at); eq(r.status, 200, repr(r))
    c = s.get_courier(cid)
    eq((c["offline"], c["order_ids"], c["route"], c["status"]), (True, [], [], "idle"), "holds nothing, route empty")
    for oid in held:
        g = s.get_order(oid)
        if g["status"] == "placed": eq((g["courier_id"], g["dispatched_at"]), (None, None))
        else: eq((g["courier_id"], g["dispatched_at"]), (other, at), "re-dispatched to the other courier at the offline's at")
    # whichever way, the day finishes
    d = Driver(s)
    d.leave = s.leave
    d.run()
    eq(len(s.all_ledger()), 3)

@test("OFF.5-keeps-picked-up-orders", "Offline: the courier keeps the orders it holds with a pickup made and finishes its route; its remaining stops may be reordered in the response (offline right after a stop report)")
def _(s):
    s.reset(w3(caps=(3,)))
    ids = []
    for i in range(3):
        r = s.order("u1", "r1", {"x": 10 + i, "y": 16}, 30000, i); check(r.status == 201, repr(r)); ids.append(r.body["order"]["order_id"])
    rec = s.get_courier("c1")
    check(len(rec["order_ids"]) >= 2, "scenario: at least two orders on the courier")
    d = Driver(s)
    check(d.step(), "first report")
    first = d.reports[-1]; kept = first[2]
    r = s.offline("c1", s.hi + 1); eq(r.status, 200, repr(r))
    c = s.get_courier("c1")
    eq(kept in c["order_ids"], True, "the order with a pickup made is kept")
    for oid in rec["order_ids"]:
        g = s.get_order(oid)
        if oid == kept: eq(g["status"] in ("picked_up", "dispatched"), True); check(g["courier_id"] == "c1")
        else: check(g["courier_id"] != "c1" or g["status"] != "placed", "an order with no pickup is no longer held")
    held = list(c["order_ids"])
    while d.step(): pass
    eq(s.get_courier("c1")["delivered_count"], len(held), "it finishes its route although offline")
    eq(s.get_courier("c1")["status"], "idle")

@test("OFF.6-offline-then-late-stop-report", "Offline + late reports: `offline` counts as an accepted report: a later late stop report with at below it is stale_time (R20)", "implied")
def _(s):
    s.reset(w3(caps=(2,)))
    o = s.order("u1", "r1", {"x": 10, "y": 14}, 30000, 0).body["order"]; o2 = s.order("u1", "r1", {"x": 11, "y": 14}, 30000, 1).body["order"]
    rec = s.get_courier("c1"); check(len(rec["order_ids"]) == 2, "scenario: two held")
    first = rec["route"][0]
    g = s.get_order(first["order_id"])
    eq(s.report("c1", "picked_up", first["order_id"], g["ready_at"]).status, 200)
    eq(s.offline("c1", g["ready_at"] + 50).status, 200)
    nxt = s.get_courier("c1")["route"][0]
    ev = {"pickup": "picked_up", "second_pickup": "second_picked_up", "dropoff": "delivered"}[nxt["action"]]
    r = s.report("c1", ev, nxt["order_id"], g["ready_at"] + 10); eq((r.status, r.code), (409, "stale_time"), "below the offline report's at")
    r = s.report("c1", ev, nxt["order_id"], g["ready_at"] + 50)
    check(r.status in (200, 409), repr(r))

# ------------------------------------------------------------------ undo
def picked(s, w=None, n=1, cap=3):
    s.reset(w or w3(caps=(cap,)))
    ids = []
    for i in range(n):
        r = s.order("u1", "r1", {"x": 10 + i, "y": 15}, 40000, i); check(r.status == 201, repr(r)); ids.append(r.body["order"]["order_id"])
    return ids

@test("UND.1-refusals-order", "Undo: refusals in order: last accepted report not a stop report (none, offline, undo) -> 409 wrong_state; order_id is not that report's order -> 409 wrong_order; at < highest accepted at -> 409 stale_time (before both); 422 for a missing order_id/extra fields")
def _(s):
    ids = picked(s, n=2)
    P = "/couriers/c1/reports"
    r = s.undo("c1", ids[0], 50); eq((r.status, r.code), (409, "wrong_state"), "no report yet")
    r = s.undo("c1", "nope", 50); eq((r.status, r.code), (409, "wrong_state"), "wrong_state precedes wrong_order")
    for b in ({"event": "undo", "at": 5}, {"event": "undo", "order_id": ids[0], "at": 5, "x": 1}, {"event": "undo", "order_id": 5, "at": 5}):
        r = s.cour("c1", "POST", P, b, key=s.key()); eq((r.status, r.code), (422, "validation_failed"), repr(b))
    first = s.get_courier("c1")["route"][0]; g = s.get_order(first["order_id"])
    ev = {"pickup": "picked_up", "second_pickup": "second_picked_up"}[first["action"]]
    eq(s.report("c1", ev, first["order_id"], g["ready_at"]).status, 200)
    other = [i for i in ids if i != first["order_id"]][0]
    r = s.undo("c1", other, s.hi + 1); eq((r.status, r.code), (409, "wrong_order"), "not the last report's order")
    r = s.undo("c1", "nope", s.hi + 1); eq((r.status, r.code), (409, "wrong_order"))
    r = s.undo("c1", first["order_id"], s.hi - 1); eq((r.status, r.code), (409, "stale_time"), "undo is never late")
    before = s.get_courier("c1")
    eq(s.undo("c1", first["order_id"], s.hi + 1).status, 200)
    r = s.undo("c1", first["order_id"], s.hi + 2); eq((r.status, r.code), (409, "wrong_state"), "a second undo: last report was an undo")
    eq(s.offline("c1", s.hi + 3).status, 200)
    r = s.undo("c1", first["order_id"], s.hi + 4); eq((r.status, r.code), (409, "wrong_state"), "last report was offline")

@test("UND.2-undo-pickup", "Undo: a taken-back picked_up puts the stop first in the route again, picked_up_at null, status dispatched, the courier back where it was before the report, on its way again from there at the undo's at (eta); a new route must start with that stop")
def _(s):
    ids = picked(s, n=1)
    d = Driver(s); loc0 = s.get_courier("c1")["location"]
    first = s.get_courier("c1")["route"][0]; check(first["action"] == "pickup", "pickup first")
    d.step()
    g = s.get_order(ids[0]); check(g["picked_up_at"] is not None)
    at = s.hi + 30
    r = d.undo_last("c1", at)
    c = r.body["courier"]
    eq(c["route"][0], {"order_id": ids[0], "action": "pickup"}, "the stop is the first stop again")
    eq((c["status"], c["location"]), ("to_pickup", loc0), "located where it was before the report")
    g = s.get_order(ids[0]); eq((g["status"], g["picked_up_at"], g["courier_id"]), ("dispatched", None, "c1"))
    check_etas(s, d, "after the undo: sets out at the undo's at from where it was")
    eq(d.step(), True, "it can report the stop again")
    eq(s.get_order(ids[0])["picked_up_at"] is not None, True)

@test("UND.3-undo-delivered", "Undo: a taken-back delivered removes the ledger entry, lowers delivered_count, the order is held again in its place in order_ids, valued as not delivered; the courier is back at the previous location")
def _(s):
    ids = picked(s, n=2, cap=2)
    d = Driver(s)
    order_before = s.get_courier("c1")["order_ids"]
    delivered = None
    while d.step():
        if d.reports[-1][1] == "delivered": delivered = d.reports[-1]; break
    check(delivered, "scenario: a delivery")
    cid, ev, oid, at0 = delivered
    sm0 = s.summary(); led0 = s.all_ledger(); c0 = s.get_courier("c1")
    at = s.hi + 40
    r = d.undo_last("c1", at)
    c = r.body["courier"]
    eq(c["delivered_count"], c0["delivered_count"] - 1, "delivered_count back down")
    eq(oid in c["order_ids"], True, "held again")
    if len(order_before) == 2: eq(c["order_ids"], [x for x in order_before if x in c["order_ids"]], "in its place in order_ids")
    eq(c["route"][0], {"order_id": oid, "action": "dropoff"})
    g = s.get_order(oid); eq((g["status"], g["delivered_at"]), ("picked_up", None))
    eq(oid in [e["order_id"] for e in s.all_ledger()], False, "ledger entry removed")
    sm = s.summary()
    eq((sm["delivered"], len(s.all_ledger())), (sm0["delivered"] - 1, len(led0) - 1))
    eq(sm["restaurant_total"] + sm["courier_total"] + sm["platform_total"], sum(x["price"] for x in s.all_ledger()), "totals follow the ledger")
    # delivering again gives the same entry as the model says (pay taken off then added again)
    while d.step(): pass
    check_ledger(s, d, ids)

@test("UND.4-pay-taken-off", "Undo: the pay the undone report added to the orders on board is taken off again (courier with two orders on board delivers the first, the report is undone, everything finishes: ledger equals the independent pay model)")
def _(s):
    ids = picked(s, n=2, cap=2)
    d = Driver(s)
    for _i in range(10):
        if not d.step(): break
        if d.reports[-1][1] == "delivered" and len(d.last_leg[d.reports[-1][0]]["onboard"]) >= 2: break
    else: raise Skip("no delivery with two orders on board")
    check(d.last_leg["c1"]["incs"] and sum(d.last_leg["c1"]["incs"].values()) > 0, "scenario: that leg paid something")
    d.undo_last("c1", s.hi + 25)
    while d.step(): pass
    check_ledger(s, d, ids)

@test("UND.5-orders-dispatched-since-return", "Undo: every order dispatched to the courier since that report goes back to placed (dispatched_at null, or dispatched again by this very response at the undo's at)")
def _(s):
    ids = picked(s, n=1, cap=3)
    d = Driver(s); d.step()
    r = s.order("u1", "r1", {"x": 12, "y": 17}, 40000, s.hi + 5); check(r.status == 201, repr(r))
    late = r.body["order"]["order_id"]
    held_before = s.get_courier("c1")["order_ids"]
    if late not in held_before: raise Skip("policy did not dispatch the later order to c1")
    at = s.hi + 20
    rr = d.undo_last("c1", at)
    g = s.get_order(late)
    check(g["status"] == "placed" or g["dispatched_at"] == at, "dispatched since the report -> back to placed (or dispatched again at the undo's at): %r" % g)
    eq(rr.body["courier"]["route"][0], {"order_id": ids[0], "action": "pickup"})
    if g["status"] == "placed": eq(late in rr.body["courier"]["order_ids"], False)

@test("UND.6-undo-second-pickup", "Undo: a taken-back second_picked_up (or picked_up) of a two-restaurant order restores that stop and its null field; the order stays dispatched")
def _(s):
    s.reset(tworest(caps=(1,), prep1=300, prep2=300))
    r = two(s, at=0); eq(r.status, 201, repr(r)); oid = r.body["order"]["order_id"]
    if s.get_courier("c1")["order_ids"] != [oid]: raise Skip("not dispatched")
    d = Driver(s)
    d.step(); d.step()
    g = s.get_order(oid); eq(g["status"], "picked_up")
    last = d.reports[-1]
    r = d.undo_last("c1", s.hi + 10)
    g = s.get_order(oid); eq(g["status"], "dispatched")
    field = {"picked_up": "picked_up_at", "second_picked_up": "second_picked_up_at"}[last[1]]
    eq(g[field], None, "the undone pickup is null again")
    act = {"picked_up": "pickup", "second_picked_up": "second_pickup"}[last[1]]
    eq(r.body["courier"]["route"][0], {"order_id": oid, "action": act})
    while d.step(): pass
    eq(s.get_order(oid)["status"], "delivered")

@test("UND.7-replay", "Undo/offline: a repeated request returns the first response and changes nothing (§10)")
def _(s):
    ids = picked(s, n=1)
    d = Driver(s); d.step()
    k = s.key(); at = s.hi + 15
    b = {"event": "undo", "order_id": ids[0], "at": at}
    r1 = s.cour("c1", "POST", "/couriers/c1/reports", b, key=k); eq(r1.status, 200)
    r2 = s.cour("c1", "POST", "/couriers/c1/reports", b, key=k); eq((r2.status, r2.raw), (200, r1.raw))
    r3 = s.cour("c1", "POST", "/couriers/c1/reports", dict(b, at=at + 1), key=k); eq((r3.status, r3.code), (409, "idempotency_key_reuse"))
    ko = s.key(); o1 = s.cour("c1", "POST", "/couriers/c1/reports", {"event": "offline", "at": at + 5}, key=ko); eq(o1.status, 200)
    o2 = s.cour("c1", "POST", "/couriers/c1/reports", {"event": "offline", "at": at + 5}, key=ko); eq((o2.status, o2.raw), (200, o1.raw))
