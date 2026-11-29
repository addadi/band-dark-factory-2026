"""Courier-app driver (§Routes 'What the courier apps do') + an independent shared-travel pay model."""
from lib import *

class Driver:
    """Plays the couriers of the current world by the spec, event by event, through the service's own routes.
    Models pay independently: every leg's blocks shared floor(10*blocks/n) among the orders on board."""
    def __init__(self, s, slow=None):
        self.s = s
        self.slow = slow or {}   # courier_id -> extra seconds before each report (a slow courier)
        self.loc = {c["courier_id"]: (c["location"]["x"], c["location"]["y"]) for c in s.world["couriers"]}
        self.onboard = {c["courier_id"]: [] for c in s.world["couriers"]}
        self.leave = s.leave      # maintained by the client for every response seen
        self.pay = {}
        self.info = {}      # order_id -> order object (static fields)
        self.reports = []   # (cid, event, oid, at)
        self.dep_from = {c["courier_id"]: None for c in s.world["couriers"]}
        self.last_leg = {}
        self.shared = 0     # legs travelled with n >= 2 orders on board

    def rate(self, t):
        tr = self.s.world.get("traffic") or [{"from": 0, "seconds_per_block": 20}]
        r = tr[0]["seconds_per_block"]
        for e in tr:
            if e["from"] <= t: r = e["seconds_per_block"]
        return r

    def order(self, oid):
        if oid not in self.info: self.info[oid] = self.s.get_order(oid)
        return self.info[oid]

    def sync(self, at):
        """learn which idle couriers just got a route: they leave at `at`"""
        for c in self.s.ops("GET", "/couriers").body["couriers"]:
            cid = c["courier_id"]
            if c["route"] and self.leave[cid] is None: self.leave[cid] = at
            if not c["route"]: self.leave[cid] = None
        return

    def courier(self, cid):
        return self.s.get_courier(cid)

    def next_event(self):
        """earliest (time, cid, event, oid) over couriers with a route"""
        best = None
        for c in self.s.ops("GET", "/couriers").body["couriers"]:
            if not c["route"]: continue
            cid = c["courier_id"]; st = c["route"][0]; o = self.order(st["order_id"])
            where = (o["dropoff"]["x"], o["dropoff"]["y"]) if st["action"] == "dropoff" else (self.restloc(o) if st["action"] == "pickup" else self.restloc(o, second=True))
            arr = self.leave[cid] + self.rate(self.leave[cid]) * (abs(self.loc[cid][0] - where[0]) + abs(self.loc[cid][1] - where[1]))
            if st["action"] == "pickup": arr = max(arr, o["ready_at"])
            if st["action"] == "second_pickup": arr = max(arr, o["second_ready_at"])
            arr += self.slow.get(cid, 0)
            ev = {"pickup": "picked_up", "second_pickup": "second_picked_up", "dropoff": "delivered"}[st["action"]]
            key = (arr, cid)
            if best is None or key < best[0]: best = (key, ev, st["order_id"], where)
        return best

    def restloc(self, o, second=False):
        rid = o["second_restaurant_id"] if second else o["restaurant_id"]
        for r in self.s.world["restaurants"]:
            if r["restaurant_id"] == rid: return (r["location"]["x"], r["location"]["y"])

    def step(self):
        """perform the earliest report; returns False when nobody has a route"""
        b = self.next_event()
        if b is None: return False
        (arr, cid), ev, oid, where = b
        at = max(arr, self.s.hi)
        # pay model: leg from the courier's location to this stop, shared by the orders on board
        blocks = abs(self.loc[cid][0] - where[0]) + abs(self.loc[cid][1] - where[1])
        n = len(self.onboard[cid])
        if n >= 2 and blocks > 0: self.shared += 1
        incs = {o2: 10 * blocks // n for o2 in self.onboard[cid]} if n else {}
        snap = {"cid": cid, "ev": ev, "oid": oid, "prev_loc": self.loc[cid], "onboard": list(self.onboard[cid]), "incs": incs, "prev_dep": self.dep_from[cid], "prev_leave": self.leave[cid]}
        for o2, v in incs.items(): self.pay[o2] = self.pay.get(o2, 0) + v
        r = self.s.report(cid, ev, oid, at)
        eq(r.status, 200, "report %s %s %s at %d: %r" % (cid, ev, oid, at, r))
        self.reports.append((cid, ev, oid, at))
        self.last_leg[cid] = snap
        self.loc[cid] = where
        if ev in ("picked_up", "second_picked_up"):
            if oid not in self.onboard[cid]: self.onboard[cid].append(oid)     # on board from its first pickup, either kind
        else: self.onboard[cid].remove(oid)
        self.leave[cid] = self.s.hi if r.body["courier"]["route"] else None
        self.dep_from[cid] = where if r.body["courier"]["route"] else None
        return True

    def undo_last(self, cid, at):
        """the courier's app takes back its last stop report: the model puts back what that report changed"""
        sn = self.last_leg.pop(cid)
        r = self.s.undo(cid, sn["oid"], at)
        eq(r.status, 200, "undo %r: %r" % (sn, r))
        for o2, v in sn["incs"].items(): self.pay[o2] = self.pay.get(o2, 0) - v
        self.onboard[cid] = list(sn["onboard"]); self.loc[cid] = sn["prev_loc"]
        self.dep_from[cid] = sn["prev_loc"]; self.leave[cid] = self.s.hi
        if self.reports and self.reports[-1][:3] == (cid, sn["ev"], sn["oid"]): self.reports.pop()
        return r

    def run(self, max_steps=5000, tick_every=60):
        """drive until nobody has a route; if orders still wait, tick (guard dispatches by promised_by)"""
        steps = 0
        while steps < max_steps:
            steps += 1
            if self.step(): continue
            waiting = [o for o in self.s.all_orders() if o["status"] == "placed"]
            if not waiting: return
            at = max(self.s.hi + tick_every, min(o["promised_by"] for o in waiting) + 1) if False else self.s.hi + tick_every
            r = self.s.tick(at); eq(r.status, 200)
        raise Fail("driver did not finish in %d steps" % max_steps)

    def expect_courier_part(self, o):
        r = o["price"] * 70 // 100        # both restaurants' parts together
        return min(600 + self.pay.get(o["order_id"], 0), o["price"] - r)
