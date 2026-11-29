"""Stage-3 starting policy (Optimizer): the stage-2 plan-of-stops policy with the three stage-3 changes:
- travel in a plan uses the rate in force when the courier would leave; a courier leaves for its next stop when and
  where it set out for it (core's depart_at/depart_from: T after a late report), never before the plan's floor;
- a plan starts no earlier than the courier's shift does, and is impossible if the courier would leave for a pickup
  at or after the end of its shift;
- an order is not dispatched earlier than 1,800 s before its ready_at: a courier with room (and on shift at T) is
  dispatched the planned orders within that time, in plan order, passing over the others.
Insertion evaluates the same plans as trying every pair of positions from scratch (stage-2 O3, decision-identical),
computing the walk state of each shared plan prefix once.

st.policy = {"plans": {courier_id: [stop, ...]}}
- A plan holds the courier's route stops and the pickup and dropoff of every order planned for it and not yet
  dispatched, in the order the courier would make them. Stops have the route shape {"order_id", "action"}.
- {"v1_queues": {courier_id: [order_id, ...]}} (left by the stage-1 upgrade) is adopted on the first call: each
  still-placed order is appended to that courier's plan as pickup, dropoff, in the listed order.
JSON-only; admit changes it only when it returns True.
"""

PICK, DROP = "pickup", "dropoff"


def _rate(st, t):
    """seconds_per_block of the last traffic entry whose `from` is at most t (20 without traffic)."""
    r = 20
    for e in getattr(st, "traffic", None) or ():
        if e["from"] <= t:
            r = e["seconds_per_block"]
        else:
            break
    return r


def _travel(st, a, b, t):
    """Trip from a to b leaving at t: the whole trip takes the rate in force when it starts."""
    return _rate(st, t) * (abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]))


def _value(price, late):
    if late <= 0:
        return price
    return price * (1800 - late) // 1800


def plans_of(st):
    """Reconciled copy of every courier's plan (st.policy untouched): the stops its route still needs, in route
    order, and the stops of planned orders that are still `placed`."""
    src = st.policy.get("plans") or {}
    v1 = st.policy.get("v1_queues") or {}
    out = {}
    for cid, c in st.couriers.items():
        route = c.get("route") or []
        need = {(s["order_id"], s["action"]) for s in route}
        held = set(c.get("order_ids") or ())
        plan = []
        for s in src.get(cid, ()):
            oid = s["order_id"]
            if (oid, s["action"]) in need:
                plan.append(dict(s))
            elif oid not in held and oid in st.orders and st.orders[oid]["status"] == "placed":
                plan.append(dict(s))
        if [s for s in plan if (s["order_id"], s["action"]) in need] != route:
            # route changed outside the plan (guard dispatch, import): route first, then planned stops in plan order
            plan = [dict(s) for s in route] + [s for s in plan if (s["order_id"], s["action"]) not in need]
        for oid in v1.get(cid, ()):
            if oid in st.orders and st.orders[oid]["status"] == "placed" and oid not in held:
                plan += [{"order_id": oid, "action": PICK}, {"order_id": oid, "action": DROP}]
        if plan:
            out[cid] = plan
    return out


def start_point(st, cid, at):
    """(time the courier leaves for its next stop, where from). Idle: now, where it stands. Never before its shift."""
    c = st.couriers[cid]
    if not c.get("route"):
        t, loc = at, c["location"]
    elif c.get("depart_at") is not None:
        t, loc = c["depart_at"], c.get("depart_from") or c["location"]
    else:  # no departure recorded (not expected after core B1): last event of the held orders
        t, loc = 0, c["location"]
        held = c.get("order_ids") or ()
        if held:
            t = st.orders[held[0]]["dispatched_at"] or 0
        for oid in held:
            p = st.orders[oid]["picked_up_at"]
            if p is not None and p > t:
                t = p
    sh = c.get("shift")
    if sh:
        t = max(t, sh["start"])
    return t, loc


def _init(st, cid, at):
    """Walk state before the first stop: (t, loc, load, total, first, cap, shift_end)."""
    c = st.couriers[cid]
    t, loc = start_point(st, cid, at)
    load = len(c.get("order_ids") or ())  # held orders take room until their dropoff
    sh = c.get("shift")
    return (t, loc, load, 0, True, c.get("capacity", 1), sh["end"] if sh else None)


def _step(st, state, s, at, extra=None):
    """State after the courier makes stop `s`; None when the plan becomes impossible."""
    t, loc, load, total, first, cap, end = state
    oid = s["order_id"]
    o = extra if extra is not None and oid == extra["order_id"] else st.orders[oid]
    if s["action"] == PICK:
        if t > o["promised_by"]:
            return None
        if (o is extra or o["status"] == "placed") and t < o["ready_at"] - 1800:
            t = o["ready_at"] - 1800  # a planned order cannot be dispatched earlier: the courier leaves then
        if end is not None and t >= end:  # would leave for a pickup at or after the end of its shift
            return None
        rl = st.restaurants[o["restaurant_id"]]["location"]
        t = max(t + _travel(st, loc, rl, t), o["ready_at"])
        if o is extra or o["status"] == "placed":  # a planned order needs room from its dispatch
            load += 1
            if load > cap:
                return None
        loc = rl
    else:
        t = t + _travel(st, loc, o["dropoff"], t)
        late = t - o["promised_by"]
        if late > 1800:
            return None
        total += _value(o["price"], late)
        load -= 1
        loc = o["dropoff"]
    if first:
        t = max(t, at)  # the next stop is not reported yet: it happens at `at` or later
        first = False
    return (t, loc, load, total, first, cap, end)


def _fold(st, state, stops, at, extra=None):
    for s in stops:
        if state is None:
            return None
        state = _step(st, state, s, at, extra)
    return state


def walk(st, cid, stops, at, extra=None):
    """Value of the courier making `stops` in turn; None when the plan is impossible."""
    state = _fold(st, _init(st, cid, at), stops, at, extra)
    return None if state is None else state[3]


def best_insertion(st, plans, order, at):
    """(rise, courier_id, pickup index, dropoff index in the new plan) of the best place, or None.
    Same walks as trying every pair of positions from scratch; walk states of shared prefixes are computed once."""
    oid = order["order_id"]
    pk, dr = {"order_id": oid, "action": PICK}, {"order_id": oid, "action": DROP}
    best = None
    for cid in sorted(st.couriers):
        plan = plans.get(cid, [])
        n = len(plan)
        pre = [_init(st, cid, at)]  # pre[k] = state after plan[:k]
        for k in range(n):
            pre.append(None if pre[k] is None else _step(st, pre[k], plan[k], at))
        if pre[n] is None:  # inserting cannot make an impossible plan possible
            continue
        old = pre[n][3]
        lo = 1 if st.couriers[cid].get("route") else 0  # a courier on its way keeps its next stop
        for i in range(lo, n + 1):
            cur = _step(st, pre[i], pk, at, order)  # pre[i] is not None: a prefix of a possible plan
            for j in range(i, n + 1):
                if cur is None:
                    break  # every later dropoff position walks through this impossible state
                end = _fold(st, _step(st, cur, dr, at, order), plan[j:], at, order)
                if end is not None:
                    rise = end[3] - old
                    if best is None or rise > best[0]:  # strict: lowest courier, earliest pickup, earliest dropoff
                        best = (rise, cid, i, j + 1)
                if j < n:
                    cur = _step(st, cur, plan[j], at, order)
    return best


def _store(st, plans):
    st.policy["plans"] = plans
    st.policy.pop("v1_queues", None)
    st.policy.pop("dep", None)  # stage-2 departure record: core keeps depart_at now


def admit(st, order, at):
    plans = plans_of(st)
    best = best_insertion(st, plans, order, at)
    if best is None or 4 * best[0] < 3 * order["price"]:
        return False  # st.policy unchanged on a refusal
    _, cid, i, j = best
    p = plans.setdefault(cid, [])
    oid = order["order_id"]
    p.insert(i, {"order_id": oid, "action": PICK})
    p.insert(j, {"order_id": oid, "action": DROP})
    _store(st, plans)
    return True


def plan(st, at, reporter=None):
    """`at` is the dispatch time T. Each courier with room and on shift at T is dispatched, in plan order, the planned
    orders whose ready_at is at most 1,800 s away, passing over the others; its route becomes the plan's stops for
    the orders it then holds."""
    plans = plans_of(st)
    dispatches, routes = [], {}
    for cid in sorted(plans):
        c = st.couriers[cid]
        held = list(c.get("order_ids") or ())
        room = c.get("capacity", 1) - len(held)
        sh = c.get("shift")
        if sh and not (sh["start"] <= at < sh["end"]):
            room = 0
        for s in plans[cid]:
            if room <= 0:
                break
            oid = s["order_id"]
            if s["action"] == PICK and oid not in held and st.orders[oid]["status"] == "placed" \
                    and st.orders[oid]["ready_at"] - 1800 <= at:
                dispatches.append((cid, oid))
                held.append(oid)
                room -= 1
        hs = set(held)
        route = [dict(s) for s in plans[cid] if s["order_id"] in hs]
        if route != (c.get("route") or []):
            routes[cid] = route
    _store(st, plans)
    return dispatches, routes
