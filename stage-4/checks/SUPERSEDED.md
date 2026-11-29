# Stage 4 supersession list (Tester) — each earlier clause the stage-4 text replaces and the tests asserting it
Marked commit "S4-supersede". Earlier lists: stage-2/checks, stage-3/checks SUPERSEDED.md.

| Earlier clause | Replaced by (stage-4.md) | Tests asserted it | Update |
|---|---|---|---|
| §6 order statuses (4) / order object 15 fields | + `cancelled` status; + cancelled_at, second_restaurant_id, second_ready_at, second_picked_up_at (19 fields) | monitor, S6.*, SCH.5 | ORDER_KEYS; cancelled_at int iff cancelled; second_* null for one-restaurant orders; picked_up needs both pickups |
| §7 courier record (9 fields) | + `offline` (boolean) | monitor, crec(), CAP.*, CAPA.*, UPG | COURIER_KEYS, crec(offline=) |
| Routes: stops pickup/dropoff; status to_pickup when first stop is a pickup | stops may be `second_pickup`; to_pickup for either pickup | monitor route model, Driver | monitor/Driver handle second_pickup (wait for second_ready_at, on board from first pickup of either kind) |
| §7 report events picked_up/delivered | + second_picked_up, offline, undo | monitor, Driver | monitor models offline/undo/last report; Svc.offline/undo/cancel helpers |
| Invariant 1: dispatched at most once | at most one courier at a time; a dispatch names a `placed` order (returns to placed after offline/undo) | monitor (dispatch of a non-placed order) | monitor: order must be `placed` (also after return) |
| Invariant 3/4 (§1) | an offline courier is never dispatched; invariant 4 does not count offline couriers or cancelled orders | monitor | monitor: eligible idle = on shift, not offline, holds nothing |
| §9 ledger entry (7 fields) | + second_restaurant_id, second_restaurant (null/0) | S9.1, S9.2, PAY.* check_ledger | LEDGER_KEYS; restaurants split floor(70%), second = half |
| §9 summary (7 fields); `accepted` | + `cancelled`; accepted still counts cancelled | S3.5, S4.3, PST.2, exp_summary | SUMMARY_KEYS; exp_summary cancelled/value 0 |
| §9 value of an accepted order | cancelled -> 0, even if already counted lost | exp_summary | model |
| Stage-2 as_of order/summary from fields | replay of the event history (offline/undo/cancel: R19) | PST.1, PST.2, PST.6, LATE.6 | exp_order/exp_summary extended; history-based A2 tests added |
| Stage-3 "Upgrades: any earlier stage" | + stage-3 documents; adds history/last_report derivation | UPG.1-4 | extended in the A3 batch |
| §10/§4 error codes | + `too_late` | monitor | ERR_CODES |
