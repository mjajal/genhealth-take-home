# Acceptance results (live)

Final run: Fri Dec 4, 2026, 2:13 PM ET against **https://genhealth-orders-api.onrender.com**, deployed commit
`02c9dd7` (reported by `/health`), Render free web service + free Postgres, real model `claude-sonnet-5-5`.

Run from `backend/` with `scripts/acceptance.py <url> "<pdf>" "<expected.json>"`. Each run registers a new
user, uploads, reads the order back as the owner, checks that a second user gets 404 and no token gets 401,
then compares values, per-field issue codes and the stored observation with the expected file.

| Check | Sample CPAP fax (4 pages, image-only) | `referral-fax-no-npi.pdf` (2 noisy pages) | `order-fax-complete.pdf` (1 page) |
|---|---|---|---|
| Patient | Marie / Curie | ROSA / DELGADO (as printed) | Tomas / Reyes |
| DOB | `1900-12-05`, `implausible_age` warning | `1957-07-04` (printed "July 4, 1957") | `1964-03-22` |
| Ordering provider | Arjun Raj D.P.M, page 1; not the referring Gregory House MD | Helen Okafor, MD, page 2 | Priya Natarajan, MD |
| NPI | null, `invalid_npi`, read as `9182734556` on page 1 | null, `not_found`; the referring doctor's valid NPI on page 1 was not used | `1679576722`, page 1 |
| Status | `needs_review` | `needs_review` | `ready`, no issues |
| Owner read-back, second user 404, no token 401 | PASS | PASS | PASS |
| Upload time, end to end (client side) | 7.3 s | 2.9 s | 2.9 s |
| Result | **0 failures** | **0 failures** | **0 failures** |

Earlier runs of the sample fax on the same service took 14.7 s and 6.3 s.

Also checked on the live URL:
- `/health` → `{"ok":true,"database":"up","version":"02c9dd7"}` (proves the Postgres connection and the commit).
- `/docs` → 200; `GET /orders` without a token → 401.
- The README's curl walkthrough and its PowerShell walkthrough, each run as a new user: register, token,
  upload, list all worked.
- A deliberately wrong expected provider ("Gregory House MD") makes the script exit 1 (run locally).

Quotes (M3): for all three faxes the script prints each stored quote and page; they match the documents (the
sample's `Prescriber NPI: 9182734556` and `Arjun Raj D.P.M` on page 1; `Ordering Physician: Helen Okafor, MD`
on page 2 of the second fax; `NPI: 1679576722` on page 1 of the third). Not every quote of every run was read.

Covers manual checks M1, M2, M4, M5, M12, M13, M14 in `04-test-cases.md`. Still open at this point: M7
(session export) and M9/M10 (fresh-clone run).

Automated suite: 154 tests pass, ruff clean, CI green on the pushed commit.
