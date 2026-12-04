# Acceptance results (live)

Final run: Fri Dec 4, 2026, 3:13 PM ET against **https://genhealth-orders-api.onrender.com**, deployed commit
`c7d92d8` (reported by `/health`), Render free web service + free Postgres, real model `claude-sonnet-5-5`.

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
| Upload time, end to end (client side) | 16.9 s | 2.9 s | 2.8 s |
| Result | **0 failures** | **0 failures** | **0 failures** |

Earlier runs on the same service: sample fax 14.7 s, 6.3 s and 7.3 s (commit `02c9dd7`), 6.7 s (`df0250e`), 7.0 s (`af441a7`), 6.6 s (`c4ad16e`), 6.7 s (`2e19cca`), 14.3 s (`a9194e7`), 15.4 s (`067bf2a`), all with 0 failures.

Also checked on the live URL:
- `/health` → `{"ok":true,"database":"up","version":"c7d92d8"}` (proves the Postgres connection and the commit).
- `/docs` → 200; `GET /orders` without a token → 401.
- The README's curl walkthrough and its PowerShell walkthrough, each run as a new user: register, token,
  upload, list all worked.
- A deliberately wrong expected provider ("Gregory House MD") makes the script exit 1 (run locally).

Quotes (M3): the script prints each stored quote and page. I read the provider and NPI quotes from the local
runs of all three faxes against the documents and they match (sample: `Arjun Raj D.P.M` and
`Prescriber NPI: 9182734556` on page 1; second fax: `Ordering Physician: Helen Okafor, MD` on page 2; third:
`NPI: 1679576722` on page 1). The quotes from the live runs and the patient-field quotes were not read one by one.

Fresh clone (M9, M10): cloned the GitHub repo into an empty folder (commit `7278002`, no `.env` in it),
`docker compose up --build` → API healthy on Postgres, register, token and create-order work, and upload
answers 503 without an API key, as the README says. Tests in the clone were not re-run (same commit as CI).

Covers manual checks M1, M2, M4, M5, M12, M13, M14 in `04-test-cases.md`. M7 (session export) was done afterwards: see
`agent-sessions/README.md`.

Automated suite: 226 backend tests (including the two Postgres quota concurrency tests, run in CI) and 3 frontend tests pass, ruff clean, CI green on the pushed commit.

Frontend (`a9194e7`, live): `/` serves the app (title "Order Intake", JS asset 200), `/docs` 200, `/orders` without a
token 401. The full browser flow (FM1-FM6) was checked against the same image run locally in Docker.

Last code deploy checked: `a94289d` (3:14 PM, a frontend-only change after `c7d92d8`): `/health` reports it, `/docs` 200,
and the sample fax passes again (16.0 s, 0 failures). The other two faxes were not re-run on `a94289d`; the backend
is identical to `c7d92d8`.
