# Stage 1 planted faults (light run)

Judged code: revision 2a0007b441961d85e719e31cadb490fad0f84d9c (stage-1/app identical to 820bc3977720515ead641452a5ada2e296018496 except app/policy_start.py). Suite: Tester's committed suite, sections S2 S3 S4 S5 S6 S7 S9 S10 S11 (S12 excluded for speed) via audit/faultrun.sh. Faults are planted on throwaway copies in /var/tmp/dx-auditor/faults/.

| id | rank | clause | fault | result | first failing test |
|---|---|---|---|---|---|
| f01 | 1 | §1.4/R2 | guard acts on promised_by < at (equality missed) | SURVIVED |  |
| f02 | 2 | §1.1-1.3 | run_dispatch no longer drops a repeated courier/order (defence in depth; reachable only through a faulty policy) | SURVIVED |  |
| f03 | 3 | §3 | stale test refuses equal at | detected | FAIL S6.1-order-fields [explicit] |
| f04 | 4 | §10 | same key + other body replays instead of 409 | detected | FAIL S10.3-key-reuse-409 [explicit] |
| f05 | 5 | §10 | idempotency key global, not caller-scoped | detected | FAIL S10.1-key-required [explicit] |
| f06 | 6 | §2/§10 | journal replay on start drops idempotency records | detected | FAIL S2.1-restart-keeps-state [explicit] |
| f07 | 7 | §9 | split: courier cap min() dropped | detected | FAIL S9.2-split-table [explicit] |
| f08 | 8 | §9 | value: late==1800 treated as very late | detected | FAIL S9.6-value-late [explicit] |
| f09 | 9 | §7 | picked_up refused at at == ready_at | detected | FAIL S6.12-list-status [explicit] |
| f10 | 10 | §7 | wrong_state never raised | detected | FAIL S10.7-state-refusal-and-200-replay [explicit] |
| f11 | 11 | §11 | import skips checksum verification | detected | FAIL S11.5-import-invalid-422 [explicit] |
| f12 | 12 | §5/R1 | courier may read/report for another courier | detected | FAIL S5.6-courier-other-courier [implied] |
| f13 | 13 | §6 | promised_by margin 600 instead of 900 | detected | FAIL S6.1-order-fields [explicit] |
| f14 | 14 | §9 | ledger has_more off by one | SURVIVED |  |
| f15 | 15 | §7/§8 | delivered response never dispatches (guard/policy skipped on delivered) | detected | FAIL S7.9-delivered-dispatches-same-response [explicit] |
| f16 | 16 | §6 | orders has_more never true / limit ignored | detected | FAIL S6.10-list-order-paging [explicit] |
| f17 | 17 | §3 | order acceptance does not raise highest at | detected | FAIL S3.1-stale-order [explicit] |

catch rate: 14/17 (invalid excluded)

## Survivors
- f01 (§1.4, R2): at `at == promised_by` an idle courier is left idle while an accepted order queued behind another courier stays `placed`. Behaviour the suite must cover: courier A busy with a queued order o2, courier B idle with an empty queue; a tick at exactly `promised_by(o2)` must dispatch o2 to B in that response (and, ideally, a tick one second before need not).
- f14 (§9): `GET /ledger` with `limit` equal to the number of entries (and `after` the second-to-last entry with `limit=1`) must return `has_more: false`; the fault answers `true` on an exactly-full last page.
- f02 (§1.1–1.3): the dispatch filter in `run_dispatch` is defence in depth; no black-box behaviour reaches it with a correct policy — judged equivalent for `policy_start`; to be revisited with `policy_opt` (Optimizer's pairs).

## Re-run after R9 (checks commit a1053db8c394791e223784e54c0bf59a8e00a770, sections S8 S9)
| id | result | first failing test |
|---|---|---|
| f01 | detected | S8.1-guard-at-promised-by |
| f14 | detected | S9.11-ledger-has-more-boundary |

Catch rate now 16/17; f02 remains an equivalent-for-`policy_start` survivor, to be rechecked once `policy_opt` is committed.
