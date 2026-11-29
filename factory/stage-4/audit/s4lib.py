"""Stage-4 auditor model: drives the API as the courier/customer apps would and keeps an independent model of the day
(orders, routes, pay, history, ledger) from the spec text.  verify() compares the model with the API; sweep() checks `as_of`."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from s2lib import mk, blocks, rate, value

class Sim:
    def __init__(self, call, restaurants, couriers, traffic=None, customers=("u1", "u2")):
        self.call = call; self.traffic = traffic or [{"from": 0, "seconds_per_block": 20}]
        w = {"restaurants": restaurants, "couriers": couriers, "customers": [{"customer_id": c, "token": "t" + c} for c in customers], "ops_token": "tops"}
        if traffic is not None: w["traffic"] = traffic
        r = call("POST", "/_test/reset", w); assert r[0] == 204, r
        self.rest = {r_["restaurant_id"]: r_ for r_ in restaurants}
        self.c = {c["courier_id"]: dict(tok=c["token"], cap=c.get("capacity", 1), loc=dict(c["location"]), route=[], held=[], depart_at=None, depart_from=None,
                                        offline=False, last=None, delivered=0) for c in couriers}
        self.o = {}; self.hist = {}; self.ledger = []; self.pay = {}; self.n = 0; self.bad = []
    def key(self): self.n += 1; return "s4-%d" % self.n
    def maxat(self): return self.call("GET", "/summary", token="tops")[1]["at"]
    # ---- model helpers
    def stoploc(self, st):
        o = self.o[st["order_id"]]
        return {"pickup": self.rest[o["restaurant_id"]]["location"], "second_pickup": self.rest[o["second_restaurant_id"]]["location"] if o.get("second_restaurant_id") else None,
                "dropoff": o["dropoff"]}[st["action"]]
    def started(self, oid): o = self.o[oid]; return o["picked_up_at"] is not None or o["second_picked_up_at"] is not None
    def status(self, o):
        if o["cancelled_at"] is not None: return "cancelled"
        if o["delivered_at"] is not None: return "delivered"
        if o["courier_id"] is None: return "placed"
        two = o.get("second_restaurant_id")
        if o["picked_up_at"] is not None and (not two or o["second_picked_up_at"] is not None): return "picked_up"
        return "dispatched"
    def _routes(self, resp, reporter=None):
        T = self.maxat()
        for rt in resp.get("routes", []):
            cid = rt["courier_id"]; m = self.c[cid]; prev = m["route"][0] if m["route"] else None; new = rt["stops"][0] if rt["stops"] else None
            if prev is not None and new is not None and new != prev and cid != reporter:
                self.bad.append(("on-its-way first stop changed", cid, prev, new))
            if new is not None and new != prev:
                m["depart_at"], m["depart_from"] = T, dict(self.call("GET", "/couriers/" + cid, token="tops")[1]["location"])
            if new is None: m["depart_at"] = m["depart_from"] = None
            m["route"] = rt["stops"]
        return T
    def _dispatches(self, resp, T):
        for d in resp.get("dispatches", []):
            o = self.o[d["order_id"]]; m = self.c[d["courier_id"]]
            if m["offline"]: self.bad.append(("dispatch to offline courier", d))
            o["courier_id"] = d["courier_id"]; o["dispatched_at"] = T; m["held"].append(d["order_id"])
            self.hist[d["order_id"]].append((T, "dispatched", d["courier_id"]))
            if m["last"] and m["last"].get("stop"): m["last"]["since"].append(d["order_id"])
            o["status"] = self.status(o)
    # ---- operations
    def order(self, at, rid="r1", drop=None, price=9000, sched=None, second=None, tok="tu1"):
        b = {"restaurant_id": rid, "dropoff": drop or {"x": 20, "y": 14}, "price": price, "at": at}
        if sched is not None: b["scheduled_for"] = sched
        if second is not None: b["second_restaurant_id"] = second
        s, j = self.call("POST", "/orders", b, tok, self.key())
        if s == 201:
            o = dict(j["order"]); self.o[o["order_id"]] = o; self.hist[o["order_id"]] = [(o["placed_at"], "placed", None)]
            T = self._routes(j); self._dispatches(j, T)
            for oid2 in [o["order_id"]]: self.o[oid2]["status"] = self.status(self.o[oid2])
        return s, j
    def tick(self, at):
        s, j = self.call("POST", "/ticks", {"at": at}, "tops", self.key())
        if s == 200: T = self._routes(j); self._dispatches(j, T)
        return s, j
    def cancel(self, oid, at, tok="tu1"):
        s, j = self.call("POST", "/orders/%s/cancel" % oid, {"at": at}, tok, self.key())
        if s == 200:
            o = self.o[oid]; o["cancelled_at"] = at; o["status"] = "cancelled"; self.hist[oid].append((at, "cancelled", None))
            T = self._routes(j); self._dispatches(j, T)
        return s, j
    def report(self, cid, ev, oid, at):
        m = self.c[cid]; body = {"event": ev, "at": at}
        if oid is not None: body["order_id"] = oid
        s, j = self.call("POST", "/couriers/%s/reports" % cid, body, m["tok"], self.key())
        if s != 200: return s, j
        if ev == "offline":
            ret = [h for h in m["held"] if not self.started(h)]
            for h in ret:
                o = self.o[h]; o["courier_id"] = None; o["dispatched_at"] = None; o["status"] = "placed"; self.hist[h].append((at, "returned", None))
            m["held"] = [h for h in m["held"] if h not in ret]; m["offline"] = True; m["last"] = {"event": "offline", "at": at}
        elif ev == "undo":
            lr = m["last"]; ret = list(lr["since"])
            for h in ret:
                o = self.o[h]; o["courier_id"] = None; o["dispatched_at"] = None; o["status"] = "placed"; self.hist[h].append((at, "returned", None))
            m["held"] = [h for h in m["held"] if h not in ret]
            for h, d in lr["pay"].items(): self.pay[h] = self.pay.get(h, 0) - d
            m["loc"] = lr["prev_loc"]; o = self.o[oid]
            kind = {"picked_up": "picked_up", "second_picked_up": "second_picked_up", "delivered": "delivered"}[lr["event"]]
            field = {"picked_up": "picked_up_at", "second_picked_up": "second_picked_up_at", "delivered": "delivered_at"}[lr["event"]]
            o[field] = None
            for i in range(len(self.hist[oid]) - 1, -1, -1):
                if self.hist[oid][i][1] == kind: del self.hist[oid][i]; break
            if lr["event"] == "delivered":
                m["held"].insert(lr["index"], oid); m["delivered"] -= 1; self.ledger = [e for e in self.ledger if e["order_id"] != oid]
            m["last"] = {"event": "undo", "at": at}; o["status"] = self.status(o)
            for h in ret: pass
        else:
            o = self.o[oid]; stop = {"picked_up": "pickup", "second_picked_up": "second_pickup", "delivered": "dropoff"}[ev]
            tgt = self.stoploc({"order_id": oid, "action": stop}); prev = dict(m["loc"])
            on = [h for h in m["held"] if self.started(h)]; deltas = {}
            if on:
                share = 10 * blocks(prev, tgt) // len(on)
                for h in on: deltas[h] = share; self.pay[h] = self.pay.get(h, 0) + share
            idx = m["held"].index(oid) if oid in m["held"] else None
            m["loc"] = dict(tgt)
            if ev == "picked_up": o["picked_up_at"] = at; self.hist[oid].append((at, "picked_up", cid))
            elif ev == "second_picked_up": o["second_picked_up_at"] = at; self.hist[oid].append((at, "second_picked_up", cid))
            else:
                o["delivered_at"] = at; m["held"].remove(oid); m["delivered"] += 1; self.hist[oid].append((at, "delivered", cid))
                restaurants = o["price"] * 70 // 100; sec = restaurants // 2 if o.get("second_restaurant_id") else 0
                cour = min(600 + self.pay.get(oid, 0), o["price"] - restaurants)
                self.ledger.append({"order_id": oid, "courier_id": cid, "restaurant_id": o["restaurant_id"], "price": o["price"], "restaurant": restaurants - sec,
                                    "courier": cour, "platform": o["price"] - restaurants - cour, "second_restaurant_id": o.get("second_restaurant_id"), "second_restaurant": sec})
            o["status"] = self.status(o)
            m["last"] = {"event": ev, "stop": True, "oid": oid, "at": at, "prev_loc": prev, "pay": deltas, "index": idx, "since": []}
        T = self._routes(j, reporter=cid); self._dispatches(j, T)
        return s, j
    # ---- oracles
    def eta_expected(self):
        T = self.maxat(); out = {}
        for cid, m in self.c.items():
            if not m["route"]: continue
            t = m["depart_at"]; loc = m["depart_from"]
            for st in m["route"]:
                o = self.o[st["order_id"]]; tgt = self.stoploc(st)
                arrive = t + rate(self.traffic, t) * blocks(loc, tgt)
                if st["action"] == "pickup": arrive = max(arrive, o["ready_at"])
                if st["action"] == "second_pickup": arrive = max(arrive, o["second_ready_at"])
                made = max(arrive, T)
                if st["action"] == "dropoff": out[st["order_id"]] = made
                t = made; loc = tgt
        return out
    def verify(self, label):
        bad = list(self.bad); self.bad = []
        eta = self.eta_expected()
        for oid, o in self.o.items():
            s, g = self.call("GET", "/orders/" + oid, token="tops")
            want = dict(status=self.status(o), courier_id=o["courier_id"], dispatched_at=o["dispatched_at"], picked_up_at=o["picked_up_at"],
                        second_picked_up_at=o["second_picked_up_at"], delivered_at=o["delivered_at"], cancelled_at=o["cancelled_at"])
            want["eta"] = eta.get(oid) if want["status"] in ("dispatched", "picked_up") else None
            for k, v in want.items():
                if g.get(k, "MISSING") != v: bad.append(("order", oid, k, g.get(k, "MISSING"), v))
        s, cs = self.call("GET", "/couriers", token="tops")
        for c in cs["couriers"]:
            m = self.c[c["courier_id"]]
            need = []
            for h in m["held"]:
                o = self.o[h]
                if o["picked_up_at"] is None: need.append((h, "pickup"))
                if o.get("second_restaurant_id") and o["second_picked_up_at"] is None: need.append((h, "second_pickup"))
                need.append((h, "dropoff"))
            got = [(st["order_id"], st["action"]) for st in c["route"]]
            if sorted(got) != sorted(need): bad.append(("route stops", c["courier_id"], got, need))
            for i, (h, a) in enumerate(got):
                if a == "dropoff" and any(x[0] == h and x[1] != "dropoff" for x in got[i:]): bad.append(("pickup after dropoff", c["courier_id"], got))
            if c["order_ids"] != m["held"]: bad.append(("order_ids", c["courier_id"], c["order_ids"], m["held"]))
            if c["location"] != m["loc"]: bad.append(("location", c["courier_id"], c["location"], m["loc"]))
            if c["offline"] != m["offline"] or c["delivered_count"] != m["delivered"]: bad.append(("offline/delivered_count", c["courier_id"], c["offline"], c["delivered_count"]))
            exp = "idle" if not got else ("to_dropoff" if got[0][1] == "dropoff" else "to_pickup")
            if c["status"] != exp or c["order_id"] != (got[0][0] if got else None) or len(c["order_ids"]) > c["capacity"]: bad.append(("record", c["courier_id"], c))
        s, led = self.call("GET", "/ledger?limit=200", token="tops")
        if led["entries"] != self.ledger: bad.append(("ledger", led["entries"][-2:], self.ledger[-2:]))
        s, sm = self.call("GET", "/summary", token="tops")
        exp_sum = self.summary_at(None)
        if sm != exp_sum: bad.append(("summary", sm, exp_sum))
        return label, bad
    def summary_at(self, T):
        at = self.maxat() if T is None else T
        acc = dl = canc = 0; val = 0; rt = ct = pt = 0
        for oid, o in self.o.items():
            ev = [e for e in self.hist[oid] if T is None or e[0] <= T]
            if not ev or ev[0][1] != "placed" and False: continue
            if o["placed_at"] > at: continue
            acc += 1
            cancelled = any(e[1] == "cancelled" for e in ev); delivered = [e for e in ev if e[1] == "delivered"]
            if cancelled: canc += 1; continue
            if delivered:
                dl += 1; d_at = delivered[-1][0]
                val += value({"promised_by": o["promised_by"], "price": o["price"], "delivered_at": d_at}, None)
                le = next((e for e in self.ledger if e["order_id"] == oid), None)
                if le: rt += le["restaurant"] + le["second_restaurant"]; ct += le["courier"]; pt += le["platform"]
            elif at > o["promised_by"] + 1800: val -= o["price"] // 2
        return {"at": at, "accepted": acc, "delivered": dl, "cancelled": canc, "value": val, "restaurant_total": rt, "courier_total": ct, "platform_total": pt}
    def order_at(self, oid, T):
        o = self.o[oid]
        if o["placed_at"] > T: return None
        v = dict(courier_id=None, dispatched_at=None, picked_up_at=None, second_picked_up_at=None, delivered_at=None, cancelled_at=None)
        for (at, kind, cid) in self.hist[oid]:
            if at > T: continue
            if kind == "dispatched": v["courier_id"], v["dispatched_at"] = cid, at
            elif kind == "returned": v["courier_id"], v["dispatched_at"] = None, None
            elif kind == "picked_up": v["picked_up_at"] = at
            elif kind == "second_picked_up": v["second_picked_up_at"] = at
            elif kind == "delivered": v["delivered_at"] = at
            elif kind == "cancelled": v["cancelled_at"] = at
        probe = dict(o, **v)
        v["status"] = self.status(probe); v["eta"] = None
        return v
    def sweep(self, label, extra_times=()):
        times = sorted({e[0] + d for h in self.hist.values() for e in h for d in (-1, 0, 1)} | set(extra_times) | {0})
        mx = self.maxat(); times = [t for t in times if 0 <= t <= mx] + [mx]; bad = []
        for T in times:
            s, sm = self.call("GET", "/summary?as_of=%d" % T, token="tops"); want = self.summary_at(T)
            if s != 200 or sm != want: bad.append(("summary", T, sm, want))
            for oid in self.o:
                want_o = self.order_at(oid, T); s, g = self.call("GET", "/orders/%s?as_of=%d" % (oid, T), token="tops")
                if want_o is None:
                    if s != 404: bad.append(("order should be 404", oid, T, s))
                    continue
                for k, v in want_o.items():
                    if g.get(k, "MISSING") != v: bad.append(("order", oid, T, k, g.get(k, "MISSING"), v))
        return "%s (%d as_of times)" % (label, len(times)), bad[:6]

def _step_time(sim, cid):
    m = sim.c[cid]; st = m["route"][0]; o = sim.o[st["order_id"]]; tgt = sim.stoploc(st)
    t = m["depart_at"] + rate(sim.traffic, m["depart_at"]) * blocks(m["depart_from"], tgt)
    if st["action"] == "pickup": t = max(t, o["ready_at"], o["dispatched_at"] or 0)
    if st["action"] == "second_pickup": t = max(t, o["second_ready_at"], o["dispatched_at"] or 0)
    last = m["last"]["at"] if m["last"] else 0
    return max(t, last), st

def step(sim, cid):
    t, st = _step_time(sim, cid)
    ev = {"pickup": "picked_up", "second_pickup": "second_picked_up", "dropoff": "delivered"}[st["action"]]
    return sim.report(cid, ev, st["order_id"], t)

def next_courier(sim):
    best = None
    for cid, m in sim.c.items():
        if m["route"]:
            t, _ = _step_time(sim, cid)
            if best is None or (t, cid) < best[0]: best = ((t, cid), cid)
    return best[1] if best else None

def run_out(sim, limit=60, tick_every=3):
    n = 0
    while n < limit:
        cid = next_courier(sim)
        if cid is None: break
        s, j = step(sim, cid); n += 1
        if s != 200: return ("step refused", cid, s, j)
        if n % tick_every == 0: sim.tick(sim.maxat() + 1)
    return None
