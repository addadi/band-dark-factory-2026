from runner import test
from lib import *
from t_s7 import start

def cycle(s, cust, drop, price, at, rid="r1"):
    """place + dispatch + pick up at ready + deliver 20 s later; returns the delivered order."""
    o, ds = s.place(cust, rid, drop, price, at)
    cur = s.get_order(o["order_id"]); now = at
    if cur["status"] == "placed": cur, now = s.dispatch_order(o["order_id"], at)
    s.run_order(cur, max(now, cur["ready_at"]))
    return s.get_order(o["order_id"])

@test("S9.1-split-example", "§9 example: price 8400, restaurant (10,12) -> dropoff (30,18) (blocks 26): restaurant 5880, courier 860, platform 1660")
def _(s):
    s.reset(solo_world())
    o = cycle(s, "u1", {"x": 30, "y": 18}, 8400, 0)
    eq(s.all_ledger(), [{"order_id": o["order_id"], "courier_id": "c1", "restaurant_id": "r1", "price": 8400, "restaurant": 5880, "courier": 860, "platform": 1660, "second_restaurant_id": None, "second_restaurant": 0}])
    sm = s.summary(); eq((sm["restaurant_total"], sm["courier_total"], sm["platform_total"], sm["delivered"], sm["accepted"]), (5880, 860, 1660, 1, 1))

SPLIT_CASES = [(1000, (10, 13)), (1001, (10, 13)), (1003, (11, 12)), (3000, (40, 12)), (3000, (41, 12)), (3000, (39, 12)), (3000, (10, 12)),
               (8401, (50, 60)), (99999, (399, 399)), (100000, (399, 399)), (100000, (0, 0)), (12345, (10, 12)), (57, 0) ][:-1]

@test("S9.2-split-table", "§9 restaurant = floor(price×70/100); courier = min(600+10×blocks, price−restaurant); platform = the rest; parts sum to price (floor, cap and equality edges)")
def _(s):
    s.reset(solo_world()); at = 0; bad = []; rl = {"x": 10, "y": 12}
    for price, d in SPLIT_CASES:
        o = cycle(s, "u1", {"x": d[0], "y": d[1]}, price, at)
        at = max(at, o["delivered_at"]) + 1
        # courier must travel back: far dropoffs would be refused later, so reset the courier by starting a fresh world per far case
        e = [x for x in s.all_ledger() if x["order_id"] == o["order_id"]][0]
        r, c, p = split(price, rl, {"x": d[0], "y": d[1]})
        want = {"order_id": o["order_id"], "courier_id": "c1", "restaurant_id": "r1", "price": price, "restaurant": r, "courier": c, "platform": p, "second_restaurant_id": None, "second_restaurant": 0}
        if e != want: bad.append("price %d dropoff %r: expected %r got %r" % (price, d, want, e))
        if e["restaurant"] + e["courier"] + e["platform"] != price: bad.append("parts do not sum to price: %r" % e)
        s.reset(solo_world()); at = 0   # fresh state so the courier is back at the restaurant
        # re-read ledger is gone after reset; entries checked above
    check(not bad, "\n       ".join(bad))

@test("S9.3-ledger-order", "§9 `GET /ledger` lists one entry per delivered order in the order the `delivered` reports were accepted (not placement order)")
def _(s):
    s.reset(wide_world(6))
    for i in range(4):
        s.place("u1", "r1", {"x": 20 + i, "y": 15}, 7000 + 100 * i, 0)
    live = [o for o in s.all_orders() if o["status"] == "dispatched"]
    by = {}
    for o in live: by.setdefault(o["courier_id"], o)
    pick = sorted(by.values(), key=lambda o: o["order_id"], reverse=True)   # reverse of placement order
    check(len(pick) >= 2, "scenario needs two couriers carrying orders, got %r" % live)
    at = 600
    for o in pick:
        eq(s.report(o["courier_id"], "picked_up", o["order_id"], at).status, 200)
    for k, o in enumerate(pick):
        eq(s.report(o["courier_id"], "delivered", o["order_id"], at + 10 + k).status, 200)
    led = [e for e in s.all_ledger()]
    eq([e["order_id"] for e in led][:len(pick)], [o["order_id"] for o in pick], "ledger in delivered-report order")
    for e in led:
        check(set(e) == LEDGER_KEYS, "ledger entry fields: %r" % e)
    eq(led[0]["courier_id"], pick[0]["courier_id"])
    r = s.ops("GET", "/ledger"); eq(set(r.body), {"entries", "has_more"})

@test("S9.4-ledger-paging-422", "§9 /ledger limit (1..200, default 50) and after (an order_id in the ledger); a bad limit, an unknown after, or an after not in the ledger is 422 validation_failed")
def _(s):
    s.reset(wide_world(60))
    undelivered, _d = s.place("u2", "r1", {"x": 22, "y": 15}, 7000, 0)
    for i in range(54):
        s.place("u1", "r1", {"x": 20 + i % 7, "y": 15}, 5000 + i, 0)
    at = 600; delivered = []
    for _round in range(40):
        live = [o for o in s.all_orders() if o["status"] == "dispatched" and o["order_id"] != undelivered["order_id"]]
        if not live or len(delivered) >= 52: break
        for o in live:
            at += 1
            eq(s.report(o["courier_id"], "picked_up", o["order_id"], at).status, 200)
            at += 1
            eq(s.report(o["courier_id"], "delivered", o["order_id"], at).status, 200)
            delivered.append(o["order_id"])
    n = len(delivered); check(n >= 51, "scenario needs >50 deliveries, got %d" % n)
    pending = [o for o in s.all_orders() if o["status"] not in ("delivered",)]
    r = s.ops("GET", "/ledger"); eq(len(r.body["entries"]), 50, "default limit"); eq(r.body["has_more"], True)
    r = s.ops("GET", "/ledger?limit=1"); eq(len(r.body["entries"]), 1)
    full = s.ops("GET", "/ledger?limit=200").body; eq(len(full["entries"]), n); eq(full["has_more"], False)
    eq([e["order_id"] for e in full["entries"]], delivered, "ledger order = delivery order")
    got, after = [], None
    for _i in range(100):
        p = s.ops("GET", "/ledger?limit=9" + ("&after=" + after if after else "")).body
        got += p["entries"]
        if not p["has_more"]: break
        after = p["entries"][-1]["order_id"]
    eq(got, full["entries"], "paging walk")
    eq(s.ops("GET", "/ledger?after=" + delivered[-1]).body, {"entries": [], "has_more": False})
    for q in ["limit=0", "limit=201", "limit=-3", "limit=x", "after=nope", "after=" + undelivered["order_id"], "after="]:
        r = s.ops("GET", "/ledger?" + q); eq((r.status, r.code), (422, "validation_failed"), q)

# ---------------- value
def value_case(s, deliver_delta, price=8401):
    """solo order, delivered at promised_by + deliver_delta; returns summary"""
    s.reset(solo_world())
    o, ds = s.place("u1", "r1", {"x": 10, "y": 13}, price, 0)
    pb = o["promised_by"]; eq(pb, 600 + 20 + 900, "promised_by")
    cur = s.get_order(o["order_id"])
    if cur["status"] == "placed": cur, _n = s.dispatch_order(o["order_id"], 0)
    at = max(cur["ready_at"], cur["dispatched_at"])
    eq(s.report("c1", "picked_up", o["order_id"], at).status, 200)
    dat = pb + deliver_delta
    check(dat >= at, "scenario")
    eq(s.report("c1", "delivered", o["order_id"], dat).status, 200)
    return s.summary()

@test("S9.5-value-on-time", "§9 delivered, late ≤ 0 -> value = price (also early and exactly at promised_by)")
def _(s):
    for d in (-300, -1, 0):
        eq(value_case(s, d)["value"], 8401, "late=%d" % d)

@test("S9.6-value-late", "§9 delivered, 0 < late ≤ 1800 -> floor(price × (1800 − late) / 1800)")
def _(s):
    for late in (1, 7, 900, 1799, 1800):
        sm = value_case(s, late); eq(sm["value"], 8401 * (1800 - late) // 1800, "late=%d" % late)
    eq(value_case(s, 1800)["value"], 0, "late = 1800 -> 0")

@test("S9.7-value-very-late", "§9 delivered, late > 1800 -> −floor(price/2)")
def _(s):
    for late in (1801, 5000):
        sm = value_case(s, late); eq(sm["value"], -(8401 // 2), "late=%d" % late)
        eq(sm["delivered"], 1, "delivered counted"); eq(len(s.all_ledger()), 1, "still a ledger entry")

@test("S9.8-value-undelivered", "§9 accepted and still undelivered when the latest `at` is past promised_by+1800 -> −floor(price/2); an undelivered order's value does not change if delivered after that point")
def _(s):
    s.reset(solo_world())
    o, ds = s.place("u1", "r1", {"x": 10, "y": 13}, 8401, 0)
    pb = o["promised_by"]
    s.tick(pb + 1800)
    sm = s.summary(); eq((sm["accepted"], sm["delivered"]), (1, 0)); eq(sm["value"], 0, "not yet past promised_by+1800 (at == promised_by+1800)")
    s.tick(pb + 1801)
    eq(s.summary()["value"], -(8401 // 2), "past promised_by+1800")
    cur = s.get_order(o["order_id"]); eq(cur["status"], "dispatched", "§1.4 guard dispatched it")
    at = pb + 1801
    eq(s.report("c1", "picked_up", o["order_id"], at).status, 200)
    eq(s.report("c1", "delivered", o["order_id"], at + 5).status, 200)
    sm = s.summary(); eq(sm["value"], -(8401 // 2), "value unchanged after the late delivery"); eq(sm["delivered"], 1)
    eq(len(s.all_ledger()), 1)

@test("S9.9-value-sum-refusals", "§9 summary.value = sum over accepted orders that have one; refused orders are 0; accepted counts only accepted; totals are sums over the ledger")
def _(s):
    s.reset(wide_world(6))
    o1 = cycle(s, "u1", {"x": 30, "y": 18}, 8400, 0)           # on time -> 8400
    o2, _d = s.place("u2", "r1", {"x": 22, "y": 15}, 7001, 2000) # delivered late
    cur = s.get_order(o2["order_id"])
    if cur["status"] == "placed": cur, _n = s.dispatch_order(o2["order_id"], 2000)
    eq(s.report(cur["courier_id"], "picked_up", o2["order_id"], max(cur["ready_at"], 2000)).status, 200)
    late = 700; dat = cur["promised_by"] + late
    eq(s.report(cur["courier_id"], "delivered", o2["order_id"], dat).status, 200)
    o3, _d = s.place("u1", "r1", {"x": 40, "y": 40}, 9000, dat)  # left undelivered
    sm = s.summary()
    want = 8400 + 7001 * (1800 - late) // 1800
    eq(sm["value"], want, "value")
    eq((sm["accepted"], sm["delivered"], sm["at"]), (3, 2, dat))
    led = s.all_ledger(); eq(len(led), 2)
    eq(sm["restaurant_total"], sum(e["restaurant"] for e in led)); eq(sm["courier_total"], sum(e["courier"] for e in led)); eq(sm["platform_total"], sum(e["platform"] for e in led))
    eq(sm["restaurant_total"] + sm["courier_total"] + sm["platform_total"], 8400 + 7001, "totals add up to delivered prices")
    check(set(sm) == SUMMARY_KEYS, "summary fields %r" % sm)

@test("S9.10-concurrent-reports-once", "§1.5 a delivered order's price is split exactly once even under concurrent identical delivered reports")
def _(s):
    import threading
    s.reset(solo_world())
    o, _d = s.place("u1", "r1", {"x": 10, "y": 13}, 10000, 0)
    cur = s.get_order(o["order_id"])
    if cur["status"] == "placed": cur, _n = s.dispatch_order(o["order_id"], 0)
    at = max(cur["ready_at"], cur["dispatched_at"])
    eq(s.report("c1", "picked_up", o["order_id"], at).status, 200)
    res = []; lk = threading.Lock(); s.mon.paused = True
    def w(i):
        r = s.report("c1", "delivered", o["order_id"], at + 5, key="same-%s" % (i % 2))
        with lk: res.append(r)
    ts = [threading.Thread(target=w, args=(i,)) for i in range(20)]
    [t.start() for t in ts]; [t.join() for t in ts]; s.mon.paused = False
    n200 = [r for r in res if r.status == 200]
    check(n200, "no delivered report accepted: %r" % res[:3])
    eq(len(s.all_ledger()), 1, "one ledger entry"); eq(s.get_courier("c1")["delivered_count"], 1)
    check(all(r.status in (200, 409) for r in res), "statuses %r" % sorted({r.status for r in res}))
