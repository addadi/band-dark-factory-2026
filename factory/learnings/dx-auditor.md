# dx-auditor learnings
- S1 prep: the judges' simulator exposes `world.make_day/World/Http` (importable with sys.path to the kickoff test dir; black box). `harness run --build <dir>` exists for light runs on a Dockerfile directory.
- Probes are written from the spec before code exists: unknown product behaviour (policy refusal) must be SKIP, never FAIL.
- Next: write fault patterns (faults.json) as each slice passes; keep plant runs under 10 s each by running only the Tester's fast suite.
