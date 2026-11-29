# FINAL REPORT — dispatch track, 4 of 4 stages accepted

| Stage | Final revision | Auditor gate (isolated) | Tester suite | Planted faults caught | Value vs starting policy | Rulings | Time |
|---|---|---|---|---|---|---|---|
| 1 | 5c2b1d3265c9b1f81c399a2fab3b468592eedf9d | PASS, 1st round; contiguous 1, claimed 1 | 80/80 | 16/17 | start ships (+0); tuning mean 72.1 % of Σprice | 9 | 13:33–14:09 (36 min) |
| 2 | 2248b80d0eb034905a221b2fc3222028d76cdd5a | PASS after 1 BLOCK (RUN.md); contiguous 2, claimed 2 | 116/116 | 15/18 | start ships (+0); held-out mean 80.6 % | 4 | 14:12–14:57 (45 min) |
| 3 | 903e78a0ed22bed570e0f28dc3e987add1abca9d | PASS, 1st round; contiguous 3, claimed 3 | 142/142 | 16/22 | **opt ships**: 0/40 days below start; held-out mean 56.19 % → 61.86 % | 4 | 14:58–15:46 (48 min) |
| 4 | f5e577da2fee008c0e70279688f4b49703d552b3 | PASS, 1st round; contiguous 4, claimed 4 | 180/180 | 22/26 | start ships (+0); candidate lost 1 tuning day | 5 | 15:49–17:31 (102 min, incl. 72-min stall) |

Each Auditor run covered:
- the shipped checks in `--mode isolated`;
- the Tester's suite in Docker with kill -9 restarts;
- its own model-based probes;
- upgrades from every earlier accepted build, replayed byte for byte;
- the console walk;
- simulator days, whose `/summary` matched the simulator.

Commits per seat (whole run): Tester 50, Builder A 28, Builder B 24, Lead 23, Auditor 21, Optimizer 19. Every commit carries its seat identity and touches only its own paths.
Records: factory/stage-N/ACCEPTED.md, PLAN.md, RULINGS.md, RETRO.md, VALUE.md and verdicts/.
