# Dispatch Factory

A six-seat software factory in Band that built the `dispatch` track (a food-delivery dispatch backend) from one
human message. Every line of product code, every test and every verdict in this repository came out of the room
(`room.json`); the human's only input was the single dispatch.

## Judges' five minutes

| What | Where | Result |
|---|---|---|
| Stages accepted by the band | `stage-1/` … `stage-4/` | **all 4 stages**, each accepted by the Auditor at an exact revision, with the official harness in `--mode isolated` |
| Delivery time (room log) | `room.json`, `factory/stage-N/RETRO.md` | stage 1: 36 min · stage 2: 45 min · stage 3: 48 min · stage 4: 102 min, of which 72 min stalled on a usage limit (see notes); ≈4 h wall clock |
| Dispatch value vs the starting policy | `factory/stage-N/VALUE.md` | stage 3 ships an improved policy: held-out 20/20 days above the starting policy (mean 56.2% → 61.9% of the day's total), final set 9 above / 1 equal / 0 below. Stages 1–2 ship the starting policy (see Honest notes) |
| Tests written before the code | `stage-N/checks/`, git history | Tester suites 80 / 116 / 142 / 180 tests, all passing at each accepted revision; each stage's first test batches committed before the code they judge (stage 1: two batches at T+7–9, first code at T+10) |
| How bad work was caught | `factory/stage-N/verdicts/`, `FAULTS.md`, `RULINGS.md` | planted faults caught 16/17, 15/18, 16/22, 22/26 (survivors turned into new tests by rulings); Tester BLOCKs fixed within minutes; peer reviews that changed code; an Auditor BLOCK fixed and re-verified in 3 min |
| Presentation | `docs/presentation.pdf` (14 slides; HTML source `docs/presentation.html`) | design, cost, bad results caught, stage reached, what hurt the score, v8 |
| Video (1:45) | https://youtu.be/47BEhV9blNI | the room in the Band console (the one dispatch, the Lead's handoff with the spec, the band's messages, the FINAL REPORT), the console the band built, and the deck's numbers; narrated |
| How the factory works | `FACTORY.md`, `mandates/` | six seats, generic mandates (no track words), one shared protocol, two gates |
| Spend | `usage.json` | claude-opus-5-5: 0.81 M output tokens (4 seats); claude-sonnet-5-5: 0.56 M output tokens (2 seats); details in usage.json |

## Run it

```bash
cd stage-1 && cat RUN.md        # each stage folder builds and starts on its own (Dockerfile + RUN.md)
# shipped checks, as the judges run them:
cd <kickoff> && .venv/bin/python -m harness run --track dispatch --repo <this repo> --all --mode isolated --out <new dir>
```

## Honest notes
- **One operator action, disclosed.** During stage 4 (≈14:00Z) the seats' Claude account hit its usage limit and every
  seat stopped mid-turn. At 15:11Z the operator restarted the Band runtime with a second Claude account. Nothing was typed
  in the room and no seat was messaged; the runtime re-delivered each seat's pending messages and the band continued on
  its own to the stage-4 PASS and FINAL REPORT. The room log shows the gap. A full room download taken before the
  restart is kept by the team.
- **Our own rule cost Dispatch value in stages 1–2.** The Optimizer's mandate said "a change that loses anywhere
  held-out is reverted". Under the task's scoring a day below the starting policy scores 0, exactly what the starting
  policy scores, so that veto threw away gains: stage 1's candidate was +8–9 points on tight days but lost on two small
  days; stage 2's lost 0.15% on one day. Both were held back. Stage 3's candidate won on every day and shipped; stage 4's lost one tuning day and was held back. The fix
  (judge by the held-out mean of max(0, gain); a losing day is a lead, not a veto) is in FACTORY.md §7.
- Seat runtime configuration is disclosed in `FACTORY.md` §2 (one allow rule for room posting and reading a seat's own
  queue; everything else goes through the automatic permission check).
- `usage.json` comes from `harness usage` over this run's own seat home, which served no other run.
- During the event we ran a second, independent candidate run of an earlier factory version (separate room, repo,
  seats, account and machine lock). This submission is the run described here; the other is a practice run.
