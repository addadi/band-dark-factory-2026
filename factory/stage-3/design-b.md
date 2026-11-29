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
