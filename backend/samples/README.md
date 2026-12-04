# Acceptance samples (synthetic data only)

| PDF | What it tests | Expected |
|---|---|---|
| `../../instructions/DME Patient Demo Document CPAP.fax.pdf` | GenHealth's sample: 4 image-only pages, a referring doctor on page 2, an NPI that fails the check digit | `cpap-fax.expected.json` |
| `referral-fax-no-npi.pdf` | Different layout, 2 noisy pages, ordering doctor on page 2 with no NPI, a referring doctor's valid NPI as a decoy | `referral-fax-no-npi.expected.json` |
| `order-fax-complete.pdf` | Every field clearly printed with a valid NPI: the "nothing to review" path | `order-fax-complete.expected.json` |

The two synthetic PDFs are built by `scripts/make_sample_fax.py`. Run each with `scripts/acceptance.py`
(see the README). A wrong expected value makes the script exit non-zero.
