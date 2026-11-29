from runner import test
from lib import *
from drv import Driver
from t2_cap import cap_world
from t2_pay import check_ledger
from t3_b1 import w3
from t3_b2 import check_etas, solo_two
from t_s3_s6 import body

def tworest(caps=(2,), prep1=600, prep2=300, traffic=None, shifts=None, cloc=(10, 12)):
    w = w3(caps=caps, traffic=traffic, shifts=shifts, cloc=cloc)
    w["restaurants"] = [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": prep1},
                        {"restaurant_id": "r2", "location": {"x": 14, "y": 20}, "prep_seconds": prep2}]
    return w

def two(s, cust="u1", drop=(30, 18), price=60000, at=0, **extra):
    b = {"restaurant_id": "r1", "second_restaurant_id": "r2", "dropoff": {"x": drop[0], "y": drop[1]}, "price": price, "at": at}
    b.update(extra)
    return s.cust(cust, "POST", "/orders", b, key=s.key())

# ------------------------------------------------------------------ two restaurants
@test("TWO.1-second-restaurant-validation", "Two-restaurant orders: second_restaurant_id must name a known restaurant other than restaurant_id; anything else is 422 validation_failed")
def _(s):
    s.reset(tworest())
    bad = {"unknown": "nope", "same as first": "r1", "empty": "", "int": 2, "list": ["r2"], "bool": True}
    fails = []
    for name, v in bad.items():
        r = s.cust("u1", "POST", "/orders", body(dropoff={"x": 30, "y": 18}, price=60000, at=0, second_restaurant_id=v), key=s.key())
        if not (r.status == 422 and r.code == "validation_failed"): fails.append("%s -> %r" % (name, r))
    check(not fails, "\n       ".join(fails))
    eq(s.ops("GET", "/orders").body["orders"], [], "nothing created")
    r = two(s); eq(r.status, 201, repr(r))

@test("TWO.2-fields-and-promise", "Two-restaurant orders: second_ready_at = placed_at + prep of the second restaurant (scheduled_for for a scheduled order); promised_by = ready + travel(r1,r2,ready) + travel(r2,drop,ready) + 900 with ready = max(ready_at, second_ready_at); null fields for one-restaurant orders")
def _(s):
    tr = [{"from": 0, "seconds_per_block": 20}, {"from": 1000, "seconds_per_block": 35}]
    for prep1, prep2 in ((600, 300), (300, 900)):
        s.reset(tworest(caps=(2, 2, 2), prep1=prep1, prep2=prep2, traffic=tr))
        rate = lambda t: 35 if t >= 1000 else 20
        r = two(s, at=100); eq(r.status, 201, repr(r)); o = r.body["order"]
        eq((o["ready_at"], o["second_ready_at"], o["second_restaurant_id"], o["second_picked_up_at"]), (100 + prep1, 100 + prep2, "r2", None))
        ready = max(o["ready_at"], o["second_ready_at"]); b12 = abs(10 - 14) + abs(12 - 20); b2d = abs(14 - 30) + abs(20 - 18)
        eq(o["promised_by"], ready + rate(ready) * b12 + rate(ready) * b2d + 900, "prep %d/%d" % (prep1, prep2))
        o1 = s.order("u2", "r1", {"x": 30, "y": 18}, 60000, 110).body["order"]
        eq((o1["second_restaurant_id"], o1["second_ready_at"], o1["second_picked_up_at"]), (None, None, None))
    # scheduled: second_ready_at = scheduled_for; earliest allowed follows from the FIRST restaurant's prep alone
    s.reset(tworest(caps=(2, 2), prep1=300, prep2=900))
    r = two(s, at=100, scheduled_for=400); eq(r.status, 201, "scheduled_for = at + prep1 is allowed although prep2 is longer: %r" % r)
    o = r.body["order"]; eq((o["ready_at"], o["second_ready_at"]), (400, 400))
    eq(two(s, at=100, scheduled_for=399).status, 422, "below at + prep1")

@test("TWO.3-stops-and-route", "Two-restaurant orders: three stops (pickup, second_pickup, dropoff), both pickups before the dropoff, a dispatch appends pickup, second pickup, dropoff; courier status to_pickup when the first stop is either pickup")
def _(s):
    s.reset(tworest(caps=(1,)))
    r = two(s, at=0); eq(r.status, 201, repr(r)); o = r.body["order"]
    rec = s.get_courier("c1")
    if rec["order_ids"] != [o["order_id"]]: raise Skip("policy did not dispatch at placement")
    stops = [(x["order_id"], x["action"]) for x in rec["route"]]
    eq(sorted(stops), sorted([(o["order_id"], "pickup"), (o["order_id"], "second_pickup"), (o["order_id"], "dropoff")]), "exactly three stops")
    eq(stops[-1][1], "dropoff", "the dropoff comes after both pickups")
    eq(rec["status"], "to_pickup", "first stop is a pickup of either kind")
    r2 = s.tick(5); eq(r2.status, 200)

@test("TWO.4-reports", "Two-restaurant orders: picked_up (first restaurant, at >= ready_at) and second_picked_up (second restaurant, at >= second_ready_at) in either order; the courier is located at that restaurant; the order stays dispatched until both are reported, then picked_up; refusals of stage 2 apply")
def _(s):
    s.reset(tworest(caps=(1,), prep1=600, prep2=900))
    r = two(s, at=0); eq(r.status, 201, repr(r)); o = r.body["order"]; oid = o["order_id"]
    rec = s.get_courier("c1")
    if rec["order_ids"] != [oid]: raise Skip("not dispatched")
    first = rec["route"][0]; second = rec["route"][1]
    ev = {"pickup": "picked_up", "second_pickup": "second_picked_up", "dropoff": "delivered"}
    rdy = {"pickup": o["ready_at"], "second_pickup": o["second_ready_at"]}
    loc = {"pickup": {"x": 10, "y": 12}, "second_pickup": {"x": 14, "y": 20}}
    # wrong_state: the second stop reported first; wrong_order for another id
    r = s.report("c1", ev[second["action"]], oid, 2000); eq((r.status, r.code), (409, "wrong_state"), "not the first stop")
    r = s.report("c1", ev[first["action"]], "nope", 2000); eq((r.status, r.code), (409, "wrong_order"))
    r = s.report("c1", ev["dropoff"], oid, 2000); eq((r.status, r.code), (409, "wrong_state"), "dropoff is not first")
    r = s.report("c1", ev[first["action"]], oid, rdy[first["action"]] - 1); eq((r.status, r.code), (409, "not_ready"), "before that restaurant's ready time")
    r = s.report("c1", ev[first["action"]], oid, rdy[first["action"]]); eq(r.status, 200, repr(r))
    g = s.get_order(oid); eq(g["status"], "dispatched", "one pickup reported: still dispatched")
    field = {"pickup": "picked_up_at", "second_pickup": "second_picked_up_at"}
    eq(g[field[first["action"]]], rdy[first["action"]]); eq(g[field[second["action"]]], None)
    eq(s.get_courier("c1")["location"], loc[first["action"]], "located at that restaurant")
    r = s.report("c1", ev[second["action"]], oid, max(rdy[second["action"]] - 1, s.hi)); eq((r.status, r.code), (409, "not_ready"), "second pickup before its ready time")
    r = s.report("c1", ev[second["action"]], oid, max(rdy[second["action"]], s.hi)); eq(r.status, 200, repr(r))
    g = s.get_order(oid); eq(g["status"], "picked_up", "both pickups reported"); check(g["picked_up_at"] is not None and g["second_picked_up_at"] is not None)
    eq(s.get_courier("c1")["location"], loc[second["action"]])
    eq(s.get_courier("c1")["status"], "to_dropoff")
    r = s.report("c1", "delivered", oid, s.hi + 50); eq(r.status, 200, repr(r))

@test("TWO.5-money", "Two-restaurant orders: restaurants = floor(70%), second_restaurant = floor(restaurants/2), restaurant = restaurants - second, courier = min(600 + pay, price - restaurants); on board from the first pickup of either kind; ledger entry gains second_restaurant_id/second_restaurant; restaurant_total sums both parts")
def _(s):
    s.reset(tworest(caps=(2,)))
    ids = []
    for i, (drop, price) in enumerate([((30, 18), 8400), ((25, 30), 60001), ((12, 28), 55555)]):
        r = two(s, drop=drop, price=price, at=2 * i)
        check(r.status in (201, 409), repr(r))
        if r.status == 201: ids.append(r.body["order"]["order_id"])
    check(ids, "scenario: accepted orders")
    r1 = s.order("u2", "r1", {"x": 22, "y": 14}, 30000, 6)
    if r1.status == 201: ids.append(r1.body["order"]["order_id"])
    d = Driver(s); d.run()
    check_ledger(s, d, ids)
    led = {e["order_id"]: e for e in s.all_ledger()}
    for oid in ids:
        e = led[oid]; o = s.get_order(oid)
        eq(set(e), LEDGER_KEYS)
        eq(e["second_restaurant_id"], o["second_restaurant_id"])
        if not o["second_restaurant_id"]: eq(e["second_restaurant"], 0)
        else:
            rs = o["price"] * 70 // 100; eq((e["second_restaurant"], e["restaurant"]), (rs // 2, rs - rs // 2))
    sm = s.summary(); eq(sm["restaurant_total"], sum(e["restaurant"] + e["second_restaurant"] for e in led.values()), "restaurant_total sums both parts")

@test("TWO.6-hand-example-money", "Two-restaurant orders: price 8400 -> restaurants 5880 (second 2940 + first 2940); price 8401 -> 5880 (second 2940, first 2940); price 1001 -> 700 (second 350, first 350); courier cap price - restaurants")
def _(s):
    for price, rs in ((8400, 5880), (8401, 5880), (1001, 700), (99999, 69999)):
        s.reset(tworest(caps=(1,)))
        r = two(s, drop=(12, 14), price=price, at=0)
        if r.status != 201: raise Skip("policy refused %d" % price)
        d = Driver(s); d.run()
        e = s.all_ledger()[0]
        eq((e["restaurant"], e["second_restaurant"]), (rs - rs // 2, rs // 2), "price %d" % price)
        eq(e["restaurant"] + e["second_restaurant"] + e["courier"] + e["platform"], price)
        check(e["courier"] <= price - rs, "courier cap")

@test("TWO.7-eta", "Two-restaurant orders: eta waits for each restaurant's ready time at its pickup (independent model after every request)")
def _(s):
    s.reset(tworest(caps=(2, 2), prep1=600, prep2=1200, traffic=[{"from": 0, "seconds_per_block": 20}, {"from": 1500, "seconds_per_block": 33}]))
    for i, drop in enumerate([(30, 18), (25, 30)]):
        r = two(s, drop=drop, at=3 * i); check(r.status in (201, 409), repr(r))
    s.order("u2", "r1", {"x": 22, "y": 14}, 30000, 9)
    d = Driver(s)
    etas = check_etas(s, d, "placed")
    check(etas, "scenario: some order on a route")
    for _ in range(12):
        if not d.step(): break
        check_etas(s, d, "after report %r" % (d.reports[-1],))

# ------------------------------------------------------------------ cancellations
@test("CAN.1-cancel-placed", "Cancellations: a placed order becomes cancelled with cancelled_at = at; 200 {order, dispatches, routes}; never dispatched; GET /orders?status=cancelled; summary.cancelled while accepted still counts it")
def _(s):
    o1, o2 = solo_two(s)
    sm0 = s.summary()
    r = s.cancel("u1", o2["order_id"], 50); eq(r.status, 200, repr(r))
    eq(set(r.body), {"order", "dispatches", "routes"})
    o = r.body["order"]; eq((o["status"], o["cancelled_at"], o["courier_id"], o["dispatched_at"], o["eta"]), ("cancelled", 50, None, None, None))
    g = s.get_order(o2["order_id"]); eq(g, o, "GET shows the same cancelled order")
    eq([x["order_id"] for x in s.ops("GET", "/orders?status=cancelled").body["orders"]], [o2["order_id"]])
    check(o2["order_id"] not in [x["order_id"] for x in s.ops("GET", "/orders?status=placed").body["orders"]], "no longer placed")
    sm = s.summary(); eq((sm["accepted"], sm["cancelled"]), (2, 1), "accepted counts cancelled orders; cancelled counts them")
    d = Driver(s); d.run()
    g = s.get_order(o2["order_id"]); eq((g["status"], g["courier_id"]), ("cancelled", None), "never dispatched")
    eq(s.get_courier("c1")["delivered_count"], 1)
    sm = s.summary(); eq((sm["accepted"], sm["delivered"], sm["cancelled"]), (2, 1, 1))
    r = s.tick(s.hi + 5000); eq(r.status, 200); eq(r.body["dispatches"], [], "a cancelled order is not dispatched, even past its promised_by")

@test("CAN.2-too-late", "Cancellations: an order in any other status (dispatched, picked_up, delivered, cancelled, one pickup of two made) is 409 too_late, changing nothing")
def _(s):
    s.reset(w3(caps=(1, 1)))
    a = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 0).body["order"]
    g = s.get_order(a["order_id"]); check(g["status"] == "dispatched", "scenario: dispatched")
    r = s.cancel("u1", a["order_id"], 10); eq((r.status, r.code), (409, "too_late"), "dispatched")
    eq(s.get_order(a["order_id"]), g, "changed nothing")
    eq(s.report(g["courier_id"], "picked_up", a["order_id"], g["ready_at"]).status, 200)
    r = s.cancel("u1", a["order_id"], s.hi + 1); eq((r.status, r.code), (409, "too_late"), "picked_up")
    eq(s.report(g["courier_id"], "delivered", a["order_id"], s.hi + 5).status, 200)
    r = s.cancel("u1", a["order_id"], s.hi + 1); eq((r.status, r.code), (409, "too_late"), "delivered")
    s.reset(tworest(caps=(1,)))
    t = two(s, at=0).body["order"]; g = s.get_order(t["order_id"])
    if g["status"] != "dispatched": raise Skip("not dispatched")
    first = s.get_courier("c1")["route"][0]
    ev = {"pickup": "picked_up", "second_pickup": "second_picked_up"}[first["action"]]
    rdy = g["ready_at"] if first["action"] == "pickup" else g["second_ready_at"]
    eq(s.report("c1", ev, t["order_id"], rdy).status, 200)
    r = s.cancel("u1", t["order_id"], s.hi + 1); eq((r.status, r.code), (409, "too_late"), "one pickup of two reported: has been picked up for a cancellation")
    s.reset(w3(caps=(1,)))
    o1, o2 = solo_two(s)
    eq(s.cancel("u1", o2["order_id"], 20).status, 200)
    r = s.cancel("u1", o2["order_id"], 30); eq((r.status, r.code), (409, "too_late"), "already cancelled")

@test("CAN.3-checks", "Cancellations: customers only (403 otherwise), another customer's / unknown order is 404, body {at} validated (422), Idempotency-Key required, stale_time before too_late, a repeat returns the first response")
def _(s):
    o1, o2 = solo_two(s)
    for who in ("ops", "c1"):
        r = (s.ops if who == "ops" else (lambda m, p, b=None, **k: s.cour("c1", m, p, b, **k)))("POST", "/orders/%s/cancel" % o2["order_id"], {"at": 50}, key=s.key())
        eq((r.status, r.code), (403, "forbidden"), who)
    r = s.call("POST", "/orders/%s/cancel" % o2["order_id"], body={"at": 50}, key=s.key()); eq((r.status, r.code), (401, "unauthenticated"))
    r = s.cancel("u2", o2["order_id"], 50); eq((r.status, r.code), (404, "not_found"), "another customer's order")
    r = s.cancel("u1", "nope", 50); eq((r.status, r.code), (404, "not_found"), "unknown order")
    r = s.cancel("u2", "nope", 50, ) ; eq(r.status, 404)
    bad = [{}, {"at": -1}, {"at": "5"}, {"at": 5.5}, {"at": True}, {"at": 50, "extra": 1}, {"order_id": "x", "at": 50}]
    for b in bad:
        r = s.cust("u1", "POST", "/orders/%s/cancel" % o2["order_id"], b, key=s.key()); eq((r.status, r.code), (422, "validation_failed"), repr(b))
    r = s.cust("u1", "POST", "/orders/%s/cancel" % o2["order_id"], {"at": 50}); eq((r.status, r.code), (422, "validation_failed"), "no Idempotency-Key")
    r = s.cust("u1", "POST", "/orders/%s/cancel" % o2["order_id"], raw="junk", key=s.key()); eq(r.status, 422)
    eq(s.get_order(o2["order_id"])["status"], "placed", "nothing changed")
    s.tick(500)
    r = s.cancel("u1", o2["order_id"], 400); eq((r.status, r.code), (409, "stale_time"), "at < highest accepted at")
    r = s.cancel("u1", o1["order_id"], 400); eq((r.status, r.code), (409, "stale_time"), "stale before too_late")
    k = s.key(); r1 = s.cancel("u1", o2["order_id"], 600, key=k); eq(r1.status, 200)
    r2 = s.cancel("u1", o2["order_id"], 600, key=k); eq((r2.status, r2.raw), (200, r1.raw), "a repeat returns the first response")
    r3 = s.cancel("u1", o2["order_id"], 601, key=k); eq((r3.status, r3.code), (409, "idempotency_key_reuse"))
    kt = s.key(); t1 = s.cancel("u1", o1["order_id"], 700, key=kt); eq((t1.status, t1.code), (409, "too_late"))
    t2 = s.cancel("u1", o1["order_id"], 700, key=kt); eq((t2.status, t2.raw), (t1.status, t1.raw), "a refusal repeats too")
    eq(s.summary()["cancelled"], 1)

@test("CAN.4-value-zero", "Cancellations: a cancelled order has value 0, even if it had already been counted as lost (undelivered past promised_by + 1800)")
def _(s):
    o1, o2 = solo_two(s)
    s.tick(o2["promised_by"] + 2000)
    before = s.summary()
    r = s.cancel("u1", o2["order_id"], s.hi + 1); eq(r.status, 200, repr(r))
    after = s.summary()
    eq(after["value"] - before["value"], o2["price"] // 2, "-floor(price/2) becomes 0")
    eq((after["accepted"], after["cancelled"]), (before["accepted"], 1))

@test("CAN.5-not-invariant-4", "Cancellations: a cancelled order does not count for invariant 4 (idle courier, order past promised_by but cancelled: no dispatch)")
def _(s):
    s.reset(w3(caps=(1, 1)))
    a = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 0).body["order"]
    s.reset(w3(caps=(1,)))
    o1, o2 = solo_two(s)
    eq(s.cancel("u1", o2["order_id"], 20).status, 200)
    d = Driver(s)
    while d.step(): pass
    r = s.tick(s.hi + 10000); eq((r.status, r.body["dispatches"]), (200, []))
