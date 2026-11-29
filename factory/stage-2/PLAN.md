# Stage 2 plan — routes, reading the past, the console

Opened 2026-11-29T14:12+02:00 by `@addadi/dx-lead`. Mode: **PARALLEL**.
Requirement: `/home/guy/src/tlv-buildathon-2026/challenges/dispatch/spec/stage-2.md` plus `stage-1.md`, which it extends. Both are pasted in the TASK.
`stage-2/` is an exact copy of the accepted `stage-1/` at 5c2b1d3265c9b1f81c399a2fab3b468592eedf9d. Stage-1 rulings R1–R9 still apply; stage-2 rulings are numbered from R10.

## Working rules (binding on every seat, Lead included; from factory/stage-2/RETRO.md)
1. **No silent work over 10 minutes.** Every seat commits something, or posts a progress note with evidence, at least every 10 minutes.
   The Optimizer's RESULT is time-boxed to **14:55**. A candidate not proven by then carries over to stage 3, and the stage freezes on `POLICY="start"`.
2. **No product change after a slice PASS** unless it answers a finding that names a requirement clause. Review nits go to `factory/FOLLOWUPS.md`.
   Every READY goes to the Tester, with the Lead copied.
3. **Tests first, per slice.** The Tester commits each slice's tests in slice order (B1, A1, O1, B2, A2, A3) before that slice's READY.
   Budgets in this plan are the Lead's own: a miss that stays inside a stated spec limit is ruled at once, never chased.

## Contract (changes against stage 1; everything not named stays as in factory/stage-1/PLAN.md)

### State (core.py, Builder B)
- `couriers[cid]` gains `"capacity"` (1–4, default 1), `"order_ids"` (held orders in dispatch order), `"route"` (list of stops `{"order_id","action"}`).
  `status`/`order_id` are derived from `route[0]` per the spec; `delivered_count` and `location` are unchanged.
  A courier **holds** an order from its dispatch until it is delivered.
- `st.pay: dict[order_id, int]` is the shared-travel pay accumulated so far. It is separate from the order object, which keeps exactly the §6 shape.
- At every successful report: leg `blocks` = |courier.location − stop location|, where a pickup stop is at the restaurant and a dropoff at the drop-off.
  The `n` orders on board (picked up and not yet delivered, before this report's stop) each get `floor(10*blocks/n)`.
  `courier.location` becomes the stop location. On delivery: `courier = min(600 + pay, price − restaurant)`.
- `to_doc`/`from_doc`/`take_changes`/`apply_changes` carry the new fields.

### Decision boundary (policy files)
```python
def admit(st, order: dict, at: int) -> bool               # unchanged
def plan(st, at: int, reporter: str | None) -> tuple[list[tuple[str,str]], dict[str, list[dict]]]
    # returns (dispatches, routes). routes maps courier_id -> its full new route (stops for the orders it holds
    # after these dispatches). reporter = the courier whose own report this response answers (it may reorder
    # all its stops), else None.
```

### Guard (core.py, independent of the policy), every successful mutating request, in this order
1. Dispatches: drop a pair whose courier holds ≥ capacity, whose order is not `placed`, or whose order repeats.
   Apply the rest: order `dispatched`, append pickup and dropoff to the route, append to `order_ids`.
2. Routes from the policy: apply a route only if it is a valid route for the courier's held orders. That means exactly the needed stops, each pickup before its dropoff, and, unless the courier is `reporter`, the same first stop as its current non-empty route. Otherwise keep the route from step 1.
3. §1.4: while some courier holds no order and some `placed` order has `promised_by <= at` (R2), dispatch the lowest (`promised_by`, `order_id`) order to the idle courier with the lowest (travel to its restaurant, `courier_id`).
4. Response `routes`: one item per courier whose route at the end differs from its route before the request, in `courier_id` order. This includes the reporter and every dispatched courier (R10).

### HTTP (Builder A)
- Reset: optional courier `capacity`, an integer 1–4; `true`/`false` and floats are 422.
- `GET /couriers` (ops) returns `{"couriers":[...]}` in `courier_id` order. The courier record has exactly the spec's fields.
- `as_of` on `GET /orders/{id}` and `GET /summary`: a decimal integer 0..`max_at`, checked after the path id; otherwise 422.
  core reads: `get_order(st, oid, as_of=None)` returns None when placed after `as_of`, and the server answers 404. `summary(st, as_of=None)`.
- Responses to orders, reports and ticks carry `"routes"`. A report response is `{"courier","dispatches","routes"}`.
- Export `version: 2`. Import accepts version 2 and the **stage-1 document** (version 1, checksum verified).
  For a stage-1 document, `app/upgrade.py` derives the rest:
  - every courier gets capacity 1;
  - `order_ids` is the held order;
  - the route is `[pickup, dropoff]` for a dispatched order and `[dropoff]` for a picked-up one;
  - pay is 0 for every held order (R12: the delivered report adds the restaurant→dropoff leg itself, because the courier stands at the restaurant after its pickup);
  - policy queues are mapped to the stage-2 plan shape, or dropped if the policy rebuilds them;
  - stored §10 responses are kept byte for byte.
- `GET /console` serves `app/console.html` (text/html, inline JS/CSS, nothing from another host). Client side, it calls `/summary`, `/couriers` and `/orders?status=&limit=50` with the token. On 401/403 it shows `console-error` and clears the day.

### Storage
Unchanged layout (snapshot + journal under `DATA_DIR`). Format version 2.

### Compatibility slice (A2)
`stage-2/tests_a/test_compat.py` starts the **accepted stage-1 build** (`git archive 5c2b1d3 stage-1`, run with python3.12 or its Dockerfile) and plays part of a day, including a refusal and a retried key. It exports, imports into stage-2, and then:
- repeats every earlier key and compares the responses byte for byte;
- continues the day: reports for in-flight orders, ticks and new orders, with valid routes and correct pay.
Missing data is derived in stage-2. Stage-1 is never edited.

### Per-request cost budget (300 restaurants, 200 couriers with capacity 1–4, 5,000 orders, in the RUN.md container)
Sequential full day: `POST /orders` p99 ≤ 250 ms, max ≤ 500 ms. 50 in flight: every request p99 ≤ 250 ms, max ≤ 500 ms. Restart ≤ 30 s.
Starting-policy insertion is O(couriers × plan²). Prune or evaluate incrementally to stay inside the budget, with the same decisions as the plain reading.
**Measurement owner: Builder B** (B3, design-b.md). Value owner: Optimizer (VALUE.md).

## Slices (≈15 min; dependencies first)
| id | sections | owner | owned paths | depends |
|---|---|---|---|---|
| B1 | Capacity, Routes, Reports, courier record, guard | Builder B | `app/core.py` | contract |
| A1 | reset capacity, `GET /couriers`, `as_of` params, `routes` passthrough, export v2 | Builder A | `app/server.py`, `app/validate.py`, `app/store.py` | contract |
| O1 | stage-2 starting policy (plan of stops), first commit by 14:35 | Optimizer | `app/policy_start.py`, `app/policy_select.py` | B1 shape (contract) |
| B2 | Shared travel pay, Reading the past (core reads) | Builder B | `app/core.py`, `tests_b/` | B1 |
| A2 | Upgrades + compatibility slice | Builder A | `app/upgrade.py`, `app/store.py`, `tests_a/test_compat.py` | A1, B1 |
| A3 | Console | Builder A | `app/console.html`, `app/server.py`, `tests_a/` | A1 |
| B3 | limits at max volume, capacity 1–4 | Builder B | `factory/stage-2/design-b.md`, `tests_b/` | O1, B2 |
| O2 | improved policy, RESULT by 14:55 | Optimizer | `app/policy_opt.py`, `factory/stage-2/VALUE.md`, `factory/stage-2/optimizer/` | O1 |

Reviews: Builder A reviews Builder B and the Optimizer (including policy_start); Builder B reviews Builder A.
Tester: `stage-2/checks/` (copied from stage 1; update §7 report and courier tests to the stage-2 text). Include a Playwright console test (`PLAYWRIGHT_BROWSERS_PATH=/home/guy/.cache/ms-playwright`).
Auditor: stage audit, faults, console screens in `factory/stage-2/screens/`.

## Updates
- 14:24 Ownership: Builder A also owns `factory/stage-2/design/` (console design notes and screenshots, 8362d9f).
- 14:33 O3 (Optimizer): prepare a decision-identical faster `policy_start` (identical admits/dispatches/routes on 10 tuning + 20 held-out days); commit only if B3 container timing attributes a request > 500 ms to the policy; READY to the Tester, Builder A reviews. Selector stays "start" (RESULT 0fe57ff: candidate lost held-out s102 by 0.15%).
