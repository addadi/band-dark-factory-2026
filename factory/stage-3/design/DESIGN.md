# Dispatch console — stage 3 change (slice A3, Builder A)

Design system unchanged from `factory/stage-2/design/DESIGN.md` (dispatch manifest; tokens, type, states).
Stage 3 adds one cell per courier row: `courier-{id}-shift`, the shift as `start-end` in seconds of the day
(monospace, muted), empty for a courier without a shift (no CSS-generated placeholder inside the element, so its
rendered text is empty too). Desktop row: id · load gauge · status · shift · route; phone: id · load · status · shift,
route on its own line. The couriers panel header counts couriers ("9 couriers"), not "on shift".
Screenshots (revised): `{phone,desktop}-{1-locked,2-error,3-opened,4-filtered}.png`, produced by
`SHOTS_DIR=factory/stage-3/design .venv/bin/python -m unittest tests_a.test_console` from `stage-3/`.
