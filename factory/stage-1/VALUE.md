# Stage 1 — VALUE (Optimizer)

Selector: `stage-1/app/policy_select.py` `POLICY = "start"` (unchanged since 734824a). No candidate ships in stage 1.

## Command (in-process lab: the judges' simulator `world.World` played against Builder B's real `app.core` + policy)
```
cd factory/stage-1/optimizer
/home/guy/src/tlv-buildathon-2026/.venv/bin/python lab.py app.policy_start tune --core <worktree>/stage-1
OPT_HOLD=1000000000 OPT_BUSY=0 OPT_RHO=8 OPT_LAM=0 .../python lab.py cand/opt4.py tune --core <worktree>/stage-1
```
Core: 089df13d76b223e7c6b9d87133b09b91a6db9c18 (B3; 3f80ced changes only refusal bookkeeping, same decisions).
Day value = sum of `world.value` over the simulator's orders; equals the service's `/summary` value on every day.
Two runs of start are identical (deterministic); Optimizer's own §12 reading (`optimizer/start_ref.py`) gives the
same value on all 10 days as `policy_start.py`, an independent cross-check of the zero mark.

Sizes (`lab.py SIZES`): small 40 orders/2 couriers/3 restaurants; typical = make_day defaults 3000/120/120;
largest 5000/200/300; tight 5000/60/300; light 500/200/300. Tuning seeds 11,12; held-out 101–104; final 9001–9002.

## Zero mark (start) and candidate opt4, tuning set
| seed | size | top (Σ price) | start | start % | opt4 | opt4 % |
|---|---|---|---|---|---|---|
| 11 | small | 339900 | 116971 | 34.41 | 109901 | 32.33 |
| 12 | small | 377600 | 261977 | 69.38 | 240400 | 63.67 |
| 11 | typical | 26443800 | 21788848 | 82.40 | 22139586 | 83.72 |
| 12 | typical | 25535400 | 21055224 | 82.46 | 21061635 | 82.48 |
| 11 | largest | 43593000 | 36821281 | 84.47 | 37244670 | 85.44 |
| 12 | largest | 43331000 | 36796197 | 84.92 | 37250286 | 85.97 |
| 11 | tight | 43596400 | 17780526 | 40.78 | 21619089 | 49.59 |
| 12 | tight | 43405500 | 18251252 | 42.05 | 22173496 | 51.08 |
| 11 | light | 4266500 | 4266500 | 100.00 | not run | |
| 12 | light | 4489700 | 4489700 | 100.00 | not run | |

Broken scenarios: none (start). opt4 loses on both small days → fails the "no day below start" rule → not shipped.

## Where start loses value (tuning set, by cause)
| size | refused (Σ price) | lateness loss | failed (−½ price) |
|---|---|---|---|
| typical s11 | 3453800 (13.1%) | 1201152 (4.5%) | 0 |
| tight s11 | 23948400 (54.9%) | 1867474 (4.3%) | 0 |
| largest s11 | 4914900 (11.3%) | 1856819 (4.3%) | 0 |
Courier time per delivered order (start, typical s11): deadhead 559 s, wait at restaurant 3 s, delivery leg 765 s.
Cutting deadhead (travel tie-break, 559→452 s) did not raise value: acceptance, not courier time, is the limit.
Tight days are capacity-bound (~2,500 orders max); selecting high price-per-courier-second orders when every courier
is committed (opt4) is the gain. Next step (stage 2): make the density threshold relative to recent offered orders so
2-courier days are not filtered.

## Slowest request
In-process policy+core, start: max 46 ms (typical s12) over the tuning set. Over HTTP (host, 79ba3b5, tmpfs data):
small days 44 ms; larger days not finished inside the time box. Container latency is Builder B's (design-b.md, B4).
