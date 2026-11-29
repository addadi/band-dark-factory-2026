# Stage 4 rulings (R1–R17 still apply)

R18 — Undoing a report "The courier is located where it was before that report", for a report made before an import of an earlier-stage document. Basis: `silent` (earlier documents do not keep where a courier was before its last report) → derived, least-assumptive: the location of the courier's previous reported stop (latest earlier `picked_up_at`/`delivered_at` among the orders it carried); if it has no earlier report, the location of the undone stop itself. Pay deltas are recomputed from that leg (a leg with nothing on board paid nothing).

R19 — Reading the past across offline and undo. Basis: `implied` by "everything that happened at or before `as_of`, in the order it happened": an order sent back to `placed` by an offline or an undo reads as dispatched to its courier for an `as_of` between its dispatch and the return; the undone stop itself was never made (explicit). Implemented by replaying the order's event history.

R20 — `last_report_at` after `offline` and `undo`. Basis: `implied` — both are accepted reports ("one whose last report was `offline` or `undo`"), so a later late stop report is stale if its `at` is lower than theirs (R16 rule unchanged otherwise).
