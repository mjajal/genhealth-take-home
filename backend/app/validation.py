"""Deterministic checks. Decides which extracted values are saved, and what is still open on an order.

Pure functions, no I/O, so every rule is unit-tested without the model. Rules: docs/03-plan.md "LLM design".
"""

import re
from datetime import date
from itertools import pairwise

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
    Each: {start, end, date (or None), problem (check code or None), num ((a, b, year) for numeric dates)}."""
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
            found.append({"start": m.start(), "end": m.end(), "date": d, "problem": problem, "num": num})
    return sorted(found, key=lambda x: x["start"])


# Labels that say whose name/number or what kind of date it is.
OTHER_ROLE = re.compile(r"\brefer|\bprimary care\b|\bpcp\b|\breviewed by\b|\bcompleted by\b", re.IGNORECASE)
ORDER_ROLE = re.compile(r"prescrib|\border|treating", re.IGNORECASE)
OTHER_DATE = re.compile(r"visit|service|\bsign|onset|admi|discharge|delivery|order date|(?<!birth )\bdate:|\bdos\b"
                        r"|\bfax|\bsent\b|printed|receiv", re.IGNORECASE)
BIRTH = re.compile(r"birth|\bdob\b|\bd\.o\.b|\bborn\b", re.IGNORECASE)
NOT_PATIENT = re.compile(r"guarantor|insured|subscriber|policy ?holder|spouse|mother|father|parent|guardian"
                         r"|responsible party|emergency contact|caregiver", re.IGNORECASE)

# Where one entry of a quote ends: ; | newline, a wide gap, or a comma that starts a new "... physician:" field.
ENTRY_SEP = re.compile(r"[;|\n]|\s{2,}|,\s*(?=[^,;]*?\b(?:physician|provider|prescriber|doctor|npi)\b\s*:)",
                       re.IGNORECASE)


def _entries(quote: str) -> list[tuple[int, int]]:
    """(start, end) of each entry ('field') in the quote. A bare label ('Date of Birth:') joins the next entry."""
    spans, start = [], 0
    for m in ENTRY_SEP.finditer(quote):
        spans.append((start, m.start()))
        start = m.end()
    spans.append((start, len(quote)))
    merged: list[tuple[int, int]] = []
    for s, e in spans:
        if merged and quote[merged[-1][0]:merged[-1][1]].rstrip().endswith(":"):
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    return merged


def _entry(quote: str, pos: int) -> tuple[int, int]:
    return next(((s, e) for s, e in _entries(quote) if s <= pos <= e), (0, len(quote)))


def _paren_after(quote: str, end: int) -> str | None:
    """A label in parentheses right after a value: 'Helen Okafor MD (ordering)', '03/15/1980 (DOB)'."""
    m = re.match(r"\s*,?\s*\(([^)]{1,40})\)", quote[end:])
    return m.group(1) if m else None


def _role_kind(text: str) -> str | None:
    """'order', 'other', 'ambiguous' or None. Both role words count as one person's two roles only when they
    sit together ('Ordering and referring physician'); otherwise the text names two people."""
    hits = sorted([(m, "order") for m in ORDER_ROLE.finditer(text)] + [(m, "other") for m in OTHER_ROLE.finditer(text)],
                  key=lambda h: h[0].start())
    kinds = {k for _, k in hits}
    if len(kinds) < 2:
        return next(iter(kinds), None)
    gaps = [text[a.end():b.start()] for (a, _), (b, _) in pairwise(hits)]
    # "ordering and referring" states both roles. "ordering or referring" / "ordering/referring" is a form field
    # that leaves the role undecided, so it is not evidence of the ordering role.
    both = all(re.fullmatch(r"\w*\s*(?:and|&|,)\s*", g, re.IGNORECASE) for g in gaps)
    return "order" if both else "ambiguous"


def _date_kind_before(text: str) -> str | None:
    """Kind of the closest date label in text ('birth' or 'other')."""
    best, best_end = None, -1
    for kind, rx in (("birth", BIRTH), ("other", OTHER_DATE)):
        for m in rx.finditer(text):
            if m.end() > best_end:
                best, best_end = kind, m.end()
    return best


def dob_in_quote(quote: str) -> tuple[date | None, str | None, tuple | None]:
    """The birth date in a quote. Each date is bound to a label in its own entry: a parenthetical right after
    it, else the closest label before it in that entry. A birth label whose entry holds no date ('DOB: unknown')
    means the document says the DOB is missing. No labels anywhere: the only date counts. Anything else
    (only visit/signature dates, two different candidates) is not evidence of a birth date.
    Returns (date, problem, numeric parts)."""
    found = _dates(quote)
    for s, e in _entries(quote):
        text = quote[s:e]
        if BIRTH.search(text) and not NOT_PATIENT.search(text) and not any(s <= d["start"] < e for d in found):
            return None, "source_mismatch", None  # the DOB field itself is blank or 'unknown'
    birth, unlabeled, other = [], [], []
    for d in found:
        par = _paren_after(quote, d["end"])
        es, _ = _entry(quote, d["start"])
        before = quote[es:d["start"]]
        kind = _date_kind_before(par) if par and _date_kind_before(par) else _date_kind_before(before)
        # Whose date: the label in front ("Guarantor DOB:") or the qualifier after it ("(guarantor)") can say.
        if kind == "birth" and (NOT_PATIENT.search(before) or (par and NOT_PATIENT.search(par))):
            kind = "other"  # a birth date, but not the patient's
        {"birth": birth, "other": other, None: unlabeled}[kind].append(d)
    if birth:
        candidates = birth
    elif unlabeled and not other and not BIRTH.search(quote) and not OTHER_DATE.search(quote):
        candidates = unlabeled
    else:
        return None, "source_mismatch", None
    if len({(c["date"], c["problem"]) for c in candidates}) > 1:
        return None, "source_mismatch", None  # two different dates could be the birth date
    c = candidates[0]
    return c["date"], c["problem"], c["num"]


def today() -> date:
    return date.today()  # one place to pin "today" in tests


def _spans(s: str) -> list[tuple[str, int, int]]:
    """Case-folded Unicode word tokens with their offsets (start, end). Punctuation separates tokens, and a run
    of single letters is one token, so the credential 'D.P.M.' and 'DPM' compare equal."""
    out: list[list] = []
    for m in re.finditer(r"[^\W\d_]+", s):
        t = m.group().casefold()
        if len(m.group()) == 1 and out and out[-1][3]:
            out[-1][0] += t
            out[-1][2] = m.end()
        else:
            out.append([t, m.start(), m.end(), len(m.group()) == 1])
    return [(t, a, b) for t, a, b, _ in out]


def _tokens(s: str) -> list[str]:
    return [t for t, _, _ in _spans(s)]


def _name_positions(value: str, quote: str) -> list[tuple[int, int]]:
    """(start, end) of each place the whole name appears as one unbroken run of words, in order.
    'Ann' is not in 'Joanne', and 'Helen Grant' is not in 'Alan Grant ...; Helen Okafor'."""
    want, q = _tokens(value), _spans(quote)
    n = len(want)
    return [(q[i][1], q[i + n - 1][2]) for i in range(len(q) - n + 1)
            if n and [t for t, _, _ in q[i:i + n]] == want]


def _npi_positions(npi: str, quote: str) -> list[tuple[int, int]]:
    """(start, end) where the NPI appears as a complete number (single spaces or dashes inside are allowed)."""
    return [(m.start(), m.end()) for m in re.finditer(r"\d(?:[ \-]?\d)*", quote)
            if re.sub(r"\D", "", m.group()) == npi]


def _ordering_role_ok(quote: str, positions: list[tuple[int, int]], label: str | None) -> bool:
    """The value must be tied to the ordering role within one of its own entries: by a parenthetical right after
    it, else by the role words in its entry. One explicit ordering entry is enough (the same doctor may also be
    listed as referring). Otherwise: another or an undecided role → review; no role words in its entry while
    other entries name roles → review (can't tell who is who); no roles in the quote → the printed label decides."""
    kinds = []
    for start, end in positions:
        par = _paren_after(quote, end)
        kind = _role_kind(par) if par else None
        if kind is None:
            es, ee = _entry(quote, start)
            kind = _role_kind(quote[es:ee])
        kinds.append(kind)
    if "order" in kinds:
        return True  # an explicit ordering/prescriber entry for this exact name or number
    for kind in kinds:
        if kind in ("other", "ambiguous"):
            return False
        if _role_kind(quote) is not None:
            return False  # roles are named elsewhere in the quote, not for this value
        if label and _role_kind(label) in ("other", "ambiguous"):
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
