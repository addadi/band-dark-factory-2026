from runner import test
from lib import *
import json

OK_ORDER = {"restaurant_id": "r1", "dropoff": {"x": 30, "y": 18}, "price": 8400, "at": 100}

@test("S4.1-health", "§4 `GET /health` returns 200 once the service is ready (no token needed)")
def _(s):
    r = s.call("GET", "/health"); eq(r.status, 200, "health")

@test("S4.2-reset-204", "§4 `POST /_test/reset` replaces all state with the body below and returns 204")
def _(s):
    s.reset()

@test("S4.3-reset-clears-state", "§4 After a reset the highest accepted `at` is 0, every courier is `idle` at its seeded location, and there are no orders")
def _(s):
    s.reset()
    s.place("u1", "r1", {"x": 30, "y": 18}, 8400, 5000)
    s.reset()
    eq(s.ops("GET", "/orders").body, {"orders": [], "has_more": False}, "orders after reset")
    for c in s.world["couriers"]:
        eq(s.get_courier(c["courier_id"]), {"courier_id": c["courier_id"], "status": "idle", "location": c["location"], "order_id": None, "delivered_count": 0}, "courier")
    eq(s.summary()["at"], 0, "summary.at")
    r = s.tick(0); eq(r.status, 200, "tick at 0 after reset (highest at is 0, not 5000)")
    eq(s.ops("GET", "/ledger").body, {"entries": [], "has_more": False}, "ledger")

@test("S4.4-reset-new-tokens", "§4 reset replaces all state: old tokens die, new tokens work")
def _(s):
    s.reset()
    w2 = std_world(); w2["ops_token"] = "other-ops"; w2["customers"] = [{"customer_id": "u9", "token": "tu9"}]
    eq(s.call("POST", "/_test/reset", body=w2).status, 204, "reset")
    eq(s.call("GET", "/summary", token="tops").status, 401, "old ops token")
    eq(s.call("GET", "/summary", token="other-ops").status, 200, "new ops token")
    r = s.call("POST", "/orders", token="tu1", body=OK_ORDER, key=s.key()); eq(r.status, 401, "old customer token")
    s.world = w2

def _bad_resets():
    w = std_world; out = []
    def mut(f):
        x = w(); f(x); return x
    out.append(("missing restaurants", mut(lambda x: x.pop("restaurants"))))
    out.append(("missing couriers", mut(lambda x: x.pop("couriers"))))
    out.append(("missing customers", mut(lambda x: x.pop("customers"))))
    out.append(("missing ops_token", mut(lambda x: x.pop("ops_token"))))
    out.append(("unknown top-level field", mut(lambda x: x.update(extra=1))))
    out.append(("unknown field in restaurant", mut(lambda x: x["restaurants"][0].update(extra=1))))
    out.append(("unknown field in courier", mut(lambda x: x["couriers"][0].update(extra=1))))
    out.append(("unknown field in customer", mut(lambda x: x["customers"][0].update(extra=1))))
    out.append(("duplicate restaurant id", mut(lambda x: x["restaurants"][1].update(restaurant_id="r1"))))
    out.append(("duplicate courier id", mut(lambda x: x["couriers"][1].update(courier_id="c1"))))
    out.append(("duplicate customer id", mut(lambda x: x["customers"][1].update(customer_id="u1"))))
    out.append(("duplicate courier token", mut(lambda x: x["couriers"][1].update(token="tc1"))))
    out.append(("duplicate customer token", mut(lambda x: x["customers"][1].update(token="tu1"))))
    out.append(("courier token == customer token", mut(lambda x: x["couriers"][0].update(token="tu1"))))
    out.append(("ops token == courier token", mut(lambda x: x.update(ops_token="tc1"))))
    out.append(("empty restaurant id", mut(lambda x: x["restaurants"][0].update(restaurant_id=""))))
    out.append(("empty courier id", mut(lambda x: x["couriers"][0].update(courier_id=""))))
    out.append(("empty customer id", mut(lambda x: x["customers"][0].update(customer_id=""))))
    out.append(("empty courier token", mut(lambda x: x["couriers"][0].update(token=""))))
    out.append(("empty ops token", mut(lambda x: x.update(ops_token=""))))
    out.append(("non-string id", mut(lambda x: x["couriers"][0].update(courier_id=7))))
    out.append(("non-string token", mut(lambda x: x["customers"][0].update(token=5))))
    out.append(("courier x = 400", mut(lambda x: x["couriers"][0].update(location={"x": 400, "y": 0}))))
    out.append(("courier y = -1", mut(lambda x: x["couriers"][0].update(location={"x": 0, "y": -1}))))
    out.append(("restaurant x = 400", mut(lambda x: x["restaurants"][0].update(location={"x": 400, "y": 0}))))
    out.append(("location float", mut(lambda x: x["couriers"][0].update(location={"x": 1.5, "y": 0}))))
    out.append(("location bool", mut(lambda x: x["couriers"][0].update(location={"x": True, "y": 0}))))
    out.append(("location extra field", mut(lambda x: x["couriers"][0].update(location={"x": 1, "y": 0, "z": 0}))))
    out.append(("location missing y", mut(lambda x: x["couriers"][0].update(location={"x": 1}))))
    out.append(("prep_seconds string", mut(lambda x: x["restaurants"][0].update(prep_seconds="600"))))
    out.append(("prep_seconds missing", mut(lambda x: x["restaurants"][0].pop("prep_seconds"))))
    out.append(("restaurants not a list", mut(lambda x: x.update(restaurants={}))))
    out.append(("courier missing token", mut(lambda x: x["couriers"][0].pop("token"))))
    return out

@test("S4.5-reset-invalid-422", "§4 An invalid reset body is `422 validation_failed` and changes nothing (ids/tokens unique non-empty strings, locations 0..399, no unknown fields)")
def _(s):
    s.reset()
    o, _d = s.place("u1", "r1", {"x": 30, "y": 18}, 8400, 100)
    bad = []
    for name, body in _bad_resets():
        r = s.call("POST", "/_test/reset", body=body)
        if not (r.status == 422 and r.code == "validation_failed"):
            bad.append("%s -> %r" % (name, r))
    for raw in ["not json", "", "[]", "null", "42", "\"x\"", "{"]:
        r = s.call("POST", "/_test/reset", raw=raw)
        if not (r.status == 422 and r.code == "validation_failed"):
            bad.append("raw %r -> %r" % (raw, r))
    check(not bad, "invalid resets not rejected with 422 validation_failed:\n       " + "\n       ".join(bad))
    # nothing changed: old order, old tokens
    eq(s.get_order(o["order_id"])["order_id"], o["order_id"], "order survives invalid resets")
    eq(s.call("GET", "/summary", token="tops").status, 200, "old ops token still valid")

@test("S4.6-reset-no-auth", "§5 the `/_test/` endpoints require no token")
def _(s):
    r = s.call("POST", "/_test/reset", body=std_world()); eq(r.status, 204)
    r = s.call("GET", "/_test/export"); eq(r.status, 200)
    s.world = std_world()

@test("S4.7-error-shape", "§4 Errors are {\"error\": {\"code\", \"message\"}} with the status given in this document")
def _(s):
    s.reset()
    r = s.call("GET", "/summary"); eq(r.status, 401)
    eq(r.code, "unauthenticated"); check(isinstance(r.body["error"]["message"], str))
    r = s.ops("GET", "/orders/nope"); eq(r.status, 404); eq(r.code, "not_found")
    r = s.cust("u1", "POST", "/orders", {}, key=s.key()); eq(r.status, 422); eq(r.code, "validation_failed")
    r = s.cust("u1", "GET", "/summary"); eq(r.status, 403); eq(r.code, "forbidden")

# ---------------- §5 auth
ENDPOINTS = [  # method, path, body-factory
    ("POST", "/orders", OK_ORDER), ("GET", "/orders", None), ("GET", "/orders/o1", None),
    ("GET", "/couriers/c1", None), ("POST", "/couriers/c1/reports", {"event": "picked_up", "order_id": "x", "at": 1}),
    ("POST", "/ticks", {"at": 5}), ("GET", "/summary", None), ("GET", "/ledger", None),
]

@test("S5.1-401-missing", "§5 A missing token is `401 unauthenticated` (every endpoint except health and /_test/)")
def _(s):
    s.reset(); bad = []
    for m, p, b in ENDPOINTS:
        r = s.call(m, p, body=b, key=s.key() if m == "POST" else None)
        if not (r.status == 401 and r.code == "unauthenticated"): bad.append("%s %s -> %r" % (m, p, r))
    check(not bad, "\n       ".join(bad))

@test("S5.2-401-unknown", "§5 An unknown token is `401 unauthenticated`")
def _(s):
    s.reset(); bad = []
    for tok in ["nope", "tc1x", "TOPS", " tops", ""]:
        for m, p, b in ENDPOINTS:
            r = s.call(m, p, token=tok, body=b, key=s.key() if m == "POST" else None)
            if not (r.status == 401 and r.code == "unauthenticated"): bad.append("token %r %s %s -> %r" % (tok, m, p, r))
    check(not bad, "\n       ".join(bad[:10]))

@test("S5.3-401-first", "§4 the token is checked first: an unknown token with a bad path id, bad body and missing key is still 401")
def _(s):
    s.reset()
    for m, p, b in [("POST", "/orders", {"junk": 1}), ("POST", "/couriers/zzz/reports", {"x": 1}), ("POST", "/ticks", {"at": -4}), ("GET", "/orders/zzz", None), ("GET", "/orders?limit=0", None)]:
        r = s.call(m, p, token="nope", body=b)
        eq((r.status, r.code), (401, "unauthenticated"), "%s %s" % (m, p))

@test("S5.4-403-matrix", "§5 A known token not allowed to make the call is `403 forbidden` (customer: orders only; courier: own reports/record; ops: ticks and reads)")
def _(s):
    s.reset()
    o, _d = s.place("u1", "r1", {"x": 30, "y": 18}, 8400, 100)
    oid = o["order_id"]
    cases = [
        # (who, method, path, body)
        ("u1", "GET", "/orders", None), ("u1", "POST", "/ticks", {"at": 200}), ("u1", "GET", "/summary", None),
        ("u1", "GET", "/ledger", None), ("u1", "GET", "/couriers/c1", None),
        ("u1", "POST", "/couriers/c1/reports", {"event": "picked_up", "order_id": oid, "at": 200}),
        ("c1", "POST", "/orders", OK_ORDER), ("c1", "GET", "/orders", None), ("c1", "GET", "/orders/" + oid, None),
        ("c1", "POST", "/ticks", {"at": 200}), ("c1", "GET", "/summary", None), ("c1", "GET", "/ledger", None),
        ("ops", "POST", "/orders", OK_ORDER),
        ("ops", "POST", "/couriers/c1/reports", {"event": "picked_up", "order_id": oid, "at": 200}),
    ]
    tok = {"u1": "tu1", "c1": "tc1", "ops": "tops"}
    bad = []
    for who, m, p, b in cases:
        r = s.call(m, p, token=tok[who], body=b, key=s.key() if m == "POST" else None)
        if not (r.status == 403 and r.code == "forbidden"): bad.append("%s %s %s -> %r" % (who, m, p, r))
    check(not bad, "\n       ".join(bad))

@test("S5.5-allowed", "§5 customer places orders and reads own orders; courier reads own record and sends own reports; ops ticks and reads everything")
def _(s):
    s.reset()
    o, _d = s.place("u1", "r1", {"x": 30, "y": 18}, 8400, 100)
    oid = o["order_id"]
    eq(s.cust("u1", "GET", "/orders/" + oid).status, 200, "customer reads own order")
    eq(s.cour("c1", "GET", "/couriers/c1").status, 200, "courier reads own record")
    eq(s.cour("c2", "GET", "/couriers/c2").status, 200, "courier reads own record")
    eq(s.ops("GET", "/couriers/c3").status, 200, "ops reads courier")
    eq(s.ops("GET", "/orders/" + oid).status, 200, "ops reads order")
    eq(s.ops("GET", "/orders").status, 200, "ops lists orders")
    eq(s.ops("GET", "/summary").status, 200, "ops summary")
    eq(s.ops("GET", "/ledger").status, 200, "ops ledger")
    eq(s.tick(200).status, 200, "ops tick")
    r = s.cour("c1", "POST", "/couriers/c1/reports", {"event": "picked_up", "order_id": "nope", "at": 300}, key=s.key())
    eq((r.status, r.code), (409, "wrong_order"), "courier's own report reaches the state check")

@test("S5.6-courier-other-courier", "R1/§5 a courier token on another courier's record (known or unknown id) is 403, never 404; same for reports ('their own reports')", "implied")
def _(s):
    s.reset()
    for p in ["/couriers/c2", "/couriers/nope"]:
        r = s.cour("c1", "GET", p); eq((r.status, r.code), (403, "forbidden"), "GET " + p)
    for p in ["/couriers/c2/reports", "/couriers/nope/reports"]:
        r = s.cour("c1", "POST", p, {"event": "delivered", "order_id": "x", "at": 5}, key=s.key())
        eq((r.status, r.code), (403, "forbidden"), "POST " + p)

@test("S5.7-customer-other-order-404", "§5 Another customer's order is `404 not_found` to a customer, not 403; an unknown order is 404 too")
def _(s):
    s.reset()
    o, _d = s.place("u1", "r1", {"x": 30, "y": 18}, 8400, 100)
    r = s.cust("u2", "GET", "/orders/" + o["order_id"]); eq((r.status, r.code), (404, "not_found"), "other's order")
    r = s.cust("u2", "GET", "/orders/nope"); eq((r.status, r.code), (404, "not_found"), "unknown order")
    r = s.cust("u1", "GET", "/orders/nope"); eq((r.status, r.code), (404, "not_found"), "unknown order, own token")
    r = s.cust("u1", "GET", "/orders/" + o["order_id"]); eq(r.status, 200); eq(r.body["customer_id"], "u1")

@test("S5.8-403-before-404", "§4 order: what the caller may do is checked before the ids in the path (courier on unknown order id is 403; ops on unknown order is 404)")
def _(s):
    s.reset()
    r = s.cour("c1", "GET", "/orders/nope"); eq((r.status, r.code), (403, "forbidden"))
    r = s.ops("GET", "/orders/nope"); eq((r.status, r.code), (404, "not_found"))
    r = s.ops("GET", "/couriers/nope"); eq((r.status, r.code), (404, "not_found"))
    r = s.cust("u1", "GET", "/couriers/nope"); eq((r.status, r.code), (403, "forbidden"))

@test("S5.9-403-before-422", "§4 order: what the caller may do is checked before the body (customer's invalid tick body is 403; courier's invalid order body is 403)")
def _(s):
    s.reset()
    r = s.cust("u1", "POST", "/ticks", {"junk": 1}); eq((r.status, r.code), (403, "forbidden"), "no key, junk body")
    r = s.cour("c1", "POST", "/orders", {"junk": 1}); eq((r.status, r.code), (403, "forbidden"))
    r = s.cust("u1", "GET", "/orders?limit=0"); eq((r.status, r.code), (403, "forbidden"))
    r = s.cust("u1", "GET", "/ledger?limit=0"); eq((r.status, r.code), (403, "forbidden"))
