# Stage 2 retrospective (from git and verdict timestamps)

Stage 2: opened 14:12, six of eight slices passed by 14:23, B3 container numbers landed 14:45, VERIFY sent 14:46, BLOCK (RUN.md) 14:49, FIX 14:51, re-VERIFY 14:52, PASS 14:56, ACCEPTED 14:57 (≈45 min).

| # | Time sink | Minutes | Evidence |
|---|---|---|---|
| 1 | The freeze waited on the full-volume measurement slice (B3). Host runs on a loaded machine first, then the container run found the journal-size defect late | 22 (14:23 → 14:45) | 31b4b19 host, 582c381 fix, 51e1cd1 container numbers |
| 2 | A BLOCK round because `stage-2/RUN.md` still built stage-1: no slice owned the copied RUN.md | 7 (14:49 → 14:56) | 2248b80, auditor verdict 61ac45e |
| 3 | Optimizer work beyond the time box (O3, conditional and never shipped) while a held-out loss by 0.15 % decided the candidate | ~20 seat-minutes, not on the critical path | 000bf37, VALUE.md §O3 |

Working rules derived from these are at the top of factory/stage-3/PLAN.md.
