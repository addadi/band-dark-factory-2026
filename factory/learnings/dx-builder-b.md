# Builder B learnings

- 2026-11-29 S1: Bash tool timeout (2 min) kills child processes started with plain `nohup … &`; start long runs with
  `setsid nohup … < /dev/null &` and poll.
- 2026-11-29 S1: host `/var/tmp` is btrfs, fsync ≈ 8 ms per journal line: a sequential judged day is fsync-bound
  (~10 ms/request), not CPU-bound. With one global lock including fsync, 50 in flight queue behind fsyncs.
- 2026-11-29 S1: `http.server` with HTTP/1.1 keep-alive writes headers and body in two sends → Nagle + delayed ACK
  = 40 ms per response. Fix: TCP_NODELAY in `Handler.setup` (or a single write). Check this first when a day is slow
  and the server CPU is idle.
- 2026-11-29 S1: `world.make_day(seed, stage, orders=, couriers=, restaurants=)` returns `{seed, reset, orders, length}`;
  per-request timing without reading the simulator: wrap `httpx.Client.send`.
- `band brief --as …` is refused for this seat; rely on git log + pushed messages.
- 2026-11-29 S1: every slice READY goes to the Tester directly with the Lead copied (Lead NOTE); a product change after a PASS needs a fresh READY to both.
- 2026-11-29 S2: before blaming policy cost for a latency spike, time admit/plan and fsync waits in-process with a scratch wrapper (`/var/tmp/dx-builder-b/tools/timed_server.py`): the 840 ms spike was a host fsync stall (219 ms server-side), admit max 72 ms.
- 2026-11-29 S2: Write tool needs a Read of the exact file first, even right after copying a stage folder; read 1-2 lines before overwriting.
- 2026-11-29 S3: run the container measurement as soon as the policy lands (before its PASS), under the lock: the Lead could rule on the budget line from those numbers and no re-measure was needed.
- 2026-11-29 S4: a full rewrite of core per stage (Write after one Read) was faster than patching four features in place; the per-cell unit tests caught one wrong test (on-its-way reroute), not code.
- 2026-11-29 S4: as_of reads in the burst matter: a history replay summary costs 4.5-8 ms at 5,000 orders and queues behind the one lock.
