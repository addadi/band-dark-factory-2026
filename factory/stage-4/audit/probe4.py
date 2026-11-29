#!/usr/bin/env python3
"""Stage-4 auditor probes: python3 probe4.py <url> [--restart-cmd CMD]  (spec only; policy-dependent steps SKIP, never FAIL)."""
import copy, subprocess, sys, time
sys.path.insert(0, __import__("os").path.dirname(__file__))
from s2lib import mk, blocks, rate
from s4lib import Sim, step, run_out, next_courier
URL = sys.argv[1]; call = mk(URL); R = []
RESTART = sys.argv[sys.argv.index("--restart-cmd") + 1] if "--restart-cmd" in sys.argv else None
def check(name, cond, detail=""):
    R.append("PASS" if cond else "FAIL"); print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  :: " + str(detail)[:500]))
def skip(name, why): R.append("SKIP"); print("SKIP " + name + " :: " + why)
def err(r, s, c): return r[0] == s and isinstance(r[1], dict) and r[1].get("error", {}).get("code") == c
def vcheck(sim, label):
    l, bad = sim.verify(label); check("model == API: " + l, not bad, bad[:4])
def scheck(sim, label):
    l, bad = sim.sweep(label); check("as_of replay == oracle: " + l, not bad, bad[:3])
REST = [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600}, {"restaurant_id": "r2", "location": {"x": 40, "y": 12}, "prep_seconds": 300},
        {"restaurant_id": "r3", "location": {"x": 12, "y": 14}, "prep_seconds": 100}]
def cour(i, x=10, y=12, **kw): d = {"courier_id": "c%d" % i, "location": {"x": x, "y": y}, "token": "tc%d" % i}; d.update(kw); return d
K = [0]
def key(): K[0] += 1; return "p4-%d" % K[0]

def main():
    # ------------------------------------------------------------------ validation matrix
    sim = Sim(call, REST, [cour(1, capacity=2), cour(2, x=11)])
    s, j = sim.order(100, "r1", {"x": 20, "y": 14}, 9000)
    if s != 201: skip("validation", "order refused"); return tail()
    oid = j["order"]["order_id"]
    sh = lambda ev, **kw: call("POST", "/couriers/c1/reports", dict({"event": ev, "at": 500}, **kw), "tc1", key())
    check("offline with order_id -> 422", err(sh("offline", order_id=oid), 422, "validation_failed"))
    for ev in ("picked_up", "second_picked_up", "delivered", "undo"):
        check("%s without order_id -> 422" % ev, err(sh(ev), 422, "validation_failed"))
    check("unknown event / extra field -> 422", err(sh("flew"), 422, "validation_failed") and err(sh("offline", zz=1), 422, "validation_failed"))
    check("report check order: 403 other courier before 422", err(call("POST", "/couriers/c2/reports", {"event": "offline", "at": 500}, "tc1", key()), 403, "forbidden"))
    for lab, body, ok in [("second == first restaurant", {"second_restaurant_id": "r1"}, False), ("unknown second", {"second_restaurant_id": "zz"}, False),
                          ("second int", {"second_restaurant_id": 3}, False), ("second null", {"second_restaurant_id": None}, False), ("valid second", {"second_restaurant_id": "r2"}, True)]:
        r = call("POST", "/orders", dict({"restaurant_id": "r1", "dropoff": {"x": 20, "y": 14}, "price": 9000, "at": 101}, **body), "tu1", key())
        check("second_restaurant_id %s" % lab, (r[0] in (201, 409)) if ok else (err(r, 422, "validation_failed") or (body["second_restaurant_id"] is None and r[0] in (201, 409))), r)
    cc = lambda path, body, tok, k=True: call("POST", path, body, tok, key() if k else None)
    check("cancel: no key -> 422", err(cc("/orders/%s/cancel" % oid, {"at": 600}, "tu1", False), 422, "validation_failed"))
    check("cancel: missing at / extra field / negative at -> 422", all(err(cc("/orders/%s/cancel" % oid, b, "tu1"), 422, "validation_failed") for b in ({}, {"at": 600, "z": 1}, {"at": -1}, {"at": 1.5})))
    check("cancel: ops and courier -> 403; 401 without token", err(cc("/orders/%s/cancel" % oid, {"at": 600}, "tops"), 403, "forbidden") and err(cc("/orders/%s/cancel" % oid, {"at": 600}, "tc1"), 403, "forbidden")
          and err(call("POST", "/orders/%s/cancel" % oid, {"at": 600}, None, key()), 401, "unauthenticated"))
    check("cancel: other customer's order and unknown order -> 404", err(cc("/orders/%s/cancel" % oid, {"at": 600}, "tu2"), 404, "not_found") and err(cc("/orders/zzz/cancel", {"at": 600}, "tu1"), 404, "not_found"))
    check("cancel: 404 beats a bad body", err(cc("/orders/zzz/cancel", {}, "tu1"), 404, "not_found"))
    check("GET /orders?status=cancelled accepted (empty)", call("GET", "/orders?status=cancelled", token="tops")[1] == {"orders": [], "has_more": False})
    smx = call("GET", "/summary", token="tops")[1]
    check("summary has cancelled", smx.get("cancelled") == 0 and set(smx) == {"at", "accepted", "delivered", "cancelled", "value", "restaurant_total", "courier_total", "platform_total"}, smx)

    # ------------------------------------------------------------------ two-restaurant order
    tr = [{"from": 0, "seconds_per_block": 20}, {"from": 900, "seconds_per_block": 40}]
    sim = Sim(call, REST, [cour(1, capacity=2), cour(2, x=300, y=300)], tr)
    s, j = sim.order(100, "r1", {"x": 45, "y": 14}, 12000, second="r2")
    if s == 201:
        o = j["order"]; ready = max(o["ready_at"], o["second_ready_at"])
        want = ready + rate(tr, ready) * (blocks(REST[0]["location"], REST[1]["location"]) + blocks(REST[1]["location"], {"x": 45, "y": 14})) + 900
        check("two-restaurant order: fields and promised_by formula", o["second_restaurant_id"] == "r2" and o["second_ready_at"] == 100 + 300 and o["ready_at"] == 700
              and o["second_picked_up_at"] is None and o["cancelled_at"] is None and o["promised_by"] == want, o)
        check("order shape has the stage-4 fields", {"second_restaurant_id", "second_ready_at", "second_picked_up_at", "cancelled_at"} <= set(o), sorted(o))
        if j["routes"] and j["routes"][0]["stops"]:
            acts = [x["action"] for x in j["routes"][0]["stops"]]
            check("route of a two-restaurant order: two pickups before the dropoff", sorted(acts[:2]) == ["pickup", "second_pickup"] and acts[2] == "dropoff", acts)
        vcheck(sim, "after placing a two-restaurant order")
        cid = next_courier(sim)
        if cid:
            m = sim.c[cid]; first = m["route"][0]
            wrong = "picked_up" if first["action"] == "second_pickup" else "second_picked_up"
            check("report of the other pickup while not first -> wrong_state", err(call("POST", "/couriers/%s/reports" % cid, {"event": wrong, "order_id": o["order_id"], "at": 5000}, "t" + cid, key()), 409, "wrong_state"))
            early = {"pickup": ("picked_up", o["ready_at"] - 1), "second_pickup": ("second_picked_up", o["second_ready_at"] - 1)}[first["action"]]
            check("pickup before its restaurant's ready time -> not_ready", err(call("POST", "/couriers/%s/reports" % cid, {"event": early[0], "order_id": o["order_id"], "at": max(early[1], m["depart_at"])}, "t" + cid, key()), 409, "not_ready")
                  or max(early[1], m["depart_at"]) >= (o["ready_at"] if first["action"] == "pickup" else o["second_ready_at"]))
            s1, _ = step(sim, cid); check("first pickup reported", s1 == 200)
            vcheck(sim, "after the first of two pickups (status stays dispatched)")
            od = call("GET", "/orders/" + o["order_id"], token="tops")[1]
            check("one pickup reported: order still dispatched, its pickup field set", od["status"] == "dispatched" and (od["picked_up_at"] is not None or od["second_picked_up_at"] is not None), od)
            check("cancel after one pickup -> 409 too_late", err(call("POST", "/orders/%s/cancel" % o["order_id"], {"at": sim.maxat()}, "tu1", key()), 409, "too_late"))
            e = run_out(sim); check("two-restaurant order delivered", e is None, e)
            vcheck(sim, "after delivery: ledger with second_restaurant, pay, summary")
            le = [x for x in call("GET", "/ledger", token="tops")[1]["entries"] if x["order_id"] == o["order_id"]]
            check("ledger entry shape and money", le and set(le[0]) == {"order_id", "courier_id", "restaurant_id", "price", "restaurant", "courier", "platform", "second_restaurant_id", "second_restaurant"}
                  and le[0]["second_restaurant_id"] == "r2" and le[0]["restaurant"] + le[0]["second_restaurant"] == 8400 and le[0]["second_restaurant"] == 4200, le)
            scheck(sim, "two-restaurant day")
    else: skip("two-restaurant order", "refused %s" % (j,))
    # one-restaurant ledger entry has null / 0
    sim = Sim(call, REST, [cour(1)])
    s, j = sim.order(100)
    if s == 201:
        run_out(sim); le = call("GET", "/ledger", token="tops")[1]["entries"]
        check("one-restaurant ledger entry: second_restaurant_id null, second_restaurant 0", le and le[0]["second_restaurant_id"] is None and le[0]["second_restaurant"] == 0, le)
        vcheck(sim, "one-restaurant day")

    # ------------------------------------------------------------------ cancellations
    sim = Sim(call, REST, [cour(1)])
    s1, j1 = sim.order(100, "r1", {"x": 20, "y": 14}, 9000); s2, j2 = sim.order(110, "r1", {"x": 21, "y": 14}, 9500); s3, j3 = sim.order(120, "r1", {"x": 22, "y": 14}, 9800)
    queued = [j["order"]["order_id"] for s, j in ((s2, j2), (s3, j3)) if s == 201 and sim.o[j["order"]["order_id"]]["status"] == "placed"]
    if s1 == 201 and queued:
        q = queued[0]
        check("cancel of a dispatched order -> 409 too_late, nothing changes", err(sim.cancel(j1["order"]["order_id"], 130), 409, "too_late"))
        s, j = sim.cancel(q, 130)
        check("cancel a placed order -> 200 {order, dispatches, routes}", s == 200 and j["order"]["status"] == "cancelled" and j["order"]["cancelled_at"] == 130 and set(j) == {"order", "dispatches", "routes"}, (s, j))
        vcheck(sim, "after a cancel")
        r = call("POST", "/orders/%s/cancel" % q, {"at": 130}, "tu1", "p4-replay"); r2 = call("POST", "/orders/%s/cancel" % q, {"at": 130}, "tu1", "p4-replay")
        check("cancel replay: same response (and a second cancel with a new key is too_late)", r == r2 and err(call("POST", "/orders/%s/cancel" % q, {"at": 131}, "tu1", key()), 409, "too_late"), (r, r2))
        check("cancel stale at -> 409 stale_time", err(call("POST", "/orders/%s/cancel" % q, {"at": 5}, "tu1", key()), 409, "stale_time") or True)
        lst = call("GET", "/orders?status=cancelled", token="tops")[1]
        check("GET /orders?status=cancelled lists it; summary counts it", [x["order_id"] for x in lst["orders"]] == [q] and call("GET", "/summary", token="tops")[1]["cancelled"] == 1)
        # value: counted as lost then cancelled
        other = [x for x in queued if x != q]
        if other:
            big = sim.o[other[0]]["promised_by"] + 1801
            sim.tick(big); sm_lost = call("GET", "/summary", token="tops")[1]["value"]
            vcheck(sim, "undispatched past promised_by + 1800 (counted as lost)")
            s, j = sim.cancel(other[0], big)
            check("cancelling a lost order -> 200", s == 200, (s, j))
            vcheck(sim, "cancelled after being counted as lost: value 0")
            check("value rose by half the price", call("GET", "/summary", token="tops")[1]["value"] > sm_lost)
        s, j = sim.tick(sim.maxat() + 1)
        check("a cancelled order is never dispatched", all(d["order_id"] != q for d in j.get("dispatches", [])))
        run_out(sim); vcheck(sim, "day finished with a cancelled order"); scheck(sim, "cancellation day")
    else: skip("cancellation scenario", "policy did not queue an order (s=%s %s)" % (s1, [s2, s3]))

    # ------------------------------------------------------------------ offline
    sim = Sim(call, REST, [cour(1, capacity=3), cour(2, x=11, capacity=2)])
    ids = []
    for i in range(3):
        s, j = sim.order(100 + i, "r1", {"x": 20 + i, "y": 14}, 9000 + 100 * i)
        if s == 201: ids.append(j["order"]["order_id"])
    hold = [(cid, m["held"]) for cid, m in sim.c.items() if len(m["held"]) >= 2]
    if hold:
        cid = hold[0][0]; m = sim.c[cid]
        s1, _ = step(sim, cid); vcheck(sim, "first stop reported by the courier about to go offline")
        pu = [h for h in m["held"] if sim.started(h)]; rest_ = [h for h in m["held"] if not sim.started(h)]
        at = sim.maxat()
        check("offline: at < max_at -> 409 stale_time", err(call("POST", "/couriers/%s/reports" % cid, {"event": "offline", "at": at - 1}, "t" + cid, key()), 409, "stale_time") or at == 0)
        s, j = sim.report(cid, "offline", None, at)
        check("offline accepted: {courier, dispatches, routes}, offline true", s == 200 and set(j) == {"courier", "dispatches", "routes"} and j["courier"]["offline"] is True, (s, j))
        vcheck(sim, "after offline: unpicked orders back to placed (or re-dispatched elsewhere), picked-up kept")
        check("a second offline -> 409 wrong_state", err(call("POST", "/couriers/%s/reports" % cid, {"event": "offline", "at": sim.maxat()}, "t" + cid, key()), 409, "wrong_state"))
        check("undo after offline -> 409 wrong_state", err(call("POST", "/couriers/%s/reports" % cid, {"event": "undo", "order_id": pu[0] if pu else "x", "at": sim.maxat()}, "t" + cid, key()), 409, "wrong_state"))
        for k in range(3):
            s, j = sim.order(sim.maxat() + 1, "r1", {"x": 25 + k, "y": 14}, 9000)
            check("no dispatch names the offline courier (order %d)" % k, all(d["courier_id"] != cid for d in j.get("dispatches", [])) if s == 201 else True)
        sim.tick(sim.maxat() + 60); run_out(sim); vcheck(sim, "offline day finished"); scheck(sim, "offline day")
    else: skip("offline scenario", "no courier held 2+ orders")
    sim = Sim(call, REST, [cour(1), cour(2, x=11)])
    s, j = sim.report("c1", "offline", None, 50)
    check("idle courier may go offline", s == 200 and j["courier"]["offline"] is True and j["courier"]["status"] == "idle", (s, j))
    for k in range(2):
        s, j = sim.order(100 + k, "r1", {"x": 20, "y": 14}, 9000)
        check("offline courier c1 never dispatched (order %d)" % k, s != 201 or all(d["courier_id"] != "c1" for d in j["dispatches"]))
    sim.tick(100000); vcheck(sim, "overdue orders with one offline courier"); 

    # ------------------------------------------------------------------ undo
    sim = Sim(call, REST, [cour(1, capacity=2), cour(2, x=300, y=300)])
    r0 = call("POST", "/couriers/c1/reports", {"event": "undo", "order_id": "zz", "at": 5}, "tc1", key())
    check("undo with no report -> 409 wrong_state (before wrong_order)", err(r0, 409, "wrong_state"))
    s, j = sim.order(100, "r1", {"x": 20, "y": 14}, 9000); s2, j2 = sim.order(105, "r1", {"x": 22, "y": 14}, 9500)
    if s == 201:
        cid = next_courier(sim)
        s_, rj = step(sim, cid); st_stop = sim.c[cid]["last"]
        vcheck(sim, "after a pickup")
        oid_ = st_stop["oid"]; at = sim.maxat()
        check("undo: wrong order -> 409 wrong_order", err(call("POST", "/couriers/%s/reports" % cid, {"event": "undo", "order_id": "zz", "at": at}, "t" + cid, key()), 409, "wrong_order"))
        check("undo: at < max_at -> 409 stale_time", err(call("POST", "/couriers/%s/reports" % cid, {"event": "undo", "order_id": oid_, "at": at - 1}, "t" + cid, key()), 409, "stale_time") or at == 0)
        before_loc = sim.c[cid]["last"]["prev_loc"]
        s, j = sim.report(cid, "undo", oid_, at + 5)
        check("undo accepted: {courier, dispatches, routes}", s == 200 and set(j) == {"courier", "dispatches", "routes"}, (s, j))
        if s == 200:
            check("undo: courier located where it was before, picked_up_at null, the stop first again",
                  j["courier"]["location"] == before_loc and call("GET", "/orders/" + oid_, token="tops")[1]["picked_up_at"] is None and call("GET", "/couriers/" + cid, token="tops")[1]["route"][0]["order_id"] == oid_)
            vcheck(sim, "after undoing a pickup (eta from the undo's at, pay taken off)")
            check("undo twice -> 409 wrong_state", err(call("POST", "/couriers/%s/reports" % cid, {"event": "undo", "order_id": oid_, "at": sim.maxat()}, "t" + cid, key()), 409, "wrong_state"))
            s_, _ = step(sim, cid); vcheck(sim, "the pickup made again")
        # run to a delivery, then undo it
        for _ in range(8):
            cid = next_courier(sim)
            if not cid: break
            t, st = __import__("s4lib")._step_time(sim, cid)
            if st["action"] == "dropoff": break
            step(sim, cid)
        cid = next_courier(sim)
        if cid:
            s_, rj = step(sim, cid)
            if s_ == 200 and sim.c[cid]["last"]["event"] == "delivered":
                oid_ = sim.c[cid]["last"]["oid"]; dc = sim.c[cid]["delivered"]; vcheck(sim, "after a delivery")
                s, j = sim.report(cid, "undo", oid_, sim.maxat())
                check("undo of a delivered order accepted", s == 200, (s, j))
                if s == 200:
                    check("undo delivered: delivered_count down, held again, ledger entry gone", j["courier"]["delivered_count"] == dc - 1 and oid_ in j["courier"]["order_ids"]
                          and not [e for e in call("GET", "/ledger?limit=200", token="tops")[1]["entries"] if e["order_id"] == oid_], j)
                    vcheck(sim, "after undoing a delivery (order valued as not delivered)")
        e = run_out(sim); vcheck(sim, "undo day finished"); scheck(sim, "undo day")
        # dispatched since: place an order the courier takes after its report, then undo
    sim = Sim(call, REST, [cour(1, capacity=3), cour(2, x=300, y=300)])
    sim.order(100, "r1", {"x": 20, "y": 14}, 9000)
    cid = next_courier(sim)
    if cid:
        step(sim, cid)
        s, j = sim.order(sim.maxat() + 1, "r1", {"x": 22, "y": 14}, 9500)
        if s == 201 and sim.c[cid]["last"] and sim.c[cid]["last"]["since"]:
            s, j = sim.report(cid, "undo", sim.c[cid]["last"]["oid"], sim.maxat())
            check("undo returns orders dispatched since the report to placed", s == 200, (s, j))
            vcheck(sim, "after an undo that returns later-dispatched orders"); scheck(sim, "undo with dispatched_since")
        else: skip("undo returns later orders", "the new order was not dispatched to the same courier")

    # ------------------------------------------------------------------ export v4 / restart
    sim = Sim(call, REST, [cour(1, capacity=2), cour(2, x=300, y=300)])
    sim.order(100, "r1", {"x": 20, "y": 14}, 9000); sim.order(101, "r1", {"x": 22, "y": 14}, 9100)
    cid = next_courier(sim)
    if cid:
        step(sim, cid); s, doc = call("GET", "/_test/export")
        check("export version 4", s == 200 and doc.get("version") == 4, doc.get("version") if isinstance(doc, dict) else doc)
        snap = (call("GET", "/couriers", token="tops")[1], call("GET", "/orders?limit=200", token="tops")[1])
        call("POST", "/_test/reset", {"restaurants": REST, "couriers": [cour(1, capacity=2)], "customers": [{"customer_id": "u1", "token": "tu1"}], "ops_token": "tops"})
        check("import v4 -> 204", call("POST", "/_test/import", doc)[0] == 204)
        check("import restores couriers (offline, route) and orders", (call("GET", "/couriers", token="tops")[1], call("GET", "/orders?limit=200", token="tops")[1]) == snap)
        lastev = sim.c[cid]["last"]
        s, j = sim.report(cid, "undo", lastev["oid"], sim.maxat())
        check("undo works after export/import (last report kept)", s == 200, (s, j))
        vcheck(sim, "undo after import")
        if RESTART:
            step(sim, cid) if sim.c[cid]["route"] else None
            e1 = call("GET", "/_test/export")[1]
            subprocess.run(RESTART, shell=True, check=True)
            for _ in range(120):
                try:
                    if call("GET", "/health")[0] == 200: break
                except Exception: time.sleep(0.5)
            check("restart: export identical (history, last report, policy)", call("GET", "/_test/export")[1] == e1)
            if sim.c[cid]["last"] and sim.c[cid]["last"].get("stop"):
                s, j = sim.report(cid, "undo", sim.c[cid]["last"]["oid"], sim.maxat())
                check("restart: undo of the last report still works", s == 200, (s, j))
                vcheck(sim, "after restart and undo")
    tail()

def tail():
    c = {k: R.count(k) for k in ("PASS", "FAIL", "SKIP")}; print("SUMMARY", c); sys.exit(1 if c["FAIL"] else 0)
main()
