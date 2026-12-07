"""Event & document management routes backing the frontend dashboard and
documents pages: event detail/edit/delete, document listing (with extraction
state), and document deletion.

Workspace isolation follows router_ingest: every query filters by the
X-Workspace-ID workspace, and another workspace's resources return 404.
"""
import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .database import get_session
from .errors import AppError, InvalidRequestError, NotFoundError
from .models import AuditFinding, Document, DocumentFile, Event, ExtractedField, Workspace
from .router_ingest import _get_event, get_workspace_id
from .router_workspace import ensure_workspace_code

logger = logging.getLogger(__name__)
router = APIRouter()

STATUS_LABELS = {
    "CREATED": "Draft",
    "INGESTED": "Awaiting verification",
    "VERIFIED": "Ready to audit",
    "AUDITED": "Audit complete",
    "EXPORTED": "Documents generated",
}


class EventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    event_date: str | None = None
    venue: str | None = None
    description: str | None = None

    model_config = ConfigDict(extra="ignore")


def _event_json(e: Event, doc_count: int = 0) -> dict:
    return {
        "id": e.id,
        "title": e.title,
        "status": e.status,
        "status_label": STATUS_LABELS.get(e.status, e.status),
        "event_date": e.event_date,
        "venue": e.venue,
        "description": e.description,
        "document_count": doc_count,
        "created_at": e.created_at.isoformat() if e.created_at else None,
        "updated_at": e.updated_at.isoformat() if e.updated_at else None,
    }


@router.get("/events")
async def list_events(
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    """List the workspace's events with document counts for the dashboard."""
    events = (await session.execute(
        select(Event).where(Event.workspace_id == workspace_id)
        .order_by(Event.created_at.desc())
    )).scalars().all()
    if not events:
        return {"events": []}
    counts = dict((await session.execute(
        select(Document.event_id, func.count(Document.id))
        .where(Document.workspace_id == workspace_id)
        .group_by(Document.event_id)
    )).all())
    return {"events": [_event_json(e, counts.get(e.id, 0)) for e in events]}


@router.post("/events")
async def create_event(
    body: dict | None = None,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    data = body or {}
    title = (data.get("title") or "").strip()
    if not title:
        raise InvalidRequestError("Event name is required.")
    event = Event(
        workspace_id=workspace_id,
        title=title[:255],
        event_date=data.get("event_date") or None,
        venue=(data.get("venue") or None),
        description=(data.get("description") or None),
        updated_at=datetime.now(timezone.utc),
    )
    session.add(event)
    await session.commit()
    return _event_json(event, 0)


@router.get("/events/{event_id}")
async def get_event(
    event_id: str,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    event = await _get_event(session, workspace_id, event_id)
    doc_count = (await session.execute(
        select(func.count(Document.id)).where(
            Document.event_id == event_id,
            Document.workspace_id == workspace_id)
    )).scalar() or 0
    return _event_json(event, doc_count)


@router.patch("/events/{event_id}")
async def update_event(
    event_id: str,
    body: EventUpdate,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    event = await _get_event(session, workspace_id, event_id)
    if body.title is not None:
        event.title = body.title.strip()[:255]
    if body.event_date is not None:
        event.event_date = body.event_date.strip() or None
    if body.venue is not None:
        event.venue = body.venue.strip() or None
    if body.description is not None:
        event.description = body.description.strip() or None
    event.updated_at = datetime.now(timezone.utc)
    await session.commit()
    return _event_json(event)


@router.delete("/events/{event_id}")
async def delete_event(
    event_id: str,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    event = await _get_event(session, workspace_id, event_id)
    doc_rows = (await session.execute(
        select(Document.id).where(Document.event_id == event_id)
    )).scalars().all()
    if doc_rows:
        await session.execute(delete(ExtractedField).where(
            ExtractedField.document_id.in_(doc_rows)))
        await session.execute(delete(Document).where(
            Document.id.in_(doc_rows)))
    await session.execute(delete(AuditFinding).where(AuditFinding.event_id == event_id))
    await session.delete(event)
    await session.commit()
    return {"deleted": event_id}


# ---------- documents ----------

def _fix_targets_for_doc(findings, doc: Document) -> list:
    """FixTarget dicts for the findings that point at this document."""
    import json as _json

    targets = []
    for f in findings:
        evidence = _json.loads(f.evidence_snippets or "null") or []
        doc_evidence = [e for e in evidence if e.get("file_name") == doc.file_name]
        has_match = bool(doc_evidence) or doc.file_name in (f.message or "")
        if not has_match:
            continue
        values = _json.loads(f.conflicting_values or "null") or {}
        wrong = suggested = None
        if values.get("computed_total") is not None:
            wrong = f"RM {values['declared_total']}" if values.get("declared_total") else None
            suggested = f"RM {values['computed_total']}"
        elif isinstance(values, dict) and len(values) >= 2:
            items = list(values.items())
            wrong, suggested = str(items[0][1]), str(items[1][1])
        targets.append({
            "rule_code": f.rule_code,
            "severity": f.severity,
            "message": f.message,
            "suggested_fix": f.suggested_fix,
            "document_id": doc.id,
            "file_name": doc.file_name,
            "evidence": doc_evidence[:3],
            "location": doc_evidence[0].get("location") if doc_evidence else None,
            "wrong_value": wrong,
            "suggested_value": suggested,
        })
    return targets


def _doc_json(d: Document, field_count: int, verified_count: int) -> dict:
    return {
        "id": d.id,
        "file_name": d.file_name,
        "file_hash": d.file_hash,
        "doc_type": d.doc_type,
        "uploaded_at": d.uploaded_at.isoformat() if d.uploaded_at else None,
        "page_count": None,  # not tracked by the parser contract
        "field_count": field_count,
        "verified_count": verified_count,
        "extraction_state": "done" if d.raw_llm_output else "processing",
        "cached": bool(d.raw_llm_output),
    }


@router.get("/events/{event_id}/documents")
async def list_documents(
    event_id: str,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    await _get_event(session, workspace_id, event_id)
    docs = (await session.execute(
        select(Document).where(
            Document.event_id == event_id,
            Document.workspace_id == workspace_id,
        ).order_by(Document.uploaded_at)
    )).scalars().all()
    out = []
    for d in docs:
        fields = (await session.execute(
            select(ExtractedField.id, ExtractedField.is_verified)
            .where(ExtractedField.document_id == d.id)
        )).all()
        verified = sum(1 for _, v in fields if v)
        out.append(_doc_json(d, len(fields), verified))
    return {"documents": out}


@router.get("/events/{event_id}/documents/{document_id}/content")
async def get_document_content(
    event_id: str,
    document_id: str,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    """Rendered text of one document: the compacted chunk rows captured at
    upload (files themselves are never stored). Extracted-field rows are
    returned with their locations so the UI can highlight where values came
    from and where a suggested fix lands."""
    await _get_event(session, workspace_id, event_id)
    doc = await session.get(Document, document_id)
    if doc is None or doc.event_id != event_id or doc.workspace_id != workspace_id:
        raise NotFoundError("Document not found.")
    try:
        stored = json.loads(doc.raw_llm_output or "{}")
    except (json.JSONDecodeError, TypeError):
        stored = {}
    rows = (await session.execute(
        select(ExtractedField).where(ExtractedField.document_id == document_id)
    )).scalars().all()
    fields = [
        {
            "id": r.id,
            "field_name": r.field_name,
            "field_value": json.loads(r.field_value or "null"),
            "source_quote": r.source_quote,
            "location": r.location,
            "is_verified": r.is_verified,
        }
        for r in rows
    ]
    return {
        "document_id": document_id,
        "file_name": doc.file_name,
        "doc_type": doc.doc_type,
        "content_chunks": stored.get("content_chunks", []),
        "fields": fields,
    }


@router.get("/events/{event_id}/documents/{document_id}/file")
async def download_document_file(
    event_id: str,
    document_id: str,
    annotate: bool = Query(default=True),
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    """The original uploaded file, streamed back so the browser can open or
    download it. With annotate=true (default) and findings present, the served
    copy carries highlights + fix notes at the error locations."""
    from fastapi.responses import Response
    from .annotate import annotate_document

    await _get_event(session, workspace_id, event_id)
    doc = await session.get(Document, document_id)
    if doc is None or doc.event_id != event_id or doc.workspace_id != workspace_id:
        raise NotFoundError("Document not found.")
    stored = (await session.execute(
        select(DocumentFile).where(DocumentFile.document_id == document_id,
                                   DocumentFile.workspace_id == workspace_id)
    )).scalars().first()
    if stored is None or not stored.content:
        raise NotFoundError(
            "The original file is not available (uploaded before file storage).")

    content = stored.content
    if annotate:
        findings = (await session.execute(
            select(AuditFinding).where(
                AuditFinding.event_id == event_id,
                AuditFinding.workspace_id == workspace_id,
                AuditFinding.severity.in_(["CRITICAL_ERROR", "WARNING"]),
            )
        )).scalars().all()
        if findings:
            targets = _fix_targets_for_doc(findings, doc)
            try:
                content = annotate_document(content, doc.file_name, targets)
            except Exception:
                logger.warning("Annotation failed; serving the original file",
                               exc_info=True)
    media = (
        "application/pdf" if (doc.file_name or "").lower().endswith(".pdf")
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'inline; filename="{doc.file_name}"'},
    )


@router.delete("/events/{event_id}/documents/{document_id}")
async def delete_document(
    event_id: str,
    document_id: str,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    await _get_event(session, workspace_id, event_id)
    doc = await session.get(Document, document_id)
    if doc is None or doc.event_id != event_id or doc.workspace_id != workspace_id:
        raise NotFoundError("Document not found.")
    await session.execute(delete(ExtractedField).where(
        ExtractedField.document_id == document_id))
    await session.delete(doc)
    await session.commit()
    return {"deleted": document_id}


@router.get("/events/{event_id}/overview")
async def event_overview(
    event_id: str,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    """One call backing the documents page header: event + documents + field
    stats, so the frontend does not stitch three endpoints on every render."""
    event = await _get_event(session, workspace_id, event_id)
    docs = (await session.execute(
        select(Document).where(
            Document.event_id == event_id,
            Document.workspace_id == workspace_id,
        ).order_by(Document.uploaded_at)
    )).scalars().all()
    out = []
    for d in docs:
        fields = (await session.execute(
            select(ExtractedField.is_verified).where(
                ExtractedField.document_id == d.id)
        )).scalars().all()
        out.append(_doc_json(d, len(fields), sum(1 for v in fields if v)))
    ws = await session.get(Workspace, workspace_id)
    workspace_code = await ensure_workspace_code(session, ws) if ws else ""
    return {"event": _event_json(event, len(docs)),
            "documents": out, "workspace_code": workspace_code}
