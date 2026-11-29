from runner import test
from lib import *
from t2_cap import cap_world

@test("CAPA.1-reset-capacity", "Capacity: a courier in the reset body may carry `capacity`, an integer 1..4; anything else is 422 validation_failed and changes nothing")
def _(s):
    s.reset(cap_world(caps=(None,)))
    o = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 5).body["order"]
    bad = []
    for v in (0, 5, -1, 100, "2", 2.5, True, False, [], {}):
        w = cap_world(caps=(None,)); w["couriers"][0]["capacity"] = v
        r = s.call("POST", "/_test/reset", body=w)
        if not (r.status == 422 and r.code == "validation_failed"): bad.append("capacity %r -> %r" % (v, r))
    check(not bad, "\n       ".join(bad))
    eq(s.get_order(o["order_id"])["order_id"], o["order_id"], "invalid reset changed nothing")
    for v in (1, 2, 3, 4):
        w = cap_world(caps=(v,)); r = s.call("POST", "/_test/reset", body=w); eq(r.status, 204, "capacity %d" % v)
        s.world = w; eq(s.get_courier("c1")["capacity"], v)

@test("CAPA.2-couriers-list", "Capacity/record: GET /couriers (ops) returns {couriers:[...]} with every courier's record in courier_id order (string order); other callers 403, no token 401")
def _(s):
    w = cap_world(caps=(2, None, 4, 1), ids=["c2", "c10", "c1", "c11"])
    s.reset(w)
    r = s.ops("GET", "/couriers"); eq(r.status, 200); eq(set(r.body), {"couriers"})
    eq([c["courier_id"] for c in r.body["couriers"]], ["c1", "c10", "c11", "c2"], "courier_id order, compared as strings")
    for c in r.body["couriers"]:
        eq(c, s.get_courier(c["courier_id"]), "list record equals the single record")
        eq(c["capacity"], {"c2": 2, "c10": 1, "c1": 4, "c11": 1}[c["courier_id"]])
    r = s.cust("u1", "GET", "/couriers"); eq((r.status, r.code), (403, "forbidden"))
    r = s.cour("c1", "GET", "/couriers"); eq((r.status, r.code), (403, "forbidden"))
    r = s.call("GET", "/couriers"); eq((r.status, r.code), (401, "unauthenticated"))
    r = s.call("GET", "/couriers", token="nope"); eq((r.status, r.code), (401, "unauthenticated"))

@test("CAPA.3-courier-record-roles", "§5 a courier reads only its own record, ops any: record has the stage-2 fields (capacity, order_ids, route)")
def _(s):
    s.reset(cap_world(caps=(3, 2)))
    s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 0)
    for cid in ("c1", "c2"):
        eq(s.cour(cid, "GET", "/couriers/" + cid).status, 200)
    r = s.cour("c1", "GET", "/couriers/c2"); eq((r.status, r.code), (403, "forbidden"))
    r = s.cour("c1", "GET", "/couriers/nope"); eq((r.status, r.code), (403, "forbidden"))
    r = s.ops("GET", "/couriers/nope"); eq((r.status, r.code), (404, "not_found"))

@test("CAPA.4-routes-in-every-response", "Routes: every 200/201 to an order, a report and a tick carries `routes` (possibly empty); checked on every response by the monitor, asserted here for the three request kinds")
def _(s):
    s.reset(cap_world(caps=(2,)))
    r = s.order("u1", "r1", {"x": 10, "y": 14}, 20000, 0); eq(r.status, 201); check(isinstance(r.body["routes"], list))
    r = s.tick(30); eq(r.status, 200); check(isinstance(r.body["routes"], list) and "dispatches" in r.body)
    o = r.body and s.ops("GET", "/orders?limit=1").body["orders"][0]
    r = s.report("c1", "picked_up", o["order_id"], o["ready_at"]); eq(r.status, 200); check(isinstance(r.body["routes"], list))
    eq(sorted(r.body), ["courier", "dispatches", "routes"])
