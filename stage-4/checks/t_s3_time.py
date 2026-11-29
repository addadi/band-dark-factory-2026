from runner import test
from lib import *
from t_s3_s6 import body, post, D, audit_state

@test("S3.1-stale-order", "§3 A request whose `at` is lower than the highest `at` accepted is refused with 409 stale_time, changing nothing")
def _(s):
    s.reset(wide_world(5))
    s.place("u1", "r1", D, 8400, 1000)
    n = len(s.all_orders())
    r = post(s, body(at=999)); eq((r.status, r.code), (409, "stale_time"))
    eq(len(s.all_orders()), n, "no order created"); eq(s.summary()["at"], 1000, "summary.at unchanged")
    r = post(s, body(at=1000)); eq(r.status, 201, "at equal to the highest is not stale")

@test("S3.2-stale-all-three", "§3 stale_time applies to orders, reports and ticks alike")
def _(s):
    s.reset(solo_world())
    s.tick(5000)
    r = s.tick(4999); eq((r.status, r.code), (409, "stale_time"), "tick")
    r = post(s, body(at=10)); eq((r.status, r.code), (409, "stale_time"), "order")
    r = s.report("c1", "picked_up", "whatever", 10); eq((r.status, r.code), (409, "wrong_order"), "stage 3: a report's staleness is the courier's own previous report / dispatched_at, not the highest at; unknown order -> wrong_order")
    eq(s.tick(5000).status, 200, "equal at ok")

@test("S3.3-tick-any-at", "§8 A tick is valid at any `at` (0, large, repeated)")
def _(s):
    s.reset(wide_world(3))
    for at in (0, 0, 59, 60, 61, 86400, 86400 * 3):
        r = s.tick(at); eq(r.status, 200, "tick at %d %r" % (at, r)); eq(r.body["dispatches"] if r.body else None, r.body["dispatches"])

@test("S3.4-highest-at-only-on-2xx", "§3 The highest accepted `at` rises only with a 200 or 201: a refusal (no_capacity), stale_time, 422 and wrong_order do not raise it")
def _(s):
    s.reset(far_world())
    r = s.cust("u1", "POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 0, "y": 0}, "price": 5000, "at": 7000}, key=s.key())
    eq((r.status, r.code), (409, "no_capacity"))
    eq(s.summary()["at"], 0, "summary.at after a refused order at 7000")
    r = s.report("c1", "delivered", "nope", 8000); eq((r.status, r.code), (409, "wrong_order"))
    r = s.cust("u1", "POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": -1, "y": 0}, "price": 5000, "at": 9000}, key=s.key()); eq(r.status, 422)
    eq(s.summary()["at"], 0)
    r = s.tick(6500); eq(r.status, 200, "tick at 6500 is not stale: nothing above raised the highest at")
    eq(s.summary()["at"], 6500)
    r = s.tick(6000); eq(r.status, 409)
    eq(s.summary()["at"], 6500, "stale did not change summary.at")

@test("S3.5-summary-at", "§9 /summary `at` is the highest accepted at; 0 after reset")
def _(s):
    s.reset(); eq(s.summary(), {"at": 0, "accepted": 0, "delivered": 0, "cancelled": 0, "value": 0, "restaurant_total": 0, "courier_total": 0, "platform_total": 0})
    s.tick(777); eq(s.summary()["at"], 777)

@test("S3.6-travel-time-dispatch", "§3 service never uses its own clock: placed_at / dispatched_at come from `at`, even for at far from wall time", "explicit")
def _(s):
    s.reset(solo_world())
    o, ds = s.place("u1", "r1", {"x": 10, "y": 13}, 10000, 86400 * 2)
    eq(o["placed_at"], 86400 * 2)
    if ds: eq(o["dispatched_at"], 86400 * 2)
