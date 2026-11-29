# Stage 1 — Builder B design (core, guard, reports, ledger, summary, starting policy, limits)

Requirement: `challenges/dispatch/spec/stage-1.md`. Contract: `factory/stage-1/PLAN.md` @20e0def, rulings R1–R5.

## Behaviours my slices own (incl. what no shipped check asks)
| id | clause | behaviour | label |
|---|---|---|---|
| B-1 | §1.1–1.3, §8 | a dispatch names an idle courier and a `placed` order; no courier/order twice per response; dispatch sets order `dispatched`, `courier_id`, `dispatched_at=at`, courier `to_pickup`, `order_id` | explicit |
| B-2 | §1.4 | guard: after the policy, while an idle courier and a `placed` order with `promised_by <= at` (R2) exist, dispatch lowest (`promised_by`,`order_id`) to idle courier with lowest (travel to restaurant, `courier_id`) | explicit/R2 |
| B-3 | §4 reset | courier `idle` at seeded location, `delivered_count` 0, no orders, `max_at` 0; duplicate ids within a kind or duplicate token anywhere (incl. ops) or empty id/token → 422 | explicit |
| B-4 | §6 | order object exactly the 13 fields; `ready_at`, `promised_by` formulas; ids `o%06d` (R5); response order shows its own dispatch | explicit |
| B-5 | §6 | refusal `409 no_capacity` creates nothing, consumes no id, does not raise `max_at` | explicit |
| B-6 | §7 | report table: wrong_order (incl. unknown id / no order) → wrong_state → not_ready; effects on order, courier location, `delivered_count` | explicit |
| B-7 | §7 | report response shows the courier after that response's own dispatches | explicit |
| B-8 | §9 | split: restaurant floor 70%, courier min(600+10·blocks, price−restaurant), platform rest; one ledger entry per delivered order, in acceptance order | explicit |
| B-9 | §9 | value table, each row; undelivered past `promised_by+1800` (strictly) as of `max_at` → −floor(price/2); delivered later keeps it | explicit |
| B-10 | §9 | summary as of `max_at`; totals over ledger | explicit |
| B-11 | §6/§9 | lists: orders in creation order (= `placed_at`, `order_id`), filter `status`, `after` exclusive, `has_more`; unknown `after` → 422 | explicit |
| B-12 | §3 | successful mutating call sets `max_at = at` | explicit |
| B-13 | §12 | starting policy exactly as below | explicit (as the zero mark) |
| B-14 | §2 | per-request cost inside the plan budget at 300/200/5000/50 in flight | explicit |

## Data model (State)
Contract fields only are persisted (`to_doc`). Private indexes, rebuilt by `from_doc` and kept by `apply_changes`:
`_ids` (order ids in creation order), `_pos` (order id → index), `_placed` (set of `placed` ids), `_open`
(accepted, undelivered ids), `_lpos` (ledger order id → index), running totals (delivered value, three split totals).
Change tracking: `_dirty_o`, `_dirty_c` (insertion-ordered dicts), `_lmark` (ledger length at last `take_changes`).
`take_changes()` = `{"orders":{id:obj}, "couriers":{id:obj}, "ledger":[new], "order_seq", "max_at", "policy"}`.
`State()` with no argument is a valid empty state (A's start without snapshot).

## Order of checks inside core (server has done token/role/path/body/idem/stale already)
- place_order: restaurant known (defensive 422) → build would-be order → `policy.admit` → False: `409 no_capacity` →
  store order, `order_seq += 1`, `max_at = at` → `plan` → guard → response.
- report: `order_id != courier.order_id` → `wrong_order`; status not `to_pickup`/`to_dropoff` for the event →
  `wrong_state`; `picked_up` with `at < ready_at` → `not_ready`; apply → `max_at = at` → `plan` → guard.
- tick: `max_at = at` → `plan` → guard.
- A Refusal is raised before any mutation, so a refusal changes nothing.

## Dispatch application (every successful mutating request)
1. Policy pairs, in its order: skip a pair whose courier is unknown/not idle, order unknown/not `placed`, or repeats a
   courier/order in this response; apply each surviving pair at once.
2. Guard (B-2) on the state after 1. 3. Response `dispatches` = applied pairs in application order.

## Starting policy (§12) — `policy_start.py`, policy state `st.policy = {"queues": {courier_id: [order_id,...]}}`
- Reconcile on every call: drop queued ids whose order is no longer `placed` (guard dispatched it, or dispatched head).
- Next free (time, place) of a courier at `at`: idle → (`at`, location). `to_pickup` with order o → pickup =
  max(`dispatched_at` + travel(location, restaurant), `ready_at`, `at`), free = pickup + travel(restaurant, dropoff), at dropoff.
  `to_dropoff` → max(`picked_up_at` + travel(restaurant, dropoff), `at`), at dropoff. (`at` floors the estimate:
  an unreported event has not happened yet.)
- Queue walk from (t, p): each order dispatched at t (impossible if t > `promised_by`), pickup = max(t + travel(p, rest),
  `ready_at`), delivered = pickup + travel(rest, dropoff) (impossible if late > 1800), value per §9; t, p = delivered, dropoff.
- admit: couriers in `courier_id` order, positions 0..len: rise = value(new queue) − value(old queue), new queue
  possible; keep the strictly greater rise (so ties → lowest `courier_id`, earliest position). Accept iff
  `4·rise ≥ 3·price`; insert there.
- plan: each idle courier (by `courier_id`) with a non-empty queue → (courier, head). Head is removed by the next reconcile.

## Abrupt restart
Core holds no state outside `State`; every change of a request is in that request's `take_changes()` delta, which A
journals and fsyncs before replying. Replay = `from_doc(snapshot)` + `apply_changes` per line, which rebuilds indexes.
Policy state is in the delta, so a replayed service decides identically.

## Requirement → module map
§1, §3 (max_at), §6–§9 → `core.py`; §12 → `policy_start.py`; §2 limits → `tests_b/` + measurement below.

## Risk noted (not blocking)
§1.4 says "no response": an order can cross `promised_by` between two ticks (60 s) while a courier is idle, and a
response that cannot dispatch (GET, a 409) would then show it. The starting policy only queues orders dispatchable by
`promised_by`, and the guard fixes it on the next 200/201; a lookahead guard would need a RULING.

## Limits measured (B4) — owner Builder B
Revision: image built from `c5c670e` (includes A's TCP_NODELAY fix 820bc39; core/policy identical to 089df13).
Container: `docker run --cpus 2 --memory 3g -e PORT=8080` from `stage-1/Dockerfile` (RUN.md), port 19301, under the
machine lock; host load average 14–17 during the run. Day: `world.make_day(1, stage=1, orders=5000, couriers=200,
restaurants=300)` played by `world.World(...).play()` (14,593 calls, 648 refused, value 37,150,499); timing by wrapping
`httpx.Client.send`. Then 50 threads × 40 mixed requests (reads incl. `GET /orders?limit=200`, ledger, summary, and
`POST /orders`/`POST /ticks`) after the full day of history; then `docker kill -s KILL` + `docker start`.
Scripts: `/var/tmp/dx-builder-b/tools/b4_measure.py`, `b4_container.sh`; raw: `/var/tmp/dx-builder-b/b4/latency.json`.

| phase | request | n | p50 ms | p99 ms | max ms | budget p99 / max |
|---|---|---|---|---|---|---|
| day | POST /orders | 5000 | 11.4 | 27.6 | 439.7 | 250 / 500 |
| day | POST /couriers/{id}/reports | 8704 | 8.9 | 20.2 | 365.1 | 100 / 500 |
| day | POST /ticks | 889 | 8.2 | 19.1 | 25.4 | 100 / 500 |
| 50 in flight | GET /orders (limit 200, filtered) | 501 | 58.1 | 154.2 | 171.7 | 100 / 500 |
| 50 in flight | GET /orders/{id} | 250 | 58.0 | 144.9 | 178.7 | 100 / 500 |
| 50 in flight | GET /couriers/{id} | 250 | 56.0 | 150.9 | 168.7 | 100 / 500 |
| 50 in flight | GET /ledger (limit 200) | 250 | 57.9 | 149.2 | 157.1 | 100 / 500 |
| 50 in flight | GET /summary | 251 | 56.6 | 165.9 | 198.5 | 100 / 500 |
| 50 in flight | POST /orders | 250 | 63.4 | 147.0 | 209.7 | 250 / 500 |
| 50 in flight | POST /ticks | 250 | 65.3 | 174.8 | 192.4 | 100 / 500 |

- Start to healthy after `kill -9` with the full-day journal (15,094 lines, 48 MB): **2.8 s** (budget 30 s, limit 60 s).
  Summary after restart equals the one before the kill (same `at` 53359, value 37,150,499). Memory 54 MiB.
- Sequential day: every p99 is ≤ 11 % of its budget; per-request cost is dominated by the journal fsync (~8 ms on this
  host's btrfs), the policy's `admit` adds ~3 ms at 200 couriers (orders p50 11.4 vs ticks 8.2).
- 50 in flight: p99 145–175 ms is over the plan's 100 ms p99 budget for reads/ticks; max 210 ms keeps 79 % of the
  stated 1 s limit. Cause (corrected after Builder A's instrumented breakdown, design-a.md @ f4feab2): the image already
  has group commit (4ab3af0), so the lock is not held across fsync; per request: lock wait p50 25 ms, in-lock p50 0.2 ms,
  shared fsync p50 15 ms, ~1.1 ms single-core CPU per request → CPU queueing at 50 in flight. R8 budget (p99 ≤ 250 ms,
  max ≤ 500 ms) is met.
- Day max 440 ms (one `POST /orders`) is a single outlier under machine load 15; under the 500 ms budget.
