"""Deterministic checks. Decides which extracted values are saved, and what is still open on an order.

Pure functions, no I/O, so every rule is unit-tested without the model. Rules: docs/03-plan.md "LLM design".
"""

import re
from datetime import date

from app.extractor import DateOrder, Extraction, FieldReading, Role

FIELDS = ("patient_first_name", "patient_last_name", "patient_dob", "provider_name", "provider_npi")
NAME_FIELDS = ("patient_first_name", "patient_last_name", "provider_name")
MAX_AGE_YEARS = 120
MAX_NAME_LENGTH = 200

MESSAGES = {
    "missing": "No value. Enter it by hand.",
    "not_found": "Not found in the document.",
    "not_an_order": "The document does not contain an order, so nothing was taken from it.",
    "low_confidence": "The model was not confident in what it read.",
    "no_source": "No quote or page in the document supports this value.",
    "source_mismatch": "The value does not match the text it was quoted from.",
    "conflicting_values": "The document gives two different values.",
    "not_ordering_provider": "Not tied to the ordering provider in the document.",
    "invalid_npi": "Not a valid NPI (10 digits, starts with 1 or 2, check digit).",
    "invalid_date": "Not a valid date of birth (not a real date, or in the future).",
    "ambiguous_date": "The date can be read more than one way (two-digit year or day-first dates).",
    "invalid_name": "Not a valid name.",
    "implausible_age": f"Date of birth gives an age over {MAX_AGE_YEARS}; confirm it.",
    "medium_confidence": "The model was only fairly confident; confirm it.",
    "assumed_month_first": "Date read month-first, but the document does not confirm the order; confirm it.",
}

MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


class InvalidValue(ValueError):
    def __init__(self, field: str, code: str):
        super().__init__(f"{field}: {MESSAGES[code]}")
        self.field, self.code = field, code


# ---- single-value checks ------------------------------------------------------------------------------------

def is_valid_npi(npi: str) -> bool:
    """CMS rule: 10 digits, first is 1 or 2, Luhn check digit computed with the 80840 prefix."""
    if not re.fullmatch(r"[12]\d{9}", npi):
        return False
    total = 0
    for i, ch in enumerate(reversed("80840" + npi)):
        d = int(ch)
        if i % 2 == 1:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def is_valid_name(name: str) -> bool:
    s = name.strip()
    return (bool(s) and len(s) <= MAX_NAME_LENGTH and any(c.isalpha() for c in s)
            and not any(c.isdigit() for c in s))


def age_years(dob: date, on: date | None = None) -> int:
    on = on or today()
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def parse_iso(value: str) -> date | None:
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _numeric_date(quote: str) -> tuple[int, int, str] | None:
    m = re.search(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2}|\d{4})\b", quote)
    return (int(m.group(1)), int(m.group(2)), m.group(3)) if m else None


def quote_date(quote: str) -> tuple[date | None, str | None]:
    """The date printed in a quote, read month-first. Returns (date, problem) where problem is a check code."""
    if m := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", quote):
        return parse_iso(m.group(0)), None
    if num := _numeric_date(quote):
        a, b, y = num
        if len(y) == 2:
            return None, "ambiguous_date"
        try:
            return date(int(y), a, b), None
        except ValueError:
            return None, "source_mismatch"
    words = re.findall(r"[a-z]+|\d+", quote.lower())
    for i, w in enumerate(words):
        if w[:3] in MONTHS:
            nums = [int(x) for x in words[max(0, i - 1):i + 3] if x.isdigit()]
            years = [n for n in nums if n >= 1000]
            days = [n for n in nums if n <= 31]
            if years and days:
                try:
                    return date(years[0], MONTHS[w[:3]], days[0]), None
                except ValueError:
                    return None, "source_mismatch"
    return None, "source_mismatch"


def today() -> date:
    return date.today()  # one place to pin "today" in tests


def _tokens(s: str) -> list[str]:
    """Unicode word tokens, case-folded; punctuation (commas, dots in D.P.M.) separates tokens."""
    return re.findall(r"[^\W\d_]+", s.casefold())


def _name_supported(value: str, quote: str) -> bool:
    """Every whole name token must appear as a whole token in the quote ('Ann' is not in 'Joanne')."""
    want = _tokens(value)
    return bool(want) and set(want) <= set(_tokens(quote))


def _digit_runs(s: str) -> list[str]:
    """Complete numbers in the text; single spaces or dashes inside a number are allowed (123-456-7893)."""
    return [re.sub(r"\D", "", m) for m in re.findall(r"\d(?:[ \-]?\d)*", s)]


# Words showing that a quote is about someone or something other than what we want.
OTHER_ROLE = re.compile(r"\brefer|\bprimary care\b|\bpcp\b|\breviewed by\b|\bcompleted by\b", re.IGNORECASE)
ORDER_ROLE = re.compile(r"prescrib|\border|treating", re.IGNORECASE)
OTHER_DATE = re.compile(r"visit|service|\bsign|onset|admi|discharge|delivery|order date|\bdate:|\bdos\b|\bfax|\bsent\b|printed",
                        re.IGNORECASE)
BIRTH = re.compile(r"birth|\bdob\b|\bd\.o\.b|\bborn\b", re.IGNORECASE)


# ---- manual input (POST / PATCH) ----------------------------------------------------------------------------

def clean_manual(field: str, value):
    """Validate a hand-entered value; returns the stored form or raises InvalidValue."""
    if value is None:
        return None
    if field in NAME_FIELDS:
        if not isinstance(value, str) or not is_valid_name(value):
            raise InvalidValue(field, "invalid_name")
        return value.strip()
    if field == "patient_dob":
        d = value if isinstance(value, date) else parse_iso(str(value))
        if d is None or d > today():
            raise InvalidValue(field, "invalid_date")
        return d
    if field == "provider_npi":
        npi = str(value).strip()
        if not is_valid_npi(npi):
            raise InvalidValue(field, "invalid_npi")
        return npi
    raise KeyError(field)


# ---- extraction → saved values ------------------------------------------------------------------------------

def _check(field: str, r: FieldReading, ex: Extraction, page_count: int) -> tuple[str | None, object]:
    """Returns (rejection code or None, clean value)."""
    if r.value is None or not r.value.strip():
        return "not_found", None
    if r.confidence == "low":
        return "low_confidence", None
    if not r.quote or not r.quote.strip() or not 1 <= r.page <= page_count:
        return "no_source", None
    if field in ex.conflicts:
        return "conflicting_values", None
    if field == "provider_name" and ex.provider_role != Role.ordering:
        return "not_ordering_provider", None
    if field == "provider_npi" and ex.npi_role != Role.ordering:
        return "not_ordering_provider", None
    if field in ("provider_name", "provider_npi"):
        # The model's role flag must not override the document: a quote or label that names another role
        # (e.g. "Referring Physician") and no ordering role is rejected.
        # The label belongs to the name; an NPI is judged on its own quote.
        evidence = f"{r.quote} {ex.provider_label or ''}" if field == "provider_name" else r.quote
        if OTHER_ROLE.search(evidence) and not ORDER_ROLE.search(evidence):
            return "not_ordering_provider", None

    if field == "patient_dob":
        value = parse_iso(r.value)
        if value is None:
            return "invalid_date", None
        if OTHER_DATE.search(r.quote) and not BIRTH.search(r.quote):
            return "source_mismatch", None  # the quoted date is a visit/signature/etc. date, not a birth date
        printed, problem = quote_date(r.quote)
        if problem:
            return problem, None
        if ex.date_order == DateOrder.day_first and _numeric_date(r.quote):
            return "ambiguous_date", None
        if printed != value:
            return "source_mismatch", None
        if value > today():
            return "invalid_date", None
        return None, value
    if field == "provider_npi":
        npi = re.sub(r"\D", "", r.value)
        if not npi or npi not in _digit_runs(r.quote):  # a complete number, not part of a longer one
            return "source_mismatch", None
        return (None, npi) if is_valid_npi(npi) else ("invalid_npi", None)
    # names
    if not is_valid_name(r.value):
        return "invalid_name", None
    if not _name_supported(r.value, r.quote):
        return "source_mismatch", None
    return None, r.value.strip()


def accept(ex: Extraction, page_count: int) -> tuple[dict, dict]:
    """Returns (values to save, extraction record to store). Rejected fields are None; the record keeps
    what was read, the quote, page and outcome, so it stays inspectable after corrections."""
    values = {f: None for f in FIELDS}
    if not ex.is_order:
        return values, {"is_order": False}  # what a non-order said is discarded, not stored
    record = {
        "is_order": True,
        "date_order": ex.date_order.value,
        "provider_role": ex.provider_role.value,
        "npi_role": ex.npi_role.value,
        "fields": {},
    }
    for f in FIELDS:
        r: FieldReading = getattr(ex, f)
        code, value = _check(f, r, ex, page_count)
        values[f] = value
        record["fields"][f] = {
            "value_as_read": r.value, "quote": r.quote, "page": r.page,
            "confidence": r.confidence.value, "outcome": code or "accepted",
        }
    return values, record


# ---- what is open on an order -------------------------------------------------------------------------------

def _issue(field: str, code: str, extra: str = "") -> dict:
    return {"field": field, "code": code, "message": MESSAGES[code] + extra}


def compute_issues(values: dict, origins: dict, extraction: dict | None) -> list[dict]:
    """Recomputed on every write from the current values, origins and the stored extraction record."""
    issues = []
    fields_read = (extraction or {}).get("fields", {})
    for f in FIELDS:
        value, origin, read = values.get(f), origins.get(f), fields_read.get(f)
        if value is None:
            if extraction and not extraction.get("is_order", True):
                issues.append(_issue(f, "not_an_order"))
            elif read and read["outcome"] != "accepted":
                seen = f" Read as '{read['value_as_read']}' (page {read['page']})." if read["value_as_read"] else ""
                issues.append(_issue(f, read["outcome"], seen))
            else:
                issues.append(_issue(f, "missing"))
            continue
        if f == "patient_dob":
            dob = value if isinstance(value, date) else parse_iso(str(value))
            if dob and age_years(dob) > MAX_AGE_YEARS:
                issues.append(_issue(f, "implausible_age"))
        if origin == "extracted" and read:
            if read["confidence"] == "medium":
                issues.append(_issue(f, "medium_confidence"))
            if f == "patient_dob" and extraction.get("date_order") == "unknown":
                num = _numeric_date(read["quote"] or "")
                if num and num[0] <= 12 and num[1] <= 12 and num[0] != num[1]:
                    issues.append(_issue(f, "assumed_month_first"))
    return issues


def status_for(values: dict, issues: list[dict]) -> str:
    return "ready" if all(values.get(f) is not None for f in FIELDS) and not issues else "needs_review"
