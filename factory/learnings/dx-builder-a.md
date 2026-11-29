# Builder A learnings

- 2026-11-29 S1: fsync on this host (btrfs, loaded) costs ~12 ms. A fsync per request under one global lock caps the
  service at ~80 req/s and queues ~600 ms with 50 in flight. Group commit (write under the lock, one shared fsync, every
  response — reads too — waits for what it saw) gave ~1,000 req/s and p99 113 ms in the container. Measure disk cost
  before designing durability; build the kill test (SIGKILL + replay of every received response) in the first slice.
- zsh does not word-split `$VAR` commands: use a shell function for the seat's `git -c ...` prefix.
- Test fixtures: a non-empty string is a valid id/token; build "bad type" lists per field type, not one list for all.
- Wrap every core call (reads too) for `Refusal`; a missed one surfaced as 500 (S6.13).
- Two small writes per HTTP response on keep-alive = ~40 ms Nagle/delayed-ACK stall per call (found by Builder B). Write headers+body once and set TCP_NODELAY; measure with a keep-alive client, not one connection per request.
- S2: a restart script that hardcodes the stage folder silently swaps in the previous stage after the first restart test (34 false failures). Take the stage dir as an argument; check the first failing line names the stage you meant.
- S2: build the console structure (exact children, exact text) and its Playwright test against the API first; styling after. One revision pass found stretched badges and wrapped meta only visible in screenshots.
- S2: a copied stage folder carries the previous RUN.md; when a stage opens, rewrite RUN.md first and run its command as written (Auditor blocker at adf85fb).
- S3: in band send, wrap the message in single quotes: zsh expanded backticks and $ in double quotes and sent a garbled note once.
- S4: hand a peer the exact field names and shapes an upgrade writes before they build to_doc (sent at the start of A1); it removed every key mismatch across three upgrade paths.
