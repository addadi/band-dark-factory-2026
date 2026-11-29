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
