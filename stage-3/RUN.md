# Dispatch — stage 2

Build and start (no manual setup; Python 3.12 standard library only). From the repository root:

```sh
docker build -t dispatch-s2 stage-2 && docker run -e PORT=8080 -p 8080:8080 dispatch-s2
```

(From inside `stage-2/`: `docker build -t dispatch-s2 . && docker run -e PORT=8080 -p 8080:8080 dispatch-s2`.)

- `PORT` (default 8080): the port the service listens on.
- `DATA_DIR` (default `/data`, created at start): snapshot + journal; kept across a container restart.
- `GET /health` answers `200` once state is loaded.
- `GET /console`: the operations console (served by the service, nothing from another host); enter the ops token.
- Stage 2 adds courier `capacity` (1–4) at reset, routes in every order/report/tick response, `GET /couriers`,
  `as_of` on `GET /orders/{id}` and `GET /summary`, and `POST /_test/import` of a stage-1 export (upgrade).

Without Docker: `cd stage-2 && PORT=8080 DATA_DIR=/tmp/dispatch-data python3.12 -m app.server`.

Unit tests (from `stage-2/`): `python3.12 -m unittest discover -s tests_a -t .` and `-s tests_b`; the console test
needs Playwright (`PLAYWRIGHT_BROWSERS_PATH=... <python with playwright> -m unittest tests_a.test_console`).
