# VERDICT PASS 5c2b1d3265c9b1f81c399a2fab3b468592eedf9d (stage 1, Auditor)

Clean worktree `/var/tmp/dx-auditor/final-5c2b1d3265c9b1f81c399a2fab3b468592eedf9d`, built only from the stage-1 Dockerfile. Product commit 3f80cedb73a2f654fcad2a9e82f66fd9afff868b; no stage-1/app change after it.

| # | Check | Result |
|---|---|---|
| 1 | Official harness, `--mode isolated --stage 1` (out `/var/tmp/band-v7/checks/auditor-5c2b1d3-isolated`) | stage 1 pass, stage 2 overshoot fails; `highest contiguous stage: 1`, `claimed stage: 1 on the shipped checks` |
| 2 | Tester suite at checks revision a1053db8c394791e223784e54c0bf59a8e00a770, `run_docker.sh <stage-dir> 19520` (docker, kill -9 restarts) | 80 run / 80 passed / 0 failed; monitor checked 1819 responses against the §1/§4/§6/§7/§8 invariants |
| 2h | History: 0 test definitions deleted since first commit (`git log -p -- stage-1/checks`); one case dropped in c91d979 ("text silent", whitespace token) is justified | not weakened |
| 3 | Scenario vs Optimizer VALUE.md (policy start, seed 11), container with 2 CPU / 3 GiB, simulator black box: small (40 orders/2 couriers/3 restaurants/5 customers) and typical (3000/120/120) | no WorldError, no rule broken; service `/summary` value 116971 and 21788848 = VALUE.md 116971 and 21788848, exact |
| 4 | Planted faults (factory/stage-1/FAULTS.md, 6ef42f1fe4c7386b83a952f226a8677b9fc2e1f3): 17 faults on 2a0007b code, suite sections S2–S11 | 14/17 first, 16/17 after R9 tests S8.1 and S9.11 (f01, f14 now detected). Survivor f02 (run_dispatch filter of repeated courier/order) is unreachable with policy_start. No code changed since the planting except none (app identical) so nothing re-planted. |
| 4b | Auditor probes (154, spec-only, incl. kill -9 restart, tamper import, 50 concurrent) at this revision | 154 pass / 0 fail / 0 skip |
| 5 | Scope: layout (only stage-1/, factory/, mandates/), no symlink / nested .git / pycache / logs committed; every commit's paths inside its owner's paths (Builder B also appended factory/FOLLOWUPS.md, shared file); no code special-casing the shipped checks found by path/name scan | clean |
| L | Limits | reused Builder B's committed numbers (design-b.md, R8 budget) — not re-measured; Tester's suite: every call < 1 s, restart to healthy 1.4–2.8 s |

Screens: stage 1 is HTTP-only (§1); no UI, no browser walk.

## Notes (never blocking)
- Tester commits use `dx-tester@band.local` instead of `addadi/dx-tester@band.local` (identity form of the other seats) — owner Tester.
- Tester batches 3–6 (§7, §9, §10, §11) were committed a few minutes after the Builders' code in PARALLEL mode (batches 1–2 before); test-before-code held only partly — owner Lead/Tester, follow-up for stage 2 plan.
- f02 to be rechecked when a policy_opt ships (owner Auditor / Tester).
- Plan budget p99 ≤100 ms at 50 in flight was exceeded (145–175 ms, R8 amended to 250/500) — Lead's ruling, in budget.

## Residual risk
- Held-back checks I cannot see; probes cover the spec clauses I read, including R1–R9 readings. Load at 5,000 orders is Builder B's measurement, not mine.
