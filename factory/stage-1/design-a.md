# Stage 1 — Builder A design (HTTP, auth, validation, idempotency, journal, export/import, restart)

Requirement: `challenges/dispatch/spec/stage-1.md`. Contract: `factory/stage-1/PLAN.md` @20e0def, rulings R1–R5.

## Behaviours my slices own (incl. what no shipped check asks)
| id | clause | behaviour | label |
|---|---|---|---|
| A-1 | §4 | `GET /health` 200 only after state is loaded (port is bound after load) | explicit |
| A-2 | §4 | errors `{"error":{"code","message"}}`; 422 malformed/missing/wrong type/out of range/unknown field (body and nested objects)/unknown `restaurant_id` | explicit |
| A-3 | §4 | check order: token → role may call → path ids → body (+ Idempotency-Key header) → repeated key → stale_time → state | explicit |
| A-4 | §4 | reset: whole-body schema check; any failure 422, nothing changes; success 204, `at`=0 | explicit |
| A-5 | §5 | 401 missing/unknown token; 403 known but not allowed; customer on other's/unknown order 404; courier on other courier 403 (R1) | explicit/R1 |
| A-6 | §3 | `at < max_at` → 409 stale_time; ints only (bool/float rejected), `at ≥ 0` | explicit |
| A-7 | §10 | Idempotency-Key 1..200 chars, required on the 3 POSTs; scope (role,id); replay status+body; reuse → 409; stored from the repeat step on (R4); survives restart | explicit/R3/R4 |
| A-8 | §2 | every sent response stays true after kill -9: journal line fsynced before the response | explicit |
| A-9 | §11 | export/import incl. idempotency records; foreign/altered document → 422, nothing changes | explicit |
| A-10 | §6/§9 | `status`, `limit` (1..200, default 50), `after` query checks → 422 | explicit |
| A-11 | — | unknown route/method → 404 `not_found`; GET bodies ignored; unknown query params ignored | assumption |

## Request pipeline (server.py)
1. Read the body outside the lock (Content-Length; chunked decoded).
2. Route by method + exact path. `/health`, `/_test/*` skip auth.
3. Under the **one global lock**: token (`Bearer`, scheme case-insensitive) → role table → path ids → body
   (`validate.py`, pure functions; restaurant ids checked against state) and Idempotency-Key header →
   repeated key → `stale_time` → `core.*` (Refusal → error response).
4. Mutating POST with a stored response: append one journal line `{"delta": st.take_changes(), "idem": [...]}` (os.write,
   O_APPEND) under the lock; release the lock; **every** response (reads included) then waits until all journal lines
   written before it left the lock are fsynced — one fsync covers every waiter (group commit), then it is sent.
   Reason: fsync costs ~12 ms on this host; 50 serialized fsyncs would queue ~600 ms against the 1 s limit.
5. An unexpected exception in core → 500 `internal` and state is rebuilt from disk (snapshot + journal), so memory never
   holds an un-journaled change.

Role table (unit-tested over every cell, tests_a/test_auth.py):
| endpoint | customer | courier | ops |
|---|---|---|---|
| POST /orders | yes | 403 | 403 |
| GET /orders/{id} | own, else 404 | 403 | yes (404 unknown) |
| GET /orders | 403 | 403 | yes |
| GET /couriers/{id} | 403 | own, else 403 | yes (404 unknown) |
| POST /couriers/{id}/reports | 403 | own, else 403 | 403 |
| POST /ticks, GET /summary, GET /ledger | 403 | 403 | yes |

## Storage (store.py) — surviving an abrupt restart
- `DATA_DIR/snapshot.json` = `{"epoch", "state": st.to_doc(), "idem": [...]}`, written tmp + fsync + rename + dir fsync, by reset and import only.
- `DATA_DIR/journal.jsonl`: first line `{"epoch": <same>}`, then one line per stored response. Reset/import write the
  new snapshot first, then a fresh journal (tmp + rename). A journal whose epoch differs from the snapshot's is ignored,
  so a crash between the two renames cannot replay old deltas onto a new snapshot.
- Start: load snapshot (none → empty `State()`), apply journal lines in order; a torn last line is dropped and the file
  truncated to the last good byte before appending.
- Idempotency records: dict `(role, id, key) → (path, canonical_body, status, body)`; canonical =
  `json.dumps(body, sort_keys=True, separators=(",",":"))` (R3).
- Export `{"format":"dispatch-export","version":1,"state","idem","checksum"}`; checksum = sha256 over a service-private
  prefix + canonical `{state, idem}`, so a document the service did not produce fails; import validates everything
  (and `State.from_doc` inside try) before swapping state, then persists like a reset.

## Requirement → module map
§2/§4/§5/§10 → server.py, validate.py; §2 durability/§10 restart/§11 → store.py; §3/§6–§9/§12 → core.py, policy_*.py (Builder B, Optimizer).

## Evidence (A4, rev 4ab3af0131803fc4d8c082403af870d5302c0ca6, RUN.md image, --cpus 2 --memory 3g)
Script `/var/tmp/dx-builder-a/scripts/ctr.sh` under `flock -o /var/tmp/band-heavy-dx.lock`:
```
start to healthy s 0.52
responses before kill 1931; 50 in flight latency p50 78.5 ms p99 112.8 ms max 136.4 ms
restart to healthy s 0.57
replayed 1931 responses after SIGKILL restart, mismatches 0
run 69 passed 69 failed 0 skipped 0          (stage-1/checks/run.sh against the container)
```
The 50-in-flight mix is 49 customers placing orders + 1 ops ticking (POST /orders budget p99 250 ms). Latency/startup at
the largest volume are Builder B's measurement (B4); these are preparation numbers.
Host unit tests: `cd stage-1 && python3.12 -m unittest discover -s tests_a -t .` → Ran 35 tests OK.

Shipped checks, rev 1cad9c2c36544676c2038b0abf044dc7c381b6cd (host mode, under the lock, load 11.1): `stage 1: pass`, `stage 2: fail` (overshoot), `highest contiguous stage: 1`, `claimed stage: 1` — report /var/tmp/band-v7/checks/builder-a-1cad9c2/report.json.

## 50-in-flight breakdown after a full day (answer to B4's cause, rev 8f93a3b, host, load ~11)
Scratch copy instrumented per request (`/var/tmp/dx-builder-a/prof/`, not committed; driver
`/var/tmp/dx-builder-a/scripts/load50.py`: world.make_day(1, stage=1, orders=5000, couriers=200, restaurants=300) played,
then 50 threads × 40 mixed reads/orders/ticks). Server-side, all requests:
```
lock wait  p50 24.8 p99 74.9 max 83.8   (queue for the global lock, incl. GIL handoff)
in lock    p50 0.2  p99 5.1  max 31.5   (validation + core + journal write)
durable    p50 15.2 p99 44.9 max 63.8   (shared fsync, group commit)
send       p50 4.0  p99 18.0 max 40.5
client: ~900-1200 req/s, p50 35-58 ms, p99 99-220 ms, max 140-316 ms across 6 runs
```
The lock is not held across fsync (group commit since 4ab3af0). Latency at 50 in flight is CPU queueing: ~1.1 ms of
single-core Python per request (HTTP parse, JSON, send) caps the service near 900 req/s, so 50 queued requests wait
~55 ms on average. `sys.setswitchinterval(0.001)` and `fdatasync` made no difference beyond run-to-run noise (tried, not kept).
Reads must still wait for the shared fsync, or a GET could show an order that disappears after a crash (§2).
