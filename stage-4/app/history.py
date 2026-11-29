"""Reading the past (stage 2) over stage 4's event history (Builder A, slice A2).

st.history: {order_id: [[at, kind, courier_id|None], ...]} in the order things happened (core appends; an undo
deletes the undone stop event and appends `returned`). Kinds: placed, dispatched, returned, picked_up,
second_picked_up, delivered, cancelled. A read as of `t` replays the events with at <= t, in list order (R19), so an
order sent back by an offline or an undo reads as dispatched between its dispatch and the return, and an undone stop
was never made.
"""

_TIMES = ("dispatched_at", "picked_up_at", "second_picked_up_at", "delivered_at", "cancelled_at")


def _replay(order, events, t):
    """{field: value} of the order as it stood at t, or None if it was not placed by then."""
    if order["placed_at"] > t:
        return None
    f = {k: None for k in _TIMES}
    f["courier_id"] = None
    for at, kind, cid in events:
        if at > t:
            continue
        if kind == "dispatched":
            f["dispatched_at"], f["courier_id"] = at, cid
        elif kind == "returned":
            f["dispatched_at"], f["courier_id"] = None, None
            f["picked_up_at"] = f["second_picked_up_at"] = None  # (returned orders had nothing picked up)
        elif kind == "picked_up":
            f["picked_up_at"] = at
        elif kind == "second_picked_up":
            f["second_picked_up_at"] = at
        elif kind == "delivered":
            f["delivered_at"] = at
        elif kind == "cancelled":
            f["cancelled_at"] = at
    two = order.get("second_restaurant_id") is not None
    if f["cancelled_at"] is not None:
        status = "cancelled"
    elif f["delivered_at"] is not None:
        status = "delivered"
    elif f["picked_up_at"] is not None and (not two or f["second_picked_up_at"] is not None):
        status = "picked_up"
    elif f["dispatched_at"] is not None:
        status = "dispatched"
    else:
        status = "placed"
    f["status"] = status
    return f


def order_as_of(st, order_id, as_of):
    """The order object as the day stood at `as_of` (eta null), or None if unknown or placed later."""
    o = st.orders.get(order_id)
    if o is None:
        return None
    f = _replay(o, st.history.get(order_id, ()), as_of)
    if f is None:
        return None
    d = dict(o)
    d["dropoff"] = {"x": o["dropoff"]["x"], "y": o["dropoff"]["y"]}
    d.update(f)
    d["eta"] = None
    return d


def _value(order, f, t):
    """§9 value as of t (stage 4: a cancelled order is worth 0); None while it has none."""
    if f["status"] == "cancelled":
        return 0
    pb = order["promised_by"]
    if f["status"] == "delivered":
        late = f["delivered_at"] - pb
        if late <= 0:
            return order["price"]
        if late <= 1800:
            return order["price"] * (1800 - late) // 1800
        return -(order["price"] // 2)
    if t > pb + 1800:
        return -(order["price"] // 2)
    return None


def summary_as_of(st, as_of):
    """GET /summary as the day stood at `as_of`: accepted/delivered/cancelled by then, value per replayed state,
    totals over current ledger entries whose delivery happened by then."""
    accepted = delivered = cancelled = 0
    value = 0
    delivered_by = set()
    for oid, o in st.orders.items():
        f = _replay(o, st.history.get(oid, ()), as_of)
        if f is None:
            continue
        accepted += 1
        if f["status"] == "delivered":
            delivered += 1
            delivered_by.add(oid)
        elif f["status"] == "cancelled":
            cancelled += 1
        v = _value(o, f, as_of)
        if v is not None:
            value += v
    rest = cour = plat = 0
    for e in st.ledger:
        if e["order_id"] in delivered_by:
            rest += e["restaurant"] + e.get("second_restaurant", 0)
            cour += e["courier"]
            plat += e["platform"]
    return {"at": as_of, "accepted": accepted, "delivered": delivered, "cancelled": cancelled, "value": value,
            "restaurant_total": rest, "courier_total": cour, "platform_total": plat}
