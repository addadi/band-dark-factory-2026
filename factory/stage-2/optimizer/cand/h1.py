"""Stage-2 starting policy (Optimizer): the §12 policy with a courier's queue replaced by a plan of stops.

st.policy = {"plans": {courier_id: [stop, ...]}, "dep": {courier_id: at}}
- A plan holds the courier's route stops and the pickup and dropoff of every order planned for it and not yet
  dispatched, in the order the courier would make them. Stops have the route shape {"order_id", "action"}.
- "dep" is the `at` of the courier's last own report: when it left for its next stop.
- {"v1_queues": {courier_id: [order_id, ...]}} (left by the stage-1 upgrade) is adopted on the first call: each
  still-placed order is appended to that courier's plan as pickup, dropoff, in the listed order.
JSON-only; admit changes it only when it returns True.
"""

PICK, DROP = "pickup", "dropoff"
EXEC = [True]  # set by walk: the plan never needs a dispatch while the courier holds `capacity` orders


def _travel(a, b):
    return 20 * (abs(a["x"] - b["x"]) + abs(a["y"] - b["y"]))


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
    """(time the courier leaves for its next stop, where it is). Idle: now, where it stands."""
    c = st.couriers[cid]
    if not c.get("route"):
        return at, c["location"]
    t = (st.policy.get("dep") or {}).get(cid, 0)
    held = c.get("order_ids") or ()
    if held:
        t = max(t, st.orders[held[0]]["dispatched_at"] or 0)  # left when a response gave it a route while idle
    for oid in held:
        p = st.orders[oid]["picked_up_at"]
        if p is not None and p > t:
            t = p  # a pickup report is a departure
    return t, c["location"]


def walk(st, cid, stops, at, extra=None):
    """Value of the courier making `stops` in turn; None when the plan is impossible."""
    c = st.couriers[cid]
    t, loc = start_point(st, cid, at)
    cap = c.get("capacity", 1)
    load = 0
    for oid in c.get("order_ids") or ():
        if st.orders[oid]["status"] == "picked_up":
            load += 1
    room = len(c.get("order_ids") or ())  # held orders take room until their dropoff (dispatch needs room)
    EXEC[0] = True
    total = 0
    first = True
    for s in stops:
        oid = s["order_id"]
        o = extra if extra is not None and oid == extra["order_id"] else st.orders[oid]
        if s["action"] == PICK:
            if t > o["promised_by"]:
                return None
            rl = st.restaurants[o["restaurant_id"]]["location"]
            t = max(t + _travel(loc, rl), o["ready_at"])
            load += 1
            if load > cap:
                return None
            if o is extra or o["status"] == "placed":
                room += 1
                if room > cap:
                    EXEC[0] = False
            loc = rl
        else:
            t = t + _travel(loc, o["dropoff"])
            late = t - o["promised_by"]
            if late > 1800:
                return None
            total += _value(o["price"], late)
            load -= 1
            room -= 1
            loc = o["dropoff"]
        if first:
            t = max(t, at)  # the next stop is not reported yet: it happens at `at` or later
            first = False
    return total


def best_insertion(st, plans, order, at):
    """(rise, courier_id, pickup index, dropoff index in the new plan) of the best place, or None."""
    oid = order["order_id"]
    pk, dr = {"order_id": oid, "action": PICK}, {"order_id": oid, "action": DROP}
    best = None
    bexec = None
    for cid in sorted(st.couriers):
        plan = plans.get(cid, [])
        old = walk(st, cid, plan, at)
        if old is None:  # inserting cannot make an impossible plan possible
            continue
        lo = 1 if st.couriers[cid].get("route") else 0  # a courier on its way keeps its next stop
        n = len(plan)
        for i in range(lo, n + 1):
            head = plan[:i] + [pk]
            for j in range(i, n + 1):
                new = walk(st, cid, head + plan[i:j] + [dr] + plan[j:], at, order)
                if new is None:
                    continue
                rise = new - old
                if best is None or rise > best[0]:  # strict: lowest courier, earliest pickup, earliest dropoff
                    best = (rise, cid, i, j + 1)
                if EXEC[0] and (bexec is None or rise > bexec[0]):
                    bexec = (rise, cid, i, j + 1)
    return best, bexec


def _store(st, plans):
    st.policy["plans"] = plans
    st.policy.pop("v1_queues", None)


def admit(st, order, at):
    plans = plans_of(st)
    best, bexec = best_insertion(st, plans, order, at)
    if best is None or 4 * best[0] < 3 * order["price"]:
        return False  # st.policy unchanged on a refusal (same admission as the starting policy)
    if bexec is not None and 4 * bexec[0] >= 3 * order["price"]:
        best = bexec  # an executable place that still meets the starting policy's bar
    _, cid, i, j = best
    p = plans.setdefault(cid, [])
    oid = order["order_id"]
    p.insert(i, {"order_id": oid, "action": PICK})
    p.insert(j, {"order_id": oid, "action": DROP})
    _store(st, plans)
    return True


def plan(st, at, reporter=None):
    """Each courier with room is dispatched the planned orders whose pickups come first in its plan; its route
    becomes the plan's stops for the orders it then holds."""
    plans = plans_of(st)
    if reporter is not None:
        st.policy.setdefault("dep", {})[reporter] = at
    dispatches, routes = [], {}
    for cid in sorted(plans):
        c = st.couriers[cid]
        held = list(c.get("order_ids") or ())
        room = c.get("capacity", 1) - len(held)
        for s in plans[cid]:
            if room <= 0:
                break
            oid = s["order_id"]
            if s["action"] == PICK and oid not in held and st.orders[oid]["status"] == "placed":
                dispatches.append((cid, oid))
                held.append(oid)
                room -= 1
        hs = set(held)
        route = [dict(s) for s in plans[cid] if s["order_id"] in hs]
        if route != (c.get("route") or []):
            routes[cid] = route
    _store(st, plans)
    return dispatches, routes
