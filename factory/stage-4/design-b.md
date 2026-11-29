# Stage 4 — Builder B design + limits

Core (B1+B2) at d3f6fac: two-restaurant orders, cancel, offline, undo (last_report record: event, order_id, at,
prev_location, prev_last_report_at, pay, index, ledger, dispatched_since), history appends, last_events; as_of delegates
to app/history.py (A2). Unit cells in tests_b/test_stage4.py. Tester PASS 180/180 (fd338c0).

## Limits measured (B3) — owner Builder B
Image: RUN.md Dockerfile from a worktree of `9066bcc` (stage-4/app identical through fd338c0; selector `POLICY="start"`,
O1 6528e51 — O2 not selected), `docker run --cpus 2 --memory 3g`, under the machine lock; host load average 7.7 at start,
10.8 at the end (below the plan's 12). Day: `world.make_day(1, stage=4, orders=5000, couriers=200, restaurants=300)`:
13,471 calls (incl. 213 cancels), 1,802 refused, 129 cancelled, value 23,453,892. Then 50 threads × 40 mixed requests
after the full day, now including `GET /summary?as_of` and `GET /orders/{id}?as_of`; then `docker kill -s KILL` + start.
Raw: `/var/tmp/dx-builder-b/b3s4pre/latency.json`; scripts in `/var/tmp/dx-builder-b/tools/` (b3s2_measure.py STAGE=4,
b3s4_container.sh).

| phase | request | n | p50 ms | p99 ms | max ms | budget p99 / max (R17) |
|---|---|---|---|---|---|---|
| day | POST /orders | 5000 | 14.9 | 36.1 | 133.0 | 250 / 500 |
| day | POST /couriers/{id}/reports | 6810 | 9.3 | 22.5 | 110.3 | 250 / 500 |
| day | POST /orders/{id}/cancel | 213 | 6.4 | 16.6 | 23.1 | 250 / 500 |
| day | POST /ticks | 906 | 8.4 | 19.2 | 60.4 | 250 / 500 |
| 50 in flight | GET /orders (limit 200) | 401 | 209.4 | 525.3 | 553.7 | 400 / 500 |
| 50 in flight | GET /orders/{id} | 200 | 206.1 | 529.8 | 545.2 | 400 / 500 |
| 50 in flight | GET /orders/{id}?as_of | 200 | 203.0 | 455.9 | 517.8 | 400 / 500 |
| 50 in flight | GET /couriers/{id} | 200 | 203.8 | 478.7 | 512.8 | 400 / 500 |
| 50 in flight | GET /ledger | 200 | 210.6 | 518.7 | 566.1 | 400 / 500 |
| 50 in flight | GET /summary | 201 | 204.4 | 482.4 | 542.5 | 400 / 500 |
| 50 in flight | GET /summary?as_of | 200 | 205.3 | 477.7 | 487.0 | 400 / 500 |
| 50 in flight | POST /orders | 200 | 213.1 | 499.0 | 530.4 | 400 / 500 |
| 50 in flight | POST /ticks | 200 | 210.5 | 458.8 | 502.6 | 400 / 500 |

- Restart after `kill -9` with the full-day journal (13,330 lines, 38 MB): **3.0 s** to healthy.
- Sequential day: every request inside budget (slowest 133 ms).
- 50 in flight: p99 456–530 ms, max 566 ms — over R17's 400/500, inside the 1 s spec limit (57 %). Queueing behind one
  lock: p50 ≈ 205 ms ⇒ ~4 ms service per request on 2 vCPU (stage 3: ~2.6 ms). In-process (host): `summary_as_of`
  at 5,000 orders 4.5–8.1 ms (replays every order's history), current `summary` 3.4 ms, `list_orders(200)` 0.8 ms.
