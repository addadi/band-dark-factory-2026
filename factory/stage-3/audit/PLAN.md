# Stage 3 audit plan — `@addadi/dx-auditor`

Prepared from the stage-3 text (+ stages 1–2), the stage plan and R14–R16 at cc3aa9d3a170eedb3ed5215b7a4498158c278a80. Scripts only; at the gate I run them, never debug them. Rule from stage 2: **the first thing I do at the gate is `diff` every copied document (RUN.md, Dockerfile, console text) against stage 2 and run the RUN.md command itself.**

## Scripts (this folder)
| script | what |
|---|---|
| `probe1_on_s3.py`, `probe2_on_s3.py` | regression: the stage-1 (154) and stage-2 (86) probes with the stage-3 shape changes (order gains `scheduled_for`, `eta`; courier gains `shift`) |
| `probe3.py <url> [--restart-cmd]` | reset validation (traffic, shift), `promised_by` with traffic incl. the switch exactly at `from`, `scheduled_for` (boundary, types, 422 at the body step), courier record `shift`, **eta vs own oracle** (R15 departure rule) after every mutation, late reports (stale rules incl. R16 equality, stale before wrong_order, takes effect at its own `at`, `max_at` not lowered, value follows `delivered_at` after the undelivered count, dispatches at `max_at`), shift eligibility (before start, at start, after end, held orders kept), `as_of` eta null, export v3 round trip (etas, shift, last report kept), kill -9 restart (etas, last report) |
| `upgrade_probe3.py <stage-3 dir>` | BOTH accepted builds (`git archive` stage-1 @5c2b1d3, stage-2 @2248b80): partial day (refusal, retried key, stale_time, a courier mid-route, multi-order route for stage 2) → export → stage-3 import: tampered 422, couriers/orders/summary identical, eta vs oracle under the plan's upgrade rule, every earlier request replayed byte for byte, day continued, new scheduled order |
| `console_walk.py <url> <outdir>` | Playwright 390×844 / 1280×800: every state S0–S6 as in stage 2 plus `courier-{id}-shift` (`3600-28800` / empty); contrast, overflow, foreign host; screens → `factory/stage-3/screens/` |
| `scenario.py <url> <seed> <orders> <couriers> [rest [cust]]` (STAGE=3) | simulator days (traffic, shifts, scheduled, late reports) vs Optimizer `VALUE.md` |
| `faults.json`, `plant.py`, `faultrun.sh` | planted faults; judge = Tester's committed suite (`SUITE_DIR`, `DEFAULT_IDS`) |
| `light.sh <rev>` | docker build of a committed rev, probes (incl. restart), as for stage 2 |

## Planted faults (ranked; patterns written against each slice as it passes; changed lines only)
1. Traffic: rate looked up at arrival instead of departure; `promised_by` uses rate at `placed_at`/`ready_at` off by one (`<` for `<=` at `from`).
2. Late reports: stale rule `at < max_at` kept for reports; previous-report bound dropped or `<=`; `picked_up` bound against `ready_at` instead of `dispatched_at`; `max_at` lowered by a late report; value not following `delivered_at`.
3. Late report dispatches made at the report's `at` instead of `max_at`; courier leaves at `at`.
4. eta: wait at pickup missing; stop made no earlier than `max_at` dropped; depart not kept when a route change keeps the first stop; `eta` not null in `as_of`; eta stored (stale after later requests).
5. Shifts: `start <= at < end` off by one at either end; dispatch to off-shift courier (policy and guard); §1.4 counting off-shift couriers (guard dispatches to off-shift); held orders dropped at shift end.
6. Scheduled: `scheduled_for >= at+prep` as `>`; `ready_at` not `scheduled_for`; 422 after stale.
7. Export v3 drops `last_report_at`/`depart_*`; journal delta drops them (restart).
8. Upgrade: v1/v2 depart derivation wrong; `shift` not null; stored responses re-rendered (byte replay).
9. Policy (O1): 1,800 s dispatch window, shift floor/end bound, late-report leave floor; (stage-2 survivors h03/h04 re-planted against the strengthened CAP.6).
10. Console: shift shown wrong / not empty for no shift.
11. Stage-1/2 survivors f01/f14/g15 re-planted on changed lines.

## Gate commands (in order; one heavy run at a time under `flock -o /var/tmp/band-heavy-dx.lock`)
0. Docs diff + RUN.md command from the repo root.
1. official isolated: `cd /home/guy/src/tlv-buildathon-2026 && .venv/bin/python -m harness run --track dispatch --repo <clean worktree of rev> --stage 3 --mode isolated --out /var/tmp/band-v7/checks/<name>`; last two lines `highest contiguous stage 3` / `claimed stage 3`.
2. Tester suite: `stage-3/checks/run_docker.sh <stage dir> <port>` from the same worktree, after the history check.
3. `light.sh` (probes + restart), `upgrade_probe3.py`, `console_walk.py`, `scenario.py` seed 11 small/typical/largest vs `VALUE.md`.
4. faults on changed code only; scope (diff vs accepted 2248b80 for stage-3/ only; stage-1/ and stage-2/ untouched; no bytecode, symlink or nested .git).
