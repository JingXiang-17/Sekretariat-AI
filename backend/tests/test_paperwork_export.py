"""Regression tests for the Kertas Kerja DOCX generator: {"raw","normalised"}
wrappers must never leak into paragraphs/headings/table cells, and money
columns/totals must be formatted consistently.
"""
import io
import json

from docx import Document as DocxReader

from app.paperwork_export import extract_text, format_money, render_paperwork_docx


def _field(field_name, raw=None, normalised=None):
    return {"field_value": json.dumps({"raw": raw, "normalised": normalised})}


def _all_text(doc) -> list[str]:
    texts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                texts.append(cell.text)
    return texts


# ---------- extract_text unwrapping ----------

def test_extract_text_unwraps_raw_wrapper():
    assert extract_text({"raw": "Pingat", "normalised": None}) == "Pingat"
    assert extract_text({"raw": "CHONG JIN CI", "normalised": None}) == "CHONG JIN CI"
    assert extract_text({"normalised": "Diluluskan", "raw": "lulus"}) == "Diluluskan"


def test_extract_text_handles_stringified_dicts():
    # json-stringified
    assert extract_text('{"raw": "Pingat", "normalised": null}') == "Pingat"
    # python-stringified
    assert extract_text("{'raw': 'CHONG JIN CI', 'normalised': None}") == "CHONG JIN CI"
    # plain string passes through
    assert extract_text("Dewan Kuliah A") == "Dewan Kuliah A"
    assert extract_text(None) == "[TIDAK DINYATAKAN]"


def test_extract_text_never_leaks_wrapper_keys():
    for value in (
        {"raw": "Pingat", "normalised": None},
        '{"raw": "Pingat", "normalised": null}',
        "{'raw': 'Pingat', 'normalised': None}",
        {"raw": {"raw": "Nested", "normalised": None}, "normalised": None},
    ):
        out = extract_text(value)
        assert "{'raw'" not in out
        assert '"raw"' not in out
        assert "normalised" not in out


# ---------- money formatting ----------

def test_format_money_consistent_two_decimals():
    assert format_money("160") == "160.00"
    assert format_money(300.0) == "300.00"
    assert format_money("RM RM 40") == "40.00"
    assert format_money({"raw": "RM 500.00", "normalised": None}) == "500.00"
    assert format_money(None) == "[TIDAK DINYATAKAN]"


# ---------- full document regression ----------

def test_docx_has_no_wrapper_leakage():
    """The bug: table cells contained literal {'raw': 'Pingat'...} text."""
    fields = {
        "event_name": [_field("event_name", "Kejohanan Catur")],
        "event_dates": [_field("event_dates", "15 Disember 2026")],
        "venue": [_field("venue", "Dewan Kuliah A")],
        "budget_items": [
            {"field_value": json.dumps({"raw": json.dumps({
                "item": "Pingat", "proposed_rm": {"raw": "RM 8 X 20 = RM160", "normalised": None}}),
                "normalised": None})},
            {"field_value": json.dumps({"raw": json.dumps({
                "item": "Sewaan Catur", "proposed_rm": {"raw": "RM300", "normalised": None}}),
                "normalised": None})},
            {"field_value": json.dumps({"raw": json.dumps({
                "item": "Yuran Arbiter", "proposed_rm": {"raw": "RM RM 40", "normalised": None}}),
                "normalised": None})},
        ],
        "budget_total_proposed": [_field("budget_total_proposed", "Jumlah : RM 500.00")],
        "ajk_list": [
            {"field_value": json.dumps({"raw": json.dumps(
                {"name": "CHONG JIN CI", "role": "Pengerusi"}), "normalised": None})},
        ],
    }
    content = render_paperwork_docx("Kejohanan Catur", fields)
    doc = DocxReader(io.BytesIO(content))
    texts = _all_text(doc)
    joined = "\n".join(texts)

    # clean values appear
    assert "Pingat" in joined
    assert "CHONG JIN CI" in joined
    # zero wrapper leakage anywhere
    assert "{'raw'" not in joined
    assert '"raw"' not in joined
    assert "normalised" not in joined

    # budget table rows formatted with 2 decimals
    assert "160.00" in joined
    assert "300.00" in joined
    assert "40.00" in joined
    # declared total shown as RM 500.00, not the blank marker
    assert "RM 500.00" in joined
    assert "Jumlah Cadangan: RM 500.00" in joined


def test_docx_computed_total_when_declared_missing():
    """No declared total but items exist -> Jumlah Cadangan shows the computed sum."""
    fields = {
        "event_name": [_field("event_name", "Program Ujian")],
        "budget_items": [
            {"field_value": json.dumps({"raw": json.dumps({
                "item": "Makanan", "proposed_rm": {"raw": "RM160", "normalised": None}}),
                "normalised": None})},
            {"field_value": json.dumps({"raw": json.dumps({
                "item": "Cenderahati", "proposed_rm": {"raw": "RM 40", "normalised": None}}),
                "normalised": None})},
        ],
    }
    content = render_paperwork_docx("Program Ujian", fields)
    doc = DocxReader(io.BytesIO(content))
    joined = "\n".join(_all_text(doc))
    assert "Jumlah Cadangan: RM 200.00" in joined
    assert "{'raw'" not in joined
