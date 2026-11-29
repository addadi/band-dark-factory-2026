# Stage 3 gaps / readings (Tester)
- Dispatch time vs shift (R14): tests only assert no dispatch to an off-shift courier at the request's at and at T; the conflict case (a late report straddling a shift boundary) is not constructed.
- Late report with the courier's first report and `delivered` below `dispatched_at`: only the picked_up bound is stated; delivered is never tested below dispatched_at.
- eta of an upgraded courier: the upgrade rule (R15 derivation) is tested via an independent model; the spec's own words ("when and where it set out") leave the exact imported value to that rule.
- Starting-policy refusals (3/4 rule) make scenarios depend on the policy; scenarios place couriers at the restaurant and skip when the policy dispatches differently (GRD.1, CAP.4, REP.*).
- Scheduled-order dispatch window (1,800 s before ready_at) is policy, not a requirement: not tested.
- Traffic: rates between 5 and 120 only; very large day lengths not tested.
