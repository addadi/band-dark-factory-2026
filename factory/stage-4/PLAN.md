# Stage 4 plan — cancellations, offline couriers, undone reports, two-restaurant orders

Opened 2026-11-29T15:50+02:00 by `@addadi/dx-lead`. Mode: **PARALLEL**.
Requirement: `challenges/dispatch/spec/stage-4.md`, which extends `stage-3.md`, `stage-2.md` and `stage-1.md`; all four are pasted in the TASK.
`stage-4/` is an exact copy of the accepted `stage-3/` at 903e78a0ed22bed570e0f28dc3e987add1abca9d. Rulings R1–R17 still apply; stage-4 rulings start at R18.

## Working rules (binding on every seat, Lead included; from factory/stage-4/RETRO.md)
1. **The Auditor audits while the stage runs.** It runs its full probe battery and its planted faults on each slice as the slice passes. The stage VERIFY then repeats only four things:
   - the isolated official check;
   - the Tester suite at the frozen revision;
   - the copied-docs diff;
   - the probes for files changed since the Auditor's last light run.

   Target: a verdict within 15 minutes of VERIFY.
2. **The policy decision lands before the last Builder slice.** O1 (starting policy) is due by 16:15. The O2 RESULT is due 30 minutes after O1's PASS, and by 16:50 at the latest. B3 measures in the container only on the selected policy, under the lock, with host load recorded. A run under load above 12 is redone once and is not reported.
3. **Scenarios self-check before READY.** Every Tester scenario that needs an order accepted builds a world the starting policy accepts (a courier next to the restaurant), so that no check-defect cycle reaches a slice verdict. Earlier rules still hold:
   - no product change after a PASS except for a clause;
   - READY goes to the Tester with the Lead copied;
   - tests come before their slice;
   - RUN.md is rewritten in A1.

## Contract (changes against stage 3; everything not named stays as in factory/stage-3/PLAN.md)

### State (core.py, Builder B)
- Order gains `cancelled_at`, `second_restaurant_id`, `second_ready_at`, `second_picked_up_at`, all `None` by default. The status set gains `cancelled`.
- Courier gains `"offline"` (bool, shown in the record) and a hidden `"last_report"`:
  - for a stop report (`picked_up`/`second_picked_up`/`delivered`): `{"event","order_id","at","prev_location","prev_last_report_at","pay":{oid:int},"index":int|None,"ledger":entry|None,"dispatched_since":[oid]}`;
  - after `offline` or `undo`: `{"event":"offline"|"undo","at"}`;
  - `None` before any report.
- Core appends to `dispatched_since` for every order dispatched to that courier while `last_report` is a stop report, starting with the report's own response.
- `st.history: dict[oid, list[[at, kind, courier_id|None]]]`. Kinds: `placed`, `dispatched`, `returned` (back to `placed`), `picked_up`, `second_picked_up`, `delivered`, `cancelled`.
  - Core appends each event when it happens, using the event's own `at` (a late report's `at`; a dispatch's `T`).
  - An undo deletes the undone stop event ("never made"), and appends `returned` at the undo's `at` for each order sent back.
- `st.last_events`: a list set by core before each `plan()` call: `("cancel", oid)`, `("offline", cid, [returned oids])`, `("undo", cid, stop, [returned oids])`. Policies read it and never write it.
- Stops: `{"order_id","action"}` with action `pickup` | `second_pickup` | `dropoff`. A route is valid when it has exactly the needed stops, each pickup (either kind) comes before the dropoff, and the on-its-way first stop is kept.
- Two-restaurant orders:
  - `promised_by = ready + travel(r1, r2, ready) + travel(r2, drop, ready) + 900`, where `ready = max(ready_at, second_ready_at)`.
  - The order is on board from its first pickup of either kind.
  - Money: `restaurants = floor(price*70/100)`, `second_restaurant = floor(restaurants/2)`, `restaurant = restaurants − second_restaurant`, `courier = min(600+pay, price − restaurants)`.
  - The ledger entry gains `second_restaurant_id` and `second_restaurant` (`None` and 0 for a one-restaurant order).
- `report_stale`: `offline` and `undo` are stale when `at < max_at`. Stop reports keep the R16 rules. `last_report_at` includes `offline` and `undo`.

### as_of reads (`app/history.py`, Builder A)
`order_as_of(st, oid, as_of)` and `summary_as_of(st, as_of)` replay `st.history` events with `at ≤ as_of`, in list order. core's `get_order(..., as_of)` and `summary(..., as_of)` delegate to them; the delegation lines in core belong to B.
- The order view gets null fields and status from the replay, `eta` null, and `cancelled_at` null if the cancel came later.
- The summary counts `accepted`, `delivered` and `cancelled` by then.
- The totals come from current ledger entries whose `delivered` event is ≤ `as_of`.
- `value` is computed per replayed state: cancelled → 0; delivered → by lateness; otherwise −½ price if `as_of > promised_by + 1800`.

### Decision boundary
Unchanged signatures. `plan(st, at, reporter)` is also called after a cancel. For `offline` and `undo` responses, `reporter` is the courier. The stage-4 starting rule "undispatched past promised_by → idle courier on shift, not offline, lowest courier_id" is the policy's. The core guard keeps its stage-3 backstop and excludes offline couriers and cancelled orders.

### HTTP (Builder A)
- `POST /orders/{id}/cancel` (customer): another customer's order is 404; needs an Idempotency-Key per §10; check order as in §4. Core `cancel(st, customer_id, oid, body)` (B) returns `200 {"order","dispatches","routes"}` or `409 too_late`.
- Reports:
  - `event` ∈ `picked_up`, `second_picked_up`, `delivered`, `offline`, `undo`.
  - `offline` has no `order_id` (422 if present).
  - The others require `order_id`.
- `POST /orders`: an optional `second_restaurant_id`. It must be a known restaurant other than `restaurant_id`; otherwise 422.
- `GET /orders?status=cancelled`.
- Export `version: 4`; import v1–v4.

### Upgrades (`app/upgrade.py`, Builder A)
For v1–v3 documents:
- no cancels, no second restaurants, `offline` false;
- `history` derived from each order's `placed_at`/`dispatched_at`/`picked_up_at`/`delivered_at`;
- `last_report` derived from the courier's latest stop report among its orders. `prev_location` is the stop of its previous report; if there is none, R18 applies. `pay` deltas are recomputed from the leg. `index` and `ledger` come from the order. `dispatched_since` holds the held orders whose `dispatched_at ≥` the report's `at`.

### Console (Builder A)
`orders-status` gains `cancelled`. Routes show `second_pickup o4`. There is a new `summary-cancelled`.

### Compatibility slice (A3)
`tests_a/test_compat.py` drives **all three** accepted builds: stage-1 5c2b1d3, stage-2 2248b80, stage-3 903e78a. It exports from each and imports into stage-4. It then:
- replays every earlier key byte for byte;
- continues the day;
- undoes a report made before the export;
- cancels an order placed before the export.

### Per-request cost budget
As R17: sequential p99 ≤ 250 ms and max ≤ 500 ms; with 50 in flight, p99 ≤ 400 ms and max ≤ 500 ms; restart ≤ 30 s. Measured at 5000/200/300 with cancels, offline couriers, undos and two-restaurant orders. **Measurement owner: Builder B** (B3).

## Slices
| id | sections | owner | owned paths | depends |
|---|---|---|---|---|
| B1 | Two-restaurant orders (stops, reports, status, promise, money, ledger, eta, pay); Cancellations (core); history appends | Builder B | `app/core.py`, `tests_b/` | contract |
| A1 | RUN.md, cancel endpoint, report/order validation, status=cancelled, export v4 | Builder A | `RUN.md`, `app/server.py`, `app/validate.py`, `app/store.py` | contract |
| O1 | stage-4 starting policy (from stage-3 `policy_start`), by 16:15 | Optimizer | `app/policy_start.py`, `app/policy_select.py` | contract |
| B2 | Couriers going offline, Undoing a report (last_report record), guard updates | Builder B | `app/core.py`, `tests_b/` | B1 |
| A2 | as_of reads over history | Builder A | `app/history.py`, `tests_a/` | B1 |
| A3 | Upgrades v1–v3 → v4 + compatibility slice against all three builds | Builder A | `app/upgrade.py`, `tests_a/test_compat.py` | A1, B2 |
| A4 | Console | Builder A | `app/console.html`, `tests_a/` | A1 |
| O2 | improved policy (carry the stage-3 `opt` changes), RESULT 30 min after O1 PASS | Optimizer | `app/policy_opt.py`, `factory/stage-4/VALUE.md`, `factory/stage-4/optimizer/` | O1 |
| B3 | container limits on the selected policy | Builder B | `factory/stage-4/design-b.md` | O2 |

Reviews: Builder A reviews Builder B and the Optimizer; Builder B reviews Builder A.
Tester:
- tests in slice order B1, A1, O1, B2, A2, A3, A4;
- cover the stage-3 survivors k04 (shift-end second), k06 (R14 late-report boundaries), k13 (departure kept on append, R15) and k18 (v2→v3 departure);
- REQMAP.

Auditor: light runs on every passed slice (rule 1); faults; upgrades from three builds; console screens.

## Updates
- 17:13 No seat committed between 15:59 and 17:11 (band-wide stall; the Tester PASS for B1 B2 A1-A4 O1 landed at 17:11, fd338c0). The O2 time box (16:50) passed with no RESULT. Working rule: O2 RESULT is due by **17:30**, hard; otherwise `start` ships and the stage freezes. B3 measures now on the current revision (selector start) under the lock. If the selector flips, it re-runs once on that revision as evidence, which does not hold the freeze.
