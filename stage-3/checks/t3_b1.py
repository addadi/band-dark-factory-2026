from runner import test
from lib import *
from drv import Driver
from t2_cap import cap_world
from t2_pay import check_ledger
from t_s3_s6 import body

def w3(caps=(1,), traffic=None, shifts=None, **kw):
    w = cap_world(caps=caps, **kw)
    if traffic is not None: w["traffic"] = traffic
    if shifts:
        for c, sh in zip(w["couriers"], shifts):
            if sh is not None: c["shift"] = sh
    return w

def reset_status(s, w):
    return s.call("POST", "/_test/reset", body=w)

# ------------------------------------------------------------------ traffic
@test("TRF.1-traffic-validation", "Traffic: at least one entry, first from 0, from strictly rising, seconds_per_block an integer 5..120, no other fields; anything else is 422 validation_failed and changes nothing")
def _(s):
    s.reset(w3())
    o = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 5).body["order"]
    t = lambda *e: [{"from": f, "seconds_per_block": v} for f, v in e]
    bad = {"empty list": [], "first from not 0": t((100, 20)), "from equal": t((0, 20), (0, 30)), "from falling": t((0, 20), (500, 30), (400, 40)),
           "spb 4": t((0, 4)), "spb 121": t((0, 121)), "spb 0": t((0, 0)), "spb negative": t((0, -20)), "spb float": [{"from": 0, "seconds_per_block": 20.5}],
           "spb string": [{"from": 0, "seconds_per_block": "20"}], "spb bool": [{"from": 0, "seconds_per_block": True}], "spb null": [{"from": 0, "seconds_per_block": None}],
           "from float": [{"from": 0.5, "seconds_per_block": 20}], "from negative": t((-1, 20)), "from string": [{"from": "0", "seconds_per_block": 20}],
           "extra field": [{"from": 0, "seconds_per_block": 20, "x": 1}], "missing spb": [{"from": 0}], "missing from": [{"seconds_per_block": 20}],
           "entry not object": [[0, 20]], "not a list": {"from": 0, "seconds_per_block": 20}, "null": None, "string": "x"}
    fails = []
    for name, tr in bad.items():
        w = w3(); w["traffic"] = tr
        r = s.call("POST", "/_test/reset", body=w)
        if not (r.status == 422 and r.code == "validation_failed"): fails.append("%s -> %r" % (name, r))
    check(not fails, "\n       ".join(fails))
    eq(s.get_order(o["order_id"])["order_id"], o["order_id"], "invalid resets changed nothing")
    for name, tr in {"one entry": t((0, 20)), "spb 5": t((0, 5)), "spb 120": t((0, 120)), "three": t((0, 20), (14400, 32), (21600, 20)), "late rise": t((0, 20), (1, 21))}.items():
        w = w3(traffic=tr); eq(s.call("POST", "/_test/reset", body=w).status, 204, name)
    s.reset(w3())

@test("TRF.2-promised-by-rate-at-ready", "Traffic: promised_by = ready_at + rate(ready_at) x blocks + 900, where the rate is the last entry with from <= ready_at (not the rate when the order was placed)")
def _(s):
    tr = [{"from": 0, "seconds_per_block": 20}, {"from": 1000, "seconds_per_block": 32}, {"from": 2000, "seconds_per_block": 5}]
    s.reset(w3(caps=(1,) * 8, traffic=tr))
    rate = lambda t: [e["seconds_per_block"] for e in tr if e["from"] <= t][-1]
    blocks = abs(10 - 30) + abs(12 - 18)
    for at in (100, 400, 500, 1399, 1400, 1500, 2000):   # ready_at = at + 600
        r = s.order("u1", "r1", {"x": 30, "y": 18}, 20000, at); eq(r.status, 201, repr(r))
        o = r.body["order"]
        eq(o["ready_at"], at + 600)
        eq(o["promised_by"], o["ready_at"] + rate(o["ready_at"]) * blocks + 900, "placed at %d, ready_at %d (rate %d)" % (at, o["ready_at"], rate(o["ready_at"])))

@test("TRF.3-default-rate", "Traffic: without `traffic` a block takes 20 seconds all day")
def _(s):
    s.reset(w3(caps=(1, 1)))
    for at in (0, 50000):
        o = s.order("u1", "r1", {"x": 30, "y": 18}, 20000, at).body["order"]
        eq(o["promised_by"], o["ready_at"] + 20 * 26 + 900)

@test("TRF.4-pay-counts-blocks", "Traffic: the courier's share of §9 still counts blocks, not seconds (capacity 3 courier, rate 25 s/block)")
def _(s):
    s.reset(w3(caps=(3,), traffic=[{"from": 0, "seconds_per_block": 25}]))
    ids = []
    for i, dr in enumerate([(30, 18), (12, 40), (22, 14)]):
        r = s.order("u1", "r1", {"x": dr[0], "y": dr[1]}, 60000 + i, i)
        check(r.status in (201, 409), repr(r))
        if r.status == 201: ids.append(r.body["order"]["order_id"])
    check(len(ids) >= 2, "scenario: at least two accepted, got %d" % len(ids))
    d = Driver(s); d.run()
    check_ledger(s, d, ids)

# ------------------------------------------------------------------ shifts
@test("SHF.1-shift-validation", "Shifts: shift is {start, end}, integers, 0 <= start < end, exactly those fields; anything else is 422 validation_failed")
def _(s):
    s.reset(w3())
    bad = {"empty": {}, "missing end": {"start": 0}, "missing start": {"end": 10}, "start = end": {"start": 5, "end": 5}, "start > end": {"start": 9, "end": 3},
           "start negative": {"start": -1, "end": 10}, "float start": {"start": 0.5, "end": 10}, "float end": {"start": 0, "end": 10.5}, "bool": {"start": True, "end": 10},
           "string": {"start": "0", "end": "10"}, "extra field": {"start": 0, "end": 10, "x": 1}, "list": [0, 10], "string shift": "0-10"}
    fails = []
    for name, sh in bad.items():
        w = w3(); w["couriers"][0]["shift"] = sh
        r = s.call("POST", "/_test/reset", body=w)
        if not (r.status == 422 and r.code == "validation_failed"): fails.append("%s -> %r" % (name, r))
    check(not fails, "\n       ".join(fails))
    for sh in ({"start": 0, "end": 1}, {"start": 3600, "end": 28800}, {"start": 0, "end": 10 ** 9}):
        w = w3(shifts=[sh]); eq(s.call("POST", "/_test/reset", body=w).status, 204, repr(sh))
    s.reset(w3())

@test("SHF.2-record-shift", "Shifts: the courier record gains `shift` ({start, end}, null without one)")
def _(s):
    w = w3(caps=(1, 2, 1), shifts=[{"start": 3600, "end": 28800}, None, {"start": 0, "end": 100}]); s.reset(w)
    got = {c["courier_id"]: c["shift"] for c in s.ops("GET", "/couriers").body["couriers"]}
    eq(got, {"c1": {"start": 3600, "end": 28800}, "c2": None, "c3": {"start": 0, "end": 100}})
    eq(s.cour("c1", "GET", "/couriers/c1").body["shift"], {"start": 3600, "end": 28800})

@test("SHF.3-dispatch-only-on-shift", "Shifts: a dispatch names a courier on shift at the request's at (start <= at < end); the courier off shift gets none (c1 on shift 1000-4000, c2 all day)")
def _(s):
    s.reset(w3(caps=(1, 1), shifts=[{"start": 1000, "end": 4000}, None]))
    r = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 100); eq(r.status, 201, repr(r))
    for d in r.body["dispatches"]: eq(d["courier_id"], "c2", "c1 is off shift at 100")
    eq(s.get_courier("c1")["order_ids"], [], "c1 holds nothing before its shift")
    r = s.tick(999); eq(r.status, 200)
    for d in r.body["dispatches"]: eq(d["courier_id"], "c2", "still off shift at 999")
    # the monitor asserts on every later response that no dispatch names an off-shift courier
    for at in (1000, 1001, 3999, 4000, 4001, 9000):
        r = s.order("u2", "r1", {"x": 11, "y": 15}, 20000, at); check(r.status in (201, 409), repr(r))
        if at >= 4000:
            for d in r.body.get("dispatches", []) if r.status == 201 else []: eq(d["courier_id"], "c2", "c1 is off shift again at %d" % at)

@test("SHF.4-keeps-orders-after-shift-end", "Shifts: a courier keeps the orders it holds when its shift ends and finishes its route; reports after the shift end are accepted")
def _(s):
    s.reset(w3(caps=(2,), shifts=[{"start": 0, "end": 500}]))
    ids = []
    for i, dr in enumerate([(10, 14), (12, 15)]):
        r = s.order("u1", "r1", {"x": dr[0], "y": dr[1]}, 30000, i * 10)
        if r.status == 201: ids.append(r.body["order"]["order_id"])
    check(ids and s.get_courier("c1")["order_ids"], "scenario: the courier holds an order before its shift ends")
    held = s.get_courier("c1")["order_ids"]
    d = Driver(s)
    for _ in range(2 * len(held) + 2):
        if not d.step(): break
    eq(s.get_courier("c1")["status"], "idle", "route finished although the shift ended")
    eq(s.get_courier("c1")["delivered_count"], len(held))
    check(s.hi > 500, "scenario: reports happened after the shift end (hi=%d)" % s.hi)
    r = s.order("u2", "r1", {"x": 11, "y": 15}, 20000, s.hi + 10)
    if r.status == 201: eq(r.body["dispatches"], [], "no dispatch to an off-shift courier")

@test("SHF.5-end-exclusive", "Shifts: on shift at `at` means start <= at < end: at == end is off shift, at == start is on shift")
def _(s):
    s.reset(w3(caps=(1,), shifts=[{"start": 1000, "end": 2000}]))
    r = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 2000)
    if r.status == 201: eq(r.body["dispatches"], [], "at == end: off shift")
    eq(s.get_courier("c1")["order_ids"], [])
    s.reset(w3(caps=(1,), shifts=[{"start": 1000, "end": 2000}]))
    r = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 1000)
    check(r.status in (201, 409), repr(r))
    if r.status == 201 and r.body["dispatches"]: eq(r.body["order"]["dispatched_at"], 1000, "at == start is on shift")

# ------------------------------------------------------------------ scheduled orders
@test("SCH.1-scheduled-validation", "Scheduled orders: scheduled_for is an integer >= at + prep_seconds; an earlier value (or a non-integer) is 422 validation_failed, at the body step (before stale_time)")
def _(s):
    s.reset(w3(caps=(1, 1)))
    bad = {"below by 1": 100 + 600 - 1, "zero": 0, "negative": -5, "float": 5000.5, "string": "5000", "bool": True, "list": [5000]}
    fails = []
    for name, v in bad.items():
        r = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 100, scheduled_for=v) if False else s.cust("u1", "POST", "/orders", body(dropoff={"x": 10, "y": 14}, price=20000, at=100, scheduled_for=v), key=s.key())
        if not (r.status == 422 and r.code == "validation_failed"): fails.append("%s -> %r" % (name, r))
    check(not fails, "\n       ".join(fails))
    eq(s.ops("GET", "/orders").body["orders"], [], "nothing created")
    eq(s.cust("u1", "POST", "/orders", body(dropoff={"x": 10, "y": 14}, price=20000, at=100, scheduled_for=700), key=s.key()).status, 201, "scheduled_for == at + prep is allowed")
    s.tick(5000)
    r = s.cust("u1", "POST", "/orders", body(dropoff={"x": 10, "y": 14}, price=20000, at=100, scheduled_for=100), key=s.key()); eq((r.status, r.code), (422, "validation_failed"), "body (422) before stale_time")
    k = s.key(); r = s.cust("u1", "POST", "/orders", body(dropoff={"x": 10, "y": 14}, price=20000, at=5100, scheduled_for=1), key=k); eq(r.status, 422)
    r = s.cust("u1", "POST", "/orders", body(dropoff={"x": 10, "y": 14}, price=20000, at=5100, scheduled_for=9000), key=k); eq(r.status, 201, "a 422 does not consume the key")

@test("SCH.2-scheduled-fields", "Scheduled orders: ready_at = scheduled_for; promised_by follows from ready_at (rate at ready_at); the order carries scheduled_for, null for an unscheduled order")
def _(s):
    tr = [{"from": 0, "seconds_per_block": 20}, {"from": 8000, "seconds_per_block": 40}]
    s.reset(w3(caps=(1, 1, 1), traffic=tr))
    r = s.cust("u1", "POST", "/orders", body(dropoff={"x": 30, "y": 18}, price=20000, at=100, scheduled_for=9000), key=s.key()); eq(r.status, 201, repr(r))
    o = r.body["order"]
    eq((o["scheduled_for"], o["ready_at"]), (9000, 9000))
    eq(o["promised_by"], 9000 + 40 * 26 + 900, "rate at ready_at")
    eq(s.get_order(o["order_id"])["scheduled_for"], 9000)
    r = s.cust("u1", "POST", "/orders", body(dropoff={"x": 30, "y": 18}, price=20000, at=200), key=s.key()); eq(r.status, 201)
    o2 = r.body["order"]; eq(o2["scheduled_for"], None); eq(o2["ready_at"], 800)
    lst = {x["order_id"]: x["scheduled_for"] for x in s.ops("GET", "/orders").body["orders"]}
    eq(lst, {o["order_id"]: 9000, o2["order_id"]: None})

@test("SCH.3-scheduled-pickup-ready", "Scheduled orders: picked_up needs at >= ready_at = scheduled_for")
def _(s):
    s.reset(w3(caps=(1,)))
    r = s.cust("u1", "POST", "/orders", body(dropoff={"x": 10, "y": 14}, price=20000, at=100, scheduled_for=4000), key=s.key()); eq(r.status, 201, repr(r))
    o = r.body["order"]
    cur = s.get_order(o["order_id"])
    if cur["status"] == "placed": cur, _n = s.dispatch_order(o["order_id"], 100)
    r = s.report("c1", "picked_up", o["order_id"], max(s.hi, 3999)); eq((r.status, r.code), (409, "not_ready"), "before scheduled_for")
    r = s.report("c1", "picked_up", o["order_id"], 4000); eq(r.status, 200, repr(r))
    eq(s.get_order(o["order_id"])["picked_up_at"], 4000)

@test("SCH.4-scheduled-refusal", "Scheduled orders: accepted or refused when placed, like any other (an unreachable one is 409 no_capacity and creates nothing)")
def _(s):
    s.reset(far_world())
    r = s.cust("u1", "POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 0, "y": 0}, "price": 5000, "at": 100, "scheduled_for": 200}, key=s.key())
    eq((r.status, r.code), (409, "no_capacity")); eq(s.ops("GET", "/orders").body["orders"], [])

@test("SCH.5-order-shape", "Order object: gains scheduled_for (null unless scheduled) and eta (an integer for dispatched/picked_up orders, null otherwise) — in every response and read")
def _(s):
    s.reset(w3(caps=(1, 1)))
    r = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 50); eq(r.status, 201)
    o = r.body["order"]; eq(set(o), ORDER_KEYS)
    check((o["status"] == "placed") == (o["eta"] is None), "eta null exactly for a placed order: %r" % o)
    g = s.get_order(o["order_id"]); eq(set(g), ORDER_KEYS)
    eq(s.cust("u1", "GET", "/orders/" + o["order_id"]).body, g)
