# Stage 1 retrospective (from git and verdict timestamps)

Stage 1: opened 13:32:55, last slice PASS 14:01, VERIFY sent 14:04, Auditor PASS 14:08, ACCEPTED 14:09 (~36 min).

| # | Time sink | Minutes | Evidence |
|---|---|---|---|
| 1 | Optimizer silent, then the freeze waited on O2 | 26 silent (13:36→14:02); band waited 7 (13:56 B4 PASS → 14:03 RESULT) | no Optimizer commit between 734824a and 17dd89d |
| 2 | Concurrent-latency chase against the Lead's own 100 ms budget (Nagle stall, fsync vs CPU) before a ruling | 8 (13:48→13:56), two Builders | 820bc39, 8f93a3b, R8 |
| 3 | Product change after a slice PASS (B3 refusal bookkeeping, a review nit) forced a re-check; READY sent past the Tester; Tester batches 3–6 trailed the code | 2–5 (13:59→14:01 re-check; tests 1–5 min after code) | 3f80ced, 9ac4f47, a323f7c vs a205985 |

Working rules derived from these are at the top of factory/stage-2/PLAN.md.
