"""Audit routes (F6–F8, F10): run deterministic compliance checks, persist
AuditFinding rows, and export the report as .docx/.pdf.

Gate rule (workflow doc §2 stage 3): audit endpoints reject events whose
status has not reached VERIFIED. Re-runs on AUDITED/EXPORTED events replace
the previous findings.
"""
import json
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
        raise NotFoundError("No documents uploaded for this event.")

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


def _field_payload_json(field_value: str | None) -> dict:
    """field_value is a JSON string {"raw","normalised"} (or plain text)."""
    try:
        value = json.loads(field_value or "null")
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {"raw": value}


def _finding_to_json(row: AuditFinding) -> dict:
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
        raise NotFoundError("No audit has been run for this event yet.")

    findings = [_finding_to_json(r) for r in rows]
    counts = {"CRITICAL_ERROR": 0, "WARNING": 0, "PASSED": 0}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1
    verdict = ("FAIL" if counts["CRITICAL_ERROR"]
               else "PASS_WITH_WARNINGS" if counts["WARNING"] else "PASS")
    return {"event_id": event_id, "summary": {"counts": counts, "verdict": verdict},
            "findings": findings}


@router.get("/events/{event_id}/fix-targets")
async def get_fix_targets(
    event_id: str,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    """Deterministic fix targets for every non-PASSED finding: where the error
    lives (document + line), what's wrong, and the suggested correction —
    computed in Python from the finding's own evidence (no LLM). The reader
    UI highlights these in the document and applies them on user click."""
    event = await _get_event(session, workspace_id, event_id)
    if event.status not in AUDITABLE_STATUSES:
        raise EventNotVerifiedError(
            f"Event must be VERIFIED before reviewing fixes (current status: "
            f"{event.status}).", "event_not_verified"
        )

    docs = (await session.execute(
        select(Document).where(Document.event_id == event_id,
                               Document.workspace_id == workspace_id)
    )).scalars().all()
    doc_by_name = {d.file_name: d for d in docs}

    findings = (await session.execute(
        select(AuditFinding).where(
            AuditFinding.event_id == event_id,
            AuditFinding.workspace_id == workspace_id,
            AuditFinding.severity.in_(["CRITICAL_ERROR", "WARNING"]),
        ).order_by(AuditFinding.created_at)
    )).scalars().all()

    targets = []
    for f in findings:
        evidence = json.loads(f.evidence_snippets or "null") or []
        values = json.loads(f.conflicting_values or "null") or {}
        # the document this finding belongs to (first evidence row)
        doc = None
        for ev in evidence:
            doc = doc_by_name.get(ev.get("file_name"))
            if doc is not None:
                break
        if doc is None:
            # fall back to the file named in the message
            for d in docs:
                if d.file_name in f.message:
                    doc = d
                    break
        if doc is None:
            continue
        evidence_for_doc = [e for e in evidence if e.get("file_name") == doc.file_name]

        # deterministic suggested value: prefer the computed total the engine
        # already derived; else the first differing value pair
        suggested = None
        wrong_value = None
        if values.get("computed_total") is not None:
            suggested = f"RM {values['computed_total']}"
            wrong_value = f"RM {values['declared_total']}" if values.get("declared_total") else None
        elif isinstance(values, dict) and len(values) >= 2:
            items = list(values.items())
            wrong_value, suggested = str(items[0][1]), str(items[1][1])

        targets.append({
            "rule_code": f.rule_code,
            "severity": f.severity,
            "message": f.message,
            "suggested_fix": f.suggested_fix,
            "document_id": doc.id,
            "file_name": doc.file_name,
            "evidence": evidence_for_doc[:3],
            "location": evidence_for_doc[0].get("location") if evidence_for_doc else None,
            "wrong_value": wrong_value,
            "suggested_value": suggested,
        })
    return {"targets": targets}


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
        raise NotFoundError("No audit has been run for this event yet.")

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


@router.post("/events/{event_id}/fix-suggestions")
async def fix_suggestions(
    event_id: str,
    workspace_id: str = Depends(get_workspace_id),
    session: AsyncSession = Depends(get_session),
):
    """AI-suggested field corrections for the event's warning findings
    (typos, date formats, minor gaps). Mandatory/critical values are excluded —
    those always require manual review (PRD F2). Zero fields are modified;
    the response is a suggestion list the frontend applies after user review."""
    event = await _get_event(session, workspace_id, event_id)
    if event.status not in AUDITABLE_STATUSES:
        raise EventNotVerifiedError(
            f"Event must be VERIFIED before requesting fix suggestions (current "
            f"status: {event.status}).", "event_not_verified"
        )

    _, fields = await _load_event_data(session, workspace_id, event_id)
    findings = (await session.execute(
        select(AuditFinding).where(
            AuditFinding.event_id == event_id,
            AuditFinding.workspace_id == workspace_id,
            AuditFinding.severity.in_(["WARNING"]),
        )
    )).scalars().all()

    # Fields that AI may suggest edits for. Critical values (totals, dates,
    # venue, budget lines, event name) are excluded — manual review only (PRD F2).
    # NOTE: fields are already is_verified=True here (the audit gate requires
    # VERIFIED), so that flag must NOT filter candidates.
    critical_fields = {"budget_total_proposed", "budget_total_approved",
                       "budget_total_actual", "event_dates", "venue",
                       "budget_items", "event_name"}

    def _raw_of(row: dict) -> str | None:
        payload = _field_payload_json(row.get("field_value"))
        raw = payload.get("raw") if isinstance(payload, dict) else None
        return str(raw).strip() or None if raw is not None else None

    editable = [
        {"field_name": r["field_name"], "raw": _raw_of(r),
         "document_id": r["document_id"], "location": r.get("location"),
         "source_quote": (r.get("source_quote") or "")[:200]}
        for r in fields
        if r["field_name"] not in critical_fields and _raw_of(r)
    ]

    if not editable:
        return {"suggestions": []}

    compact_fields = [
        {"field_name": e["field_name"], "raw": (e["raw"] or "")[:200],
         "location": e["location"] or "", "source_quote": e["source_quote"]}
        for e in editable[:30]
    ]
    warning_msgs = [f.message for f in findings][:10]

    system = (
        "Anda pembantu sekretariat kelab. Cadangkan pembetulan nilai medan "
        "berdasarkan amaran audit. PENTING: jangan mereka-reka nilai baru; "
        "hanya format semula atau lengkapkan berdasarkan teks sedia ada. "
        "Balas JSON sahaja: "
        '{"suggestions": [{"field_name": string, "current": string, '
        '"suggested": string, "reason": string}]}'
    )
    user = json.dumps({
        "warnings": warning_msgs,
        "fields": compact_fields,
    }, ensure_ascii=False)

    from .llm import acquire_llm_slot, get_ilmu_client, release_llm_slot
    from .config import get_settings

    client = get_ilmu_client()
    kwargs = dict(
        model=get_settings().ilmu_model,
        temperature=0,
        max_tokens=1500,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    await acquire_llm_slot()
    try:
        try:
            resp = await client.chat.completions.create(
                response_format={"type": "json_object"}, **kwargs
            )
        except Exception:
            resp = await client.chat.completions.create(**kwargs)
        content = resp.choices[0].message.content or "{}"
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        raise AppError("Fix suggestions returned invalid JSON.", "internal_error") from exc
    finally:
        release_llm_slot()

    # Only suggest edits for fields that actually exist, never for critical ones
    known = {e["field_name"]: e for e in editable}
    suggestions = []
    for sug in data.get("suggestions", []):
        if not isinstance(sug, dict):
            continue
        name = sug.get("field_name")
        if name not in known or not sug.get("suggested") or name in critical_fields:
            continue
        e = known[name]
        suggestions.append({
            "field_name": name,
            "current": str(sug.get("current") or e["raw"]),
            "suggested": str(sug["suggested"]),
            "reason": str(sug.get("reason") or ""),
            "document_id": e["document_id"],
            "location": e["location"],
            "source_quote": e["source_quote"],
        })
    return {"suggestions": suggestions}
