# Stage 1 requirement map (Tester) — requirement clause -> check ids in stage-1/checks/
Labels: explicit = blocking; implied = blocking once confirmed in a RULING (R#); assumption = never blocking.

| Clause | Label | Checks |
|---|---|---|
| §1.1 order dispatched at most once | explicit | monitor (every response), S6.14, S10.11, S10.13 |
| §1.2 courier carries at most one order | explicit | monitor, S6.14, S10.13 (audit_state) |
| §1.3 dispatch names idle courier + undispatched order | explicit | monitor, S7.9 |
| §1.4 no response leaves courier idle with order past promised_by | explicit (R2: acts at <=) | monitor, S7.9, S9.8, S8.1 |
| §1.5 split exactly once, parts sum | explicit | S9.1, S9.2, S9.10, S7.3 |
| §2 HTTP service, 1 s per call (10 s reset/import) | explicit | monitor on every call; S6.14, S10.13 |
| §2 50 in flight | explicit | S6.14, S10.13, S2.2 |
| §2 restart incl. kill -9, every sent response stays true | explicit | S2.1, S2.2 (run_docker.sh), S11 |
| §2 start to healthy 60 s | explicit | S2.1 (restart helper waits <= 60 s) |
| §2 data volume 300/200/5000, latency | explicit | measured by Builder B (design-b.md); S12.1 plays 40..300-order days |
| §3 at from request, stale_time, highest at only on 200/201 | explicit | S3.1-S3.6, S6.9 |
| §3 map travel formula | explicit | S6.1, S6.2 (promised_by) |
| §4 health, error shape, 422 classes, unknown path id 404 | explicit | S4.1, S4.7, S6.7, S7.8, S5.7, S5.8 |
| §4 check order token/may/ids/body/key/stale/state | explicit | S5.3, S5.8, S5.9, S10.9, S10.6, S3.2 |
| §4 reset: 204, replaces, invalid 422 no change, uniqueness | explicit | S4.2-S4.6 |
| §5 role table, 401, 403, other customer's order 404 | explicit | S5.1-S5.9 |
| §5 courier on another courier (known/unknown) 403 | implied R1 | S5.6 |
| §6 order fields, ready_at, promised_by, dispatched-in-response | explicit (R6) | S6.1-S6.5 |
| §6 refusal 409 no_capacity, nothing created | explicit | S6.6, S3.4, S10.5 |
| §6 validation (price 1000..100000, coords, unknown fields) | explicit | S6.7, S6.8 |
| §6 GET /orders ordering, limit, after, status, 422 | explicit | S6.10-S6.13 |
| §7 courier record, picked_up/delivered effects | explicit | S7.1-S7.3, S7.10 |
| §7 refusal order wrong_order > wrong_state > not_ready | explicit | S7.4-S7.7 |
| §8 dispatches only in the 3 responses, effect at `at`, no duplicates | explicit | monitor, S6.3, S7.9 |
| §9 split formula, ledger order/paging, summary, value table | explicit | S9.1-S9.9 |
| §10 key required 1..200, replay, reuse 409, scope, refusal replay, before stale | explicit | S10.1-S10.7, S10.10-S10.13 |
| §10 same body = parsed equality | implied R3 | S10.8 |
| §10 422 never stored; 401/403/404 never stored | implied R4 | S10.9 |
| §10 same key on a different path -> 409 | explicit | UNTESTED: no caller has two POST paths (GAPS.md) |
| §10 repeat recognised after restart | explicit | S2.1, S2.2 |
| §11 export/import, restore all, behave as exporter, invalid 422 no change | explicit | S11.1-S11.6 |
| §12 starting policy | not a requirement | S12.1 (simulator days: no rule broken); value yardstick = Optimizer |
