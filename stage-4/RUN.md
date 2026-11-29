# Dispatch — stage 4

Build and start (no manual setup; Python 3.12 standard library only). From the repository root:

```sh
docker build -t dispatch-s4 stage-4 && docker run -e PORT=8080 -p 8080:8080 dispatch-s4
```

(From inside `stage-4/`: `docker build -t dispatch-s4 . && docker run -e PORT=8080 -p 8080:8080 dispatch-s4`.)

- `PORT` (default 8080): the port the service listens on.
- `DATA_DIR` (default `/data`, created at start): snapshot + journal; kept across a container restart.
- `GET /health` answers `200` once state is loaded.
- `GET /console`: the operations console (served by the service, nothing from another host); enter the ops token.
- This service adds `POST /orders/{id}/cancel` (customer), courier `offline` and `undo` reports, two-restaurant
  orders (`second_restaurant_id`, stop `second_pickup`, report `second_picked_up`), `status=cancelled`, a `cancelled`
  count in `GET /summary`, and `POST /_test/import` of an export made by any earlier stage's service (upgrade).
- It keeps `traffic` and courier `shift` at reset, `scheduled_for`, late reports and `eta`, courier `capacity`,
  routes, `GET /couriers`, and `as_of` on `GET /orders/{id}` and `GET /summary`.

Without Docker: `cd stage-4 && PORT=8080 DATA_DIR=/tmp/dispatch-data python3.12 -m app.server`.

Unit tests (from `stage-4/`): `python3.12 -m unittest discover -s tests_a -t .` and `-s tests_b`; the console test
needs Playwright (`PLAYWRIGHT_BROWSERS_PATH=... <python with playwright> -m unittest tests_a.test_console`).
