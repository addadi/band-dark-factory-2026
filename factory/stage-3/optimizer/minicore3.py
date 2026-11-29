"""Lab-only stand-in for stage-3 app/core.py (plan contract), until Builder B's B1/B2 land."""


class Refusal(Exception):
    def __init__(self, status, code, message=""):
        super().__init__(code)
        self.status, self.code, self.message = status, code, message


def rate(st, t):
    r = 20
    for e in st.traffic:
        if e["from"] <= t:
            r = e["seconds_per_block"]
    return r


def travel(a, b, st=None, t=0):
    return (rate(st, t) if st is not None else 20) * (abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]))


def on_shift(c, t):
    sh = c.get("shift")
    return sh is None or sh["start"] <= t < sh["end"]


class _Sel:
    POLICY = None
    def get(self):
        return self.POLICY


policy_select = _Sel()


class State:
    def __init__(self):
        self.restaurants, self.couriers, self.tokens, self.orders = {}, {}, {}, {}
        self.order_seq, self.ledger, self.max_at, self.policy, self.pay = 0, [], 0, {}, {}
        self.traffic = [{"from": 0, "seconds_per_block": 20}]


def reset(doc):
    st = State()
    for r in doc["restaurants"]:
        st.restaurants[r["restaurant_id"]] = dict(r)
    for c in doc["couriers"]:
        st.couriers[c["courier_id"]] = {"courier_id": c["courier_id"], "status": "idle", "location": dict(c["location"]),
                                        "order_id": None, "delivered_count": 0, "capacity": c.get("capacity", 1),
                                        "order_ids": [], "route": [], "shift": c.get("shift"),
                                        "last_report_at": None, "depart_at": None, "depart_from": None}
        st.tokens[c["token"]] = ("courier", c["courier_id"])
    for u in doc["customers"]:
        st.tokens[u["token"]] = ("customer", u["customer_id"])
    st.tokens[doc["ops_token"]] = ("ops", "ops")
    if doc.get("traffic"):
        st.traffic = [dict(e) for e in doc["traffic"]]
    return st


def _derive(c):
    r = c["route"]
    c["status"] = "idle" if not r else ("to_pickup" if r[0]["action"] == "pickup" else "to_dropoff")
    c["order_id"] = r[0]["order_id"] if r else None


def _valid(st, c, route, reporter):
    held = c["order_ids"]
    need = []
    for oid in held:
        if st.orders[oid]["status"] == "dispatched":
            need.append((oid, "pickup"))
        need.append((oid, "dropoff"))
    got = [(s["order_id"], s["action"]) for s in route]
    if sorted(got) != sorted(need) or len(set(got)) != len(got):
        return False
    pos = {k: i for i, k in enumerate(got)}
    for oid in held:
        if (oid, "pickup") in pos and pos[(oid, "pickup")] > pos[(oid, "dropoff")]:
            return False
    if c["courier_id"] != reporter and c["route"] and (not route or route[0] != c["route"][0]):
        return False
    return True


def _run(st, at, reporter=None, req_at=None):
    req_at = at if req_at is None else req_at
    before = {cid: [dict(s) for s in c["route"]] for cid, c in st.couriers.items()}
    pairs, routes = policy_select.get().plan(st, at, reporter)
    out, used = [], set()
    for cid, oid in pairs:
        c, o = st.couriers.get(cid), st.orders.get(oid)
        if c is None or o is None or len(c["order_ids"]) >= c["capacity"] or o["status"] != "placed" or oid in used \
                or not on_shift(c, at) or not on_shift(c, req_at):
            continue
        used.add(oid)
        _apply(st, cid, oid, at)
        out.append({"courier_id": cid, "order_id": oid})
    for cid, r in (routes or {}).items():
        c = st.couriers.get(cid)
        if c is not None and _valid(st, c, r, reporter):
            c["route"] = [dict(s) for s in r]
            _derive(c)
    late = sorted((o["promised_by"], o["order_id"]) for o in st.orders.values()
                  if o["status"] == "placed" and o["promised_by"] <= at)
    for _, oid in late:
        idle = [c for c in st.couriers.values() if not c["order_ids"] and on_shift(c, at) and on_shift(c, req_at)]
        if not idle:
            break
        loc = st.restaurants[st.orders[oid]["restaurant_id"]]["location"]
        best = min(idle, key=lambda c: (travel(c["location"], loc, st, at), c["courier_id"]))
        _apply(st, best["courier_id"], oid, at)
        out.append({"courier_id": best["courier_id"], "order_id": oid})
        st.policy["_guard"] = st.policy.get("_guard", 0) + 1
    for cid, c in st.couriers.items():
        r = c["route"]
        if r and (cid == reporter or not before[cid] or before[cid][0] != r[0]):
            c["depart_at"], c["depart_from"] = at, dict(c["location"])
    rts = [{"courier_id": cid, "stops": [dict(s) for s in st.couriers[cid]["route"]]}
           for cid in sorted(st.couriers) if st.couriers[cid]["route"] != before[cid]]
    return out, rts


def _apply(st, cid, oid, at):
    o, c = st.orders[oid], st.couriers[cid]
    o["status"], o["courier_id"], o["dispatched_at"] = "dispatched", cid, at
    c["order_ids"].append(oid)
    c["route"] += [{"order_id": oid, "action": "pickup"}, {"order_id": oid, "action": "dropoff"}]
    _derive(c)


def place_order(st, customer_id, body):
    at = body["at"]
    r = st.restaurants[body["restaurant_id"]]
    ready = body.get("scheduled_for") or at + r["prep_seconds"]
    oid = "o%06d" % (st.order_seq + 1)
    order = {"order_id": oid, "customer_id": customer_id, "restaurant_id": r["restaurant_id"],
             "dropoff": dict(body["dropoff"]), "price": body["price"], "status": "placed",
             "placed_at": at, "ready_at": ready, "promised_by": ready + travel(r["location"], body["dropoff"], st, ready) + 900,
             "scheduled_for": body.get("scheduled_for"), "courier_id": None, "dispatched_at": None, "picked_up_at": None, "delivered_at": None}
    if not policy_select.get().admit(st, order, at):
        raise Refusal(409, "no_capacity")
    st.order_seq += 1
    st.orders[oid] = order
    st.pay[oid] = 0
    st.max_at = at
    d, rts = _run(st, at)
    return 201, {"order": get_order(st, oid), "dispatches": d, "routes": rts}


def report(st, cid, body):
    at, c = body["at"], st.couriers[cid]
    oid = body["order_id"]
    if oid not in c["order_ids"]:
        raise Refusal(409, "wrong_order")
    act = "pickup" if body["event"] == "picked_up" else "dropoff"
    if not c["route"] or c["route"][0] != {"order_id": oid, "action": act}:
        raise Refusal(409, "wrong_state")
    o = st.orders[oid]
    if act == "pickup" and at < o["ready_at"]:
        raise Refusal(409, "not_ready")
    stop = st.restaurants[o["restaurant_id"]]["location"] if act == "pickup" else o["dropoff"]
    blocks = (abs(stop["x"] - c["location"]["x"]) + abs(stop["y"] - c["location"]["y"]))
    onboard = [x for x in c["order_ids"] if st.orders[x]["status"] == "picked_up"]
    for x in onboard:
        st.pay[x] += 10 * blocks // len(onboard)
    c["location"] = dict(stop)
    c["last_report_at"] = at
    c["route"].pop(0)
    if act == "pickup":
        o["status"], o["picked_up_at"] = "picked_up", at
    else:
        o["status"], o["delivered_at"] = "delivered", at
        c["order_ids"].remove(oid)
        c["delivered_count"] += 1
        p = o["price"]; rest = p * 70 // 100
        cour = min(600 + st.pay[oid], p - rest)
        st.ledger.append({"order_id": oid, "courier_id": cid, "restaurant_id": o["restaurant_id"],
                          "price": p, "restaurant": rest, "courier": cour, "platform": p - rest - cour})
    _derive(c)
    st.max_at = max(st.max_at, at)
    d, rts = _run(st, st.max_at, cid, at)
    return 200, {"courier": get_courier(st, cid), "dispatches": d, "routes": rts}


def report_stale(st, cid, body):
    c = st.couriers[cid]
    if c["last_report_at"] is not None and body["at"] < c["last_report_at"]:
        return True
    o = st.orders.get(body["order_id"])
    if body["event"] == "picked_up" and o is not None and o["dispatched_at"] is not None and body["at"] < o["dispatched_at"]:
        return True
    return False


def tick(st, body):
    st.max_at = body["at"]
    d, rts = _run(st, body["at"])
    return 200, {"dispatches": d, "routes": rts}


def value_of(o, at):
    p = o["price"]
    if o["delivered_at"] is not None and o["delivered_at"] <= at:
        late = o["delivered_at"] - o["promised_by"]
        if late <= 0:
            return p
        if late <= 1800:
            return p * (1800 - late) // 1800
        return -(p // 2)
    if at > o["promised_by"] + 1800:
        return -(p // 2)
    return 0


def summary(st, as_of=None):
    at = st.max_at if as_of is None else as_of
    os_ = [o for o in st.orders.values() if o["placed_at"] <= at]
    led = [e for e in st.ledger if st.orders[e["order_id"]]["delivered_at"] <= at]
    return {"at": at, "accepted": len(os_), "delivered": len(led),
            "value": sum(value_of(o, at) for o in os_),
            "restaurant_total": sum(e["restaurant"] for e in led), "courier_total": sum(e["courier"] for e in led),
            "platform_total": sum(e["platform"] for e in led)}


def _eta(st, o):
    if o["status"] not in ("dispatched", "picked_up"):
        return None
    c = st.couriers[o["courier_id"]]
    t, loc = c["depart_at"], c["depart_from"]
    for s in c["route"]:
        x = st.orders[s["order_id"]]
        stop = st.restaurants[x["restaurant_id"]]["location"] if s["action"] == "pickup" else x["dropoff"]
        t = t + travel(loc, stop, st, t)
        if s["action"] == "pickup":
            t = max(t, x["ready_at"])
        t = max(t, st.max_at)
        loc = stop
        if s["order_id"] == o["order_id"] and s["action"] == "dropoff":
            return t
    return None


def get_order(st, oid, as_of=None):
    o = st.orders.get(oid)
    if o is None or (as_of is not None and o["placed_at"] > as_of):
        return None
    o = dict(o)
    o["eta"] = None if as_of is not None else _eta(st, o)
    if as_of is not None:
        for f in ("dispatched_at", "picked_up_at", "delivered_at"):
            if o[f] is not None and o[f] > as_of:
                o[f] = None
        if o["dispatched_at"] is None:
            o["courier_id"] = None
        o["status"] = "delivered" if o["delivered_at"] is not None else "picked_up" if o["picked_up_at"] is not None \
            else "dispatched" if o["dispatched_at"] is not None else "placed"
    return o


def get_courier(st, cid):
    c = st.couriers.get(cid)
    if c is None:
        return None
    c = dict(c); c["route"] = [dict(s) for s in c["route"]]; c["order_ids"] = list(c["order_ids"])
    for k in ("last_report_at", "depart_at", "depart_from"):
        c.pop(k, None)
    return c


def list_couriers(st):
    return {"couriers": [get_courier(st, cid) for cid in sorted(st.couriers)]}


def list_orders(st, status=None, limit=50, after=None):
    os_ = sorted(st.orders.values(), key=lambda o: (o["placed_at"], o["order_id"]))
    if status:
        os_ = [o for o in os_ if o["status"] == status]
    if after is not None:
        k = (st.orders[after]["placed_at"], after)
        os_ = [o for o in os_ if (o["placed_at"], o["order_id"]) > k]
    return {"orders": [dict(o, eta=_eta(st, o)) for o in os_[:limit]], "has_more": len(os_) > limit}


def list_ledger(st, limit=50, after=None):
    es = st.ledger
    if after is not None:
        i = [k for k, e in enumerate(es) if e["order_id"] == after][0]
        es = es[i + 1:]
    return {"entries": [dict(e) for e in es[:limit]], "has_more": len(es) > limit}
