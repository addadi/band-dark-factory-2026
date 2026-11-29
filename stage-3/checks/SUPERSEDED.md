# Stage 3 supersession list (Tester) — each earlier clause the stage-3 text replaces and the tests asserting it
Marked commit "S3-supersede". Stage-1/2 lists remain in the history (stage-2/checks/SUPERSEDED.md).

| Earlier clause | Replaced by (stage-3.md) | Tests asserted it | Update |
|---|---|---|---|
| §3 travel_seconds(a,b) = 20 x blocks | rate(t) x blocks, traffic table; default 20 | S6.1/S6.2 (promised_by), Driver arrival | default traffic gives the same numbers; Driver uses the rate at leave time; traffic tests added |
| §6 promised_by uses 20/block | rate at ready_at | S6.1, S6.2 | unchanged under default traffic; TRF tests added |
| §3 / §4 report `stale_time` = at < highest accepted at | report stale only if at < the courier's previous accepted report, or picked_up at < order.dispatched_at (late reports) | S3.2 (report line), REP.5 | S3.2: unknown order is wrong_order; REP.5: at 50 -> not_ready |
| §8 / Routes: dispatches are made at the request's `at` | dispatches in a (late) report's response are made at the highest accepted at | monitor dispatched_at check (orders only) | monitor: T = max(highest at, at); no change for orders/ticks |
| §1.3 dispatch to a courier with room | also on shift at the request's at (R14: and at T) | monitor | monitor checks shift at `at` and at T |
| §1.4 / Invariant 4 | counts only couriers on shift | monitor, GRD.1, S8.1 | monitor: idle on-shift couriers only, strict promised_by < T |
| §6 order object (13 fields) | + scheduled_for, + eta (15 fields) | monitor, S6.* shape checks | ORDER_KEYS; eta int for dispatched/picked_up, else null; null under as_of (exp_order) |
| §7 courier record (8 fields) | + shift | monitor, crec(), CAP.1, CAPA.2/3, UPG | COURIER_KEYS, crec(shift=) |
| §7 courier app: leaves at the dispatch's `at` | leaves when the response that sent it was made (T) | Driver, UPG.2 | Driver/leave tracking uses the highest accepted at |
| Stage-2 upgrades: import of a stage-1 document | any earlier stage (v1, v2) | UPG.1, UPG.2 | extended for stage-2 builds in the A2 batch; imported orders now carry scheduled_for/eta |
| §11 export v2 | v3 (opaque to the tests) | S11.* | none |
| RUN.md of stage-2 | rewritten for stage 3 | none before | RUN.1 added |
