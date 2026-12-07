"""Sample-event seeding (TASKS.md Person 3): clone one ready-made UM Chess
Club demo event into every new workspace so judges can test the full
pipeline — verify, audit, generate — with zero setup and zero LLM calls.

The sample carries pre-extracted fields with verbatim provenance (identical
shape to what router_ingest stores after a real extraction), so the Verify,
Audit, and Generate stages work without touching the ILMU API. It also
deliberately contains a budget sum mismatch and a venue discrepancy so the
deterministic audit has real findings to surface.
"""
import hashlib
import json

from sqlalchemy.ext.asyncio import AsyncSession

from .models import Document, DocumentFile, Event, ExtractedField


def _f(field_name, raw, normalised, location, snippet):
    return {
        "field_name": field_name,
        "raw": raw,
        "normalised": normalised,
        "location": location,
        "quoted_snippet": snippet,
    }


# Two "uploaded" documents, stored exactly as router_ingest would store them.
KERTAS_KERJA = {
    "doc_type": "kertas_kerja",
    "present_sections": [
        "MAKLUMAT PROGRAM", "TUJUAN PROGRAM", "OBJEKTIF PROGRAM",
        "TARIKH, MASA DAN TEMPAT", "TENTATIF PROGRAM",
        "JAWATANKUASA PELAKSANA", "ANGGARAN BELANJAWAN", "PENUTUP",
    ],
    "fields": [
        _f("event_name", "Kejohanan Catur Terbuka UM 2026", None,
           "Section: MAKLUMAT PROGRAM",
           "Nama Program: Kejohanan Catur Terbuka UM 2026 | Anjuran: Kelab Catur UM"),
        _f("event_dates", "14-15 November 2026", {"start": "2026-11-14", "end": "2026-11-15"},
           "Section: TARIKH, MASA DAN TEMPAT",
           "Tarikh: 14-15 November 2026 | Masa: 8.00 pagi - 5.00 petang"),
        _f("venue", "Dewan Kuliah A, Fakulti Sains Komputer", None,
           "Section: TARIKH, MASA DAN TEMPAT",
           "Tempat: Dewan Kuliah A, Fakulti Sains Komputer"),
        _f("budget_items", json.dumps({
            "item": "Cenderahati pingat", "proposed_rm": {"raw": "RM 400.00", "normalised": "400.00"},
            "approved_rm": None, "actual_rm": None,
            "chunk_id": "c7", "location": "Table 1, Row 2",
            "quoted_snippet": "Cenderahati pingat | RM 400.00",
        }), None, "Table 1, Row 2", "Cenderahati pingat | RM 400.00"),
        _f("budget_items", json.dumps({
            "item": "Makanan dan minuman peserta", "proposed_rm": {"raw": "RM 350.00", "normalised": "350.00"},
            "approved_rm": None, "actual_rm": None,
            "chunk_id": "c8", "location": "Table 1, Row 3",
            "quoted_snippet": "Makanan dan minuman peserta | RM 350.00",
        }), None, "Table 1, Row 3", "Makanan dan minuman peserta | RM 350.00"),
        _f("budget_total_proposed", "RM 750.00", "750.00",
           "Section: ANGGARAN BELANJAWAN", "Jumlah Anggaran: RM 750.00"),
        _f("ajk_list", json.dumps({
            "name": "Ahmad Faiz bin Osman", "matric_no": "A20261123", "role": "Pengerusi",
            "chunk_id": "c10", "location": "Table 2, Row 2",
            "quoted_snippet": "Ahmad Faiz bin Osman | A20261123 | Pengerusi",
        }), None, "Table 2, Row 2", "Ahmad Faiz bin Osman | A20261123 | Pengerusi"),
        _f("ajk_list", json.dumps({
            "name": "Nurul Izzah binti Kamarudin", "matric_no": "A20261445", "role": "Setiausaha",
            "chunk_id": "c11", "location": "Table 2, Row 3",
            "quoted_snippet": "Nurul Izzah binti Kamarudin | A20261445 | Setiausaha",
        }), None, "Table 2, Row 3", "Nurul Izzah binti Kamarudin | A20261445 | Setiausaha"),
        _f("ajk_list", json.dumps({
            "name": "Lim Wei Jian", "matric_no": "A20261077", "role": "Bendahari",
            "chunk_id": "c12", "location": "Table 2, Row 4",
            "quoted_snippet": "Lim Wei Jian | A20261077 | Bendahari",
        }), None, "Table 2, Row 4", "Lim Wei Jian | A20261077 | Bendahari"),
    ],
}

# Budget tracker: line items sum to RM 780 but the declared total is RM 750
# (the demo's deliberate critical audit finding), and venue differs from the
# Kertas Kerja (Dewan Kuliah A vs DK A FCSK is alias-matched to the same hall,
# so the venue rule passes — while a deliberate date mismatch triggers DATE_*).
BUDGET_TRACKER = {
    "doc_type": "budget_tracker",
    "present_sections": ["PERINCIAN KOS", "JUMLAH BELANJAWAN"],
    "fields": [
        _f("event_name", "Kejohanan Catur Terbuka UM 2026", None,
           "Page 1", "Kejohanan Catur Terbuka UM 2026 — Penyata Belanjawan"),
        _f("event_dates", "14-16 November 2026", {"start": "2026-11-14", "end": "2026-11-16"},
           "Page 1", "Tarikh program: 14-16 November 2026"),
        _f("budget_items", json.dumps({
            "item": "Cenderahati pingat", "proposed_rm": {"raw": "RM 400.00", "normalised": "400.00"},
            "approved_rm": {"raw": "RM 400.00", "normalised": "400.00"},
            "actual_rm": None, "chunk_id": "c2", "location": "Page 1, Table 1, Row 2",
            "quoted_snippet": "Cenderahati pingat | RM 400.00 | RM 400.00",
        }), None, "Page 1, Table 1, Row 2", "Cenderahati pingat | RM 400.00 | RM 400.00"),
        _f("budget_items", json.dumps({
            "item": "Makanan dan minuman peserta", "proposed_rm": {"raw": "RM 380.00", "normalised": "380.00"},
            "approved_rm": {"raw": "RM 380.00", "normalised": "380.00"},
            "actual_rm": None, "chunk_id": "c3", "location": "Page 1, Table 1, Row 3",
            "quoted_snippet": "Makanan dan minuman peserta | RM 380.00 | RM 380.00",
        }), None, "Page 1, Table 1, Row 3", "Makanan dan minuman peserta | RM 380.00 | RM 380.00"),
        _f("budget_total_proposed", "RM 750.00", "750.00",
           "Page 1, Section: JUMLAH BELANJAWAN", "Jumlah: RM 750.00"),
        _f("budget_total_approved", "RM 750.00", "750.00",
           "Page 1, Section: JUMLAH BELANJAWAN", "Jumlah diluluskan: RM 750.00"),
    ],
}

SAMPLE_EVENT = {
    "title": "Kejohanan Catur Terbuka UM 2026 (Sample)",
    "event_date": "14-15 November 2026",
    "venue": "Dewan Kuliah A, Fakulti Sains Komputer",
    "description": (
        "Ready-made demo event seeded for every new workspace. Open it to try "
        "Verify, Audit, and Generate — no upload needed. It contains a "
        "deliberate budget mismatch (line items sum to RM 780 vs declared "
        "RM 750) and date discrepancy to show how the audit surfaces errors."
    ),
}

SAMPLE_DOCS = [
    ("kertas_kerja_catur_um.docx", KERTAS_KERJA),
    ("budget_tracker_catur_um.pdf", BUDGET_TRACKER),
]


def _content_chunks_for(payload: dict) -> list:
    """Synthesise viewable chunk rows for a seeded sample document from its
    fields + present sections, so the doc viewer can render the demo event."""
    chunks = []
    for i, heading in enumerate(payload.get("present_sections", []), start=1):
        chunks.append({"id": f"c{i}", "location": f"Section: {heading}",
                       "kind": "heading", "text": heading})
    n = len(chunks)
    for f in payload.get("fields", []):
        n += 1
        loc = f.get("location") or "Body"
        text = f.get("quoted_snippet") or str(f.get("raw") or "")
        chunks.append({"id": f"c{n}", "location": loc, "kind": "text", "text": text})
    return chunks


def _sample_docx_bytes(payload: dict) -> bytes:
    """Real .docx bytes for a seeded sample document: every present section
    heading + each field's quoted snippet as a body line. Anchors the audit
    annotations (highlights land on these lines)."""
    import io
    from docx import Document as Docx

    doc = Docx()
    doc.add_heading(payload.get("title") or SAMPLE_EVENT["title"], level=0)
    for heading in payload.get("present_sections", []):
        doc.add_heading(heading, level=1)
        for f in payload.get("fields", []):
            if (f.get("location") or "").endswith(heading) or heading in (f.get("location") or ""):
                doc.add_paragraph(f.get("quoted_snippet") or str(f.get("raw") or ""))
    # any fields not placed under a heading go at the end
    placed = {
        f.get("quoted_snippet") for h in payload.get("present_sections", [])
        for f in payload.get("fields", []) if h in (f.get("location") or "")
    }
    for f in payload.get("fields", []):
        snippet = f.get("quoted_snippet")
        if snippet and snippet not in placed:
            doc.add_paragraph(snippet)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _sample_pdf_bytes(payload: dict) -> bytes:
    """Real .pdf bytes for a seeded sample budget tracker. Core fonts only
    (Helvetica); non-Latin-1 characters are transliterated to keep fpdf happy.
    """
    from fpdf import FPDF

    def _ascii(text: str) -> str:
        return (text or "").encode("latin-1", "replace").decode("latin-1")

    pdf = FPDF()
    pdf.set_auto_page_break(False)
    pdf.set_margins(14, 14, 14)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", size=13)
    pdf.cell(0, 8, _ascii(payload.get("title") or SAMPLE_EVENT["title"]))
    pdf.ln(10)
    pdf.set_font("Helvetica", size=10)
    for heading in payload.get("present_sections", []):
        pdf.set_font("Helvetica", "B", size=11)
        pdf.cell(0, 7, _ascii(heading))
        pdf.ln(8)
        pdf.set_font("Helvetica", size=10)
        for f in payload.get("fields", []):
            if heading in (f.get("location") or ""):
                pdf.cell(0, 6, _ascii(f.get("quoted_snippet") or str(f.get("raw") or "")))
                pdf.ln(7)
    placed = {
        f.get("quoted_snippet") for h in payload.get("present_sections", [])
        for f in payload.get("fields", []) if h in (f.get("location") or "")
    }
    for f in payload.get("fields", []):
        snippet = f.get("quoted_snippet")
        if snippet and snippet not in placed:
            pdf.cell(0, 6, _ascii(snippet))
            pdf.ln(7)
    return bytes(pdf.output())


def _sample_file_bytes(file_name: str, payload: dict) -> bytes:
    if file_name.lower().endswith(".pdf"):
        return _sample_pdf_bytes(payload)
    return _sample_docx_bytes(payload)


async def seed_sample_event(session: AsyncSession, workspace_id: str) -> Event:
    """Create the demo event with pre-extracted documents. Caller commits."""
    event = Event(
        workspace_id=workspace_id,
        title=SAMPLE_EVENT["title"],
        event_date=SAMPLE_EVENT["event_date"],
        venue=SAMPLE_EVENT["venue"],
        description=SAMPLE_EVENT["description"],
        status="INGESTED",
        is_sample=True,
    )
    session.add(event)
    await session.flush()

    for file_name, payload in SAMPLE_DOCS:
        file_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        doc = Document(
            event_id=event.id, workspace_id=workspace_id,
            file_name=file_name, file_hash=file_hash,
            doc_type=payload["doc_type"],
            raw_llm_output=json.dumps({**payload, 'content_chunks': _content_chunks_for(payload)}),
        )
        session.add(doc)
        await session.flush()
        # store real file bytes so the demo's "Open original document" and
        # in-document annotations work with zero setup
        session.add(DocumentFile(
            document_id=doc.id, workspace_id=workspace_id,
            content=_sample_file_bytes(file_name, payload),
        ))
        for f in payload["fields"]:
            session.add(ExtractedField(
                document_id=doc.id,
                field_name=f["field_name"],
                field_value=json.dumps({"raw": f["raw"], "normalised": f["normalised"]}),
                source_quote=f["quoted_snippet"],
                location=f["location"],
                is_verified=False,
            ))
    return event
