"""U1–U21, U28–U31 in docs/04-test-cases.md."""

from datetime import date

import pytest

from app import validation
from app.validation import (
    FIELDS,
    InvalidValue,
    accept,
    clean_manual,
    compute_issues,
    is_valid_npi,
    status_for,
)
from tests.factories import good, reading, sample


def codes(issues, field=None):
    return {i["code"] for i in issues if field is None or i["field"] == field}


def run(ex, pages=1):
    values, record = accept(ex, pages)
    origins = {f: "extracted" if values[f] is not None else None for f in FIELDS}
    return values, record, compute_issues(values, origins, record)


# U1–U3
def test_npi_cms_example_valid():
    assert is_valid_npi("1234567893")
    assert is_valid_npi("2123456784")  # starts with 2; check digit verified by hand (digit sum 70)


@pytest.mark.parametrize("npi", ["9182734556", "1234567890", "123456789", "12345678901", "3234567893",
                                 "12345-6789", ""])
def test_npi_invalid(npi):
    assert not is_valid_npi(npi)


# U4
@pytest.mark.parametrize("dob,quote", [("2099-01-01", "01/01/2099"), ("1990-02-30", "02/30/1990")])
def test_dob_future_or_not_real(dob, quote):
    values, record, _ = run(good(patient_dob=reading(dob, quote)))
    assert values["patient_dob"] is None
    assert record["fields"]["patient_dob"]["outcome"] == "invalid_date"


def test_manual_dob_future_rejected():
    with pytest.raises(InvalidValue) as e:
        clean_manual("patient_dob", "2099-01-01")
    assert e.value.code == "invalid_date"


# U5
def test_implausible_age_kept_with_warning():
    values, _, issues = run(good(patient_dob=reading("1900-12-05", "12/05/1900"), date_order="month_first"))
    assert values["patient_dob"] == date(1900, 12, 5)
    assert codes(issues) == {"implausible_age"}


# U6
@pytest.mark.parametrize("name,code", [("", "not_found"), ("   ", "not_found"), ("123", "invalid_name"),
                                       ("J0hn", "invalid_name")])
def test_invalid_names(name, code):
    values, record, _ = run(good(patient_first_name=reading(name, f"Name {name}")))
    assert values["patient_first_name"] is None
    assert record["fields"]["patient_first_name"]["outcome"] == code


# U7, U20
def test_good_extraction_ready():
    values, _, issues = run(good())
    assert all(values[f] is not None for f in FIELDS)
    assert issues == []
    assert status_for(values, issues) == "ready"


# U8
def test_missing_npi_not_found():
    values, _, issues = run(good(provider_npi=reading(None, None, page=0)))
    assert values["provider_npi"] is None
    assert codes(issues, "provider_npi") == {"not_found"}
    assert status_for(values, issues) == "needs_review"


# U9
def test_low_confidence_rejected_value_kept_in_record():
    values, record, issues = run(good(patient_last_name=reading("Doe", "Patient: Jane Doe", confidence="low")))
    assert values["patient_last_name"] is None
    assert record["fields"]["patient_last_name"]["value_as_read"] == "Doe"
    assert codes(issues, "patient_last_name") == {"low_confidence"}


# U10
@pytest.mark.parametrize("quote,page", [("", 1), ("Patient: Jane Doe", 0), ("Patient: Jane Doe", 5)])
def test_no_source(quote, page):
    ex = good(patient_first_name=reading("Jane", quote, page=page))
    values, record, _ = run(ex, pages=4)
    assert values["patient_first_name"] is None
    assert record["fields"]["patient_first_name"]["outcome"] == "no_source"


# U11
def test_name_not_in_quote():
    values, _, issues = run(good(patient_last_name=reading("Smith", "Patient: Jones")))
    assert values["patient_last_name"] is None
    assert codes(issues, "patient_last_name") == {"source_mismatch"}


# U12
def test_dob_quote_read_month_first_must_match():
    values, record, _ = run(good(patient_dob=reading("1980-03-15", "15/03/1980")))
    assert values["patient_dob"] is None
    assert record["fields"]["patient_dob"]["outcome"] == "source_mismatch"


# U13
def test_conflicting_values():
    values, _, issues = run(good(conflicts=["patient_dob"]))
    assert values["patient_dob"] is None
    assert codes(issues, "patient_dob") == {"conflicting_values"}


# U14
@pytest.mark.parametrize("role", ["referring", "unknown"])
def test_provider_not_ordering(role):
    values, _, issues = run(good(provider_role=role))
    assert values["provider_name"] is None
    assert codes(issues, "provider_name") == {"not_ordering_provider"}


# U27
@pytest.mark.parametrize("role", ["referring", "unknown"])
def test_npi_judged_on_its_own_role(role):
    values, record, issues = run(good(npi_role=role))
    assert values["provider_name"] == "Alan Grant MD"
    assert values["provider_npi"] is None
    assert record["fields"]["provider_npi"]["value_as_read"] == "1234567893"
    assert codes(issues, "provider_npi") == {"not_ordering_provider"}


# U15
def test_sample_npi_fails_check_digit():
    values, record, issues = run(sample())
    assert values["provider_npi"] is None
    assert record["fields"]["provider_npi"] == {
        "value_as_read": "9182734556", "quote": "Prescriber NPI: 9182734556", "page": 1,
        "confidence": "high", "outcome": "invalid_npi",
    }
    assert codes(issues) == {"invalid_npi", "implausible_age"}
    assert values["provider_name"] == "Arjun Raj D.P.M"


# U16
def test_two_digit_year_ambiguous():
    values, _, issues = run(good(patient_dob=reading("1980-03-15", "03/15/80")))
    assert values["patient_dob"] is None
    assert codes(issues, "patient_dob") == {"ambiguous_date"}


def test_day_first_document_ambiguous():
    values, _, _ = run(good(date_order="day_first"))
    assert values["patient_dob"] is None


# U17
def test_medium_confidence_kept_with_warning():
    values, _, issues = run(good(provider_name=reading("Alan Grant MD", "Prescriber: Alan Grant MD",
                                                       confidence="medium")))
    assert values["provider_name"] == "Alan Grant MD"
    assert codes(issues) == {"medium_confidence"}


# U18
def test_name_comparison_ignores_case_and_punctuation():
    values, _, _ = run(good(provider_name=reading("Arjun Raj D.P.M", "Prescriber: ARJUN RAJ, D.P.M.")))
    assert values["provider_name"] == "Arjun Raj D.P.M"


# U19
@pytest.mark.parametrize("quote", ["DOB: March 15, 1980", "Born 15 Mar 1980", "DOB 1980-03-15"])
def test_dob_word_and_iso_forms(quote):
    values, _, _ = run(good(patient_dob=reading("1980-03-15", quote)))
    assert values["patient_dob"] == date(1980, 3, 15)


# U28, U29
def test_not_an_order_discards_everything():
    values, record, issues = run(good(is_order=False))
    assert all(v is None for v in values.values())
    assert record == {"is_order": False}
    assert codes(issues) == {"not_an_order"}
    assert len(issues) == 5


# U30
def test_manual_values_keep_age_warning_drop_confidence_warning():
    _, record, _ = run(good(provider_name=reading("Alan Grant MD", "Prescriber: Alan Grant MD",
                                                  confidence="medium")))
    values = {"patient_first_name": "Jane", "patient_last_name": "Doe", "patient_dob": date(1900, 12, 5),
              "provider_name": "Alan Grant MD", "provider_npi": "1234567893"}
    origins = {f: "extracted" for f in FIELDS} | {"patient_dob": "manual", "provider_name": "manual"}
    assert codes(compute_issues(values, origins, record)) == {"implausible_age"}


# U31
def test_assumed_month_first_only_when_unsettled():
    _, _, issues = run(good(patient_dob=reading("1980-04-05", "04/05/1980")))
    assert codes(issues) == {"assumed_month_first"}
    _, _, issues = run(good(patient_dob=reading("1980-04-05", "04/05/1980"), date_order="month_first"))
    assert issues == []
    _, _, issues = run(good(patient_dob=reading("1980-03-15", "03/15/1980")))
    assert issues == []


def test_manual_checks():
    assert clean_manual("provider_npi", " 1234567893 ") == "1234567893"
    assert clean_manual("patient_first_name", " Jane ") == "Jane"
    for field, bad in [("provider_npi", "9182734556"), ("patient_last_name", "D0e"), ("patient_dob", "1990-02-30")]:
        with pytest.raises(InvalidValue):
            clean_manual(field, bad)


# ---- Codex Gate C regressions: evidence must be the whole value, and must not contradict the field ----------

@pytest.mark.parametrize("field,value,quote", [
    ("patient_last_name", "Ann", "Patient: Joanne"),          # part of a longer name
    ("patient_last_name", "王", "Patient: Jones"),            # non-ASCII value not in the quote
    ("provider_npi", "1234567893", "Prescriber NPI: 12345678930"),  # part of a longer number
])
def test_partial_matches_rejected(field, value, quote):
    values, record, issues = run(good(**{field: reading(value, quote)}))
    assert values[field] is None
    assert record["fields"][field]["outcome"] == "source_mismatch"
    assert record["fields"][field]["value_as_read"] == value and record["fields"][field]["quote"] == quote
    assert status_for(values, issues) == "needs_review"


@pytest.mark.parametrize("field,value,quote,stored", [
    ("patient_last_name", "王", "患者: 王 小明", "王"),
    ("provider_name", "Arjun Raj D.P.M", "Prescriber: ARJUN RAJ, D.P.M.", "Arjun Raj D.P.M"),
    ("patient_last_name", "Doe", "Name (Last, First): DOE, JANE", "Doe"),
    ("provider_npi", "1234567893", "NPI: 123-456-7893", "1234567893"),
])
def test_whole_matches_accepted(field, value, quote, stored):
    values, _, _ = run(good(**{field: reading(value, quote)}))
    assert values[field] == stored


def test_referring_label_overrides_model_role_flag():
    ex = good(provider_name=reading("Alan Grant MD", "Referring Physician: Alan Grant MD"),
              provider_label="Referring Physician")
    values, record, _ = run(ex)
    assert values["provider_name"] is None
    assert record["fields"]["provider_name"]["outcome"] == "not_ordering_provider"


def test_referring_npi_overrides_model_role_flag():
    values, _, _ = run(good(provider_npi=reading("1234567893", "Referring NPI: 1234567893")))
    assert values["provider_npi"] is None


def test_same_clinician_also_prescriber_accepted():
    ex = good(provider_name=reading("Alan Grant MD", "Referring and prescribing physician: Alan Grant MD"),
              provider_label="Prescriber")
    values, _, _ = run(ex)
    assert values["provider_name"] == "Alan Grant MD"


def test_visit_date_is_not_a_birth_date():
    values, record, _ = run(good(patient_dob=reading("1980-03-15", "Visit date: 03/15/1980")))
    assert values["patient_dob"] is None
    assert record["fields"]["patient_dob"]["outcome"] == "source_mismatch"


@pytest.mark.parametrize("quote", ["DOB: 03/15/1980", "Date of Birth: 03/15/1980", "03/15/1980"])
def test_birth_date_quotes_accepted(quote):
    values, _, _ = run(good(patient_dob=reading("1980-03-15", quote)))
    assert values["patient_dob"] == date(1980, 3, 15)


# ---- pinned "today" (U4, U5 boundaries) --------------------------------------------------------------------

@pytest.fixture
def pinned(monkeypatch):
    monkeypatch.setattr(validation, "today", lambda: date(2026, 12, 4))


def test_dob_today_ok_tomorrow_invalid(pinned):
    values, _, _ = run(good(patient_dob=reading("2026-12-04", "DOB: 12/04/2026"), date_order="month_first"))
    assert values["patient_dob"] == date(2026, 12, 4)
    values, record, _ = run(good(patient_dob=reading("2026-12-05", "DOB: 12/05/2026"), date_order="month_first"))
    assert values["patient_dob"] is None and record["fields"]["patient_dob"]["outcome"] == "invalid_date"


def test_age_120_no_warning_121_warning(pinned):
    _, _, issues = run(good(patient_dob=reading("1906-12-04", "DOB: 12/04/1906"), date_order="month_first"))
    assert issues == []
    _, _, issues = run(good(patient_dob=reading("1905-12-04", "DOB: 12/04/1905"), date_order="month_first"))
    assert codes(issues) == {"implausible_age"}


def test_name_length_capped():  # final review
    with pytest.raises(InvalidValue):
        clean_manual("patient_last_name", "x" * 201)
    assert clean_manual("patient_last_name", "x" * 200) == "x" * 200


@pytest.mark.parametrize("quote", ["DOB (with consent on file): 03/15/1980", "Patient present, DOB 03/15/1980"])
def test_unrelated_words_do_not_reject_a_birth_date(quote):  # final review
    values, _, _ = run(good(patient_dob=reading("1980-03-15", quote)))
    assert values["patient_dob"] == date(1980, 3, 15)


# ---- Codex extraction recheck (docs/05-extraction-recheck-feedback.md): bind each value to its own label ------

TWO_DOCTORS = "Referring physician: Alan Grant MD; Ordering physician: Helen Okafor MD"


@pytest.mark.parametrize("quote", [TWO_DOCTORS, "Ordering physician: Helen Okafor MD; Referring physician: Alan Grant MD"])
@pytest.mark.parametrize("value,code", [("Helen Okafor MD", None), ("Alan Grant MD", "not_ordering_provider"),
                                        ("Helen Grant MD", "source_mismatch")])
def test_provider_bound_to_its_own_label(quote, value, code):
    values, record, issues = run(good(provider_name=reading(value, quote), provider_label="Ordering physician"))
    assert record["fields"]["provider_name"]["outcome"] == (code or "accepted")
    assert values["provider_name"] == (value if code is None else None)
    if code:
        assert status_for(values, issues) == "needs_review"


def test_provider_role_unresolvable_goes_to_review():
    quote = "Physicians: Helen Okafor MD and Alan Grant MD (referring)"
    values, record, _ = run(good(provider_name=reading("Helen Okafor MD", quote)))
    assert values["provider_name"] is None
    assert record["fields"]["provider_name"]["outcome"] == "not_ordering_provider"


@pytest.mark.parametrize("quote", ["Referring NPI: 1245319599; Ordering NPI: 1234567893",
                                   "Ordering NPI: 1234567893; Referring NPI: 1245319599"])
@pytest.mark.parametrize("npi,accepted", [("1234567893", True), ("1245319599", False)])
def test_npi_bound_to_its_own_label(quote, npi, accepted):
    values, record, _ = run(good(provider_npi=reading(npi, quote)))
    assert values["provider_npi"] == (npi if accepted else None)
    if not accepted:
        assert record["fields"]["provider_npi"]["outcome"] == "not_ordering_provider"


@pytest.mark.parametrize("quote", ["Visit date: 06/19/2024; DOB: 03/15/1980", "DOB: 03/15/1980; Visit date: 06/19/2024",
                                   "Date of Birth: March 15, 1980  Signed: 06/19/2024"])
@pytest.mark.parametrize("dob,accepted", [("1980-03-15", True), ("2024-06-19", False)])
def test_dob_bound_to_birth_label(quote, dob, accepted):
    values, record, issues = run(good(patient_dob=reading(dob, quote)))
    if accepted:
        assert values["patient_dob"] == date(1980, 3, 15)
    else:
        assert values["patient_dob"] is None
        assert record["fields"]["patient_dob"]["outcome"] == "source_mismatch"
        assert status_for(values, issues) == "needs_review"


def test_two_unlabeled_dates_are_ambiguous():
    values, record, _ = run(good(patient_dob=reading("1980-03-15", "03/15/1980  06/19/2024")))
    assert values["patient_dob"] is None and record["fields"]["patient_dob"]["outcome"] == "source_mismatch"


def test_month_first_warning_uses_the_birth_date_not_the_first_date():
    _, _, issues = run(good(patient_dob=reading("1980-04-05", "Visit date: 06/19/2024; DOB: 04/05/1980")))
    assert codes(issues) == {"assumed_month_first"}
    _, _, issues = run(good(patient_dob=reading("1980-03-15", "Visit date: 06/05/2024; DOB: 03/15/1980")))
    assert issues == []


@pytest.mark.parametrize("value", ["Arjun Raj DPM", "Arjun Raj D.P.M", "Arjun Raj D.P.M."])
@pytest.mark.parametrize("quote", ["Prescriber: Arjun Raj D.P.M.", "Prescriber: ARJUN RAJ, DPM"])
def test_credential_punctuation_varies(value, quote):
    values, _, _ = run(good(provider_name=reading(value, quote)))
    assert values["provider_name"] == value


# ---- Codex provider/DOB verification (docs/05-provider-dob-verification-feedback.md) ---------------------------

@pytest.mark.parametrize("quote", ["Helen Okafor MD (ordering); Alan Grant MD (referring)",
                                   "Alan Grant MD (referring); Helen Okafor MD (ordering)",
                                   "Helen Okafor MD (ordering), Alan Grant MD (referring)"])
@pytest.mark.parametrize("value,ok", [("Helen Okafor MD", True), ("Alan Grant MD", False)])
def test_role_label_after_the_name(quote, value, ok):
    values, record, issues = run(good(provider_name=reading(value, quote), provider_label=None))
    assert values["provider_name"] == (value if ok else None)
    if not ok:
        assert record["fields"]["provider_name"]["outcome"] == "not_ordering_provider"
        assert status_for(values, issues) == "needs_review"


@pytest.mark.parametrize("quote", ["03/15/1980 (DOB); 06/19/2024 (visit date)",
                                   "06/19/2024 (visit date); 03/15/1980 (DOB)",
                                   "03/15/1980 (DOB), 06/19/2024 (visit date)"])
@pytest.mark.parametrize("dob,ok", [("1980-03-15", True), ("2024-06-19", False)])
def test_date_label_after_the_date(quote, dob, ok):
    values, record, issues = run(good(patient_dob=reading(dob, quote)))
    assert values["patient_dob"] == (date(1980, 3, 15) if ok else None)
    if not ok:
        assert record["fields"]["patient_dob"]["outcome"] == "source_mismatch"
        assert status_for(values, issues) == "needs_review"


@pytest.mark.parametrize("quote", ["DOB: unknown; Received: 06/19/2024", "Date of Birth: ____  Received: 06/19/2024",
                                   "Received: 06/19/2024; DOB: unknown"])
def test_explicitly_missing_dob_is_not_filled_from_another_date(quote):
    values, record, issues = run(good(patient_dob=reading("2024-06-19", quote)))
    assert values["patient_dob"] is None
    assert record["fields"]["patient_dob"]["outcome"] == "source_mismatch"
    assert status_for(values, issues) == "needs_review"


@pytest.mark.parametrize("quote", ["Birth Date: 03/15/1980", "Date of Birth: 03/15/1980", "Date of Birth:   03/15/1980"])
def test_birth_date_label_variants(quote):
    values, _, _ = run(good(patient_dob=reading("1980-03-15", quote)))
    assert values["patient_dob"] == date(1980, 3, 15)


@pytest.mark.parametrize("quote", ["Ordering and referring physician: Helen Okafor MD",
                                   "Referring and ordering physician: Helen Okafor MD",
                                   "Ordering & referring physician: Helen Okafor MD"])
def test_one_clinician_with_both_roles(quote):
    values, _, _ = run(good(provider_name=reading("Helen Okafor MD", quote)))
    assert values["provider_name"] == "Helen Okafor MD"


def test_two_named_roles_in_one_entry_go_to_review():
    quote = "Referring physician Alan Grant MD Ordering physician Helen Okafor MD"
    for value in ("Alan Grant MD", "Helen Okafor MD"):
        values, _, _ = run(good(provider_name=reading(value, quote)))
        assert values["provider_name"] is None


@pytest.mark.parametrize(("field", "candidate", "quote", "supported"), [
    pytest.param("provider_name", "Helen Okafor MD",
                 "Ordering or referring provider: Helen Okafor MD", False, id="unspecified-role"),
    pytest.param("provider_npi", "1234567893",
                 "Ordering or referring provider NPI: 1234567893", False, id="unspecified-npi-role"),
    pytest.param("provider_name", "Helen Okafor MD",
                 "Referring physician: Helen Okafor MD; Prescriber: Helen Okafor MD",
                 True, id="same-physician-explicitly-prescribes"),
    pytest.param("provider_npi", "1234567893",
                 "1245319599 (referring) | 123-456-7893 (ordering)", True, id="formatted-ordering-npi"),
    pytest.param("provider_npi", "1245319599",
                 "1245319599 (referring) | 123-456-7893 (ordering)", False, id="adjacent-referring-npi"),
])
def test_ordering_evidence_on_shared_forms(field, candidate, quote, supported):
    ex = good(**{field: reading(candidate, quote)}, provider_label=None)
    values, _, issues = run(ex)
    assert values[field] == (candidate if supported else None)
    assert status_for(values, issues) == ("ready" if supported else "needs_review")


@pytest.mark.parametrize(("candidate", "quote", "expected"), [
    pytest.param("1980-03-15", "Guarantor DOB: 03/15/1980", None, id="only-guarantor-dob"),
    pytest.param("2000-02-29", "Guarantor DOB: 03/15/1980 | Patient DOB: 02/29/2000",
                 date(2000, 2, 29), id="patient-leap-day-with-guarantor"),
    pytest.param("1980-03-15", "Guarantor DOB: 03/15/1980 | Patient DOB: 02/29/2000",
                 None, id="guarantor-date-with-patient"),
    pytest.param("2000-02-29", "Patient DOB:\n02/29/2000 | Received: 06/19/2024",
                 date(2000, 2, 29), id="wrapped-dob-leap-day"),
    pytest.param("1900-02-29", "Patient DOB: 02/29/1900", None, id="invalid-century-leap-day"),
    pytest.param("1980-03-15", "DOB: March 15, 1980 | Patient DOB: 1980-03-15",
                 date(1980, 3, 15), id="equivalent-dob-formats"),
    pytest.param("1980-03-15", "DOB: March 15, 1980 | Patient DOB: 1981-03-15",
                 None, id="conflicting-patient-dobs"),
])
def test_patient_dob_evidence_on_shared_forms(candidate, quote, expected):
    values, _, issues = run(good(patient_dob=reading(candidate, quote)))
    assert values["patient_dob"] == expected
    assert status_for(values, issues) == ("needs_review" if expected is None else "ready")


def test_slash_role_field_is_undecided():  # "Ordering/Referring Provider" on a form leaves the role open
    values, _, _ = run(good(provider_name=reading("Helen Okafor MD", "Ordering/referring physician: Helen Okafor MD")))
    assert values["provider_name"] is None


# ---- Codex final build review (docs/07-final-build-feedback.md): whose date, from the qualifier after it ------

@pytest.mark.parametrize(("candidate", "quote", "expected"), [
    pytest.param("1980-03-15", "DOB: 03/15/1980 (guarantor)", None, id="guarantor-qualifier-only"),
    pytest.param("2000-02-29", "DOB: 02/29/2000 (patient) | DOB: 03/15/1980 (guarantor)",
                 date(2000, 2, 29), id="patient-and-guarantor-qualifiers"),
    pytest.param("2000-02-29", "DOB: 03/15/1980 (guarantor) | DOB: 02/29/2000 (patient)",
                 date(2000, 2, 29), id="guarantor-first-qualifiers"),
    pytest.param("1980-03-15", "DOB: 02/29/2000 (patient) | DOB: 03/15/1980 (guarantor)",
                 None, id="guarantor-date-rejected-with-qualifiers"),
    pytest.param("2000-02-29", "DOB: 02/29/2000 (patient)", date(2000, 2, 29), id="patient-qualifier-control"),
    pytest.param("2000-02-29", "Patient DOB: 02/29/2000", date(2000, 2, 29), id="prefix-label-control"),
    pytest.param("2000-02-29", "DOB: 02/29/2000 (insured) | Patient DOB: 02/29/2000",
                 date(2000, 2, 29), id="same-date-other-person-still-patient-labeled"),
])
def test_dob_subject_from_attached_qualifier(candidate, quote, expected):
    values, record, issues = run(good(patient_dob=reading(candidate, quote)))
    assert values["patient_dob"] == expected
    assert status_for(values, issues) == ("needs_review" if expected is None else "ready")
    if expected is None:
        assert record["fields"]["patient_dob"]["outcome"] == "source_mismatch"
