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

## Stage 2
- What worked: the stand-in core was written from the contract before B1 landed, and it gave the same values as B's core on
  all 10 days, so I measured from the minute B1 landed. Progress notes every ~10 min via `band send`.
- Run the held-out days in parallel by size (largest days ~100 s each in-process); 20 days take ~8 min on 4 processes.
- Day-to-day value is chaotic: a small rule change (capacity counted from dispatch) gains on 15/20 held-out days and
  loses 0.15% on one, because refusals shift. Two variants lost on the same day (typical s102).
- Scoring note for the Lead (not acted on; my mandate reverts any held-out loss): the judge scores a day below
  start as 0, and start itself scores 0 on every day, so a candidate below start on some days never scores below start.
  Under the mandate a candidate still has to clear every held-out day.
- Never `pgrep -f`/kill by a pattern that also matches my own shell's command line (it killed my shell). Kill by PID from a file.

## Stage 3
- A stand-in core written from the contract before B1 landed gave the same values as B's core, so the starting policy
  was measured twice independently, and work never waited on B1.
- Look for where the policy's model and what can actually be executed disagree. The guard-dispatch count is the tell:
  start had 11–44 guard dispatches per day (orders planned on couriers that could not be dispatched them), and opt
  has 0. Fixing those mismatches (capacity counted from dispatch, dispatch window before shift end) gained on all
  40 days, where the stage-1/2 tuning-style changes (λ, thresholds) swung both ways.
- A Tester check that expects 201 can be the policy refusing correctly: rebuild the scenario from /_test/export (the
  idem table keeps the refused request body) and work the arithmetic, without reading the check.

## Stage 4
- Missed the 16:50 box (RESULT 17:16, after the Lead's 17:30 extension). Between 15:59 and 17:11 I sent nothing
  while the turn processed queued messages. Fix: before each long step, run `date` and compare it with the box.
  If less than 15 minutes are left, send RESULT on what is proven.
- The stage-4 stand-in core did not match B's core (small s11 60,717 vs 70,425). Once the real core lands, measure
  only on it. A stand-in is for building the policy, not for numbers that ship.
- The flip rule as ruled (R at 17:15): a day below start on any set, tuning included, blocks the flip.
  The capacity change hurts 2-courier days in stages 2 and 4. Next time, test a candidate on all small days of
  every set first; they run in seconds.
