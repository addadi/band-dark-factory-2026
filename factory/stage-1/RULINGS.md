# Stage 1 rulings

R1 — §5/§4 check order, courier reading another courier. Basis: `implied` — "what the caller may do" is checked before "the ids in the path", and a courier may read only its own record. Outcome: a courier token on `GET /couriers/{other id}` (known or unknown) is `403 forbidden`; a customer on another customer's order (or an unknown order) is `404 not_found` (§5 explicit).

R2 — §1.4 "past its promised_by". Basis: `silent` on equality → least-assumptive: the guard acts when `promised_by <= at` (dispatching at equality never breaks the rule; waiting might be read as breaking it).

R3 — §10 "same body". Basis: `implied` — a body is JSON, so equality is of the parsed value (canonical JSON, keys sorted), not of the bytes.

R4 — §10 which first responses are stored. Basis: `implied` from the check order (§4: the repeated key is checked after the body and before `stale_time`). Outcome: every response produced from that step on is stored and replayed (`409 stale_time`, `wrong_order`, `wrong_state`, `not_ready`, `no_capacity`, `200`, `201`); `401/403/404/422` are never stored.

R5 — §6 order ids. Basis: `silent` → `o` + 6-digit zero-padded sequence, so string order equals creation order.
