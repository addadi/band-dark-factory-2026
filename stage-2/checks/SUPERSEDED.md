# Stage 2 supersession list (Tester)
Each earlier clause the stage-2 text replaces, and the stage-1 tests that asserted it. Updated in one marked commit ("S2-supersede").

| Earlier clause (stage-1.md) | Replaced by (stage-2.md) | Tests asserted it | Update |
|---|---|---|---|
| §1.2 a courier carries at most one order | Capacity 2: holds at most `capacity` (default 1) | monitor, S6.14, S10.13 (audit_state) | monitor tracks `held` vs `capacity`; audit_state counts held orders |
| §1.3 dispatch names an *idle* courier | Capacity 3: names a courier holding fewer than its capacity | monitor | monitor checks `len(held) < capacity` at each dispatch |
| §1.4 "idle" | idle = holds no order | monitor, S7.9, S8.1, S9.8 | monitor: idle = holds nothing |
| §6 / §7 / §8 response bodies: `{order,dispatches}`, `{courier,dispatches}`, `{dispatches}` | each also carries `routes` | monitor shape checks | exact key sets now include `routes` |
| §7 courier record (5 fields) | record with `capacity`, `order_ids`, `route` (8 fields) | monitor, S4.3, S7.1, S7.2, S7.3, S11 snapshots | `COURIER_KEYS`, `crec()` helper |
| §7 table: report allowed when "to_pickup/to_dropoff for this order" | allowed when the stop is the first stop of the route | S7.2-S7.7 | assertions unchanged for capacity 1 (same outcomes); monitor now also asserts the first-stop rule on every accepted report |
| §7 refusals: wrong_order = "not this courier's current order" | wrong_order = "does not hold the order" | S7.5 | same outcomes with capacity 1; multi-order cases added (stage-2 files) |
| §7 last paragraph (courier app: one order) | Routes / "What the courier apps do" | drivers | `run_order` is unchanged for capacity-1 worlds; route-driven driver added |
| §7 `delivered` pay `10 × blocks` (§9 courier part) | `min(600 + pay, price − restaurant)`, shared travel | S9.1, S9.2 (capacity 1 => pay = 10 × blocks, so values unchanged) | none for capacity 1; shared pay tests added |
| §11 export is stage-1's format | version 2; stage-1 documents also importable | S11.* use the document opaquely | none; compat tests added |
| §6 GET /orders/{id}, §9 GET /summary (no query) | optional `as_of` | S3.5, S9.* | none (no `as_of` = unchanged) |
