# Dispatch — stage 3

Build and start (no manual setup; Python 3.12 standard library only). From the repository root:

```sh
docker build -t dispatch-s3 stage-3 && docker run -e PORT=8080 -p 8080:8080 dispatch-s3
```

(From inside `stage-3/`: `docker build -t dispatch-s3 . && docker run -e PORT=8080 -p 8080:8080 dispatch-s3`.)

- `PORT` (default 8080): the port the service listens on.
- `DATA_DIR` (default `/data`, created at start): snapshot + journal; kept across a container restart.
- `GET /health` answers `200` once state is loaded.
- `GET /console`: the operations console (served by the service, nothing from another host); enter the ops token.
- This service adds `traffic` (seconds per block by time of day) and courier `shift` at reset, `scheduled_for` on
  `POST /orders`, late courier reports, `eta` on dispatched and picked-up orders, and `POST /_test/import` of an
  export made by an earlier stage's service (upgrade). It keeps courier `capacity`, routes, `GET /couriers` and
  `as_of` on `GET /orders/{id}` and `GET /summary`.

Without Docker: `cd stage-3 && PORT=8080 DATA_DIR=/tmp/dispatch-data python3.12 -m app.server`.

Unit tests (from `stage-3/`): `python3.12 -m unittest discover -s tests_a -t .` and `-s tests_b`; the console test
needs Playwright (`PLAYWRIGHT_BROWSERS_PATH=... <python with playwright> -m unittest tests_a.test_console`).
