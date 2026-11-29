"""Stage-4 starting policy (Optimizer): the stage-3 plan-of-stops policy with the stage-4 changes:
- a two-restaurant order is tried with its two pickups next to each other, in either order (pickup first, then
  second_pickup first, at each position); it is on board from its first pickup of either kind;
- a cancelled order leaves the plan it was in (plans keep only placed or held orders);
- offline (core's st.last_events): the courier's plan keeps only the orders it still holds; every other order of
  its plan and every order sent back is tried in the other plans as a newly placed order, earliest promised_by
  first, and stays unplanned where a new order would be refused; an offline courier's plan takes no new order;
- undo: the courier's plan starts with the stop taken back (its route) and loses the orders sent back to placed;
  those are tried in every plan the same way;
- an order undispatched past its promised_by is dispatched to an idle courier on shift and not offline: the lowest
  courier_id.
Stage-3 rules kept: rate at departure, depart_at/depart_from, shift start floor and end bound, no dispatch earlier
than ready_at − 1800 (passing over), decision-identical fast insertion.

st.policy = {"plans": {courier_id: [stop, ...]}}; stops {"order_id", "action": pickup|second_pickup|dropoff}.
Accepts {"v1_queues"} and stage-2/3 {"plans", "dep"} on its first call. JSON-only; admit changes it only when it
returns True.
"""

PICK, SPICK, DROP = "pickup", "second_pickup", "dropoff"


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
            for f in ("picked_up_at", "second_picked_up_at"):
                p = st.orders[oid].get(f)
                if p is not None and p > t:
                    t = p
    sh = c.get("shift")
    if sh:
        t = max(t, sh["start"])
    return t, loc


def _init(st, cid, at):
    """Walk state before the first stop: (t, loc, load, total, first, cap, shift_end, two).
    `two`: two-restaurant orders already on board (so their other pickup adds nothing)."""
    c = st.couriers[cid]
    t, loc = start_point(st, cid, at)
    load = 0
    two = ()
    for oid in c.get("order_ids") or ():
        o = st.orders[oid]
        if o["status"] == "picked_up":
            load += 1
        elif o.get("picked_up_at") is not None or o.get("second_picked_up_at") is not None:
            load += 1  # one pickup made: on board
            two += (oid,)
    sh = c.get("shift")
    return (t, loc, load, 0, True, c.get("capacity", 1), sh["end"] if sh else None, two)


def _step(st, state, s, at, extra=None):
    """State after the courier makes stop `s`; None when the plan becomes impossible."""
    t, loc, load, total, first, cap, end, two = state
    oid = s["order_id"]
    o = extra if extra is not None and oid == extra["order_id"] else st.orders[oid]
    act = s["action"]
    if act != DROP:
        if t > o["promised_by"]:
            return None
        if (o is extra or o["status"] == "placed") and t < o["ready_at"] - 1800:
            t = o["ready_at"] - 1800
        if end is not None and t >= end:  # would leave for a pickup at or after the end of its shift
            return None
        if act == PICK:
            rl, ready = st.restaurants[o["restaurant_id"]]["location"], o["ready_at"]
        else:
            rl, ready = st.restaurants[o["second_restaurant_id"]]["location"], o["second_ready_at"]
        t = max(t + _travel(st, loc, rl, t), ready)
        if o.get("second_restaurant_id") is None:
            load += 1
        elif oid not in two:  # on board from its first pickup of either kind
            load += 1
            two = two + (oid,)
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
    return (t, loc, load, total, first, cap, end, two)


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


def _blocks(order):
    """The order's pickup stops as tried together: one pickup, or both pickups next to each other in either order."""
    oid = order["order_id"]
    pk = {"order_id": oid, "action": PICK}
    if order.get("second_restaurant_id") is None:
        return [[pk]]
    sp = {"order_id": oid, "action": SPICK}
    return [[pk, sp], [sp, pk]]


def best_insertion(st, plans, order, at, skip=()):
    """(rise, courier_id, pickup index, pickup block, dropoff index in the new plan) of the best place, or None.
    Same walks as trying every placement from scratch; walk states of shared prefixes are computed once.
    Offline couriers and couriers in `skip` take no new order."""
    oid = order["order_id"]
    dr = {"order_id": oid, "action": DROP}
    blocks = _blocks(order)
    best = None
    for cid in sorted(st.couriers):
        if cid in skip or st.couriers[cid].get("offline"):
            continue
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
            for b in blocks:
                cur = _fold(st, pre[i], b, at, order)  # pre[i] is not None: a prefix of a possible plan
                for j in range(i, n + 1):
                    if cur is None:
                        break  # every later dropoff position walks through this impossible state
                    end = _fold(st, _step(st, cur, dr, at, order), plan[j:], at, order)
                    if end is not None:
                        rise = end[3] - old
                        if best is None or rise > best[0]:  # strict: lowest courier, earliest pickup, earliest dropoff
                            best = (rise, cid, i, b, j + len(b))
                    if j < n:
                        cur = _step(st, cur, plan[j], at, order)
    return best


def _place(plans, best):
    _, cid, i, b, j = best
    p = plans.setdefault(cid, [])
    for k, s in enumerate(b):
        p.insert(i + k, dict(s))
    p.insert(j, {"order_id": b[0]["order_id"], "action": DROP})


def _store(st, plans):
    st.policy["plans"] = plans
    st.policy.pop("v1_queues", None)
    st.policy.pop("dep", None)  # stage-2 departure record: core keeps depart_at now


def admit(st, order, at):
    plans = plans_of(st)
    best = best_insertion(st, plans, order, at)
    if best is None or 4 * best[0] < 3 * order["price"]:
        return False  # st.policy unchanged on a refusal
    _place(plans, best)
    _store(st, plans)
    return True


def _replan(st, plans, at, oids, skip=()):
    """Try each order in the plans as a newly placed order is, earliest promised_by first; unplanned if refused."""
    for oid in sorted(set(oids), key=lambda x: (st.orders[x]["promised_by"], x)):
        o = st.orders.get(oid)
        if o is None or o["status"] != "placed":
            continue
        best = best_insertion(st, plans, o, at, skip)
        if best is not None and 4 * best[0] >= 3 * o["price"]:
            _place(plans, best)


def _events(st, plans, at):
    """Apply core's st.last_events (offline, undo; a cancel needs nothing: plans keep only placed or held orders)."""
    for ev in getattr(st, "last_events", None) or ():
        kind = ev[0]
        if kind == "offline":
            cid, returned = ev[1], list(ev[2] or ())
            held = set(st.couriers[cid].get("order_ids") or ())
            p = plans.get(cid, [])
            moved = [s["order_id"] for s in p if s["order_id"] not in held]
            plans[cid] = [s for s in p if s["order_id"] in held]
            if not plans[cid]:
                del plans[cid]
            _replan(st, plans, at, returned + moved, skip=(cid,))
        elif kind == "undo":
            cid, returned = ev[1], set(ev[3] or ())
            if cid in plans:
                plans[cid] = [s for s in plans[cid] if s["order_id"] not in returned]
                if not plans[cid]:
                    del plans[cid]
            _replan(st, plans, at, returned)


def _on_shift(c, t):
    sh = c.get("shift")
    return not sh or sh["start"] <= t < sh["end"]


def plan(st, at, reporter=None):
    """`at` is the dispatch time T. Each courier with room, on shift at T and not offline is dispatched, in plan order,
    the planned orders whose ready_at is at most 1,800 s away, passing over the others; then an order undispatched
    past its promised_by goes to the idle courier on shift and not offline with the lowest courier_id. A courier's
    route becomes its plan's stops for the orders it then holds."""
    plans = plans_of(st)
    _events(st, plans, at)
    dispatches, routes, held_now = [], {}, {}
    for cid in sorted(st.couriers):
        c = st.couriers[cid]
        held = list(c.get("order_ids") or ())
        held_now[cid] = held
        if cid not in plans:
            continue
        room = c.get("capacity", 1) - len(held)
        if not _on_shift(c, at) or c.get("offline"):
            room = 0
        for s in plans[cid]:
            if room <= 0:
                break
            oid = s["order_id"]
            if s["action"] != DROP and oid not in held and st.orders[oid]["status"] == "placed" \
                    and st.orders[oid]["ready_at"] - 1800 <= at:
                dispatches.append((cid, oid))
                held.append(oid)
                room -= 1
    sent = {oid for _, oid in dispatches}
    late = sorted((o["promised_by"], oid) for oid, o in st.orders.items()
                  if o["status"] == "placed" and oid not in sent and o["promised_by"] <= at)
    if late:
        idle = [cid for cid in sorted(st.couriers) if not held_now[cid] and _on_shift(st.couriers[cid], at)
                and not st.couriers[cid].get("offline")]
        for _, oid in late:
            if not idle:
                break
            cid = idle.pop(0)
            for p in plans.values():  # leaves the plan it was in
                p[:] = [s for s in p if s["order_id"] != oid]
            o = st.orders[oid]
            plans[cid] = plans.get(cid, []) + [dict(s) for s in _blocks(o)[0]] + [{"order_id": oid, "action": DROP}]
            dispatches.append((cid, oid))
            held_now[cid].append(oid)
    for cid in sorted(plans):
        hs = set(held_now[cid])
        route = [dict(s) for s in plans[cid] if s["order_id"] in hs]
        if route != (st.couriers[cid].get("route") or []):
            routes[cid] = route
    _store(st, {cid: p for cid, p in plans.items() if p})
    return dispatches, routes
