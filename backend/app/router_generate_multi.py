"""Jana Dokumen "Other Documents" flow (many-to-many, F5).

POST /api/events/{event_id}/generate-multi
- Input: an event whose uploaded documents are BOTH the templates and the
  data sources (the frontend uploads them into one working event), plus
  optional free-text notes. The classifier has already labelled each doc
  (borang_8, borang_2, kertas_kerja, minit_mesyuarat, borang_lain, ...).
- Ordering is code-side (never the LLM): documents are grouped and ordered
  by classified type — borang_8, borang_2, kertas_kerja, borang_lain, then
  the rest — so the user never has to order anything.
- Rendering: for each ordered group, the deterministic paperwork renderer
  (verified fields -> BM sections); free-text notes go through the Minit
  drafter. Output is ONE combined .docx.
"""
import json
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .database import get_session
from .errors import AppError, NotFoundError
from .models import Document, Event, ExtractedField
from .router_ingest import _get_event, get_workspace_id
from .paperwork_export import extract_text

logger = logging.getLogger(__name__)
router = APIRouter()

# Render order per classified doc_type (code-side ordering, no LLM logic)
DOC_TYPE_ORDER = [
    "borang_8", "borang_2", "kertas_kerja", "borang_lain",
    "budget_tracker", "minit_mesyuarat", "other",
]


class MultiGenerateRequest(BaseModel):
    raw_notes: str | None = Field(default=None, max_length=20000)

    model_config = ConfigDict(extra="ignore")


async def _event_fields_by_doc(session: AsyncSession, event_id: str, workspace_id: str):
    docs = (await session.execute(
        select(Document).where(Document.event_id == event_id,
                               Document.workspace_id == workspace_id)
    )).scalars().all()
    out = {}
    for d in docs:
        rows = (await session.execute(
            select(ExtractedField).where(ExtractedField.document_id == d.id)
        )).scalars().all()
        fields: dict = {}
        for r in rows:
            fields.setdefault(r.field_name, []).append({
                "field_value": r.field_value,
            })
        out[d.id] = {"doc": d, "fields": fields}
    return out


def _ordered_docs(by_doc: dict) -> list:
    rank = {t: i for i, t in enumerate(DOC_TYPE_ORDER)}
    return sorted(
        by_doc.values(),
        key=lambda e: (rank.get(e["doc"].doc_type, 99), e["doc"].uploaded_at or ""),
    )


def _render_group(doc, fields: dict) -> list:
    """Deterministic BM section for one document group (paperwork renderer)."""
    from docx import Document as Docx
    from docx.shared import Pt

    d = Docx()
    label = {
        "borang_8": "Borang 8 — Pinjaman Peralatan/Tempat",
        "borang_2": "Borang 2 — Kebenaran Program",
        "kertas_kerja": "Kertas Kerja",
        "borang_lain": "Borang Lain-lain",
        "budget_tracker": "Penyata Belanjawan",
        "minit_mesyuarat": "Minit Mesyuarat",
        "other": "Dokumen",
    }.get(doc.doc_type, "Dokumen")
    d.add_heading(f"{label} — {doc.file_name}", level=1)

    by_name: dict = {}
    for r in fields.get("event_name", []):
        d.add_paragraph(f"Nama Program: {extract_text(r.get('field_value'))}")
    for name, rows in fields.items():
        if name == "event_name":
            continue
        for r in rows:
            text = extract_text(r.get("field_value"))
            if text and text != "[TIDAK DINYATAKAN]":
                by_name.setdefault(name, []).append(text)
    for name in ("event_dates", "venue"):
        for text in by_name.pop(name, []):
            d.add_paragraph(f"{'Tarikh' if name == 'event_dates' else 'Tempat'}: {text}")
    if by_name.get("budget_items"):
        d.add_heading("Belanjawan", level=2)
        table = d.add_table(rows=1, cols=2)
        table.style = "Table Grid"
        table.rows[0].cells[0].text = "Butiran"
        table.rows[0].cells[1].text = "Jumlah (RM)"
        from .paperwork_export import _rows_from_field, _item_cells
        for r in fields.get("budget_items", []):
            for item in _rows_from_field(r.get("field_value")):
                cells = _item_cells(item, "budget_items")
                if cells[0] == "[TIDAK DINYATAKAN]":
                    continue
                row = table.add_row().cells
                row[0].text, row[1].text = cells
        for tier_label, name in (("Jumlah Cadangan", "budget_total_proposed"),
                                  ("Jumlah Diluluskan", "budget_total_approved"),
                                  ("Jumlah Sebenar", "budget_total_actual")):
            if by_name.get(name):
                d.add_paragraph(f"{tier_label}: {by_name.pop(name)[0]}")
    for name, texts in by_name.items():
        pretty = {
            "ajk_list": "Jawatankuasa", "pics": "PIC", "decisions": "Keputusan",
            "action_items": "Tindakan",
        }.get(name, name.replace("_", " ").title())
        d.add_heading(pretty, level=2)
        for text in texts:
            d.add_paragraph(text)
    return d


@router.post("/events/{event_id}/generate-multi")
async def generate_multi(
    event_id: str,
    body: MultiGenerateRequest,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    event = await _get_event(session, workspace_id, event_id)
    by_doc = await _event_fields_by_doc(session, event_id, workspace_id)
    if not by_doc and not (body.raw_notes or "").strip():
        raise NotFoundError("No documents or notes to generate from.")

    from docx import Document as CombinedDocx
    import io

    combined = CombinedDocx()
    combined.add_heading(f"Dokumen Jana — {event.title}", level=0)

    for entry in _ordered_docs(by_doc):
        group_doc = _render_group(entry["doc"], entry["fields"])
        # merge each group's body into the combined document
        for para in group_doc.paragraphs:
            combined.add_paragraph(para.text, style=para.style)
        for table in group_doc.tables:
            new_table = combined.add_table(rows=0, cols=2)
            new_table.style = "Table Grid"
            for row in table.rows:
                cells = new_table.add_row().cells
                cells[0].text, cells[1].text = row.cells[0].text, row.cells[1].text

    # free-text notes -> Minit drafting section (LLM, zero-fabrication)
    notes = (body.raw_notes or "").strip()
    if notes:
        from .router_minit import draft_minit_llm
        from .minit_export import render_minit_docx
        drafted = await draft_minit_llm(notes, {})
        minit_doc_bytes = render_minit_docx(drafted)
        # append the minit's paragraphs into the combined doc
        minit_doc = CombinedDocx(io.BytesIO(minit_doc_bytes))
        for para in minit_doc.paragraphs:
            if para.text.strip():
                combined.add_paragraph(para.text, style=para.style)
        for table in minit_doc.tables:
            combined.add_table(rows=1, cols=len(table.columns))

    buf = io.BytesIO()
    combined.save(buf)
    content = buf.getvalue()
    if len(content) < 500:
        raise AppError("Generation produced an empty document.")

    safe_title = "".join(c for c in (event.title or "event")
                         if c.isalnum() or c in " -_")[:60].strip()
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="dokumen_jana_{safe_title or "event"}.docx"'},
    )
