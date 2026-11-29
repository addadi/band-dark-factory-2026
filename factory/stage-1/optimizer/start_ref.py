"""Lab reference of the §12 starting policy (Optimizer's own reading; Builder B's policy_start.py is the real zero mark)."""


def travel(a, b):
    return 20 * (abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]))


def val(price, promised, arrive):
    late = arrive - promised
    if late <= 0:
        return price
    if late <= 1800:
        return price * (1800 - late) // 1800
    return -(price // 2)


def free_point(st, c, at):
    """(time, location) at which courier c will next be free."""
    if c["status"] == "idle":
        return at, c["location"]
    o = st.orders[c["order_id"]]
    rl = st.restaurants[o["restaurant_id"]]["location"]
    if c["status"] == "to_pickup":
        t = max(o["dispatched_at"] + travel(c["location"], rl), o["ready_at"]) + travel(rl, o["dropoff"])
    else:
        t = o["picked_up_at"] + travel(rl, o["dropoff"])
    return max(t, at), o["dropoff"]


def queue_value(st, t, loc, oids, extra=None):
    """Value of carrying oids in turn from (t, loc); None if impossible. extra: would-be order not in st.orders."""
    total = 0
    for oid in oids:
        o = extra if extra is not None and oid == extra["order_id"] else st.orders[oid]
        if t > o["promised_by"]:
            return None
        rl = st.restaurants[o["restaurant_id"]]["location"]
        arrive = max(t + travel(loc, rl), o["ready_at"]) + travel(rl, o["dropoff"])
        if arrive - o["promised_by"] > 1800:
            return None
        total += val(o["price"], o["promised_by"], arrive)
        t, loc = arrive, o["dropoff"]
    return total


def _clean(st):
    q = st.policy.setdefault("queues", {})
    for cid in list(q):
        q[cid] = [oid for oid in q[cid] if oid in st.orders and st.orders[oid]["status"] == "placed"]
        if not q[cid]:
            del q[cid]
    return q


def admit(st, order, at):
    q = _clean(st)
    best = None
    for cid in sorted(st.couriers):
        c = st.couriers[cid]
        t, loc = free_point(st, c, at)
        cur = q.get(cid, [])
        base = queue_value(st, t, loc, cur)
        if base is None:
            base = 0  # an already-impossible queue: compare against nothing (lab reading)
        for pos in range(len(cur) + 1):
            nq = cur[:pos] + [order["order_id"]] + cur[pos:]
            v = queue_value(st, t, loc, nq, order)
            if v is None:
                continue
            gain = v - base
            if best is None or gain > best[0]:
                best = (gain, cid, pos)
    if best is None or best[0] * 4 < 3 * order["price"]:
        return False
    _, cid, pos = best
    q.setdefault(cid, []).insert(pos, order["order_id"])
    return True


def plan(st, at):
    q = _clean(st)
    out = []
    for cid in sorted(q):
        if st.couriers[cid]["status"] == "idle":
            out.append((cid, q[cid].pop(0)))
            if not q[cid]:
                del q[cid]
    return out
