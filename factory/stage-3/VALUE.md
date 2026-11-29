# Stage 3 — VALUE (Optimizer)

Selector: `stage-3/app/policy_select.py` **`POLICY = "opt"`**, i.e. `stage-3/app/policy_opt.py`
(4ac85a1749386af47ba8d8a283ac07483f28130f). Zero mark: `stage-3/app/policy_start.py` (O1, ce07e1f).

## Command (in-process: judges' `world.World` at stage 3 played against Builder B's core + a policy file)
```
cd factory/stage-3/optimizer      # C = worktree of 8af6ca97b3c715ff11eff86089a9032cc76fac6f/stage-3 (B1+B2 core)
/home/guy/src/tlv-buildathon-2026/.venv/bin/python lab.py $C/app/policy_start.py <tune|holdout|final> --core $C
/home/guy/src/tlv-buildathon-2026/.venv/bin/python lab.py ../../../stage-3/app/policy_opt.py <set> --core $C
python3.12 table.py <start runs> <opt runs>
```
Days: make_day(seed, stage=3) with traffic, shifts, scheduled orders and late reports (5%, up to 600 s).
Sizes: small 40 orders/2 couriers/3 restaurants; typical 3000/120/120 (defaults); largest 5000/200/300;
tight 5000/60/300; light 500/200/300. Seeds: tuning 11,12; held-out 101–104; final 9001–9002 (run once, after the
candidate was frozen).
Day value = Σ `world.value` over the simulator's orders; **equals the service's `/summary` value on every one of the
40 days** (control), and no day raised a simulator error.
**Zero mark measured twice, independently:** policy_start on my stand-in core (`minicore3.py`, written from the
contract) and on Builder B's core 8af6ca9 give identical values on every tuning day compared.

## Result
| set | days | below start | equal | above | start mean % | opt mean % | opt − start (min) |
|---|---|---|---|---|---|---|---|
| tuning | 10 | 0 | 1 (small s12) | 9 | 56.10 | 58.96 | 0 |
| held-out | 20 | 0 | 0 | 20 | 56.19 | 61.86 | +844 |
| final | 10 | 0 | 1 (small s9002) | 9 | 56.52 | 59.94 | 0 |

Slowest request, in-process policy + core: opt 167.7 ms, start 150.0 ms (largest s9001). Container latency is
Builder B's (B3).

## What changed and why (policy_opt vs policy_start, two lines in the plan walk)
1. A held order takes the courier's room from dispatch to dropoff, so a planned pickup is never placed where the
   courier cannot yet be dispatched it (the stage-2 finding).
2. A planned order's pickup departure is no earlier than `ready_at − 1800` (the dispatch window), before the
   shift-end check. Start plans scheduled orders on couriers whose shift ends before the order can be dispatched;
   those orders wait for the §1.4 guard (11–44 guard dispatches per day under start, 0 under opt) and fail.
o1 (change 1 alone) was below start on light s11 (−2,613); change 2 is what makes it hold everywhere.

## Tuning set
| seed | size | top (Σ price) | start | start % | opt | opt % | opt − start | slowest ms start/opt |
|---|---|---|---|---|---|---|---|---|
| 11 | small | 339900 | 107741 | 31.7 | 125595 | 36.95 | 17854 | 1.0/1.0 |
| 12 | small | 377600 | 150229 | 39.79 | 150229 | 39.79 | 0 | 0.2/0.2 |
| 11 | typical | 26443800 | 14406912 | 54.48 | 15377911 | 58.15 | 970999 | 42.8/35.0 |
| 12 | typical | 25535400 | 15274428 | 59.82 | 16232727 | 63.57 | 958299 | 41.9/35.1 |
| 11 | largest | 43593000 | 25478655 | 58.45 | 27044136 | 62.04 | 1565481 | 100.5/87.5 |
| 12 | largest | 43331000 | 27110565 | 62.57 | 28515262 | 65.81 | 1404697 | 76.6/96.6 |
| 11 | tight | 43596400 | 12960683 | 29.73 | 13959647 | 32.02 | 998964 | 38.8/41.4 |
| 12 | tight | 43405500 | 13018509 | 29.99 | 14418303 | 33.22 | 1399794 | 44.7/46.7 |
| 11 | light | 4266500 | 4117357 | 96.5 | 4223604 | 98.99 | 106247 | 3.7/3.1 |
| 12 | light | 4489700 | 4396200 | 97.92 | 4446767 | 99.04 | 50567 | 2.9/14.5 |
min(opt−start) = 0; days = 10; below start: 0; equal: 1
opt %: min 32.02, mean 58.96; start %: min 29.73, mean 56.1

## Held-out set
| seed | size | top (Σ price) | start | start % | opt | opt % | opt − start | slowest ms start/opt |
|---|---|---|---|---|---|---|---|---|
| 101 | small | 342900 | 115326 | 33.63 | 183507 | 53.52 | 68181 | 0.2/0.9 |
| 102 | small | 319000 | 100734 | 31.58 | 169017 | 52.98 | 68283 | 0.1/0.2 |
| 103 | small | 386900 | 117005 | 30.24 | 148344 | 38.34 | 31339 | 0.2/0.2 |
| 104 | small | 303000 | 188542 | 62.23 | 189386 | 62.5 | 844 | 0.2/0.2 |
| 101 | typical | 26157900 | 15427330 | 58.98 | 16784482 | 64.17 | 1357152 | 70.1/33.6 |
| 102 | typical | 25837600 | 15943358 | 61.71 | 16530431 | 63.98 | 587073 | 72.3/48.9 |
| 103 | typical | 26225900 | 16019443 | 61.08 | 17282013 | 65.9 | 1262570 | 52.3/48.0 |
| 104 | typical | 26224400 | 14445739 | 55.09 | 15710400 | 59.91 | 1264661 | 49.0/53.3 |
| 101 | largest | 43896700 | 27469260 | 62.58 | 29437879 | 67.06 | 1968619 | 66.4/107.0 |
| 102 | largest | 43018200 | 26489707 | 61.58 | 27918489 | 64.9 | 1428782 | 75.6/91.2 |
| 103 | largest | 43533200 | 26597095 | 61.1 | 28696105 | 65.92 | 2099010 | 69.8/102.0 |
| 104 | largest | 43555400 | 24274117 | 55.73 | 27071103 | 62.15 | 2796986 | 100.1/95.5 |
| 101 | tight | 43859800 | 10177435 | 23.2 | 12880416 | 29.37 | 2702981 | 22.3/38.4 |
| 102 | tight | 42899300 | 11412489 | 26.6 | 12781299 | 29.79 | 1368810 | 38.1/36.3 |
| 103 | tight | 43588600 | 11959709 | 27.44 | 13249236 | 30.4 | 1289527 | 55.2/32.6 |
| 104 | tight | 43551700 | 9920010 | 22.78 | 13074398 | 30.02 | 3154388 | 36.5/45.7 |
| 101 | light | 4291100 | 4150614 | 96.73 | 4249778 | 99.04 | 99164 | 2.5/2.2 |
| 102 | light | 4269100 | 4177762 | 97.86 | 4217851 | 98.8 | 40089 | 15.0/1.7 |
| 103 | light | 4494800 | 4356889 | 96.93 | 4458028 | 99.18 | 101139 | 2.5/6.3 |
| 104 | light | 4256000 | 4116758 | 96.73 | 4226810 | 99.31 | 110052 | 2.6/2.4 |
min(opt−start) = 844; days = 20; below start: 0; equal: 0
opt %: min 29.37, mean 61.86; start %: min 22.78, mean 56.19

## Final set
| seed | size | top (Σ price) | start | start % | opt | opt % | opt − start | slowest ms start/opt |
|---|---|---|---|---|---|---|---|---|
| 9001 | small | 452900 | 176390 | 38.95 | 211756 | 46.76 | 35366 | 1.7/2.9 |
| 9002 | small | 371600 | 157693 | 42.44 | 157693 | 42.44 | 0 | 1.8/20.2 |
| 9001 | typical | 25962200 | 14492961 | 55.82 | 15809785 | 60.9 | 1316824 | 78.1/81.9 |
| 9002 | typical | 26245900 | 15908256 | 60.61 | 16551818 | 63.06 | 643562 | 77.7/74.7 |
| 9001 | largest | 43606700 | 26640338 | 61.09 | 27665644 | 63.44 | 1025306 | 150.0/167.7 |
| 9002 | largest | 43002500 | 25647198 | 59.64 | 27188008 | 63.22 | 1540810 | 84.8/99.3 |
| 9001 | tight | 43559000 | 11495184 | 26.39 | 13196998 | 30.3 | 1701814 | 65.0/74.4 |
| 9002 | tight | 43020600 | 11977184 | 27.84 | 13316125 | 30.95 | 1338941 | 62.6/49.0 |
| 9001 | light | 4374400 | 4209413 | 96.23 | 4343140 | 99.29 | 133727 | 83.1/13.7 |
| 9002 | light | 4302800 | 4139161 | 96.2 | 4261604 | 99.04 | 122443 | 17.1/33.1 |
min(opt−start) = 0; days = 10; below start: 0; equal: 1
opt %: min 30.3, mean 59.94; start %: min 26.39, mean 56.52
