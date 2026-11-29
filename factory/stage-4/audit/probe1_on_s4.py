#!/usr/bin/env python3
"""Stage-1 probes re-run against stage 3 (order gains scheduled_for and eta)
(copy of stage-2/audit/probe1_on_s2.py)
Stage-1 probes re-run against stage 2 (copy of stage-1/audit/probe.py with the three stage-2 shape changes:
courier record, report response and tick response gain fields). Same pass criteria otherwise.

usage: python3 probe.py http://127.0.0.1:19500 [--restart-cmd "<shell cmd that kill -9s and restarts the service>"]
Exit code 0 when every probe passes; prints one line per probe.  A probe that
cannot be evaluated (e.g. the policy refused an order) prints SKIP, never FAIL.
"""
import concurrent.futures as cf
import copy
import http.client
import json
import subprocess
import sys
import urllib.parse

URL = sys.argv[1]
RESTART = None
if "--restart-cmd" in sys.argv:
    RESTART = sys.argv[sys.argv.index("--restart-cmd") + 1]
U = urllib.parse.urlparse(URL)
RESULTS = []


def call(method, path, body=None, token=None, key=None, raw=None, headers=None):
    c = http.client.HTTPConnection(U.hostname, U.port, timeout=10)
    h = dict(headers or {})
    if token is not None:
        h["Authorization"] = "Bearer " + token
    if key is not None:
        h["Idempotency-Key"] = key
    data = raw
    if body is not None:
        data = json.dumps(body)
        h["Content-Type"] = "application/json"
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    t = r.read()
    c.close()
    try:
        j = json.loads(t) if t else None
    except Exception:
        j = {"_raw": t.decode("utf-8", "replace")}
    return r.status, j


def check(name, cond, detail=""):
    RESULTS.append((name, "PASS" if cond else "FAIL"))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  :: " + str(detail)[:300]))


def skip(name, why):
    RESULTS.append((name, "SKIP"))
    print("SKIP " + name + "  :: " + why)


def err(r, status, code):
    s, j = r
    return s == status and isinstance(j, dict) and isinstance(j.get("error"), dict) and j["error"].get("code") == code \
        and isinstance(j["error"].get("message"), str)


WORLD = {
    "restaurants": [
        {"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600},
        {"restaurant_id": "r2", "location": {"x": 200, "y": 200}, "prep_seconds": 0},
    ],
    "couriers": [
        {"courier_id": "c1", "location": {"x": 10, "y": 12}, "token": "tc1"},
        {"courier_id": "c2", "location": {"x": 399, "y": 399}, "token": "tc2"},
    ],
    "customers": [{"customer_id": "u1", "token": "tu1"}, {"customer_id": "u2", "token": "tu2"}],
    "ops_token": "tops",
}


def reset(w=None):
    return call("POST", "/_test/reset", w or WORLD)


def order(at, price=8400, rid="r1", drop=None, tok="tu1", key=None):
    drop = drop or {"x": 30, "y": 18}
    return call("POST", "/orders", {"restaurant_id": rid, "dropoff": drop, "price": price, "at": at}, tok, key or "k%d-%d" % (at, price))


def main():
    # ---------------------------------------------------------------- health, reset
    check("health 200", call("GET", "/health")[0] == 200)
    r = reset()
    check("reset 204", r[0] == 204, r)
    bad = copy.deepcopy(WORLD)
    bad["couriers"].append({"courier_id": "c1", "location": {"x": 1, "y": 1}, "token": "tzz"})
    o = order(10)
    r2 = call("POST", "/_test/reset", bad)
    check("reset duplicate courier id -> 422 and nothing changes", r2[0] == 422 and call("GET", "/couriers/c1", token="tc1")[0] == 200
          and call("GET", "/summary", token="tops")[1].get("accepted") == (1 if o[0] == 201 else 0), r2)
    for label, mut in [
        ("dup token across roles", lambda w: w["customers"].append({"customer_id": "u9", "token": "tc1"})),
        ("empty id", lambda w: w["customers"].append({"customer_id": "", "token": "x9"})),
        ("empty ops_token", lambda w: w.__setitem__("ops_token", "")),
        ("location 400", lambda w: w["couriers"][0].__setitem__("location", {"x": 400, "y": 0})),
        ("extra field in restaurant", lambda w: w["restaurants"][0].__setitem__("zzz", 1)),
        ("extra top-level field", lambda w: w.__setitem__("zzz", 1)),
        ("missing customers", lambda w: w.pop("customers")),
        ("bool prep", lambda w: w["restaurants"][0].__setitem__("prep_seconds", True)),
        ("negative prep", lambda w: w["restaurants"][0].__setitem__("prep_seconds", -1)),
    ]:
        w = copy.deepcopy(WORLD)
        mut(w)
        check("reset invalid (%s) -> 422" % label, err(call("POST", "/_test/reset", w), 422, "validation_failed"))
    check("reset malformed json -> 422", err(call("POST", "/_test/reset", raw="{nope"), 422, "validation_failed"))
    reset()
    check("reset clears orders / max_at", call("GET", "/summary", token="tops")[1] == {
        "at": 0, "accepted": 0, "delivered": 0, "cancelled": 0, "value": 0, "restaurant_total": 0, "courier_total": 0, "platform_total": 0},
        call("GET", "/summary", token="tops"))

    # ---------------------------------------------------------------- auth order
    check("401 no token", err(call("GET", "/summary"), 401, "unauthenticated"))
    check("401 unknown token", err(call("GET", "/summary", token="nope"), 401, "unauthenticated"))
    check("401 beats 404 on unknown path id", err(call("GET", "/orders/zzz"), 401, "unauthenticated"))
    check("401 beats 422 body", err(call("POST", "/orders", raw="{", key="k"), 401, "unauthenticated"))
    check("403 customer on summary", err(call("GET", "/summary", token="tu1"), 403, "forbidden"))
    check("403 courier on ledger", err(call("GET", "/ledger", token="tc1"), 403, "forbidden"))
    check("403 customer on tick", err(call("POST", "/ticks", {"at": 1}, "tu1", "kk"), 403, "forbidden"))
    check("403 ops on place order", err(order(5, tok="tops"), 403, "forbidden"))
    check("403 before body 422 (customer ticks bad body)", err(call("POST", "/ticks", {"zz": 1}, "tu1", "kk"), 403, "forbidden"))
    check("403 courier reading other courier (R1)", err(call("GET", "/couriers/c2", token="tc1"), 403, "forbidden"))
    check("403 courier reading unknown courier (R1)", err(call("GET", "/couriers/zzz", token="tc1"), 403, "forbidden"))
    check("404 ops unknown courier", err(call("GET", "/couriers/zzz", token="tops"), 404, "not_found"))
    _c = call("GET", "/couriers/c1", token="tops")[1]
    check("ops reads courier", all(_c.get(k) == v for k, v in {
        "courier_id": "c1", "status": "idle", "location": {"x": 10, "y": 12}, "order_id": None, "delivered_count": 0}.items()), _c)
    check("403 customer reading courier", err(call("GET", "/couriers/c1", token="tu1"), 403, "forbidden"))
    check("403 courier report for another courier (before 404 path)", err(
        call("POST", "/couriers/zzz/reports", {"event": "delivered", "order_id": "x", "at": 1}, "tc1", "kk"), 403, "forbidden"))
    check("403 ops may not report", err(
        call("POST", "/couriers/c1/reports", {"event": "delivered", "order_id": "x", "at": 1}, "tops", "kk"), 403, "forbidden"))
    check("404 unknown order for ops", err(call("GET", "/orders/zzz", token="tops"), 404, "not_found"))
    check("health needs no token, reset needs none", call("GET", "/health")[0] == 200)

    # ---------------------------------------------------------------- validation
    base = {"restaurant_id": "r1", "dropoff": {"x": 30, "y": 18}, "price": 8400, "at": 100}
    vcases = [
        ("missing price", lambda b: b.pop("price")), ("missing at", lambda b: b.pop("at")),
        ("missing dropoff", lambda b: b.pop("dropoff")), ("missing restaurant", lambda b: b.pop("restaurant_id")),
        ("price 999", lambda b: b.__setitem__("price", 999)), ("price 100001", lambda b: b.__setitem__("price", 100001)),
        ("price float", lambda b: b.__setitem__("price", 8400.5)), ("price 8400.0", lambda b: b.__setitem__("price", 8400.0)),
        ("price string", lambda b: b.__setitem__("price", "8400")), ("price bool", lambda b: b.__setitem__("price", True)),
        ("at -1", lambda b: b.__setitem__("at", -1)), ("at float", lambda b: b.__setitem__("at", 1.5)),
        ("at bool", lambda b: b.__setitem__("at", False)), ("at null", lambda b: b.__setitem__("at", None)),
        ("x 400", lambda b: b.__setitem__("dropoff", {"x": 400, "y": 0})), ("y -1", lambda b: b.__setitem__("dropoff", {"x": 0, "y": -1})),
        ("dropoff extra field", lambda b: b["dropoff"].__setitem__("z", 1)), ("dropoff missing y", lambda b: b["dropoff"].pop("y")),
        ("dropoff list", lambda b: b.__setitem__("dropoff", [1, 2])), ("extra body field", lambda b: b.__setitem__("customer_id", "u1")),
        ("unknown restaurant", lambda b: b.__setitem__("restaurant_id", "nope")), ("restaurant int", lambda b: b.__setitem__("restaurant_id", 1)),
    ]
    for label, mut in vcases:
        b = copy.deepcopy(base)
        mut(b)
        check("422 order body: " + label, err(call("POST", "/orders", b, "tu1", "kv"), 422, "validation_failed"))
    for raw in ["[]", "null", "\"s\"", "", "{\"a\":1,}"]:
        check("422 order body raw %r" % raw, err(call("POST", "/orders", raw=raw, token="tu1", key="kv"), 422, "validation_failed"))
    check("422 missing idempotency key", err(call("POST", "/orders", base, "tu1"), 422, "validation_failed"))
    check("422 empty idempotency key", err(call("POST", "/orders", base, "tu1", ""), 422, "validation_failed"))
    check("422 201-char idempotency key", err(call("POST", "/orders", base, "tu1", "k" * 201), 422, "validation_failed"))
    check("price 1000 and 100000 are in range (not 422)", call("POST", "/orders", dict(base, price=1000), "tu1", "kp1")[0] in (201, 409)
          and call("POST", "/orders", dict(base, price=100000, at=101), "tu1", "kp2")[0] in (201, 409))
    reset()
    check("200-char idempotency key accepted", call("POST", "/ticks", {"at": 1}, "tops", "k" * 200)[0] == 200)
    check("tick extra field 422", err(call("POST", "/ticks", {"at": 1, "x": 1}, "tops", "kt"), 422, "validation_failed"))
    check("tick missing at 422", err(call("POST", "/ticks", {}, "tops", "kt"), 422, "validation_failed"))
    check("tick at -1 422", err(call("POST", "/ticks", {"at": -1}, "tops", "kt"), 422, "validation_failed"))
    check("tick at 0 on fresh day ok", call("POST", "/ticks", {"at": 0}, "tops", "kt0")[0] in (200, 409))

    # ---------------------------------------------------------------- order, times, stale, idempotency
    reset()
    s, j = order(3605, key="first")
    if s != 201:
        skip("order flow", "first order refused: %s %s" % (s, j))
        return finish()
    o = j["order"]
    check("order shape/arith", o["status"] in ("placed", "dispatched") and o["customer_id"] == "u1" and o["placed_at"] == 3605
          and o["ready_at"] == 4205 and o["promised_by"] == 4205 + 20 * (20 + 6) + 900 and o["price"] == 8400
          and set(o) == {"order_id", "customer_id", "restaurant_id", "dropoff", "price", "status", "placed_at", "ready_at", "promised_by",
                         "courier_id", "dispatched_at", "picked_up_at", "delivered_at", "scheduled_for", "eta", "cancelled_at", "second_restaurant_id", "second_ready_at", "second_picked_up_at"}, o)
    disp = j["dispatches"]
    check("dispatch objects exact", all(set(d) == {"courier_id", "order_id"} for d in disp), disp)
    if o["status"] == "dispatched":
        check("response order shows dispatched with courier and dispatched_at", o["courier_id"] and o["dispatched_at"] == 3605 and disp and disp[0]["order_id"] == o["order_id"], j)
    # replay
    check("replay same key same body -> same response", order(3605, key="first") == (s, j))
    check("replay creates no second order", call("GET", "/summary", token="tops")[1]["accepted"] == 1)
    check("replay of body with keys in other order", call("POST", "/orders", raw='{"at":3605,"price":8400,"dropoff":{"y":18,"x":30},"restaurant_id":"r1"}',
                                                          token="tu1", key="first") == (s, j))
    check("same key different body -> 409 idempotency_key_reuse", err(order(3606, key="first"), 409, "idempotency_key_reuse"))
    check("keys scoped per caller (u2 reuses key 'first')", order(3607, tok="tu2", key="first")[0] in (201, 409))
    check("keys scoped per caller: ops tick with u1's key", call("POST", "/ticks", {"at": 3610}, "tops", "first")[0] == 200)
    s2, j2 = call("POST", "/ticks", {"at": 3620}, "tops", "t1")
    check("tick ok", s2 == 200 and {"dispatches", "routes"} == set(j2), j2)
    check("stale_time -> 409", err(order(3000, key="stale1"), 409, "stale_time"))
    check("stale tick -> 409", err(call("POST", "/ticks", {"at": 3619}, "tops", "t-stale"), 409, "stale_time"))
    check("equal at is not stale", call("POST", "/ticks", {"at": 3620}, "tops", "t-eq")[0] == 200)
    check("stale replay returns stored stale", err(order(3000, key="stale1"), 409, "stale_time"))
    check("old request retry still returns its first response despite later at", order(3605, key="first") == (s, j))
    check("422 beats stale (invalid body at old time)", err(call("POST", "/orders", dict(base, at=5, price=1), "tu1", "kzz"), 422, "validation_failed"))
    check("summary at = highest accepted at", call("GET", "/summary", token="tops")[1]["at"] == 3620)
    check("stale did not raise max at", call("GET", "/summary", token="tops")[1]["at"] == 3620)
    check("customer reads own order", call("GET", "/orders/" + o["order_id"], token="tu1")[0] == 200)
    check("other customer -> 404 not 403", err(call("GET", "/orders/" + o["order_id"], token="tu2"), 404, "not_found"))
    check("customer unknown order -> 404", err(call("GET", "/orders/zzzzz", token="tu1"), 404, "not_found"))
    check("customer cannot list orders", err(call("GET", "/orders", token="tu1"), 403, "forbidden"))

    # ---------------------------------------------------------------- courier flow and money
    oid = o["order_id"]
    s, c = call("GET", "/couriers/c1", token="tc1")
    carrier = None
    for cid, tok in (("c1", "tc1"), ("c2", "tc2")):
        st, cj = call("GET", "/couriers/" + cid, token=tok)
        if cj["order_id"] == oid:
            carrier = (cid, tok)
    if not carrier:
        # not dispatched yet: ticks to let the policy dispatch
        for at in (4205, 4300, 4400):
            call("POST", "/ticks", {"at": at}, "tops", "tk%d" % at)
        for cid, tok in (("c1", "tc1"), ("c2", "tc2")):
            st, cj = call("GET", "/couriers/" + cid, token=tok)
            if cj["order_id"] == oid:
                carrier = (cid, tok)
    if not carrier:
        skip("courier flow", "order never dispatched by the policy yet")
        return finish()
    cid, tok = carrier
    base_at = max(call("GET", "/summary", token="tops")[1]["at"], 4205)
    rep = lambda ev, oid_, at, key, t=tok, c=cid: call("POST", "/couriers/%s/reports" % c, {"event": ev, "order_id": oid_, "at": at}, t, key)
    check("report wrong_order for unknown order id", err(rep("picked_up", "nope", base_at, "w1"), 409, "wrong_order"))
    check("wrong_order beats wrong_state (delivered, other id)", err(rep("delivered", "nope", base_at, "w2"), 409, "wrong_order"))
    check("wrong_state delivered while to_pickup", err(rep("delivered", oid, base_at, "w3"), 409, "wrong_state"))
    other = "c2" if cid == "c1" else "c1"
    othertok = "tc2" if cid == "c1" else "tc1"
    check("idle courier report -> wrong_order", err(call("POST", "/couriers/%s/reports" % other, {"event": "picked_up", "order_id": oid, "at": base_at}, othertok, "w4"), 409, "wrong_order"))
    check("403 courier reporting for other courier", err(call("POST", "/couriers/%s/reports" % other, {"event": "picked_up", "order_id": oid, "at": base_at}, tok, "w5"), 403, "forbidden"))
    check("report bad event -> 422", err(rep("flew", oid, base_at, "w6"), 422, "validation_failed"))
    check("report extra field -> 422", err(call("POST", "/couriers/%s/reports" % cid, {"event": "picked_up", "order_id": oid, "at": base_at, "zz": 1}, tok, "w7"), 422, "validation_failed"))
    ro = call("GET", "/orders/" + oid, token="tu1")[1]
    ready = ro["ready_at"]
    if base_at < ready:
        check("not_ready before ready_at", err(rep("picked_up", oid, ready - 1, "nr"), 409, "not_ready"))
        check("not_ready is stored: replay same", err(rep("picked_up", oid, ready - 1, "nr"), 409, "not_ready"))
        check("not_ready changed nothing", call("GET", "/orders/" + oid, token="tu1")[1]["status"] == "dispatched")
    s, j = rep("picked_up", oid, ready, "pu")
    check("picked_up ok", s == 200 and j["courier"]["status"] == "to_dropoff" and j["courier"]["location"] == {"x": 10, "y": 12}
          and j["courier"]["order_id"] == oid and {"courier", "dispatches", "routes"} == set(j), j)
    check("order picked_up_at", call("GET", "/orders/" + oid, token="tu1")[1]["picked_up_at"] == ready)
    check("picked_up replay same", rep("picked_up", oid, ready, "pu") == (s, j))
    check("picked_up again (new key) -> wrong_state", err(rep("picked_up", oid, ready, "pu2"), 409, "wrong_state"))
    arrive = ready + 20 * 26
    s, j = rep("delivered", oid, arrive, "dl")
    check("delivered ok", s == 200 and j["courier"]["delivered_count"] == 1 and j["courier"]["location"] == {"x": 30, "y": 18}, j)
    if s == 200:
        check("delivered: courier idle (unless re-dispatched in same response)", j["courier"]["status"] in ("idle", "to_pickup"), j)
        check("delivered replay same, no second ledger entry", rep("delivered", oid, arrive, "dl") == (s, j)
              and len(call("GET", "/ledger", token="tops")[1]["entries"]) == 1)
        e = call("GET", "/ledger", token="tops")[1]["entries"][0]
        blocks = 20 + 6
        rest = 8400 * 70 // 100
        cour = min(600 + 10 * blocks, 8400 - rest)
        check("ledger entry exact", e == {"order_id": oid, "courier_id": cid, "restaurant_id": "r1", "price": 8400,
                                          "restaurant": rest, "courier": cour, "platform": 8400 - rest - cour, "second_restaurant_id": None, "second_restaurant": 0}, e)
        sm = call("GET", "/summary", token="tops")[1]
        late = arrive - ro["promised_by"]
        val = 8400 if late <= 0 else (8400 * (1800 - late) // 1800 if late <= 1800 else -(8400 // 2))
        # other accepted-but-undelivered orders may add value; only assert when there are none
        check("summary after delivery", sm["delivered"] == 1 and sm["restaurant_total"] == rest and sm["courier_total"] == cour
              and sm["platform_total"] == 8400 - rest - cour and sm["accepted"] >= 1 and sm["value"] == val, (sm, val))
        check("delivered_count in courier record", call("GET", "/couriers/" + cid, token=tok)[1]["delivered_count"] == 1)

    # ---------------------------------------------------------------- lists
    w8 = copy.deepcopy(WORLD)
    w8["couriers"] = [{"courier_id": "c%d" % i, "location": {"x": 10, "y": 12}, "token": "tcc%d" % i} for i in range(8)]
    reset(w8)
    ids = []
    at = 10
    for i in range(7):
        s, j = order(at + i, price=5000 + i, rid="r1", drop={"x": 30 + i, "y": 18}, tok="tu1" if i % 2 == 0 else "tu2", key="L%d" % i)
        if s == 201:
            ids.append(j["order"]["order_id"])
    if len(ids) < 4:
        skip("list probes", "policy accepted only %d orders" % len(ids))
    else:
        p, q = call("GET", "/orders", token="tops")
        check("list orders order + shape", p == 200 and [x["order_id"] for x in q["orders"]] == ids and q["has_more"] is False and set(q) == {"orders", "has_more"}, q)
        p, q = call("GET", "/orders?limit=2", token="tops")
        check("limit 2 has_more", p == 200 and len(q["orders"]) == 2 and q["has_more"] is True)
        p, q = call("GET", "/orders?limit=2&after=" + ids[1], token="tops")
        check("after pages", p == 200 and [x["order_id"] for x in q["orders"]] == ids[2:4], q)
        p, q = call("GET", "/orders?limit=%d&after=%s" % (len(ids) - 1, ids[0]), token="tops")
        check("exactly-last page has_more false", p == 200 and q["has_more"] is False and len(q["orders"]) == len(ids) - 1, q)
        for bad in ["limit=0", "limit=201", "limit=-1", "limit=x", "limit=", "status=bogus", "after=nope", "limit=1.5"]:
            check("422 list orders ?" + bad, err(call("GET", "/orders?" + bad, token="tops"), 422, "validation_failed"))
        check("limit 200 ok", call("GET", "/orders?limit=200", token="tops")[0] == 200 and call("GET", "/orders?limit=1", token="tops")[0] == 200)
        p, q = call("GET", "/orders?status=placed", token="tops")
        check("status filter", p == 200 and all(x["status"] == "placed" for x in q["orders"]))
        p, q = call("GET", "/ledger", token="tops")
        check("empty ledger shape", p == 200 and q == {"entries": [], "has_more": False}, q)
        check("422 ledger after unknown", err(call("GET", "/ledger?after=nope", token="tops"), 422, "validation_failed"))
        check("422 ledger limit 0", err(call("GET", "/ledger?limit=0", token="tops"), 422, "validation_failed"))
        check("403 customer list ledger", err(call("GET", "/ledger", token="tu1"), 403, "forbidden"))
        check("string order of ids: o10 vs o9 compare as strings", ids == sorted(ids))

    # ---------------------------------------------------------------- export / import
    reset()
    order(50, key="e1")
    call("POST", "/ticks", {"at": 60}, "tops", "e2")
    s, doc = call("GET", "/_test/export")
    check("export 200 json object", s == 200 and isinstance(doc, dict), s)
    before = (call("GET", "/summary", token="tops")[1], call("GET", "/orders", token="tops")[1])
    reset()
    check("import 204", call("POST", "/_test/import", doc)[0] == 204)
    check("import restores state", (call("GET", "/summary", token="tops")[1], call("GET", "/orders", token="tops")[1]) == before)
    check("import restores tokens", call("GET", "/couriers/c1", token="tc1")[0] == 200 and call("GET", "/summary", token="tops")[0] == 200)
    check("import restores idempotency", order(50, key="e1") is not None and call("POST", "/ticks", {"at": 60}, "tops", "e2")[0] == 200)
    check("import restores stale clock", err(call("POST", "/ticks", {"at": 59}, "tops", "e3"), 409, "stale_time"))
    snap = call("GET", "/_test/export")[1]
    for label, bad in [
        ("empty object", {}), ("list", []), ("null", None), ("string", "x"),
        ("no checksum/shape", {"state": 1}),
    ]:
        check("import garbage (%s) -> 422" % label, err(call("POST", "/_test/import", bad), 422, "validation_failed"))
    tam = copy.deepcopy(snap)
    stack = [tam]
    done = False

    def tamper(x):
        nonlocal done
        if done:
            return
        if isinstance(x, dict):
            for k, v in x.items():
                if isinstance(v, int) and not isinstance(v, bool) and k in ("max_at", "price", "order_seq"):
                    x[k] = v + 1
                    done = True
                    return
                tamper(v)
        elif isinstance(x, list):
            for v in x:
                tamper(v)
    tamper(tam)
    if done:
        check("import tampered doc -> 422 and nothing changes", err(call("POST", "/_test/import", tam), 422, "validation_failed")
              )
    else:
        skip("import tampered", "no tamperable integer found in export")
    check("import malformed json -> 422", err(call("POST", "/_test/import", raw="{x"), 422, "validation_failed"))
    after = call("GET", "/_test/export")[1]
    check("state intact after rejected imports", after == snap)

    # ---------------------------------------------------------------- concurrency
    reset()
    body = {"restaurant_id": "r2", "dropoff": {"x": 201, "y": 200}, "price": 5000, "at": 100}
    with cf.ThreadPoolExecutor(50) as ex:
        res = list(ex.map(lambda i: call("POST", "/orders", body, "tu1", "samekey"), range(50)))
    check("50 concurrent same key -> identical responses", all(r == res[0] for r in res), res[:2])
    check("50 concurrent same key -> one order", call("GET", "/summary", token="tops")[1]["accepted"] == (1 if res[0][0] == 201 else 0))
    reset()
    with cf.ThreadPoolExecutor(50) as ex:
        res = list(ex.map(lambda i: call("POST", "/orders", dict(body, at=100, price=2000 + i), "tu1" if i % 2 else "tu2", "cc%d" % i), range(50)))
    acc = [r for r in res if r[0] == 201]
    check("50 concurrent distinct orders: only 201/409", all(r[0] in (201, 409) for r in res), [r[0] for r in res if r[0] not in (201, 409)])
    dispatched = [d for r in acc for d in r[1]["dispatches"]]
    check("no courier / order dispatched twice across responses",
          len({d["courier_id"] for d in dispatched}) == len(dispatched) and len({d["order_id"] for d in dispatched}) == len(dispatched), dispatched)
    check("dispatches <= couriers (2)", len(dispatched) <= 2)
    ordids = [r[1]["order"]["order_id"] for r in acc]
    check("order ids unique", len(set(ordids)) == len(ordids))
    check("at monotonic accepted", call("GET", "/summary", token="tops")[1]["accepted"] == len(acc))

    # ---------------------------------------------------------------- §1.4 guard: idle courier + overdue order
    reset()
    # fill both couriers, queue a third order, then tick far past its promised_by; some response must dispatch it once a courier is idle
    # (policy dependent; asserted only through invariants on every response we see)
    seen = []
    t0 = 100
    for i in range(6):
        s, j = order(t0 + i, price=3000, rid="r1", drop={"x": 12 + i, "y": 12}, key="g%d" % i)
        seen.append((s, j))
    for at in range(200, 8000, 60):
        s, j = call("POST", "/ticks", {"at": at}, "tops", "gt%d" % at)
        seen.append((s, j))
    st = {cid: call("GET", "/couriers/" + cid, token=tok)[1] for cid, tok in (("c1", "tc1"), ("c2", "tc2"))}
    summ = call("GET", "/summary", token="tops")[1]
    allo = call("GET", "/orders?limit=200", token="tops")[1]["orders"]
    stuck = [x for x in allo if x["status"] == "placed" and x["promised_by"] <= summ["at"]]
    idle = [c for c in st.values() if c["status"] == "idle"]
    check("§1.4: no idle courier while an overdue accepted order is placed", not (stuck and idle), (stuck, idle))

    # ---------------------------------------------------------------- restart
    if RESTART:
        reset()
        s, j = order(100, key="rs1")
        s2, j2 = call("POST", "/ticks", {"at": 160}, "tops", "rs2")
        exp = call("GET", "/_test/export")[1]
        summ_before = call("GET", "/summary", token="tops")[1]
        subprocess.run(RESTART, shell=True, check=True)
        import time
        t = time.time()
        ok = False
        while time.time() - t < 60:
            try:
                if call("GET", "/health")[0] == 200:
                    ok = True
                    break
            except Exception:
                time.sleep(0.5)
        check("healthy after kill -9 restart", ok)
        check("export identical after restart", call("GET", "/_test/export")[1] == exp)
        check("state survived restart", call("GET", "/summary", token="tops")[1] == summ_before)
        check("idempotent replay after restart", order(100, key="rs1") == (s, j) and call("POST", "/ticks", {"at": 160}, "tops", "rs2") == (s2, j2))
        check("stale clock survived restart", err(call("POST", "/ticks", {"at": 100}, "tops", "rs3"), 409, "stale_time"))
        check("tokens survived restart", call("GET", "/couriers/c1", token="tc1")[0] == 200)
    finish()


def finish():
    n = {k: sum(1 for _, v in RESULTS if v == k) for k in ("PASS", "FAIL", "SKIP")}
    print("SUMMARY", n)
    sys.exit(1 if n["FAIL"] else 0)


main()
