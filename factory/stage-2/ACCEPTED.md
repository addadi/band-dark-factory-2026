# Stage 2 — ACCEPTED

- Final revision: 2248b80d0eb034905a221b2fc3222028d76cdd5a (product: core 582c381, RUN.md fix 2248b80; checks bde875f).
- Gate: Auditor VERDICT PASS, factory/stage-2/verdicts/auditor-2248b80d0eb034905a221b2fc3222028d76cdd5a.md (61ac45e30b4cb864ea7d82078da8c71a4c27e340), after one BLOCK round (stage-2/RUN.md still built stage-1; FIX by Builder A).
  It ran: shipped checks `--mode isolated` → highest contiguous stage 2, claimed stage 2; Tester suite in Docker with kill -9 restarts, 116/116; probes 154 + 86 + upgrade 13/13 (stage-1 export imported, 10 requests replayed byte for byte) + console walk 29/29 at 390/1280 px; simulator summaries equal VALUE.md.
- Tester coverage: every stage-2 and carried stage-1 clause mapped (factory/stage-2/REQMAP.md).
- Planted faults: 15/18 caught; 3 are shadowed by an earlier layer (unreachable over HTTP). Note for stage 3: h03/h04 (policy diff replay) survive CAP.6. No sent response changes, so this is not a requirement breach; CAP.6 should be strengthened.
- Value: shipped POLICY="start" (zero mark). Start: tuning mean 78.80 % (min 37.91 %), held-out mean 80.56 % (min 46.93 %) of Σprice; no broken day. Candidate (held orders take room until dropoff) won 15, tied 4, lost 1 held-out day (−0.15 %), so it was not shipped. A decision-identical faster policy_start (O3) is proven over 30 days and held for later stages.
- Limits (container, 5000/200/300): POST /orders p99 36.4 ms, max 327.5 ms; 50 in flight p99 114–151 ms, max 185 ms; restart 1.2 s (design-b.md).
- Rulings: 4 (R10–R13).
- Time: opened 2026-11-29T14:12+02:00, accepted 2026-11-29T14:57+02:00 (≈45 min).
- Provenance (evidence): every commit since 283600e carries a seat identity and touches only its author's paths; Tester email still lacks the owner prefix.
