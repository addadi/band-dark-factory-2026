"""Upgrades: earlier exports' state documents -> the stage-3 State.to_doc shape (v1 -> v2 -> v3).

v1 -> v2 (stage 1 -> stage 2):

Stage 1 had one order per courier and no routes. Derived here (PLAN.md 'Export', R12):
- every courier: capacity 1; order_ids = [its order] or []; route = [pickup, dropoff] for a dispatched order,
  [dropoff] for a picked-up one, [] when idle (status/order_id follow route[0], as stage 1 showed them);
- pay 0 for every held order (the leg to the drop-off is paid at the delivered report, as stage 1 would have);
- policy: the stage-1 queues are handed to the stage-2 policy as {"v1_queues": queues} for it to adopt.
Orders, ledger, tokens, restaurants, order_seq and max_at are unchanged. Raises on any malformed input.
"""


def _stop(oid, action):
    return {"order_id": oid, "action": action}


def v1_to_v2(state: dict) -> dict:
    if type(state) is not dict:
        raise ValueError("state must be an object")
    orders = state["orders"]
    couriers = {}
    pay = {}
    for cid, c in state["couriers"].items():
        oid = c["order_id"]
        if oid is None:
            route, held = [], []
        else:
            o = orders[oid]
            if o["status"] == "dispatched":
                route = [_stop(oid, "pickup"), _stop(oid, "dropoff")]
            elif o["status"] == "picked_up":
                route = [_stop(oid, "dropoff")]
            else:
                raise ValueError(f"courier {cid} holds order {oid} in status {o['status']}")
            held = [oid]
            pay[oid] = 0
        couriers[cid] = {
            "courier_id": c["courier_id"], "status": c["status"],
            "location": {"x": c["location"]["x"], "y": c["location"]["y"]},
            "order_id": oid, "delivered_count": c["delivered_count"],
            "capacity": 1, "order_ids": held, "route": route,
        }
    out = dict(state)
    out["couriers"] = couriers
    out["pay"] = pay
    queues = (state.get("policy") or {}).get("queues") or {}
    out["policy"] = {"v1_queues": queues} if queues else {}
    return out


DEFAULT_TRAFFIC = [{"from": 0, "seconds_per_block": 20}]


def v2_to_v3(state: dict) -> dict:
    """Stage 2 -> stage 3 (PLAN.md 'Export'; spec 'Upgrades': no order scheduled, no courier with a shift, a block
    takes 20 seconds all day):
    - traffic: the default table; every order: scheduled_for None; every courier: shift None;
    - last_report_at: the latest picked_up_at/delivered_at among orders carried by that courier (None if none);
    - a courier with a route set out for its first stop at max(last_report_at, earliest dispatched_at of the orders
      it holds), from its location (its last report's stop, or its seeded place) -- R15; idle: None.
    Stored responses are untouched (replayed exactly). Raises on malformed input."""
    if type(state) is not dict:
        raise ValueError("state must be an object")
    orders = {}
    last = {}
    for oid, o in state["orders"].items():
        o = dict(o)
        o["scheduled_for"] = None
        orders[oid] = o
        cid = o["courier_id"]
        for f in ("picked_up_at", "delivered_at"):
            t = o[f]
            if cid is not None and t is not None and (last.get(cid) is None or t > last[cid]):
                last[cid] = t
    couriers = {}
    for cid, c in state["couriers"].items():
        c = dict(c)
        c["shift"] = None
        c["last_report_at"] = last.get(cid)
        if c["route"]:
            first = min(orders[h]["dispatched_at"] for h in c["order_ids"])
            lr = c["last_report_at"]
            c["depart_at"] = first if lr is None else max(lr, first)
            c["depart_from"] = {"x": c["location"]["x"], "y": c["location"]["y"]}
        else:
            c["depart_at"] = None
            c["depart_from"] = None
        couriers[cid] = c
    out = dict(state)
    out["orders"] = orders
    out["couriers"] = couriers
    out["traffic"] = [dict(e) for e in DEFAULT_TRAFFIC]
    return out


def _blocks(a, b):
    return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])


def v3_to_v4(state: dict) -> dict:
    """Stage 3 -> stage 4 (PLAN.md 'Upgrades'; spec 'Upgrades': no order cancelled or from two restaurants, no
    courier offline):
    - orders: cancelled_at, second_restaurant_id, second_ready_at, second_picked_up_at = None;
    - ledger entries: second_restaurant_id None, second_restaurant 0;
    - history: per order, from its timestamps: placed, dispatched (courier), picked_up, delivered;
    - couriers: offline False; last_report = the record of the courier's latest stop report among the orders it
      carried (R18 for where it was before), so an undo after the upgrade puts back what that report changed."""
    if type(state) is not dict:
        raise ValueError("state must be an object")
    rests = state["restaurants"]
    orders = {}
    history = {}
    for oid, o in state["orders"].items():
        o = dict(o)
        for f in ("cancelled_at", "second_restaurant_id", "second_ready_at", "second_picked_up_at"):
            o[f] = None
        orders[oid] = o
        cid = o["courier_id"]
        h = [[o["placed_at"], "placed", None]]
        if o["dispatched_at"] is not None:
            h.append([o["dispatched_at"], "dispatched", cid])
        if o["picked_up_at"] is not None:
            h.append([o["picked_up_at"], "picked_up", cid])
        if o["delivered_at"] is not None:
            h.append([o["delivered_at"], "delivered", cid])
        history[oid] = h
    ledger = []
    for e in state["ledger"]:
        e = dict(e)
        e.setdefault("second_restaurant_id", None)
        e.setdefault("second_restaurant", 0)
        ledger.append(e)
    by_order = {e["order_id"]: e for e in ledger}

    couriers = {}
    for cid, c in state["couriers"].items():
        c = dict(c)
        c["offline"] = False
        c["last_report"] = _last_report(cid, c, orders, rests, by_order)
        couriers[cid] = c
    out = dict(state)
    out["orders"] = orders
    out["ledger"] = ledger
    out["couriers"] = couriers
    out["history"] = history
    return out


def _stop_loc(o, event, rests):
    return rests[o["restaurant_id"]]["location"] if event == "picked_up" else o["dropoff"]


def _last_report(cid, c, orders, rests, by_order):
    reports = []  # (at, rank, order_id, event): a delivery after a pickup at the same at
    for oid, o in orders.items():
        if o["courier_id"] != cid:
            continue
        if o["picked_up_at"] is not None:
            reports.append((o["picked_up_at"], 0, oid, "picked_up"))
        if o["delivered_at"] is not None:
            reports.append((o["delivered_at"], 1, oid, "delivered"))
    if not reports:
        return None
    reports.sort()
    at, _, oid, event = reports[-1]
    o = orders[oid]
    stop = _stop_loc(o, event, rests)
    if len(reports) > 1:  # R18: where the courier was = the stop of its previous report
        p_at, _, p_oid, p_event = reports[-2]
        prev_loc = _stop_loc(orders[p_oid], p_event, rests)
        prev_at = p_at
    else:  # no earlier report: the undone stop itself (a leg of 0 blocks)
        prev_loc, prev_at = stop, None
    # orders on board when the courier left for this stop: those on board now, minus the one this pickup took on,
    # plus the one this delivery dropped
    held = list(c["order_ids"])
    on_board = [h for h in held if orders[h]["status"] == "picked_up" and not (event == "picked_up" and h == oid)]
    if event == "delivered":
        on_board.append(oid)
    pay = {}
    if on_board:
        share = 10 * _blocks(prev_loc, stop) // len(on_board)
        pay = {h: share for h in on_board}
    index = None
    ledger = None
    if event == "delivered":
        d = o["dispatched_at"]
        index = sum(1 for h in held if (orders[h]["dispatched_at"], h) < (d, oid))
        ledger = dict(by_order[oid]) if oid in by_order else None
    since = [h for h in held if orders[h]["dispatched_at"] is not None and orders[h]["dispatched_at"] >= at
             and h != oid]
    return {"event": event, "order_id": oid, "at": at,
            "prev_location": {"x": prev_loc["x"], "y": prev_loc["y"]}, "prev_last_report_at": prev_at,
            "pay": pay, "index": index, "ledger": ledger, "dispatched_since": since}
