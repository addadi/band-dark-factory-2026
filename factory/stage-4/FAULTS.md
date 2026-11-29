# Stage 4 planted faults

Judged: app at VERIFY revision f5e577da2fee008c0e70279688f4b49703d552b3 (app/Dockerfile/RUN.md identical to 2b7cb68 where the first batch ran; selector POLICY=start). Judge: Tester suite 51e8c34 (sections CAN CAP CAPA ETA GRD HIS LATE OFF PAY PST REP S2–S11 SCH SHF TRF TWO UND UPG; S12 and CON left out for speed) via audit/faultrun.sh. Patterns: audit/faults.json.

| id | rank | clause | fault | result | first failing test |
|---|---|---|---|---|---|
| m01 | 1 | §Cancellations | cancel allowed in any status | detected | FAIL CAN.2-too-late [explicit] |
| m02 | 2 | §Cancellations | cancelled_at not recorded | detected | FAIL CAN.1-cancel-placed [explicit] |
| m03 | 3 | §Two-restaurant money | second restaurant rounds up | detected | FAIL TWO.6-hand-example-money [explicit] |
| m04 | 4 | §Two-restaurant promise | promise ready ignores the second restaurant's ready time | detected | FAIL TWO.2-fields-and-promise [explicit] |
| m05 | 5 | §Two-restaurant promise | promise omits the second leg | detected | FAIL TWO.2-fields-and-promise [explicit] |
| m06 | 6 | §Two-restaurant reports | second pickup refused at second_ready_at | detected | FAIL TWO.4-reports [explicit] |
| m07 | 7 | §Offline | offline returns orders with a pickup made | detected | FAIL OFF.5-keeps-picked-up-orders [explicit] |
| m08 | 8 | §Offline | offline flag not set | detected | FAIL OFF.2-offline-effect-and-second [explicit] |
| m09 | 9 | §Offline | dispatch may name an offline courier | detected | FAIL OFF.3-no-dispatch-to-offline [explicit] |
| m10 | 10 | §Offline | offline/undo may be late | detected | FAIL OFF.2-offline-effect-and-second [explicit] |
| m11 | 11 | §Undo | undo refusal wrong_state dropped | detected | FAIL UND.1-refusals-order [explicit] |
| m12 | 12 | §Undo | undo leaves the pay in place | detected | FAIL UND.3-undo-delivered [explicit] |
| m13 | 13 | §Undo | undo does not restore the location | detected | FAIL UND.3-undo-delivered [explicit] |
| m14 | 14 | §Undo | undo of a delivery keeps the ledger entry | detected | FAIL UND.3-undo-delivered [explicit] |
| m15 | 15 | §Undo | undo of a delivery keeps delivered_count | detected | FAIL UND.3-undo-delivered [explicit] |
| m16 | 16 | §Undo | undo does not return orders dispatched since | detected | FAIL UND.5-orders-dispatched-since-return [explicit] |
| m17 | 17 | §Undo/as_of | undone stop stays in the history (as_of) | detected | FAIL HIS.2-undo-never-made [explicit] |
| m18 | 18 | §Undo/eta | undo does not reset the departure | SURVIVED |  |
| m19 | 19 | §Late reports | second pickup not bounded by dispatched_at | SURVIVED |  |
| m20 | 20 | §as_of | replay ignores `returned` | detected | FAIL HIS.1-offline-return-and-cancel [explicit] |
| m21 | 21 | §as_of | replay ignores cancellations | detected | FAIL HIS.1-offline-return-and-cancel [explicit] |
| m22 | 22 | §as_of | replay: picked_up before both pickups | detected | FAIL HIS.3-rich-day [explicit] |
| m23 | 23 | §Upgrades R18 | upgrade: no earlier report -> wrong previous location | detected | FAIL UPG.7-undo-and-cancel-after-import [explicit] |
| m24 | 24 | §Upgrades | upgrade: dispatched_since boundary | SURVIVED |  |
| m25 | 25 | §Upgrades | upgrade: pay delta not derived | SURVIVED |  |
| m26 | 26 | §Two-restaurant status | (equiv) offline returns by delivered state | detected | FAIL OFF.5-keeps-picked-up-orders [explicit] |

Stage-3 survivors re-planted on the stage-4 code (the Tester's new tests):

| k04 | 4 | §Shifts | on shift at end second | detected | FAIL SHF.6-end-second-not-on-shift [explicit] |
| k13 | 13 | R15 | departure reset on every response (route change keeping first stop) | detected | FAIL ETA.4-departure-kept-on-append [explicit] |
| k18 | 18 | §Upgrades | v2 upgrade ignores last report for departure | detected | FAIL UPG.4-day-continues-after-stage2-import [explicit] |
| k06 | 1 | R14 | dispatch ignores shift at dispatch time T (late report) | detected | FAIL SHF.7-late-report-dispatch-time-off-shift [explicit] |

## Result
26 faults: 22 detected by the suite (m23 only by the suite, not by my `upgrade_probe4.py`); 1 equivalent; 3 gaps. Stage-3 survivors k04, k06, k13, k18: 4/4 detected now.

## Survivors (shipped code is correct on all of them; behaviours the suite does not cover)
- **m19 (§Late reports, "A late `second_picked_up` follows the stage-3 rules for a late `picked_up`"):** a `second_picked_up` with `at` lower than the order's `dispatched_at` must be `409 stale_time`. Fault (bound only for `picked_up`) survives the suite and my probes. Verified by reading the shipped branch: `ev in ("picked_up", "second_picked_up")`.
- **m24 (§Upgrades, undo after import):** `dispatched_since` derived with `>= report.at` vs `>`: an order dispatched in the response to the report itself (same `at`) must go back to `placed` when the report is undone after an import of a v1–v3 document.
- **m25 (§Upgrades, undo after import):** the derived `pay` delta of the last stop report: undo after an import must take the pay share off the orders that were on board. Caught by `audit/pay_after_upgrade.py` (stage-3 build, 2 orders on board, delivery exported, undo after import, ledger equals the no-import run: SAME on the shipped code, DIFFERENT on the fault), not by the suite.
- **m18 (equivalent):** "undo does not reset the departure" — the report-path departure rule in `run_dispatch` already sets depart_at/from for the reporter at T from the restored location; no behaviour differs.
