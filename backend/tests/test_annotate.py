"""Annotation tests: findings are highlighted + annotated INSIDE the original
document bytes (.docx via python-docx highlights + notes, .pdf via overlay).
"""
import io

from docx import Document as DocxReader
from pypdf import PdfReader

from app.annotate import annotate_document
from tests.test_audit_routes import _kk_docx_bytes  # reuse a realistic docx fixture


def _target(message, wrong=None, suggested=None, evidence=()):
    return {
        "rule_code": "BUDGET_SUM_MISMATCH",
        "severity": "CRITICAL_ERROR",
        "message": message,
        "suggested_fix": "Correct the total.",
        "document_id": "d1",
        "file_name": "kk.docx",
        "evidence": [{"file_name": "kk.docx", "location": "Body",
                      "quoted_snippet": e} for e in evidence],
        "location": "Body",
        "wrong_value": wrong,
        "suggested_value": suggested,
    }


def test_docx_annotated_with_highlight_and_fix_note():
    doc_bytes = _kk_docx_bytes()
    targets = [_target(
        "kk.docx: sum of proposed items (RM 780.00) does not match the declared total (RM 750.00).",
        wrong="RM 1,000.00",
        suggested="RM 780.00",
        evidence=["Jumlah dituntut: RM 1,000.00 keseluruhan program"],
    )]
    out = annotate_document(doc_bytes, "kk.docx", targets)

    doc = DocxReader(io.BytesIO(out))
    texts = [p.text for p in doc.paragraphs]
    joined = "\n".join(texts)
    # annotation note with the recommended fix is present
    assert "[AUDIT 1]" in joined
    assert "Recommended fix: RM 780.00" in joined
    assert "BUDGET_SUM_MISMATCH" in joined
    # original text is untouched
    assert "Jumlah dituntut: RM 1,000.00" in joined
    # the offending run is highlighted
    highlighted = any(
        r.font.highlight_color is not None and "1,000" in r.text
        for p in doc.paragraphs for r in p.runs
    )
    assert highlighted


def test_docx_no_match_returns_original_content():
    doc_bytes = _kk_docx_bytes()
    targets = [_target("other.pdf: unrelated finding", wrong="RM 9.99")]
    out = annotate_document(doc_bytes, "kk.docx", targets)
    assert "[AUDIT" not in "\n".join(p.text for p in DocxReader(io.BytesIO(out)).paragraphs)


def test_pdf_annotated_overlay_notes():
    # build a small text PDF with the error line
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    pdf.cell(0, 8, "Jumlah dituntut: RM 750.00 keseluruhan program", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 8, "Makanan | RM 400.00", new_x="LMARGIN", new_y="NEXT")
    original = pdf.output()

    targets = [_target(
        "bt.pdf: sum (RM 780.00) does not match the declared total (RM 750.00).",
        wrong="RM 750.00",
        suggested="RM 780.00",
        evidence=["Jumlah dituntut: RM 750.00"],
    )]
    out = annotate_document(original, "bt.pdf", targets)

    reader = PdfReader(io.BytesIO(out))
    text = "\n".join((p.extract_text() or "") for p in reader.pages)
    assert "Recommended fix: RM 780.00" in text
    assert "BUDGET_SUM_MISMATCH" in text
    # original line still present
    assert "RM 750.00" in text


def test_pdf_no_match_returns_original_bytes():
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    pdf.cell(0, 8, "Nothing relevant here")
    original = pdf.output()

    targets = [_target("other.pdf: unrelated", wrong="RM 9.99")]
    out = annotate_document(original, "bt.pdf", targets)
    reader = PdfReader(io.BytesIO(out))
    assert "Recommended fix" not in (reader.pages[0].extract_text() or "")


# ---------- route-level: the served /file copy is annotated ----------

import pytest


@pytest.mark.asyncio
async def test_file_endpoint_serves_annotated_copy():
    """Regression: the endpoint must return the ANNOTATED bytes, not the
    stored original, when findings exist."""
    import json as _json
    import uuid
    from httpx import ASGITransport, AsyncClient
    from app.main import app
    from app.database import init_db, SessionLocal
    from app.models import Document as DocModel, DocumentFile, Event
    from sqlalchemy import select
    from app.router_events import _fix_targets_for_doc

    await init_db()
    ws = str(uuid.uuid4())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/api/events", headers={"X-Workspace-ID": ws}, json={"title": "Ann E2E"})
        eid = r.json()["id"]

        # insert a document + stored bytes + a finding directly
        async with SessionLocal() as s:
            ev = await s.get(Event, eid)
            ev.status = "AUDITED"
            d = DocModel(event_id=eid, workspace_id=ws, file_name="kk.docx",
                         file_hash="ann-e2e", doc_type="kertas_kerja")
            s.add(d)
            await s.flush()
            s.add(DocumentFile(document_id=d.id, workspace_id=ws, content=_kk_docx_bytes()))
            from app.models import AuditFinding
            finding = AuditFinding(
                event_id=eid, workspace_id=ws, rule_code="BUDGET_SUM_MISMATCH",
                severity="CRITICAL_ERROR",
                message="kk.docx: sum (RM 750.00) does not match the declared total (RM 1,000.00).",
                conflicting_values=_json.dumps(
                    {"computed_total": "750.00", "declared_total": "1000.00"}),
                evidence_snippets=_json.dumps([{
                    "file_name": "kk.docx", "location": "Body",
                    "quoted_snippet": "Jumlah dituntut: RM 1,000.00 keseluruhan program"}]),
                suggested_fix="Correct the total.",
            )
            s.add(finding)
            await s.commit()
            doc_id = d.id

        r = await c.get(f"/api/events/{eid}/documents/{doc_id}/file",
                        headers={"X-Workspace-ID": ws})
        assert r.status_code == 200
        served = DocxReader(io.BytesIO(r.content))
        text = "\n".join(p.text for p in served.paragraphs)
        assert "[AUDIT 1]" in text, "served copy must be annotated"
        assert "Recommended fix: RM 750.00" in text

        # annotate=false returns the pristine original
        r = await c.get(f"/api/events/{eid}/documents/{doc_id}/file?annotate=false",
                        headers={"X-Workspace-ID": ws})
        plain = DocxReader(io.BytesIO(r.content))
        assert "[AUDIT" not in "\n".join(p.text for p in plain.paragraphs)
