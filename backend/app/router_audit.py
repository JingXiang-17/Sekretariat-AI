"""Audit routes (F6–F8, F10): run deterministic compliance checks, persist
AuditFinding rows, and export the report as .docx/.pdf.

Gate rule (workflow doc §2 stage 3): audit endpoints reject events whose
status has not reached VERIFIED. Re-runs on AUDITED/EXPORTED events replace
the previous findings.
"""
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .audit_engine import run_audit, summarize
from .database import get_session
from .errors import AppError, EventNotVerifiedError, NotFoundError
from .export_report import render_audit_docx, render_audit_pdf
from .models import AuditFinding, Document, Event, ExtractedField
from .router_ingest import get_workspace_id

logger = logging.getLogger(__name__)
router = APIRouter()

AUDITABLE_STATUSES = {"VERIFIED", "AUDITED", "EXPORTED"}


async def _get_event(session: AsyncSession, workspace_id: str, event_id: str) -> Event:
    event = await session.get(Event, event_id)
    if event is None or event.workspace_id != workspace_id:
        raise NotFoundError("Event not found.")
    return event


async def _load_event_data(session: AsyncSession, workspace_id: str, event_id: str):
    docs = (await session.execute(
        select(Document).where(Document.event_id == event_id,
                               Document.workspace_id == workspace_id)
    )).scalars().all()
    if not docs:
        raise AppError("No documents uploaded for this event.", "not_found")

    import json
    doc_ids = [d.id for d in docs]
    rows = (await session.execute(
        select(ExtractedField).where(ExtractedField.document_id.in_(doc_ids))
    )).scalars().all()

    present_by_doc = {}
    for d in docs:
        try:
            stored = json.loads(d.raw_llm_output or "{}")
            present_by_doc[d.id] = stored.get("present_sections", [])
        except (json.JSONDecodeError, TypeError):
            present_by_doc[d.id] = []

    documents = [{
        "id": d.id, "file_name": d.file_name, "doc_type": d.doc_type,
        "present_sections": present_by_doc.get(d.id, []),
    } for d in docs]
    fields = [{
        "document_id": r.document_id, "field_name": r.field_name,
        "field_value": r.field_value, "source_quote": r.source_quote,
        "location": r.location, "is_verified": r.is_verified,
    } for r in rows]
    return documents, fields


def _finding_to_json(row: AuditFinding) -> dict:
    import json
    return {
        "id": row.id,
        "rule_code": row.rule_code,
        "severity": row.severity,
        "message": row.message,
        "conflicting_values": json.loads(row.conflicting_values or "null"),
        "evidence_snippets": json.loads(row.evidence_snippets or "null"),
        "suggested_fix": row.suggested_fix,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


@router.post("/events/{event_id}/audit")
async def run_event_audit(
    event_id: str,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    event = await _get_event(session, workspace_id, event_id)
    if event.status not in AUDITABLE_STATUSES:
        raise EventNotVerifiedError(
            f"Event must be VERIFIED before auditing (current status: "
            f"{event.status}).", "event_not_verified"
        )

    documents, fields = await _load_event_data(session, workspace_id, event_id)
    findings = run_audit(documents, fields)

    # Re-run replaces old findings (workflow doc §3 stage 3)
    await session.execute(delete(AuditFinding).where(
        AuditFinding.event_id == event_id,
        AuditFinding.workspace_id == workspace_id,
    ))
    for f in findings:
        session.add(AuditFinding(**f.to_row(event_id, workspace_id)))
    if event.status != "EXPORTED":
        event.status = "AUDITED"
    await session.commit()

    summary = summarize(findings)
    return {
        "event_id": event_id,
        "status": event.status,
        "summary": summary,
        "findings": [
            {"rule_code": f.rule_code, "severity": f.severity, "message": f.message,
             "conflicting_values": f.conflicting_values,
             "evidence_snippets": f.evidence_snippets,
             "suggested_fix": f.suggested_fix}
            for f in findings
        ],
    }


@router.get("/events/{event_id}/audit")
async def get_event_audit(
    event_id: str,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    await _get_event(session, workspace_id, event_id)
    rows = (await session.execute(
        select(AuditFinding).where(AuditFinding.event_id == event_id,
                                   AuditFinding.workspace_id == workspace_id)
        .order_by(AuditFinding.created_at)
    )).scalars().all()
    if not rows:
        raise AppError("No audit has been run for this event yet.", "not_found")

    findings = [_finding_to_json(r) for r in rows]
    counts = {"CRITICAL_ERROR": 0, "WARNING": 0, "PASSED": 0}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    verdict = ("FAIL" if counts["CRITICAL_ERROR"]
               else "PASS_WITH_WARNINGS" if counts["WARNING"] else "PASS")
    return {"event_id": event_id, "summary": {"counts": counts, "verdict": verdict},
            "findings": findings}


@router.get("/events/{event_id}/audit/export")
async def export_event_audit(
    event_id: str,
    format: str = Query(default="docx", pattern="^(docx|pdf)$"),
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    event = await _get_event(session, workspace_id, event_id)
    if event.status not in AUDITABLE_STATUSES:
        raise EventNotVerifiedError(
            f"Event must be VERIFIED before exporting an audit report (current "
            f"status: {event.status}).", "event_not_verified"
        )
    rows = (await session.execute(
        select(AuditFinding).where(AuditFinding.event_id == event_id,
                                   AuditFinding.workspace_id == workspace_id)
        .order_by(AuditFinding.created_at)
    )).scalars().all()
    if not rows:
        raise AppError("No audit has been run for this event yet.", "not_found")

    findings = [_finding_to_json(r) for r in rows]
    counts = {"CRITICAL_ERROR": 0, "WARNING": 0, "PASSED": 0}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    verdict = ("FAIL" if counts["CRITICAL_ERROR"]
               else "PASS_WITH_WARNINGS" if counts["WARNING"] else "PASS")

    title = f"Laporan Audit Pematuhan — {event.title or event_id}"
    safe_title = "".join(c for c in (event.title or "event") if c.isalnum() or c in " -_")[:60].strip()
    if format == "pdf":
        content, media = render_audit_pdf(title, findings, counts, verdict), "application/pdf"
        filename = f"audit_report_{safe_title or 'event'}.pdf"
    else:
        content, media = render_audit_docx(title, findings, counts, verdict), (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        filename = f"audit_report_{safe_title or 'event'}.docx"

    event.status = "EXPORTED"
    await session.commit()
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
