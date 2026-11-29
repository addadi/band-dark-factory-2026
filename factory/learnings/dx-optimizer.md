# Optimizer learnings

## Stage 1
- `band brief` is refused for this seat: I cannot read mid-turn messages, so I must read `git log` every ~10 min.
  I missed the Lead's O2 time box (PLAN 2a0007b) for 25 min that way. Next time: check git log at every lab run.
- Go silent for no more than 10 min: send a progress note with numbers after each experiment batch.
- The in-process lab (`factory/stage-1/optimizer/inproc.py`, a stand-in for world.Http that calls app.core directly)
  plays a typical day in ~4 s; over HTTP with real fsync a day takes minutes (12 ms fsync/request). Value runs over HTTP
  need DATA_DIR on tmpfs; even then, typical/largest days take more than 10 min on the host. Keep HTTP to a few days.
- world.Http interface (signatures only): get(path, token, **params), post(path, token, body, key) -> (status, body),
  reset(body). make_day(seed, *, orders, couriers, restaurants, customers, length, stage).
- Start policy: deadhead 559 s, wait 3 s, leg 765 s per order (typical). Reducing deadhead did not raise value.
  Lowering the 0.75 acceptance threshold adds lateness and loses. Value is limited by which orders are accepted
  in overload: a price/courier-second filter when all couriers are committed gives +20% on tight days, but an absolute
  threshold refuses too much on 2-courier days. Next: make the threshold relative to recent offered orders.
- Chaotic dynamics: small policy changes move single days ±1% either way. "Beats start on every day" needs a margin,
  not a tie-break tweak.
- Builder A review of 734824a: no findings. Constraint for any policy_opt: st.policy stays JSON-only (journaled each request, replayed after restart, so the same history must give the same decisions), and admit changes it only when it returns True.
