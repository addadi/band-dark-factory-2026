# Stage 1 rulings

R1 — §5/§4 check order, courier reading another courier. Basis: `implied` — "what the caller may do" is checked before "the ids in the path", and a courier may read only its own record. Outcome: a courier token on `GET /couriers/{other id}` (known or unknown) is `403 forbidden`; a customer on another customer's order (or an unknown order) is `404 not_found` (§5 explicit).

R2 — §1.4 "past its promised_by". Basis: `silent` on equality → least-assumptive: the guard acts when `promised_by <= at` (dispatching at equality never breaks the rule; waiting might be read as breaking it).

R3 — §10 "same body". Basis: `implied` — a body is JSON, so equality is of the parsed value (canonical JSON, keys sorted), not of the bytes.

R4 — §10 which first responses are stored. Basis: `implied` from the check order (§4: the repeated key is checked after the body and before `stale_time`). Outcome: every response produced from that step on is stored and replayed (`409 stale_time`, `wrong_order`, `wrong_state`, `not_ready`, `no_capacity`, `200`, `201`); `401/403/404/422` are never stored.

R5 — §6 order ids. Basis: `silent` → `o` + 6-digit zero-padded sequence, so string order equals creation order.

R6 — §6/§8 a 201 that dispatches its own new order. Basis: `explicit` §6 "If this response dispatches the order itself, the order in it already shows `dispatched`". Outcome: the order created by a `POST /orders` response is a known, accepted, undispatched order for that response's own `dispatches`; a check that rejects it is a check defect, and the Tester fixes it (reported by Builder B against `stage-1/checks/lib.py` at 089df13d76b223e7c6b9d87133b09b91a6db9c18).

R7 — §12 slice B3. Basis: `explicit` §12 "It is a starting point, not a requirement." Outcome: B3 holds no slice gate of its own; the Tester's PASS of the suite at a revision that runs `POLICY = "start"` covers it. Its value is the Optimizer's zero mark (VALUE.md), which is evidence, not a gate.

R8 — §2 "Per-request timeout 1 s" against the plan's own budget (DECISION NEEDED from Builder B, B4 at 8f93a3bf8dc4d29978bcab13b16d2e86f2bb0644). Basis: `explicit` — the stated limit is 1 s; the 100 ms concurrent target was the Lead's own budget, not a requirement. Outcome: plan budget amended (PLAN.md): under 50 in flight every request p99 ≤ 250 ms, max ≤ 500 ms. B4's numbers (p99 145–175 ms, max 210 ms concurrent; sequential max 440 ms; restart 2.8 s) are inside it; B4 is done. More journal tuning goes to factory/FOLLOWUPS.md and does not hold the stage. Any policy the Optimizer switches on must keep its slowest request under 500 ms.

R9 — fault survivors (Auditor FAULTS.md at 64ea9ad9ef24e58690af09a9f7ad49e567b7c31b). Outcome: the Tester is authorized to add (1) §1.4 under R2: courier A busy with o2 queued behind its order, courier B idle; a tick at `at == promised_by(o2)` dispatches o2 in that response; (2) §9/§6 explicit `has_more`: `GET /ledger` with `limit` equal to the entry count, and `limit=1` after the second-to-last entry, both give `has_more: false` (also the same on `GET /orders`). Survivor (3), the guard filter being redundant under policy_start, is equivalent behaviour: no test, revisit when a policy that can propose invalid pairs is switched on.
