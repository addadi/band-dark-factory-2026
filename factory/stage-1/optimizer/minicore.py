"""Lab-only stand-in for app/core.py (plan contract), used until Builder B's core lands.
Implements the stage-1 semantics needed to play a day in-process: orders, reports, ticks, guard, value."""
import importlib


class Refusal(Exception):
    def __init__(self, status, code, message=""):
        super().__init__(code)
        self.status, self.code, self.message = status, code, message


def travel(a, b):
    return 20 * (abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]))


class State:
    def __init__(self):
        self.restaurants, self.couriers, self.tokens, self.orders = {}, {}, {}, {}
        self.order_seq, self.ledger, self.max_at, self.policy = 0, [], 0, {}


def reset(doc):
    st = State()
    for r in doc["restaurants"]:
        st.restaurants[r["restaurant_id"]] = dict(r)
    for c in doc["couriers"]:
        st.couriers[c["courier_id"]] = {"courier_id": c["courier_id"], "status": "idle",
                                        "location": dict(c["location"]), "order_id": None, "delivered_count": 0}
        st.tokens[c["token"]] = ("courier", c["courier_id"])
    for u in doc["customers"]:
        st.tokens[u["token"]] = ("customer", u["customer_id"])
    st.tokens[doc["ops_token"]] = ("ops", "ops")
    return st


POLICY_MODULE = None  # set by the lab


def _policy():
    return POLICY_MODULE


def _dispatch(st, at, pairs):
    out, used_c, used_o = [], set(), set()
    for cid, oid in pairs:
        c, o = st.couriers.get(cid), st.orders.get(oid)
        if c is None or o is None or c["status"] != "idle" or o["status"] != "placed" or cid in used_c or oid in used_o:
            continue
        used_c.add(cid); used_o.add(oid); out.append((cid, oid))
    idle = [c for c in st.couriers.values() if c["status"] == "idle" and c["courier_id"] not in used_c]
    late = sorted((o["promised_by"], o["order_id"]) for o in st.orders.values()
                  if o["status"] == "placed" and o["promised_by"] <= at and o["order_id"] not in used_o)
    for _, oid in late:
        if not idle:
            break
        loc = st.restaurants[st.orders[oid]["restaurant_id"]]["location"]
        best = min(idle, key=lambda c: (travel(c["location"], loc), c["courier_id"]))
        idle.remove(best); used_c.add(best["courier_id"]); used_o.add(oid); out.append((best["courier_id"], oid))
        st.policy.setdefault("_guard", 0)
        st.policy["_guard"] += 1
    for cid, oid in out:
        o, c = st.orders[oid], st.couriers[cid]
        o["status"], o["courier_id"], o["dispatched_at"] = "dispatched", cid, at
        c["status"], c["order_id"] = "to_pickup", oid
    return [{"courier_id": c, "order_id": o} for c, o in out]


def place_order(st, customer_id, body):
    at = body["at"]
    r = st.restaurants.get(body["restaurant_id"])
    if r is None:
        raise Refusal(422, "validation_failed")
    ready = at + r["prep_seconds"]
    oid = "o%06d" % (st.order_seq + 1)
    order = {"order_id": oid, "customer_id": customer_id, "restaurant_id": r["restaurant_id"],
             "dropoff": dict(body["dropoff"]), "price": body["price"], "status": "placed",
             "placed_at": at, "ready_at": ready, "promised_by": ready + travel(r["location"], body["dropoff"]) + 900,
             "courier_id": None, "dispatched_at": None, "picked_up_at": None, "delivered_at": None}
    if not _policy().admit(st, order, at):
        raise Refusal(409, "no_capacity")
    st.order_seq += 1
    st.orders[oid] = order
    st.max_at = at
    d = _dispatch(st, at, _policy().plan(st, at))
    return 201, {"order": dict(order), "dispatches": d}


def report(st, cid, body):
    at, c = body["at"], st.couriers[cid]
    o = st.orders.get(body["order_id"])
    if c["order_id"] is None or c["order_id"] != body["order_id"]:
        raise Refusal(409, "wrong_order")
    if body["event"] == "picked_up":
        if c["status"] != "to_pickup":
            raise Refusal(409, "wrong_state")
        if at < o["ready_at"]:
            raise Refusal(409, "not_ready")
        o["status"], o["picked_up_at"] = "picked_up", at
        c["status"], c["location"] = "to_dropoff", dict(st.restaurants[o["restaurant_id"]]["location"])
    else:
        if c["status"] != "to_dropoff":
            raise Refusal(409, "wrong_state")
        o["status"], o["delivered_at"] = "delivered", at
        c["status"], c["location"], c["order_id"] = "idle", dict(o["dropoff"]), None
        c["delivered_count"] += 1
        r = st.restaurants[o["restaurant_id"]]
        p = o["price"]; rest = p * 70 // 100
        blocks = abs(r["location"]["x"] - o["dropoff"]["x"]) + abs(r["location"]["y"] - o["dropoff"]["y"])
        cour = min(600 + 10 * blocks, p - rest)
        st.ledger.append({"order_id": o["order_id"], "courier_id": cid, "restaurant_id": r["restaurant_id"],
                          "price": p, "restaurant": rest, "courier": cour, "platform": p - rest - cour})
    st.max_at = at
    d = _dispatch(st, at, _policy().plan(st, at))
    return 200, {"courier": dict(c), "dispatches": d}


def tick(st, body):
    st.max_at = body["at"]
    return 200, {"dispatches": _dispatch(st, body["at"], _policy().plan(st, body["at"]))}


def value_of(o, at):
    p = o["price"]
    if o["status"] == "delivered":
        late = o["delivered_at"] - o["promised_by"]
        if late <= 0:
            return p
        if late <= 1800:
            return p * (1800 - late) // 1800
        return -(p // 2)
    if at > o["promised_by"] + 1800:
        return -(p // 2)
    return 0


def summary(st):
    acc = len(st.orders)
    return {"at": st.max_at, "accepted": acc, "delivered": len(st.ledger),
            "value": sum(value_of(o, st.max_at) for o in st.orders.values()),
            "restaurant_total": sum(e["restaurant"] for e in st.ledger),
            "courier_total": sum(e["courier"] for e in st.ledger),
            "platform_total": sum(e["platform"] for e in st.ledger)}


def get_order(st, oid):
    o = st.orders.get(oid)
    return dict(o) if o else None


def get_courier(st, cid):
    c = st.couriers.get(cid)
    return dict(c) if c else None


def list_orders(st, status=None, limit=50, after=None):
    os_ = sorted(st.orders.values(), key=lambda o: (o["placed_at"], o["order_id"]))
    if status:
        os_ = [o for o in os_ if o["status"] == status]
    if after is not None:
        if after not in st.orders:
            raise Refusal(422, "validation_failed")
        k = (st.orders[after]["placed_at"], after)
        os_ = [o for o in os_ if (o["placed_at"], o["order_id"]) > k]
    return {"orders": [dict(o) for o in os_[:limit]], "has_more": len(os_) > limit}


def list_ledger(st, limit=50, after=None):
    es = st.ledger
    if after is not None:
        idx = [i for i, e in enumerate(es) if e["order_id"] == after]
        if not idx:
            raise Refusal(422, "validation_failed")
        es = es[idx[0] + 1:]
    return {"entries": [dict(e) for e in es[:limit]], "has_more": len(es) > limit}
