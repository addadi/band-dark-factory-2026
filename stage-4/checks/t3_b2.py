from runner import test
from lib import *
from drv import Driver
from t2_cap import cap_world
from t2_past import exp_order, exp_summary, sample_times
from t3_b1 import w3
from t_s3_s6 import body

# ------------------------------------------------------------------ late reports
def solo_two(s, traffic=None):
    """one courier at the restaurant, o1 dispatched, o2 queued behind it"""
    s.reset(w3(caps=(1,), traffic=traffic))
    o1 = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 0).body["order"]
    o2 = s.order("u1", "r1", {"x": 11, "y": 14}, 20000, 10).body["order"]
    g1 = s.get_order(o1["order_id"])
    check(g1["status"] == "dispatched" and g1["courier_id"] == "c1", "scenario: o1 dispatched to c1")
    check(s.get_order(o2["order_id"])["status"] == "placed", "scenario: o2 waits behind c1")
    return o1, o2

@test("LATE.1-late-report-effects", "Late reports: a report with an `at` below the highest accepted at is accepted (not stale) and takes effect at its own at: picked_up_at/delivered_at = at, courier located at the stop, the highest at is not lowered")
def _(s):
    o1, o2 = solo_two(s)
    s.tick(3000)
    r = s.report("c1", "picked_up", o1["order_id"], 700); eq(r.status, 200, "late picked_up (at 700 < highest 3000): %r" % r)
    g = s.get_order(o1["order_id"]); eq((g["status"], g["picked_up_at"]), ("picked_up", 700))
    eq(s.get_courier("c1")["location"], {"x": 10, "y": 12}, "located at the restaurant")
    eq(s.summary()["at"], 3000, "the report does not lower the highest accepted at")
    r = s.tick(2999); eq((r.status, r.code), (409, "stale_time"), "orders and ticks keep at < highest -> stale_time")
    r = s.report("c1", "delivered", o1["order_id"], 800); eq(r.status, 200, repr(r))
    g = s.get_order(o1["order_id"]); eq((g["status"], g["delivered_at"]), ("delivered", 800))
    eq(s.get_courier("c1")["location"], {"x": 10, "y": 14}, "located at the drop-off")
    eq(s.summary()["at"], 3000)
    r = s.tick(3000); eq(r.status, 200, "tick at the highest at is fine")

@test("LATE.2-dispatch-at-highest-at", "Late reports: dispatches in the response are made at the highest accepted at (their dispatched_at); the courier leaves its stop then")
def _(s):
    o1, o2 = solo_two(s)
    s.tick(3000)
    s.report("c1", "picked_up", o1["order_id"], 700)
    r = s.report("c1", "delivered", o1["order_id"], 800); eq(r.status, 200)
    eq(r.body["dispatches"], [{"courier_id": "c1", "order_id": o2["order_id"]}], "§1.4: o2 is past its promised_by at the highest at, c1 is idle: dispatched in this response")
    g = s.get_order(o2["order_id"]); eq((g["status"], g["courier_id"], g["dispatched_at"]), ("dispatched", "c1", 3000))
    eq(r.body["courier"]["status"], "to_pickup"); eq(r.body["courier"]["location"], {"x": 10, "y": 14})

@test("LATE.3-stale-rules", "Late reports: stale_time only if at < the courier's previous accepted report, or (picked_up) at < the order's dispatched_at; an equal at is accepted (R16); checked before the state refusals")
def _(s):
    s.reset(w3(caps=(1,)))
    r0 = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 2000); eq(r0.status, 201)
    o = r0.body["order"]; g = s.get_order(o["order_id"])
    if g["status"] == "placed": raise Skip("policy did not dispatch at placement")
    D = g["dispatched_at"]; eq(D, 2000)
    s.tick(6000)
    r = s.report("c1", "picked_up", o["order_id"], D - 1); eq((r.status, r.code), (409, "stale_time"), "picked_up before dispatched_at (also before ready_at: stale comes first)")
    r = s.report("c1", "picked_up", o["order_id"], D + 5); eq((r.status, r.code), (409, "not_ready"), "late but not stale: state check applies")
    eq(s.report("c1", "picked_up", o["order_id"], g["ready_at"]).status, 200, "picked_up at ready_at (late: below the highest at 6000)")
    r = s.report("c1", "delivered", "nope", g["ready_at"] - 1); eq((r.status, r.code), (409, "stale_time"), "at < previous report, even for an unknown order")
    r = s.report("c1", "delivered", o["order_id"], g["ready_at"] - 1); eq((r.status, r.code), (409, "stale_time"), "delivered below the previous report")
    r = s.report("c1", "delivered", o["order_id"], g["ready_at"]); eq(r.status, 200, "equal at is accepted: %r" % r)
    eq(s.get_order(o["order_id"])["delivered_at"], g["ready_at"])

@test("LATE.4-value-follows-delivered-at", "Late reports: the order's value follows from its delivered_at, even if it had already been counted as undelivered past promised_by + 1800")
def _(s):
    s.reset(w3(caps=(1,)))
    o = s.order("u1", "r1", {"x": 10, "y": 14}, 8401, 0).body["order"]
    pb = o["promised_by"]
    s.tick(pb + 2000)
    eq(s.summary()["value"], -(8401 // 2), "undelivered past promised_by + 1800")
    cur = s.get_order(o["order_id"])
    eq(s.report("c1", "picked_up", o["order_id"], 700).status, 200)
    eq(s.report("c1", "delivered", o["order_id"], 800).status, 200)
    sm = s.summary()
    eq((sm["value"], sm["delivered"], sm["at"]), (8401, 1, pb + 2000), "value from delivered_at (on time), not -floor(price/2)")
    r = s.ops("GET", "/summary?as_of=%d" % (pb + 1801)).body; eq(r["value"], 8401, "as_of after the late delivery's own time: delivered by then")

def two_sites(shifts=None):
    w = {"restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600},
                         {"restaurant_id": "r2", "location": {"x": 200, "y": 200}, "prep_seconds": 600}],
         "couriers": [{"courier_id": "c1", "location": {"x": 10, "y": 12}, "token": "tc1"}, {"courier_id": "c2", "location": {"x": 200, "y": 200}, "token": "tc2"}],
         "customers": [{"customer_id": "u1", "token": "tu1"}, {"customer_id": "u2", "token": "tu2"}], "ops_token": "tops"}
    return w

@test("LATE.5-ledger-accept-order", "Late reports: the ledger keeps the order in which `delivered` reports were accepted, not delivered_at order")
def _(s):
    s.reset(two_sites())
    a = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 0).body["order"]
    b = s.order("u2", "r2", {"x": 200, "y": 202}, 20000, 1).body["order"]
    ga, gb = s.get_order(a["order_id"]), s.get_order(b["order_id"])
    check(ga["courier_id"] and gb["courier_id"] and ga["courier_id"] != gb["courier_id"], "scenario: two couriers")
    s.tick(3000)
    for g in (ga, gb): eq(s.report(g["courier_id"], "picked_up", g["order_id"], 700).status, 200)
    eq(s.report(ga["courier_id"], "delivered", ga["order_id"], 900).status, 200)
    eq(s.report(gb["courier_id"], "delivered", gb["order_id"], 800).status, 200, "late, lower at than the previous delivered report of ANOTHER courier: fine")
    eq([e["order_id"] for e in s.all_ledger()], [a["order_id"], b["order_id"]], "accepted order, not delivered_at order")

@test("LATE.6-as-of-with-late-reports", "Late reports + Reading the past: as_of answers follow the report's own at (orders and summary at sampled times against an independent model)")
def _(s):
    s.reset(two_sites())
    a = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 0).body["order"]
    b = s.order("u2", "r2", {"x": 200, "y": 202}, 8001, 1).body["order"]
    ga, gb = s.get_order(a["order_id"]), s.get_order(b["order_id"])
    check(ga["courier_id"] and gb["courier_id"], "scenario: both dispatched")
    s.tick(5000)
    for g in (ga, gb): eq(s.report(g["courier_id"], "picked_up", g["order_id"], 700).status, 200)
    eq(s.report(ga["courier_id"], "delivered", ga["order_id"], 900).status, 200)
    eq(s.report(gb["courier_id"], "delivered", gb["order_id"], 800).status, 200)
    orders, ledger = s.all_orders(), s.all_ledger(); bad = []
    for t in sample_times(orders, 5000):
        sm = s.ops("GET", "/summary?as_of=%d" % t).body
        if sm != exp_summary(orders, ledger, t): bad.append("summary as_of=%d: %r vs %r" % (t, sm, exp_summary(orders, ledger, t)))
        for o in orders:
            r = s.ops("GET", "/orders/%s?as_of=%d" % (o["order_id"], t)); e = exp_order(o, t)
            if (r.status == 404) != (e is None) or (e is not None and r.body != e): bad.append("order %s as_of=%d: %r vs %r" % (o["order_id"], t, r.body, e))
    check(not bad, "\n       ".join(bad[:5]))

# ------------------------------------------------------------------ eta
def rate_of(s, t):
    tr = s.world.get("traffic") or [{"from": 0, "seconds_per_block": 20}]
    r = tr[0]["seconds_per_block"]
    for e in tr:
        if e["from"] <= t: r = e["seconds_per_block"]
    return r

def model_etas(s, d):
    """eta of every order on a route, worked out from the routes as they stand at the highest accepted at"""
    etas = {}
    for c in s.ops("GET", "/couriers").body["couriers"]:
        if not c["route"]: continue
        cid = c["courier_id"]; t = d.leave[cid]; frm = d.dep_from[cid] or d.loc[cid]
        for st in c["route"]:
            o = d.order(st["order_id"])
            where = (o["dropoff"]["x"], o["dropoff"]["y"]) if st["action"] == "dropoff" else d.restloc(o, second=(st["action"] == "second_pickup"))
            arr = t + rate_of(s, t) * (abs(frm[0] - where[0]) + abs(frm[1] - where[1]))
            if st["action"] == "pickup": arr = max(arr, o["ready_at"])
            if st["action"] == "second_pickup": arr = max(arr, o["second_ready_at"])
            made = max(arr, s.hi)
            if st["action"] == "dropoff": etas[st["order_id"]] = made
            t, frm = made, where
    return etas

def check_etas(s, d, label=""):
    etas = model_etas(s, d); bad = []
    for o in s.all_orders():
        want = etas.get(o["order_id"]) if o["status"] in ("dispatched", "picked_up") else None
        if o["eta"] != want: bad.append("%s order %s (%s): eta %r, expected %r" % (label, o["order_id"], o["status"], o["eta"], want))
    check(not bad, "\n       ".join(bad[:5]))
    return etas

@test("ETA.1-eta-single-order", "Delivery estimates: eta = when the courier makes the dropoff if it follows its route at exactly travel_seconds (rate at leaving), waits for ready_at, and makes no stop before the highest accepted at")
def _(s):
    tr = [{"from": 0, "seconds_per_block": 20}, {"from": 1500, "seconds_per_block": 30}, {"from": 4000, "seconds_per_block": 10}]
    w = w3(caps=(1,), traffic=tr, cloc=(50, 50)); s.reset(w)
    r = s.order("u1", "r1", {"x": 30, "y": 18}, 30000, 100); eq(r.status, 201, repr(r))
    d = Driver(s)
    o = s.get_order(r.body["order"]["order_id"])
    if o["status"] == "placed": raise Skip("policy did not dispatch at placement")
    # departure at 100 from (50,50): 78 blocks at 20 -> arrives 1660; leaves the pickup at max(arrival, ready 700, highest at 100) -> rate(1660) = 30 for the last trip
    eq(o["eta"], 1660 + 30 * 26, "hand-worked eta right after dispatch")
    eq(r.body["order"]["eta"], o["eta"], "the 201 already shows the same eta")
    check_etas(s, d, "after dispatch")
    for at in (900, 1700, 2600, 5000):
        s.tick(at); check_etas(s, d, "after tick %d" % at)

@test("ETA.2-eta-multi-order-routes", "Delivery estimates: with several orders per courier, two restaurants, traffic changes and scheduled orders, every eta equals the independent model after every request")
def _(s):
    tr = [{"from": 0, "seconds_per_block": 20}, {"from": 2500, "seconds_per_block": 33}, {"from": 5000, "seconds_per_block": 12}]
    w = w3(caps=(3, 2), traffic=tr)
    w["restaurants"].append({"restaurant_id": "r2", "location": {"x": 14, "y": 20}, "prep_seconds": 300})
    s.reset(w)
    spec = [("r1", (30, 18), None), ("r2", (31, 24), None), ("r1", (25, 30), 2600), ("r2", (13, 26), None), ("r1", (40, 40), 3200), ("r2", (22, 22), None)]
    for i, (rid, dr, sch) in enumerate(spec):
        b = {"restaurant_id": rid, "dropoff": {"x": dr[0], "y": dr[1]}, "price": 70000 + i, "at": 20 * i}
        if sch: b["scheduled_for"] = sch
        r = s.cust("u1" if i % 2 else "u2", "POST", "/orders", b, key=s.key()); check(r.status in (201, 409), repr(r))
    d = Driver(s)
    etas = check_etas(s, d, "placed")
    check(len(etas) >= 3, "scenario: at least three orders on routes")
    for _ in range(40):
        if not d.step(): break
        check_etas(s, d, "after report %r" % (d.reports[-1],))
        if len(d.reports) % 4 == 0: s.tick(s.hi + 30); check_etas(s, d, "after tick")

@test("ETA.3-eta-null", "Delivery estimates: eta is null for an order that is not dispatched or picked_up, and in a read of the past (as_of)")
def _(s):
    s.reset(w3(caps=(1,)))
    o1 = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 0).body["order"]
    o2 = s.order("u1", "r1", {"x": 11, "y": 14}, 20000, 5).body["order"]
    g2 = s.get_order(o2["order_id"]); eq((g2["status"], g2["eta"]), ("placed", None), "waiting order")
    d = Driver(s)
    while d.step(): pass
    for o in s.all_orders(): eq((o["status"], o["eta"]), ("delivered", None), "delivered order")
    for t in (0, 100, s.hi):
        for o in (o1, o2):
            r = s.ops("GET", "/orders/%s?as_of=%d" % (o["order_id"], t))
            if r.status == 200: eq(r.body["eta"], None, "as_of=%d" % t)
