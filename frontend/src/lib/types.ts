/** Backend contract types (mirrors backend/app routers). */

export type EventStatus = 'CREATED' | 'INGESTED' | 'VERIFIED' | 'AUDITED' | 'EXPORTED'

export interface EventItem {
  id: string
  title: string
  status: EventStatus
  status_label: string
  event_date: string | null
  venue: string | null
  description: string | null
  document_count: number
  created_at: string | null
  updated_at: string | null
}

export interface DocumentItem {
  id: string
  file_name: string
  file_hash: string
  doc_type: string
  uploaded_at: string | null
  page_count: number | null
  field_count: number
  verified_count: number
  extraction_state: 'done' | 'processing'
  cached: boolean
}

export interface OverviewResponse {
  event: EventItem
  documents: DocumentItem[]
  workspace_code: string
}

export interface UploadResponse {
  event_id: string
  status: EventStatus
  documents: {
    document_id: string
    file_name: string
    cached: boolean
    fields: number
    warnings: string[]
  }[]
}

export interface FieldValue {
  raw: string | null
  normalised: unknown
}

export interface ExtractedFieldItem {
  id: string
  document_id: string
  file_name: string | null
  field_name: string
  field_value: FieldValue
  source_quote: string
  location: string
  is_verified: boolean
}

export interface FieldsResponse {
  event_id: string
  fields: ExtractedFieldItem[]
}

export type Severity = 'PASSED' | 'WARNING' | 'CRITICAL_ERROR'

export interface AuditFinding {
  rule_code: string
  severity: Severity
  message: string
  conflicting_values: Record<string, unknown> | null
  evidence_snippets: { file_name: string; location: string; quoted_snippet: string }[] | null
  suggested_fix: string
}

export interface AuditResponse {
  event_id: string
  status: EventStatus
  summary: { counts: Record<Severity, number>; verdict: string }
  findings: AuditFinding[]
}

export interface WorkspaceInfo {
  workspace_id: string
  workspace_code: string
}

export interface ApiErrorShape {
  error: { code: string; message: string }
}
