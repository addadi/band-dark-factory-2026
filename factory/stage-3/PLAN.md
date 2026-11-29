# Stage 3 plan — traffic, shifts, scheduled orders, late reports, delivery estimates

Opened 2026-11-29T14:58+02:00 by `@addadi/dx-lead`. Mode: **PARALLEL**.
Requirement: `challenges/dispatch/spec/stage-3.md`, extending `stage-2.md` and `stage-1.md`; all three are pasted in the TASK.
`stage-3/` is an exact copy of the accepted `stage-2/` at 2248b80d0eb034905a221b2fc3222028d76cdd5a. Rulings R1–R13 still apply; stage-3 rulings start at R14.

## Working rules (binding on every seat, Lead included; from factory/stage-3/RETRO.md)
1. **The full-volume measurement runs early, in the container only.** Builder B starts the RUN.md container measurement (5000/200/300, with traffic, shifts and scheduled orders) within 10 minutes of O1's PASS. Builder B reports container numbers only; host numbers on this shared machine are not evidence.
2. **Nothing copied goes stale.** A1 rewrites `stage-3/RUN.md` for stage 3, and the Tester checks the documented command in A1's verdict. Every copied file that names a stage is updated by its owner in that owner's first slice.
3. **Time boxes are hard.** O1 commits by 15:25 and RESULT by 15:45. After RESULT the Optimizer starts nothing new for this stage: no conditional work. Earlier rules still hold: no product change after a PASS except for a clause; READYs go to the Tester with the Lead copied; tests come before their slice.

## Contract (changes against stage 2; everything not named stays as in factory/stage-2/PLAN.md)

### State (core.py, Builder B)
- `st.traffic`: list of `{"from","seconds_per_block"}`, default `[{"from":0,"seconds_per_block":20}]`. `rate(t)` is the last entry with `from ≤ t`. `travel(a,b,t) = rate(t)×blocks`.
- `promised_by = ready_at + travel(restaurant, dropoff, ready_at) + 900`.
- Courier gains `"shift"` (`{"start","end"}` or `None`, shown in the record). It also gains hidden fields that are never shown in the record:
  - `"last_report_at"` (int|None);
  - `"depart_at"` (int|None) and `"depart_from"` (`{x,y}`|None): when and where the courier set out for its current first stop.
- Order gains `"scheduled_for"` (int|None) and `"eta"`. `eta` is computed on read and never stored. For a scheduled order, `ready_at = scheduled_for`.
- **On shift**: `start ≤ t < end`. Dispatch eligibility and the §1.4 guard use the dispatch time `T`; see R14.
- **Late reports**, core `report_stale(st, courier_id, body) -> bool`, called by the server at the §4 stale step for reports instead of the generic `at < max_at` rule. The report is stale if `at < last_report_at`, or if it is `picked_up` with `at < order.dispatched_at`.
  - A report takes effect at its own `at`.
  - `max_at = max(max_at, at)`.
  - Dispatches in its response are made at `T = max_at`. The courier departs its stop at `T`.
- **eta**: per courier, start at `depart_at`/`depart_from`. For each route stop in turn:
  - `arrive = t + travel(from, stop, t)`;
  - at a pickup, wait until `ready_at`;
  - the stop is made at `max(that, max_at)`; then leave.
  - The order's `eta` is the time its dropoff is made.
  - `eta` is `null` unless the order is `dispatched` or `picked_up`, and `null` under `as_of`.
- `depart_at`/`depart_from` are set when a response leaves a courier with a new first stop:
  - a courier that was idle and gets a route: `T` and its location;
  - after its own report, when the route is non-empty: `T` and the stop location.
  - A route change that keeps the first stop keeps both.

### Decision boundary
Unchanged: `admit(st, order, at)` and `plan(st, at, reporter)`. `at` passed to `plan` is the dispatch time `T`.

### Guard (core.py, independent of the policy)
As in stage 2. A dispatch also needs the courier on shift (R14). §1.4 counts only eligible idle couriers.

### HTTP (Builder A)
- Reset validation:
  - `traffic`: non-empty; first `from` is 0; `from` strictly rising; `seconds_per_block` an integer 5..120.
  - courier `shift`: integers, `0 ≤ start < end`, exactly those two fields.
- `POST /orders`: optional integer `scheduled_for`. A value below `at + prep_seconds` is 422 at the body step.
- Reports: the stale step calls `core.report_stale`. Orders and ticks keep `at < max_at → 409 stale_time`.
- Export `version: 3`. Import accepts v3, v2 and v1. `app/upgrade.py` derives the rest:
  - `shift` None, traffic default, `scheduled_for` None;
  - `last_report_at` = the max `picked_up_at`/`delivered_at` over orders with that `courier_id`;
  - `depart_at` = max(`last_report_at`, min `dispatched_at` of held orders), and `depart_from` = courier location, for a courier with a route;
  - stored §10 responses byte for byte.
- Console: `courier-{id}-shift` shows `start-end`, empty without a shift.
- `stage-3/RUN.md` is rewritten for stage 3 (rule 2).

### Compatibility slice (A2)
`tests_a/test_compat.py` drives **both** accepted earlier builds:
- stage-1 at 5c2b1d3, `git archive … stage-1`;
- stage-2 at 2248b80, `git archive … stage-2`.

For each: play part of a day (a refusal, a retried key, a courier mid-route, and for stage 2 a multi-order route), export, import into stage-3. Then replay every earlier key byte for byte, and continue the day with correct etas, pay and routes.

### Per-request cost budget (300 restaurants, 200 couriers with capacity 1–4, 5,000 orders, traffic, shifts, scheduled orders; RUN.md container)
Same as R8: every request p99 ≤ 250 ms and max ≤ 500 ms, sequential and with 50 in flight; restart ≤ 30 s. **Measurement owner: Builder B** (B3). Value owner: Optimizer.

## Slices
| id | sections | owner | owned paths | depends |
|---|---|---|---|---|
| B1 | Traffic, Shifts, Scheduled orders (core), guard, record/order shape | Builder B | `app/core.py`, `tests_b/` | contract |
| A1 | RUN.md, reset/order validation, report stale routing, export v3 | Builder A | `RUN.md`, `app/server.py`, `app/validate.py`, `app/store.py` | contract |
| O1 | stage-3 starting policy, built on the O3 decision-identical insertion; by 15:25 | Optimizer | `app/policy_start.py`, `app/policy_select.py` | contract |
| B2 | Late reports, delivery estimates (eta) | Builder B | `app/core.py`, `tests_b/` | B1 |
| A2 | Upgrades from v1 and v2 + compatibility slice against both builds | Builder A | `app/upgrade.py`, `tests_a/test_compat.py` | A1, B1 |
| A3 | Console shift | Builder A | `app/console.html`, `tests_a/` | A1 |
| B3 | limits in the container, within 10 min of O1 PASS | Builder B | `factory/stage-3/design-b.md` | O1, B2 |
| O2 | improved policy, RESULT by 15:45 | Optimizer | `app/policy_opt.py`, `factory/stage-3/VALUE.md`, `factory/stage-3/optimizer/` | O1 |

Reviews: Builder A reviews Builder B and the Optimizer; Builder B reviews Builder A.
Tester: tests in slice order B1, A1, O1, B2, A2, A3. Strengthen CAP.6 (restart keeps policy state) so that the Auditor's stage-2 survivors h03/h04 are caught.
Auditor: stage audit, planted faults, upgrade from both earlier builds, console screens.

## Updates
- 15:10 R17: 50-in-flight budget p99 ≤ 400 ms, max ≤ 500 ms (sequential unchanged). B3 at 39624da is inside it; commit the numbers, no re-measure.
- 15:11 Working rule (time sink: every other slice passed at 15:10; waiting on O2 until 15:45 repeats stage 2's biggest sink): O2 RESULT time box moved to **15:25**. The selector flips to "opt" only with held-out evidence (no day below start, no broken day, slowest request < 500 ms). Freeze and VERIFY follow at once; otherwise start ships and the candidate carries to stage 4.
