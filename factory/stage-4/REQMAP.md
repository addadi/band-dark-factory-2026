# Stage 4 requirement map (Tester). Earlier maps apply where not superseded (stage-4/checks/SUPERSEDED.md).
| Clause (stage-4.md) | Label | Checks |
|---|---|---|
| Cancel: customer only, 404 other's order, Idempotency-Key, body {at}, stale before too_late | explicit | CAN.3 |
| Cancel placed -> cancelled, cancelled_at = at, 200 {order, dispatches, routes}; never dispatched; status=cancelled filter; summary.cancelled, accepted counts it | explicit | CAN.1, CAN.6, REP.* monitor |
| Cancel in any other status -> 409 too_late (incl. one pickup of two made, cancelled) | explicit | CAN.2 |
| Cancelled value 0 even if counted lost; not counted for invariant 4 | explicit | CAN.4, CAN.5, monitor |
| Offline: validation (no order_id), never late, second -> wrong_state, record `offline` | explicit | OFF.1, OFF.2 |
| Offline: unpicked held orders back to placed (null fields, stops leave), kept others, finish route, no dispatch to offline, invariant 4 excludes | explicit | OFF.3, OFF.4, OFF.5, monitor |
| Offline counts as an accepted report for late stop reports (R20) | implied R20 | OFF.6 |
| Undo: refusals order (wrong_state, wrong_order), never late | explicit | UND.1 |
| Undo: stop first again, field null/status, delivered held in place / ledger removed / count down / valued undelivered | explicit | UND.2, UND.3, UND.6 |
| Undo: pay taken off; location before the report; dispatched-since back to placed; set out at the undo's at, route starts with the stop | explicit | UND.2, UND.4, UND.5, monitor, ETA model |
| Undo/offline replay (§10) | explicit | UND.7 |
| Two restaurants: validation, fields, second_ready_at (+ scheduled), promise from max ready | explicit | TWO.1, TWO.2 |
| Two restaurants: three stops, either pickup order, reports (picked_up / second_picked_up, ready times, location, status), refusals | explicit | TWO.3, TWO.4, REP.7, monitor |
| Two restaurants: money split, ledger fields, restaurant_total, pay from first pickup, eta waits per restaurant | explicit | TWO.5, TWO.6, TWO.7 |
| Reports: events set, order_id rules | explicit | REP.6 |
| Reading the past across offline/undo/cancel/two restaurants (R19), as_of = replay of events; undone stop never made | explicit/R19 | HIS.1-HIS.3 (oracle = monitor event log) |
| Upgrades: any earlier export (v1/v2/v3): no cancel/second/offline, history and last report derived, byte-for-byte replay, undo/cancel after import (R18) | explicit/R18 | UPG.1-UPG.7 |
| Console: cancelled option, second_pickup route text, summary-cancelled | explicit | CON.1-CON.6 |
| Stage-3 survivors: shift end second (k04), R14 late-report boundary (k06), departure kept on append (k13), v2 departure (k18) | explicit | SHF.6, SHF.7, ETA.4, UPG.4 |
| Restart keeps policy state | explicit (§2) | CAP.6, S2.1, S2.2 |
| A starting policy (stage-4 changes) | not a requirement | S12.1 simulator days at stage 4; value = Optimizer |
