# Dispatch console — stage 4 change (slice A4, Builder A)

Design system unchanged (`factory/stage-2/design/DESIGN.md`, dispatch manifest). Stage 4:
- `orders-status` gains a sixth option, `cancelled`; a cancelled order's status badge is struck through in the error
  colour (the word still carries the meaning, not the colour alone).
- `summary-cancelled` is a fifth figure in the summary strip (desktop: 5 columns; phone: 2 columns, the value figure
  spanning the last row).
- A second pickup reads `second_pickup o4` in `courier-{id}-route` (the stop's action, as the API names it).
Seed (`tests_a/test_console.py: seed()`) adds three two-restaurant orders and one cancelled scheduled order.
Screenshots: `{phone,desktop}-{1-locked,2-error,3-opened,4-filtered}.png`, via
`SHOTS_DIR=factory/stage-4/design .venv/bin/python -m unittest tests_a.test_console` from `stage-4/`.
