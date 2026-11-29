# Stage 1 plan — dispatch, one order per courier

Opened 2026-11-29T13:32:55+02:00 by `@addadi/dx-lead`. Mode: **PARALLEL**.
Requirement: `/home/guy/src/tlv-buildathon-2026/challenges/dispatch/spec/stage-1.md` (pasted in the TASK).

## Working rules (binding on every seat)
1. Code against this contract, not against each other's progress: stub what you import until it lands.
2. Heavy runs (docker build, harness, load) only under `flock -o /var/tmp/band-heavy-dx.lock timeout 1800 <script>`; one measurement owner per number (below).
3. A point that cost 10 minutes or two failed attempts → `DECISION NEEDED` to the Lead at once.

## Contract

### Runtime
- Python 3.12, **standard library only**. `Dockerfile`: `FROM python:3.12-slim`, copies `app/`, `CMD python -m app.server`.
  Reads `PORT` (default 8080) and `DATA_DIR` (default `/data`, created at start). `RUN.md`: `docker build -t dispatch-s1 stage-1 && docker run -e PORT=8080 -p 8080:8080 dispatch-s1`.
- HTTP: `http.server.ThreadingHTTPServer`, `protocol_version = "HTTP/1.1"`, `request_queue_size = 256`, `daemon_threads = True`,
  always sends `Content-Length`. Content-Type `application/json`.
- **One global lock** (`threading.Lock`) serialises every request from the body check on, including the journal fsync.
  A response is sent only after its journal line is fsynced.

### Module layout (all under `stage-1/app/`)
| File | Owner | What |
|---|---|---|
| `__init__.py`, `server.py`, `validate.py`, `store.py` | Builder A | HTTP, routing, auth, body/query validation, check order, idempotency, stale_time, journal, export/import |
| `core.py` | Builder B | state, domain operations, dispatch application, **guard**, reads |
| `policy_start.py` | Builder B | the §12 starting policy, exactly |
| `policy_opt.py`, `policy_select.py` | Optimizer | improved policy; the one switch (reviewed by Builder A) |
| `Dockerfile`, `RUN.md`, `tests_a/` | Builder A | |
| `tests_b/` | Builder B | |
| `checks/` | Tester | |
| `.gitignore` | Lead | |

### core.py interface (Builder B) — the server calls only these
```python
class Refusal(Exception):            # Refusal(status:int, code:str, message:str)
class State:                         # all state; plain dicts/lists, JSON-able
    restaurants: dict[str, dict]     # {"restaurant_id","location","prep_seconds"}
    couriers: dict[str, dict]        # {"courier_id","status","location","order_id","delivered_count"}
    tokens: dict[str, tuple[str,str]]# token -> ("customer"|"courier"|"ops", id)   (ops id = "ops")
    orders: dict[str, dict]          # exact §6 order object, nothing extra; insertion order = creation order
    order_seq: int                   # order_id = f"o{order_seq:06d}" (string order == creation order)
    ledger: list[dict]               # exact §9 entry objects, in delivered-acceptance order
    max_at: int
    policy: dict                     # JSON-able, owned by the selected policy only
    def to_doc(self) -> dict; @staticmethod def from_doc(doc) -> "State"   # full snapshot
    def take_changes(self) -> dict    # JSON-able delta since last call (changed orders/couriers, new ledger entries, order_seq, max_at, policy)
    def apply_changes(self, delta)    # replays one delta
def reset(doc: dict) -> State                          # doc already schema-validated by the server; core checks id/token uniqueness → Refusal(422)
def place_order(st, customer_id, body) -> tuple[int, dict]   # 201 {"order","dispatches"} | Refusal(409,"no_capacity")
def report(st, courier_id, body) -> tuple[int, dict]         # 200 {"courier","dispatches"} | Refusal(409, wrong_order|wrong_state|not_ready) in that order
def tick(st, body) -> tuple[int, dict]                       # 200 {"dispatches"}
def get_order(st, order_id) -> dict | None;  def get_courier(st, courier_id) -> dict | None
def list_orders(st, status, limit, after) -> dict           # unknown `after` → Refusal(422,"validation_failed")
def list_ledger(st, limit, after) -> dict                   # `after` not in the ledger → Refusal(422,"validation_failed")
def summary(st) -> dict
```
A successful mutating call sets `st.max_at = at`. The server does auth, body/query shape, idempotency and `stale_time`
before calling core; core never sees a stale `at`.

### Decision boundary (policy files) — call signature
```python
def admit(st, order: dict, at: int) -> bool
    # order = complete would-be order (status "placed"), not yet in st.orders. True = accept.
    # May change st.policy only when returning True.
def plan(st, at: int) -> list[tuple[str, str]]
    # called once per successful mutating request, after its own effect (order stored / report applied / tick).
    # Returns (courier_id, order_id) dispatches. May change st.policy. Must reconcile with state it did not make
    # (orders dispatched by the guard, couriers that became idle).
```
`policy_select.py` contains exactly one switch: `POLICY = "start"` (or `"opt"`) and `def get(): return the module`.
core calls `policy_select.get()` per request.

### Guard (core.py, independent of the policy) — runs on every successful mutating request, after `plan`
1. Drop any pair whose courier is not `idle`, whose order is not `placed`, or that repeats a courier or an order in this response (§1.1–1.3, §8).
2. §1.4: while some courier is idle and some accepted order is `placed` with `promised_by <= at`: dispatch the
   lowest (`promised_by`, `order_id`) such order to the idle courier with the lowest (travel to its restaurant, `courier_id`).
3. Apply the dispatches (order `dispatched`, `courier_id`, `dispatched_at = at`; courier `to_pickup`, `order_id`), in response order.

### Storage layout (store.py, Builder A)
- `DATA_DIR/snapshot.json` (written by import, atomically: tmp + fsync + rename) and `DATA_DIR/journal.jsonl`.
- One line per request that produced a stored response: `{"delta": st.take_changes(), "idem": [scope, key, path, body_canonical, status, response_body] }`; fsync before the response is sent. Reset writes a fresh snapshot and truncates the journal.
- Start: load snapshot, apply every journal line (ignore a torn last line), then `/health` → 200. Budget: ≤ 30 s with a full-day journal.
- Idempotency: scope = caller identity (role, id); canonical body = `json.dumps(body, sort_keys=True, separators=(",",":"))`. Stored: every response from the repeated-key step on (`stale_time`, state refusals, `no_capacity`, 200/201). Same key + same path + same canonical body → stored status and body; otherwise `409 idempotency_key_reuse`.
- Export: `{"format":"dispatch-export","version":1,"state": st.to_doc(), "idem": [...], "checksum": sha256 hex of canonical json of {state, idem}}`. Import: any mismatch in format/version/checksum/shape → `422`, nothing changes.

### Per-request cost budget (at 300 restaurants, 200 couriers, 5,000 orders, 50 in flight, in the RUN.md container)
`POST /orders` p99 ≤ 250 ms; every other request p99 ≤ 100 ms; max ≤ 500 ms; start to healthy after a full day ≤ 30 s.
**Amended 13:55 (R8):** under 50 in flight, every request p99 ≤ 250 ms and max ≤ 500 ms; sequential, other requests p99 ≤ 100 ms. Measured by B4 at 8f93a3bf8dc4d29978bcab13b16d2e86f2bb0644: p99 145–175 ms, max 210 ms (50 in flight); sequential p99 ≤ 28 ms, max 440 ms; restart 2.8 s — inside budget.
**Measurement owner: Builder B** (slice B4), committed in `factory/stage-1/design-b.md`. Value owner: Optimizer (`VALUE.md`).

### Compatibility slice
None: stage 1 has no earlier accepted version.

## Slices (≈15 min each; dependencies first)
| id | sections | owner | owned paths | depends |
|---|---|---|---|---|
| O1 | §12 switch | Optimizer | `app/policy_select.py` (default `"start"`) | — (first 5 min) |
| A1 | §2, §4, §5 | Builder A | `Dockerfile`, `RUN.md`, `app/__init__.py`, `app/server.py`, `app/validate.py` | contract |
| B1 | §3, §6, §8, §1 guard | Builder B | `app/core.py` (State, reset, place_order, tick, dispatch, guard, to_doc/from_doc, changes) | contract |
| A2 | §10, §3 stale_time, §2 durability | Builder A | `app/store.py`, `app/server.py` | A1, B1 |
| B2 | §7, §9, §6 lists | Builder B | `app/core.py` (report, ledger split, summary/value, list_orders, list_ledger, get_*) | B1 |
| B3 | §12 | Builder B | `app/policy_start.py` | B1 |
| A3 | §11, §6/§9 query params | Builder A | `app/store.py`, `app/server.py` | A2 |
| B4 | §2 limits | Builder B | `tests_b/`, `factory/stage-1/design-b.md` (latency/startup at max volume) | B3, A3 |
| A4 | §2 restart (kill -9), 50 in flight | Builder A | `tests_a/` | A3 |
| O2 | value | Optimizer | `app/policy_opt.py`, `factory/stage-1/VALUE.md`, `factory/stage-1/optimizer/` | B3 runs |

Builder A reviews B's and the Optimizer's commits; Builder B reviews A's. Tester checks each slice on its `READY`.

## Updates
- 13:57 O2 narrowed (Optimizer silent since 13:36, all other slices passed): VALUE.md zero mark + RESULT by 14:10; switch to "opt" only if it beats start on every yardstick and held-out day with slowest request < 500 ms; otherwise freeze with POLICY="start", candidate carries to stage 2.
