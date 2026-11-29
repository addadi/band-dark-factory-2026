# Stage 4 gaps / readings (Tester)
- Undo re-planning (starting policy): returned orders may be dispatched again by the same response; tests accept "placed or dispatched at the undo's at" (UND.5), not a particular courier.
- Undo with an earlier stop report: R18 says previous reported stop; only the "no earlier report" case is tested over an imported document (UPG.7); with real earlier reports the location is checked by the monitor model (UND.2/3).
- "Delivered order held again in its place in order_ids": checked when the courier held two orders (UND.3); positions beyond that are the monitor's model (order_ids vs held list).
- Offline "sent only when idle or right after a stop report": tests also send it with held-unpicked orders (OFF.4) because the service must handle it (returned orders), not because the app does.
- Second pickup `at` late reports follow stage-3 rules: covered by the generic stale rule via the monitor; no dedicated second_picked_up late test.
- as_of for second_picked_up_at null after as_of: covered by the HIS replay oracle on the rich day when a two-restaurant order is present (policy dependent; skips are not silent: the day always includes two-restaurant orders).
