# Stage 2 rulings (stage-1 R1–R9 still apply)

R10 — Routes, "Each item replaces one courier's route" / "When a response gives it a route, it leaves". Basis: `implied` — a dispatch changes a route, and the courier app acts on routes it is given. Outcome: a response carries one `routes` item for every courier whose route at the end of the response differs from its route before the request (every dispatched courier, every re-routed courier, the reporting courier), in `courier_id` order; never an unchanged courier.

R11 — Reading the past, `as_of` form. Basis: `explicit` "an integer from 0 to the highest accepted at. Anything else is 422" → the query value is a plain decimal integer string (no sign, no spaces, no fraction); a customer reading its own order may use `as_of` too (the parameter belongs to the endpoint, not to a role).

R12 — Upgrades, pay of an upgraded held order (DECISION NEEDED from Builder A). Basis: `explicit` — Shared travel pays legs as the courier travels them, and §11 says the import "behaves as the exporting one would have". After an upgrade, a picked-up courier stands at the restaurant, and its `delivered` report pays the leg restaurant→dropoff with n=1, which is 10×blocks, as in stage 1. Outcome: the upgrade sets pay 0 for every held order. The plan's earlier bullet (10×blocks pre-set) is superseded, because it would pay twice.
