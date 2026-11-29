from runner import test
from lib import *
from drv import Driver
from t2_cap import cap_world
from t_s3_s6 import body

def history_day(s):
    """a day with early, late, very late, undelivered-past-promise and in-flight orders; returns final orders + ledger"""
    w = wide_world(4)
    for c in w["couriers"]: c["capacity"] = 2
    s.reset(w)
    at = 0
    for i in range(9):
        r = s.order("u1" if i % 2 else "u2", "r1", {"x": 14 + i % 6, "y": 16 + i % 4}, 6000 + 137 * i, at)
        check(r.status in (201, 409), repr(r))
        at += 150
    d = Driver(s, slow={"c001": 2500})
    for _ in range(14):
        if not d.step(): break
    s.tick(s.hi + 4000)         # time passes: orders still in flight pass promised_by + 1800
    d.step() if d.next_event() else None
    r = s.order("u1", "r1", {"x": 16, "y": 14}, 7777, s.hi + 10); check(r.status in (201, 409), repr(r))
    s.tick(s.hi + 6000)         # that last order is never driven: undelivered past promised_by + 1800
    return s.all_orders(), s.all_ledger()

def exp_order(o, t):
    if o["placed_at"] > t: return None
    e = dict(o); e["eta"] = None        # eta is null in a read of the past
    for f in ("dispatched_at", "picked_up_at", "delivered_at", "second_picked_up_at"):
        if o.get(f) is not None and o[f] > t: e[f] = None
    if e["dispatched_at"] is None: e["courier_id"] = None
    if o.get("cancelled_at") is not None and o["cancelled_at"] > t: e["cancelled_at"] = None
    if e.get("cancelled_at") is not None:
        e["status"] = "cancelled"
    else:
        two = o.get("second_restaurant_id") is not None
        picked = e["picked_up_at"] is not None and (not two or e["second_picked_up_at"] is not None)
        e["status"] = "delivered" if e["delivered_at"] is not None else "picked_up" if picked else "dispatched" if e["dispatched_at"] is not None else "placed"
    return e

def exp_summary(orders, ledger, t):
    placed = [o for o in orders if o["placed_at"] <= t]
    canc = {o["order_id"] for o in placed if o.get("cancelled_at") is not None and o["cancelled_at"] <= t}
    dl = [o for o in placed if o["delivered_at"] is not None and o["delivered_at"] <= t and o["order_id"] not in canc]
    dids = {o["order_id"] for o in dl}
    val = 0
    for o in placed:
        if o["order_id"] in canc: continue
        if o["order_id"] in dids: val += order_value(o)
        elif t > o["promised_by"] + 1800: val -= o["price"] // 2
    led = [e for e in ledger if e["order_id"] in dids]
    return {"at": t, "accepted": len(placed), "delivered": len(dl), "cancelled": len(canc), "value": val,
            "restaurant_total": sum(e["restaurant"] + e.get("second_restaurant", 0) for e in led), "courier_total": sum(e["courier"] for e in led),
            "platform_total": sum(e["platform"] for e in led)}

def sample_times(orders, mx):
    ts = {0, mx}
    for o in orders:
        for f in ("placed_at", "dispatched_at", "picked_up_at", "delivered_at"):
            if o[f] is not None: ts.update((o[f] - 1, o[f], o[f] + 1))
        ts.update((o["promised_by"] + 1800 - 1, o["promised_by"] + 1800, o["promised_by"] + 1801))
    return sorted(t for t in ts if 0 <= t <= mx)

@test("PST.1-order-as-of", "Reading the past: GET /orders/{id}?as_of=T shows the order as it stood at T: later events null, status from the fields, 404 before it was placed; at or before T counts")
def _(s):
    orders, ledger = history_day(s); mx = s.summary()["at"]; bad = []
    check(any(o["delivered_at"] is not None for o in orders) and any(o["status"] != "delivered" for o in orders), "scenario needs delivered and in-flight orders")
    for t in sample_times(orders, mx):
        for o in orders:
            r = s.ops("GET", "/orders/%s?as_of=%d" % (o["order_id"], t))
            e = exp_order(o, t)
            if e is None:
                if not (r.status == 404 and r.code == "not_found"): bad.append("o=%s as_of=%d placed later: %r" % (o["order_id"], t, r))
            elif r.status != 200 or r.body != e:
                bad.append("o=%s as_of=%d: expected %r got %r" % (o["order_id"], t, e, r.body))
            if len(bad) > 6: break
        if len(bad) > 6: break
    check(not bad, "\n       ".join(bad))
    o = orders[0]
    eq(s.ops("GET", "/orders/%s?as_of=%d" % (o["order_id"], mx)).body, s.get_order(o["order_id"]), "as_of = highest at equals now")
    cust = "u1" if o["customer_id"] == "u1" else "u2"
    r = s.cust(o["customer_id"], "GET", "/orders/%s?as_of=%d" % (o["order_id"], mx)); eq(r.status, 200, "customer may use as_of on its own order (R11)")

@test("PST.2-summary-as-of", "Reading the past: GET /summary?as_of=T is the day at T: at = T, accepted/delivered/totals as of T, value worked out as of T (undelivered past its promise counts -floor(price/2))")
def _(s):
    orders, ledger = history_day(s); mx = s.summary()["at"]; bad = []
    cur = s.summary()
    for t in sample_times(orders, mx):
        r = s.ops("GET", "/summary?as_of=%d" % t); e = exp_summary(orders, ledger, t)
        if r.status != 200 or r.body != e: bad.append("as_of=%d: expected %r got %r" % (t, e, r.body))
        if len(bad) > 5: break
    check(not bad, "\n       ".join(bad))
    eq(s.ops("GET", "/summary?as_of=%d" % mx).body, cur, "as_of = highest at equals the current summary")
    check(any(t > o["promised_by"] + 1800 and not (o["delivered_at"] is not None and o["delivered_at"] <= t) for o in orders for t in sample_times(orders, mx)),
          "scenario: no order was undelivered past promised_by + 1800 at a sampled time")

@test("PST.3-as-of-undelivered-past-promise", "Reading the past: an order delivered later is undelivered at T; at T > promised_by+1800 it counts -floor(price/2) even though it was delivered afterwards")
def _(s):
    s.reset(cap_world(caps=(1,)))
    o = s.order("u1", "r1", {"x": 10, "y": 13}, 8401, 0).body["order"]
    pb = o["promised_by"]
    s.tick(pb + 2000)
    d = Driver(s); d.leave["c1"] = d.leave["c1"] or 0
    check(d.step(), "pickup"); d.step()
    fin = s.get_order(o["order_id"]); eq(fin["status"], "delivered")
    t = pb + 1801
    check(fin["delivered_at"] > t, "delivered after the cut-off")
    sm = s.ops("GET", "/summary?as_of=%d" % t).body
    eq((sm["accepted"], sm["delivered"], sm["value"]), (1, 0, -(8401 // 2)), "undelivered past promised_by + 1800")
    sm = s.ops("GET", "/summary?as_of=%d" % (pb + 1800)).body
    eq((sm["delivered"], sm["value"]), (0, 0), "not yet past promised_by + 1800 -> no value yet")
    sm = s.ops("GET", "/summary?as_of=%d" % s.summary()["at"]).body
    eq(sm["value"], order_value(fin), "delivered later: value by lateness")

@test("PST.4-as-of-validation", "Reading the past: as_of is an integer from 0 to the highest accepted at; anything else is 422 validation_failed, checked after the order id in the path")
def _(s):
    s.reset(cap_world(caps=(1,)))
    o = s.order("u1", "r1", {"x": 10, "y": 13}, 8000, 100).body["order"]; s.tick(500)
    mx = 500; bad = []
    for v in ("-1", "1.5", "abc", "", "+5", " 5", "5 ", "1e3", "0x10", str(mx + 1), "99999999999", "5.0", "5x", "--5"):
        for path in ("/orders/%s?as_of=%s" % (o["order_id"], v.replace(" ", "%20")), "/summary?as_of=" + v.replace(" ", "%20")):
            r = s.ops("GET", path)
            if not (r.status == 422 and r.code == "validation_failed"): bad.append("%s -> %r" % (path, r))
    check(not bad, "\n       ".join(bad))
    for v in (0, 1, 250, mx):
        for path in ("/orders/%s?as_of=%d" % (o["order_id"], v), "/summary?as_of=%d" % v):
            r = s.ops("GET", path)
            check(r.status in (200, 404), "valid as_of=%d: %r" % (v, r))
    eq(s.ops("GET", "/summary?as_of=0").body["at"], 0, "as_of=0 is valid")
    eq(s.ops("GET", "/summary?as_of=%d" % mx).body["at"], mx)
    # after the path id and the role
    r = s.ops("GET", "/orders/nope?as_of=-1"); eq((r.status, r.code), (404, "not_found"), "unknown id is 404 before the as_of check")
    r = s.cust("u2", "GET", "/orders/%s?as_of=-1" % o["order_id"]); eq((r.status, r.code), (404, "not_found"), "another customer's order is 404 before as_of")
    r = s.cust("u1", "GET", "/orders/%s?as_of=-1" % o["order_id"]); eq((r.status, r.code), (422, "validation_failed"), "own order, bad as_of")
    r = s.cour("c1", "GET", "/orders/%s?as_of=-1" % o["order_id"]); eq((r.status, r.code), (403, "forbidden"), "403 before as_of")
    r = s.cust("u1", "GET", "/summary?as_of=5"); eq((r.status, r.code), (403, "forbidden"))
    r = s.call("GET", "/summary?as_of=5"); eq((r.status, r.code), (401, "unauthenticated"))

@test("PST.5-as-of-placed-after-404", "Reading the past: an order placed after as_of is 404 not_found (placed_at > as_of); at placed_at it exists")
def _(s):
    s.reset(cap_world(caps=(1,)))
    o = s.order("u1", "r1", {"x": 10, "y": 13}, 8000, 300).body["order"]; s.tick(900)
    eq(s.ops("GET", "/orders/%s?as_of=299" % o["order_id"]).status, 404)
    r = s.ops("GET", "/orders/%s?as_of=300" % o["order_id"]); eq(r.status, 200)
    eq(r.body["placed_at"], 300)
    eq(s.cust("u1", "GET", "/orders/%s?as_of=299" % o["order_id"]).status, 404, "customer too")
    sm = s.ops("GET", "/summary?as_of=299").body; eq((sm["at"], sm["accepted"], sm["value"]), (299, 0, 0))

@test("PST.6-history-survives-import", "Reading the past + §11: as_of answers are the same after export/import (history is part of the state)")
def _(s):
    orders, ledger = history_day(s); mx = s.summary()["at"]
    ts = sample_times(orders, mx)[::7]
    snap = [(t, s.ops("GET", "/summary?as_of=%d" % t).body, [s.ops("GET", "/orders/%s?as_of=%d" % (o["order_id"], t)).raw for o in orders[:3]]) for t in ts]
    doc = s.call("GET", "/_test/export"); eq(doc.status, 200)
    s.call("POST", "/_test/reset", body=solo_world()); s.world = solo_world()
    eq(s.call("POST", "/_test/import", raw=doc.raw).status, 204)
    w = wide_world(4)
    for c in w["couriers"]: c["capacity"] = 2
    s.world = w
    for t, sm, ords in snap:
        eq(s.ops("GET", "/summary?as_of=%d" % t).body, sm, "summary as_of=%d after import" % t)
        eq([s.ops("GET", "/orders/%s?as_of=%d" % (o["order_id"], t)).raw for o in orders[:3]], ords, "orders as_of=%d after import" % t)
