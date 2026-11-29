from runner import test
from lib import *
from drv import Driver
from t2_cap import cap_world

def two_rest_world(caps=(3,)):
    w = cap_world(caps=caps)
    w["restaurants"].append({"restaurant_id": "r2", "location": {"x": 14, "y": 20}, "prep_seconds": 300})
    return w

def check_ledger(s, d, orders_info):
    led = {e["order_id"]: e for e in s.all_ledger()}
    bad = []
    for oid in orders_info:
        check(oid in led, "order %s not delivered" % oid)
        e = led[oid]; o = s.get_order(oid)
        want = d.expect_courier_part(o); rest = o["price"] * 70 // 100
        sec = rest // 2 if o.get("second_restaurant_id") else 0
        if (e["restaurant"], e.get("second_restaurant", 0), e["courier"], e["platform"]) != (rest - sec, sec, want, o["price"] - rest - want):
            bad.append("order %s price %d: expected restaurant %d + second %d, courier %d (pay model %d) got entry %r" % (oid, o["price"], rest - sec, sec, want, d.pay.get(oid, 0), e))
        if e["restaurant"] + e.get("second_restaurant", 0) + e["courier"] + e["platform"] != o["price"]: bad.append("parts do not sum: %r" % e)
    check(not bad, "\n       ".join(bad))

@test("PAY.1-shared-travel-one-restaurant", "Shared travel: courier = min(600 + pay, price - restaurant); pay = sum over the legs of floor(10*blocks/n) for the n orders on board (capacity 3, three orders from one restaurant)")
def _(s):
    s.reset(cap_world(caps=(3,)))
    ids = []
    for i, dr in enumerate([(30, 18), (12, 40), (60, 12)]):
        r = s.order("u1", "r1", {"x": dr[0], "y": dr[1]}, 60000 + i * 7, i); eq(r.status, 201, repr(r)); ids.append(r.body["order"]["order_id"])
    d = Driver(s); d.run()
    check(d.shared > 0, "scenario: the courier never carried two orders at once (policy gave no shared leg)")
    check_ledger(s, d, ids)

@test("PAY.2-shared-travel-two-restaurants", "Shared travel: legs between restaurants and drop-offs with 1..3 orders on board, floor per order (capacity 3, two restaurants)")
def _(s):
    s.reset(two_rest_world((3, 2)))
    ids = []
    spec = [("r1", (30, 18)), ("r2", (31, 24)), ("r1", (25, 30)), ("r2", (13, 26)), ("r1", (40, 40)), ("r2", (22, 22))]
    for i, (rid, dr) in enumerate(spec):
        r = s.order("u1" if i % 2 else "u2", rid, {"x": dr[0], "y": dr[1]}, 70001 + 131 * i, 2 * i)
        check(r.status in (201, 409), repr(r))
        if r.status == 201: ids.append(r.body["order"]["order_id"])
    check(len(ids) >= 4, "at least four accepted, got %d" % len(ids))
    d = Driver(s); d.run()
    check(d.shared > 0, "scenario: no leg with 2+ orders on board")
    check_ledger(s, d, ids)

@test("PAY.3-cap-binds", "Shared travel: courier part is capped at price - restaurant (price 1000: restaurant 700, courier 300, platform 0), also with shared legs")
def _(s):
    s.reset(cap_world(caps=(2,)))
    r1 = s.order("u1", "r1", {"x": 20, "y": 14}, 1000, 0); r2 = s.order("u1", "r1", {"x": 22, "y": 16}, 1000, 1)
    ids = [r.body["order"]["order_id"] for r in (r1, r2) if r.status == 201]
    check(ids, "orders accepted")
    d = Driver(s); d.run()
    for e in s.all_ledger():
        eq((e["restaurant"], e["courier"], e["platform"]), (700, 300, 0), repr(e))

@test("PAY.4-empty-trip-pays-nothing", "Shared travel: a trip with no order on board pays nothing: courier 50 blocks away drives to the restaurant, then 10*blocks restaurant->drop-off")
def _(s):
    w = cap_world(caps=(1,), cloc=(50, 50)); s.reset(w)
    r = s.order("u1", "r1", {"x": 30, "y": 18}, 8400, 0); eq(r.status, 201, repr(r))
    d = Driver(s); d.run()
    e = s.all_ledger()[0]
    blocks = abs(10 - 30) + abs(12 - 18)
    eq((e["restaurant"], e["courier"], e["platform"]), (5880, 600 + 10 * blocks, 8400 - 5880 - 600 - 10 * blocks), "pickup leg (no order on board) pays nothing")

@test("PAY.5-split-between-orders-floor", "Shared travel: floor(10*blocks/n) is per order: with 3 on board a 1-block leg pays 3 each (not 10/3 summed)")
def _(s):
    s.reset(cap_world(caps=(3,)))
    ids = []
    for i, dr in enumerate([(10, 13), (10, 14), (11, 14)]):
        r = s.order("u1", "r1", {"x": dr[0], "y": dr[1]}, 50000, i)
        if r.status == 201: ids.append(r.body["order"]["order_id"])
    check(len(ids) == 3, "three accepted")
    d = Driver(s); d.run()
    check_ledger(s, d, ids)

@test("PAY.6-export-midtrip-keeps-pay", "Shared travel + §11: export with 2+ orders on board after a shared leg, import, deliver: the ledger courier part includes the pay accrued before the export")
def _(s):
    s.reset(two_rest_world((3,)))
    ids = []
    for i, (rid, dr) in enumerate([("r1", (30, 18)), ("r2", (31, 24)), ("r1", (25, 30))]):
        r = s.order("u1", rid, {"x": dr[0], "y": dr[1]}, 60000 + 17 * i, i); eq(r.status, 201, repr(r)); ids.append(r.body["order"]["order_id"])
    d = Driver(s)
    for _ in range(12):
        if d.shared > 0 and any(len(v) >= 2 for v in d.onboard.values()): break
        check(d.step(), "ran out of stops before a shared leg")
    else:
        raise Skip("the route never had 2+ orders on board after a shared leg")
    check(any(v > 0 for v in d.pay.values()), "scenario: some pay accrued before the export")
    doc = s.call("GET", "/_test/export"); eq(doc.status, 200)
    w = s.world
    s.call("POST", "/_test/reset", body=solo_world()); 
    eq(s.call("POST", "/_test/import", raw=doc.raw).status, 204)
    s.world = w
    d.run()
    check_ledger(s, d, ids)

@test("CAPA.5-couriers-string-order", "GET /couriers is in courier_id order and ids compare as strings: a reset listing c10, c2, c1 returns c1, c10, c2 (also after export/import)", "explicit")
def _(s):
    w = cap_world(caps=(2, 1, 3), ids=["c10", "c2", "c1"]); s.reset(w)
    eq([c["courier_id"] for c in s.ops("GET", "/couriers").body["couriers"]], ["c1", "c10", "c2"], "reset order c10, c2, c1")
    doc = s.call("GET", "/_test/export"); eq(doc.status, 200)
    s.call("POST", "/_test/reset", body=solo_world())
    eq(s.call("POST", "/_test/import", raw=doc.raw).status, 204); s.world = w
    eq([c["courier_id"] for c in s.ops("GET", "/couriers").body["couriers"]], ["c1", "c10", "c2"], "after import")
