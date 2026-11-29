from runner import test
from lib import *
from drv import Driver
from t3_b1 import w3
from t4_b1 import tworest, two

@test("REP.6-report-events-validation", "Reports (stage 4): event is one of picked_up, second_picked_up, delivered, offline, undo; every event except offline requires order_id; offline with order_id, unknown events and unknown fields are 422")
def _(s):
    s.reset(w3(caps=(1,)))
    P = "/couriers/c1/reports"; bad = []
    cases = [("unknown event", {"event": "arrived", "order_id": "x", "at": 5}), ("picked_up no order_id", {"event": "picked_up", "at": 5}),
             ("second_picked_up no order_id", {"event": "second_picked_up", "at": 5}), ("delivered no order_id", {"event": "delivered", "at": 5}),
             ("undo no order_id", {"event": "undo", "at": 5}), ("offline with order_id", {"event": "offline", "order_id": "x", "at": 5}),
             ("offline null order_id", {"event": "offline", "order_id": None, "at": 5}), ("event missing", {"order_id": "x", "at": 5}),
             ("event int", {"event": 1, "order_id": "x", "at": 5})]
    for name, b in cases:
        r = s.cour("c1", "POST", P, b, key=s.key())
        if not (r.status == 422 and r.code == "validation_failed"): bad.append("%s -> %r" % (name, r))
    check(not bad, "\n       ".join(bad))

@test("REP.7-second-pickup-one-restaurant", "Two-restaurant orders: second_picked_up for an order with only one restaurant is refused like any stop that is not the first stop (409 wrong_state), and nothing changes")
def _(s):
    s.reset(tworest(caps=(1,)))
    o = s.order("u1", "r1", {"x": 10, "y": 14}, 40000, 0).body["order"]
    if s.get_courier("c1")["order_ids"] != [o["order_id"]]: raise Skip("not dispatched")
    before = s.get_courier("c1")
    r = s.report("c1", "second_picked_up", o["order_id"], 2000); eq((r.status, r.code), (409, "wrong_state"))
    eq(s.get_courier("c1"), before)
    r = s.report("c1", "second_picked_up", "nope", 2000); eq((r.status, r.code), (409, "wrong_order"))

@test("CAN.6-status-filter-and-list", "Cancellations: GET /orders?status=cancelled is accepted (200), an unknown status still 422; cancelled orders keep their place in the list order")
def _(s):
    s.reset(w3(caps=(1,)))
    a = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 0).body["order"]
    b = s.order("u1", "r1", {"x": 11, "y": 14}, 20000, 10).body["order"]
    c = s.order("u1", "r1", {"x": 12, "y": 14}, 20000, 20)
    ids = [a["order_id"], b["order_id"]] + ([c.body["order"]["order_id"]] if c.status == 201 else [])
    eq(s.cancel("u1", b["order_id"], 30).status, 200)
    r = s.ops("GET", "/orders?status=cancelled"); eq(r.status, 200); eq([x["order_id"] for x in r.body["orders"]], [b["order_id"]])
    eq([x["order_id"] for x in s.ops("GET", "/orders").body["orders"]], ids)
    r = s.ops("GET", "/orders?status=canceled"); eq((r.status, r.code), (422, "validation_failed"))
    eq(s.cust("u1", "GET", "/orders/" + b["order_id"]).body["status"], "cancelled")
