# Stage 3 — ACCEPTED

- Final revision: 903e78a0ed22bed570e0f28dc3e987add1abca9d (last product commit 93a62b7: selector `opt`, policy_opt 4ac85a1; checks 6736f6b).
- Gate: Auditor VERDICT PASS, factory/stage-3/verdicts/auditor-903e78a0ed22bed570e0f28dc3e987add1abca9d.md (b9950fb9fb6d8b97c636d9d9cdad34eb190e3dcf), first round. The Auditor ran:
  - copied docs: RUN.md names stage 3 only, and the Dockerfile is the same as stage 2's;
  - shipped checks `--mode isolated` → highest contiguous stage 3, claimed stage 3;
  - the Tester suite in Docker with kill -9 restarts, 142/142;
  - probes: stage-1 154/154, stage-2 86/86, stage-3 86/86 (eta against its own oracle);
  - upgrades from both accepted builds, 24/24, replayed byte for byte;
  - console walk, 31/31;
  - simulator days: summaries equal VALUE.md.
- Tester coverage: every stage-3 clause, and the carried stage-1/2 clauses, are mapped (factory/stage-3/REQMAP.md). CAP.6 was strengthened, and it now catches the stage-2 survivors h03/h04.
- Planted faults: 16/22 caught by the suite; k18 is caught only by the Auditor's probe. The survivors k04, k06, k13, k18 and f02 are handed to stage 4 (factory/stage-3/FAULTS.md).
- Value: ships POLICY="opt". Over 40 days on the real core, 0 days are below start:
  - held-out: mean 56.19 % → 61.86 % of Σprice, min gain +844;
  - tuning: mean 56.10 % → 58.96 %;
  - final: mean 56.52 % → 59.94 %;
  - B3's day: 25,751,477 → 27,887,710.
  The guard dispatched 0 orders under opt (11–44 per day under start).
- Limits (container, opt, run 2 under the lock): sequential POST /orders p99 29.7 ms, max 96 ms; 50 in flight p99 ≤ 258 ms, max 448 ms; restart 1.8 s. Run 1 under host load 17–21: max 807 ms, which is under the 1 s limit but over the R17 budget.
- Rulings: 4 (R14–R17).
- Time: opened 2026-11-29T14:58+02:00, accepted 2026-11-29T15:46+02:00 (≈48 min). All slices had passed by 15:18; the audit ran 15:19→15:45.
- Provenance (evidence): every commit since cc3aa9d carries a seat identity and touches only its author's paths. The Tester's email has no owner prefix.
