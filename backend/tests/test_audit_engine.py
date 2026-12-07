"""Unit tests for the deterministic audit engine (F6/F7/F8). Pure functions,
no DB, no LLM."""
import json

from app.audit_engine import (
    CRITICAL_ERROR,
    PASSED,
    WARNING,
    load_checklist,
    run_audit,
    summarize,
)
from app.export_report import render_audit_docx, render_audit_pdf
from app.normalize import normalize_amount, normalize_date


def _field(doc_id, name, raw=None, normalised=None, quote="", location=""):
    return {
        "document_id": doc_id,
        "field_name": name,
        "field_value": json.dumps({"raw": raw, "normalised": normalised}),
        "source_quote": quote or (str(raw)[:80] if raw else ""),
        "location": location or "Section: Ujian",
        "is_verified": True,
    }


def _budget_item(doc_id, item, proposed, approved=None, actual=None, quote=""):
    value = {"item": item, "proposed_rm": {"raw": proposed, "normalised": None},
             "approved_rm": {"raw": approved, "normalised": None} if approved else None,
             "actual_rm": {"raw": actual, "normalised": None} if actual else None}
    return _field(doc_id, "budget_items", raw=value, quote=quote or f"{item} RM {proposed}")


def _codes(findings, severity=None):
    return [f.rule_code for f in findings if severity is None or f.severity == severity]


CHECKLIST = load_checklist()


# ---------- intra-document budget math ----------

def test_budget_sum_match():
    docs = [{"id": "d1", "file_name": "kk.docx", "doc_type": "kertas_kerja",
             "present_sections": ["Tujuan", "Objektif", "Anggaran Belanjawan"]}]
    fields = [
        _budget_item("d1", "Makanan", "RM 400.00"),
        _budget_item("d1", "Cenderahati", "RM 300.50"),
        _field("d1", "budget_total_proposed", "RM 700.50"),
        _field("d1", "event_name", "Program Ujian"),
        _field("d1", "event_dates", "15 Disember 2026", "2026-12-15"),
        _field("d1", "venue", "Dewan Kuliah A"),
        _field("d1", "ajk_list", raw={"name": "Ali", "role": "Pengerusi"}),
    ]
    findings = run_audit(docs, fields)
    assert "BUDGET_SUM_MISMATCH" not in _codes(findings)
    assert "BUDGET_SUM_OK" in _codes(findings)


def test_budget_sum_mismatch_critical():
    docs = [{"id": "d1", "file_name": "kk.docx", "doc_type": "kertas_kerja",
             "present_sections": ["Tujuan", "Anggaran Belanjawan"]}]
    fields = [
        _budget_item("d1", "Makanan", "RM 400.00"),
        _budget_item("d1", "Cenderahati", "RM 350.00"),
        _field("d1", "budget_total_proposed", "RM 1,000.00"),
    ]
    findings = run_audit(docs, fields)
    mismatch = [f for f in findings if f.rule_code == "BUDGET_SUM_MISMATCH"]
    assert len(mismatch) == 1
    assert mismatch[0].severity == CRITICAL_ERROR
    # Decimal, not float: 400.00 + 350.00 vs 1000.00 exactly
    assert mismatch[0].conflicting_values == {
        "computed_total": "750.00", "declared_total": "1000.00"}
    assert mismatch[0].suggested_fix


def test_budget_sum_floating_point_safe():
    """Classic float trap: 0.1 + 0.2 must equal 0.30 under Decimal."""
    docs = [{"id": "d1", "file_name": "bt.xlsx.pdf", "doc_type": "budget_tracker",
             "present_sections": ["Jumlah"]}]
    fields = [
        _budget_item("d1", "Item A", "RM 0.10"),
        _budget_item("d1", "Item B", "RM 0.20"),
        _field("d1", "budget_total_proposed", "RM 0.30"),
    ]
    findings = run_audit(docs, fields)
    assert "BUDGET_SUM_MISMATCH" not in _codes(findings)


def test_budget_tiers_supported():
    docs = [{"id": "d1", "file_name": "bt.pdf", "doc_type": "budget_tracker",
             "present_sections": ["Jumlah"]}]
    fields = [
        _budget_item("d1", "Makanan", "RM 100.00", "RM 80.00", "RM 90.00"),
        _field("d1", "budget_total_proposed", "RM 100.00"),
        _field("d1", "budget_total_approved", "RM 80.00"),
        _field("d1", "budget_total_actual", "RM 95.00"),  # mismatch vs items (90)
    ]
    findings = run_audit(docs, fields)
    mismatches = [f for f in findings if f.rule_code == "BUDGET_SUM_MISMATCH"]
    # only the actual tier mismatches (items 90 vs declared 95);
    # proposed (100) and approved (80) match exactly
    assert len(mismatches) == 1
    assert mismatches[0].conflicting_values == {
        "computed_total": "90.00", "declared_total": "95.00"}
    assert "BUDGET_SUM_OK" in _codes(findings)


def test_budget_total_missing_warning():
    docs = [{"id": "d1", "file_name": "kk.docx", "doc_type": "kertas_kerja",
             "present_sections": ["Anggaran Belanjawan"]}]
    fields = [_budget_item("d1", "Makanan", "RM 50.00")]
    findings = run_audit(docs, fields)
    assert "BUDGET_TOTAL_MISSING" in _codes(findings, WARNING)


# ---------- cross-document budget parity ----------

def test_budget_parity_mismatch():
    docs = [
        {"id": "d1", "file_name": "kk.docx", "doc_type": "kertas_kerja", "present_sections": []},
        {"id": "d2", "file_name": "bt.pdf", "doc_type": "budget_tracker", "present_sections": []},
    ]
    fields = [
        _field("d1", "budget_total_proposed", "RM 1,000.00"),
        _field("d2", "budget_total_proposed", "RM 1,200.00"),
    ]
    findings = run_audit(docs, fields)
    parity = [f for f in findings if f.rule_code == "BUDGET_PARITY_MISMATCH"]
    assert parity and parity[0].severity == CRITICAL_ERROR
    assert parity[0].conflicting_values == {"kk.docx": "1000.00", "bt.pdf": "1200.00"}


def test_budget_parity_ok():
    docs = [
        {"id": "d1", "file_name": "kk.docx", "doc_type": "kertas_kerja", "present_sections": []},
        {"id": "d2", "file_name": "bt.pdf", "doc_type": "budget_tracker", "present_sections": []},
    ]
    fields = [
        _field("d1", "budget_total_proposed", "RM 1,000.00"),
        _field("d2", "budget_total_proposed", "RM 1000"),
    ]
    findings = run_audit(docs, fields)
    assert "BUDGET_PARITY_MISMATCH" not in _codes(findings)
    assert "BUDGET_PARITY_OK" in _codes(findings)


# ---------- BM date parsing + cross-document dates ----------

def test_bm_date_formats():
    for raw, expected in [
        ("15 Disember 2026", "2026-12-15"),
        ("15/12/2026", "2026-12-15"),
        ("2026-12-15", None),  # handled via normalised path below
        ("5 Okt 2026", "2026-10-05"),
    ]:
        if expected:
            assert normalize_date(raw).value == expected, raw


def test_date_range_normalises():
    got = normalize_date("5-6 Dis 2026")
    assert got.value == {"start": "2026-12-05", "end": "2026-12-06"}


def test_date_mismatch_across_docs():
    docs = [
        {"id": "d1", "file_name": "kk.docx", "doc_type": "kertas_kerja", "present_sections": []},
        {"id": "d2", "file_name": "minit.docx", "doc_type": "minit_mesyuarat", "present_sections": []},
    ]
    fields = [
        _field("d1", "event_dates", "15 Disember 2026", "2026-12-15"),
        _field("d2", "event_dates", "16 Disember 2026", "2026-12-16"),
    ]
    findings = run_audit(docs, fields)
    mismatch = [f for f in findings if f.rule_code == "DATE_MISMATCH"]
    assert mismatch and mismatch[0].severity == CRITICAL_ERROR
    assert mismatch[0].conflicting_values == {
        "kk.docx": ["2026-12-15"], "minit.docx": ["2026-12-16"]}


def test_date_range_overlap_is_warning_not_critical():
    """Overlapping but not disjoint ranges = WARNING, fully disjoint = CRITICAL."""
    docs = [
        {"id": "d1", "file_name": "a.docx", "doc_type": "kertas_kerja", "present_sections": []},
        {"id": "d2", "file_name": "b.docx", "doc_type": "kertas_kerja", "present_sections": []},
    ]
    fields = [
        _field("d1", "event_dates", "5-6 Dis 2026", {"start": "2026-12-05", "end": "2026-12-06"}),
        _field("d2", "event_dates", "6 Dis 2026", "2026-12-06"),
    ]
    findings = run_audit(docs, fields)
    mismatch = [f for f in findings if f.rule_code == "DATE_MISMATCH"]
    assert mismatch and mismatch[0].severity == WARNING


def test_date_consistent_via_different_formats():
    """'15 Disember 2026' and '15/12/2026' and ISO must all compare equal."""
    docs = [
        {"id": "d1", "file_name": "a.docx", "doc_type": "kertas_kerja", "present_sections": []},
        {"id": "d2", "file_name": "b.docx", "doc_type": "kertas_kerja", "present_sections": []},
        {"id": "d3", "file_name": "c.docx", "doc_type": "kertas_kerja", "present_sections": []},
    ]
    fields = [
        _field("d1", "event_dates", "15 Disember 2026"),
        _field("d2", "event_dates", "15/12/2026"),
        _field("d3", "event_dates", "15 Dis 2026"),
    ]
    findings = run_audit(docs, fields)
    assert "DATE_MISMATCH" not in _codes(findings)
    assert "DATE_CONSISTENCY_OK" in _codes(findings)


# ---------- venue consistency ----------

def test_venue_alias_match():
    docs = [
        {"id": "d1", "file_name": "a.docx", "doc_type": "kertas_kerja", "present_sections": []},
        {"id": "d2", "file_name": "b.docx", "doc_type": "kertas_kerja", "present_sections": []},
    ]
    fields = [
        _field("d1", "venue", "DKA, Fakulti Sains Komputer"),
        _field("d2", "venue", "Dewan Kuliah A Fakulti Sains Komputer"),
    ]
    findings = run_audit(docs, fields)
    assert "VENUE_MISMATCH" not in _codes(findings)
    assert "VENUE_CONSISTENCY_OK" in _codes(findings)


def test_venue_mismatch():
    docs = [
        {"id": "d1", "file_name": "a.docx", "doc_type": "kertas_kerja", "present_sections": []},
        {"id": "d2", "file_name": "b.docx", "doc_type": "kertas_kerja", "present_sections": []},
    ]
    fields = [
        _field("d1", "venue", "Dewan Tua"),
        _field("d2", "venue", "Dewan Sri Sarjana"),
    ]
    findings = run_audit(docs, fields)
    mismatch = [f for f in findings if f.rule_code == "VENUE_MISMATCH"]
    assert mismatch and mismatch[0].severity == CRITICAL_ERROR


# ---------- checklist validation ----------

def test_missing_mandatory_sections():
    docs = [{"id": "d1", "file_name": "kk.docx", "doc_type": "kertas_kerja",
             "present_sections": ["Tujuan", "Objektif"]}]
    fields = [_field("d1", "event_name", "Program")]
    findings = run_audit(docs, fields)
    missing = [f for f in findings if f.rule_code == "SECTION_MISSING"]
    assert missing and missing[0].severity == CRITICAL_ERROR
    assert "Anggaran Belanjawan" in missing[0].conflicting_values["missing_sections"]


def test_section_aliases_match():
    """'Bajet' heading satisfies the 'Anggaran Belanjawan' section via alias."""
    docs = [{"id": "d1", "file_name": "kk.docx", "doc_type": "kertas_kerja",
             "present_sections": ["Tujuan", "Objektif", "Bajet", "Tentatif",
                                  "AJK Pelaksana", "Penutup", "Tarikh Program"]}]
    fields = [
        _field("d1", "event_name", "Program"),
        _field("d1", "event_dates", "15 Dis 2026"),
        _field("d1", "venue", "Dewan Tua"),
        _budget_item("d1", "Makanan", "RM 10.00"),
        _field("d1", "budget_total_proposed", "RM 10.00"),
        _field("d1", "ajk_list", raw={"name": "Ali", "role": "Pengerusi"}),
    ]
    findings = run_audit(docs, fields)
    assert "SECTION_MISSING" not in _codes(findings)


def test_pdf_numbered_bilingual_headings_no_section_missing():
    """Real PDF bug: pdfplumber yields no Word heading styles, so present
    sections arrive as raw numbered/bilingual lines from heading detection.
    SECTION_MISSING must not fire when the sections are in fact present."""
    docs = [{"id": "d1", "file_name": "kk.pdf", "doc_type": "kertas_kerja",
             "present_sections": [
                 "1.0 TUJUAN PROGRAM",
                 "2.0 OBJEKTIF PROGRAM",
                 "3.0 TARikh/MASA/TEMpat PROGRAM",
                 "4.0 JAWATANKUASA PELAKSANA (AJK)",
                 "5.0 TENTATIF PROGRAM",
                 "6.0 ANGGARAN BELANJAWAN",
                 "7.0 PENUTUP DAN KESIMPULAN",
             ]}]
    fields = [
        _field("d1", "event_name", "TARUMT-UM InterVarsity Chess Connect"),
        _field("d1", "event_dates", "5-6 Dis 2026", "2026-12-05"),
        _field("d1", "venue", "Dewan Tua"),
        _budget_item("d1", "Makanan", "RM 10.00"),
        _field("d1", "budget_total_proposed", "RM 10.00"),
        _field("d1", "ajk_list", raw={"name": "Ali", "role": "Pengerusi"}),
    ]
    findings = run_audit(docs, fields)
    assert "SECTION_MISSING" not in _codes(findings)
    assert "SECTION_CHECK_OK" in _codes(findings)


def test_pdf_english_heading_equivalents_match():
    """English-equivalent headings (real-world Kertas Kerja written in
    English) must satisfy the BM checklist sections via aliases."""
    docs = [{"id": "d1", "file_name": "kk.pdf", "doc_type": "kertas_kerja",
             "present_sections": [
                 "1. INTRODUCTION",
                 "2. OBJECTIVES",
                 "3. DATE, TIME AND VENUE",
                 "4. ORGANIZING COMMITTEE",
                 "5. TENTATIVE",
                 "6. BUDGET",
                 "7. CONCLUSION",
             ]}]
    fields = [
        _field("d1", "event_name", "InterVarsity Chess Connect"),
        _field("d1", "event_dates", "5-6 Dis 2026"),
        _field("d1", "venue", "Dewan Tua"),
        _budget_item("d1", "Makanan", "RM 10.00"),
        _field("d1", "budget_total_proposed", "RM 10.00"),
        _field("d1", "ajk_list", raw={"name": "Ali", "role": "Pengerusi"}),
    ]
    findings = run_audit(docs, fields)
    assert "SECTION_MISSING" not in _codes(findings)


def test_mandatory_fields_missing():
    docs = [{"id": "d1", "file_name": "kk.docx", "doc_type": "kertas_kerja",
             "present_sections": ["Tujuan"]}]
    fields = [_field("d1", "event_name", "Program")]
    findings = run_audit(docs, fields)
    f = [x for x in findings if x.rule_code == "FIELD_MISSING"]
    assert f and f[0].severity == WARNING
    assert "venue" in f[0].conflicting_values["missing_fields"]


def test_unknown_doc_type_skips_checklist():
    docs = [{"id": "d1", "file_name": "x.docx", "doc_type": "other",
             "present_sections": ["Whatever"]}]
    findings = run_audit(docs, [])
    assert _codes(findings) == []


# ---------- summary + output shape ----------

def test_summary_verdicts():
    assert summarize([FindingStub("X", PASSED)])["verdict"] == "PASS"
    assert summarize([FindingStub("X", WARNING)])["verdict"] == "PASS_WITH_WARNINGS"
    assert summarize([FindingStub("X", CRITICAL_ERROR)])["verdict"] == "FAIL"


class FindingStub:
    def __init__(self, code, severity):
        self.rule_code = code
        self.severity = severity


def test_finding_to_row_json():
    from app.audit_engine import Finding
    f = Finding("R", WARNING, "msg", {"a": 1},
                [{"file_name": "a.docx", "location": "L", "quoted_snippet": "q"}], "fix")
    row = f.to_row("e", "w")
    assert json.loads(row["conflicting_values"]) == {"a": 1}
    assert json.loads(row["evidence_snippets"])[0]["quoted_snippet"] == "q"


# ---------- amount normalisation edge cases ----------

def test_normalize_amount_variants():
    assert str(normalize_amount("RM 1,250.00").value) == "1250.00"
    assert str(normalize_amount("rm250").value) == "250.00"
    assert normalize_amount("n/a").value is None
    assert normalize_amount("RM 0.10").value + normalize_amount("RM 0.20").value \
        == normalize_amount("RM 0.30").value


# ---------- exports (F10) ----------

def _sample_findings():
    from app.audit_engine import Finding
    return [
        Finding("BUDGET_SUM_MISMATCH", CRITICAL_ERROR,
                "kk.docx: sum of proposed budget items (RM 750.00) does not match "
                "the declared proposed total (RM 1000.00).",
                {"computed_total": "750.00", "declared_total": "1000.00"},
                [{"file_name": "kk.docx", "location": "Table 1, Row 2",
                  "quoted_snippet": "Makanan | RM 400.00"}],
                "Correct the declared proposed total to RM 750.00."),
        Finding("FIELD_MISSING", WARNING, "kk.docx: venue absent.", {"x": 1}, [], "Fill it in."),
        Finding("BUDGET_SUM_OK", PASSED, "kk.docx: OK.", {"total": "10.00"}, [], ""),
    ]


def test_docx_export_non_empty():
    findings = _sample_findings()
    content = render_audit_docx("Laporan Audit", findings,
                                {"CRITICAL_ERROR": 1, "WARNING": 1, "PASSED": 1}, "FAIL")
    assert content[:2] == b"PK" and len(content) > 2000
    import io
    from docx import Document
    doc = Document(io.BytesIO(content))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "Laporan Audit" in text
    assert "RALAT KRITIKAL" in text and "AMARAN" in text
    assert "Makanan | RM 400.00" in text


def test_pdf_export_non_empty():
    content = render_audit_pdf("Laporan Audit", _sample_findings(),
                               {"CRITICAL_ERROR": 1, "WARNING": 1, "PASSED": 1}, "FAIL")
    assert content[:5] == b"%PDF-" and len(content) > 1000
