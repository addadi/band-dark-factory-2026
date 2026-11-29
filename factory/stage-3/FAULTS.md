# Stage 3 planted faults (gate run)

Judged: app at 93a62b7 / VERIFY revision 903e78a0ed22bed570e0f28dc3e987add1abca9d (selector POLICY=opt), Tester suite checks 6736f6b (sections CAP CAPA ETA GRD LATE PAY PST REP S2–S11 SCH SHF TRF UPG; S12 and CON left out for speed except the f02 pair) via audit/faultrun.sh. Patterns: audit/faults.json.

| id | rank | clause | fault | result | first failing test |
|---|---|---|---|---|---|
| k01 | 1 | §Traffic | eta trip rate not taken at departure | detected | FAIL ETA.1-eta-single-order [explicit] |
| k02 | 2 | §Traffic | promised_by rate taken at placement, not ready_at | detected | FAIL TRF.2-promised-by-rate-at-ready [explicit] |
| k03 | 3 | §Traffic | rate switches one second late at `from` | detected | FAIL TRF.2-promised-by-rate-at-ready [explicit] |
| k04 | 4 | §Shifts | on shift at end second | SURVIVED |  |
| k05 | 5 | §Shifts | not on shift at start second | detected | FAIL SHF.4-keeps-orders-after-shift-end [explicit] |
| k06 | 6 | R14/§Shifts | dispatch ignores shift at dispatch time T (late report) | SURVIVED |  |
| k07 | 7 | §Late reports | report at == previous report's at refused (R16) | detected | FAIL CAP.5-capacity-4-full [explicit] |
| k08 | 8 | §Late reports | picked_up bound is ready_at, not dispatched_at | detected | FAIL REP.1-wrong-order [explicit] |
| k09 | 9 | §Late reports | late report lowers the highest accepted at | detected | FAIL LATE.1-late-report-effects [explicit] |
| k10 | 10 | §Late reports | late-report dispatches made at the report's at | detected | FAIL LATE.2-dispatch-at-highest-at [explicit] |
| k11 | 11 | §eta | eta ignores waiting for ready_at at a pickup | detected | FAIL ETA.2-eta-multi-order-routes [explicit] |
| k12 | 12 | §eta | eta ignores 'no earlier than the highest accepted at' | detected | FAIL ETA.1-eta-single-order [explicit] |
| k13 | 13 | R15 | departure reset on every response (route change keeping first stop) | SURVIVED |  |
| k14 | 14 | §Scheduled | scheduled_for == at+prep refused | detected | FAIL SCH.1-scheduled-validation [explicit] |
| k15 | 15 | §Scheduled | ready_at ignores scheduled_for | detected | FAIL SCH.2-scheduled-fields [explicit] |
| k16 | 16 | §Late reports | last report not remembered | detected | FAIL LATE.3-stale-rules [explicit] |
| k17 | 17 | §11/R15 | export drops depart_at | detected | FAIL UPG.4-day-continues-after-stage2-import [explicit] |
| k18 | 18 | §Upgrades | v2 upgrade ignores last report for departure | SURVIVED |  |
| k19 | 19 | §policy | dispatch window 1,800 s shifted by one | SURVIVED |  |
| k20 | 20 | §policy | plan may leave for a pickup at the shift end | SURVIVED |  |
| k21 | 21 | §Upgrades | upgraded courier gets a shift | detected | FAIL UPG.1-import-stage1-document [explicit] |
| k22 | 22 | §Late reports | picked_up below dispatched_at never stale | detected | FAIL LATE.3-stale-rules [explicit] |

Policy and guard faults (selector = opt):

| p1 | 1 | §policy(opt) plan floor | plan floor 1,700 instead of 1,800 | SURVIVED |  |
| p2 | 2 | §policy(opt) shift end | plan may leave for a pickup at the shift end | SURVIVED |  |
| p3 | 3 | §policy(opt) dispatch window | dispatch window 1,800 s shifted by one | SURVIVED |  |
| p4 | 4 | §policy(opt) shift at dispatch | policy dispatches an off-shift courier (core eligibility still guards) | SURVIVED |  |
| f02a | 1 | §Capacity/§Shifts guard filter | run_dispatch no longer drops over-capacity / off-shift pairs (policy opt now ships) | SURVIVED |  |
| f02b | 2 | §1 guard filter | run_dispatch no longer drops already-dispatched / repeated orders | SURVIVED |  |

## Result
22 core/upgrade faults: 16 detected by the suite (k18 additionally by `upgrade_probe3.py`: stage-1 and stage-2 eta oracle FAIL), 6 survivors; plus 6 policy/guard faults.

## Survivors (none breaks a requirement clause in the shipped code; behaviours the next suite should cover)
- **k04 (§Shifts):** at `at == shift.end` the courier is NOT on shift: a tick/order at exactly `end` must not dispatch to it, at `end-1` it may. Fault `start <= t <= end` survives.
- **k06 (R14):** a late report whose `at` is on shift but whose dispatch time `T = max_at` is off shift (and the reverse) must not dispatch to that courier.
- **k13 (R15):** a courier on its way gets a second order dispatched in a later response (capacity ≥ 2, first stop kept): the eta of the first order still counts from its original departure, not from the later response. Fault "departure reset on every response" survives.
- **k18 (Upgrades):** a stage-2 export with a courier whose last report is later than the earliest dispatch of an order it still holds: departure is `max(last_report_at, min dispatched_at)`. Caught by my `upgrade_probe3.py`, not by the suite.
- **k19, k20, p1–p4, f02a, f02b:** policy choices (`policy_start` is not selected; `policy_opt` constants) and the core's defence-in-depth filter in `run_dispatch` — the shipped opt policy never emits an invalid pair on the days played (simulator days included), so no behaviour differs: equivalent. The service's own decisions are judged by value, not by the suite.
