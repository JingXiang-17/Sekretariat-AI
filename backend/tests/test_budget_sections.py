"""Budget-section extraction/audit tests (formula line items, typo tolerance).

The LLM extracts Sumber Kewangan / Anggaran Perbelanjaan sections with
line_total as the resolved amount text (e.g. "RM160"); Python Decimal does
all arithmetic (extraction skill: LLM never computes sums).
"""
import json

from app.audit_engine import CRITICAL_ERROR, run_audit
from app.normalize import normalize_amount


def _field(doc_id, name, raw=None, normalised=None, quote="", location=""):
    return {
        "document_id": doc_id,
        "field_name": name,
        "field_value": json.dumps({"raw": raw, "normalised": normalised}),
        "source_quote": quote,
        "location": location or "Section: Anggaran Perbelanjaan",
        "is_verified": True,
    }


def _section_field(doc_id, section_name, items, declared_total=None):
    payload = {
        "section_name": section_name,
        "items": [{"description": d, "line_total": lt} for d, lt in items],
        "declared_total": declared_total,
    }
    return _field(doc_id, "budget_sections", raw=payload, normalised=payload)


def _doc():
    return [{
        "id": "d1", "file_name": "kk_catur.docx", "doc_type": "kertas_kerja",
        "present_sections": ["Anggaran Perbelanjaan"],
    }]


def _codes(findings):
    return [f.rule_code for f in findings]


def _kk_extra_fields():
    return [
        _field("d1", "event_name", "Kejohanan Catur"),
        _field("d1", "event_dates", "15 Disember 2026", "2026-12-15"),
        _field("d1", "venue", "Dewan Kuliah A"),
    ]


# ---------- amount typo tolerance ----------

def test_amount_typo_tolerance():
    """Spacing/currency typos resolve to the same Decimal."""
    assert normalize_amount("RM160").value is not None
    assert normalize_amount("RM RM 40").value is not None
    assert str(normalize_amount("RM RM 40").value) == "40.00"
    assert str(normalize_amount("RM160").value) == "160.00"
    assert str(normalize_amount("RM 500.00").value) == "500.00"


# ---------- section sum: pass case ----------

def test_formula_line_items_sum_to_declared_total():
    """'Pingat : RM 8 X 20 = RM160' etc. — line_total is the resolved amount
    after '=', NOT the unit price. 160 + 300 + 40 = 500.00 passes."""
    fields = [
        _section_field("d1", "Anggaran Perbelanjaan", [
            ("Pingat : RM 8 X 20", "RM160"),
            ("Sewaan Catur RM 10 x 30 set catur", "RM300"),
            ("Yuran Arbiter RM RM 40", "RM RM 40"),
        ], declared_total="Jumlah : RM 500.00"),
        *_kk_extra_fields(),
    ]
    findings = run_audit(_doc(), fields)
    codes = _codes(findings)
    assert "BUDGET_SUM_MISMATCH" not in codes
    assert "BUDGET_SUM_OK" in codes


def test_formula_unit_price_is_not_used():
    """If the LLM wrongly returns the unit price (8/10) instead of the resolved
    total, the audit must flag it — guard against unit-price hallucination."""
    fields = [
        _section_field("d1", "Anggaran Perbelanjaan", [
            ("Pingat : RM 8 X 20 = RM160", "RM 8"),
            ("Sewaan Catur RM 10 x 30 set catur = RM300", "RM 10"),
            ("Yuran Arbiter RM RM 40", "RM RM 40"),
        ], declared_total="Jumlah : RM 500.00"),
        *_kk_extra_fields(),
    ]
    findings = run_audit(_doc(), fields)
    mismatches = [f for f in findings if f.rule_code == "BUDGET_SUM_MISMATCH"]
    assert len(mismatches) == 1
    assert mismatches[0].severity == CRITICAL_ERROR
    assert mismatches[0].conflicting_values["computed_total"] == "58.00"


# ---------- section sum: genuine math error ----------

def test_genuine_math_error_flags_mismatch():
    """160 + 300 + 40 = 500 but the doc declares 550 — must flag."""
    fields = [
        _section_field("d1", "Anggaran Perbelanjaan", [
            ("Pingat : RM 8 X 20 = RM160", "RM160"),
            ("Sewaan Catur RM 10 x 30 set catur = RM300", "RM300"),
            ("Yuran Arbiter RM RM 40", "RM RM 40"),
        ], declared_total="Jumlah : RM 550.00"),
        *_kk_extra_fields(),
    ]
    findings = run_audit(_doc(), fields)
    mismatches = [f for f in findings if f.rule_code == "BUDGET_SUM_MISMATCH"]
    assert len(mismatches) == 1
    assert mismatches[0].severity == CRITICAL_ERROR
    assert mismatches[0].conflicting_values["computed_total"] == "500.00"
    assert mismatches[0].conflicting_values["declared_total"] == "550.00"


# ---------- tolerance + multiple sections ----------

def test_cent_tolerance_within_one_cent_passes():
    """abs(computed - declared) <= 0.01 passes (rounding noise tolerated)."""
    fields = [
        _section_field("d1", "Anggaran Perbelanjaan", [
            ("Makanan", "RM 250.005"),
            ("Cenderahati", "RM 250.00"),
        ], declared_total="RM 500.00"),
        *_kk_extra_fields(),
    ]
    findings = run_audit(_doc(), fields)
    assert "BUDGET_SUM_MISMATCH" not in _codes(findings)


def test_two_sections_checked_independently():
    """Sumber Kewangan and Anggaran Perbelanjaan are audited separately."""
    fields = [
        _section_field("d1", "Sumber Kewangan", [
            ("Yuran ahli", "RM 300.00"),
            ("Sumbangan", "RM 200.00"),
        ], declared_total="Jumlah : RM 500.00"),
        _section_field("d1", "Anggaran Perbelanjaan", [
            ("Pingat", "RM160"),
            ("Sewaan Catur", "RM300"),
            ("Yuran Arbiter", "RM RM 40"),
        ], declared_total="Jumlah : RM 550.00"),  # genuine error
        *_kk_extra_fields(),
    ]
    findings = run_audit(_doc(), fields)
    ok = [f for f in findings if f.rule_code == "BUDGET_SUM_OK"]
    bad = [f for f in findings if f.rule_code == "BUDGET_SUM_MISMATCH"]
    assert len(ok) == 1 and ok[0].conflicting_values["section_name"] == "Sumber Kewangan"
    assert len(bad) == 1 and bad[0].conflicting_values["section_name"] == "Anggaran Perbelanjaan"


def test_section_without_declared_total_warns():
    fields = [
        _section_field("d1", "Anggaran Perbelanjaan", [
            ("Pingat", "RM160"),
        ], declared_total=None),
        *_kk_extra_fields(),
    ]
    findings = run_audit(_doc(), fields)
    assert "BUDGET_TOTAL_MISSING" in _codes(findings)
    assert "BUDGET_SUM_MISMATCH" not in _codes(findings)


# ---------- legacy path still works ----------

def test_legacy_tier_budget_still_audited():
    """Documents without budget_sections fall back to tier checks."""
    item = {"item": "Makanan", "proposed_rm": {"raw": "RM 400.00", "normalised": None}}
    fields = [
        _field("d1", "budget_items", raw=item, normalised=item),
        _field("d1", "budget_total_proposed", "RM 400.00"),
        *_kk_extra_fields(),
    ]
    findings = run_audit(_doc(), fields)
    assert "BUDGET_SUM_OK" in _codes(findings)
