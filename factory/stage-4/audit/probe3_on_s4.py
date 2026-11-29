#!/usr/bin/env python3
"""Stage-3 probes re-run on stage 4 (shape changes: order +4 fields, courier +offline, export v4). Stage-3 auditor probes: python3 probe3.py <url> [--restart-cmd CMD]   (spec only; policy-dependent steps SKIP, never FAIL).
Covers: reset validation (traffic, shift), travel/promised_by with traffic, scheduled_for, shift in the courier record, eta (own oracle,
R15 depart rule) after every step, late reports (stale rules, takes effect at own at, max_at kept, value from delivered_at, dispatch at max_at),
shift eligibility, as_of eta null, export v3 round trip, restart."""
import copy, subprocess, sys, time
sys.path.insert(0, __import__("os").path.dirname(__file__))
from s2lib import *
URL = sys.argv[1]; call = mk(URL); R = []
RESTART = sys.argv[sys.argv.index("--restart-cmd") + 1] if "--restart-cmd" in sys.argv else None

def check(name, cond, detail=""):
    R.append("PASS" if cond else "FAIL"); print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  :: " + str(detail)[:400]))
def skip(name, why): R.append("SKIP"); print("SKIP " + name + " :: " + why)
def err(r, s, c): return r[0] == s and isinstance(r[1], dict) and r[1].get("error", {}).get("code") == c
n = [0]
def key(): n[0] += 1; return "k%d" % n[0]

REST = [{"restaurant_id": "r1", "location": {"x": 10, "y": 12}, "prep_seconds": 600},
        {"restaurant_id": "r2", "location": {"x": 40, "y": 12}, "prep_seconds": 300}]
def world(couriers, traffic=None):
    w = {"restaurants": REST, "couriers": couriers, "customers": [{"customer_id": "u1", "token": "tu1"}], "ops_token": "tops"}
    if traffic is not None: w["traffic"] = traffic
    return w
def cour(i, x=10, y=12, **kw): d = {"courier_id": "c%d" % i, "location": {"x": x, "y": y}, "token": "tc%d" % i}; d.update(kw); return d
RLOC = {"r1": REST[0]["location"], "r2": REST[1]["location"]}
PREP = {"r1": 600, "r2": 300}

class Sim:
    """Own model of the day: tracks orders, depart_at/depart_from (R15), route per courier; compares eta after every mutation."""
    def __init__(self, couriers, traffic=None):
        self.traffic = traffic or [{"from": 0, "seconds_per_block": 20}]
        r = call("POST", "/_test/reset", world(couriers, traffic)); assert r[0] == 204, r
        self.c = {c["courier_id"]: {"route": [], "depart_at": None, "depart_from": None, "tok": c["token"], "shift": c.get("shift")} for c in couriers}
        self.o = {}; self.log = []
    def maxat(self): return call("GET", "/summary", token="tops")[1]["at"]
    def absorb(self, resp, kind=None):
        T = self.maxat()
        for rt in resp.get("routes", []):
            cid = rt["courier_id"]; m = self.c[cid]; prev = m["route"][0] if m["route"] else None
            new = rt["stops"][0] if rt["stops"] else None
            if new is not None and new != prev:
                loc = call("GET", "/couriers/" + cid, token="tops")[1]["location"]
                m["depart_at"], m["depart_from"] = T, loc
            m["route"] = rt["stops"]
        return T
    def order(self, at, rid="r1", drop=None, price=9000, sched=None, tok="tu1"):
        b = {"restaurant_id": rid, "dropoff": drop or {"x": 20, "y": 14}, "price": price, "at": at}
        if sched is not None: b["scheduled_for"] = sched
        s, j = call("POST", "/orders", b, tok, key())
        if s == 201:
            o = dict(j["order"]); o["_rloc"] = RLOC[rid]; self.o[o["order_id"]] = o; self.absorb(j)
        return s, j
    def tick(self, at):
        s, j = call("POST", "/ticks", {"at": at}, "tops", key())
        if s == 200: self.absorb(j)
        return s, j
    def report(self, cid, ev, oid, at):
        s, j = call("POST", "/couriers/%s/reports" % cid, {"event": ev, "order_id": oid, "at": at}, self.c[cid]["tok"], key())
        if s == 200: self.absorb(j)
        return s, j
    def check_eta(self, label):
        T = self.maxat()
        st = {cid: m for cid, m in self.c.items() if m["route"]}
        orders = {oid: o for oid, o in self.o.items()}
        exp = eta_oracle(st, orders, self.traffic, T)
        bad = []
        for oid in self.o:
            s, got = call("GET", "/orders/" + oid, token="tops")
            if s != 200: bad.append((oid, s)); continue
            if "eta" not in got: bad.append((oid, "no eta field")); continue
            want = exp.get(oid)
            if got["status"] in ("placed", "delivered") and got["eta"] is not None: bad.append((oid, got["status"], got["eta"]))
            elif got["status"] in ("dispatched", "picked_up") and got["eta"] != want: bad.append((oid, "eta", got["eta"], want))
        check("eta matches own oracle after %s" % label, not bad, bad)

def main():
    # ------------------------------------------------ reset validation
    ok = [{"from": 0, "seconds_per_block": 20}, {"from": 14400, "seconds_per_block": 32}, {"from": 21600, "seconds_per_block": 20}]
    check("reset with the spec's traffic example -> 204", call("POST", "/_test/reset", world([cour(1)], ok))[0] == 204)
    bad_traffic = [("empty", []), ("first from 5", [{"from": 5, "seconds_per_block": 20}]), ("equal from", [{"from": 0, "seconds_per_block": 20}, {"from": 0, "seconds_per_block": 30}]),
                   ("falling from", [{"from": 0, "seconds_per_block": 20}, {"from": 100, "seconds_per_block": 20}, {"from": 50, "seconds_per_block": 20}]),
                   ("spb 4", [{"from": 0, "seconds_per_block": 4}]), ("spb 121", [{"from": 0, "seconds_per_block": 121}]),
                   ("spb float", [{"from": 0, "seconds_per_block": 20.0}]), ("spb bool", [{"from": 0, "seconds_per_block": True}]),
                   ("spb string", [{"from": 0, "seconds_per_block": "20"}]), ("from float", [{"from": 0.0, "seconds_per_block": 20}]),
                   ("negative from", [{"from": -1, "seconds_per_block": 20}]), ("extra field", [{"from": 0, "seconds_per_block": 20, "x": 1}]),
                   ("missing spb", [{"from": 0}]), ("not a list", {"from": 0, "seconds_per_block": 20}), ("entry not object", [0])]
    for lab, tr in bad_traffic:
        check("reset traffic %s -> 422" % lab, err(call("POST", "/_test/reset", world([cour(1)], tr)), 422, "validation_failed"))
    check("traffic spb 5 and 120 accepted", call("POST", "/_test/reset", world([cour(1)], [{"from": 0, "seconds_per_block": 5}, {"from": 1, "seconds_per_block": 120}]))[0] == 204)
    for lab, sh, good in [("start<end", {"start": 3600, "end": 28800}, True), ("start 0", {"start": 0, "end": 1}, True),
                          ("start==end", {"start": 5, "end": 5}, False), ("start>end", {"start": 9, "end": 5}, False), ("negative start", {"start": -1, "end": 5}, False),
                          ("float", {"start": 1.0, "end": 5}, False), ("bool", {"start": True, "end": 5}, False), ("extra", {"start": 1, "end": 5, "z": 1}, False),
                          ("missing end", {"start": 1}, False), ("string", {"start": "1", "end": 5}, False), ("list", [1, 5], False)]:
        r = call("POST", "/_test/reset", world([cour(1, shift=sh)]))
        check("reset shift %s -> %s" % (lab, 204 if good else 422), (r[0] == 204) if good else err(r, 422, "validation_failed"), r)
    # ------------------------------------------------ record shape
    call("POST", "/_test/reset", world([cour(1, shift={"start": 3600, "end": 28800}), cour(2), cour(0, capacity=2)]))
    s, cs = call("GET", "/couriers", token="tops")
    byid = {c["courier_id"]: c for c in cs["couriers"]}
    check("courier record: shift object / null, other fields kept", byid["c1"]["shift"] == {"start": 3600, "end": 28800} and byid["c2"]["shift"] is None
          and set(byid["c1"]) == {"courier_id", "status", "location", "order_id", "delivered_count", "capacity", "order_ids", "route", "shift", "offline"}, byid["c1"])
    check("courier reads own record with shift", call("GET", "/couriers/c1", token="tc1")[1]["shift"] == {"start": 3600, "end": 28800})
    # ------------------------------------------------ order timing with traffic
    tr = [{"from": 0, "seconds_per_block": 20}, {"from": 1000, "seconds_per_block": 50}]
    sim = Sim([cour(1), cour(2, x=300, y=300)], tr)
    s, j = sim.order(500, "r1", {"x": 20, "y": 14})  # ready 1100 -> rate 50
    if s == 201:
        o = j["order"]
        check("promised_by uses the rate at ready_at (50)", o["ready_at"] == 1100 and o["promised_by"] == 1100 + 50 * 12 + 900 and o["scheduled_for"] is None, o)
        check("order shape has scheduled_for and eta", set(o) == {"order_id", "customer_id", "restaurant_id", "dropoff", "price", "status", "placed_at", "ready_at", "promised_by", "courier_id", "dispatched_at", "picked_up_at", "delivered_at", "scheduled_for", "eta", "cancelled_at", "second_restaurant_id", "second_ready_at", "second_picked_up_at"}, sorted(o))
        check("a response order not yet dispatched has eta null", o["status"] != "placed" or o["eta"] is None)
    else: skip("promised_by with traffic", "order refused %s" % (j,))
    s, j = sim.order(100, "r1", {"x": 20, "y": 14})  # ready 700 -> rate 20
    if s == 201: check("promised_by uses rate 20 when ready_at < 1000", j["order"]["promised_by"] == 700 + 20 * 12 + 900, j["order"])
    s, j = sim.order(400, "r1", {"x": 20, "y": 14})  # ready 1000 exactly -> rate 50
    if s == 201: check("rate switches exactly at from (ready_at == 1000 -> 50)", j["order"]["promised_by"] == 1000 + 50 * 12 + 900, j["order"])
    # scheduled_for
    for lab, sc, ok_ in [("exactly at+prep", 1000 + 600, True), ("one below", 1000 + 599, False), ("far later", 9000, True)]:
        s, j = call("POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 20, "y": 14}, "price": 9000, "at": 1000, "scheduled_for": sc}, "tu1", key())
        if ok_:
            check("scheduled_for %s accepted or refused as capacity (not 422)" % lab, s in (201, 409), (s, j))
            if s == 201:
                check("scheduled order: ready_at = scheduled_for, promised follows, scheduled_for shown",
                      j["order"]["ready_at"] == sc and j["order"]["scheduled_for"] == sc and j["order"]["promised_by"] == sc + rate(tr, sc) * 12 + 900, j["order"])
                sim.o[j["order"]["order_id"]] = dict(j["order"], _rloc=RLOC["r1"]); sim.absorb(j)
        else:
            check("scheduled_for %s -> 422" % lab, err((s, j), 422, "validation_failed"), (s, j))
    for lab, sc in [("float", 2000.5), ("string", "2000"), ("bool", True), ("negative", -5), ("null", None)]:
        r = call("POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 20, "y": 14}, "price": 9000, "at": 1001, "scheduled_for": sc}, "tu1", key())
        check("scheduled_for %s -> 422 (null may also be read as absent)" % lab, err(r, 422, "validation_failed") or (sc is None and r[0] in (201, 409)), r)
    check("scheduled_for 422 is at the body step (before stale)", err(call("POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 20, "y": 14}, "price": 9000, "at": 0, "scheduled_for": 1}, "tu1", key()), 422, "validation_failed"))
    sim.check_eta("orders with traffic")

    # ------------------------------------------------ eta over a day + late reports
    sim = Sim([cour(1)], [{"from": 0, "seconds_per_block": 20}, {"from": 3000, "seconds_per_block": 40}])
    s, j = sim.order(100, "r1", {"x": 20, "y": 14}, 9000)
    if s != 201: skip("late report scenario", "first order refused"); return tail()
    o1 = j["order"]["order_id"]; ready = j["order"]["ready_at"]
    if j["order"]["status"] != "dispatched": sim.tick(200)
    sim.check_eta("dispatch")
    s2, j2 = sim.order(300, "r2", {"x": 45, "y": 14}, 7000)   # second order queued behind the only courier
    sim.check_eta("second order")
    s, t = sim.tick(2000)
    check("tick at 2000 ok", s == 200)
    sim.check_eta("tick (stops no earlier than max_at)")
    # ---- late report: picked_up at `ready` while max_at is 2000
    s, j = sim.report("c1", "picked_up", o1, ready)
    check("late picked_up (at < max_at) accepted, not stale_time", s == 200, (s, j))
    if s == 200:
        so = call("GET", "/orders/" + o1, token="tops")[1]
        check("late picked_up: picked_up_at = report at; courier at the restaurant", so["picked_up_at"] == ready and so["status"] == "picked_up" and j["courier"]["location"] == RLOC["r1"], (so, j["courier"]))
        check("late report does not lower highest accepted at", sim.maxat() == 2000)
        check("late report response routes/dispatches present", {"courier", "dispatches", "routes"} == set(j))
        sim.check_eta("late picked_up (courier leaves at T=max_at)")
        # stale rules
        check("report at < previous accepted report's at -> 409 stale_time", err(call("POST", "/couriers/c1/reports", {"event": "delivered", "order_id": o1, "at": ready - 1}, "tc1", key()), 409, "stale_time"))
        check("stale_time beats wrong_order for a report below the previous report's at", err(call("POST", "/couriers/c1/reports", {"event": "delivered", "order_id": "nope", "at": ready - 1}, "tc1", key()), 409, "stale_time"))
        check("report with at == previous report's at is not stale (R16)", call("POST", "/couriers/c1/reports", {"event": "delivered", "order_id": "nope", "at": ready}, "tc1", key())[0] == 409
              and err(call("POST", "/couriers/c1/reports", {"event": "delivered", "order_id": "nope", "at": ready}, "tc1", key()), 409, "wrong_order"))
        check("orders/ticks stay strict: order at 1999 -> stale_time", err(call("POST", "/orders", {"restaurant_id": "r1", "dropoff": {"x": 20, "y": 14}, "price": 9000, "at": 1999}, "tu1", key()), 409, "stale_time"))
        check("tick at 1999 -> stale_time", err(call("POST", "/ticks", {"at": 1999}, "tops", key()), 409, "stale_time"))
        check("after refusals max_at unchanged", sim.maxat() == 2000)
        # late delivered, value follows delivered_at even after being counted undelivered
        sim.tick(9000)
        sm = call("GET", "/summary", token="tops")[1]
        po = call("GET", "/orders/" + o1, token="tops")[1]["promised_by"]
        v_before = sm["value"]
        d_at = 1500 if 1500 >= ready else ready + 100
        # the courier must be able to deliver: dropoff leg from restaurant
        s, j = sim.report("c1", "delivered", o1, d_at)
        check("late delivered accepted below max_at 9000", s == 200, (s, j))
        if s == 200:
            do = call("GET", "/orders/" + o1, token="tops")[1]
            check("delivered_at is the report's at", do["delivered_at"] == d_at and do["status"] == "delivered", do)
            sm2 = call("GET", "/summary", token="tops")[1]
            exp_val = value({"promised_by": po, "price": 9000, "delivered_at": d_at}, None)
            led = call("GET", "/ledger", token="tops")[1]["entries"]
            check("summary after late delivery: at stays 9000, delivered 1, ledger has the order", sm2["at"] == 9000 and sm2["delivered"] == 1 and led and led[0]["order_id"] == o1, (sm2, led))
            others = [x for x in sim.o if x != o1]
            # value of o1 follows delivered_at; the other accepted order(s) are counted by their own state
            ov = {x: call("GET", "/orders/" + x, token="tops")[1] for x in others}
            other_val = 0
            for x, ob in ov.items():
                other_val += value({"promised_by": ob["promised_by"], "price": ob["price"], "delivered_at": ob["delivered_at"]}, 9000) or 0
            check("value follows delivered_at, not the earlier undelivered count", sm2["value"] == exp_val + other_val, (sm2["value"], exp_val, other_val, v_before))
            if j["dispatches"]:
                da = [call("GET", "/orders/" + d["order_id"], token="tops")[1]["dispatched_at"] for d in j["dispatches"]]
                check("dispatches of a late report are made at the highest accepted at (9000)", all(x == 9000 for x in da), da)
            else: skip("dispatch at max_at in a late report response", "no dispatch in this response (policy)")
            sim.check_eta("late delivered")
    # ---- late report below dispatched_at for picked_up
    sim = Sim([cour(1)])
    s, j = sim.order(1000, "r1", {"x": 20, "y": 14}, 9000)
    if s == 201:
        oid = j["order"]["order_id"]; da = j["order"]["dispatched_at"]
        sim.tick(1200)
        da = call("GET", "/orders/" + oid, token="tops")[1]["dispatched_at"]
        if da is not None:
            check("picked_up with at < dispatched_at -> 409 stale_time (not not_ready)", err(call("POST", "/couriers/c1/reports", {"event": "picked_up", "order_id": oid, "at": da - 1}, "tc1", key()), 409, "stale_time"))
            check("picked_up with at >= dispatched_at but < ready_at -> not_ready", err(call("POST", "/couriers/c1/reports", {"event": "picked_up", "order_id": oid, "at": da}, "tc1", key()), 409, "not_ready") or da >= j["order"]["ready_at"])
        else: skip("picked_up below dispatched_at", "not dispatched yet")
    # ------------------------------------------------ shifts
    sim = Sim([cour(1, shift={"start": 3000, "end": 6000})])
    s, j = sim.order(2900, "r1", {"x": 20, "y": 14}, 9000)
    if s == 201:
        check("no dispatch to a courier before its shift starts (at 2900 < 3000)", j["dispatches"] == [] and j["order"]["status"] == "placed", j)
        s, t = sim.tick(2990)
        check("tick before shift: still no dispatch", t["dispatches"] == [] if s == 200 else False, (s, t))
        s, t = sim.tick(3000)
        check("on shift at start (3000): courier eligible; §1.4 or policy dispatches by promised_by",
              s == 200, (s, t))
        sim.check_eta("shift start")
        for at in (3600, 4200, 5000):
            sim.tick(at)
        st = call("GET", "/orders/" + j["order"]["order_id"], token="tops")[1]
        check("order dispatched while on shift (before shift end)", st["status"] != "placed" and st["dispatched_at"] is not None and 3000 <= st["dispatched_at"] < 6000, st)
        # courier keeps order after shift end and finishes
        cc = call("GET", "/couriers/c1", token="tops")[1]
        if cc["route"]:
            sim.tick(7000)
            cc2 = call("GET", "/couriers/c1", token="tops")[1]
            check("courier keeps held orders after its shift ended", cc2["order_ids"] == cc["order_ids"] and cc2["route"] == cc["route"], (cc, cc2))
            first = cc2["route"][0]
            r = sim.report("c1", "picked_up" if first["action"] == "pickup" else "delivered", first["order_id"], max(7000, call("GET", "/orders/" + first["order_id"], token="tops")[1]["ready_at"]))
            check("an off-shift courier can still report its stops", r[0] == 200, r)
        # off-shift courier gets no new dispatch
        s, j2 = sim.order(7100, "r1", {"x": 21, "y": 14}, 9000)
        if s == 201: check("no dispatch to a courier after its shift ended", j2["dispatches"] == [], j2)
        sim.tick(9000); sim.tick(20000)
        o2 = call("GET", "/orders?limit=200", token="tops")[1]["orders"]
        check("§1.4 counts only on-shift couriers: off-shift courier never dispatched after 6000",
              all(x["dispatched_at"] is None or x["dispatched_at"] < 6000 or x["placed_at"] < 6000 for x in o2), [(x["order_id"], x["dispatched_at"]) for x in o2])
    else: skip("shift scenario", "refused %s" % (j,))
    # ------------------------------------------------ as_of eta null, export v3, restart
    sim = Sim([cour(1), cour(2, x=12, y=12)], [{"from": 0, "seconds_per_block": 25}])
    placed = [sim.order(100 + i, "r1", {"x": 20 + i, "y": 14}, 9000 + i) for i in range(4)]
    sim.tick(400)
    acc = [j["order"]["order_id"] for s, j in placed if s == 201]
    if acc:
        sim.check_eta("export day")
        mx = sim.maxat()
        e0 = call("GET", "/orders/%s?as_of=%d" % (acc[0], mx), token="tops")[1]
        check("as_of read: eta null", e0.get("eta", "missing") is None, e0)
        cs0 = call("GET", "/couriers", token="tops")[1]
        # first report so a last_report_at exists
        first = next((c for c in cs0["couriers"] if c["route"]), None)
        if first:
            st0 = first["route"][0]; od = call("GET", "/orders/" + st0["order_id"], token="tops")[1]
            at = max(mx, od["ready_at"] + 400) if st0["action"] == "pickup" else mx
            sim.report(first["courier_id"], "picked_up" if st0["action"] == "pickup" else "delivered", st0["order_id"], at)
            lastrep = at
        else: lastrep = None
        s, doc = call("GET", "/_test/export")
        check("export version 4", s == 200 and doc.get("version") == 4, doc.get("version") if isinstance(doc, dict) else doc)
        etas = {x: call("GET", "/orders/" + x, token="tops")[1]["eta"] for x in acc}
        cs1 = call("GET", "/couriers", token="tops")[1]
        w = copy.deepcopy(world([cour(1), cour(2, x=12, y=12)])); call("POST", "/_test/reset", w)
        check("import v3 -> 204", call("POST", "/_test/import", doc)[0] == 204)
        check("import restores etas (departure state kept)", {x: call("GET", "/orders/" + x, token="tops")[1]["eta"] for x in acc} == etas, etas)
        check("import restores couriers incl. shift", call("GET", "/couriers", token="tops")[1] == cs1)
        if first and lastrep is not None:
            check("import keeps the courier's last report: report below it -> stale_time", err(call("POST", "/couriers/%s/reports" % first["courier_id"], {"event": "delivered", "order_id": "nope", "at": lastrep - 1}, "t" + first["courier_id"].replace("c", "c"), key()), 409, "stale_time"))
        if RESTART:
            snap = (call("GET", "/_test/export")[1], etas)
            subprocess.run(RESTART, shell=True, check=True)
            for _ in range(120):
                try:
                    if call("GET", "/health")[0] == 200: break
                except Exception: time.sleep(0.5)
            check("restart: export identical (policy plans, departures, last reports)", call("GET", "/_test/export")[1] == snap[0])
            check("restart: etas equal", {x: call("GET", "/orders/" + x, token="tops")[1]["eta"] for x in acc} == etas)
            if first and lastrep is not None:
                check("restart keeps the courier's last report: below it -> stale_time", err(call("POST", "/couriers/%s/reports" % first["courier_id"], {"event": "delivered", "order_id": "nope", "at": lastrep - 1}, "t" + first["courier_id"], key()), 409, "stale_time"))
    tail()

def tail():
    c = {k: R.count(k) for k in ("PASS", "FAIL", "SKIP")}; print("SUMMARY", c); sys.exit(1 if c["FAIL"] else 0)
main()
