# Stage 2 — VALUE (Optimizer)

Selector: `stage-2/app/policy_select.py` `POLICY = "start"` (unchanged). Candidate `stage-2/app/policy_opt.py`
(d98060bb00d3a24aa5be011f4d166bc6ab5b1370) is committed but **not switched on**: it is below start on one held-out day
(typical s102, −39,065 = −0.15%), and both my mandate and R8 revert a change that loses anywhere held-out.

## Command (in-process: judges' `world.World` at stage 2 played against Builder B's core + a policy file)
```
cd factory/stage-2/optimizer      # C = worktree of d8103ca/stage-2 (B1+B2 core)
/home/guy/src/tlv-buildathon-2026/.venv/bin/python lab.py $C/app/policy_start.py tune --core $C
/home/guy/src/tlv-buildathon-2026/.venv/bin/python lab.py ../../../stage-2/app/policy_opt.py holdout --core $C
python3.12 table.py <start runs> <opt runs>
```
Day value = Σ `world.value` over the simulator's orders; equals the service's `/summary` value on every day played.
Sizes: small 40 orders/2 couriers/3 restaurants; typical 3000/120/120 (make_day defaults); largest 5000/200/300;
tight 5000/60/300; light 500/200/300; capacities 1–3 as make_day(stage=2) draws them.
Seeds: tuning 11,12; held-out 101–104; final 9001–9002 (not looked at: no candidate frozen for shipping).

**Zero mark measured twice, independently:** policy_start d10eeb2 on my own stand-in core (`minicore2.py`) and on
Builder B's core d8103ca give identical values on all 10 tuning days. No day broke (no simulator error).

## Tuning set: start vs candidate o1 (= policy_opt)
| seed | size | top (Σ price) | start | start % | opt | opt % | opt − start | slowest ms start/opt |
|---|---|---|---|---|---|---|---|---|
| 11 | small | 339900 | 128853 | 37.91 | 128853 | 37.91 | 0 | 0.8/1.3 |
| 12 | small | 377600 | 277034 | 73.37 | 277034 | 73.37 | 0 | 0.2/0.2 |
| 11 | typical | 26443800 | 24688640 | 93.36 | 24739567 | 93.56 | 50927 | 36.1/52.3 |
| 12 | typical | 25535400 | 24038468 | 94.14 | 24069728 | 94.26 | 31260 | 84.3/79.1 |
| 11 | largest | 43593000 | 41559718 | 95.34 | 41911157 | 96.14 | 351439 | 156.7/133.3 |
| 12 | largest | 43331000 | 41685769 | 96.2 | 42028223 | 96.99 | 342454 | 138.7/169.7 |
| 11 | tight | 43596400 | 20731375 | 47.55 | 21545460 | 49.42 | 814085 | 42.2/49.0 |
| 12 | tight | 43405500 | 21774788 | 50.17 | 22451332 | 51.72 | 676544 | 40.9/37.7 |
| 11 | light | 4266500 | 4266500 | 100.0 | 4266500 | 100.0 | 0 | 6.4/2.8 |
| 12 | light | 4489700 | 4489700 | 100.0 | 4489700 | 100.0 | 0 | 3.2/8.4 |
min(opt−start) = 0; days = 10; below start: 0; equal: 4
opt %: min 37.91, mean 79.34; start %: min 37.91, mean 78.8

## Held-out set: start vs candidate o1
| seed | size | top (Σ price) | start | start % | opt | opt % | opt − start | slowest ms start/opt |
|---|---|---|---|---|---|---|---|---|
| 101 | small | 342900 | 229339 | 66.88 | 229339 | 66.88 | 0 | 0.7/0.6 |
| 102 | small | 319000 | 199632 | 62.58 | 199632 | 62.58 | 0 | 0.1/0.1 |
| 103 | small | 386900 | 280825 | 72.58 | 280825 | 72.58 | 0 | 0.5/0.3 |
| 104 | small | 303000 | 198111 | 65.38 | 198111 | 65.38 | 0 | 0.2/0.1 |
| 101 | typical | 26157900 | 24170440 | 92.4 | 24467153 | 93.54 | 296713 | 83.9/109.6 |
| 102 | typical | 25837600 | 24552673 | 95.03 | 24513608 | 94.88 | -39065 | 85.0/92.8 |
| 103 | typical | 26225900 | 24654243 | 94.01 | 24730907 | 94.3 | 76664 | 69.9/88.3 |
| 104 | typical | 26224400 | 24410248 | 93.08 | 24579410 | 93.73 | 169162 | 56.3/67.4 |
| 101 | largest | 43896700 | 42105865 | 95.92 | 42503695 | 96.83 | 397830 | 177.7/160.3 |
| 102 | largest | 43018200 | 41132095 | 95.62 | 41377320 | 96.19 | 245225 | 157.7/189.0 |
| 103 | largest | 43533200 | 41246441 | 94.75 | 41896642 | 96.24 | 650201 | 119.0/174.3 |
| 104 | largest | 43555400 | 40555092 | 93.11 | 41062361 | 94.28 | 507269 | 161.4/142.2 |
| 101 | tight | 43859800 | 20788159 | 47.4 | 21033375 | 47.96 | 245216 | 56.7/45.0 |
| 102 | tight | 42899300 | 20967433 | 48.88 | 21272444 | 49.59 | 305011 | 68.8/66.9 |
| 103 | tight | 43588600 | 20742754 | 47.59 | 21008649 | 48.2 | 265895 | 105.0/49.1 |
| 104 | tight | 43551700 | 20438271 | 46.93 | 20960924 | 48.13 | 522653 | 47.0/51.2 |
| 101 | light | 4291100 | 4280767 | 99.76 | 4291100 | 100.0 | 10333 | 4.1/9.5 |
| 102 | light | 4269100 | 4245069 | 99.44 | 4269100 | 100.0 | 24031 | 4.7/5.0 |
| 103 | light | 4494800 | 4486262 | 99.81 | 4494800 | 100.0 | 8538 | 2.2/2.9 |
| 104 | light | 4256000 | 4256000 | 100.0 | 4256000 | 100.0 | 0 | 9.1/6.1 |
min(opt−start) = -39065; days = 20; below start: 1; equal: 5
opt %: min 47.96, mean 81.06; start %: min 46.93, mean 80.56

## Where start loses value
- Refusals: typical ≈3–4% of Σprice, tight ≈45–50% (capacity-bound), largest ≈3%.
- Lateness: typical ≈2–3%, tight ≈4–5%.
- Failed orders (−½ price): 2–17 per day on typical/largest/tight. Cause: the starting policy counts only orders
  *on board* against capacity, so it plans a pickup where the courier already holds `capacity` orders; the courier
  cannot be dispatched it until a delivery frees room, the plan's timing is wrong, and some orders reach the guard.
- o1 (held orders take room until dropoff) removes every failed order and gains on 15 of 20 held-out days
  (largest +0.6–1.5%, tight +0.6–1.2%, light to 100%), equal on 4 small days, but refuses more (112 vs 103 on
  typical s102) and loses there.
- h1 (start's admission, o1's placement when an executable place meets the same bar): also below start on typical
  s102 (−43,321). Dropped. o2 (density filter relative to accepted orders, from stage 1): below start on typical. Dropped.

## Slowest request (in-process policy + core)
start 177.7 ms, o1 189.0 ms (largest days). Over HTTP / in the container: Builder B's B3 numbers.

## O3 — decision-identical faster policy_start (prepared, not committed to the product)
`optimizer/cand/start_fast.py`: same file as policy_start except `best_insertion`. It computes the walk state after each
plan prefix once (`_init`/`_step`), then for each pickup position extends one state through the dropoff positions:
O(n²) steps per courier instead of O(n³), with the same steps in the same order.
Equivalence: `checkrun.py` with `cand/check_fast.py` asserts on every admit that both `best_insertion`s return the
same result. Over 30 days (10 tuning + 20 held-out) and 81,240 admits: no mismatch, and every day's value equals the
start runs above. Admit time over the 30 days: 553 s → 199 s. Worst single admit (fast measured first, typical s11):
5.8 ms vs 21.2 ms. Measured second, the fast version's max (≤109 ms) includes GC triggered by the reference call.
Capacity 4 for all 200 couriers (largest s11, `cap4.py`), policy_start as committed: POST /orders p99 20.5 ms,
max 111 ms in-process.
Commit condition (PLAN O3): only if B3's container timing attributes a request over 500 ms to the policy.
