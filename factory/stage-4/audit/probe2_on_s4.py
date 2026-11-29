#!/usr/bin/env python3
"""Stage-2 auditor probes: python3 probe2.py <url>   (spec-only; policy-dependent steps SKIP, never FAIL).
Covers: reset capacity validation, GET /couriers, courier record, routes in responses, report refusals (stage-2 text),
shared-travel pay (own oracle), as_of (own oracle), export v2, check order for as_of, role matrix for new endpoints."""
import copy, sys
sys.path.insert(0, __import__("os").path.dirname(__file__))
from s2lib import *
URL = sys.argv[1]; call = mk(URL); R = []

def check(name, cond, detail=""):
    R.append("PASS" if cond else "FAIL"); print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  :: " + str(detail)[:300]))
def skip(name, why): R.append("SKIP"); print("SKIP " + name + " :: " + why)
def err(r, s, c): return r[0] == s and isinstance(r[1], dict) and r[1].get("error", {}).get("code") == c

W = {"restaurants": [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600},
                     {"restaurant_id": "r2", "location": {"x": 14, "y": 12}, "prep_seconds": 300}],
     "couriers": [{"courier_id": "c1", "location": {"x": 10, "y": 12}, "token": "tc1", "capacity": 3},
                  {"courier_id": "c2", "location": {"x": 11, "y": 12}, "token": "tc2"},
                  {"courier_id": "c0", "location": {"x": 399, "y": 399}, "token": "tc0", "capacity": 1}],
     "customers": [{"customer_id": "u1", "token": "tu1"}, {"customer_id": "u2", "token": "tu2"}], "ops_token": "tops"}
def reset(w=None): return call("POST", "/_test/reset", w or W)
n = [0]
def key(): n[0] += 1; return "k%d" % n[0]
def order(at, rid="r1", drop=None, price=9000, tok="tu1"):
    return call("POST", "/orders", {"restaurant_id": rid, "dropoff": drop or {"x": 20, "y": 14}, "price": price, "at": at}, tok, key())
def couriers(): return call("GET", "/couriers", token="tops")

def main():
    # ---- reset capacity
    for label, cap, ok in [("1", 1, True), ("4", 4, True), ("0", 0, False), ("5", 5, False), ("true", True, False), ("float 2.0", 2.0, False),
                           ("2.5", 2.5, False), ("string", "2", False), ("null", None, False), ("neg", -1, False)]:
        w = copy.deepcopy(W); w["couriers"][0]["capacity"] = cap
        r = call("POST", "/_test/reset", w)
        check("reset capacity %s -> %s" % (label, 204 if ok else 422), (r[0] == 204) if ok else err(r, 422, "validation_failed"), r)
    reset()
    s, cs = couriers()
    check("GET /couriers shape+order+defaults", s == 200 and [c["courier_id"] for c in cs["couriers"]] == ["c0", "c1", "c2"]
          and [c["capacity"] for c in cs["couriers"]] == [1, 3, 1]
          and all(set(c) == {"courier_id", "status", "location", "order_id", "delivered_count", "capacity", "order_ids", "route", "shift", "offline"} and c["shift"] is None for c in cs["couriers"])
          and all(c["status"] == "idle" and c["order_id"] is None and c["order_ids"] == [] and c["route"] == [] for c in cs["couriers"]), cs)
    check("GET /couriers: 401 / 403 customer / 403 courier", err(call("GET", "/couriers"), 401, "unauthenticated")
          and err(call("GET", "/couriers", token="tu1"), 403, "forbidden") and err(call("GET", "/couriers", token="tc1"), 403, "forbidden"))
    check("courier reads own record with new fields", call("GET", "/couriers/c1", token="tc1")[1]["capacity"] == 3)
    # ---- as_of validation
    s, j = order(100)
    if s != 201:
        skip("order flow", "first order refused %s" % (j,)); return fin()
    check("order response has routes array", isinstance(j.get("routes"), list) and set(j) == {"order", "dispatches", "routes"}, j)
    oid = j["order"]["order_id"]
    s, t = call("POST", "/ticks", {"at": 200}, "tops", key())
    check("tick response routes array", s == 200 and set(t) == {"dispatches", "routes"} and isinstance(t["routes"], list), t)
    for bad in ["-1", "abc", "1.5", "", " 5", "+5", "1e2", "99999999", "0x5", "5 "]:
        r = call("GET", "/orders/%s?as_of=%s" % (oid, bad.replace(" ", "%20")), token="tops")
        check("as_of %r on order -> 422" % bad, err(r, 422, "validation_failed"), r)
        r = call("GET", "/summary?as_of=%s" % bad.replace(" ", "%20"), token="tops")
        check("as_of %r on summary -> 422" % bad, err(r, 422, "validation_failed"), r)
    check("as_of = max_at ok; max_at+1 -> 422", call("GET", "/summary?as_of=200", token="tops")[0] == 200 and err(call("GET", "/summary?as_of=201", token="tops"), 422, "validation_failed"))
    check("as_of check order: unknown id 404 before bad as_of", err(call("GET", "/orders/zzz?as_of=abc", token="tops"), 404, "not_found"))
    check("as_of check order: 403/401 before as_of", err(call("GET", "/summary?as_of=abc", token="tu1"), 403, "forbidden")
          and err(call("GET", "/summary?as_of=abc"), 401, "unauthenticated"))
    check("other customer + as_of: 404", err(call("GET", "/orders/%s?as_of=100" % oid, token="tu2"), 404, "not_found"))
    check("customer own order with as_of ok (R11)", call("GET", "/orders/%s?as_of=100" % oid, token="tu1")[0] == 200)
    check("as_of before placed -> 404", err(call("GET", "/orders/%s?as_of=99" % oid, token="tops"), 404, "not_found"))
    check("as_of unknown extra param ignored or 422 (not 500)", call("GET", "/summary?foo=1", token="tops")[0] in (200, 422))
    sm0 = call("GET", "/summary?as_of=0", token="tops")[1]
    check("summary as_of=0", sm0 == {"at": 0, "accepted": 0, "delivered": 0, "cancelled": 0, "value": 0, "restaurant_total": 0, "courier_total": 0, "platform_total": 0}, sm0)
    # ---- drive a day with my own courier app; oracle for pay, as_of
    drive()
    fin()

def drive():
    reset()
    orders = {}   # id -> truth
    loc = {"c0": {"x": 399, "y": 399}, "c1": {"x": 10, "y": 12}, "c2": {"x": 11, "y": 12}}
    cap = {"c0": 1, "c1": 3, "c2": 1}
    rest = {r["restaurant_id"]: r["location"] for r in W["restaurants"]}
    at = 1000
    pay = {}; onboard = {c: [] for c in loc}; ledger_expect = {}
    events = []   # (time, kind, order_id)
    log_resp = []
    def absorb(resp, at_):
        for d in resp.get("dispatches", []):
            orders[d["order_id"]]["dispatched_at"] = at_; orders[d["order_id"]]["courier_id"] = d["courier_id"]
    # place 6 orders close together at both restaurants
    specs = [("r1", {"x": 20, "y": 14}, 9000), ("r1", {"x": 22, "y": 14}, 8000), ("r2", {"x": 24, "y": 16}, 7000),
             ("r1", {"x": 12, "y": 30}, 9500), ("r2", {"x": 16, "y": 12}, 6000), ("r1", {"x": 30, "y": 30}, 12000)]
    for i, (rid, dr, price) in enumerate(specs):
        s, j = order(at + i * 5, rid, dr, price)
        if s == 201:
            o = j["order"]; orders[o["order_id"]] = dict(o, true_delivered=None, delivered_at=None, picked_up_at=None, dispatched_at=None, courier_id=None)
            absorb(j, at + i * 5); check_routes_resp(j)
        elif s != 409:
            check("order %d answered 201/409" % i, False, (s, j))
    if len(orders) < 2:
        skip("drive", "policy accepted %d orders" % len(orders)); return
    now = at + 30
    # route validity of every response so far
    # app loop: repeatedly take the courier with the earliest next stop event
    arrive = {}   # courier -> (stop_time)
    state = {}
    def refresh():
        _, cs = couriers()
        for c in cs["couriers"]: state[c["courier_id"]] = c
    refresh()
    # leave times: each courier leaves at the 'at' of the response that gave it a route; approximate with `now`
    leave = {cid: now for cid in state}
    step = 0
    while step < 60:
        step += 1
        refresh()
        cand = []
        for cid, c in state.items():
            if not c["route"]: continue
            st = c["route"][0]; o = orders.get(st["order_id"])
            p = rest[o["restaurant_id"]] if st["action"] == "pickup" else o["dropoff"]
            t = leave[cid] + travel(loc[cid], p)
            if st["action"] == "pickup": t = max(t, o["ready_at"])
            cand.append((t, cid, st, p))
        if not cand: break
        t, cid, st, p = min(cand, key=lambda x: (x[0], x[1]))
        t = max(t, now); now = t
        ev = "picked_up" if st["action"] == "pickup" else "delivered"
        b = blocks(loc[cid], p); n_on = len(onboard[cid])
        r = call("POST", "/couriers/%s/reports" % cid, {"event": ev, "order_id": st["order_id"], "at": now}, "t" + cid, key())
        if r[0] != 200:
            check("report %s %s accepted" % (ev, st["order_id"]), False, r); return
        resp = r[1]
        check("report response shape", set(resp) == {"courier", "dispatches", "routes"}, resp)
        # oracle pay
        if n_on:
            for oid2 in onboard[cid]: pay[oid2] = pay.get(oid2, 0) + (10 * b) // n_on
        loc[cid] = p
        o = orders[st["order_id"]]
        if ev == "picked_up": o["picked_up_at"] = now; onboard[cid].append(st["order_id"])
        else: o["delivered_at"] = now; onboard[cid].remove(st["order_id"]); ledger_expect[st["order_id"]] = (cid, pay.get(st["order_id"], 0))
        absorb(resp, now); check_routes_resp(resp)
        for d in resp["dispatches"]:
            pass
        leave[cid] = now
        for rt in resp["routes"]:
            # a courier given a route while idle leaves at `now`
            if state[rt["courier_id"]]["route"] == [] : leave[rt["courier_id"]] = now
        # idle couriers given routes by dispatch leave now
        for d in resp["dispatches"]:
            if not state[d["courier_id"]]["route"]: leave[d["courier_id"]] = now
        # ticks every so often so guard/policy can act
        if step % 5 == 0:
            now += 60
            s2, t2 = call("POST", "/ticks", {"at": now}, "tops", key())
            if s2 == 200:
                absorb(t2, now); check_routes_resp(t2)
                refresh()
                for d in t2["dispatches"]:
                    if not state[d["courier_id"]]["route"]: leave[d["courier_id"]] = now
    # let remaining finish with ticks
    for _ in range(40):
        refresh()
        if all(not c["route"] for c in state.values()): break
        now += 60
        s2, t2 = call("POST", "/ticks", {"at": now}, "tops", key())
        if s2 == 200: absorb(t2, now)
        # drive remaining stops quickly
        refresh()
        for cid, c in state.items():
            if not c["route"]: continue
            st = c["route"][0]; o = orders[st["order_id"]]
            p = rest[o["restaurant_id"]] if st["action"] == "pickup" else o["dropoff"]
            tt = max(now, leave.get(cid, now) + travel(loc[cid], p), o["ready_at"] if st["action"] == "pickup" else 0)
            now = tt
            ev = "picked_up" if st["action"] == "pickup" else "delivered"
            b = blocks(loc[cid], p); n_on = len(onboard[cid])
            r = call("POST", "/couriers/%s/reports" % cid, {"event": ev, "order_id": st["order_id"], "at": now}, "t" + cid, key())
            if r[0] != 200: break
            if n_on:
                for oid2 in onboard[cid]: pay[oid2] = pay.get(oid2, 0) + (10 * b) // n_on
            loc[cid] = p
            if ev == "picked_up": o["picked_up_at"] = now; onboard[cid].append(st["order_id"])
            else: o["delivered_at"] = now; onboard[cid].remove(st["order_id"]); ledger_expect[st["order_id"]] = (cid, pay.get(st["order_id"], 0))
            absorb(r[1], now); leave[cid] = now
            break
    delivered = [o for o in orders.values() if o["delivered_at"] is not None]
    if not delivered:
        skip("pay/as_of", "nothing delivered"); return
    # ledger oracle
    s, led = call("GET", "/ledger?limit=200", token="tops")
    ent = {e["order_id"]: e for e in led["entries"]}
    multi = False
    for oid, (cid, p_) in ledger_expect.items():
        o = orders[oid]; rs, cs_, ps = split(o["price"], rest[o["restaurant_id"]], o["dropoff"], p_)
        e = ent.get(oid)
        check("ledger split with shared pay %s (pay=%d)" % (oid, p_), e is not None and (e["restaurant"], e["courier"], e["platform"]) == (rs, cs_, ps) and e["courier_id"] == cid, (e, (rs, cs_, ps)))
        if p_ != 10 * blocks(rest[o["restaurant_id"]], o["dropoff"]): multi = True
    if not multi: skip("shared-travel pay differs from stage-1 formula", "no batched trip arose from the policy in this run")
    # as_of oracle for every interesting time
    times = sorted({o[k] for o in orders.values() for k in ("placed_at", "dispatched_at", "picked_up_at", "delivered_at") if o[k] is not None})
    sample = sorted({t_ + d for t_ in times for d in (-1, 0, 1)} | {0})
    _, sm_now = call("GET", "/summary", token="tops"); maxat = sm_now["at"]
    sample = [t_ for t_ in sample if 0 <= t_ <= maxat] + [maxat]
    bad = 0
    for T in sample:
        exp_acc = [o for o in orders.values() if o["placed_at"] <= T]
        # delivered by T
        dl = [o for o in exp_acc if o["delivered_at"] is not None and o["delivered_at"] <= T]
        val = sum(v for v in (value(o, T) for o in exp_acc) if v is not None)
        rt = sum(split(o["price"], rest[o["restaurant_id"]], o["dropoff"], ledger_expect[o["order_id"]][1])[0] for o in dl)
        ct = sum(split(o["price"], rest[o["restaurant_id"]], o["dropoff"], ledger_expect[o["order_id"]][1])[1] for o in dl)
        pt = sum(split(o["price"], rest[o["restaurant_id"]], o["dropoff"], ledger_expect[o["order_id"]][1])[2] for o in dl)
        s, sm = call("GET", "/summary?as_of=%d" % T, token="tops")
        want = {"at": T, "accepted": len(exp_acc), "delivered": len(dl), "cancelled": 0, "value": val, "restaurant_total": rt, "courier_total": ct, "platform_total": pt}
        if s != 200 or sm != want:
            bad += 1; print("  as_of summary mismatch T=%d got=%s want=%s" % (T, sm, want))
        for o in orders.values():
            s, got = call("GET", "/orders/%s?as_of=%d" % (o["order_id"], T), token="tops")
            if o["placed_at"] > T:
                if s != 404: bad += 1; print("  as_of order should be 404", o["order_id"], T, s)
                continue
            def f(k): return o[k] if (o[k] is not None and o[k] <= T) else None
            disp = f("dispatched_at"); pu = f("picked_up_at"); de = f("delivered_at")
            status = "delivered" if de is not None else "picked_up" if pu is not None else "dispatched" if disp is not None else "placed"
            want_o = dict(order_id=o["order_id"], status=status, dispatched_at=disp, picked_up_at=pu, delivered_at=de,
                          courier_id=o["courier_id"] if disp is not None else None)
            if s != 200 or any(got.get(k) != v for k, v in want_o.items()):
                bad += 1; print("  as_of order mismatch", o["order_id"], T, {k: got.get(k) for k in want_o} if s == 200 else s, want_o)
    check("as_of: %d times x summary+every order match my oracle" % len(sample), bad == 0, "%d mismatches" % bad)
    # export v2 + re-import keeps as_of
    s, doc = call("GET", "/_test/export")
    check("export version 4", s == 200 and doc.get("version") == 4, doc.get("version") if isinstance(doc, dict) else doc)
    before = (call("GET", "/couriers", token="tops")[1], call("GET", "/summary", token="tops")[1])
    reset()
    check("import v2 204", call("POST", "/_test/import", doc)[0] == 204)
    after = (call("GET", "/couriers", token="tops")[1], call("GET", "/summary", token="tops")[1])
    check("import v2 restores couriers (capacity, route, order_ids) and summary", before == after, (before, after))
    mid = sample[len(sample) // 2]
    check("as_of still answers after import", call("GET", "/summary?as_of=%d" % mid, token="tops")[0] == 200)

def check_routes_resp(resp):
    """Invariants on one response's routes (spec Routes)."""
    seen = set()
    ok = True; why = ""
    for rt in resp.get("routes", []):
        if rt["courier_id"] in seen: ok = False; why = "courier twice"
        seen.add(rt["courier_id"])
        stops = rt["stops"]
        pk = {s["order_id"] for s in stops if s["action"] == "pickup"}
        for s in stops:
            if s["action"] == "dropoff" and s["order_id"] in pk:
                if stops.index({"order_id": s["order_id"], "action": "pickup"}) > stops.index(s): ok = False; why = "dropoff before pickup"
        if set(rt) != {"courier_id", "stops"}: ok = False; why = "item shape"
    ds = [d["order_id"] for d in resp.get("dispatches", [])]
    if len(ds) != len(set(ds)): ok = False; why = "order twice in dispatches"
    check("routes/dispatch invariants of one response", ok, why)
    # the records agree with the route items
    _, cs = couriers()
    byid = {c["courier_id"]: c for c in cs["couriers"]}
    for rt in resp.get("routes", []):
        if byid[rt["courier_id"]]["route"] != rt["stops"]: check("route item equals courier record", False, (rt, byid[rt["courier_id"]]["route"]))
    for c in cs["couriers"]:
        st = c["status"]; r_ = c["route"]
        exp = "idle" if not r_ else "to_pickup" if r_[0]["action"] == "pickup" else "to_dropoff"
        if st != exp or c["order_id"] != (r_[0]["order_id"] if r_ else None) or len(c["order_ids"]) > c["capacity"]:
            check("courier record derived fields", False, c)

def fin():
    c = {k: R.count(k) for k in ("PASS", "FAIL", "SKIP")}; print("SUMMARY", c); sys.exit(1 if c["FAIL"] else 0)
main()
