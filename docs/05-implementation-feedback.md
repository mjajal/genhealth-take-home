# Implementation review

**Verdict — changes needed before submission.** Reviewed commit `af67201`. The two recorded live runs demonstrate that scanned documents can reach the extractor, produce a persisted order, and be read back only by its owner. The most important remaining defect is that contradictory or incomplete source evidence can produce a `ready` order.

## Findings

| Priority | Location | Impact and recommended fix |
|---|---|---|
| **High** | `backend/app/validation.py` lines 106, 165–173 · R5–R6 | The quote check accepts fragments. In isolated checks, surname `Ann` passed against “Patient: Joanne”, surname `王` passed against “Patient: Jones”, and NPI `1234567893` passed against the 11-digit string `12345678930`. Each otherwise complete order became `ready` with zero issues. Compare complete Unicode name tokens and complete digit groups. Preserve punctuation tolerance, and require a nonempty normalized match. Add all three as negative tests with matching positive controls. |
| **High** | `backend/app/validation.py` lines 145–162 · R2, R4–R6 | The model's ordering-role flag can override explicit contrary evidence. An extraction marked `ordering` with both quote and label saying “Referring Physician: Alan Grant MD” was accepted. A claimed DOB supported only by “Visit date: 03/15/1980” was also accepted. Both orders became `ready`. When supplied evidence explicitly identifies a different role or date type, clear the field and send it to review. Include positive cases where separate order evidence establishes the same clinician as prescriber. |
| **Medium** | `backend/app/orders.py` lines 138–152 · R9, R11, R16 | The asynchronous upload handler calls the synchronous Claude client directly. With the supplied single-worker Uvicorn command, the event loop cannot serve other requests during that call, including the health probe. Keep the synchronous client and run the handler as a regular FastAPI `def` using the underlying file object, or await an asynchronous extractor. Verify that a health check completes while a slow fake extraction is in progress. |
| **Medium** | `backend/app/orders.py` lines 85–90 · R1, A2–A3 | Concurrent edits can leave persisted values and review status inconsistent. I loaded one order in two local database sessions, filled the missing provider name in one and the missing NPI in the other. Both values persisted, yet the order said the provider name was missing and lost its manual origin. Use a version check with a conflict response, or serialize updates to the row before recomputing issues and origins. Test the two-edit case with a fresh readback. |
| **Medium** | `backend/scripts/acceptance.py` lines 18, 56–60 and `backend/samples/referral-fax-no-npi.expected.json` · R2–R4, R6 | The second live run recorded the correct provider, but its expected JSON omits both the provider and the field-specific missing-NPI reason. Both live fixtures expect a null NPI. Add those assertions, make the expected file mandatory for an acceptance run, and exercise one complete synthetic fax with a valid ordering-provider NPI. The acceptance record also leaves the second fax's page/quote check open. |

## Submission status

At the reviewed commit, the submission repository had no tracked root `README.md` or `agent-sessions/` files. GenHealth explicitly requires the agent exports with the submission (R12). Verify the actual repo link or zip contains them, and include the live URL plus register, token and upload steps in the README (R16). An export bundled separately with the submission can satisfy R12 if reviewers receive it.

## Verification

- Re-ran the backend suite with in-memory SQLite and mocked extraction. **115 passed in 7.81 seconds.** Ruff passed.
- Independently checked the public service. `/health` returned `{"ok":true,"database":"up"}`, and `/docs` returned HTTP 200. [Public health endpoint](https://genhealth-orders-api.onrender.com/health) · [Public API docs](https://genhealth-orders-api.onrender.com/docs)
- The team's recorded real-model uploads took 14.7 seconds and 3.7 seconds. Both owner readbacks and cross-user checks passed. I used those recorded runs for fax accuracy and exercised the additional validation and edit cases locally. [Recorded acceptance results](acceptance-results.md)
