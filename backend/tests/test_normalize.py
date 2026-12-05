"""Normaliser tests: Malay months, RM formats, ranges, day-first, bad input."""
from decimal import Decimal

from app.normalize import normalize_amount, normalize_date


def test_amounts():
    assert normalize_amount("RM 1,250.00").value == Decimal("1250.00")
    assert normalize_amount("RM1250").value == Decimal("1250.00")
    assert normalize_amount("1,250").value == Decimal("1250.00")
    assert normalize_amount("RM 500.00").value == Decimal("500.00")


def test_amount_bad_input():
    n = normalize_amount("empat ratus")
    assert n.value is None and n.warning is not None
    assert normalize_amount("").value is None
    assert normalize_amount(None).value is None


def test_malay_months():
    assert normalize_date("5 Disember 2026").value == "2026-12-05"
    assert normalize_date("15 Jan 2027").value == "2027-01-15"
    assert normalize_date("3 Mac 2026").value == "2026-03-03"
    assert normalize_date("10 Ogos 2026").value == "2026-08-10"
    assert normalize_date("12 Oktober 2026").value == "2026-10-12"


def test_day_first_numeric():
    assert normalize_date("05/12/2026").value == "2026-12-05"
    assert normalize_date("5-12-2026").value == "2026-12-05"


def test_range():
    n = normalize_date("5–6 Dis 2026")
    assert n.value == {"start": "2026-12-05", "end": "2026-12-06"}


def test_bad_date():
    n = normalize_date("tarikh tidak dinyatakan")
    assert n.value is None and n.warning is not None
    assert normalize_date("").value is None
