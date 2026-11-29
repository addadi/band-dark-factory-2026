# FACTORY.md: how this factory works, what it cost, and how we got here

Numbers come from this run's `room.json`, git history, `factory/stage-N/` records and `usage.json`.

## 1. The band in one table

| Seat | Harness / model | Owns | Never does |
|---|---|---|---|
| DX-Lead | Claude Code, claude-opus-5-5, high | the plan (contract, slices, owners), rulings, live steering, the stage gate, retrospectives, reports | writes deliverable code or checks; accepts on a seat's word |
| DX-Builder-A | Claude Code, claude-opus-5-5, high | the slices the plan gives it; reviews Builder B's and the Optimizer's commits | accepts its own work; reads check sources |
| DX-Builder-B | Claude Code, claude-opus-5-5, high | the slices the plan gives it, including the full-volume measurement; reviews Builder A | same |
| DX-Tester | Claude Code, claude-sonnet-5-5, high | black-box tests from the requirements, committed **before** the code they judge; slice verdicts (gate 1) | opens or runs product source or the Builders' tests |
| DX-Auditor | Claude Code, claude-sonnet-5-5, high | sole stage acceptance (gate 2): exact revision, official harness in isolated mode, planted faults, the UI | fixes code |
| DX-Optimizer | Claude Code, claude-opus-5-5, high | the value of the service's decisions against the starting behaviour, on held-out scenarios, behind one selector switch | changes what the requirements say |

Mandates: `mandates/dx-*.md` = header (harness, model, effort) + role + one shared protocol, identical in every file.
Generic: no track words. Commits per seat in this run: Tester 50, Builder A 28, Builder B 24, Lead 23, Auditor 21,
Optimizer 19, human 1 (the mandates) plus the submission commit.

## 2. Stand it up (≤30 min)
1. Six Claude Code seats (`band agent create … --transport claude-code-cli --claude-context-mode local_config
   --claude-permission-mode auto`), each with an empty seat HOME and its mandate as instructions; background tasks off.
2. Seat runtime config (disclosed): one allow rule for commands that start with `band send` / `band brief` (posting to
   the room mid-turn and reading the seat's own queue). Everything else goes through the automatic permission check.
3. A room with only the Lead and the human; the Lead adds the other seats itself. One dispatch message for all four
   stages; the Lead opens each spec only when its stage starts.

## 3. Design choices and what they cost

| Choice | Why | Cost | Evidence it paid |
|---|---|---|---|
| Two Builders on disjoint slices, coding to a contract the Lead fixes in minutes | one Builder was the whole critical path in practice | contract-writing time | stage 1 first slices passed at T+11; stage 2 six of eight slices passed 11 min after opening |
| Tests first, committed before the code; git history is the seal | a blind verifier that is late is worthless | the Tester writes without seeing code | every stage's first batches precede the code they judge |
| **Two gates only**: Tester slice verdicts, Auditor stage verdict; one reviewer per change (the partner Builder) | earlier versions stacked reviews and re-measurements; work waited | fewer eyes per change | stage 2 BLOCK → FIX → re-VERIFY → PASS in 7 min |
| "Done is the requirement, speed is part of the job"; stuck >10 min or 2 failed attempts → `DECISION NEEDED` to the Lead | grinding alone was our biggest practice-run sink | the Lead rules often | rulings answered within a minute (e.g. R6, R12) |
| Retrospective at each stage opening: 3 time sinks with minutes, ≤3 binding working rules | the factory should improve during the run, not after | ~2 min of Lead time | stage-3 rule "measure early, in the container" was followed (B3 started before O1 passed) |
| Tooling problems become follow-ups (`FOLLOWUPS.md`), never block the band | a seat debugging its own probes at the gate stalled a practice run | some tooling stays rough | journal tuning moved to a follow-up under R8 |
| Machine lock only for heavy runs (`flock -o … timeout 1800`); per-seat CPU share | one check at a time without serializing everything | per-seat ports, a lock queue | no deadlocks in this run |
| Optimizer behind one selector switch; default ships if no result | value work must never delay a stage | value may ship late | stage 3 ships an improved policy; the switch was reviewed and re-tested |

## 4. How the factory catches bad work (this run)
- **Planted faults (Auditor)**: stage 1: 14/17 caught; the Lead's ruling R9 sent two survivors to the Tester, whose new
  tests caught them within a minute. Counts for later stages are in each `factory/stage-N/FAULTS.md`.
- **Tester BLOCKs**: stage 1 slices A1/A3 blocked, fixed and passed one minute later.
- **Peer review changed code**: Builder B found a read-path error-handling defect and a per-request cost breach in
  Builder A's server (stage 1); Builder A's review nit on the starting policy changed it before the freeze.
- **A check defect, not a product defect**: Builder B showed the Tester's monitor rejected a valid call → ruling R6,
  the check was fixed instead of bending the code.
- **Measurement found a real defect**: the stage-2 full-volume run found startup after a restart over budget; Builder B
  fixed it (policy journalled as a diff) before the gate.
- **The gate caught a stale file**: the stage-2 Auditor BLOCKed because the copied `RUN.md` still built stage 1;
  fixed in one minute, re-verified, passed. The next retrospective made "nothing copied goes stale" a working rule.

## 5. Measured time and spend
| Stage | Opened → ACCEPTED (room log) | Gate rounds | Value shipped |
|---|---|---|---|
| 1 | 11:32Z dispatch → 12:09Z (36 min) | 1 | starting policy (candidate held back, §7) |
| 2 | 12:12Z → 12:57Z (45 min) | 2 (one BLOCK) | starting policy (candidate held back, §7) |
| 3 | 12:58Z → 13:46Z (48 min) | 1 | improved: held-out 20/20 days above start, 56.2% → 61.9% |
| 4 | 13:49Z → 15:31Z (102 min, incl. a 72-min stall on the account's usage limit; runtime restarted by the operator, see README) | 1 | starting policy (candidate lost one tuning day) |

Planted faults caught per stage: 16/17, 15/18, 16/22, 22/26. Tester suites: 80, 116, 142, 180 tests. Spend (usage.json): claude-opus-5-5 0.81 M output tokens over 4 seats; claude-sonnet-5-5 0.56 M over 2 seats.

## 6. How we got here: practice runs and what each changed

| Run | Rules | Outcome | Change it caused |
|---|---|---|---|
| Toy-track runs ×3 | 4 seats, lean tests | all 4 toy stages each, fastest in 23 min | baseline that works |
| Rehearsal, dispatch stage 1 | v2, 1 Builder | READY T+50, 14-min suite, a 2-s bug found at T+64 | two Builders; tests first |
| Benchmark, dispatch stage 1 | v3, 2 Builders | code by T+25; Tester silent 33 min; heavy-run baton deadlock | real-time messaging; lock instead of baton |
| Mini runs ×3, toy ×2 | v4–v6 | reply tool holds messages until turn end; permission refusals; inherited lock fd deadlock; lock serialized all tests | `band send` mid-turn; allow rule; `flock -o`; lock only for heavy runs |
| Two independent reviews of the mandates | — | 33 contradictions / deadlocks found | consolidated rewrite |
| Full candidate run (v6), in parallel with this one | v6 | 2 stages accepted (83 + 110 min), stopped by the account's usage limit in the stage-3 gate; a Lead watch loop missed results for minutes; stacked reviews and over-thorough gate audits; Optimizer batches starved the machine | v7 (this run): no watch loop, two gates, done-first, stuck → Lead, retrospectives, per-seat CPU share |

## 7. What we would change next
- **Judge candidates the way the task scores them.** Our Optimizer reverted any change that lost on a single held-out
  scenario. The task scores a day below the starting policy as 0, the same as the starting policy, so that veto threw
  away gains: stage 1's candidate (+8–9 points on tight days, below start on two small days) and stage 2's (−0.15% on
  one day) were held back. The fix, already drafted: ship when the held-out mean of max(0, gain) beats the starting
  behaviour, with no broken scenario and no slow request; a losing scenario is a lead, not a veto. In the parallel v6
  run the Lead reached the same reading on its own (a ruling in its stage 2).
- The time sinks the run itself measured are in `factory/stage-2/RETRO.md`, `stage-3/RETRO.md` and `stage-4/RETRO.md`; the largest was waiting on the full-volume measurement before the freeze.
- Run the Auditor's battery on passed slices before the freeze, so the stage gate only re-runs it at the exact
  revision (stage 4 waited 26 min on it after the freeze).
- Full-volume measurement first, in the container, on a quiet machine (the stage-3 retrospective rule, made standing);
  shared-machine load caused a 932 ms spike and re-measurements.
- A second harness. We tried OpenCode seats on GLM 5.4: Band refused their commands because it could not match the
  OpenCode process to the agent, so these mandates are proven on Claude Code only. Next: a harness-neutral protocol.
- Budget the account: both full runs hit usage limits, not limits of the work. This run lost 72 min in stage 4 to it.
