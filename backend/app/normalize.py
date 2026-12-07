"""Pure normalisation functions: RM amounts and Malaysian dates.

Keep the raw text alongside the normalised value. Unparseable -> None + warning
(extraction skill §2). No LLM involvement.
"""
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

MONTHS = {
    # Malay and English month names -> month number
    "januari": 1, "jan": 1, "january": 1,
    "februari": 2, "feb": 2, "february": 2,
    "mac": 3, "mar": 3, "march": 3,
    "april": 4, "apr": 4, "april": 4,
    "mei": 5, "may": 5,
    "jun": 6, "june": 6,
    "julai": 7, "jul": 7, "july": 7,
    "ogos": 8, "aug": 8, "august": 8,
    "september": 9, "sep": 9,
    "oktober": 10, "okt": 10, "oct": 10, "october": 10,
    "november": 11, "nov": 11,
    "disember": 12, "dis": 12, "dec": 12, "december": 12,
}

MONTH_RE = "|".join(MONTHS)


@dataclass
class Normalised:
    value: object  # normalised value (str ISO date, Decimal, ...) or None
    raw: str
    warning: str | None = None


def normalize_amount(raw: str | None) -> Normalised:
    """Accept 'RM 1,250.00', 'RM1250', '1,250', and labelled totals like
    'Jumlah : RM 500.00' (the trailing money figure is used). Decimal, 2dp.
    None + warning if unparseable."""
    if raw is None or not str(raw).strip():
        return Normalised(None, raw or "", None)
    text = str(raw).strip()
    # A label may precede the amount ('Jumlah : RM 500.00', 'Bajet-RM300') and
    # formulas may trail it ('RM 8 X 20 = RM160'): take the last money-like
    # number, treating any fraction as part of it ('250.005' stays one token).
    m = re.findall(r"\d[\d,]*(?:\.\d+)?", text)
    cleaned = m[-1] if m else text
    cleaned = cleaned.replace(",", "")
    try:
        value = Decimal(cleaned).quantize(Decimal("0.01"))
        return Normalised(value, text)
    except (InvalidOperation, ValueError):
        return Normalised(None, text, f"Unparseable amount: {text!r}")


def _day_first_or_month(d1: str, d2: str, year: int | None) -> date | None:
    """'05/12/2026' is day-first. Also '5 Jan 2026' style handled by caller."""
    a, b = int(d1), int(d2)
    # numeric/numeric: day-first interpretation
    try:
        if 1 <= a <= 31 and 1 <= b <= 12:
            return date(year or date.today().year, b, a)
        if 1 <= b <= 31 and 1 <= a <= 12:
            return date(year or date.today().year, a, b)
    except ValueError:
        return None
    return None


DATE_PATTERNS = [
    # 5 Disember 2026 / 5-6 Dis 2026 handled separately for ranges
    re.compile(rf"(\d{{1,2}})\s*({MONTH_RE})\.?\s*(\d{{4}})?", re.IGNORECASE),
    re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})"),
]


def parse_single_date(text: str, default_year: int | None = None) -> date | None:
    text = text.strip()
    m = re.search(rf"(\d{{1,2}})\s*({MONTH_RE})\.?\s*(\d{{4}})?", text, re.IGNORECASE)
    if m:
        day = int(m.group(1))
        month = MONTHS[m.group(2).lower()]
        year = int(m.group(3)) if m.group(3) else (default_year or date.today().year)
        try:
            return date(year, month, day)
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})", text)
    if m:
        year = int(m.group(3))
        if year < 100:
            year += 2000
        return _day_first_or_month(m.group(1), m.group(2), year)
    return None


def normalize_date(raw: str | None) -> Normalised:
    """Output ISO YYYY-MM-DD. Handles ranges like '5–6 Dis 2026' (start date)."""
    if raw is None or not str(raw).strip():
        return Normalised(None, raw or "", None)
    text = str(raw).strip()

    # Range: '5–6 Dis 2026' or '5 - 6 Disember 2026'
    m = re.search(
        rf"(\d{{1,2}})\s*[-–—]\s*(\d{{1,2}})\s*({MONTH_RE})\.?\s*(\d{{4}})?",
        text, re.IGNORECASE,
    )
    if m:
        year = int(m.group(4)) if m.group(4) else date.today().year
        month = MONTHS[m.group(3).lower()]
        try:
            start = date(year, month, int(m.group(1)))
            end = date(year, month, int(m.group(2)))
        except ValueError:
            return Normalised(None, text, f"Unparseable date range: {text!r}")
        return Normalised(
            {"start": start.isoformat(), "end": end.isoformat()}, text
        )

    d = parse_single_date(text)
    if d:
        return Normalised(d.isoformat(), text)
    return Normalised(None, text, f"Unparseable date: {text!r}")
