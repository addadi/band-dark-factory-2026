# Dispatch — stage 1

Build and start (no manual setup; Python 3.12 standard library only):

```sh
docker build -t dispatch-s1 stage-1 && docker run -e PORT=8080 -p 8080:8080 dispatch-s1
```

- `PORT` (default 8080): the port the service listens on.
- `DATA_DIR` (default `/data`, created at start): snapshot + journal; kept across a container restart.
- `GET /health` answers `200` once state is loaded.

Without Docker: `cd stage-1 && PORT=8080 DATA_DIR=/tmp/dispatch-data python3.12 -m app.server`.

Unit tests: `cd stage-1 && python3.12 -m unittest discover -s tests_a -t .` (and `tests_b`).
