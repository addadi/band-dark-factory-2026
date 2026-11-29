# dx-auditor learnings
- S1 prep: the judges' simulator exposes `world.make_day/World/Http` (importable with sys.path to the kickoff test dir; black box). `harness run --build <dir>` exists for light runs on a Dockerfile directory.
- Probes are written from the spec before code exists: unknown product behaviour (policy refusal) must be SKIP, never FAIL.
- Next: write fault patterns (faults.json) as each slice passes; keep plant runs under 10 s each by running only the Tester's fast suite.
- S1 gate: a shell `PORT` env var leaked into my script variable and clashed with another process's port — use script-private names (AUD_PORT). Probes that compare exports must run before any replay/stale probe (stale refusals are stored per R4).
- Scenario sizes must copy the Optimizer's lab sizes exactly (customers=5 for "small") or values will not match; the whole fault+probe+scenario gate fits in ~6 minutes when S12 is left out of fault runs (12 s per fault).
- Next stage: write fault patterns while slices land, and compare simulator `/summary` value with VALUE.md at the first gate run.
