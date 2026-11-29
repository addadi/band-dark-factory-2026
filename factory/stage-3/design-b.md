# Stage 3 — Builder B design (traffic, shifts, scheduled orders, guard, late reports, eta, limits)

Requirement: stage-3.md + stage-2.md + stage-1.md. Contract: `factory/stage-3/PLAN.md` @cc3aa9d, R1–R16.

## Behaviours (label)
| id | clause | behaviour | label |
|---|---|---|---|
| B-1 | Traffic | `rate(t)` = last entry with from ≤ t; travel(a,b,t) = rate(t)·blocks; promised_by uses rate(ready_at); default 20 | explicit |
| B-2 | Shifts | record shows `shift` (null without); dispatch only to a courier on shift at the request's `at` and at T (R14); §1.4 counts only such idle couriers | explicit/R14 |
| B-3 | Scheduled | `scheduled_for` stored (null otherwise); ready_at = scheduled_for; promise from it | explicit |
| B-4 | Late reports | `report_stale`: at < courier's last accepted report at, or picked_up with at < dispatched_at; effect at own at; max_at = max; dispatches at T = max_at | explicit/R16 |
| B-5 | Late reports | value from delivered_at even after the −price/2 threshold; ledger in acceptance order | explicit |
| B-6 | eta | per courier from (depart_at, depart_from); each stop arrive = t + travel(from, stop, t); pickup waits ready_at; made = max(that, max_at); eta = dropoff made; null unless dispatched/picked_up, null under as_of | explicit/R15 |
| B-7 | as_of | summary as_of scans the whole ledger (delivered_at no longer follows ledger order) | explicit |

## Data model
Courier keeps hidden `last_report_at`, `depart_at`, `depart_from` (in to_doc/deltas, never in the record).
`depart_*` set at the end of a response: reporter with a non-empty route → (T, its location); a courier whose route
was empty before the request and is non-empty after → (T, location); route emptied → None. Otherwise kept (R15).
Order stores `scheduled_for`; `eta` is added on every read/response from a per-request cache of courier routes.
`st.traffic` in to_doc; journal unchanged otherwise.

## Limits measured (B3) — owner Builder B
Image: RUN.md Dockerfile from a worktree of `39624da` (POLICY "start", O1 ce07e1f; product unchanged through fe483c3 —
later commits touch RUN.md/tests only), `docker run --cpus 2 --memory 3g`, under the machine lock, load average 8–9.
Day: `world.make_day(1, stage=3, orders=5000, couriers=200, restaurants=300)` played by `world.World(..., stage=3)`:
12,802 calls, 1,720 refused, value 25,751,477; then 50 threads × 40 mixed requests after the full day; then
`docker kill -s KILL` + `docker start`. Raw: `/var/tmp/dx-builder-b/b3s3/latency.json`; scripts `b3s2_measure.py`
(STAGE=3), `b3s3_container.sh` in `/var/tmp/dx-builder-b/tools/`.

| phase | request | n | p50 ms | p99 ms | max ms | budget p99 / max (R17) |
|---|---|---|---|---|---|---|
| day | POST /orders | 5000 | 7.3 | 29.9 | 166.3 | 250 / 500 |
| day | POST /couriers/{id}/reports | 6560 | 3.8 | 18.7 | 127.3 | 250 / 500 |
| day | POST /ticks | 891 | 3.4 | 17.0 | 62.3 | 250 / 500 |
| 50 in flight | GET /orders (limit 200, filtered, with eta) | 501 | 130.2 | 251.5 | 289.8 | 400 / 500 |
| 50 in flight | GET /orders/{id} | 250 | 125.2 | 220.7 | 289.2 | 400 / 500 |
| 50 in flight | GET /couriers/{id} | 250 | 125.5 | 223.1 | 272.7 | 400 / 500 |
| 50 in flight | GET /ledger (limit 200) | 250 | 127.5 | 223.1 | 258.1 | 400 / 500 |
| 50 in flight | GET /summary | 251 | 124.8 | 242.2 | 278.6 | 400 / 500 |
| 50 in flight | POST /orders | 250 | 129.3 | 255.9 | 300.5 | 400 / 500 |
| 50 in flight | POST /ticks | 250 | 132.4 | 257.9 | 275.2 | 400 / 500 |

- Restart after `kill -9` with the full-day journal (12,952 lines, 18 MB): **2.0 s** to healthy; summary equal before/after.
- Slowest request anywhere: 300.5 ms (30 % of the 1 s limit).

## Re-measure at 93a62b7 (POLICY "opt", policy_opt 4ac85a1) — Lead PLAN, evidence
Same container, day and burst as above (make_day(1, stage=3, 5000/200/300)); value 27,887,710 (start: 25,751,477),
1,623 refused, 12,995 calls. Two runs under the lock (a timing miss is re-run once with load recorded).
Raw: `/var/tmp/dx-builder-b/b3s3opt_run1/latency.json` (run 1), `/var/tmp/dx-builder-b/b3s3opt/latency.json` (run 2).

| request | run 1 p99 / max ms (host load 17–21) | run 2 p99 / max ms (host load 9–18) | budget p99 / max (R17) |
|---|---|---|---|
| day POST /orders | 54.6 / 143.6 | 29.7 / 96.0 | 250 / 500 |
| day POST /couriers/{id}/reports | 27.8 / 207.7 | 15.0 / 142.0 | 250 / 500 |
| day POST /ticks | 26.3 / 53.0 | 16.1 / 26.3 | 250 / 500 |
| 50 in flight GET /orders (limit 200) | 598.4 / 667.8 | 250.4 / 291.4 | 400 / 500 |
| 50 in flight GET /orders/{id} | 551.1 / 600.8 | 258.0 / 296.6 | 400 / 500 |
| 50 in flight GET /couriers/{id} | 555.2 / 789.0 | 256.6 / 285.0 | 400 / 500 |
| 50 in flight GET /ledger | 561.1 / 807.4 | 248.4 / 287.1 | 400 / 500 |
| 50 in flight GET /summary | 588.3 / 621.0 | 246.8 / 289.8 | 400 / 500 |
| 50 in flight POST /orders | 493.9 / 508.8 | 251.1 / 447.5 | 400 / 500 |
| 50 in flight POST /ticks | 572.6 / 659.8 | 246.2 / 287.5 | 400 / 500 |
| restart after kill -9 | 5.0 s | 1.8 s | 30 s |

Run 2 is inside R17 everywhere; run 1's miss tracks host load (sequential p50s 2.5–3× run 2's on the same image), and
its slowest request (807 ms) stays under the 1 s limit. Container p50s differ from the 39624da run (POST /orders 12.2
vs 7.3 ms) but that compares runs under different host load: the Optimizer's in-process timing on the same day
(/var/tmp/dx-optimizer/lab3/pertime.py) gives opt vs start POST /orders p50 7.41 vs 7.46 ms, reports 1.61 vs 1.66 ms —
the selector does not change per-request cost.
