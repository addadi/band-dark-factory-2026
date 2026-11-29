# Stage 3 retrospective (from git and verdict timestamps)

Stage 3: opened 14:58. Six slices passed by 15:08, B3 at 15:10, O2 (selector flip) at 15:18. VERIFY was sent at 15:19 and the Auditor passed at 15:45; ACCEPTED at 15:46 (≈48 min, no BLOCK round).

| # | Time sink | Minutes | Evidence |
|---|---|---|---|
| 1 | Stage gate: the Auditor's full battery ran only after the freeze | 26 (15:19 → 15:45) | auditor verdict b9950fb |
| 2 | Waiting on the policy decision, then measuring again on the flipped selector. The first container run was noisy under host load 17–21 (max 807 ms), so a second run was needed | 8 on the critical path (15:10 → 15:18); +20 measurement, off the path | 93a62b7, 86692f4 |
| 3 | Check-defect cycle: 6 Tester scenarios failed for test reasons (policy refusals in the scenario, crash in lib) before the 142/142 run | ~6 (15:00 → 15:06) | c516a3a, 6736f6b |

Working rules derived from these are at the top of factory/stage-4/PLAN.md.
