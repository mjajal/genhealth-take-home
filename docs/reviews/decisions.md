# Review decisions

One table per gate: each Codex finding, accept / reject / defer, the reason, and where it was fixed.

## Gate A: research and requirements

Review: `docs/02-research-requirements-feedback.md` (Codex, verdict "changes needed"). Triage at 1:18 PM.

| # | Finding | Decision | Reason | Fixed in |
|---|---|---|---|---|
| 1 | Research said the signature and NPI are on page 3 (they are on page 1); a fake extractor can pass every test even if the real model picks the wrong doctor | Accept | Correct on both counts | `01-research.md` §1 and §7; `02-requirements.md` "Acceptance check on the sample fax" (manual check on the deployed URL, plus a second synthetic layout) |
| 2 | Schema allows a value with no quote and page 0 | Accept | A value with no source is a guess | R6: quote must contain the value, page must be inside the document, "referring" label alone is not accepted; `01-research.md` §3 |
| 3 | Refusal or cut-off reply was grouped with missing fields | Accept | The caller must know "document had no NPI" from "extractor failed" | New R17: no order created, 502 retryable or 422 for a refusal; `01-research.md` §3 and summary 4 |
| 4 | IP limit in research vs per-user limit in R15; open registration allows many accounts | Accept | Only a shared cap protects the bill | R15: per-user daily quota + global daily cap, checked before the model call, 429 and zero model calls; `01-research.md` §6 and summary 9 |
| 5a | Does a valid but implausible DOB stay populated? | Accept | Codex's suggestion: keep `1900-12-05` with a warning | R5 and A2: two outcomes, invalid (cleared) and warning (kept) |
| 5b | What sets the date order; leave an isolated ambiguous numeric date null | Accept in part | Month-first is now a stated fixed decision (US documents). Two-digit years, day-first documents and quote mismatches go null. **Rejected:** nulling every date where both numbers are 12 or less; that would null most US birth dates, including the sample's | A10 |
| 6 | A11 said only invalid PDFs are rejected; oversized or password-protected PDFs are valid PDFs | Accept | Correct | New R18 (checks before the model call and before any order); A11 reworded |
| 7 | Must rows mix company requirements with team decisions | Accept | Cheaper as one list than relabelling every row | New "Whose decision" section |

## Gate B: plan (and test cases)

Review: `docs/03-plan-feedback.md` (Codex, verdict "changes needed"). The test cases were not reviewed (they
did not exist at review time); they were updated here to match. Triage at 1:31 PM.

| # | Finding | Decision | Reason | Fixed in |
|---|---|---|---|---|
| 1 | Rejected fields lose their quote and page; PATCH clears notes and leaves the old source undefined | Accept | A correction must not erase what the fax said | Plan data model: `extraction` (written once, never changed), `field_origins`, `issues` recomputed on every write. Tests A13, U30 |
| 2 | One provider label validates both name and NPI; an NPI for a different clinician would pass | Accept | Exactly the wrong-value case the brief warns about | Schema: `provider_role` and `npi_role`, each field judged on its own (`not_ordering_provider`). R6. Tests U14, U27 |
| 3 | Nothing checks the document is an order; a visit summary's name and DOB would be saved | Accept | A11 promised five empty fields for a non-order | Schema: `is_order`; rule 0 in `accept()` (`not_an_order`). R6. Tests U28, U29 |
| 4 | `medium_confidence` warning contradicts A2; PATCH could clear the age warning; null vs omitted undefined | Accept | Warnings must come from the values, not from who touched them | A2 lists both warnings; `implausible_age` is value-based; PATCH: omitted = unchanged, null = empty. Tests A36, A37, U30 |
| 5a | Define what the cap counts; commit the reservation before the model call | Accept | One line each | Plan upload step 4: caps count model calls, row committed first |
| 5b | Count-then-insert is not atomic; two requests can take the last slot | Defer | The overshoot is bounded by the number of uploads in flight and the cap protects a bill, not correctness. An atomic counter needs dialect-specific SQL for SQLite and Postgres; not worth the minutes today | Plan "Known limits"; README |
| 6 | 80 s timeout + one retry does not bound the request; a bad key was marked retryable | Accept | Correct | `max_retries=0`, `LLM_TIMEOUT_S=60`; new 503 `extraction_unavailable` (not retryable) for our own configuration errors. R17. Tests U22, U23, A30 |
| 7 | `UploadFile` spools to disk, contradicting "never touches disk"; no limit before buffering | Accept | Correct | Temp spooling accepted and documented (A4, plan security); `Content-Length` middleware (413/411) before the body is read. Test A38 |
| 8 | Second fax was the first cut; early deploy does not prove Postgres; verify exports and history at handoff | Accept | Correct | Cut list reordered (second fax last); `/health` runs `SELECT 1`; register on the live URL once auth exists; final acceptance = both faxes, owner read-back, second user's 404. Tests M1, M2, M7, M13 |
| – | Starter upgrade was written as definite | Accept | It is Maulik's decision (Q1) | Plan deployment section |

## Gate A recheck: requirements

Review: `docs/02-requirements-recheck-feedback.md` (Codex, verdict "ready for planning", three details).

| # | Finding | Decision | Reason | Fixed in |
|---|---|---|---|---|
| 1 | Manual create and correction have no evidence rule | Accept | Same point as Gate B #1 | Already fixed there: all inputs get format checks, extracted values need a quote and page, user-entered values are marked `manual`, the original extraction is kept. Tests A8, A13 |
| 2 | A fixed month-first default can silently reverse a lone `04/05/1980`; keep it null without corroboration | Accept in part | The document must now settle the order (`date_order` from the model). **Changed from Codex's suggestion:** with nothing to settle it, the month-first reading is saved with a warning and sent to review, not nulled. It is no longer silent, and a clearly printed US birth date is not thrown away | A10; plan schema `date_order` and warning `assumed_month_first`. Tests U16, U31 |
| 3 | R17 marks every upstream error retryable | Accept | Same as Gate B #6 | Already fixed there: 503 `extraction_unavailable`, not retryable. Tests U23, A30 |

## Gate B recheck: plan

Review: `docs/03-plan-recheck-feedback.md` (Codex, verdict "ready to implement", three details).

| # | Finding | Decision | Reason | Fixed in |
|---|---|---|---|---|
| 1 | `date_order` isn't stored, so `assumed_month_first` can't be recomputed after an unrelated PATCH | Accept | Correct | Plan: `extraction` stores `is_order`, `date_order` and both roles. Test A39 |
| 2 | A non-order keeps the visit summary's name and DOB in `extraction` | Accept | Less PHI kept, simpler rule | Plan rule 0 and data model: observations discarded, only `is_order` kept. R6, U28 |
| 3 | 60 s is the model-call timeout, not an end-to-end deadline | Accept | Correct | Plan LLM design: described as the model-call timeout; total elapsed time logged and measured on the live URL (M4) |
| – | Quotas can be exceeded by concurrent requests | Accept (already deferred at Gate B 5b) | | Plan "Known limits" says best-effort; README will too |

## Gate C: test review and implementation review

Reviews: `docs/04-test-cases-feedback.md` and `docs/05-implementation-feedback.md` (Codex, both "changes
needed", reviewed commit `af67201`). Triage at 2:07 PM.

| # | Finding | Decision | Reason | Fixed in |
|---|---|---|---|---|
| I1 / T1 | Quote check accepts fragments: `Ann` from "Joanne", `王` from "Jones", an NPI inside an 11-digit number | Accept | Real bug: each became a `ready` order | `validation.py`: whole Unicode name tokens, complete digit runs (dashes/spaces allowed inside). Tests: 3 regressions + 4 positive controls |
| I2 | Model's role flag overrides contrary evidence ("Referring Physician" quote; "Visit date" as DOB) | Accept | The document must win over the model's own flag | `validation.py`: a quote/label naming another role with no ordering role → `not_ordering_provider` (NPI judged on its own quote); a DOB quote naming another date type and no birth label → `source_mismatch`. Tests incl. positive cases |
| I3 | Async upload handler blocks the event loop during the model call | Accept | Correct; health checks would stall | `upload_order` is now a plain `def` (thread pool). Test proves `/health` answers in < 3 s during a slow extraction; it fails on the old handler |
| I4 | Concurrent PATCHes can leave values and issues inconsistent | Accept (Postgres) | Correct | PATCH loads the row with `SELECT ... FOR UPDATE`, so edits apply one after another on Postgres. **Not tested**: SQLite ignores row locks and the suite runs on SQLite. Listed in known limits |
| I5 / T2 / T3 | Acceptance script: expected file optional, provider and per-field reason unchecked; no live case with a valid NPI | Accept | Correct | Expected file required; checks issues per field, stored observation (value, page, outcome), provider (letters only, punctuation ignored). New `order-fax-complete.pdf` expects `ready`. A wrong expected value exits 1 (checked) |
| I6 | No README or `agent-sessions/` in the repo yet | Accept | Planned for stage 7-8 | README and session export next |
| T4 | Expired-token test used a nonexistent user | Accept | Correct | Valid vs expired tokens for a real user, on CRUD and upload; 0 model calls, orders, reservations |
| T5 | No API test for a non-order | Accept | | Upload with `is_order=false`: fresh GET has five nulls, `not_an_order`, extraction `{"is_order": false}`, no observed names in the response |
| T6 | 411, wrong MIME with a valid PDF, octet-stream, exact limits, no quota for rejections | Accept | | Tests added (411 via a chunked body) |
| T7 | Quota: yesterday, failed call uses one slot, one user's cap doesn't block another | Accept | | Tests added |
| T8 | Upstream error text in logs or response; health 503 | Accept | | Marker test through the real `ClaudeExtractor` error path; health with a failing session → 503 |
| T9 | A20 used the retired `field_sources`; A13 missed the quote; A14 mixed edit | Accept | | A20 checks SHA-256 of the bytes, filename, origins; A13 compares the full observation; mixed valid+invalid PATCH persists nothing |
| T10 | NPI starting with 2; pinned today/tomorrow and age 120/121; exact reasons | Accept | | `validation.today()` is pinned in tests; exact codes asserted; `2123456784` checked by hand |
| T11 | Tests run startup `init_db()` on the developer database | Accept | Correct | `conftest.py` forces `DATABASE_URL=sqlite://`; checked that no `orders.db` is created |

## Extraction recheck

Review: `docs/05-extraction-recheck-feedback.md` (Codex: the five Gate C regressions are fixed; two high
findings remain). Triage at 2:19 PM.

| # | Finding | Decision | Reason | Fixed in |
|---|---|---|---|---|
| 1 | "Referring physician: Alan Grant MD; Ordering physician: Helen Okafor MD" accepted Alan Grant, and the mixed name "Helen Grant", as ordering provider | Accept | Real bug: a role word anywhere in the quote applied to the whole quote, and name words were matched as a set | `validation.py`: a name must appear as one unbroken run of words, in order; each place it appears must sit under an ordering label (the closest label before it). With no label before it, a quote that names another role, or both roles, goes to review. Same rule for NPIs in a quote with several numbers. Tests: both label orders, the mixed name, an unresolvable quote, two-NPI quotes, and the dual-role positive case |
| 2 | "Visit date: 06/19/2024; DOB: 03/15/1980" accepted 2024-06-19 as DOB and rejected the real one | Accept | Real bug: the birth label applied to the whole quote and parsing took the first date | `dob_in_quote()`: every date in the quote is found with its position and bound to the closest label before it; the birth-labeled date is used. No birth label: only an unlabeled single date counts; other labels or two different dates go to review. The month-first warning uses the same date. Tests: both label orders, word-form dates, two unlabeled dates |
| 3 | "Arjun Raj D.P.M." did not support "Arjun Raj DPM" | Accept | Correct | A run of single letters is one word, so `D.P.M.` and `DPM` compare equal; whole-name boundaries are kept. Tests with both spellings in both directions |

All three real faxes still pass locally against the real model after these changes (same expected files).

## Provider and DOB verification

Review: `docs/05-provider-dob-verification-feedback.md` (Codex: the two recheck examples are fixed live;
three related cases remain). Triage at 2:27 PM.

| # | Finding | Decision | Reason | Fixed in |
|---|---|---|---|---|
| 1 | A label written after its value ("Helen Okafor MD (ordering); Alan Grant MD (referring)", "03/15/1980 (DOB); 06/19/2024 (visit date)") was ignored, and the label before carried across the `;` into the next entry: the wrong doctor and the visit date became `ready` | Accept | Real bug | `validation.py`: a quote is split into entries (`;`, `|`, newline, wide gaps, or a comma that starts a new "... physician:" field). A value is bound by a parenthetical right after it, else by the labels in its own entry. Tests: both examples, both values, both entry orders, and comma-joined entries |
| 2 | "DOB: unknown; Received: 06/19/2024" saved June 19 as the DOB | Accept | Real bug | A birth label whose entry holds no date means the document says the DOB is missing; no other date is used. Tests: "unknown", a blank line, both orders |
| 3 | "Birth Date: 03/15/1980" and "Ordering and referring physician: Helen Okafor MD" were sent to review | Accept | Correct | "date:" after "birth" is no longer an other-date label; role words that sit together ("ordering and referring", "ordering/referring") are one person's two roles. Two roles naming two people in one entry still go to review. Tests for each |

All three real faxes still pass locally against the real model after these changes.
Known limit, written down: entries are split on punctuation and spacing; a quote that runs two people's
fields together with no separator and no parenthetical goes to review rather than being guessed.

## Provider and DOB edge cases

Review: `docs/05-provider-dob-edge-cases-feedback.md` (Codex added 12 tests to `test_validation.py`;
7 passed, 5 failed). Triage at 2:36 PM.

| # | Finding (failing tests) | Decision | Reason | Fixed in |
|---|---|---|---|---|
| 1 | "Ordering **or** referring provider" saved a name and an NPI (`unspecified-role`, `unspecified-npi-role`) | Accept | A choice of roles leaves the role undecided | `_role_kind`: only "and", "&" or a comma joins two roles as one person's; "or" and "/" make the role undecided → review. **This changes my own earlier test:** "Ordering/referring physician" was accepted as dual-role; it now goes to review (`test_slash_role_field_is_undecided`), and the dual-role test uses "&" |
| 2 | "Guarantor DOB" accepted as the patient's DOB, and with both printed the patient's DOB was rejected (`only-guarantor-dob`, `patient-leap-day-with-guarantor`) | Accept | Real bug: the label wasn't tied to its subject | `NOT_PATIENT` words (guarantor, insured, subscriber, policyholder, spouse, parent, guardian, responsible party, emergency contact, caregiver) turn a birth label into a non-patient date; a blank "Guarantor DOB:" no longer marks the patient's DOB missing |
| 3 | Same doctor listed as "Referring physician" and "Prescriber" was rejected (`same-physician-explicitly-prescribes`) | Accept | An explicit prescriber entry supports the name | `_ordering_role_ok`: one explicit ordering entry for this exact name or number is enough; without one, any other or undecided role still sends it to review. The NPI goes through the same function but is checked on its own quote |

All 12 of Codex's new tests pass, and so do the 201 earlier ones (214 total with the slash-role test).
All three real faxes pass locally against the real model.

## Final build review

Review: `docs/07-final-build-feedback.md` (Codex, on live `7a98b3d`: the five edge cases pass; one DOB
defect and one submission item open). Triage at 2:41 PM.

| # | Finding | Decision | Reason | Fixed in |
|---|---|---|---|---|
| 1 | `DOB: 03/15/1980 (guarantor)` became the patient's DOB; with `(patient)` and `(guarantor)` dates both present, the patient's DOB was cleared | Accept | Real bug: a parenthetical after a date was only read when it named a date type, so "(guarantor)" was ignored | `dob_in_quote`: whose date it is comes from the label in front **and** the qualifier right after it. 7 tests (guarantor only, both orders, the guarantor date itself, and three controls); the 3 bug cases fail on the previous code and pass now |
| 2 | README names `agent-sessions/`, which is not in the repo yet (R12) | Accept | It is the remaining submission step | Session export is next; the README location will be checked against the delivered package |

## Frontend (06-frontend.md), built at 2:49 PM

Not separately reviewed by Codex (06-frontend.md Q3: reviewed with the code at Gate D). Checks run:
FT1 (`npm test`, 3 tests), FT2 (`npm run build` clean), FT3 (3 pytest tests: API routes, /docs, /health and
auth unchanged with the app mounted; nothing mounted without it), Docker image built and run locally (UI at /,
API unchanged, sample fax acceptance 0 failures), browser FM1–FM6 against the local container (wrong password,
register, review screen with evidence, invalid then valid NPI edit, fake PDF → "Upload a PDF file" with no
retry, delete, sign out; no patient data in localStorage, URL or console). Cut: the second-account check of FM5
in the browser (covered by API tests A17/A18).

## Quota enforcement (requested by Maulik, 2:57 PM)

Replaces the deferred Gate B finding 5b (count-then-insert could overshoot under concurrency).

- Caps: 20 extractions per user and 100 globally per UTC day (`USER_DAILY_UPLOADS`, `GLOBAL_DAILY_UPLOADS`;
  the global default was 200).
- `_reserve_quota` takes `pg_advisory_xact_lock` on Postgres, counts, inserts the reservation and commits
  before the model call; the commit (or the rollback on a 429) releases the lock. SQLite uses an in-process lock.
- Timeouts and other failed calls count (the reservation is already committed); uploads rejected before the
  model and uploads refused by the quota use nothing (existing tests A23–A27, A28, A31, A32).
- `tests/test_quota_concurrency.py`: 12 simultaneous uploads against real Postgres; exactly 3 pass a user cap
  of 3 and exactly 4 pass a global cap of 4. **Checked that both tests fail with the lock removed** (12 of 12
  got through). CI runs them against a Postgres service container.
- README: "Quota rules", "Privacy and logging", and the missing-NPI reliability example.

## Final frontend review

Review: `docs/08-frontend-review-feedback.md` (Codex: core browser workflow works live; three UI findings).
Triage at 3:05 PM.

| # | Finding | Decision | Reason | Fixed in |
|---|---|---|---|---|
| 1 | A correct value with a warning (assumed month-first date, medium confidence) can't be confirmed: saving the same value sends no PATCH | Accept | Real gap: the warning asks for confirmation and there was no way to give it | "Confirm as read" button on fields with a confirmable warning; sends only that field, redraws from the server's response. Browser check (stubbed API): one PATCH `{"patient_dob": "1980-04-05"}`, origin "entered by hand", quote still shown. Server side already tested: confirming clears the warning (A39), an age warning stays (A37); no confirm button for the age warning |
| 2 | An older, slower list response overwrites the selected filter; a previous error stays after a success | Accept | Real race | The list effect ignores superseded responses and clears the error on each request. Browser check: slow "Needs review" then fast "Ready" → Ready rows with Ready selected; the earlier error cleared |
| 3 | At 390 px the six-column table widens the whole page | Accept | Correct | Table in a focusable, labelled scroll region. Browser check at 390 px: page width 390, the table scrolls inside |

No frontend unit test was added for 1 and 2 (the frontend tests cover `api.ts` only); they were checked in the browser.

## Frontend recheck

Review: `docs/08-frontend-recheck-feedback.md` (Codex on live `167b2c2`: the three earlier findings pass; one
form issue). Triage at 3:14 PM.

| # | Finding | Decision | Reason | Fixed in |
|---|---|---|---|---|
| 1 | "Confirm as read" with unsaved edits sent the old saved value, then replaced the form from the response: the old DOB was approved and the edits were lost | Accept | Real bug | The button is disabled while the form differs from the saved order, with "Save or discard your changes first."; a "Discard changes" button restores the saved values. Browser check (stubbed API): editing the flagged field, and editing another field, each disable the button, send no PATCH and keep the edit; a clean form still sends the one-field PATCH |

## Synthetic order confirmation recheck

Review: `docs/08-synthetic-order-confirmation-feedback.md` (Codex on live `383604d`; the unsaved-edits fix is
confirmed). Triage at 3:32 PM.

| # | Finding | Decision | Reason | Fixed in |
|---|---|---|---|---|
| 1 | P2: an edit typed while a save or confirm request is pending is lost when the response replaces the form | Defer (accepted limitation, as the review says) | Narrow timing window; 25 minutes before the deadline is not the time for another UI change. The fix is to disable the inputs while a request is pending | README "Trade-offs and known limits" |

## Agent session export (3:32 PM)

The Claude Code "Implementation" session is in `agent-sessions/`, exported with the app's own export and then
redacted of personal details unrelated to the task (listed in `agent-sessions/README.md`). Scanned before
committing: no API keys or login tokens. Codex sessions are not exported (Maulik's decision); their output is
the `docs/*-feedback.md` files.
