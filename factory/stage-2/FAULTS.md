# Stage 2 planted faults (light run)

Judged: app 8362d9f (A1–A3, B1–B2 d8103ca, O1 d10eeb2 policy files) with the Tester's committed suite at 5fc7e81cfefa679512abe3966f464613364e040f (sections S2–S11, CAPA, UPG, PST, PAY, CAP, REP, GRD; CON and S12 excluded for speed) via audit/faultrun.sh; copies in /var/tmp/dx-auditor/faults/.

| id | rank | clause | fault | result | first failing test |
|---|---|---|---|---|---|
| g01 | 1 | §Capacity | dispatch ignores capacity (courier holds more than capacity) | detected | FAIL S11.1-export-import-roundtrip [explicit] |
| g02 | 2 | §Routes | route may change the next stop of a courier on its way | SURVIVED |  |
| g03 | 3 | §Reports | wrong_order never raised (unknown order -> wrong_state) | detected | FAIL REP.1-wrong-order [explicit] |
| g04 | 4 | §Reports | any held stop reportable (first-stop rule dropped) | detected | FAIL REP.2-first-stop-rule [explicit] |
| g05 | 5 | §Shared travel | pay share divided by held orders, not orders on board | detected | FAIL PAY.2-shared-travel-two-restaurants [explicit] |
| g06 | 6 | §Reading the past | as_of hides an event at exactly as_of | detected | FAIL PST.1-order-as-of [explicit] |
| g07 | 7 | §Reading the past | order placed at exactly as_of is 404 | detected | FAIL PST.1-order-as-of [explicit] |
| g08 | 8 | §Reading the past | as_of value: undelivered penalty one second early | detected | FAIL PST.2-summary-as-of [explicit] |
| g09 | 9 | §Routes | routes omits the reporter's own changed route | detected | FAIL S6.12-list-status [explicit] |
| g10 | 10 | §Capacity | order_ids not in dispatch order | detected | FAIL CAP.2-hold-up-to-capacity [explicit] |
| g11 | 11 | §Capacity | reset accepts float capacity | SURVIVED |  |
| g12 | 12 | §Reading the past | live summary never applies the undelivered penalty | detected | FAIL PST.2-summary-as-of [explicit] |
| g13 | 13 | §Shared travel | dispatch seeds pay 10 (pay wrongly includes pre-pickup) | detected | FAIL PAY.1-shared-travel-one-restaurant [explicit] |
| g14 | 14 | §Capacity/§1.4 | guard acts at promised_by < at (stage-1 f01) | detected | FAIL GRD.1-guard-capacity-idle [implied] |
| g15 | 15 | §Shared travel | export loses pay (wrong money after import) | SURVIVED |  |
| g16 | 16 | §Upgrades | import skips checksum (v1 and v2) | detected | FAIL S11.5-import-invalid-422 [explicit] |
| g17 | 17 | §Reports | picked_up refused at at == ready_at | detected | FAIL S6.12-list-status [explicit] |
| g18 | 18 | §Routes | GET /couriers in insertion order, not courier_id order | SURVIVED |  |

Catch rate 14/18 (the survivors below).

## Survivors
- g15 (§Shared travel, §11): the export document drops `pay`; after an import mid-trip the ledger's `courier` part loses the pay accumulated before the export. Behaviour the suite must cover: a courier with ≥2 orders on board, one leg done, export → reset → import → deliver: ledger `courier` equals `min(600 + pay)` with the pre-export share included.
- g18 (§Routes): `GET /couriers` is in `courier_id` order. The suite's reset lists couriers already sorted. Behaviour: reset with couriers listed out of order (`c10`, `c2`, `c1`) → `GET /couriers` returns `c1`, `c10`, `c2` (string order); the console rows likewise.
- g02 (guard step 2, "on its way keeps its next stop"): equivalent for `policy_start` (it only appends); recheck when `policy_opt` ships.
- g11 (core float capacity): equivalent — `validate.py` rejects it first (probe2: reset capacity 2.0 → 422).

## Re-run after R13 (checks commit 5982597d6faf7c404ff967aa7a5f9bac2b76ca91)
- g15 detected: PAY.6 fails on the g15 build (courier part 800 vs 860); PAY.6 and CAPA.5 pass on app 8362d9f.
- g18 equivalent: `server.py` sorts the courier ids itself (`GET /couriers` handler, line 152), so the core's order is not observable over HTTP — confirmed in the g18 copy.

Catch rate: 15/18 detected; 3 equivalent (g02, g11, g18); no open survivor.

## B3-fix code (journal policy diff, 582c381) — planted on changed lines only (`audit/faults_b3.json`), sections S2 CAP CAPA UPG PST
| id | fault | result |
|---|---|---|
| h01 | replay ignores nested policy deletions | survived — also invisible in my restart check (equivalent in the days played) |
| h02 | replay ignores top-level policy deletions | survived — same |
| h03 | diff omits changed (not new) nested policy keys | SURVIVED; my restart check (`/var/tmp/dx-auditor/polrestart.py`: 14 orders, 3 couriers capacity 2, kill -9, compare export) shows the policy differs after the restart |
| h04 | journal carries no policy changes | SURVIVED; same check: state differs after the restart |

CAP.6 passes on h03 and h04 although the journal then loses the policy plans. The lost plans change later decisions only, never a response already sent, so no requirement clause breaks (§2 "every response … stays true"): note for the next stage, not a blocker.
