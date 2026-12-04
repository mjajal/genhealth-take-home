# Updated plan review

**Ready to implement.** The revised plan addresses the earlier high-priority findings. It preserves original field evidence after manual corrections, checks the ordering role for the provider name and NPI separately, and defines an outcome for a fax that contains no order. The final deployment check now includes both faxes, owner readback and a second user's 404.

| Priority | Plan lines | Remaining feedback |
|---|---|---|
| Fix during implementation | 33–45, 95–98, 119–121 | The plan recomputes issues on every write, but the persisted extraction lists neither `date_order` nor the original `assumed_month_first` warning. Two faxes can have the same DOB quote while only one has another date that establishes month-first order. Persist the date-order decision or the original warning codes. For an ambiguous DOB, patch an unrelated field and verify the warning survives a database readback. Then manually confirm the DOB and verify that warning clears. |
| Clarify the data retained | 33–36, 111 · R6, A11 | R6 says nothing is saved from a non-order. The plan and test U28 clear the five order fields but keep the visit summary's name and DOB in `extraction`. A11 calls for a reviewable order. Decide whether its evidence should include those unrelated demographics. The simplest consistent outcome is an order with empty fields and a `not_an_order` reason, with the demographic observations discarded. Align R6, the plan and U28 on the chosen behavior. |
| Correct the timeout claim | 71–92 · R16–R17 | Disabling retries limits the upload to one model attempt. Its 60-second SDK timeout does not include multipart parsing, PDF checks or the database write. Describe it as the model-call timeout and record elapsed time for the whole deployed upload. If the API promises a hard end-to-end deadline, enforce that separately. |

**Accepted limitation.** Lines 209–210 and the decision log explicitly defer atomic quota enforcement. Concurrent requests can exceed the daily cap. Describe R15 as best-effort in the README and acceptance results.
