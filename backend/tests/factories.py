"""Canned extractions for tests. 'good' matches docs/04-test-cases.md; 'sample' mirrors the supplied fax."""

from app.extractor import Extraction, FieldReading


def reading(value, quote=None, page=1, confidence="high"):
    return FieldReading(value=value, quote=quote if quote is not None else value, page=page, confidence=confidence)


def good(**overrides) -> Extraction:
    data = {
        "is_order": True,
        "patient_first_name": reading("Jane", "Patient: Jane Doe"),
        "patient_last_name": reading("Doe", "Patient: Jane Doe"),
        "patient_dob": reading("1980-03-15", "DOB: 03/15/1980"),
        "provider_name": reading("Alan Grant MD", "Prescriber: Alan Grant MD"),
        "provider_npi": reading("1234567893", "Prescriber NPI: 1234567893"),
        "provider_role": "ordering",
        "npi_role": "ordering",
        "provider_label": "Prescriber",
        "conflicts": [],
        "date_order": "unknown",
    }
    data.update(overrides)
    return Extraction(**data)


def sample() -> Extraction:
    """What a correct read of the supplied CPAP fax looks like."""
    return good(
        patient_first_name=reading("Marie", "Marie Curie"),
        patient_last_name=reading("Curie", "Marie Curie"),
        patient_dob=reading("1900-12-05", "12/05/1900"),
        provider_name=reading("Arjun Raj D.P.M", "Arjun Raj D.P.M"),
        provider_npi=reading("9182734556", "Prescriber NPI: 9182734556"),
        date_order="month_first",
    )
