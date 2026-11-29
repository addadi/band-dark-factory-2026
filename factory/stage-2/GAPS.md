# Stage 2 gaps / readings (Tester)
- as_of query forms: only a plain decimal integer string is tested valid ("0", "250"); rejected: sign, space, fraction, exponent, hex, > highest at (R11). Leading zeros ("05") untested: silent.
- Reset `capacity` as `2.0` / `null`: silent; tested only 0, 5, -1, "2", 2.5, true, false, [], {} as 422.
- Which route/dispatch grouping the policy chooses is its own; tests assert structural rules (valid routes, capacity, on-its-way, pay model) and skip scenarios the policy does not reach (CAP.4, REP.*, GRD.1 skip when the policy dispatches differently).
- "On its way" after a response with an unchanged route: a routes item that repeats a courier's unchanged route is flagged (R10, implied).
- Same-key-different-path (§10) still unreachable over HTTP.
- Console visual design, layout and responsiveness: not tested (spec: team's choice); the Auditor screens them.
- Stage-1 documents: only the accepted build's export is used; hand-edited v1 documents (tamper) are covered by the checksum rule of stage 1 (S11.5), not re-tested on the v1 path.
