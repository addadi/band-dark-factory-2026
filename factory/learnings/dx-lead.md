# Lead learnings

- 2026-11-29 stage 1 opened 13:32:55+02:00. Seats were not in the room at start; added all five.
- Stage 1: ~36 min. Biggest sinks: Optimizer silent 26 min, then the freeze waited 7 min on O2; a latency chase against my own budget (rule own budgets at once); post-pass nit changes. Stage-2 rules address all three.
- A handle contains "/": use `sed "s|..|..|"`, never `s/../../`, when templating messages.
- Copy a stage folder with `git archive <accepted rev> stage-N | tar -x`, never `cp -r` (that copies ignored local files).
