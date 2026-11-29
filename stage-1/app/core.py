"""Dispatch core (Builder B): state, domain operations, dispatch application, guard, reads.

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


def travel(a, b):
    return 20 * (abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]))


def order_value(order, max_at):
    """§9 value of an accepted order as of max_at; None when it has none yet."""
    pb = order["promised_by"]
    if order["status"] == "delivered":
        late = order["delivered_at"] - pb
        if late <= 0:
            return order["price"]
        if late <= 1800:
            return order["price"] * (1800 - late) // 1800
        return -(order["price"] // 2)
    if max_at > pb + 1800:
        return -(order["price"] // 2)
    return None


def split(price, restaurant_loc, dropoff):
    blocks = abs(restaurant_loc["x"] - dropoff["x"]) + abs(restaurant_loc["y"] - dropoff["y"])
    restaurant = price * 70 // 100
    courier = min(600 + 10 * blocks, price - restaurant)
    return restaurant, courier, price - restaurant - courier


def _loc(p):
    return {"x": p["x"], "y": p["y"]}


def _copy_order(o):
    d = dict(o)
    d["dropoff"] = _loc(o["dropoff"])
    return d


def _copy_courier(c):
    d = dict(c)
    d["location"] = _loc(c["location"])
    return d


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
        self._reindex()
        self._dirty_o = {}
        self._dirty_c = {}
        self._lmark = 0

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
                self._vdel += order_value(o, self.max_at)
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
                self._vdel += order_value(o, self.max_at)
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
        st._reindex()
        st._lmark = len(st.ledger)
        return st

    def take_changes(self):
        d = {
            "orders": {oid: _copy_order(self.orders[oid]) for oid in self._dirty_o},
            "couriers": {cid: _copy_courier(self.couriers[cid]) for cid in self._dirty_c},
            "ledger": [dict(e) for e in self.ledger[self._lmark:]],
            "order_seq": self.order_seq,
            "max_at": self.max_at,
            "policy": _jcopy(self.policy),
        }
        self._dirty_o = {}
        self._dirty_c = {}
        self._lmark = len(self.ledger)
        return d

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
        for e in delta["ledger"]:
            self._add_ledger(dict(e))
        self.policy = _jcopy(delta["policy"])
        self._lmark = len(self.ledger)
        self._dirty_o = {}
        self._dirty_c = {}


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
        tok(c["token"], ("courier", cid))
        st.couriers[cid] = {"courier_id": cid, "status": "idle", "location": _loc(c["location"]),
                            "order_id": None, "delivered_count": 0}
    seen_u = set()
    for u in doc["customers"]:
        uid = u["customer_id"]
        if not _nonempty(uid) or uid in seen_u:
            raise Refusal(422, "validation_failed", "duplicate or empty customer_id")
        seen_u.add(uid)
        tok(u["token"], ("customer", uid))
    tok(doc["ops_token"], ("ops", "ops"))
    st.tokens = tokens
    st.policy = {}
    st._reindex()
    return st


# ---- dispatch application + guard -------------------------------------
def _dispatch(st, cid, oid, at):
    o = st.orders[oid]
    c = st.couriers[cid]
    o["status"] = "dispatched"
    o["courier_id"] = cid
    o["dispatched_at"] = at
    st._index_order(oid, "placed")
    c["status"] = "to_pickup"
    c["order_id"] = oid
    st._touch_o(oid)
    st._touch_c(cid)


def run_dispatch(st, at):
    """Ask the selected policy for pairs, drop invalid ones, apply, then the §1.4 guard."""
    out = []
    used_c = set()
    used_o = set()
    pairs = policy_select.get().plan(st, at) or []
    for pair in pairs:
        try:
            cid, oid = pair
        except (TypeError, ValueError):
            continue
        c = st.couriers.get(cid)
        o = st.orders.get(oid)
        if c is None or o is None or c["status"] != "idle" or o["status"] != "placed":
            continue
        if cid in used_c or oid in used_o:
            continue
        _dispatch(st, cid, oid, at)
        used_c.add(cid)
        used_o.add(oid)
        out.append({"courier_id": cid, "order_id": oid})
    out.extend(guard(st, at, used_c, used_o))
    return out


def guard(st, at, used_c=None, used_o=None):
    """§1.4: no idle courier while a placed order is past promised_by (R2: promised_by <= at)."""
    out = []
    used_c = used_c if used_c is not None else set()
    used_o = used_o if used_o is not None else set()
    due = sorted((st.orders[oid]["promised_by"], oid) for oid in st._placed
                 if st.orders[oid]["promised_by"] <= at)
    if not due:
        return out
    idle = [cid for cid, c in st.couriers.items() if c["status"] == "idle" and cid not in used_c]
    for _, oid in due:
        if not idle:
            break
        if oid in used_o:
            continue
        rloc = st.restaurants[st.orders[oid]["restaurant_id"]]["location"]
        best = min(idle, key=lambda cid: (travel(st.couriers[cid]["location"], rloc), cid))
        idle.remove(best)
        _dispatch(st, best, oid, at)
        used_c.add(best)
        used_o.add(oid)
        out.append({"courier_id": best, "order_id": oid})
    return out


# ---- mutating operations -----------------------------------------------
def place_order(st, customer_id, body):
    r = st.restaurants.get(body["restaurant_id"])
    if r is None:
        raise Refusal(422, "validation_failed", "unknown restaurant_id")
    at = body["at"]
    dropoff = _loc(body["dropoff"])
    ready_at = at + r["prep_seconds"]
    order = {
        "order_id": f"o{st.order_seq + 1:06d}", "customer_id": customer_id,
        "restaurant_id": r["restaurant_id"], "dropoff": dropoff, "price": body["price"],
        "status": "placed", "placed_at": at, "ready_at": ready_at,
        "promised_by": ready_at + travel(r["location"], dropoff) + 900,
        "courier_id": None, "dispatched_at": None, "picked_up_at": None, "delivered_at": None,
    }
    if not policy_select.get().admit(st, order, at):
        raise Refusal(409, "no_capacity", "the service cannot take this order")
    oid = order["order_id"]
    st.order_seq += 1
    st.orders[oid] = order
    st._index_order(oid, None)
    st._touch_o(oid)
    st.max_at = at
    dispatches = run_dispatch(st, at)
    return 201, {"order": _copy_order(order), "dispatches": dispatches}


def report(st, courier_id, body):
    c = st.couriers[courier_id]
    oid = body["order_id"]
    event = body["event"]
    at = body["at"]
    if c["order_id"] is None or c["order_id"] != oid:
        raise Refusal(409, "wrong_order", "order_id is not this courier's current order")
    o = st.orders[oid]
    need = "to_pickup" if event == "picked_up" else "to_dropoff"
    if c["status"] != need:
        raise Refusal(409, "wrong_state", f"courier must be {need} for {event}")
    if event == "picked_up":
        if at < o["ready_at"]:
            raise Refusal(409, "not_ready", "the order is not ready")
        o["status"] = "picked_up"
        o["picked_up_at"] = at
        c["status"] = "to_dropoff"
        c["location"] = _loc(st.restaurants[o["restaurant_id"]]["location"])
        st._index_order(oid, "dispatched")
    else:
        o["status"] = "delivered"
        o["delivered_at"] = at
        c["status"] = "idle"
        c["order_id"] = None
        c["location"] = _loc(o["dropoff"])
        c["delivered_count"] += 1
        st._index_order(oid, "picked_up")
        rs, cs, ps = split(o["price"], st.restaurants[o["restaurant_id"]]["location"], o["dropoff"])
        st._add_ledger({"order_id": oid, "courier_id": courier_id, "restaurant_id": o["restaurant_id"],
                        "price": o["price"], "restaurant": rs, "courier": cs, "platform": ps})
    st._touch_o(oid)
    st._touch_c(courier_id)
    st.max_at = at
    dispatches = run_dispatch(st, at)
    return 200, {"courier": _copy_courier(st.couriers[courier_id]), "dispatches": dispatches}


def tick(st, body):
    at = body["at"]
    st.max_at = at
    return 200, {"dispatches": run_dispatch(st, at)}


# ---- reads -------------------------------------------------------------
def get_order(st, order_id):
    o = st.orders.get(order_id)
    return _copy_order(o) if o is not None else None


def get_courier(st, courier_id):
    c = st.couriers.get(courier_id)
    return _copy_courier(c) if c is not None else None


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
    for i in range(start, len(ids)):
        o = st.orders[ids[i]]
        if status is not None and o["status"] != status:
            continue
        if len(out) == limit:
            has_more = True
            break
        out.append(_copy_order(o))
    return {"orders": out, "has_more": has_more}


def list_ledger(st, limit=50, after=None):
    start = 0
    if after is not None:
        if after not in st._lpos:
            raise Refusal(422, "validation_failed", "after is not an order in the ledger")
        start = st._lpos[after] + 1
    page = st.ledger[start:start + limit]
    return {"entries": [dict(e) for e in page], "has_more": start + limit < len(st.ledger)}


def summary(st):
    value = st._vdel
    for oid in st._open:
        o = st.orders[oid]
        if st.max_at > o["promised_by"] + 1800:
            value -= o["price"] // 2
    return {"at": st.max_at, "accepted": len(st.orders), "delivered": len(st.ledger), "value": value,
            "restaurant_total": st._tot[0], "courier_total": st._tot[1], "platform_total": st._tot[2]}
