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

## Limits measured (B3) — owner Builder B
Image: RUN.md Dockerfile from a worktree of `582c381` (selector `POLICY="start"`, O1 policy d10eeb2), `docker run --cpus 2
--memory 3g`, under the machine lock, load average 5–8. Day: `world.make_day(1, stage=2, orders=5000, couriers=200,
restaurants=300)` played by `world.World(..., stage=2).play()` — 15,550 calls, 169 refused, value 41,647,935; then 50
threads × 40 mixed requests after the full day; then `docker kill -s KILL` + `docker start`.
Scripts: `/var/tmp/dx-builder-b/tools/b3s2_measure.py`, `b3s2_container.sh`; raw `/var/tmp/dx-builder-b/b3s2/latency.json`.

| phase | request | n | p50 ms | p99 ms | max ms | budget p99 / max |
|---|---|---|---|---|---|---|
| day | POST /orders | 5000 | 18.9 | 36.4 | 327.5 | 250 / 500 |
| day | POST /couriers/{id}/reports | 9662 | 7.1 | 13.1 | 99.2 | 250 / 500 |
| day | POST /ticks | 888 | 6.0 | 11.8 | 30.7 | 250 / 500 |
| 50 in flight | GET /orders (limit 200, filtered) | 501 | 73.3 | 124.5 | 184.7 | 250 / 500 |
| 50 in flight | GET /orders/{id} | 250 | 69.7 | 122.9 | 126.9 | 250 / 500 |
| 50 in flight | GET /couriers/{id} | 250 | 69.6 | 116.4 | 119.4 | 250 / 500 |
| 50 in flight | GET /ledger (limit 200) | 250 | 71.2 | 125.8 | 162.0 | 250 / 500 |
| 50 in flight | GET /summary | 251 | 68.0 | 114.5 | 120.4 | 250 / 500 |
| 50 in flight | POST /orders | 250 | 72.8 | 132.5 | 170.7 | 250 / 500 |
| 50 in flight | POST /ticks | 250 | 75.3 | 150.5 | 165.0 | 250 / 500 |

- Restart after `kill -9` with the full-day journal (16,051 lines, 22 MB): **1.2 s** to healthy; summary equal before/after.
- `as_of` reads (in-process, 5,000 orders, 2,500 delivered): `summary(as_of)` ≤ 1.4 ms, `get_order(as_of)` < 0.01 ms.
- Policy cost (host, in-process wrapper `timed_server.py`): admit p99 42 ms, max 72 ms; plan p99 5 ms, max 73 ms.
- Defect found and fixed on the way (582c381): at 31b4b19 every journal line carried the whole policy (27 KB):
  journal 432 MB, restart 23.9 s, 50-in-flight p99 291–363 ms, max 534 ms. Now a two-level policy diff.
- Host runs showed single outliers (POST /orders 840 ms once) caused by host fsync stalls (219 ms server-side), not
  by policy cost; the container run's slowest request is 327.5 ms.
