# Stage 4 — Builder A design and evidence (RUN.md, cancel endpoint, validation, export v4, history replay, upgrades, console)

Requirement: `challenges/dispatch/spec/stage-4.md` + stages 3, 2, 1. Contract: `factory/stage-4/PLAN.md` @fc326f3, R1–R20.

| id | clause | behaviour | label |
|---|---|---|---|
| A-40 | §2 / rule 3 | RUN.md builds and starts stage 4 (command run in Docker), names only this stage's folder | explicit |
| A-41 | Cancellations | `POST /orders/{id}/cancel` customer only; another customer's or unknown order 404 at the path step; body exactly {at}; §10 key; stale_time; core decides placed → 200 / too_late | explicit |
| A-42 | Offline / Undo | report events picked_up, second_picked_up, delivered, undo name an order_id; offline has none (422 if present) | explicit |
| A-43 | Two-restaurant orders | `second_restaurant_id` a known restaurant other than restaurant_id, else 422 | explicit |
| A-44 | Cancellations | `GET /orders?status=cancelled` | explicit |
| A-45 | Reading the past | history.py replays st.history (at ≤ as_of, list order; R19): returns, undone stop never made, cancelled (value 0; valued as it stood before a later cancel), two-restaurant status; totals over ledger entries delivered by then incl. second restaurant | explicit/R19 |
| A-46 | Upgrades | export v4; import v1–v4; v3_to_v4: no cancel/second restaurant/offline, history from timestamps, last_report per R18 (prev stop, recomputed leg pay, index, ledger, dispatched_since) | explicit/R18 |
| A-47 | Console | sixth option cancelled, summary-cancelled, `second_pickup o4` in routes | explicit |

## Evidence (rev 12744c0be9aae24af6526996e8dc986125683c67)
- `cd stage-4 && python3.12 -m unittest discover -s tests_a -t .` → Ran 66 OK (skipped=6: Playwright under python3.12)
- kickoff .venv `-m unittest tests_a.test_console` → OK; `tests_a/test_compat.py` → 3 OK (5c2b1d3, 2248b80, 903e78a)
- RUN.md command in Docker (/var/tmp/dx-builder-a/scripts/runmd4.sh): health 200, /console text/html, /couriers 401
- `checks/run.sh` with RESTART_CMD → run 170 passed 165 failed 5; the 5 are stage-3 expectations superseded by the
  stage-4 text (S6.12 status=cancelled, CON.1 sixth option, UPG.1/3/4 new order fields), reported to the Tester
- Shipped checks (host, under the lock, load 11.0): `stage 4: pass`, `highest contiguous stage: 4`, `claimed stage: 4`
  — /var/tmp/band-v7/checks/builder-a-s4-12744c0/report.json
