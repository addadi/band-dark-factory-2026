# Stage 2 — Builder B design (capacity, routes, reports, guard, shared-travel pay, as_of reads, limits)

Requirement: stage-2.md + stage-1.md. Contract: `factory/stage-2/PLAN.md` @283600e, R1–R11.

## Behaviours (label)
| id | clause | behaviour | label |
|---|---|---|---|
| B-1 | Capacity | reset `capacity` (default 1); holds = dispatched..delivered; dispatch only while held < capacity | explicit |
| B-2 | Routes | dispatch appends pickup+dropoff; policy route applied only if valid for held orders (exact stops, pickup before dropoff) and, for a courier on its way (non-empty route before the request, not the reporter), same first stop | explicit |
| B-3 | Routes | response `routes`: one item per courier whose route differs from before the request, `courier_id` order (R10) | explicit/R10 |
| B-4 | Reports | wrong_order (not held, unknown) → wrong_state (stop not first of route) → not_ready; stop leaves route | explicit |
| B-5 | courier record | exactly `courier_id,status,location,order_id,delivered_count,capacity,order_ids,route`; status/order_id from route[0] | explicit |
| B-6 | Shared travel | at each accepted report: blocks = |location − stop|, the n on-board orders (picked up, not delivered, before this stop) each get floor(10·blocks/n); location = stop; courier part = min(600+pay, price−restaurant) | explicit |
| B-7 | Reading the past | `get_order(as_of)`: placed after → None (404); later timestamps null, courier_id null if dispatched later, status from fields. `summary(as_of)`: at, accepted, delivered/totals by delivered_at ≤ as_of, value as of as_of | explicit |
| B-8 | §1.4 | guard dispatches overdue placed orders to couriers holding nothing | explicit |
| B-9 | limits | budget at 300/200(capacity 1–4)/5000, sequential and 50 in flight | plan |

## Data model
Courier dict stores all 8 record fields; `status`/`order_id` recomputed (`_sync`) after every route change.
`st.pay: {order_id: int}` for dispatched orders (0 at dispatch). Delta adds `"pay": {oid: int}` (dirty only).
Per request `_before: {courier_id: route tuple}` remembers a courier's route the first time a request changes it;
the response's `routes` = couriers in `_before` whose route differs, sorted.

## Order of checks inside core
- report: courier holds order? → `wrong_order`; first stop == (order, event's action)? → `wrong_state`; picked_up and
  at < ready_at → `not_ready`; then pay the leg, move, pop the stop, apply effect, `max_at`, plan, guard.
- `plan` may return a plain list (stage-1 policy) — read as dispatches with no routes.

## Restart
Unchanged mechanism: every change is in `take_changes()` (couriers whole, orders whole, pay entries, ledger tail).
