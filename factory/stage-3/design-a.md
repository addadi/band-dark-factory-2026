# Stage 3 — Builder A design and evidence (RUN.md, validation, late-report stale routing, export v3, upgrades, console)

Requirement: `challenges/dispatch/spec/stage-3.md` + stage 2 + stage 1. Contract: `factory/stage-3/PLAN.md` @cc3aa9d, R1–R16.

| id | clause | behaviour | label |
|---|---|---|---|
| A-30 | §2 / rule 2 | RUN.md builds and starts stage 3 (command run in Docker), names only this stage's folder | explicit |
| A-31 | Traffic | reset `traffic` optional: non-empty list of exactly {from, seconds_per_block}; first from 0; strictly rising; spb int 5..120 | explicit |
| A-32 | Shifts | courier `shift` optional: exactly {start, end} integers, 0 ≤ start < end | explicit |
| A-33 | Scheduled orders | `scheduled_for` optional integer ≥ at + prep_seconds, else 422 at the body step | explicit |
| A-34 | Late reports | reports: stale step = `core.report_stale` (previous report's at, picked_up vs dispatched_at; R16); orders/ticks keep at < max_at | explicit |
| A-35 | Upgrades | export v3 (checksum covers version); import v1 → v2 → v3 and v2 → v3: traffic default, scheduled_for null, shift null, last_report_at, depart_at/depart_from (R15); stored responses replayed exactly | explicit |
| A-36 | Console | `courier-{id}-shift` = `start-end`, empty without a shift (no generated text inside the element) | explicit |

## Evidence (rev fe483c3f2c5f7dff5494de69f9026729ed19484b; suite at 68b66d1)
- `cd stage-3 && python3.12 -m unittest discover -s tests_a -t .` → Ran 49 OK (skipped=5: Playwright under python3.12)
- kickoff .venv `-m unittest tests_a.test_console` → OK; `tests_a/test_compat.py` → 2 OK (stage-1 5c2b1d3 and stage-2 2248b80)
- RUN.md command in Docker (/var/tmp/dx-builder-a/scripts/runmd3.sh): health 200, /console text/html, /couriers 401
- `checks/run.sh` with RESTART_CMD at 68b66d1 → run 140 passed 133 failed 7 (RUN.1 fixed in fe483c3; UPG.1 reported as a
  check defect: stage-3 orders carry scheduled_for and eta; TRF.4/ETA.1/SHF.4/LATE.5/LATE.6 outside my paths)
- Shipped checks (host, under the lock, load 8.8): `stage 3: pass`, `stage 4: fail` (overshoot),
  `highest contiguous stage: 3` — /var/tmp/band-v7/checks/builder-a-s3-fe483c3/report.json
