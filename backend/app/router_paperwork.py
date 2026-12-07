"""Kertas Kerja / paperwork .docx export (F9, workflow doc stage 4B).

POST /api/events/{event_id}/generate-paperwork — builds the Kertas Kerja
directly from the event's verified ExtractedField rows. ZERO LLM calls
(hardening skill §5: generation endpoints that don't need the model must not
touch it). Gate rule matches router_audit: the event must be VERIFIED
(or AUDITED/EXPORTED). Workspace isolation via X-Workspace-ID; another
workspace's event returns 404.
"""
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .database import get_session
from .errors import EventNotVerifiedError
from .models import Document, Event, ExtractedField
from .paperwork_export import render_paperwork_docx
from .router_ingest import _get_event, get_workspace_id

logger = logging.getLogger(__name__)
router = APIRouter()

AUDITABLE_STATUSES = {"VERIFIED", "AUDITED", "EXPORTED"}


async def _verified_fields(session: AsyncSession, workspace_id: str, event_id: str) -> dict:
    docs = (await session.execute(
        select(Document).where(Document.event_id == event_id,
                               Document.workspace_id == workspace_id)
    )).scalars().all()
    doc_ids = [d.id for d in docs]
    if not doc_ids:
        return {}
    rows = (await session.execute(
        select(ExtractedField).where(ExtractedField.document_id.in_(doc_ids))
    )).scalars().all()
    fields: dict = {}
    for r in rows:
        if not r.is_verified:
            continue  # unverified rows are never rendered (zero-fabrication)
        fields.setdefault(r.field_name, []).append({
            "document_id": r.document_id,
            "field_value": r.field_value,
        })
    return fields


@router.post("/events/{event_id}/generate-paperwork")
async def generate_paperwork(
    event_id: str,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    event = await _get_event(session, workspace_id, event_id)
    if event.status not in AUDITABLE_STATUSES:
        raise EventNotVerifiedError(
            f"Event must be VERIFIED before generating paperwork (current status: "
            f"{event.status}).", "event_not_verified"
        )

    fields = await _verified_fields(session, workspace_id, event_id)
    content = render_paperwork_docx(event.title, fields)
    if not content:
        from .errors import AppError
        raise AppError("Paperwork rendering produced an empty document.", "internal_error")

    safe_title = "".join(c for c in (event.title or "event")
                         if c.isalnum() or c in " -_")[:60].strip()
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="kertas_kerja_{safe_title or "event"}.docx"'},
    )
