# Stage 1 gaps / readings (Tester)
- §10 "different path" with the same key: a caller has exactly one POST path (customer /orders, courier own /reports, ops /ticks) so it cannot be exercised over HTTP. Not tested.
- §4 where the Idempotency-Key header validity sits in the check order (body step vs key step) is silent; tests only assert 422 for a bad key, never its precedence against stale_time.
- §6 `price`/`at` sent as `8400.0` (JSON float with zero fraction): spec says "integer"; not tested either way. Booleans and 8400.5 are tested as 422.
- §5 whitespace/odd forms of Authorization (extra spaces, other schemes): silent; not tested.
- §1.4 equality (at == promised_by): spec says "past"; R2 lets the guard act at equality; tests only assert strictly past.
- §9 value of an undelivered order at exactly promised_by+1800: read as "not past" -> no value yet (S9.8). Reading, flagged.
- §11 tamper detection: reading = a modified document is "a document the service did not produce" -> 422 (S11.5).
- §2 data volume latency is owned by Builder B; Tester only checks the 1 s per-call limit on every call.
