# Stage 4 — VALUE (Optimizer)

Selector: `stage-4/app/policy_select.py` **`POLICY = "start"`** (6528e51, O1 PASS fd338c0). The candidate
`stage-4/app/policy_opt.py` (182b7d7) is committed but **not switched on**: on B's real core it is below start on
one tuning day (small s11, −6,645), and the Lead's RULING (17:15) makes any day below start, on any set, block the
flip. It carries no further: stage 4 is the last stage.

## Command (in-process: judges' `world.World` at stage 4 played against Builder B's core + a policy file)
```
cd factory/stage-4/optimizer      # C = worktree of 68ed53f/stage-4 (core.py and history.py identical to d3f6fac)
/home/guy/src/tlv-buildathon-2026/.venv/bin/python lab.py $C/app/policy_start.py <tune|holdout> [--only sizes] --core $C
/home/guy/src/tlv-buildathon-2026/.venv/bin/python lab.py ../../../stage-4/app/policy_opt.py <set> --core $C
python3.12 table.py <start runs> <opt runs>
```
Days: make_day(seed, stage=4): traffic, shifts, scheduled, late reports, cancels, couriers going offline, undone
reports (mistakes 2%), two-restaurant orders. Sizes as in stage 3. Seeds: tuning 11,12; held-out 101–104.
Control: on the real core the simulator's day value (cancelled orders 0) equals the service's `/summary` value on
every day played (start and opt, tuning and held-out), no simulator error.
My stand-in core (`minicore4.py`) does **not** reproduce B's core exactly at stage 4 (e.g. small s11 start 60,717
vs 70,425); every number below is from B's real core.

## Starting policy (zero mark), real core
Tuning: small 70,425 / 186,145; typical 13,268,363 / 13,699,150; tight 11,204,226 / 11,607,887;
light 4,025,910 / 4,248,391 (runs/r_s_tuneR.txt; largest in runs/r_s_tuneL.txt).

## Candidate policy_opt 182b7d7 vs start, real core
Small and light days, tuning + held-out (runs/q_*.txt, order: tune small 11,12, light 11,12; held-out small
101–104, light 101–104):
- start: 70425, 186145, 4025910, 4248391, 189448, 108927, 133515, 108667, 3997946, 3995153, 4136112, 3950632
- opt:   63780, 186145, 4077773, 4307044, 204698, 160873, 148749, 164869, 4131579, 4076779, 4332834, 4108719
→ tuning small s11 **−6,645 (below start)**; small s12 equal; every held-out small/light day above start.

Held-out typical, largest, tight:
| seed | size | top (Σ price) | start | start % | opt | opt % | opt − start | slowest ms start/opt |
|---|---|---|---|---|---|---|---|---|
| 101 | typical | 26157900 | 14311482 | 54.71 | 15229375 | 58.22 | 917893 | 64.3/76.0 |
| 102 | typical | 25837600 | 13952442 | 54.0 | 14971079 | 57.94 | 1018637 | 85.7/91.5 |
| 103 | typical | 26225900 | 14789360 | 56.39 | 15622810 | 59.57 | 833450 | 59.6/114.0 |
| 104 | typical | 26224400 | 13478457 | 51.4 | 14672701 | 55.95 | 1194244 | 82.5/53.2 |
| 101 | largest | 43896700 | 24873241 | 56.66 | 26546023 | 60.47 | 1672782 | 121.6/184.7 |
| 102 | largest | 43018200 | 23278781 | 54.11 | 25047289 | 58.22 | 1768508 | 133.8/126.2 |
| 103 | largest | 43533200 | 24069322 | 55.29 | 26138223 | 60.04 | 2068901 | 92.3/136.7 |
| 104 | largest | 43555400 | 22329816 | 51.27 | 24579487 | 56.43 | 2249671 | 94.0/92.6 |
| 101 | tight | 43859800 | 9648266 | 22.0 | 11468949 | 26.15 | 1820683 | 52.9/43.4 |
| 102 | tight | 42899300 | 10299146 | 24.01 | 11389821 | 26.55 | 1090675 | 50.5/47.1 |
| 103 | tight | 43588600 | 10150410 | 23.29 | 11133855 | 25.54 | 983445 | 53.4/28.9 |
| 104 | tight | 43551700 | 8870466 | 20.37 | 10874382 | 24.97 | 2003916 | 44.1/53.2 |
min(opt−start) = 833450; days = 12; below start: 0; equal: 0
opt %: min 24.97, mean 47.5; start %: min 20.37, mean 43.62

Held-out overall: 20 of 20 days above start. Tuning: 1 below (small s11), 1 equal, the rest above on the days run.

## Variants tried (none clean)
- `cand/c.py` (capacity change only): below start on held-out light 101 and 103.
- `cand/w2.py`, `cand/cw2.py` (dispatch window only at the shift-end check): below start on tuning light s12
  (−15,237).
- `cand/w.py` = window change alone: same small-day values as policy_opt.

## Slowest request
In-process policy + core on the real core: start 133.8 ms, opt 184.7 ms (held-out largest). Container: Builder B's
B3 (2b7cb68, selector start).
