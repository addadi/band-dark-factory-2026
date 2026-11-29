# Dispatch console — design (stage 2, slice A3, Builder A)

## Brief
- **Audience:** the operations team on shift, reading the live day on a laptop at a desk or on a phone on the floor.
- **Primary job:** answer "how is the day going, who is carrying what, which orders need attention" in one glance:
  the four summary numbers, each courier's load and remaining route, the orders of one status.
- **Required states:** locked (before a successful open: no summary, courier or order on the page); loading;
  opened (summary, couriers, orders); filtered (orders of one status, possibly none); error (token is not the ops
  token: `console-error` visible with a message, no part of the day shown); other failure (service unreachable/5xx:
  a status line, not `console-error`); empty day (no couriers or no orders).
- **Constraints:** served by the service, inline CSS/JS only, no font or script from another host; exact
  `data-testid` structure (containers hold only their rows; summary values plain decimal integers; load `1/2`;
  route `pickup o4 > dropoff o4`, empty when idle; order courier empty when none).

## Three directions
1. **Control room** — dark full-bleed dashboard, neon status colours, big KPI tiles. Rejected: its identity is the
   generic generated-dashboard default (dark + KPI tiles + gradients) and says nothing about dispatch.
2. **Map first** — a 400×400 city grid with couriers and routes drawn as polylines, lists beside it. Rejected for
   this stage: the map is not required, it buries the required textual states, and at phone width it is unreadable.
3. **Dispatch manifest** — a light, paper-like manifest: each courier is a line on a delivery manifest whose route
   reads like a ticket strip (`pickup o4 > dropoff o4`), with the load shown as a small capacity gauge; orders are a
   ledger-style list. **Chosen**: the anchor (the route as a printed ticket strip, the load as filled slots) is
   specific to this product, the text the tests read *is* the visual, and it reads well on paper-white at both widths.

## Product-specific anchor
The courier row: `c7  ●●○○ 2/4  to_pickup  pickup o12 > pickup o15 > dropoff o12 > dropoff o15` — a capacity gauge
(filled slots = held orders) next to the exact `2/4` text, and the route set in a monospace ticket strip.

## Tokens
| token | value | use |
|---|---|---|
| `--paper` | `#f6f3ec` | page background |
| `--sheet` | `#fffdf8` | panels |
| `--ink` | `#1f2328` | text (contrast 15:1 on paper) |
| `--muted` | `#5c6370` | labels (5.9:1) |
| `--rule` | `#d9d3c7` | hairlines |
| `--accent` | `#b4441c` | brand stamp, focus ring, primary button |
| `--idle` / `--pickup` / `--dropoff` | `#5c6370` / `#9a5b00` / `#1d6b45` | courier status badges (text ≥ 4.5:1 on their tint) |
| `--placed` / `--dispatched` / `--picked` / `--delivered` | `#5c6370` / `#9a5b00` / `#1d4f91` / `#1d6b45` | order status badges |
| `--error` | `#a3221b` | error banner |
Spacing scale 4 / 8 / 12 / 16 / 24 / 32 px; radius 6 px; one shadow `0 1px 0 var(--rule)`.

## Type
System stack only (no remote fonts): `ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif` for
text; `ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace` for ids, routes and numbers (tabular figures).
Sizes 12 / 14 / 16 / 20 / 28 px; summary numbers 28 px monospace.

## Components
Token bar (label + text input + Open + Refresh), error banner (`role="alert"`), status line (`aria-live`),
summary strip (4 figures with labels + 3 secondary totals), courier manifest (rows: id, gauge + load, status badge,
route strip), order list (select filter; rows: id, status badge, courier, price, promised_by), empty-state lines
outside the containers.

## Responsive behaviour
≥ 900 px: summary strip across, couriers and orders side by side (3fr / 2fr). < 900 px: one column; the route strip
wraps; the token bar stacks (input full width, buttons side by side).

## States
- Locked: token bar and a one-line hint; summary/couriers/orders sections hidden and empty.
- Loading: buttons disabled, status line "Reading the day…".
- Opened: all sections; status line "Day read at second N".
- Filtered/empty: the `orders` container is empty and a hint "No orders with status X" shows outside it.
- Error: `console-error` visible with the service's message; every day section emptied and hidden.
- Failure: status line "Could not reach the service (…)"; the previous day stays cleared.

## Accessibility
Labels bound to the input and select; buttons are `<button>`; visible focus ring (2 px accent); error banner is
`role="alert"`; status line `aria-live="polite"`; colour never the only signal (status badges carry the word);
contrast ≥ 4.5:1 for all text.

## Critique and revision (one pass)
v1 (rendered at 390 px and 1280 px, every state): status badges stretched to the full grid cell, reading as empty
form fields; the order meta (`price · promised by`) wrapped mid-phrase in the 2fr column. Revision: badges sized to
their text (`justify-self: start`), order meta shortened to `8400 ag. · by 5625 s`, right-aligned and unwrapped on
desktop (left-aligned on its own line at phone width), full wording kept in its `title`. Screenshots in this folder
are of the revised page: `{phone,desktop}-{1-locked,2-error,3-opened,4-filtered}.png`, produced by
`SHOTS_DIR=factory/stage-2/design .venv/bin/python -m unittest tests_a.test_console` from `stage-2/`.
Seed data: `tests_a/test_console.py: seed()` (6 restaurants, 9 couriers of capacity 1–4, 64 order attempts, reports).
