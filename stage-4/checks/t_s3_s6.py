from runner import test
from lib import *
import json

D = {"x": 30, "y": 18}
def body(**kw):
    b = {"restaurant_id": "r1", "dropoff": dict(D), "price": 8400, "at": 100}
    b.update(kw); return b
def post(s, b, cust="u1", key=None, **kw):
    return s.cust(cust, "POST", "/orders", b, key=key or s.key(), **kw)

# ---------------- §6 accepted order
@test("S6.1-order-fields", "§6 Accepted: 201 with the order (exact fields) and dispatches; ready_at = placed_at + prep_seconds; promised_by = ready_at + travel(restaurant, dropoff) + 900")
def _(s):
    for rid, rloc, prep, drop, at in [("r1", (10, 12), 600, (30, 18), 3605), ("r1", (200, 100), 300, (150, 120), 0), ("r1", (0, 0), 120, (399, 399), 77)]:
        s.reset(solo_world(cloc=rloc, rloc=rloc, prep=prep))
        r = post(s, body(restaurant_id=rid, dropoff={"x": drop[0], "y": drop[1]}, at=at, price=50000), cust="u2")
        eq(r.status, 201, "accepted %r" % r)
        o = r.body["order"]
        eq(o["customer_id"], "u2", "customer_id from token")
        eq(o["restaurant_id"], rid); eq(o["dropoff"], {"x": drop[0], "y": drop[1]}); eq(o["price"], 50000)
        eq(o["placed_at"], at, "placed_at = at (service takes time from at)")
        eq(o["ready_at"], at + prep, "ready_at")
        eq(o["promised_by"], at + prep + 20 * (abs(rloc[0] - drop[0]) + abs(rloc[1] - drop[1])) + 900, "promised_by")
        check(isinstance(o["order_id"], str) and o["order_id"], "order_id is a non-empty string")
        eq(r.body["dispatches"] != [] or o["status"] == "placed", True)

@test("S6.2-spec-example", "§6 the example: r1 (10,12) prep 600, dropoff (30,18), price 8400, at 3605 -> ready_at 4205, promised_by 5625")
def _(s):
    s.reset()
    r = post(s, body(at=3605)); eq(r.status, 201)
    o = r.body["order"]
    eq((o["placed_at"], o["ready_at"], o["promised_by"], o["price"]), (3605, 4205, 5625, 8400))

@test("S6.3-dispatched-in-response", "§6 If this response dispatches the order itself, the order in it already shows `dispatched`; otherwise `placed` with null courier fields")
def _(s):
    s.reset(wide_world(5))
    o, ds = s.place("u1", "r1", D, 8400, 100)   # Monitor checks status/courier_id/dispatched_at consistency
    if ds:
        eq(o["status"], "dispatched"); eq(ds[0]["order_id"], o["order_id"]); eq(o["courier_id"], ds[0]["courier_id"]); eq(o["dispatched_at"], 100)
    else:
        eq(o["status"], "placed")
    g = s.get_order(o["order_id"])
    eq(g["status"], "dispatched" if ds else "placed", "GET agrees with response")

@test("S6.4-get-order", "§6 GET /orders/{order_id} returns the order object; own customer and ops may read it")
def _(s):
    s.reset()
    o, _d = s.place("u1", "r1", D, 8400, 100)
    cur = s.get_order(o["order_id"])
    eq(s.cust("u1", "GET", "/orders/" + o["order_id"]).body, cur, "customer view = ops view")
    eq(cur["order_id"], o["order_id"]); eq(cur["price"], 8400)

@test("S6.5-unique-ids", "§6 each order has its own order_id (ids compare as strings)")
def _(s):
    s.reset(wide_world(30))
    ids = [s.place("u1", "r1", D, 8400, 100)[0]["order_id"] for _ in range(25)]
    eq(len(set(ids)), 25, "unique ids")

# ---------------- §6 refusal
@test("S6.6-no-capacity", "§6 Refused: 409 no_capacity. Nothing is created (the service may refuse an order it judges undeliverable)")
def _(s):
    s.reset(far_world())
    r = s.cust("u1", "POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 0, "y": 0}, "price": 5000, "at": 100}, key=s.key())
    eq((r.status, r.code), (409, "no_capacity"), "order no courier can reach in time %r" % r)
    eq(s.ops("GET", "/orders").body, {"orders": [], "has_more": False}, "nothing created")
    eq(s.summary()["accepted"], 0, "accepted")
    eq(s.get_courier("c1")["status"], "idle")

# ---------------- §6 validation
BAD_BODIES = [
    ("no restaurant_id", lambda: {k: v for k, v in body().items() if k != "restaurant_id"}),
    ("no dropoff", lambda: {k: v for k, v in body().items() if k != "dropoff"}),
    ("no price", lambda: {k: v for k, v in body().items() if k != "price"}),
    ("no at", lambda: {k: v for k, v in body().items() if k != "at"}),
    ("unknown restaurant", lambda: body(restaurant_id="nope")),
    ("restaurant_id int", lambda: body(restaurant_id=1)),
    ("restaurant_id null", lambda: body(restaurant_id=None)),
    ("price 999", lambda: body(price=999)),
    ("price 0", lambda: body(price=0)),
    ("price -5000", lambda: body(price=-5000)),
    ("price 100001", lambda: body(price=100001)),
    ("price string", lambda: body(price="8400")),
    ("price float", lambda: body(price=8400.5)),
    ("price true", lambda: body(price=True)),
    ("price null", lambda: body(price=None)),
    ("at -1", lambda: body(at=-1)),
    ("at string", lambda: body(at="100")),
    ("at float", lambda: body(at=100.5)),
    ("at true", lambda: body(at=True)),
    ("at null", lambda: body(at=None)),
    ("dropoff x 400", lambda: body(dropoff={"x": 400, "y": 5})),
    ("dropoff y 400", lambda: body(dropoff={"x": 5, "y": 400})),
    ("dropoff x -1", lambda: body(dropoff={"x": -1, "y": 5})),
    ("dropoff y -1", lambda: body(dropoff={"x": 5, "y": -1})),
    ("dropoff x float", lambda: body(dropoff={"x": 5.5, "y": 5})),
    ("dropoff x string", lambda: body(dropoff={"x": "5", "y": 5})),
    ("dropoff x bool", lambda: body(dropoff={"x": True, "y": 5})),
    ("dropoff missing y", lambda: body(dropoff={"x": 5})),
    ("dropoff not object", lambda: body(dropoff=[1, 2])),
    ("dropoff null", lambda: body(dropoff=None)),
    ("unknown top field", lambda: body(extra=1)),
    ("customer_id in body", lambda: body(customer_id="u1")),
    ("unknown dropoff field", lambda: body(dropoff={"x": 5, "y": 5, "z": 1})),
]

@test("S6.7-validation-422", "§4/§6 malformed body, missing field, wrong type, out-of-range value, unknown restaurant_id or unknown field (also inside dropoff) is 422 validation_failed")
def _(s):
    s.reset(); bad = []
    for name, mk in BAD_BODIES:
        r = post(s, mk())
        if not (r.status == 422 and r.code == "validation_failed"): bad.append("%s -> %r" % (name, r))
    for raw in ["not json", "", "[]", "null", "42", "\"x\"", "{", "{\"a\":1}x"]:
        r = s.cust("u1", "POST", "/orders", raw=raw, key=s.key())
        if not (r.status == 422 and r.code == "validation_failed"): bad.append("raw %r -> %r" % (raw, r))
    check(not bad, "\n       ".join(bad))
    eq(s.ops("GET", "/orders").body["orders"], [], "no order was created by an invalid request")
    eq(s.tick(0).status, 200)

@test("S6.8-bounds-accepted", "§6/§3 boundaries accepted: price 1000 and 100000, coordinates 0 and 399, at 0")
def _(s):
    s.reset(wide_world(10))
    for price in (1000, 100000):
        r = post(s, body(price=price, at=0)); eq(r.status, 201, "price %d %r" % (price, r))
    for d in [(0, 0), (399, 399), (0, 399), (399, 0)]:
        r = post(s, body(dropoff={"x": d[0], "y": d[1]}, at=0, price=100000)); eq(r.status, 201, "dropoff %r %r" % (d, r))

@test("S6.9-422-not-stale-not-raising", "§3 a 422 changes nothing and does not raise the highest at")
def _(s):
    s.reset()
    r = post(s, body(price=5, at=9000)); eq(r.status, 422)
    r = post(s, body(at=100)); eq(r.status, 201, "at 100 still fine after rejected request at 9000")

# ---------------- §6 lists
def _many(s, n, at=100, world=None):
    s.reset(world or wide_world(80))
    out = []
    for i in range(n):
        o, _d = s.place("u1", "r1", {"x": 20 + i % 5, "y": 15}, 5000 + i, at)
        out.append(o)
    return out

@test("S6.10-list-order-paging", "§6 GET /orders (ops) returns {orders, has_more} in placed_at order then order_id (string compare); default limit 50; limit 1..200; after = an order_id")
def _(s):
    os_ = _many(s, 55)
    r = s.ops("GET", "/orders"); eq(r.status, 200); eq(set(r.body), {"orders", "has_more"})
    eq(len(r.body["orders"]), 50, "default limit 50"); eq(r.body["has_more"], True)
    r = s.ops("GET", "/orders?limit=200"); eq(len(r.body["orders"]), 55); eq(r.body["has_more"], False)
    allo = r.body["orders"]
    eq([o["order_id"] for o in allo], sorted(o["order_id"] for o in os_), "all ids")
    eq(allo, sorted(allo, key=lambda o: (o["placed_at"], o["order_id"])), "sorted by (placed_at, order_id) with string comparison")
    eq({o["order_id"] for o in allo}, {o["order_id"] for o in os_})
    # paging with limit 7 through after
    got, after = [], None
    for _i in range(30):
        q = "/orders?limit=7" + ("&after=" + after if after else "")
        p = s.ops("GET", q); eq(p.status, 200)
        got += p.body["orders"]
        if not p.body["has_more"]: break
        eq(len(p.body["orders"]), 7); after = p.body["orders"][-1]["order_id"]
    eq(got, allo, "paged walk equals full list")
    last = allo[-1]["order_id"]
    eq(s.ops("GET", "/orders?after=" + last).body, {"orders": [], "has_more": False}, "after the last")
    r = s.ops("GET", "/orders?limit=1"); eq(len(r.body["orders"]), 1); eq(r.body["has_more"], True)
    r = s.ops("GET", "/orders?limit=54"); eq(len(r.body["orders"]), 54); eq(r.body["has_more"], True)
    r = s.ops("GET", "/orders?limit=55"); eq(len(r.body["orders"]), 55); eq(r.body["has_more"], False)

@test("S6.11-list-string-order", "§6 ids compare as strings, character by character: 12 orders at one `at` list in (placed_at, string order_id) order; `after` follows the same order")
def _(s):
    os_ = _many(s, 12, at=500)
    allo = s.ops("GET", "/orders?limit=200").body["orders"]
    ids = [o["order_id"] for o in allo]
    eq(ids, sorted(ids), "ties on placed_at break by order_id as a string")
    mid = ids[5]
    r = s.ops("GET", "/orders?after=" + mid).body
    eq([o["order_id"] for o in r["orders"]], ids[6:], "after = strictly following in list order")
    # mixed placed_at
    s.reset(wide_world(80)); ids2 = []
    for at in (10, 10, 20, 20, 20, 30):
        ids2.append(s.place("u1", "r1", D, 6000, at)[0])
    l2 = s.ops("GET", "/orders").body["orders"]
    eq([(o["placed_at"], o["order_id"]) for o in l2], sorted((o["placed_at"], o["order_id"]) for o in ids2))

@test("S6.12-list-status", "§6 optional `status` filter; unknown status is 422")
def _(s):
    s.reset(solo_world())
    o1, _d = s.place("u1", "r1", {"x": 10, "y": 13}, 10000, 0)
    o2, _d = s.place("u1", "r1", {"x": 10, "y": 14}, 10000, 0)
    allo = s.ops("GET", "/orders").body["orders"]
    by = {}
    for o in allo: by.setdefault(o["status"], []).append(o["order_id"])
    for st in ("placed", "dispatched", "picked_up", "delivered"):
        r = s.ops("GET", "/orders?status=" + st); eq(r.status, 200, st)
        eq([o["order_id"] for o in r.body["orders"]], by.get(st, []), "status=" + st)
    ob, at = s.dispatch_order(o1["order_id"], 0) if s.get_order(o1["order_id"])["status"] == "placed" else (s.get_order(o1["order_id"]), 0)
    s.run_order(ob, at)
    r = s.ops("GET", "/orders?status=delivered"); eq([o["order_id"] for o in r.body["orders"]], [ob["order_id"]], "delivered filter")
    for st in ("bogus", "PLACED", "", "canceled", "second_picked_up"):
        r = s.ops("GET", "/orders?status=" + st); eq((r.status, r.code), (422, "validation_failed"), "status=%r" % st)

@test("S6.13-list-422", "§6 a `limit` outside 1..200 (or not an integer) or an `after` that is not a known order is 422 validation_failed")
def _(s):
    s.reset(); o, _d = s.place("u1", "r1", D, 8400, 100); bad = []
    for q in ["limit=0", "limit=201", "limit=-1", "limit=abc", "limit=", "limit=1.5", "limit=1000000", "after=nope", "after=", "after=O000001x",
              "limit=0&after=" + o["order_id"], "status=x&limit=5"]:
        r = s.ops("GET", "/orders?" + q)
        if not (r.status == 422 and r.code == "validation_failed"): bad.append("?%s -> %r" % (q, r))
    check(not bad, "\n       ".join(bad))
    for q in ["limit=1", "limit=200", "after=" + o["order_id"]]:
        eq(s.ops("GET", "/orders?" + q).status, 200, q)

@test("S6.14-concurrent-orders", "§1/§2 50 concurrent order requests: each accepted order has a unique id, is dispatched at most once, a courier carries at most one order")
def _(s):
    import threading
    s.reset(wide_world(60))
    res = []; lk = threading.Lock()
    s.mon.paused = True
    def w(i):
        r = s.cust("u1" if i % 2 else "u2", "POST", "/orders", body(price=6000 + i, at=100, dropoff={"x": 20 + i % 9, "y": 20}), key="conc-%s-%d" % (s.tag, i))
        with lk: res.append(r)
    ts = [threading.Thread(target=w, args=(i,)) for i in range(50)]
    [t.start() for t in ts]; [t.join() for t in ts]
    s.mon.paused = False
    codes = [r.status for r in res]
    check(all(c in (201, 409) for c in codes), "unexpected statuses %r" % sorted(set(codes)))
    check(all(r.dt <= 1.0 for r in res), "a call took >1 s: %r" % max(r.dt for r in res))
    ok = [r for r in res if r.status == 201]
    check(len(ok) >= 40, "only %d of 50 easy orders accepted" % len(ok))
    audit_state(s)
    eq(len(s.all_orders()), len(ok), "orders stored = 201 responses")
    eq(len({r.body["order"]["order_id"] for r in ok}), len(ok), "unique order ids")

def audit_state(s):
    """Final-state invariants §1.1/§1.2/§1.3 from the read side."""
    orders = s.all_orders()
    carry = {}
    for o in orders:
        if o["status"] in ("dispatched", "picked_up"):
            check(o["courier_id"] is not None, "dispatched order without courier")
            check(o["courier_id"] not in carry, "§1.2 courier %s carries two orders: %s and %s" % (o["courier_id"], carry.get(o["courier_id"]), o["order_id"]))
            carry[o["courier_id"]] = o["order_id"]
    for c in s.world["couriers"]:
        cur = s.get_courier(c["courier_id"])
        if cur["status"] == "idle":
            check(c["courier_id"] not in carry, "idle courier %s still holds order %s" % (c["courier_id"], carry.get(c["courier_id"])))
        else:
            eq(cur["order_id"], carry.get(c["courier_id"]), "courier %s order_id vs the order's courier_id" % c["courier_id"])
    return orders
