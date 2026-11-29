from runner import test
from lib import *
from t_s3_s6 import body, post, D
import threading

def far_order(at=100):
    return {"restaurant_id": "r1", "dropoff": {"x": 0, "y": 0}, "price": 5000, "at": at}

@test("S10.1-key-required", "§10 POST /orders, reports and /ticks require an Idempotency-Key of 1 to 200 characters; a missing or invalid one is 422 validation_failed")
def _(s):
    s.reset(solo_world()); bad = []
    def calls(key):
        h = {"Idempotency-Key": key} if key is not None else {}
        yield "order", s.cust("u1", "POST", "/orders", body(dropoff={"x": 10, "y": 13}, at=1), headers=h)
        yield "tick", s.ops("POST", "/ticks", {"at": 1}, headers=h)
        yield "report", s.cour("c1", "POST", "/couriers/c1/reports", {"event": "picked_up", "order_id": "x", "at": 1}, headers=h)
    for label, key in [("missing", None), ("empty", ""), ("201 chars", "k" * 201), ("1000 chars", "z" * 1000)]:
        for name, r in calls(key):
            if not (r.status == 422 and r.code == "validation_failed"): bad.append("%s key, %s -> %r" % (label, name, r))
    check(not bad, "\n       ".join(bad))
    for key in ["a", "k" * 200, "x" * 199]:
        r = s.ops("POST", "/ticks", {"at": 2}, headers={"Idempotency-Key": key}); eq(r.status, 200, "key len %d" % len(key))
    r = s.cust("u1", "POST", "/orders", body(dropoff={"x": 10, "y": 13}, at=3), headers={"Idempotency-Key": "k" * 200}); eq(r.status, 201, "200-char key on order")
    r = s.cour("c1", "POST", "/couriers/c1/reports", {"event": "picked_up", "order_id": "x", "at": 4}, headers={"Idempotency-Key": "q"}); eq((r.status, r.code), (409, "wrong_order"), "1-char key on report reaches state check")

@test("S10.2-replay-order", "§10 same key + same body returns the first response again (status and body), no second order")
def _(s):
    s.reset(wide_world(5))
    k = s.key(); b = body(at=100)
    r1 = s.cust("u1", "POST", "/orders", b, key=k); eq(r1.status, 201)
    r2 = s.cust("u1", "POST", "/orders", b, key=k)
    eq((r2.status, r2.body), (r1.status, r1.body), "replay"); 
    for _i in range(3): eq(s.cust("u1", "POST", "/orders", b, key=k).body, r1.body)
    eq(len(s.all_orders()), 1, "no second order"); eq(s.summary()["accepted"], 1)

@test("S10.3-key-reuse-409", "§10 the same key with a different body is 409 idempotency_key_reuse (order, tick, report), changing nothing")
def _(s):
    s.reset(wide_world(5))
    k = s.key(); eq(s.cust("u1", "POST", "/orders", body(at=100), key=k).status, 201)
    for b in (body(at=100, price=8401), body(at=101), body(at=100, dropoff={"x": 31, "y": 18}), body(at=100, restaurant_id="r2")):
        r = s.cust("u1", "POST", "/orders", b, key=k); eq((r.status, r.code), (409, "idempotency_key_reuse"), repr(b))
    eq(len(s.all_orders()), 1)
    k = s.key(); eq(s.tick(200, key=k).status, 200)
    r = s.tick(201, key=k); eq((r.status, r.code), (409, "idempotency_key_reuse"), "tick")
    k = s.key(); r = s.report("c001", "picked_up", "nope", 300, key=k); eq(r.code, "wrong_order")
    r = s.report("c001", "delivered", "nope", 300, key=k); eq((r.status, r.code), (409, "idempotency_key_reuse"), "report, other event")
    r = s.report("c001", "picked_up", "nope2", 300, key=k); eq((r.status, r.code), (409, "idempotency_key_reuse"), "report, other order")

@test("S10.4-scope", "§10 keys are scoped to the caller: two customers (or a customer and ops) may use the same key independently")
def _(s):
    s.reset(wide_world(5)); k = s.key()
    r1 = s.cust("u1", "POST", "/orders", body(at=100), key=k); eq(r1.status, 201)
    r2 = s.cust("u2", "POST", "/orders", body(at=100), key=k); eq(r2.status, 201, "other customer, same key, same body")
    check(r1.body["order"]["order_id"] != r2.body["order"]["order_id"], "second customer got its own order")
    eq(r2.body["order"]["customer_id"], "u2")
    r3 = s.cust("u2", "POST", "/orders", body(at=100, price=9000), key=k); eq(r3.code, "idempotency_key_reuse")
    r4 = s.ops("POST", "/ticks", {"at": 100}, key=k); eq(r4.status, 200, "ops uses the same key string")
    r5 = s.cour("c000", "POST", "/couriers/c000/reports", {"event": "picked_up", "order_id": "x", "at": 100}, key=k); eq(r5.code, "wrong_order", "courier same key string")
    eq(len(s.all_orders()), 2)

@test("S10.5-refusal-replayed", "§10 That includes a first response that was a refusal (no_capacity replays as the same 409)")
def _(s):
    s.reset(far_world())
    k = s.key(); b = far_order()
    r1 = s.cust("u1", "POST", "/orders", b, key=k); eq((r1.status, r1.code), (409, "no_capacity"))
    r2 = s.cust("u1", "POST", "/orders", b, key=k); eq((r2.status, r2.body), (r1.status, r1.body))
    eq(s.ops("GET", "/orders").body["orders"], []); eq(s.summary()["accepted"], 0)
    r3 = s.cust("u1", "POST", "/orders", far_order(at=101), key=k); eq(r3.code, "idempotency_key_reuse")

@test("S10.6-replay-before-stale", "§10 A repeat is recognised before the stale_time check, so a retry of an earlier request still returns its response (and a stored stale_time replays)")
def _(s):
    s.reset(wide_world(5))
    k = s.key(); r1 = s.cust("u1", "POST", "/orders", body(at=1000), key=k); eq(r1.status, 201)
    kt = s.key(); rt1 = s.tick(2000, key=kt); eq(rt1.status, 200)
    s.tick(9000)
    r2 = s.cust("u1", "POST", "/orders", body(at=1000), key=k); eq((r2.status, r2.body), (201, r1.body), "retry of earlier order returns its 201, not stale_time")
    rt2 = s.tick(2000, key=kt); eq((rt2.status, rt2.body), (200, rt1.body), "retry of earlier tick")
    ks = s.key(); st1 = s.tick(500, key=ks); eq((st1.status, st1.code), (409, "stale_time"))
    st2 = s.tick(500, key=ks); eq((st2.status, st2.body), (st1.status, st1.body), "stale_time response replayed")
    eq(s.summary()["at"], 9000, "replays do not move at"); eq(len(s.all_orders()), 1)

@test("S10.7-state-refusal-and-200-replay", "§10 a first response of any kind is returned again: wrong_state replays as wrong_state even after the state changed; a delivered 200 replays without a second ledger entry or count")
def _(s):
    s.reset(solo_world())
    o, _d = s.place("u1", "r1", {"x": 10, "y": 13}, 10000, 0)
    cur = s.get_order(o["order_id"])
    if cur["status"] == "placed": cur, _n = s.dispatch_order(o["order_id"], 0)
    at = max(cur["ready_at"], cur["dispatched_at"])
    kd = s.key(); r1 = s.report("c1", "delivered", o["order_id"], at, key=kd); eq((r1.status, r1.code), (409, "wrong_state"))
    kp = s.key(); p1 = s.report("c1", "picked_up", o["order_id"], at, key=kp); eq(p1.status, 200)
    r2 = s.report("c1", "delivered", o["order_id"], at, key=kd)
    eq((r2.status, r2.body), (r1.status, r1.body), "replayed wrong_state although a fresh evaluation would now succeed")
    eq(s.get_order(o["order_id"])["status"], "picked_up", "the replay changed nothing")
    kv = s.key(); d1 = s.report("c1", "delivered", o["order_id"], at + 10, key=kv); eq(d1.status, 200)
    d2 = s.report("c1", "delivered", o["order_id"], at + 10, key=kv); eq((d2.status, d2.body), (200, d1.body))
    p2 = s.report("c1", "picked_up", o["order_id"], at, key=kp); eq((p2.status, p2.body), (200, p1.body), "old picked_up replay")
    eq(len(s.all_ledger()), 1, "one ledger entry"); eq(s.get_courier("c1")["delivered_count"], 1)
    sm = s.summary(); eq(sm["delivered"], 1)

@test("S10.8-same-body-parsed", "R3/§10 'same body' is equality of the parsed JSON: key order and whitespace do not matter", "implied")
def _(s):
    s.reset(wide_world(3)); k = s.key()
    raw1 = '{"restaurant_id":"r1","dropoff":{"x":30,"y":18},"price":8400,"at":100}'
    raw2 = '{ "at": 100, "price": 8400,\n "dropoff": {"y": 18, "x": 30}, "restaurant_id": "r1" }'
    r1 = s.cust("u1", "POST", "/orders", raw=raw1, key=k); eq(r1.status, 201)
    r2 = s.cust("u1", "POST", "/orders", raw=raw2, key=k); eq((r2.status, r2.body), (201, r1.body))
    eq(len(s.all_orders()), 1)

@test("S10.9-invalid-not-stored", "R4/§4 order: the body is checked before the repeated key: an invalid body is 422 even with a key already used, and a 422 does not consume the key")
def _(s):
    s.reset(wide_world(3)); k = s.key()
    r = s.cust("u1", "POST", "/orders", body(price=5), key=k); eq(r.status, 422)
    r = s.cust("u1", "POST", "/orders", body(price=8400, at=50), key=k); eq(r.status, 201, "same key, valid body after a 422 -> accepted %r" % r)
    r = s.cust("u1", "POST", "/orders", body(price=-1), key=k); eq((r.status, r.code), (422, "validation_failed"), "body checked before key reuse")
    r = s.cust("u1", "POST", "/orders", body(extra=1), key=k); eq(r.status, 422)
    eq(len(s.all_orders()), 1)
    # 403 / 401 never consume keys either
    k2 = s.key(); r = s.cour("c000", "POST", "/orders", body(), key=k2); eq(r.status, 403)
    eq(s.cust("u1", "POST", "/orders", body(at=60), key=k2).status, 201)

@test("S10.10-tick-replay-no-second-dispatch", "§10 a repeated tick returns the first response and issues no second dispatch")
def _(s):
    s.reset(solo_world())
    s.place("u1", "r1", {"x": 10, "y": 13}, 10000, 0)
    o2, _d = s.place("u1", "r1", {"x": 10, "y": 14}, 10000, 0)
    k = s.key(); t1 = s.tick(o2["promised_by"] + 5, key=k); eq(t1.status, 200)
    t2 = s.tick(o2["promised_by"] + 5, key=k); eq((t2.status, t2.body), (200, t1.body))
    eq(len([o for o in s.all_orders() if o["status"] != "placed"]), 1, "c1 carries exactly one")

@test("S10.11-concurrent-same-key", "§1/§10 20 concurrent identical requests with one key: exactly one order, all responses identical")
def _(s):
    s.reset(wide_world(30)); k = s.key(); b = body(at=100); res = []; lk = threading.Lock(); s.mon.paused = True
    def w():
        r = s.cust("u1", "POST", "/orders", b, key=k)
        with lk: res.append(r)
    ts = [threading.Thread(target=w) for _ in range(20)]
    [t.start() for t in ts]; [t.join() for t in ts]; s.mon.paused = False
    eq({r.status for r in res}, {201}, "statuses")
    eq(len({r.raw for r in res}), 1, "identical bodies")
    eq(len(s.all_orders()), 1, "one order")
    from t_s3_s6 import audit_state; audit_state(s)

@test("S10.12-concurrent-key-race", "§10 20 concurrent requests, one key, different bodies: exactly one is accepted, the others are 409 idempotency_key_reuse")
def _(s):
    s.reset(wide_world(30)); k = s.key(); res = []; lk = threading.Lock(); s.mon.paused = True
    def w(i):
        r = s.cust("u1", "POST", "/orders", body(at=100, price=5000 + i), key=k)
        with lk: res.append(r)
    ts = [threading.Thread(target=w, args=(i,)) for i in range(20)]
    [t.start() for t in ts]; [t.join() for t in ts]; s.mon.paused = False
    eq(sorted(r.status for r in res), [201] + [409] * 19, "statuses")
    check(all(r.code == "idempotency_key_reuse" for r in res if r.status == 409), "409s are idempotency_key_reuse")
    eq(len(s.all_orders()), 1)

@test("S10.13-concurrent-mixed", "§2/§1 50 requests in flight mixing orders, ticks and reports (same `at`): no 5xx, every response valid, final state consistent")
def _(s):
    s.reset(wide_world(40)); res = []; lk = threading.Lock(); s.mon.paused = True
    def w(i):
        if i % 5 == 0: r = s.tick(100)
        elif i % 5 == 1: r = s.report("c%03d" % (i % 40), "picked_up", "nope", 100)
        else: r = s.cust("u1" if i % 2 else "u2", "POST", "/orders", body(at=100, price=5000 + i, dropoff={"x": 15 + i % 20, "y": 20}), key=s.key())
        with lk: res.append(r)
    ts = [threading.Thread(target=w, args=(i,)) for i in range(50)]
    [t.start() for t in ts]; [t.join() for t in ts]; s.mon.paused = False
    check(all(r.status < 500 for r in res), "5xx: %r" % [r for r in res if r.status >= 500][:2])
    check(all(r.dt <= 1.0 for r in res), "slow call %.2fs" % max(r.dt for r in res))
    for r in res:
        s.mon.observe("X", "/x", {}, r) if r.status >= 400 else None
    from t_s3_s6 import audit_state; audit_state(s)
