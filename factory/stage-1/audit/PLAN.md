# Stage 1 audit plan — `@addadi/dx-auditor`

Prepared from the requirement text only (plan/rulings of 20e0def01e6d087cc26d2de5cc338ae8b64be32e read). Everything is scripted in this folder; at the gate I run, never debug.

## Scripts (this folder)
- `probe.py <url> [--restart-cmd ...]` — ~170 spec-only black-box probes: auth order (R1), 422 matrix, idempotency (scope, replay before stale, restart), stale_time, order arithmetic, report refusal order, ledger/summary arithmetic, lists/paging, export/import (tamper), 50-way concurrency, §1.4 invariant, kill -9 restart.
- `light.sh <rev>` — builds the committed rev's image in `/var/tmp/dx-auditor/wt-<rev>`, runs probe.py with kill -9 restart, then `scenario.py` (small day). Under the heavy lock.
- `scenario.py <url> <seed> <orders> <couriers>` — judged-kind day via the simulator (black box), prints the Result.
- `plant.py <worktree> faults.json FAULTS.md` — plants faults on throwaway copies in `/var/tmp/dx-auditor/faults/`, runs `TEST_CMD` (the Tester's committed suite command), records detected/survived/invalid.
- `final.sh <rev>` — the gate run.

## Planted faults (one per high-risk obligation, ranked; patterns written against each slice's code when it passes)
| # | clause | fault |
|---|---|---|
| 1 | §1.4 / R2 | guard acts on `promised_by < at` instead of `<=` |
| 2 | §1.1–1.3 / §8 | guard no longer drops a pair repeating a courier/order or with a busy courier |
| 3 | §3 | stale test `at <= max_at` (equal refused) / max_at raised by a 409 |
| 4 | §10 / §4 | stale_time checked before the repeated key (replay of an old request refused) |
| 5 | §10 | idempotency key global instead of caller-scoped / same key other body replays instead of 409 |
| 6 | §2 | journal line written after the response is sent / fsync dropped / restart ignores last line |
| 7 | §9 | split: `courier` min() dropped, or rounding instead of floor, or blocks from wrong point |
| 8 | §9 | value: `late ≤ 1800` boundary shifted, or undelivered penalty applied at `promised_by+1800` inclusive/exclusive wrong, or ceil instead of floor |
| 9 | §7 | refusal order wrong_state before wrong_order; `picked_up` allowed at `at < ready_at` or refused at equality |
| 10 | §11 | import skips checksum verification / partial import on bad doc |
| 11 | §5 / R1 | other customer's order → 403 not 404; courier other-courier → 404 |
| 12 | §6 | refused order still consumes an order id / changes state; promised_by uses 600 instead of 900 |
| 13 | §6/§9 | `has_more` off by one; `after` unknown accepted |
| 14 | §7/§8 | courier freed by `delivered` not dispatchable in the same response |

## Limit probes and scenarios
- 50 in flight (probe.py concurrency); per-request timeout 1 s (scenario Http limit); start ≤ 60 s after kill -9 with a day-sized journal (scenario of 3000 orders then restart; measured by Builder B — I only reuse `design-b.md` numbers).
- Scenario: seeds 7, 11 at (300 orders/30 couriers) light, (3000/120) at gate for one seed against Optimizer's VALUE.md figure; zero mark = starting-policy build.
- A courier idle + overdue order is verified after every response in the scenario by the simulator itself (it scores 0 on a spec rule break).

## Browser walk
Stage 1 has no UI (HTTP only, §1); no screens. Nothing to walk; noted in the verdict.

## Final isolated run (gate, in this order)
1. `flock -o /var/tmp/band-heavy-dx.lock timeout 1800 /var/tmp/band-v7/result/factory/stage-1/audit/final.sh <rev>` → harness `--mode isolated --stage 1`, expect `highest contiguous stage 1` / `claimed stage 1`.
2. Tester suite from a clean worktree of the rev (command as given in the Tester's SUITE message), after `git log` check: suite commits precede the code they judge, no weakening (`git log -p --follow stage-1/checks`).
3. `scenario.py` against the rev's container, compare with the Optimizer's reported value.
4. `plant.py` on code changed since the last planting only.
5. Scope: `git diff <prev accepted>..<rev> --stat`, authorship per path, no symlink/.git/forbidden material, no code special-casing the shipped checks.
