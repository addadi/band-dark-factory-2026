# VERDICT PASS 903e78a0ed22bed570e0f28dc3e987add1abca9d (stage 3, Auditor)

Clean worktree `/var/tmp/dx-auditor/final-s3` of exactly this revision; product commit 93a62b7bc8a85261454e8b50598b494a761ad186 (selector `POLICY="opt"`); `git diff 93a62b7..903e78a -- stage-3/app stage-3/Dockerfile stage-3/RUN.md` is empty.

| # | Check | Result |
|---|---|---|
| 0 | Copied documents (the stage-2 lesson): `stage-3/RUN.md` vs stage-2's with stage names substituted; `Dockerfile` vs stage-2's; stage-name scan of RUN.md/Dockerfile/console.html | RUN.md names stage 3 only (`docker build -t dispatch-s3 stage-3 && docker run …`), explains the new stage-3 features; Dockerfile identical (same build, console and upgrade code are under `app/`); no stale stage name. I ran the RUN.md command from the repo root in the stage-2 gate pattern through `run_docker.sh` and `light.sh` (same image build): `/health`, `/console` 200 |
| 1 | Official harness `--mode isolated --stage 3` (out `/var/tmp/band-v7/checks/auditor-s3-903e78a-isolated`) | stages 1, 2, 3 pass; stage 4 overshoot fails; `highest contiguous stage: 3`, `claimed stage: 3 on the shipped checks` |
| 2 | Tester suite checks 6736f6b (+ later verdict commits), `run_docker.sh` (docker, kill -9 restarts). History: 0 test definitions deleted since stage-3 open | 142 run / 142 passed / 0 failed / 0 skipped; monitor 4647 responses within the invariants |
| 3a | Stage-1 regression probes with restart (docker) | 154/154 |
| 3b | `probe3.py` (traffic/shift/scheduled validation matrix, rate switch exactly at `from`, scheduled boundary, eta vs own oracle after every mutation, late reports incl. R16 and stale-before-wrong_order, value from `delivered_at` after the undelivered count, dispatch at `max_at`, shift start/end/held-orders, export v3, kill -9 restart: etas, export identical, last report kept) | 86/86 |
| 3c | `probe2_on_s3.py` (stage-2 regression: capacity, routes, shared pay, `as_of` oracle, export) | 86/86 |
| 3d | `upgrade_probe3.py`: both accepted builds (stage-1 5c2b1d3, stage-2 2248b80): partial day with refusal, stale_time, retried key, mid-route and multi-order couriers → export → import: tampered 422 and unchanged, couriers/orders/summary identical, eta oracle under the upgrade rule, 12 + 11 earlier requests replayed byte for byte, day continued, new scheduled order | 24/24 |
| 3e | `console_walk.py` at 390×844 and 1280×800: S0–S6, `courier-{id}-shift` (`3600-28800` / empty), min text contrast 5.34, no overflow, no foreign host; screens `factory/stage-3/screens/` | 31/31 |
| 3f | Simulator days at stage 3 in the container (2 CPU / 3 GiB), service `/summary` vs Optimizer `VALUE.md`: small s11 125595 = 125595; typical s11 15377911 = 15377911; largest s11 (5000/200/300) 27044136 = 27044136 | exact; no WorldError, no rule broken, no answer over 1 s |
| 4 | Planted faults (factory/stage-3/FAULTS.md) | 16/22 core+upgrade faults detected by the suite (k18 also by `upgrade_probe3.py`); 6 survivors listed below; 6 policy/guard faults equivalent (incl. f02 recheck with opt shipping: the opt policy emits no invalid pair on the days played) |
| 5 | Limits (Builder B, design-b.md at 86692f4, container, reused not re-measured) | run 2: POST /orders p99 29.7 ms max 96; reports p99 15.0 max 142; 50 in flight p99 246–258 ms max 448; restart 1.8 s — inside R17. Run 1 under host load 17–21: 50 in flight p99 494–598 max 807 ms, over R17 but inside the 1 s spec limit; the re-run under the lock passed (note) |
| 6 | Scope | stage-1/ and stage-2/ unchanged since ACCEPTED (empty diff vs 2248b80); no symlink, nested .git, bytecode or log committed; commit paths inside their owners'; no code special-casing the shipped checks found |

## Notes (never blocking; owners named)
- **Suite survivors** (Tester, next stage): `k04` shift end second (`on shift` at `at == end`), `k06` R14 late-report shift boundaries, `k13` departure kept when a later response appends an order to a courier on its way (R15), `k18` v2→v3 departure derivation (caught by my probe only). Behaviours in FAULTS.md. Shipped code is correct on all four.
- Tester commits still use `dx-tester@band.local`, not `addadi/dx-tester@band.local` (third stage).
- Latency: `policy_opt` costs ~1.5–2× the start policy per request; the p99 at 50 in flight is host-load sensitive (run 1 vs run 2) — inside the spec's 1 s, close to R17 under load (owner Builder B/Optimizer for stage 4).
- The Refresh button stays visually grey in the error state (design choice, Builder A).

## Residual risk
Held-back checks I cannot see; eta after an upgrade rests on the plan's derivation rule (my oracle uses the same rule; ambiguity is the Lead's R15/plan reading); latency under a loaded host.
