# Acceptance results (live)

Run on Fri Dec 4, 2026, 1:55 PM ET against **https://genhealth-orders-api.onrender.com** (Render, free web
service + free Postgres), with `backend/scripts/acceptance.py` and the real model (`claude-sonnet-5-5`).
Each run registers a new user, uploads, reads the order back as the owner, checks that a second user gets 404
and that no token gets 401, then compares with the expected JSON in `backend/samples/`.

| Check | Sample CPAP fax (4 pages, image-only) | Second synthetic fax (2 pages, image-only) |
|---|---|---|
| Patient | Marie / Curie | ROSA / DELGADO (stored as printed) |
| DOB | `1900-12-05` kept, `implausible_age` warning | `1957-07-04` (printed "July 4, 1957") |
| Ordering provider | Arjun Raj D.P.M (prescriber, page 1), not the referring Gregory House MD | Helen Okafor, MD (page 2) |
| NPI | null, `invalid_npi`, read as `9182734556` on page 1 | null, `not_found`; the referring doctor's valid NPI on page 1 was **not** used |
| Status | `needs_review` | `needs_review` |
| Owner read-back = upload response | PASS | PASS |
| Second user → 404, no token → 401 | PASS | PASS |
| Upload time, end to end (client side) | 14.7 s | 3.7 s |
| Result | **0 failures** | **0 failures** |

Also checked on the live URL: `/health` → `{"ok":true,"database":"up"}` (proves the Postgres connection),
`/docs` → 200, `GET /orders` without a token → 401.

Covers manual checks M1, M2, M4, M5, M13 in `04-test-cases.md`. M3 (quotes against the fax): checked for the sample
fax (quotes from the local spike run, all on page 1 as stated). Not checked for the second fax: the script does
not print quotes.

Same checks passed locally first (5.6 s and 5.5 s). Automated suite: 115 tests pass, ruff clean.
