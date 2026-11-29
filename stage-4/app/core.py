"""Dispatch core, stage 3 (Builder B): state, capacity, routes, reports, shared-travel pay, guard, reads (incl. as_of),
traffic, shifts, scheduled orders, late reports, delivery estimates (eta).

The server has already checked token, role, path ids, body shape, the repeated key and stale_time.
Every Refusal is raised before any mutation, so a refusal changes nothing.
"""
from . import policy_select

ORDER_STATUSES = ("placed", "dispatched", "picked_up", "delivered")


class Refusal(Exception):
    def __init__(self, status, code, message=""):
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message or code


DEFAULT_TRAFFIC = [{"from": 0, "seconds_per_block": 20}]


def rate_at(traffic, t):
    """seconds_per_block of the last entry whose from <= t."""
    r = traffic[0]["seconds_per_block"]
    for e in traffic:
        if e["from"] <= t:
            r = e["seconds_per_block"]
        else:
            break
    return r


def travel(a, b, t=0, traffic=DEFAULT_TRAFFIC):
    """travel_seconds(a, b, t): the whole trip at the rate in force when it starts."""
    return rate_at(traffic, t) * (abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]))


def on_shift(c, t):
    sh = c.get("shift")
    return sh is None or sh["start"] <= t < sh["end"]


def blocks(a, b):
    return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])


def value_at(order, t):
    """§9 value of an accepted order as the day stood at time t; None when it has none yet."""
    pb = order["promised_by"]
    d = order["delivered_at"]
    if d is not None and d <= t:
        late = d - pb
        if late <= 0:
            return order["price"]
        if late <= 1800:
            return order["price"] * (1800 - late) // 1800
        return -(order["price"] // 2)
    if t > pb + 1800:
        return -(order["price"] // 2)
    return None


def order_value(order, max_at):
    return value_at(order, max_at)


def split(price, pay):
    """Stage 2: courier = min(600 + pay, price − restaurant)."""
    restaurant = price * 70 // 100
    courier = min(600 + pay, price - restaurant)
    return restaurant, courier, price - restaurant - courier


def _loc(p):
    return {"x": p["x"], "y": p["y"]}


def _copy_order(o):
    d = dict(o)
    d["dropoff"] = _loc(o["dropoff"])
    return d


def _public_order(st, o, etas):
    """The order object of a read or response: the stored order plus `eta` (computed, never stored)."""
    d = _copy_order(o)
    d["eta"] = etas.get(o) if o["status"] in ("dispatched", "picked_up") else None
    return d


class _Etas:
    """Per-read cache: eta of each held order, from its courier's route (stage-3 Delivery estimates)."""
    def __init__(self, st):
        self.st = st
        self.done = {}

    def get(self, o):
        cid = o["courier_id"]
        if cid not in self.done:
            self.done[cid] = courier_etas(self.st, self.st.couriers[cid])
        return self.done[cid].get(o["order_id"])


def courier_etas(st, c):
    """{order_id: eta} for the orders on a courier's route, as it stands at the highest accepted at."""
    out = {}
    t = c.get("depart_at")
    p = c.get("depart_from")
    if t is None:
        t = st.max_at
    if p is None:
        p = c["location"]
    for s in c["route"]:
        o = st.orders[s["order_id"]]
        if s["action"] == "pickup":
            loc = st.restaurants[o["restaurant_id"]]["location"]
            arrive = t + travel(p, loc, t, st.traffic)
            arrive = max(arrive, o["ready_at"])
        else:
            loc = o["dropoff"]
            arrive = t + travel(p, loc, t, st.traffic)
        t = max(arrive, st.max_at)
        p = loc
        if s["action"] == "dropoff":
            out[o["order_id"]] = t
    return out


def _copy_stops(route):
    return [{"order_id": s["order_id"], "action": s["action"]} for s in route]


def _record(c):
    """The courier record exactly as the spec shows it (no hidden fields)."""
    sh = c.get("shift")
    return {"courier_id": c["courier_id"], "status": c["status"], "location": _loc(c["location"]),
            "order_id": c["order_id"], "delivered_count": c["delivered_count"], "capacity": c["capacity"],
            "order_ids": list(c["order_ids"]), "route": _copy_stops(c["route"]),
            "shift": None if sh is None else {"start": sh["start"], "end": sh["end"]}}


def _copy_courier(c):
    """Full internal copy: the record plus last_report_at, depart_at, depart_from."""
    d = _record(c)
    d["last_report_at"] = c.get("last_report_at")
    d["depart_at"] = c.get("depart_at")
    df = c.get("depart_from")
    d["depart_from"] = None if df is None else _loc(df)
    return d


def _sync(c):
    r = c["route"]
    if not r:
        c["status"], c["order_id"] = "idle", None
    else:
        c["status"] = "to_pickup" if r[0]["action"] == "pickup" else "to_dropoff"
        c["order_id"] = r[0]["order_id"]


def _rkey(route):
    return tuple((s["order_id"], s["action"]) for s in route)


class State:
    def __init__(self):
        self.restaurants = {}
        self.couriers = {}
        self.tokens = {}
        self.orders = {}
        self.order_seq = 0
        self.ledger = []
        self.max_at = 0
        self.policy = {}
        self.pay = {}
        self.traffic = [dict(e) for e in DEFAULT_TRAFFIC]
        self._reindex()
        self._dirty_o = {}
        self._dirty_c = {}
        self._dirty_p = {}
        self._lmark = 0
        self._before = {}
        self._ppol = {}  # the policy as of the last take_changes (journal deltas carry only what changed)

    # ---- indexes -------------------------------------------------------
    def _reindex(self):
        self._ids = list(self.orders)
        self._pos = {oid: i for i, oid in enumerate(self._ids)}
        self._placed = {oid for oid, o in self.orders.items() if o["status"] == "placed"}
        self._open = {oid for oid, o in self.orders.items() if o["status"] != "delivered"}
        self._lpos = {e["order_id"]: i for i, e in enumerate(self.ledger)}
        self._vdel = 0
        for o in self.orders.values():
            if o["status"] == "delivered":
                self._vdel += value_at(o, o["delivered_at"])
        self._tot = [sum(e["restaurant"] for e in self.ledger),
                     sum(e["courier"] for e in self.ledger),
                     sum(e["platform"] for e in self.ledger)]

    def _index_order(self, oid, old_status):
        o = self.orders[oid]
        if oid not in self._pos:
            self._pos[oid] = len(self._ids)
            self._ids.append(oid)
        st = o["status"]
        if st == "placed":
            self._placed.add(oid)
        else:
            self._placed.discard(oid)
        if st == "delivered":
            self._open.discard(oid)
            if old_status != "delivered":
                self._vdel += value_at(o, o["delivered_at"])
        else:
            self._open.add(oid)

    def _add_ledger(self, entry):
        self._lpos[entry["order_id"]] = len(self.ledger)
        self.ledger.append(entry)
        self._tot[0] += entry["restaurant"]
        self._tot[1] += entry["courier"]
        self._tot[2] += entry["platform"]

    # ---- mutation helpers (core only) ---------------------------------
    def _touch_o(self, oid):
        self._dirty_o[oid] = True

    def _touch_c(self, cid):
        self._dirty_c[cid] = True

    def _remember(self, cid):
        """Record a courier's route before this request first changes it."""
        if cid not in self._before:
            self._before[cid] = _rkey(self.couriers[cid]["route"])
        self._dirty_c[cid] = True

    # ---- snapshot / deltas ---------------------------------------------
    def to_doc(self):
        return {
            "restaurants": {k: {"restaurant_id": v["restaurant_id"], "location": _loc(v["location"]),
                                "prep_seconds": v["prep_seconds"]} for k, v in self.restaurants.items()},
            "couriers": {k: _copy_courier(v) for k, v in self.couriers.items()},
            "tokens": {k: [v[0], v[1]] for k, v in self.tokens.items()},
            "orders": {k: _copy_order(v) for k, v in self.orders.items()},
            "order_seq": self.order_seq,
            "ledger": [dict(e) for e in self.ledger],
            "max_at": self.max_at,
            "policy": _jcopy(self.policy),
            "pay": dict(self.pay),
            "traffic": [dict(e) for e in self.traffic],
        }

    @staticmethod
    def from_doc(doc):
        st = State()
        st.restaurants = {k: {"restaurant_id": v["restaurant_id"], "location": _loc(v["location"]),
                              "prep_seconds": int(v["prep_seconds"])} for k, v in doc["restaurants"].items()}
        st.couriers = {k: _copy_courier(v) for k, v in doc["couriers"].items()}
        st.tokens = {k: (v[0], v[1]) for k, v in doc["tokens"].items()}
        st.orders = {k: _copy_order(v) for k, v in doc["orders"].items()}
        st.order_seq = int(doc["order_seq"])
        st.ledger = [dict(e) for e in doc["ledger"]]
        st.max_at = int(doc["max_at"])
        st.policy = _jcopy(doc.get("policy", {}))
        st.pay = {k: int(v) for k, v in doc.get("pay", {}).items()}
        st.traffic = [dict(e) for e in (doc.get("traffic") or DEFAULT_TRAFFIC)]
        for o in st.orders.values():
            o.setdefault("scheduled_for", None)
        st._reindex()
        st._lmark = len(st.ledger)
        st._ppol = _jcopy(st.policy)
        return st

    def take_changes(self):
        d = {
            "orders": {oid: _copy_order(self.orders[oid]) for oid in self._dirty_o},
            "couriers": {cid: _copy_courier(self.couriers[cid]) for cid in self._dirty_c},
            "pay": {oid: self.pay[oid] for oid in self._dirty_p},
            "ledger": [dict(e) for e in self.ledger[self._lmark:]],
            "order_seq": self.order_seq,
            "max_at": self.max_at,
            "policy_d": self._policy_diff(),
        }
        self._dirty_o = {}
        self._dirty_c = {}
        self._dirty_p = {}
        self._lmark = len(self.ledger)
        return d

    def _policy_diff(self):
        """What changed in st.policy since the last take, two levels deep:
        {"set": {key: value}, "del": [key], "sub": {key: {"set": {subkey: value}, "del": [subkey]}}}."""
        prev, cur = self._ppol, self.policy
        out = {"set": {}, "del": [k for k in prev if k not in cur], "sub": {}}
        for k, v in cur.items():
            if k in prev and prev[k] == v:
                continue
            pv = prev.get(k)
            if isinstance(v, dict) and isinstance(pv, dict):
                sub = {"set": {sk: _jcopy(sv) for sk, sv in v.items() if sk not in pv or pv[sk] != sv},
                       "del": [sk for sk in pv if sk not in v]}
                out["sub"][k] = sub
                for sk in sub["del"]:
                    del pv[sk]
                pv.update(_jcopy(sub["set"]))
            else:
                out["set"][k] = _jcopy(v)
                prev[k] = _jcopy(v)
        for k in out["del"]:
            del prev[k]
        return out

    @staticmethod
    def _apply_policy_diff(pol, d):
        for k in d["del"]:
            pol.pop(k, None)
        for k, v in d["set"].items():
            pol[k] = _jcopy(v)
        for k, sub in d["sub"].items():
            tgt = pol.setdefault(k, {})
            for sk in sub["del"]:
                tgt.pop(sk, None)
            for sk, sv in sub["set"].items():
                tgt[sk] = _jcopy(sv)

    def apply_changes(self, delta):
        self.max_at = int(delta["max_at"])
        self.order_seq = int(delta["order_seq"])
        new = [oid for oid in delta["orders"] if oid not in self.orders]
        for oid, o in delta["orders"].items():
            if oid in self.orders:
                old = self.orders[oid]["status"]
                self.orders[oid] = _copy_order(o)
                self._index_order(oid, old)
        for oid in sorted(new):
            self.orders[oid] = _copy_order(delta["orders"][oid])
            self._index_order(oid, None)
        for cid, c in delta["couriers"].items():
            self.couriers[cid] = _copy_courier(c)
        for oid, v in delta.get("pay", {}).items():
            self.pay[oid] = int(v)
        for e in delta["ledger"]:
            self._add_ledger(dict(e))
        if "policy_d" in delta:
            self._apply_policy_diff(self.policy, delta["policy_d"])
            self._apply_policy_diff(self._ppol, delta["policy_d"])
        else:
            self.policy = _jcopy(delta["policy"])
            self._ppol = _jcopy(self.policy)
        self._lmark = len(self.ledger)
        self._dirty_o = {}
        self._dirty_c = {}
        self._dirty_p = {}


def _jcopy(x):
    if isinstance(x, dict):
        return {k: _jcopy(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_jcopy(v) for v in x]
    return x


# ---- reset -------------------------------------------------------------
def _nonempty(s):
    return isinstance(s, str) and s != ""


def reset(doc):
    st = State()
    tokens = {}

    def tok(t, who):
        if not _nonempty(t) or t in tokens:
            raise Refusal(422, "validation_failed", "tokens must be unique non-empty strings")
        tokens[t] = who

    for r in doc["restaurants"]:
        rid = r["restaurant_id"]
        if not _nonempty(rid) or rid in st.restaurants:
            raise Refusal(422, "validation_failed", "duplicate or empty restaurant_id")
        st.restaurants[rid] = {"restaurant_id": rid, "location": _loc(r["location"]),
                               "prep_seconds": r["prep_seconds"]}
    for c in doc["couriers"]:
        cid = c["courier_id"]
        if not _nonempty(cid) or cid in st.couriers:
            raise Refusal(422, "validation_failed", "duplicate or empty courier_id")
        sh = c.get("shift")
        if sh is not None and (type(sh) is not dict or set(sh) != {"start", "end"}
                               or type(sh["start"]) is not int or type(sh["end"]) is not int
                               or not 0 <= sh["start"] < sh["end"]):
            raise Refusal(422, "validation_failed", "shift must be {start, end} integers with 0 <= start < end")
        cap = c.get("capacity", 1)
        if type(cap) is not int or not 1 <= cap <= 4:
            raise Refusal(422, "validation_failed", "capacity must be an integer from 1 to 4")
        tok(c["token"], ("courier", cid))
        st.couriers[cid] = {"courier_id": cid, "status": "idle", "location": _loc(c["location"]),
                            "order_id": None, "delivered_count": 0, "capacity": cap,
                            "order_ids": [], "route": [],
                            "shift": None if sh is None else {"start": sh["start"], "end": sh["end"]},
                            "last_report_at": None, "depart_at": None, "depart_from": None}
    seen_u = set()
    for u in doc["customers"]:
        uid = u["customer_id"]
        if not _nonempty(uid) or uid in seen_u:
            raise Refusal(422, "validation_failed", "duplicate or empty customer_id")
        seen_u.add(uid)
        tok(u["token"], ("customer", uid))
    tok(doc["ops_token"], ("ops", "ops"))
    st.tokens = tokens
    tr = doc.get("traffic")
    if tr is not None:
        ok = type(tr) is list and len(tr) > 0
        prev = None
        for e in tr if ok else ():
            if (type(e) is not dict or set(e) != {"from", "seconds_per_block"} or type(e["from"]) is not int
                    or type(e["seconds_per_block"]) is not int or not 5 <= e["seconds_per_block"] <= 120
                    or (prev is None and e["from"] != 0) or (prev is not None and e["from"] <= prev)):
                ok = False
                break
            prev = e["from"]
        if not ok:
            raise Refusal(422, "validation_failed", "invalid traffic table")
        st.traffic = [{"from": e["from"], "seconds_per_block": e["seconds_per_block"]} for e in tr]
    st.policy = {}
    st._reindex()
    return st


# ---- dispatch application + guard -------------------------------------
def _dispatch(st, cid, oid, at):
    o = st.orders[oid]
    c = st.couriers[cid]
    st._remember(cid)
    o["status"] = "dispatched"
    o["courier_id"] = cid
    o["dispatched_at"] = at
    st._index_order(oid, "placed")
    c["order_ids"].append(oid)
    c["route"].append({"order_id": oid, "action": "pickup"})
    c["route"].append({"order_id": oid, "action": "dropoff"})
    _sync(c)
    st.pay[oid] = 0
    st._dirty_p[oid] = True
    st._touch_o(oid)


def valid_route(st, c, stops, first=None):
    """A list of stops naming exactly the held orders' remaining stops, pickup before dropoff,
    starting with `first` (an (order_id, action) pair) when given. Returns normalised stops or None."""
    if type(stops) is not list:
        return None
    need = set()
    for oid in c["order_ids"]:
        if st.orders[oid]["status"] == "dispatched":
            need.add((oid, "pickup"))
        need.add((oid, "dropoff"))
    if len(stops) != len(need):
        return None
    seen = set()
    out = []
    for s in stops:
        if type(s) is not dict or set(s) != {"order_id", "action"}:
            return None
        k = (s["order_id"], s["action"])
        if k not in need or k in seen:
            return None
        if k[1] == "dropoff" and (k[0], "pickup") in need and (k[0], "pickup") not in seen:
            return None
        seen.add(k)
        out.append({"order_id": k[0], "action": k[1]})
    if first is not None and out and (out[0]["order_id"], out[0]["action"]) != first:
        return None
    return out


def _plan(st, at, reporter):
    fn = policy_select.get().plan
    # a stage-1 policy (plan(st, at) -> pairs) still runs until the stage-2 one lands
    res = fn(st, at, reporter) if fn.__code__.co_argcount >= 3 else fn(st, at)
    if isinstance(res, tuple) and len(res) == 2:
        pairs, routes = res
    else:
        pairs, routes = res, {}
    return pairs or [], routes or {}


def _eligible(c, req_at, T):
    """R14: a dispatch names a courier on shift at the request's `at` and at the dispatch time T."""
    return on_shift(c, req_at) and on_shift(c, T)


def run_dispatch(st, T, reporter=None, req_at=None):
    """Policy pairs and routes, checked; then the §1.4 guard; departures; returns (dispatches, routes).
    T is the dispatch time (the highest accepted at); req_at is the request's own at (differs for a late report)."""
    req_at = T if req_at is None else req_at
    out = []
    used_o = set()
    pairs, routes = _plan(st, T, reporter)
    for pair in pairs:
        try:
            cid, oid = pair
        except (TypeError, ValueError):
            continue
        c = st.couriers.get(cid) if isinstance(cid, str) else None
        o = st.orders.get(oid) if isinstance(oid, str) else None
        if c is None or o is None or o["status"] != "placed" or oid in used_o:
            continue
        if len(c["order_ids"]) >= c["capacity"] or not _eligible(c, req_at, T):
            continue
        _dispatch(st, cid, oid, T)
        used_o.add(oid)
        out.append({"courier_id": cid, "order_id": oid})
    if isinstance(routes, dict):
        for cid, stops in routes.items():
            c = st.couriers.get(cid) if isinstance(cid, str) else None
            if c is None:
                continue
            # a courier on its way (route before this request non-empty, not the reporter) keeps its next stop
            before = st._before.get(cid, _rkey(c["route"]))
            first = before[0] if (before and cid != reporter) else None
            new = valid_route(st, c, stops, first)
            if new is None or _rkey(new) == _rkey(c["route"]):
                continue
            st._remember(cid)
            c["route"] = new
            _sync(c)
    out.extend(guard(st, T, used_o, req_at))
    changed = []
    for cid in sorted(st._before):
        c = st.couriers[cid]
        r = c["route"]
        # departures (R15): the reporter leaves its stop at T; a courier given a route from idle leaves at T
        if not r:
            c["depart_at"], c["depart_from"] = None, None
        elif cid == reporter or not st._before[cid]:
            c["depart_at"], c["depart_from"] = T, _loc(c["location"])
        if _rkey(r) != st._before[cid]:
            changed.append({"courier_id": cid, "stops": _copy_stops(r)})
    return out, changed


def guard(st, at, used_o=None, req_at=None):
    """§1.4: no on-shift courier holding nothing while a placed order is past promised_by (R2: promised_by <= at)."""
    req_at = at if req_at is None else req_at
    out = []
    used_o = used_o if used_o is not None else set()
    due = sorted((st.orders[oid]["promised_by"], oid) for oid in st._placed
                 if st.orders[oid]["promised_by"] <= at)
    if not due:
        return out
    idle = [cid for cid, c in st.couriers.items() if not c["order_ids"] and _eligible(c, req_at, at)]
    for _, oid in due:
        if not idle:
            break
        if oid in used_o:
            continue
        rloc = st.restaurants[st.orders[oid]["restaurant_id"]]["location"]
        best = min(idle, key=lambda cid: (travel(st.couriers[cid]["location"], rloc, at, st.traffic), cid))
        idle.remove(best)
        _dispatch(st, best, oid, at)
        used_o.add(oid)
        out.append({"courier_id": best, "order_id": oid})
    return out


def _begin(st):
    st._before = {}


# ---- mutating operations -----------------------------------------------
def place_order(st, customer_id, body):
    r = st.restaurants.get(body["restaurant_id"])
    if r is None:
        raise Refusal(422, "validation_failed", "unknown restaurant_id")
    at = body["at"]
    sched = body.get("scheduled_for")
    if sched is not None and (type(sched) is not int or sched < at + r["prep_seconds"]):
        raise Refusal(422, "validation_failed", "scheduled_for must be at least at + prep_seconds")
    dropoff = _loc(body["dropoff"])
    ready_at = sched if sched is not None else at + r["prep_seconds"]
    order = {
        "order_id": f"o{st.order_seq + 1:06d}", "customer_id": customer_id,
        "restaurant_id": r["restaurant_id"], "dropoff": dropoff, "price": body["price"],
        "status": "placed", "placed_at": at, "ready_at": ready_at,
        "promised_by": ready_at + travel(r["location"], dropoff, ready_at, st.traffic) + 900,
        "courier_id": None, "dispatched_at": None, "picked_up_at": None, "delivered_at": None,
        "scheduled_for": sched,
    }
    if not policy_select.get().admit(st, order, at):
        raise Refusal(409, "no_capacity", "the service cannot take this order")
    _begin(st)
    oid = order["order_id"]
    st.order_seq += 1
    st.orders[oid] = order
    st._index_order(oid, None)
    st._touch_o(oid)
    st.max_at = max(st.max_at, at)
    dispatches, routes = run_dispatch(st, st.max_at)
    return 201, {"order": _public_order(st, order, _Etas(st)), "dispatches": dispatches, "routes": routes}


def report_stale(st, courier_id, body):
    """Stage-3 Late reports, at the §4 stale_time step: stale if at < the courier's previous accepted report's at
    (R16: equal is fine), or picked_up with at < the order's dispatched_at. Unknown/not-held orders are left to the
    state step (wrong_order)."""
    c = st.couriers[courier_id]
    at = body["at"]
    last = c.get("last_report_at")
    if last is not None and at < last:
        return True
    if body["event"] == "picked_up":
        o = st.orders.get(body["order_id"])
        if o is not None and o["dispatched_at"] is not None and at < o["dispatched_at"]:
            return True
    return False


def report(st, courier_id, body):
    c = st.couriers[courier_id]
    oid = body["order_id"]
    event = body["event"]
    at = body["at"]
    if oid not in c["order_ids"]:
        raise Refusal(409, "wrong_order", "the courier does not hold this order")
    action = "pickup" if event == "picked_up" else "dropoff"
    r0 = c["route"][0] if c["route"] else None
    if r0 is None or r0["order_id"] != oid or r0["action"] != action:
        raise Refusal(409, "wrong_state", f"{action} of {oid} is not the courier's next stop")
    o = st.orders[oid]
    if event == "picked_up" and at < o["ready_at"]:
        raise Refusal(409, "not_ready", "the order is not ready")
    _begin(st)
    st._remember(courier_id)
    rloc = st.restaurants[o["restaurant_id"]]["location"]
    stop = rloc if action == "pickup" else o["dropoff"]
    # shared travel: the leg from the courier's location to this stop, split among the orders on board
    on_board = [h for h in c["order_ids"] if st.orders[h]["status"] == "picked_up"]
    if on_board:
        share = 10 * blocks(c["location"], stop) // len(on_board)
        if share:
            for h in on_board:
                st.pay[h] = st.pay.get(h, 0) + share
                st._dirty_p[h] = True
    c["location"] = _loc(stop)
    c["last_report_at"] = at
    c["route"].pop(0)
    if event == "picked_up":
        o["status"] = "picked_up"
        o["picked_up_at"] = at
        st._index_order(oid, "dispatched")
    else:
        o["status"] = "delivered"
        o["delivered_at"] = at
        c["order_ids"].remove(oid)
        c["delivered_count"] += 1
        st._index_order(oid, "picked_up")
        rs, cs, ps = split(o["price"], st.pay.get(oid, 0))
        st._add_ledger({"order_id": oid, "courier_id": courier_id, "restaurant_id": o["restaurant_id"],
                        "price": o["price"], "restaurant": rs, "courier": cs, "platform": ps})
    _sync(c)
    st._touch_o(oid)
    st.max_at = max(st.max_at, at)  # a late report does not lower the highest accepted at
    dispatches, routes = run_dispatch(st, st.max_at, courier_id, at)
    return 200, {"courier": _record(c), "dispatches": dispatches, "routes": routes}


def tick(st, body):
    at = body["at"]
    _begin(st)
    st.max_at = max(st.max_at, at)
    dispatches, routes = run_dispatch(st, st.max_at)
    return 200, {"dispatches": dispatches, "routes": routes}


# ---- reads -------------------------------------------------------------
def order_as_of(o, t):
    """The order as the day stood at time t (None if placed later)."""
    if o["placed_at"] > t:
        return None
    d = _copy_order(o)
    for f in ("dispatched_at", "picked_up_at", "delivered_at"):
        if d[f] is not None and d[f] > t:
            d[f] = None
    if d["dispatched_at"] is None:
        d["courier_id"] = None
    d["status"] = ("delivered" if d["delivered_at"] is not None else "picked_up" if d["picked_up_at"] is not None
                   else "dispatched" if d["dispatched_at"] is not None else "placed")
    d["eta"] = None  # no estimate in a read of the past
    return d


def get_order(st, order_id, as_of=None):
    o = st.orders.get(order_id)
    if o is None:
        return None
    if as_of is None:
        return _public_order(st, o, _Etas(st))
    return order_as_of(o, as_of)


def get_courier(st, courier_id):
    c = st.couriers.get(courier_id)
    return _record(c) if c is not None else None


def list_couriers(st):
    return {"couriers": [_record(st.couriers[cid]) for cid in sorted(st.couriers)]}


def list_orders(st, status=None, limit=50, after=None):
    if status is not None and status not in ORDER_STATUSES:
        raise Refusal(422, "validation_failed", "unknown status")
    start = 0
    if after is not None:
        if after not in st._pos:
            raise Refusal(422, "validation_failed", "after is not a known order")
        start = st._pos[after] + 1
    out = []
    has_more = False
    ids = st._ids
    etas = _Etas(st)
    for i in range(start, len(ids)):
        o = st.orders[ids[i]]
        if status is not None and o["status"] != status:
            continue
        if len(out) == limit:
            has_more = True
            break
        out.append(_public_order(st, o, etas))
    return {"orders": out, "has_more": has_more}


def list_ledger(st, limit=50, after=None):
    start = 0
    if after is not None:
        if after not in st._lpos:
            raise Refusal(422, "validation_failed", "after is not an order in the ledger")
        start = st._lpos[after] + 1
    page = st.ledger[start:start + limit]
    return {"entries": [dict(e) for e in page], "has_more": start + limit < len(st.ledger)}


def summary(st, as_of=None):
    if as_of is None or as_of >= st.max_at:
        t = st.max_at if as_of is None else as_of
        value = st._vdel
        for oid in st._open:
            o = st.orders[oid]
            if t > o["promised_by"] + 1800:
                value -= o["price"] // 2
        return {"at": t, "accepted": len(st.orders), "delivered": len(st.ledger), "value": value,
                "restaurant_total": st._tot[0], "courier_total": st._tot[1], "platform_total": st._tot[2]}
    t = as_of
    accepted = 0
    value = 0
    for o in st.orders.values():
        if o["placed_at"] > t:
            break  # creation order = placed_at order
        accepted += 1
        v = value_at(o, t)
        if v is not None:
            value += v
    delivered = 0
    tot = [0, 0, 0]
    for e in st.ledger:
        if st.orders[e["order_id"]]["delivered_at"] > t:
            continue  # late reports: ledger (acceptance) order no longer follows delivered_at
        delivered += 1
        tot[0] += e["restaurant"]
        tot[1] += e["courier"]
        tot[2] += e["platform"]
    return {"at": t, "accepted": accepted, "delivered": delivered, "value": value,
            "restaurant_total": tot[0], "courier_total": tot[1], "platform_total": tot[2]}
