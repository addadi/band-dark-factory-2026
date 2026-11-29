# Stage 4 audit plan — `@addadi/dx-auditor`

From the stage-4 text (+ stages 1–3), plan/contract and R18–R20 at fc326f3ccbce859f93811492957847cd375ab2b3. Working rule 1: **light runs on every passed slice**; at the VERIFY only the isolated check, the Tester suite, the copied-docs diff and the probes for files changed since my last light run.

## Battery (this folder; python scripts run with `PYTHONDONTWRITEBYTECODE=1`)
| script | what |
|---|---|
| `probe1_on_s4.py`, `probe2_on_s4.py`, `probe3_on_s4.py` | regression of stages 1–3 with the stage-4 shape changes (order +4 fields, courier +`offline`, summary +`cancelled`, ledger +2 fields, export v4) |
| `probe4.py` + `s4lib.py` | validation matrix (offline with order_id, events without order_id, cancel body/key/roles/404 order, `second_restaurant_id`); an **independent model of the day** (orders, routes, pay with on-board rule, history, ledger, last report) compared with the API after every step: two-restaurant orders (promise formula incl. traffic, stops, status, ledger split 70/50, pay), cancellations (placed only, too_late, value 0 after being counted lost, summary `cancelled`, `status=cancelled`), offline (idle / after a stop; unpicked orders back to placed; no dispatch to an offline courier; stale; second offline; undo after offline), undo (refusal order wrong_state→wrong_order, stale, location back, pay removed, delivered order held again in place and ledger entry removed, dispatched-since orders returned, eta from the undo's `at`), `as_of` sweep from my event log (R19: returned orders read as dispatched between dispatch and return; undone stop never made), export v4 and kill -9 restart (undo still works) |
| `upgrade_probe4.py <stage-4 dir>` | ALL THREE accepted builds (`git archive` 5c2b1d3, 2248b80, 903e78a): partial day → export → import: tampered 422, shapes, earlier requests byte for byte, stage-3 etas unchanged, **undo of a report made before the export** (R18), **cancel of an order placed before the export**, day continues |
| `console_walk.py <url> <outdir>` | Playwright 390×844 / 1280×800: S0–S6 plus `summary-cancelled`, six `orders-status` options, `cancelled` filter, `second_pickup oN` in a route, shift cell; contrast, overflow, foreign host; screens → `factory/stage-4/screens/` |
| `scenario.py <url> <seed> <orders> <couriers> [rest [cust]]` (STAGE=4) | simulator days vs `VALUE.md` |
| `faults.json`, `plant.py`, `faultrun.sh`, `light.sh <rev>` | planted faults (judge: Tester suite) and docker light run (probes + restart) |

## Planted faults (written against each slice as it passes; changed lines only)
1. Cancel: `placed` check (any status cancellable), `cancelled_at` not set, cancelled order still dispatched / counted in §1.4, value not 0 after "lost", `accepted` excluding cancelled, `too_late` code.
2. Offline: orders with a pickup returned, nothing returned, offline courier dispatched, §1.4 counting offline, stale rule `at < max_at` dropped, second offline not `wrong_state`, reorder allowed check.
3. Undo: refusal order swapped, `last report` after offline/undo accepted, pay not taken off (or taken from the wrong orders), location not restored, delivered order not held again / ledger entry kept / `delivered_count` not lowered, dispatched-since not returned, departure not reset (eta), history event not deleted (as_of shows the undone stop).
4. Two restaurants: promise formula (`ready` max, second leg), `second_picked_up` ready check, `picked_up` status before both, money split (`restaurants//2`, `restaurant` remainder), on-board from the first pickup, ledger fields, cancel allowed after one pickup, offline keeps order with one pickup.
5. History/as_of: events `<=` vs `<`, returned not recorded, cancelled-later valued as it stood, undone stop still shown.
6. Export v4 drops `last_report`/history/offline; journal delta drops them (restart); upgrade derivation (`prev_location`, `dispatched_since`, R18).
7. Policy (O1/O2): offline plan takes new order, cancelled order left in plan, two pickups not adjacent — equivalent unless the suite plays them.
8. Stage-3 survivors re-planted: k04 shift end, k06 R14, k13 departure kept on append, k18 upgrade derivation.

## Gate (VERIFY): copied-docs diff + RUN.md command; Tester suite (`run_docker.sh`); isolated harness `--stage 4`; probes for changed files only; scenario vs `VALUE.md`; scope.
