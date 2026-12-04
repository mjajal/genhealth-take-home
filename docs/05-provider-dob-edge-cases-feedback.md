# Provider and DOB edge-case review

**The three previous findings are fixed.** All 22 focused cases passed on the local checkout at `ea65d93`. They cover labels following a value, an explicitly missing DOB next to another date, and the “Birth Date” and dual-role label variants.

I added 12 cases to `backend/tests/test_validation.py`. Seven passed and five exposed the following behaviors.

| Priority | New failing test IDs | Actual behavior | Expected behavior and suggested fix |
|---|---|---|---|
| High · R4, R6 | `unspecified-role`, `unspecified-npi-role` | “Ordering **or** referring provider” was sufficient to save both a provider name and an NPI in their respective cases. | The form leaves the role undecided. Keep the affected field null and flag it unless separate evidence explicitly identifies the prescriber. In `_role_kind`, distinguish a choice of roles from a statement that one physician holds both. |
| High · R2, R5–R6 | `only-guarantor-dob`, `patient-leap-day-with-guarantor` | A date explicitly labeled “Guarantor DOB” was accepted as the patient's DOB. When both guarantor and patient DOBs were printed, the actual patient DOB was rejected. | Associate the birth-date label with its subject before comparing dates. Discard the guarantor's date as patient evidence. Accept the clearly labeled patient DOB and continue sending conflicting patient DOBs to review. |
| Medium · R4 | `same-physician-explicitly-prescribes` | The physician was rejected when the same full name appeared in both “Referring physician” and “Prescriber” entries. | An explicit prescriber entry supports the name even if the same person also referred the patient. Evaluate the supporting occurrence independently. Keep the NPI's association check separate. |

**Passing additions.** The suite accepted a formatted ordering NPI and rejected the neighboring referring NPI. It rejected the guarantor date when a separate patient DOB was present, accepted a wrapped leap-day DOB, rejected February 29, 1900, accepted two equivalent printed DOBs, and rejected conflicting patient DOBs.

**Local verification.** Full suite with mocked extraction and in-memory SQLite: **208 passed, 5 failed**. All 201 pre-existing cases passed. Ruff passed. The five failures are active regression tests for the implementation owner.
