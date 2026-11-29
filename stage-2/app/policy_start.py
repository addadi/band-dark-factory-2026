"""§12 starting policy (Builder B): one queue of orders per courier.

st.policy = {"queues": {courier_id: [order_id, ...]}} (only non-empty queues are kept).
"""


def _travel(a, b):
    return 20 * (abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]))


def _value(price, late):
    if late <= 0:
        return price
    return price * (1800 - late) // 1800


def _queues(st):
    q = st.policy.get("queues")
    if q is None:
        q = st.policy["queues"] = {}
    return q


def reconcile(st):
    """Drop queued orders that are no longer `placed` (dispatched by a policy pair or the guard)."""
    q = _queues(st)
    for cid in list(q):
        keep = [oid for oid in q[cid] if oid in st.orders and st.orders[oid]["status"] == "placed"]
        if keep:
            if len(keep) != len(q[cid]):
                q[cid] = keep
        else:
            del q[cid]


def next_free(st, c, at):
    """When and where the courier will next be free, as seen at `at`."""
    if c["status"] == "idle":
        return at, c["location"]
    o = st.orders[c["order_id"]]
    rloc = st.restaurants[o["restaurant_id"]]["location"]
    if c["status"] == "to_pickup":
        pick = max(o["dispatched_at"] + _travel(c["location"], rloc), o["ready_at"], at)
        return pick + _travel(rloc, o["dropoff"]), o["dropoff"]
    return max(o["picked_up_at"] + _travel(rloc, o["dropoff"]), at), o["dropoff"]


def _leg(st, o):
    rloc = st.restaurants[o["restaurant_id"]]["location"]
    return rloc, _travel(rloc, o["dropoff"])


def walk(st, t, p, orders):
    """Value of carrying `orders` in turn from (t, p); None when the queue is impossible."""
    total = 0
    for o in orders:
        if t > o["promised_by"]:
            return None
        rloc, leg = _leg(st, o)
        t = max(t + _travel(p, rloc), o["ready_at"]) + leg
        late = t - o["promised_by"]
        if late > 1800:
            return None
        total += _value(o["price"], late)
        p = o["dropoff"]
    return total


def best_insertion(st, order, at):
    """(rise, courier_id, position) of the best possible insertion, or None."""
    q = _queues(st)
    best = None
    for cid in sorted(st.couriers):
        c = st.couriers[cid]
        t0, p0 = next_free(st, c, at)
        queued = [st.orders[oid] for oid in q.get(cid, ()) if st.orders[oid]["status"] == "placed"]
        old = walk(st, t0, p0, queued)
        if old is None:  # inserting only delays the queue: still impossible
            continue
        for pos in range(len(queued) + 1):
            new = walk(st, t0, p0, queued[:pos] + [order] + queued[pos:])
            if new is None:
                continue
            rise = new - old
            if best is None or rise > best[0]:
                best = (rise, cid, pos)
    return best


def admit(st, order, at):
    best = best_insertion(st, order, at)  # reads queues without changing them
    if best is None or 4 * best[0] < 3 * order["price"]:
        return False  # contract: st.policy unchanged on a refusal
    reconcile(st)  # positions below count placed orders only, as best_insertion did
    _, cid, pos = best
    _queues(st).setdefault(cid, []).insert(pos, order["order_id"])
    return True


def plan(st, at):
    reconcile(st)
    q = _queues(st)
    return [(cid, q[cid][0]) for cid in sorted(q) if st.couriers[cid]["status"] == "idle"]
