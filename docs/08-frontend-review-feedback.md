# Final frontend review

**Verdict — the core browser workflow works.** The deployed app let me register, sign in, upload the synthetic two-page fax, see its provider evidence on page 2, correct the missing NPI, and read the saved order after reload. Three UI findings remain.

| Priority | Where | Reproduced behavior | Suggested fix and check |
|---|---|---|---|
| High | `frontend/src/App.tsx` lines 217–225 · F6–F7, A2, A10 | A reviewer cannot confirm a correct value with an extraction warning. On the deployed UI with a browser-local fixture for an assumed month-first DOB, I entered the same date and clicked Save. The browser sent zero PATCH requests and the order stayed in review. The same comparison applies to medium-confidence values. | Add a field-level “Confirm as read” action for warnings that manual confirmation can resolve. Send just that field and use the returned status. Test that the original quote remains available and that an implausible-age warning still survives confirmation. |
| Medium | `frontend/src/App.tsx` lines 119–121 · F5, F10 | Older list requests can overwrite the selected filter. I delayed the Needs review response, selected Ready, let Ready return, and released the older response. Ready stayed selected while the table displayed a Needs review row. The same effect also leaves a prior list error visible after success. | Ignore superseded requests or abort them on filter changes. Reset the error and associate results with the active filter. Test responses arriving in reverse order and a failed request followed by a successful one. |
| Low | `frontend/src/App.tsx` line 179 and `frontend/src/theme.css` line 45 | With one order on a 390-pixel viewport, the page expanded to 575 pixels. The six-column table makes the whole page scroll horizontally. | Confine horizontal scrolling to an accessible table container or use a compact mobile list. Verify the page stays at viewport width while all fields remain reachable. |

## What passed

- **Live Chrome, revision `067bf2a` at the start of the review.** Registration, sign-out, wrong-password feedback, sign-in, invalid-PDF rejection without a retry button, and a real synthetic fax upload. The review showed provider evidence on page 2. An invalid NPI received a field error, a valid correction changed the order to Ready, and the correction persisted after refresh.
- **Live Chrome, revision `ff0a974`.** Manual creation, ordinary filter transitions, readback after sign-out and sign-in, and both canceling and confirming deletion passed. A browser-local 401 returned the app to sign-in. The revisions differ in headings and footer presentation. A synthetic fax order remains in the first disposable reviewer account after the browser run stopped waiting for a filter result. The manual order in the second account was deleted.
- **Local checks.** All 3 frontend tests passed and the TypeScript/Vite production build succeeded. Ruff passed. The backend suite passed 224 tests, including the trailing-guarantor DOB regression. Two PostgreSQL quota concurrency tests were skipped locally because they need a disposable PostgreSQL database.

## Submission status

The reviewed repository has no tracked files under `agent-sessions/`, although the README says the exports are there. GenHealth requires agent session exports in the delivered package. Verify the repo, zip or accompanying submission files contain them before sending.
