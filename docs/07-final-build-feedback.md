# Final build review

**Verdict — the deployed build passes all five previously failing cases. One patient-DOB defect and one required submission item remain open.**

| Priority | Finding | Action |
|---|---|---|
| Submission blocker · R12 | The README says the transcripts are in `agent-sessions/` (line 208). That directory is absent from the reviewed checkout and Git tree. The acceptance record also marks M7 open. GenHealth requires the agent sessions with the submission. | Include the exports in the actual repository, zip or accompanying submission files. Verify that a reviewer can open them from the delivered package and that the README names the correct location. |
| High · R2, R5–R6 | In `backend/app/validation.py` lines 194–199, a parenthetical after a date is used only when it names a date type. A parenthetical naming the person is discarded. In a local check, `DOB: 03/15/1980 (guarantor)` became the patient's DOB and the order became `ready`. With `DOB: 02/29/2000 (patient) \| DOB: 03/15/1980 (guarantor)`, the actual patient DOB was cleared. | Determine whose date it is from both the field label and its immediately attached qualifier. A guarantor-only date should yield a null patient DOB and `needs_review`. With both dates present, save `2000-02-29`. Keep the passing patient-only and prefix-label cases as controls. |

## Verification

- Independently checked live revision `7a98b3d`. The health endpoint reported the database up, Swagger returned 200, and an unauthenticated request for orders returned 401. [Health](https://genhealth-orders-api.onrender.com/health) · [Swagger](https://genhealth-orders-api.onrender.com/docs)
- Ran the full backend suite on the matching checkout with in-memory SQLite and mocked extraction. **214 passed in 9.57 seconds**, and Ruff passed. All 13 shared-form and ambiguous-role cases passed in a focused run, including the five that failed in the previous review.
- All three recorded real-model fax uploads passed on `c4ad16e`. Git confirms the backend is identical on live revision `7a98b3d`. The DOB evidence above was checked locally through validation and order-status calculation. [Recorded fax results](acceptance-results.md)
