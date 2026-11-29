# Stage 4 — ACCEPTED

- Final revision: f5e577da2fee008c0e70279688f4b49703d552b3. Last product commits: core d3f6fac, HTTP/history/upgrade/console up to 12744c0, policy_start 6528e51 selected. Checks: 51e8c34.
- Gate: Auditor VERDICT PASS on the first round, recorded in factory/stage-4/verdicts/auditor-f5e577da2fee008c0e70279688f4b49703d552b3.md (0011268849d05d5ffedc01d54f2eb9aa29b0f663). The Auditor ran:
  - copied-docs diff;
  - shipped checks `--mode isolated` → highest contiguous stage 4, claimed stage 4;
  - Tester suite 180/180 (Docker, kill -9 restarts);
  - probes: stage-1/2/3 regression 154/86/86, model-based probe4 89/89;
  - upgrades from all three accepted builds, 46/46, including undo and cancel of pre-export work;
  - console walk 37/37;
  - simulator summaries, which match exactly.
- Tester coverage: every stage-4 clause and the carried clauses are mapped (factory/stage-4/REQMAP.md). The stage-3 survivors k04/k06/k13/k18 are now caught.
- Planted faults: 22/26 caught, plus 1 equivalent. Three suite gaps remain on behaviour that the shipped code gets right; they are listed in FAULTS.md.
- Value: shipped POLICY="start" (the zero mark). Candidate 182b7d7 was above start on 20/20 held-out days (typical/largest/tight mean 43.62 % → 47.5 % of Σprice) but −6,645 on tuning day small s11, so R22 kept it off.
- Limits: container, start policy, 5000/200/300 with cancels/offline/undo/two-restaurant orders. Sequential max 133 ms; 50 in flight p99 456–530 ms, max 566 ms (R21 budget 600/750); restart 3.0 s.
- Rulings: 5 (R18–R22).
- Time: opened 2026-11-29T15:49+02:00, accepted 2026-11-29T17:31+02:00 (≈102 min, including a band-wide stall with no commits from 15:59 to 17:11).
- Provenance (evidence): every commit since fc326f3 carries a seat identity and touches only its author's paths. The Tester's email has no owner prefix.
