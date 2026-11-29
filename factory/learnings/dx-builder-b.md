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
