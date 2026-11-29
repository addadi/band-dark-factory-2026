from runner import test
from lib import *
from t_s3_s6 import body, post, D
import json, copy

def build(s):
    """a day in progress: delivered, picked-up, dispatched and queued orders, recorded responses"""
    s.reset(wide_world(8))
    rec = []   # (key, path-kind, request body, resp)
    for i in range(6):
        k = "b-%s-%d" % (s.tag, i)
        b = body(at=100 + i, price=7000 + 111 * i, dropoff={"x": 20 + i, "y": 15})
        r = s.cust("u1" if i % 2 else "u2", "POST", "/orders", b, key=k); eq(r.status, 201); rec.append((k, b, r))
    live = [o for o in s.all_orders() if o["status"] == "dispatched"]
    at = 800
    for o in live[:3]:
        at += 1; eq(s.report(o["courier_id"], "picked_up", o["order_id"], at).status, 200)
    for o in live[:2]:
        at += 1; k = "d-%s-%s" % (s.tag, o["order_id"])
        r = s.report(o["courier_id"], "delivered", o["order_id"], at, key=k); eq(r.status, 200)
    return rec, at

def snap(s):
    ords = s.all_orders()
    return {"orders": ords, "ledger": s.all_ledger(), "summary": s.summary(),
            "couriers": [s.get_courier(c["courier_id"]) for c in s.world["couriers"]]}

def other_world():
    w = solo_world(); w["ops_token"] = "ops-other"
    w["customers"] = [{"customer_id": "z1", "token": "tz1"}]
    w["couriers"] = [{"courier_id": "zc", "location": {"x": 1, "y": 1}, "token": "tzc"}]
    return w

def do_export(s):
    r = s.call("GET", "/_test/export"); eq(r.status, 200, "export"); check(r.body is not None, "export is JSON")
    return r

@test("S11.1-export-import-roundtrip", "§11 GET /_test/export returns a JSON document from which POST /_test/import restores orders, ledger, couriers, customers, tokens, highest at; import returns 204")
def _(s):
    rec, at = build(s)
    before = snap(s); doc = do_export(s)
    eq(snap(s), before, "export changes nothing")
    s.call("POST", "/_test/reset", body=other_world()); s.world = other_world()
    eq(s.ops("GET", "/orders").body["orders"], [], "other world is empty")
    w0 = wide_world(8)
    r = s.call("POST", "/_test/import", raw=doc.raw); eq(r.status, 204, "import %r" % r)
    s.world = w0
    eq(snap(s), before, "state after import equals state at export")
    eq(s.call("GET", "/summary", token="ops-other").status, 401, "other world's tokens are gone")
    eq(s.cust("u1", "GET", "/orders/" + before["orders"][1]["order_id"]).status, 200, "customer token of the exported world works")
    for c in w0["couriers"][:2]: eq(s.cour(c["courier_id"], "GET", "/couriers/" + c["courier_id"]).status, 200, "courier tokens")

@test("S11.2-import-keeps-time-and-replays", "§11 the highest accepted `at` and the completed §10 responses are restored: stale_time applies, retries return their first responses, key reuse is detected")
def _(s):
    rec, at = build(s)
    s.tick(5000)
    doc = do_export(s)
    s.call("POST", "/_test/reset", body=other_world()); s.world = other_world()
    eq(s.call("POST", "/_test/import", raw=doc.raw).status, 204); s.world = wide_world(8)
    eq(s.summary()["at"], 5000, "highest at restored")
    r = s.tick(4999); eq((r.status, r.code), (409, "stale_time"))
    for k, b, r1 in rec:
        who = "u1" if r1.body["order"]["customer_id"] == "u1" else "u2"
        r2 = s.cust(who, "POST", "/orders", b, key=k)
        eq((r2.status, r2.body), (r1.status, r1.body), "replayed after import: " + k)
        r3 = s.cust(who, "POST", "/orders", dict(b, price=b["price"] + 1), key=k)
        eq((r3.status, r3.code), (409, "idempotency_key_reuse"), "key reuse detected after import")
    eq(len(s.all_orders()), 6, "no second order from the replays")

@test("S11.3-import-behaves-as-exporter", "§11 After an import, the service behaves as the exporting one would have: the same follow-up requests give the same responses")
def _(s):
    rec, at = build(s)
    doc = do_export(s)
    def follow(s, tagk):
        out = []
        live = [o for o in s.all_orders() if o["status"] in ("dispatched", "picked_up")]
        a = 2000
        o = s.cust("u1", "POST", "/orders", body(at=a, price=9000, dropoff={"x": 33, "y": 21}), key=tagk + "o1"); out.append(o.raw)
        for x in live:
            a += 1
            if x["status"] == "dispatched": out.append(s.report(x["courier_id"], "picked_up", x["order_id"], a, key=tagk + "p" + x["order_id"]).raw); a += 1
            out.append(s.report(x["courier_id"], "delivered", x["order_id"], a, key=tagk + "d" + x["order_id"]).raw)
        out.append(s.tick(a + 60, key=tagk + "t").raw)
        out.append(s.cust("u2", "POST", "/orders", body(at=a + 61, price=8000), key=tagk + "o2").raw)
        out.append(json.dumps(snap(s), sort_keys=True).encode())
        return out
    run1 = follow(s, "F1")
    s.call("POST", "/_test/reset", body=other_world()); s.world = other_world()
    eq(s.call("POST", "/_test/import", raw=doc.raw).status, 204); s.world = wide_world(8)
    run2 = follow(s, "F1")
    for i, (a, b) in enumerate(zip(run1, run2)):
        eq(a, b, "follow-up response #%d differs between the exporter and the importer" % i)
    ids = [o["order_id"] for o in s.all_orders()]; eq(len(ids), len(set(ids)), "no duplicate order ids after import + new orders")

@test("S11.4-import-twice-and-empty", "§11 importing the same document twice is fine; an export of a fresh reset imports back")
def _(s):
    s.reset(); doc = do_export(s)
    s.tick(10)
    eq(s.call("POST", "/_test/import", raw=doc.raw).status, 204); eq(s.summary()["at"], 0, "back to the empty exported state")
    eq(s.call("POST", "/_test/import", raw=doc.raw).status, 204)
    eq(s.ops("GET", "/orders").body["orders"], [])

def leaves(o, path=()):
    if isinstance(o, dict):
        for k, v in o.items(): yield from leaves(v, path + (k,))
    elif isinstance(o, list):
        for i, v in enumerate(o): yield from leaves(v, path + (i,))
    else:
        yield path, o

def setpath(o, path, v):
    for p in path[:-1]: o = o[p]
    o[path[-1]] = v

@test("S11.5-import-invalid-422", "§11 An import of a document the service did not produce is 422 validation_failed and changes nothing (garbage, wrong shape, reset-shaped body, truncated, tampered)")
def _(s):
    rec, at = build(s); before = snap(s); doc = do_export(s); bad = []
    def attempt(name, raw):
        r = s.call("POST", "/_test/import", raw=raw)
        if not (r.status == 422 and r.code == "validation_failed"): bad.append("%s -> %r" % (name, r))
    for name, raw in [("empty", ""), ("not json", "hello"), ("null", "null"), ("array", "[]"), ("empty object", "{}"), ("number", "5"), ("string", '"x"'),
                      ("reset-shaped body", json.dumps(std_world())), ("truncated", doc.raw[:len(doc.raw) // 2]), ("trailing junk", doc.raw + b"x")]:
        attempt(name, raw)
    d = json.loads(doc.raw)
    # tampered: change several leaves (numbers +1, strings extended)
    lv = [(p, v) for p, v in leaves(d)]
    ints = [(p, v) for p, v in lv if is_int(v)]; strs = [(p, v) for p, v in lv if isinstance(v, str)]
    picks = [ints[0], ints[len(ints) // 2], ints[-1], strs[0], strs[len(strs) // 2], strs[-1]]
    for p, v in picks:
        d2 = copy.deepcopy(d); setpath(d2, p, v + 1 if is_int(v) else v + "x")
        attempt("tampered leaf %r (%r)" % (p, v), json.dumps(d2))
    for k in list(d)[:6]:
        d2 = copy.deepcopy(d); d2.pop(k); attempt("missing top-level %r" % k, json.dumps(d2))
        d2 = copy.deepcopy(d); d2["extra_field"] = 1; attempt("extra top-level field", json.dumps(d2)); break
    check(not bad, "\n       ".join(bad))
    eq(snap(s), before, "an invalid import changed state")
    eq(s.call("POST", "/_test/import", raw=doc.raw).status, 204, "the genuine document still imports")

@test("S11.6-import-after-state-change", "§11 import replaces the current state entirely (orders made after the export are gone)")
def _(s):
    rec, at = build(s); doc = do_export(s); before = snap(s)
    s.cust("u1", "POST", "/orders", body(at=9000, dropoff={"x": 21, "y": 15}), key=s.key())
    s.tick(9500)
    eq(s.call("POST", "/_test/import", raw=doc.raw).status, 204)
    eq(snap(s), before)
    r = s.tick(9100); eq(r.status, 200, "at is back to the exported value")
