from runner import test
from lib import *
from drv import Driver
from t_s3_s6 import body, D

def cap_world(caps=(3,), rloc=(10, 12), prep=600, cloc=(10, 12), ids=None):
    w = solo_world(cloc=cloc, rloc=rloc, prep=prep)
    w["couriers"] = []
    for i, c in enumerate(caps):
        cid = ids[i] if ids else "c%d" % (i + 1)
        d = {"courier_id": cid, "location": {"x": cloc[0] + i, "y": cloc[1]}, "token": "t" + cid}
        if c is not None: d["capacity"] = c
        w["couriers"].append(d)
    return w

def held_orders(s, cid):
    return s.get_courier(cid)

@test("CAP.1-record-and-default", "Capacity: a courier without `capacity` has capacity 1; the record carries capacity, order_ids, route; idle with an empty route")
def _(s):
    s.reset(cap_world(caps=(None, 1, 2, 3, 4)))
    for c, cap in zip(s.world["couriers"], (1, 1, 2, 3, 4)):
        rec = s.get_courier(c["courier_id"])
        eq(rec, crec(c["courier_id"], c["location"], cap=cap), "fresh courier record")
        eq(s.cour(c["courier_id"], "GET", "/couriers/" + c["courier_id"]).body, rec, "courier reads its own record")

@test("CAP.2-hold-up-to-capacity", "Capacity 2/3: a courier holds at most `capacity` orders from dispatch to delivery (capacity 3 courier, 6 orders)")
def _(s):
    s.reset(cap_world(caps=(3,)))
    placed = []
    for i in range(6):
        r = s.order("u1", "r1", {"x": 10 + i, "y": 13}, 20000, 0 + i)
        check(r.status in (201, 409), repr(r))
        if r.status == 201: placed.append(r.body["order"]["order_id"])
        rec = s.get_courier("c1")   # monitor: record vs model, capacity, route validity
        check(len(rec["order_ids"]) <= 3, "§Capacity 2: holds %d with capacity 3" % len(rec["order_ids"]))
    check(len(placed) >= 3, "scenario: at least 3 easy orders accepted, got %d" % len(placed))
    d = Driver(s); d.run()
    led = s.all_ledger(); eq(sorted(e["order_id"] for e in led), sorted(placed), "every accepted order delivered once")
    eq(s.get_courier("c1")["delivered_count"], len(placed))
    eq(s.get_courier("c1")["status"], "idle")

@test("CAP.3-capacity-1-holds-one", "Capacity 2: with capacity 1 (default) a courier never holds a second order until the first is delivered")
def _(s):
    s.reset(cap_world(caps=(None,)))
    for i in range(4):
        s.order("u1", "r1", {"x": 10, "y": 13 + i}, 20000, i)
        rec = s.get_courier("c1")
        check(len(rec["order_ids"]) <= 1 and len(rec["route"]) <= 2, "capacity 1 courier holds %r" % rec["order_ids"])
    d = Driver(s); d.run()

@test("CAP.4-dispatch-order-and-routes", "Routes: `order_ids` are in dispatch order; a dispatch appends the order's pickup and dropoff to the route; a courier on its way keeps its next stop")
def _(s):
    s.reset(cap_world(caps=(4,)))
    r1 = s.order("u1", "r1", {"x": 10, "y": 14}, 30000, 0); eq(r1.status, 201)
    o1 = r1.body["order"]["order_id"]
    rec = s.get_courier("c1")
    if rec["order_ids"] != [o1]: raise Skip("policy did not dispatch the first order at placement")
    eq(rec["route"], [{"order_id": o1, "action": "pickup"}, {"order_id": o1, "action": "dropoff"}], "route of a dispatched order = [pickup, dropoff]")
    eq((rec["status"], rec["order_id"]), ("to_pickup", o1))
    seq = [o1]
    for i in range(2):
        r = s.order("u1", "r1", {"x": 10 + i, "y": 15}, 30000, 1 + i); eq(r.status, 201)
        oid = r.body["order"]["order_id"]
        rec = s.get_courier("c1")
        if oid not in rec["order_ids"]: continue
        seq.append(oid)
        eq(rec["order_ids"], seq, "order_ids in the order dispatched")
        eq(rec["route"][0], {"order_id": o1, "action": "pickup"}, "on its way: next stop kept")
        eq(sorted((x["order_id"], x["action"]) for x in rec["route"]), sorted([(o, a) for o in seq for a in ("pickup", "dropoff")]), "exactly the stops the held orders need")
    check(len(seq) >= 2, "at least two orders dispatched to the one courier with room, got %r" % seq)
    # tick while on its way: the route keeps its first stop
    r = s.tick(5); eq(r.status, 200)
    eq(s.get_courier("c1")["route"][0], {"order_id": o1, "action": "pickup"})

@test("CAP.5-capacity-4-full", "Capacity 3: no dispatch to a courier already holding `capacity` orders (4 couriers of capacity 2, 20 orders, all at once)")
def _(s):
    w = wide_world(4)
    for c in w["couriers"]: c["capacity"] = 2
    s.reset(w); ids = []
    for i in range(20):
        r = s.order("u1" if i % 2 else "u2", "r1", {"x": 15 + i % 8, "y": 15}, 15000, 0)
        if r.status == 201: ids.append(r.body["order"]["order_id"])
        eq(max(len(c["order_ids"]) for c in s.ops("GET", "/couriers").body["couriers"]) <= 2, True, "a courier holds more than its capacity")
    check(len(ids) >= 8, "got %d accepted" % len(ids))
    Driver(s).run()
    eq(len(s.all_ledger()), len(ids))

# ------------------------------------------------------------------ reports
def two_held(s):
    s.reset(cap_world(caps=(2,)))
    o1 = s.order("u1", "r1", {"x": 10, "y": 14}, 30000, 0).body["order"]
    o2 = s.order("u1", "r1", {"x": 11, "y": 15}, 30000, 1).body["order"]
    rec = s.get_courier("c1")
    if len(rec["order_ids"]) != 2: raise Skip("policy did not put two orders on one courier")
    return rec, o1, o2

@test("REP.1-wrong-order", "Reports: the courier does not hold the order (unknown id, another's, delivered) is 409 wrong_order, changing nothing")
def _(s):
    s.reset(cap_world(caps=(2, 2)))
    o = s.order("u1", "r1", {"x": 10, "y": 14}, 30000, 0).body["order"]
    holder = [c["courier_id"] for c in s.ops("GET", "/couriers").body["couriers"] if o["order_id"] in c["order_ids"]]
    check(holder, "order not dispatched")
    other = "c1" if holder[0] == "c2" else "c2"
    before = s.ops("GET", "/couriers").body
    for ev in ("picked_up", "delivered"):
        r = s.report(other, ev, o["order_id"], 10); eq((r.status, r.code), (409, "wrong_order"), "does not hold it: " + ev)
        r = s.report(holder[0], ev, "nope", 10); eq((r.status, r.code), (409, "wrong_order"), "unknown id: " + ev)
    eq(s.ops("GET", "/couriers").body, before, "nothing changed")
    Driver(s).run()
    r = s.report(holder[0], "delivered", o["order_id"], s.hi + 1); eq((r.status, r.code), (409, "wrong_order"), "delivered order is no longer held")

@test("REP.2-first-stop-rule", "Reports: a stop that is not the first stop of the route is 409 wrong_state (also before ready_at: wrong_state beats not_ready); wrong_order beats wrong_state")
def _(s):
    rec, o1, o2 = two_held(s)
    route = rec["route"]; first = route[0]
    ev = lambda st: "picked_up" if st["action"] == "pickup" else "delivered"
    # every non-first stop, reported as the matching event, is wrong_state
    for st in route[1:]:
        r = s.report("c1", ev(st), st["order_id"], 5); eq((r.status, r.code), (409, "wrong_state"), "non-first stop %r" % st)
    # the first stop's order with the other event is wrong_state
    other_ev = "delivered" if first["action"] == "pickup" else "picked_up"
    r = s.report("c1", other_ev, first["order_id"], 5); eq((r.status, r.code), (409, "wrong_state"), "first stop's order, wrong event")
    # wrong_order beats wrong_state
    r = s.report("c1", other_ev, "nope", 5); eq(r.code, "wrong_order")
    eq(s.get_courier("c1"), rec, "refusals change nothing")
    eq(s.summary()["at"], 1, "refusals do not raise the highest at")

@test("REP.3-not-ready-and-effects", "Reports: first stop pickup before ready_at is 409 not_ready; at == ready_at works; stop leaves the route, courier located at the stop, order picked_up")
def _(s):
    rec, o1, o2 = two_held(s)
    first = rec["route"][0]
    check(first["action"] == "pickup", "first stop of a fresh courier is a pickup")
    o = s.get_order(first["order_id"])
    r = s.report("c1", "picked_up", first["order_id"], o["ready_at"] - 1); eq((r.status, r.code), (409, "not_ready"))
    eq(s.get_courier("c1"), rec, "not_ready changes nothing")
    r = s.report("c1", "picked_up", first["order_id"], o["ready_at"]); eq(r.status, 200, repr(r))
    c = r.body["courier"]
    eq(c["location"], {"x": 10, "y": 12}, "located at the restaurant")
    eq(c["route"], rec["route"][1:] if not r.body["routes"] else c["route"], "stop left the route")
    check({"order_id": first["order_id"], "action": "pickup"} not in c["route"], "pickup stop is gone")
    g = s.get_order(first["order_id"]); eq((g["status"], g["picked_up_at"]), ("picked_up", o["ready_at"]))
    eq(c["order_ids"], rec["order_ids"], "still holds both")

@test("REP.4-delivered-releases", "Capacity/Reports: a delivered order is no longer held; delivered_count rises; courier located at the drop-off; route shrinks")
def _(s):
    s.reset(cap_world(caps=(2,)))
    o1 = s.order("u1", "r1", {"x": 10, "y": 14}, 30000, 0).body["order"]
    d = Driver(s)
    while True:
        rec = s.get_courier("c1")
        if rec["route"] and rec["route"][0]["action"] == "dropoff": break
        check(d.step(), "ran out of stops")
    first = rec["route"][0]
    before_n = len(rec["order_ids"])
    d.step()
    after = s.get_courier("c1")
    eq(after["delivered_count"], 1); check(first["order_id"] not in after["order_ids"], "released")
    eq(len(after["order_ids"]), before_n - 1)
    eq(after["location"], {"x": 10, "y": 14}, "located at the drop-off")

@test("REP.5-report-replay-and-validation", "Reports: validation unchanged (422), key required; stale at is stale_time before the state refusals")
def _(s):
    rec, o1, o2 = two_held(s)
    s.tick(100)
    r = s.report("c1", "picked_up", o1["order_id"], 50); eq((r.status, r.code), (409, "not_ready"), "stage 3: at 50 is a late report (not stale: after dispatch, no previous report) -> state checks apply")
    r = s.cour("c1", "POST", "/couriers/c1/reports", {"event": "picked_up", "order_id": o1["order_id"], "at": 200, "x": 1}, key=s.key()); eq(r.status, 422)

@test("GRD.1-guard-capacity-idle", "§1.4 (idle = holds no order): an accepted order past promised_by is dispatched in the response when a courier holds nothing; tick at at == promised_by (R2)", "implied")
def _(s):
    w = cap_world(caps=(1, 1), cloc=(10, 12))
    s.reset(w)
    o1 = s.order("u1", "r1", {"x": 10, "y": 13}, 10000, 0).body["order"]
    o2 = s.order("u1", "r1", {"x": 10, "y": 14}, 10000, 0).body["order"]
    g2 = s.get_order(o2["order_id"])
    if g2["status"] != "placed": raise Skip("both dispatched at placement")
    idle = [c["courier_id"] for c in s.ops("GET", "/couriers").body["couriers"] if not c["order_ids"]]
    eq(len(idle), 1)
    r = s.tick(g2["promised_by"]); eq(r.status, 200)
    eq(r.body["dispatches"], [{"courier_id": idle[0], "order_id": o2["order_id"]}])
    check(any(x["courier_id"] == idle[0] for x in r.body["routes"]), "the dispatched courier has a routes item (R10)")

@test("CAP.6-restart-keeps-policy-state", "§2 + §11: after a kill -9 restart the service continues exactly as the exporter would have: with orders planned but not yet dispatched, the same deliveries produce the same dispatches, routes and state (policy plans survive the journal replay)")
def _(s):
    import os, json, copy
    from t_s2 import restart
    if not os.environ.get("RESTART_CMD"): raise Skip("RESTART_CMD not set")
    w = wide_world(3)
    for i, c in enumerate(w["couriers"]): c["capacity"] = 1 + (i % 2)
    s.reset(w)
    queued = 0
    for i in range(14):
        r = s.order("u1" if i % 2 else "u2", "r1", {"x": 14 + i % 7, "y": 15 + i % 3}, 9000 + 13 * i, 4 * i)
        check(r.status in (201, 409), repr(r))
    queued = len([o for o in s.all_orders() if o["status"] == "placed"])
    if queued < 2: raise Skip("scenario: fewer than two orders planned but undispatched (%d)" % queued)
    d = Driver(s)
    for _ in range(3): d.step()
    queued = len([o for o in s.all_orders() if o["status"] == "placed"])
    check(queued >= 1, "scenario: orders still planned and undispatched after a few reports")
    doc = s.call("GET", "/_test/export"); eq(doc.status, 200)
    saved = (copy.deepcopy(s.leave), s.hi, copy.deepcopy(d.loc), copy.deepcopy(d.onboard), copy.deepcopy(d.dep_from), copy.deepcopy(d.pay), copy.deepcopy(d.info), len(d.reports))
    def finish(tag):
        out = []
        s.listeners.append(lambda at, resp: out.append(resp.raw))
        for i in range(6):
            r = s.order("u1" if i % 2 else "u2", "r1", {"x": 20 + i, "y": 18}, 9100 + i, s.hi + 3, key=tag + "o%d" % i); out.append(r.raw)
        steps = 0
        while d.step() and steps < 200: steps += 1
        s.listeners.pop()
        out.append(json.dumps([s.get_courier(c["courier_id"]) for c in s.world["couriers"]], sort_keys=True).encode())
        out.append(json.dumps(s.all_orders(), sort_keys=True).encode())
        out.append(json.dumps(s.all_ledger(), sort_keys=True).encode())
        return out
    def restore():
        s.leave.clear(); s.leave.update(saved[0]); s.hi = saved[1]
        d.loc.clear(); d.loc.update(saved[2]); d.onboard.clear(); d.onboard.update(saved[3]); d.dep_from.clear(); d.dep_from.update(saved[4])
        d.pay.clear(); d.pay.update(saved[5]); d.info.clear(); d.info.update(saved[6]); del d.reports[saved[7]:]
    restart(s)
    run_restart = finish("R-")
    eq(s.call("POST", "/_test/import", raw=doc.raw).status, 204)
    restore()
    run_import = finish("R-")
    eq(len(run_restart), len(run_import), "same number of responses")
    for i, (a, b) in enumerate(zip(run_restart, run_import)):
        eq(a, b, "response #%d differs between the restarted service and an import of the same state (policy plans lost in the journal?)" % i)
