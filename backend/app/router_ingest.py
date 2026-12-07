"""Ingestion & review routes (extraction skill §6).

Every query is filtered by workspace_id from X-Workspace-ID. Another
workspace's resource returns 404 (hardening skill §3).
"""
import hashlib
import json
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .database import get_session
from .errors import AppError, NotFoundError
from .extractor import classify, extract
from .models import Document, DocumentFile, Event, ExtractedField, Workspace
from .parsers import check_magic_bytes, compact, parse_docx, parse_pdf, present_sections

logger = logging.getLogger(__name__)
router = APIRouter()

SUPPORTED_EXTENSIONS = {".pdf", ".docx"}


# ---------- workspace isolation ----------

async def get_workspace_id(x_workspace_id: str | None = Header(default=None)) -> str:
    if not x_workspace_id:
        raise HTTPException(status_code=400, detail="Missing X-Workspace-ID header.")
    try:
        UUID(x_workspace_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="X-Workspace-ID must be a UUID.")
    return x_workspace_id


async def ensure_workspace(session: AsyncSession, workspace_id: str) -> Workspace:
    """Return the workspace, creating and seeding a sample event if new.
    Unique-constraint conflict under concurrent first requests is tolerated."""
    ws = await session.get(Workspace, workspace_id)
    if ws is None:
        ws = Workspace(id=workspace_id, workspace_code="")
        session.add(ws)
        try:
            await session.flush()
        except Exception:
            await session.rollback()
            ws = await session.get(Workspace, workspace_id)
            if ws is None:
                raise AppError("Could not create workspace.", "internal_error")
            return ws
        # Auto-seed one isolated sample event per new workspace (workflow doc §1)
        from .seed import seed_sample_event
        await seed_sample_event(session, workspace_id)
        await session.commit()
    return ws


async def _get_event(session: AsyncSession, workspace_id: str, event_id: str) -> Event:
    event = await session.get(Event, event_id)
    if event is None or event.workspace_id != workspace_id:
        raise NotFoundError("Event not found.")
    return event


# ---------- helpers ----------

def _validate_upload(file: UploadFile, data: bytes) -> None:
    name = (file.filename or "").lower()
    if not name.endswith(tuple(SUPPORTED_EXTENSIONS)):
        raise AppError("Only .docx and text-based .pdf are supported.", "unsupported_type")
    if len(data) == 0:
        raise AppError("Empty file.", "unreadable_document")
    check_magic_bytes(data, name)


def _parse(file: UploadFile, data: bytes) -> list:
    name = (file.filename or "").lower()
    if name.endswith(".pdf"):
        return parse_pdf(data)
    return parse_docx(data)


def _store_fields(session: AsyncSession, document_id: str, result) -> None:
    for vf in result.fields:
        session.add(ExtractedField(
            document_id=document_id,
            field_name=vf.field_name,
            field_value=json.dumps(
                {"raw": vf.raw_value, "normalised": _jsonable(vf.normalised)},
                default=str,
            ),
            source_quote=vf.quoted_snippet or "",
            location=vf.location or "",
            is_verified=False,
        ))


def _jsonable(value):
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _merged_present_sections(parser_headings: list, result) -> list:
    """Parser-detected headings plus LLM-extracted section headings, deduped
    in document order. PDFs have no Word heading styles, so the LLM list is
    the fallback that keeps present_sections non-empty for real PDFs."""
    merged: dict[str, None] = {}
    for heading in list(parser_headings) + list(getattr(result, "section_headings", []) or []):
        if heading and heading not in merged:
            merged[heading] = None
    return list(merged)


# ---------- routes ----------
# Event CRUD (POST/GET /events) lives in router_events.py.

@router.post("/events/{event_id}/documents")
async def upload_documents(
    event_id: str,
    files: list[UploadFile] = File(...),
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    await ensure_workspace(session, workspace_id)
    event = await _get_event(session, workspace_id, event_id)

    responses = []
    for file in files:
        data = await file.read()
        _validate_upload(file, data)
        file_hash = hashlib.sha256(data).hexdigest()

        # Cache lookup: (workspace_id, file_hash) — zero LLM calls on hit
        cached = (await session.execute(
            select(Document).where(
                Document.workspace_id == workspace_id,
                Document.file_hash == file_hash,
            )
        )).scalar_one_or_none()

        if cached is not None and cached.raw_llm_output:
            doc = Document(
                event_id=event_id, workspace_id=workspace_id,
                file_name=file.filename, file_hash=file_hash,
                doc_type=cached.doc_type,
                raw_llm_output=cached.raw_llm_output,
            )
            session.add(doc)
            await session.flush()
            # Rebuild fields from stored raw output with is_verified=False;
            # never copy user-edited rows (extraction skill §5).
            stored = json.loads(cached.raw_llm_output)
            result = _result_from_stored(stored)
            _store_fields(session, doc.id, result)
            responses.append({"document_id": doc.id, "file_name": file.filename,
                              "cached": True, "fields": len(result.fields), "warnings": []})
            continue

        chunks = compact(_parse(file, data))
        parser_headings = present_sections(chunks)
        doc_type = await classify(chunks)
        result = await extract(chunks)
        result.doc_type = doc_type

        doc = Document(
            event_id=event_id, workspace_id=workspace_id,
            file_name=file.filename, file_hash=file_hash,
            doc_type=doc_type,
            raw_llm_output=json.dumps(
                {"doc_type": doc_type, "fields": [
                    {"field_name": f.field_name, "raw": f.raw_value,
                     "normalised": _jsonable(f.normalised), "chunk_id": f.chunk_id,
                     "location": f.location, "quoted_snippet": f.quoted_snippet,
                     "warning": f.warning} for f in result.fields
                ], "present_sections": _merged_present_sections(parser_headings, result),
                 # compacted chunk rows so the doc can be rendered in the UI
                 "content_chunks": [
                     {"id": c.id, "location": c.location, "kind": c.kind, "text": c.text}
                     for c in chunks
                 ]},
                default=str,
            ),
        )
        session.add(doc)
        await session.flush()
        _store_fields(session, doc.id, result)
        # Keep the original bytes so the fix-review UI can open the real file
        session.add(DocumentFile(document_id=doc.id, workspace_id=workspace_id, content=data))
        responses.append({"document_id": doc.id, "file_name": file.filename,
                          "cached": False, "fields": len(result.fields),
                          "warnings": result.warnings})

    event.status = "INGESTED"
    await session.commit()
    return {"event_id": event_id, "status": event.status, "documents": responses}


def _result_from_stored(stored: dict):
    """Rebuild an ExtractionResult-like object from cached raw output."""
    from .extractor import ExtractionResult, VerifiedField

    result = ExtractionResult(doc_type=stored.get("doc_type", "other"))
    for f in stored.get("fields", []):
        result.fields.append(VerifiedField(
            field_name=f["field_name"], raw_value=f.get("raw"),
            normalised=f.get("normalised"), chunk_id=f.get("chunk_id"),
            location=f.get("location"), quoted_snippet=f.get("quoted_snippet"),
            warning=f.get("warning"),
        ))
    return result


@router.get("/events/{event_id}/fields")
async def get_fields(
    event_id: str,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    await _get_event(session, workspace_id, event_id)
    docs = (await session.execute(
        select(Document).where(Document.event_id == event_id,
                               Document.workspace_id == workspace_id)
    )).scalars().all()
    doc_ids = [d.id for d in docs]
    fields = []
    if doc_ids:
        rows = (await session.execute(
            select(ExtractedField).where(ExtractedField.document_id.in_(doc_ids))
        )).scalars().all()
        doc_name = {d.id: d.file_name for d in docs}
        fields = [{
            "id": r.id, "document_id": r.document_id,
            "file_name": doc_name.get(r.document_id),
            "field_name": r.field_name,
            "field_value": json.loads(r.field_value),
            "source_quote": r.source_quote, "location": r.location,
            "is_verified": r.is_verified,
        } for r in rows]
    return {"event_id": event_id, "fields": fields}


@router.patch("/fields/{field_id}")
async def patch_field(
    field_id: str,
    body: dict,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    field = await session.get(ExtractedField, field_id)
    if field is None:
        raise NotFoundError("Field not found.")
    doc = await session.get(Document, field.document_id)
    if doc is None or doc.workspace_id != workspace_id:
        raise NotFoundError("Field not found.")  # 404, not 403 (hardening §3)

    if "field_value" in body:
        field.field_value = json.dumps(
            {"raw": body["field_value"], "normalised": None}
        )
    field.is_verified = True
    await session.commit()
    return {"id": field.id, "field_name": field.field_name,
            "field_value": json.loads(field.field_value), "is_verified": True}


@router.post("/events/{event_id}/verify")
async def verify_event(
    event_id: str,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    event = await _get_event(session, workspace_id, event_id)
    docs = (await session.execute(
        select(Document).where(Document.event_id == event_id,
                               Document.workspace_id == workspace_id)
    )).scalars().all()
    doc_ids = [d.id for d in docs]
    if not doc_ids:
        raise NotFoundError("No documents uploaded for this event.")
    rows = (await session.execute(
        select(ExtractedField).where(ExtractedField.document_id.in_(doc_ids))
    )).scalars().all()
    if not rows:
        raise NotFoundError("No extracted fields to verify.")
    for r in rows:  # default: mark remaining fields verified (extraction skill §6)
        r.is_verified = True
    event.status = "VERIFIED"
    await session.commit()
    return {"event_id": event_id, "status": "VERIFIED", "fields": len(rows)}
