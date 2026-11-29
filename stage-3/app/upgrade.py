"""Upgrades: a stage-1 export's state document -> the stage-2 State.to_doc shape.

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
