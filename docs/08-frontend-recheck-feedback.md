# Final frontend recheck

**All three previous findings pass on deployed revision `167b2c2`. One editable-form issue remains.** I exercised the deployed JavaScript in Chrome using synthetic order responses intercepted inside the browser.

**High priority — confirming a field can approve the old DOB and erase unsaved corrections.** I opened an order with an assumed-month-first warning, changed the DOB from April 5 to May 4, edited the surname, then clicked **Confirm as read**. The outgoing PATCH contained only the original April 5 DOB. After the successful fixture response, both inputs reverted to their original values and the UI displayed **Ready**. The handler reads `order[f]` even if the reviewer has changed `form[f]`, then replaces the entire form from the response. [App.tsx, confirmField](../frontend/src/App.tsx#L252)

The smallest fix is to disable confirmation while the form has unsaved changes, with a prompt to save or discard them first. Cover both editing the flagged field and editing another field before confirmation. Keep the existing one-field PATCH for a clean form.

## Verified

- Confirming an unchanged DOB sent exactly one field. The UI displayed the returned status and retained the original source quote.
- A delayed **Needs review** response arriving after **Ready** left the correct filter and results visible.
- At a 390-pixel viewport the page remained 390 pixels wide. The 560-pixel table scrolled inside its 316-pixel container.
- The public health endpoint reported `167b2c2` with its database up, and Swagger returned 200. All three frontend tests and the production build passed. Ruff passed. The local backend suite passed 224 tests and skipped two that require disposable PostgreSQL.
- The checkout still has no `agent-sessions/` directory or tracked export files there. Verify the package reviewers receive contains the required agent sessions.
