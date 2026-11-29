# Stage 1 — ACCEPTED

- Final revision: 5c2b1d3265c9b1f81c399a2fab3b468592eedf9d (last product commit 3f80cedb73a2f654fcad2a9e82f66fd9afff868b; checks a1053db8c394791e223784e54c0bf59a8e00a770).
- Gate: Auditor VERDICT PASS, factory/stage-1/verdicts/auditor-5c2b1d3265c9b1f81c399a2fab3b468592eedf9d.md (59d782d641fbb2fdac40c0729a7417be01e33fef):
  shipped checks `--mode isolated` → highest contiguous stage 1, claimed stage 1; Tester suite (Docker, kill -9 restarts) 80/80; 154 probes pass; simulator summaries equal VALUE.md.
- Tester coverage: every §1–§12 clause mapped to checks (factory/stage-1/REQMAP.md); open readings in GAPS.md.
- Planted faults: 16/17 caught (survivor f02 unreachable under policy_start) — factory/stage-1/FAULTS.md.
- Value: shipped POLICY="start" (= zero mark). Tuning set: min 34.41 %, mean 72.09 % of Σprice; no broken day. Candidate opt4 (+20 % on tight days) lost on 2-courier small days → carried to stage 2 (factory/stage-1/VALUE.md).
- Limits (R8 budget): full day POST /orders p99 27.6 ms, max 440 ms; 50 in flight p99 145–175 ms, max 210 ms; restart 2.8 s (design-b.md).
- Rulings: 9 (R1–R9).
- Time: opened 2026-11-29T13:32:55+02:00, accepted 2026-11-29T14:09+02:00 (≈36 min).
- Provenance (evidence): every commit since 20e0def carries a seat identity and touches only its author's paths; the Tester's commits use email `dx-tester@band.local` (no owner prefix).
