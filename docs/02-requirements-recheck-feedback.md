# Updated requirements review

**Ready for planning.** The revision covers all five assignment tasks and the submission conditions. It now specifies the deployed sample-fax check, expected fields, owner readback, an alternate layout with a missing field, and the outcome when extraction fails. Three details still affect implementation and test expectations.

| Priority | Where in `02-requirements.md` | Finding and suggested acceptance check |
|---|---|---|
| High | R6, A2–A4, A9 · lines 30, 63–72 | Manual creation and correction lack a clear evidence rule. A manually supplied value has no fax page, and a corrected NPI can differ from the printed digits. Apply format and plausibility checks to all inputs, require a quote and page for extracted values, and identify user-entered values as manual. Test creating a complete order without a PDF and correcting a missing NPI while preserving its original extraction note. Recompute status from the remaining issues. |
| Should fix | R5–R6, A10 · lines 29–30, 73–76 | A fixed month-first default can silently reverse an isolated DOB such as `04/05/1980` on an unseen fax. A US provider identifier alone cannot resolve the printed date order. Accept an explicit format or corroborating dates from the same document. With neither, keep the field null and flag the ambiguity. The supplied fax still yields `1900-12-05` under this rule. Compare the interpreted date to the source before ISO normalization. |
| Should fix | R17 · line 41 | R17 marks every upstream API error retryable. Repeating an upload cannot fix an invalid service credential or model configuration. Mark transient failures retryable and configuration failures as requiring operator action. Test one of each and verify that neither creates an order. |
