"""Database models for the five PRD §4 tables (Workspace, Event, Document,
ExtractedField, AuditFinding).

Notes:
- No unique constraint on (workspace_id, file_hash): the same file may
  legitimately be uploaded to multiple events in one workspace; the cache
  lookup in router_ingest dedups LLM calls, not rows.
- Document.raw_llm_output stores the validated raw extraction JSON for the
  SHA-256 cache so hits make zero LLM calls and never copy user-edited values.
"""
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import LargeBinary, Boolean, Column, DateTime, String, Text

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid4())


class Workspace(Base):
    __tablename__ = "workspaces"
    id = Column(String(64), primary_key=True, default=new_uuid)
    workspace_code = Column(String(16), index=True, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Event(Base):
    __tablename__ = "events"
    id = Column(String(64), primary_key=True, default=new_uuid)
    workspace_id = Column(String(64), index=True, nullable=False)
    title = Column(String(255), default="")
    status = Column(String(16), default="CREATED")  # CREATED -> INGESTED -> VERIFIED -> ...
    event_date = Column(String(64), nullable=True)  # free-form date text as entered by the user
    venue = Column(String(255), nullable=True)
    description = Column(Text, nullable=True)
    is_sample = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Document(Base):
    __tablename__ = "documents"
    # NOTE: no unique constraint on (workspace_id, file_hash) — the same file may
    # legitimately be uploaded to multiple events in one workspace; the cache
    # lookup in router_ingest handles dedup of LLM calls, not row duplication.
    id = Column(String(64), primary_key=True, default=new_uuid)
    event_id = Column(String(64), index=True, nullable=False)
    workspace_id = Column(String(64), index=True, nullable=False)
    file_name = Column(String(255), default="")
    file_hash = Column(String(64), index=True, nullable=False)
    doc_type = Column(String(32), default="other")
    raw_llm_output = Column(Text, nullable=True)  # JSON string; see proposal above
    uploaded_at = Column(DateTime(timezone=True), default=utcnow)


class ExtractedField(Base):
    __tablename__ = "extracted_fields"
    id = Column(String(64), primary_key=True, default=new_uuid)
    document_id = Column(String(64), index=True, nullable=False)
    field_name = Column(String(64), nullable=False)
    field_value = Column(Text, default="null")  # JSON
    source_quote = Column(Text, default="")
    location = Column(String(255), default="")
    is_verified = Column(Boolean, default=False)


class DocumentFile(Base):
    """Original uploaded bytes for one document, so the UI can open/download
    the real file (fix-review needs the source). Same lifecycle as Document."""
    __tablename__ = "document_files"
    id = Column(String(64), primary_key=True, default=new_uuid)
    document_id = Column(String(64), index=True, nullable=False)
    workspace_id = Column(String(64), index=True, nullable=False)
    content = Column(LargeBinary, nullable=False)
    stored_at = Column(DateTime(timezone=True), default=utcnow)


class AuditFinding(Base):
    """Person 2 (audit engine) owns this table. One row per rule evaluation
    result; severity is PASSED | WARNING | CRITICAL_ERROR. Re-running the
    audit deletes and recreates the event's findings (router_audit)."""
    __tablename__ = "audit_findings"
    id = Column(String(64), primary_key=True, default=new_uuid)
    event_id = Column(String(64), index=True, nullable=False)
    workspace_id = Column(String(64), index=True, nullable=False)
    rule_code = Column(String(64), nullable=False)
    severity = Column(String(16), nullable=False)
    message = Column(Text, default="")
    conflicting_values = Column(Text, default="null")  # JSON
    evidence_snippets = Column(Text, default="null")   # JSON [{file_name, location, quoted_snippet}]
    suggested_fix = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utcnow)
