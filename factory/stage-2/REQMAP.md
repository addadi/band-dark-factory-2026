# Stage 2 requirement map (Tester). Stage-1 map (factory/stage-1/REQMAP.md) still applies where not superseded (stage-2/checks/SUPERSEDED.md).
Labels: explicit = blocking; implied = blocking once confirmed by RULING.

| Clause (stage-2.md) | Label | Checks |
|---|---|---|
| Capacity: reset `capacity` 1..4, default 1; invalid 422, nothing changes | explicit | CAPA.1, CAP.1 |
| Capacity 2/3: holds at most capacity; dispatch only to a courier with room; idle = holds nothing | explicit | monitor (every dispatch), CAP.2, CAP.3, CAP.5 |
| Invariant 4 / §1.4 unchanged (R2 at <=) | explicit/R2 | monitor, GRD.1, S8.1 |
| Routes: exact stops, pickup before dropoff, dispatch appends, several dispatches per courier, never an order twice | explicit | monitor (every response), CAP.4 |
| Routes: `routes` in every 200/201 of order/report/tick, one item per courier at most, valid, applied after dispatches | explicit | monitor, CAPA.4 |
| Routes: courier on its way keeps its next stop (own report may reorder) | explicit | monitor (before/after model), CAP.4 |
| R10 routes item for every changed courier, never an unchanged one | implied R10 | monitor |
| Reports: allowed when the stop is the first stop; picked_up needs at >= ready_at; stop leaves the route | explicit | REP.2, REP.3, REP.4, monitor |
| Reports refusals in order wrong_order > wrong_state > not_ready, changing nothing | explicit | REP.1-REP.3, S7.5-S7.7 |
| Report response {courier, dispatches, routes}, courier shown as the response leaves it | explicit | monitor, CAPA.4 |
| Courier record fields, order_ids in dispatch order, route, status/order_id derived | explicit | monitor (GET vs model), CAP.1, CAP.4, CAPA.2, CAPA.3 |
| GET /couriers (ops), courier_id order, 401/403 | explicit | CAPA.2 |
| Shared travel pay: leg blocks, floor(10*blocks/n) over orders on board, empty trip pays nothing, cap | explicit | PAY.1-PAY.5 (independent leg model) |
| Reading the past: as_of on order and summary; semantics at or before T; 404 before placed; summary value as of | explicit | PST.1, PST.2, PST.3, PST.5 |
| as_of 0..highest at, otherwise 422, checked after the path id | explicit/R11 | PST.4 |
| History survives import/restart | explicit | PST.6, S2.1 |
| Upgrades: import a stage-1 export, capacity 1, day continues, earlier responses repeat exactly | explicit | UPG.1, UPG.2 (accepted stage-1 build run from git archive) |
| Upgrade pay of held orders (R12: paid once) | explicit R12 | UPG.2 |
| Console: served by the service, nothing from another host, no day before open | explicit | CON.1 |
| Console: wrong token -> console-error, no day; cleared after a good session | explicit | CON.2 |
| Console: summary fields, couriers rows (status, load, route text), orders (first 50, filter, status, courier), refresh keeps token and filter | explicit | CON.3-CON.5 |
| A starting policy (plan of stops) | not a requirement | S12.1 simulator days at stage 2; value yardstick = Optimizer |
| Stage-1 requirements | explicit | S3-S12 suites kept (updated per SUPERSEDED.md) |
