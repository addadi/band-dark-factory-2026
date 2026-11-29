# Stage 3 rulings (R1–R13 still apply)

R14 — Shifts "A dispatch names a courier who is on shift at the request's `at`" against Late reports "Dispatches in its response are made at the highest accepted `at`". Basis: `conflict` for a late report whose `at` and the highest accepted `at` fall on two sides of a shift boundary → least-assumptive: a courier may be dispatched only if it is on shift at both the request's `at` and the dispatch time `T` (for every other request the two are equal); §1.4 counts an idle courier only when it is eligible in that sense.

R15 — Delivery estimates "when and where it set out for it". Basis: `implied` — a courier sets out for its first stop when a response leaves it with that stop as a new first stop (an idle courier given a route; a courier after its own report, at `T`); a later response that keeps the first stop does not change the departure.

R16 — Late reports "lower than the `at` of the courier's previous accepted report". Basis: `explicit`; equality is not lower → an equal `at` is accepted. The courier's first report has no previous report; only the `dispatched_at` bound applies to `picked_up`.
