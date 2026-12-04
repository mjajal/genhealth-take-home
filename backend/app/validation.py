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


DATE_PATTERNS = (  # (kind, regex); ISO first so its parts aren't re-read as a numeric date
    ("iso", re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")),
    ("num", re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2}|\d{4})\b")),
    ("mdy", re.compile(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b")),
    ("dmy", re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})\b")),
)


def _dates(quote: str) -> list[dict]:
    """Every date printed in the quote, read month-first, with its position.
    Each: {start, date (or None), problem (check code or None), num ((a, b, year) for numeric dates)}."""
    found, taken = [], []
    for kind, rx in DATE_PATTERNS:
        for m in rx.finditer(quote):
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            g, num, problem, d = m.groups(), None, None, None
            try:
                if kind == "iso":
                    d = date(int(g[0]), int(g[1]), int(g[2]))
                elif kind == "num":
                    num = (int(g[0]), int(g[1]), g[2])
                    if len(g[2]) == 2:
                        problem = "ambiguous_date"
                    else:
                        d = date(int(g[2]), num[0], num[1])
                else:
                    month, day = (g[0], g[1]) if kind == "mdy" else (g[1], g[0])
                    if month[:3].lower() not in MONTHS:
                        continue
                    d = date(int(g[2]), MONTHS[month[:3].lower()], int(day))
            except ValueError:
                problem = "source_mismatch"
            taken.append((m.start(), m.end()))
            found.append({"start": m.start(), "date": d, "problem": problem, "num": num})
    return sorted(found, key=lambda x: x["start"])


def _label_before(quote: str, pos: int, kinds: dict[str, re.Pattern]) -> str | None:
    """The kind of the closest label that ends before pos ('birth', 'other', 'order', ...), or None."""
    best, best_end = None, -1
    for kind, rx in kinds.items():
        for m in rx.finditer(quote):
            if best_end < m.end() <= pos:
                best, best_end = kind, m.end()
    return best


def dob_in_quote(quote: str) -> tuple[date | None, str | None, tuple | None]:
    """The birth date in a quote: the date under a birth label, or the only date when nothing is labeled.
    A quote whose dates are labeled as something else (visit, signature...) or that has two different
    candidates is not evidence of a birth date. Returns (date, problem, numeric parts)."""
    found = _dates(quote)
    labeled = [(_label_before(quote, d["start"], {"birth": BIRTH, "other": OTHER_DATE}), d) for d in found]
    birth = [d for k, d in labeled if k == "birth"]
    if birth:
        candidates = birth
    elif labeled and all(k is None for k, _ in labeled):
        candidates = [d for _, d in labeled]
    else:
        return None, "source_mismatch", None
    if len({(c["date"], c["problem"]) for c in candidates}) > 1:
        return None, "source_mismatch", None  # two different dates could be the birth date
    c = candidates[0]
    return c["date"], c["problem"], c["num"]


def today() -> date:
    return date.today()  # one place to pin "today" in tests


def _spans(s: str) -> list[tuple[str, int]]:
    """Case-folded Unicode word tokens with their offsets. Punctuation separates tokens, and a run of single
    letters is one token, so the credential 'D.P.M.' and 'DPM' compare equal."""
    out: list[list] = []
    for m in re.finditer(r"[^\W\d_]+", s):
        t = m.group().casefold()
        if len(m.group()) == 1 and out and out[-1][2]:
            out[-1][0] += t
        else:
            out.append([t, m.start(), len(m.group()) == 1])
    return [(t, start) for t, start, _ in out]


def _tokens(s: str) -> list[str]:
    return [t for t, _ in _spans(s)]


def _name_positions(value: str, quote: str) -> list[int]:
    """Where the whole name appears in the quote as one unbroken run of words, in order.
    'Ann' is not in 'Joanne', and 'Helen Grant' is not in 'Alan Grant ...; Helen Okafor'."""
    want, q = _tokens(value), _spans(quote)
    n = len(want)
    return [q[i][1] for i in range(len(q) - n + 1) if n and [t for t, _ in q[i:i + n]] == want]


def _npi_positions(npi: str, quote: str) -> list[int]:
    """Where the NPI appears as a complete number (single spaces or dashes inside it are allowed)."""
    return [m.start() for m in re.finditer(r"\d(?:[ \-]?\d)*", quote) if re.sub(r"\D", "", m.group()) == npi]


# Labels that say whose name/number or what kind of date follows.
OTHER_ROLE = re.compile(r"\brefer|\bprimary care\b|\bpcp\b|\breviewed by\b|\bcompleted by\b", re.IGNORECASE)
ORDER_ROLE = re.compile(r"prescrib|\border|treating", re.IGNORECASE)
OTHER_DATE = re.compile(r"visit|service|\bsign|onset|admi|discharge|delivery|order date|\bdate:|\bdos\b|\bfax|\bsent\b|printed",
                        re.IGNORECASE)
BIRTH = re.compile(r"birth|\bdob\b|\bd\.o\.b|\bborn\b", re.IGNORECASE)
ROLES = {"order": ORDER_ROLE, "other": OTHER_ROLE}


def _ordering_role_ok(quote: str, positions: list[int], label: str | None) -> bool:
    """Each place the value appears must sit under an ordering label. With no label in front of it, the quote
    decides: another role only, or both roles (so we can't tell which person is which) → not accepted;
    no role words in the quote → the printed label next to the name decides."""
    for pos in positions:
        role = _label_before(quote, pos, ROLES)
        if role == "other":
            return False
        if role is None:
            has_order, has_other = bool(ORDER_ROLE.search(quote)), bool(OTHER_ROLE.search(quote))
            if has_other:
                return False  # other role only, or an association we can't resolve
            if not has_order and label and OTHER_ROLE.search(label) and not ORDER_ROLE.search(label):
                return False
    return True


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

    if field == "patient_dob":
        value = parse_iso(r.value)
        if value is None:
            return "invalid_date", None
        printed, problem, num = dob_in_quote(r.quote)  # the date bound to a birth label, not just any date
        if problem:
            return problem, None
        if ex.date_order == DateOrder.day_first and num:
            return "ambiguous_date", None
        if printed != value:
            return "source_mismatch", None
        if value > today():
            return "invalid_date", None
        return None, value
    if field == "provider_npi":
        npi = re.sub(r"\D", "", r.value)
        positions = _npi_positions(npi, r.quote) if npi else []
        if not positions:  # a complete number, not part of a longer one
            return "source_mismatch", None
        if not _ordering_role_ok(r.quote, positions, None):  # the model's role flag must not override the page
            return "not_ordering_provider", None
        return (None, npi) if is_valid_npi(npi) else ("invalid_npi", None)
    # names
    if not is_valid_name(r.value):
        return "invalid_name", None
    positions = _name_positions(r.value, r.quote)
    if not positions:
        return "source_mismatch", None
    if field == "provider_name" and not _ordering_role_ok(r.quote, positions, ex.provider_label):
        return "not_ordering_provider", None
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
                num = dob_in_quote(read["quote"] or "")[2]
                if num and num[0] <= 12 and num[1] <= 12 and num[0] != num[1]:
                    issues.append(_issue(f, "assumed_month_first"))
    return issues


def status_for(values: dict, issues: list[dict]) -> str:
    return "ready" if all(values.get(f) is not None for f in FIELDS) and not issues else "needs_review"
