# Stage 2 audit plan — `@addadi/dx-auditor`

Prepared from the stage-2 requirement text (+ stage-1 text it extends), the stage plan and R10–R11 at 283600ebee181932390c220cae31d5e0d8f7079a. Scripts only; at the gate I run them, never debug them.

## Scripts (this folder; shared tools reused from `factory/stage-1/audit/`: `light.sh`, `scenario.py` (stage arg below), `plant.py`, `faultrun.sh` — frozen, copied into this folder when stage-2 variants are needed)
| script | what |
|---|---|
| `probe1_on_s2.py <url>` | the 154 stage-1 probes with the three stage-2 shape changes (courier record, report response, tick response gain fields) — regression of everything accepted |
| `probe2.py <url>` | capacity reset matrix, `GET /couriers` (shape, order, roles), `routes` in every response, own courier app + oracle: shared-travel pay (ledger), `as_of` on order and summary for every event time ±1 s (own oracle), as_of check order/422 matrix, export v2 round trip |
| `upgrade_probe.py <stage-2 dir>` | accepted stage-1 build (git archive 5c2b1d3, python3.12) plays a partial day (refusal, stale_time, replay) → export → stage-2 import → every earlier request replayed **byte for byte** → tampered doc 422 → upgraded couriers/routes checked → day continued with correct pay |
| `console_walk.py <url> <outdir>` | Playwright (headless Chromium) at 390×844 and 1280×800: S0 initial (nothing shown), S1 wrong token, S2 opened (summary/couriers/orders equal to the API, ordering, texts `1/2`, `pickup o4 > dropoff o4`), S3 filter, S4 empty filter, S5 refresh keeps token+filter, S6 wrong token after success clears the day; contrast ≥ 4.5, no overflow, no foreign host. Screens → `factory/stage-2/screens/` |
| `scenario.py <url> <seed> <orders> <couriers> [rest [cust]]` | judged-kind day via the simulator (set `STAGE=2` env: `make_day(stage=2)`, couriers with capacity); prints the service's `/summary` for comparison with VALUE.md |
| `faults.json` + `plant.py` + `faultrun.sh` | planted faults (below), the Tester's committed suite as the judge |

## Planted faults (ranked; patterns written against each slice's code as it passes)
1. §Capacity: guard/dispatch ignores capacity (a courier holds more than `capacity`).
2. §Routes: a route for a courier on its way that changes the first stop is applied (guard step 2).
3. §Reports: refusal order swapped (`wrong_state` before `wrong_order`), or "not first stop" allowed (any stop reportable).
4. §Shared travel: `n` counts the order being picked up / not floor-per-order / empty-board leg paid / leg from wrong point.
5. §Reading the past: `delivered_at <= as_of` shifted to `<`; order placed at exactly `as_of` hidden.
6. §Reading the past: undelivered penalty at `as_of > promised_by+1800` made `>=` or applied from live max_at.
7. `routes` item omitted for the reporter / for a dispatched courier; item for an unchanged courier.
8. Courier record `order_ids` not in dispatch order; `GET /couriers` not in `courier_id` order.
9. Export v2 loses `pay` (or routes) → wrong money after import/restart.
10. Upgrade: stage-1 document checksum unchecked; picked-up order pay not derived; stored responses re-rendered with `routes` (byte-for-byte replay broken).
11. §Capacity: reset accepts `true`/`2.0` as capacity.
12. §3 / stage-1 survivors: guard `<` for `<=`, stale `<=`, idempotency scope (stage-1 faults f01–f17 re-planted on changed lines only).
13. Console: filter ignored; refresh drops the filter; error leaves the day on screen.
14. Restart: journal replay drops `pay`/`routes` (money wrong after kill -9).

## Gate commands (in order; one heavy run at a time under `flock -o /var/tmp/band-heavy-dx.lock`)
1. official: `cd /home/guy/src/tlv-buildathon-2026 && .venv/bin/python -m harness run --track dispatch --repo <clean worktree of rev> --stage 2 --mode isolated --out /var/tmp/band-v7/checks/<name>`; last two lines `highest contiguous stage 2` / `claimed stage 2`.
2. Tester suite from the same worktree (command from the Tester's SUITE message) after the history check (suite committed before the code it judges, no weakened test).
3. `probe1_on_s2.py`, `probe2.py`, `upgrade_probe.py`, `console_walk.py` against the rev's container (kill -9 restart included for probes).
4. `scenario.py` seed 11 small + typical against the Optimizer's reported value (customers=5 for small).
5. faults only in code changed since the last planting; scope check (diff vs accepted 5c2b1d3 for stage-2/ only; stage-1/ untouched since ACCEPTED).
