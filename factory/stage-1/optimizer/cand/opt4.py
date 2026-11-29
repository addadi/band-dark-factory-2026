"""policy_opt candidate: §12 queues + just-in-time dispatch (hold an idle courier's head until leaving
later would make it arrive after ready_at)."""
import os
HOLD = 120
ACCEPT = float(os.environ.get("OPT_ACCEPT", "0.75"))
import os
LAM = float(os.environ.get("OPT_LAM", "2"))   # agorot per second of courier time the placement costs
COST = os.environ.get("OPT_COST", "travel")
RHO = float(os.environ.get("OPT_RHO", "0"))
BUSY = int(os.environ.get("OPT_BUSY", "0"))
HOLD = int(os.environ.get("OPT_HOLD", str(HOLD)))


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
    if c["status"] == "idle":
        return at, c["location"]
    o = st.orders[c["order_id"]]
    rl = st.restaurants[o["restaurant_id"]]["location"]
    if c["status"] == "to_pickup":
        t = max(o["dispatched_at"] + travel(c["location"], rl), o["ready_at"], at) + travel(rl, o["dropoff"])
    else:
        t = max(o["picked_up_at"] + travel(rl, o["dropoff"]), at)
    return t, o["dropoff"]


def queue_value(st, t, loc, oids, extra=None):
    r = queue_eval(st, t, loc, oids, extra)
    return None if r is None else r[0]


def queue_eval(st, t, loc, oids, extra=None):
    total = 0
    moved = 0
    for oid in oids:
        o = extra if extra is not None and oid == extra["order_id"] else st.orders[oid]
        if t > o["promised_by"]:
            return None
        rl = st.restaurants[o["restaurant_id"]]["location"]
        d1, d2 = travel(loc, rl), travel(rl, o["dropoff"])
        arrive = max(t + d1, o["ready_at"]) + d2
        if arrive - o["promised_by"] > 1800:
            return None
        total += val(o["price"], o["promised_by"], arrive)
        moved += d1 + d2
        t, loc = arrive, o["dropoff"]
    return total, (moved if COST == "travel" else t), t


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
    slack = None  # earliest time any courier finishes its queue, minus at
    for cid in sorted(st.couriers):
        t, loc = free_point(st, st.couriers[cid], at)
        cur = q.get(cid, [])
        b = queue_eval(st, t, loc, cur)
        if b is None:
            continue
        base, bend, bt = b[0], b[1], b[2]
        sl = bt - at
        if slack is None or sl < slack:
            slack = sl
        for pos in range(len(cur) + 1):
            r = queue_eval(st, t, loc, cur[:pos] + [order["order_id"]] + cur[pos:], order)
            if r is None:
                continue
            rise = r[0] - base
            if rise < ACCEPT * order["price"]:
                continue
            score = rise - LAM * (r[1] - bend)
            if best is None or score > best[0]:
                best = (score, cid, pos, r[2] - bt)
    if best is None:
        return False
    if slack > BUSY and order["price"] < RHO * best[3]:
        return False
    q.setdefault(best[1], []).insert(best[2], order["order_id"])
    return True


def plan(st, at):
    q = _clean(st)
    out = []
    for cid in sorted(q):
        c = st.couriers[cid]
        if c["status"] != "idle":
            continue
        o = st.orders[q[cid][0]]
        rl = st.restaurants[o["restaurant_id"]]["location"]
        if at + travel(c["location"], rl) + HOLD > o["ready_at"] or at + HOLD > o["promised_by"] - 1800:
            out.append((cid, q[cid].pop(0)))
            if not q[cid]:
                del q[cid]
    return out
