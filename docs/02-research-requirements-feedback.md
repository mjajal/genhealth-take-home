# Research and requirements review

**Verdict — Changes needed.** The requirements capture all five tasks on page 1 of the assessment and the submission conditions on page 2, including the public upload endpoint, agent session exports, Git history, language constraints, three-hour limit and email deliverables. The main gap is how the team will tell whether the deployed service extracted the right values.

## Research findings

| # | Priority | Where | Finding and suggested fix |
|---|---|---|---|
| 1 | High | `01-research.md` lines 17–19, 109–117 · assessment p. 1, task 2 · demo pp. 1–3 | The example puts the signature and NPI on page 3. Both appear on page 1. Page 3 identifies Gregory House as the clinical summary reviewer. A canned extractor can pass every proposed automated test even if the real model selects him or never reads the scan. Correct the page reference, keep the deterministic tests, and add a manual acceptance check through the deployed upload endpoint against the expected result below. Repeat with a different synthetic layout containing a missing field to check the unseen-document path. |
| 2 | High | `01-research.md` lines 54–60 · `02-requirements.md` R5–R6, A4 | The extraction schema permits a plausible value with no supporting quote and page 0. A nonempty name or valid date can therefore pass the listed checks even when its source is unknown. Define a per-field rule for accepting a value. Require a relevant snippet and a page within the uploaded document, and route absent or contradictory support to review. Include a case where a high-confidence provider name is supported only by a “Referring Physician” label. A model-generated quote still needs checking against the fax during acceptance. |
| 3 | Should fix | `01-research.md` lines 58–60, 124 · `02-requirements.md` R6, R11, A11 | A refusal or truncated response is grouped with missing fields. A caller needs to know whether the document lacked an NPI or the extractor failed before reading it. Specify the API response and database outcome for each. A distinct retryable error with no order created is one simple choice for truncation or timeout. If failed attempts are persisted, record the extraction failure explicitly and define how to retry it. [Anthropic structured-output failure modes](https://platform.claude.com/docs/en/build-with-claude/structured-outputs#invalid-outputs) |
| 4 | Should fix | `01-research.md` lines 98–107 · `02-requirements.md` R15 | The research suggests an optional IP limit, while R15 describes a per-user limit that protects the LLM bill. Open registration also allows multiple accounts. State which limit the MVP actually provides. If a spending ceiling is intended, define a shared budget or quota before the paid call and check that an over-quota upload makes zero model calls. |

## Requirements findings

| # | Priority | Where | Finding and suggested fix |
|---|---|---|---|
| 5 | Should fix | `02-requirements.md` R5–R6, A2, A10 · demo pp. 1–2 | DOB handling leaves two decisions open. A10 defaults to US dates while R6 sends ambiguous dates to review. R5 flags an implausible age while A2 clears values that fail checks. Define what establishes date order for an unfamiliar fax and whether a valid but implausible DOB remains populated. The supplied packet supports US month/day order through dates such as `02/24/24`. Suggested sample outcome below. For an isolated ambiguous numeric date with no locale evidence, leave DOB null and record why. |
| 6 | Should fix | `02-requirements.md` A11 and R11 · `01-research.md` lines 103–105 | A11 says only invalid PDFs are rejected. A structurally valid PDF can exceed the chosen byte or page limit or require a password. State that blank or unrelated documents receive field-level review only after they pass upload checks. Specify rejection before the model call and before creating an order for disallowed files. |
| 7 | Clarify | `02-requirements.md` R5, R8, R9, R16 · assessment pp. 1–2 | Several “Must” rows combine a company requirement with a team decision. Keep the decisions, but label their origin so they can be changed deliberately. For example, GenHealth requires public authenticated upload and owner isolation. Render, self-registration, a one-minute walkthrough, a 404 for cross-owner requests and the age threshold are team choices. |

## Expected result for the supplied fax

The four PDF pages yield zero characters through plain text extraction. Page 1 contains all five requested values. Page 2 repeats the patient identifiers and labels a different physician as referring. Page 4 is blank.

| Field | Expected result under the proposed validation policy |
|---|---|
| Patient first and last names | `Marie` and `Curie`, as printed on page 1. |
| DOB | Page 1 reads `12/05/1900`. Recommend retaining `1900-12-05` with an age warning. The impossible signature date belongs to a separate field. |
| Ordering provider | `Arjun Raj D.P.M` from the prescriber block on page 1. Credential punctuation may be normalized. |
| NPI | The source reads `9182734556` on page 1. Under A2, persist a null validated NPI and retain the observed digits and reason in review notes. I independently checked the prefixed Luhn calculation against the CMS example. The sample fails and the example passes. [CMS check-digit specification](https://www.cms.gov/Regulations-and-Guidance/Administrative-Simplification/NationalProvIdentStand/Downloads/NPIcheckdigit.pdf) |
| Saved order | `needs_review`. Fetch the order as its owner and compare the persisted fields and notes with the upload response. |
