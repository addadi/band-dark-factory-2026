# Stage 3 requirement map (Tester). Earlier maps (stage 1, stage 2) apply where not superseded (stage-3/checks/SUPERSEDED.md).
| Clause (stage-3.md) | Label | Checks |
|---|---|---|
| Traffic: table validation (>=1 entry, first from 0, strictly rising, spb integer 5..120, no extra fields) | explicit | TRF.1 |
| Traffic: promised_by uses the rate at ready_at; default 20 s/block | explicit | TRF.2, TRF.3, S6.1/S6.2 |
| Traffic: whole trip takes the rate at departure (eta, driver arrival) | explicit | ETA.1, ETA.2 |
| Traffic: courier share counts blocks, not seconds | explicit | TRF.4 |
| Shifts: validation, record `shift`, null without | explicit | SHF.1, SHF.2 |
| Shifts: dispatch only to a courier on shift (start <= at < end); R14 at T | explicit/R14 | SHF.3, SHF.5, monitor (every dispatch) |
| Shifts: courier keeps its orders after shift end | explicit | SHF.4 |
| Invariant 4 counts only on-shift couriers | explicit | monitor (every response), SHF.3 |
| Scheduled orders: scheduled_for >= at + prep else 422 (body step), ready_at = scheduled_for, promised_by from ready_at, shape | explicit | SCH.1-SCH.5 |
| Late reports: stale only if at < courier's previous report or picked_up at < dispatched_at; equal accepted (R16); before state checks | explicit/R16 | LATE.3, S3.2, REP.5 |
| Late reports: effect at own at, location, max at not lowered | explicit | LATE.1 |
| Late reports: dispatches at the highest at | explicit | LATE.2 |
| Late reports: value from delivered_at even after counted undelivered; ledger in accept order; as_of | explicit | LATE.4, LATE.5, LATE.6 |
| eta: model (departure when/where set out, travel at departure rate, wait for ready_at, no stop before highest at); null unless dispatched/picked_up and under as_of | explicit/R15 | ETA.1, ETA.2, ETA.3, SCH.5, monitor |
| Upgrades: import of any earlier export (v1, v2): shapes, capacity, no shift/schedule, 20 s/block, byte-for-byte replay, day continues | explicit | UPG.1-UPG.4 |
| Console: `courier-{id}-shift` as `start-end`, empty without | explicit | CON.3 (Playwright) |
| RUN.md builds stage 3 | explicit (§2) | RUN.1, run_docker.sh |
| Restart keeps state incl. policy plans | explicit (§2) | S2.1, S2.2, CAP.6 |
| A starting policy (3 changes) | not a requirement | S12.1 simulator days at stage 3; value yardstick = Optimizer |
