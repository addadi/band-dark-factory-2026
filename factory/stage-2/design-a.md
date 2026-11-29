# Stage 2 — Builder A design (HTTP changes, export v2, upgrade, console)

Requirement: `challenges/dispatch/spec/stage-2.md` + `stage-1.md`. Contract: `factory/stage-2/PLAN.md` @283600e, R1–R11.

## Behaviours my slices own (incl. what no shipped check asks)
| id | clause | behaviour | label |
|---|---|---|---|
| A-20 | Capacity | reset courier `capacity` optional, int 1–4 (bool/float/str/null → 422); default 1 | explicit |
| A-21 | Courier record | `GET /couriers` ops only (customer/courier 403), `{"couriers":[...]}` in `courier_id` order | explicit |
| A-22 | Reading the past | `as_of` on `GET /orders/{id}` and `GET /summary` only: decimal digits, 0..max_at, given once; else 422, checked **after** the path id (unknown/other customer's order → 404 first); order placed after `as_of` → 404; customer may use it on own order (R11) | explicit/R11 |
| A-23 | Routes | order/report/tick responses carry core's `routes` unchanged; stored and replayed byte for byte (§10) | explicit |
| A-24 | §11 | export `version: 2`; import accepts v2 and a stage-1 v1 document (checksum verified); anything else 422, nothing changes | explicit |
| A-25 | Upgrades | v1 import: capacity 1, `order_ids` = held order, route `[pickup, dropoff]` (dispatched) / `[dropoff]` (picked up), pay 0 (DECISION NEEDED sent: contract said 10×blocks for picked up, which double-pays the leg), stored responses replayed exactly | explicit |
| A-26 | Console | `GET /console` text/html, inline only; every named `data-testid`; nothing of the day before a successful open; 401/403 → `console-error`, day cleared | explicit |

## Check order (unchanged pipeline, two additions)
token → role → path ids (order exists and is the customer's) → query (`as_of`, list params) / body (+ capacity) →
repeated key → stale_time → core. `as_of` > max_at is a query fault (422), evaluated under the lock with the current max_at.

## Export / import
- v2 document: `{"format":"dispatch-export","version":2,"state","idem","checksum"}`, same salt and canonical form as v1.
- v1 document: checksum verified exactly as stage 1 computed it (salt `dispatch-stage-1-export:`), then
  `upgrade.v1_to_v2(state_doc)` builds the stage-2 `to_doc` shape; idem records kept as they are (bodies are replayed
  through the same JSON encoder → same bytes as stage 1 sent).
- Policy state of a v1 document: `{"v1_queues": queues}`; the stage-2 policy adopts it (asked of the Optimizer).

## Console (A3)
Brief, three directions and the chosen one go in `factory/stage-2/design/DESIGN.md`; structural contract (exact
children of `couriers` and `orders`, exact text formats) is built and tested before styling.

## Evidence (rev 8362d9f49900a55873525365e1065965ad8d6452)
- `cd stage-2 && python3.12 -m unittest discover -s tests_a -t .` → Ran 45 tests OK (skipped=4: Playwright under python3.12)
- `/home/guy/src/tlv-buildathon-2026/.venv/bin/python -m unittest tests_a.test_console` → OK (3 tests, 390 and 1280 px)
- `tests_a/test_compat.py` → OK: accepted stage-1 build (git archive 5c2b1d3) → v1 export → stage-2 import; every earlier key byte for byte
- `checks/run.sh http://127.0.0.1:19257` with RESTART_CMD (kill -9 + start, stage-2) → run 108 passed 108 failed 0 skipped 0
- Shipped checks (host, under the lock, load 12.6): `stage 2: pass`, `stage 3: fail` (overshoot), `highest contiguous stage: 2`,
  `claimed stage: 2` — /var/tmp/band-v7/checks/builder-a-s2-8362d9f/report.json
