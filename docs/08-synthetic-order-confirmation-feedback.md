# Synthetic order confirmation recheck

Reviewed deployed revision `383604d` in Chrome. The original DOB and surname regression is fixed. The timing issue below was accepted for the take-home submission.

## Accepted limitation

**P2 — An edit made while a save or confirmation is pending can disappear.** With an unchanged synthetic order, click **Confirm as read** for the DOB. Hold the PATCH response and type a new surname. The input accepts it. Release the response and the surname reverts to its saved value while the form displays **Saved**. The same sequence reproduces with **Save changes** after correcting the DOB. In both cases the outgoing request contains only the DOB.

The inputs stay editable while the request is pending, and both success handlers replace the whole form with the response. [Order inputs](../frontend/src/App.tsx#L313) · [Save handler](../frontend/src/App.tsx#L241) · [Confirmation handler](../frontend/src/App.tsx#L260)

## Verified behavior

| Scenario | Observed result |
| --- | --- |
| Edit the flagged DOB, the surname, or both before confirming | All three cases disabled **Confirm as read**, displayed the save-or-discard prompt, and sent no PATCH on an attempted confirmation. |
| Revert the DOB or discard both edits | Confirmation became available again. Discard restored both original values without sending a request. |
| Save both corrections and reopen | The browser sent exactly `patient_dob: 1980-05-04` and `patient_last_name: EditedSurname`. Both values appeared on reopening the fixture. |
| Confirm an unchanged DOB | Only the saved DOB, `1980-04-05`, was sent. The original fax quote remained visible. |

The Chrome checks used the deployed JavaScript with synthetic order responses intercepted in the browser. A separate check against the local FastAPI app and an in-memory database verified that the two-field PATCH persisted both edits, marked both fields as manually entered, retained the original extraction, and returned **ready** with no issues on a fresh GET.

All 76 tests in the backend API test module and all three frontend unit tests passed. The frontend production build passed. The checked-in frontend tests cover API helpers; the form interactions above were exercised separately during this review.
