# Tester learnings
- Stage 1: tests are tests of a service nobody has seen yet; my first monitor bug (unseeded courier model) blocked five slices for a few minutes. Next time: run the harness against a 20-line fake service before the first commit.
- Scenario worlds must put a courier next to the restaurant, or the service legitimately refuses (starting policy 3/4 rule) and the test fails for the wrong reason.
- A replayed 2xx must not be re-applied to the invariant model (keys seen -> structural checks only).
- Keep-alive latency (Nagle, ~40 ms/response) was found by a Builder, not by me: add a per-call latency histogram to the suite output next stage.
- Docker restart (`docker kill -s KILL` + `docker start`) in run_docker.sh covers §2 cheaply; ~40 s for the whole suite.
- Stage 2: the monitor model (capacity, routes, on-its-way) caught nothing on its own so far, but it forced every scenario through the spec's own rules; keep driving scenarios through a spec-following courier driver (drv.py) rather than hand-built requests.
- A driver created after the scenario started lost the leave times: keep that bookkeeping in the client, per response, not in the driver.
- Time went to false failures from my own scenarios (refused orders, unseeded model after a raw reset); next stage: write the fake-service smoke test first.
