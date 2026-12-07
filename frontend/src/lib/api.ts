import type {
  AuditResponse,
  EventItem,
  ExtractedFieldItem,
  FieldsResponse,
  OverviewResponse,
  UploadResponse,
  WorkspaceInfo,
} from './types'

const BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

export class ApiError extends Error {
  code: string
  status: number
  constructor(message: string, code: string, status: number) {
    super(message)
    this.code = code
    this.status = status
  }
}

function headers(workspaceId: string): HeadersInit {
  return { 'X-Workspace-ID': workspaceId }
}

async function unwrap<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    let code = 'network_error'
    let message = `Request failed (${resp.status})`
    try {
      const body = (await resp.json()) as { error?: { code: string; message: string } }
      if (body?.error) {
        code = body.error.code
        message = body.error.message
      }
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(message, code, resp.status)
  }
  return (await resp.json()) as T
}

async function unwrapBlob(resp: Response, filename: string): Promise<void> {
  if (!resp.ok) {
    let message = `Export failed (${resp.status})`
    try {
      const body = (await resp.json()) as { error?: { message: string } }
      if (body?.error) message = body.error.message
    } catch {
      /* binary or non-JSON */
    }
    throw new ApiError(message, 'export_failed', resp.status)
  }
  const blob = await resp.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

// ---------- workspace ----------

export async function initWorkspace(workspaceId: string): Promise<WorkspaceInfo> {
  const resp = await fetch(`${BASE}/api/workspaces/init`, {
    method: 'POST',
    headers: { ...headers(workspaceId), 'Content-Type': 'application/json' },
  })
  return unwrap(resp)
}

export async function getWorkspace(workspaceId: string): Promise<WorkspaceInfo> {
  return unwrap(await fetch(`${BASE}/api/workspaces/me`, { headers: headers(workspaceId) }))
}

export async function resolveWorkspace(code: string): Promise<WorkspaceInfo> {
  const resp = await fetch(`${BASE}/api/workspaces/resolve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code }),
  })
  return unwrap(resp)
}

// ---------- events ----------

export async function listEvents(workspaceId: string): Promise<{ events: EventItem[] }> {
  return unwrap(await fetch(`${BASE}/api/events`, { headers: headers(workspaceId) }))
}

export async function createEvent(
  workspaceId: string,
  data: { title: string; event_date?: string; venue?: string; description?: string },
): Promise<EventItem> {
  return unwrap(
    await fetch(`${BASE}/api/events`, {
      method: 'POST',
      headers: { ...headers(workspaceId), 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  )
}

export async function updateEvent(
  workspaceId: string,
  eventId: string,
  data: { title?: string; event_date?: string; venue?: string; description?: string },
): Promise<EventItem> {
  return unwrap(
    await fetch(`${BASE}/api/events/${eventId}`, {
      method: 'PATCH',
      headers: { ...headers(workspaceId), 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  )
}

export async function deleteEvent(workspaceId: string, eventId: string): Promise<void> {
  await unwrap(await fetch(`${BASE}/api/events/${eventId}`, {
    method: 'DELETE',
    headers: headers(workspaceId),
  }))
}

export async function getEventOverview(workspaceId: string, eventId: string): Promise<OverviewResponse> {
  return unwrap(
    await fetch(`${BASE}/api/events/${eventId}/overview`, { headers: headers(workspaceId) }),
  )
}

// ---------- documents ----------

export async function listDocuments(
  workspaceId: string,
  eventId: string,
): Promise<{ documents: import('./types').DocumentItem[] }> {
  return unwrap(
    await fetch(`${BASE}/api/events/${eventId}/documents`, { headers: headers(workspaceId) }),
  )
}

export async function deleteDocument(
  workspaceId: string,
  eventId: string,
  documentId: string,
): Promise<void> {
  await unwrap(
    await fetch(`${BASE}/api/events/${eventId}/documents/${documentId}`, {
      method: 'DELETE',
      headers: headers(workspaceId),
    }),
  )
}

export async function uploadDocuments(
  workspaceId: string,
  eventId: string,
  files: File[],
  onProgress?: (fraction: number) => void,
): Promise<UploadResponse> {
  return new Promise((resolve, reject) => {
    const form = new FormData()
    files.forEach((f) => form.append('files', f, f.name))
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${BASE}/api/events/${eventId}/documents`)
    xhr.setRequestHeader('X-Workspace-ID', workspaceId)
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total)
    }
    xhr.onload = () => {
      try {
        const body = JSON.parse(xhr.responseText)
        if (xhr.status >= 200 && xhr.status < 300) resolve(body as UploadResponse)
        else
          reject(
            new ApiError(
              body?.error?.message ?? `Upload failed (${xhr.status})`,
              body?.error?.code ?? 'upload_failed',
              xhr.status,
            ),
          )
      } catch {
        reject(new ApiError(`Upload failed (${xhr.status})`, 'upload_failed', xhr.status))
      }
    }
    xhr.onerror = () => reject(new ApiError('Network error during upload.', 'network_error', 0))
    xhr.send(form)
  })
}

// ---------- fields / verification ----------

export async function getFields(workspaceId: string, eventId: string): Promise<FieldsResponse> {
  return unwrap(
    await fetch(`${BASE}/api/events/${eventId}/fields`, { headers: headers(workspaceId) }),
  )
}

export async function patchField(
  workspaceId: string,
  fieldId: string,
  value: string,
): Promise<ExtractedFieldItem> {
  return unwrap(
    await fetch(`${BASE}/api/fields/${fieldId}`, {
      method: 'PATCH',
      headers: { ...headers(workspaceId), 'Content-Type': 'application/json' },
      body: JSON.stringify({ field_value: value }),
    }),
  )
}

export async function verifyEvent(
  workspaceId: string,
  eventId: string,
): Promise<{ event_id: string; status: string; fields: number }> {
  return unwrap(
    await fetch(`${BASE}/api/events/${eventId}/verify`, {
      method: 'POST',
      headers: headers(workspaceId),
    }),
  )
}

// ---------- audit ----------

export async function runAudit(workspaceId: string, eventId: string): Promise<AuditResponse> {
  return unwrap(
    await fetch(`${BASE}/api/events/${eventId}/audit`, {
      method: 'POST',
      headers: headers(workspaceId),
    }),
  )
}

export async function getAudit(workspaceId: string, eventId: string): Promise<AuditResponse> {
  return unwrap(
    await fetch(`${BASE}/api/events/${eventId}/audit`, { headers: headers(workspaceId) }),
  )
}

export async function exportAudit(
  workspaceId: string,
  eventId: string,
  format: 'docx' | 'pdf',
): Promise<void> {
  const resp = await fetch(
    `${BASE}/api/events/${eventId}/audit/export?format=${format}`,
    { headers: headers(workspaceId) },
  )
  await unwrapBlob(resp, `audit_report.${format}`)
}

// ---------- generation ----------

export async function generateMinit(
  workspaceId: string,
  eventId: string,
  data: {
    raw_notes: string
    meeting_title?: string
    meeting_date?: string
    meeting_time?: string
    meeting_venue?: string
    chairperson?: string
  },
): Promise<void> {
  const resp = await fetch(`${BASE}/api/events/${eventId}/generate-minit`, {
    method: 'POST',
    headers: { ...headers(workspaceId), 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  await unwrapBlob(resp, 'minit_mesyuarat.docx')
}

export async function generatePaperwork(
  workspaceId: string,
  eventId: string,
): Promise<void> {
  const resp = await fetch(`${BASE}/api/events/${eventId}/generate-paperwork`, {
    method: 'POST',
    headers: headers(workspaceId),
  })
  await unwrapBlob(resp, 'kertas_kerja.docx')
}

export interface FixSuggestion {
  field_name: string
  current: string
  suggested: string
  reason: string
  document_id?: string
  location?: string | null
  source_quote?: string | null
}

export async function fetchFixSuggestions(
  workspaceId: string,
  eventId: string,
): Promise<{ suggestions: FixSuggestion[] }> {
  return unwrap(
    await fetch(`${BASE}/api/events/${eventId}/fix-suggestions`, {
      method: 'POST',
      headers: headers(workspaceId),
    }),
  )
}

export interface DocContentChunk {
  id: string
  location: string
  kind: string
  text: string
}

export interface DocumentContent {
  document_id: string
  file_name: string
  doc_type: string
  content_chunks: DocContentChunk[]
  fields: ExtractedFieldItem[]
}

export async function getDocumentContent(
  workspaceId: string,
  eventId: string,
  documentId: string,
): Promise<DocumentContent> {
  return unwrap(
    await fetch(`${BASE}/api/events/${eventId}/documents/${documentId}/content`, {
      headers: headers(workspaceId),
    }),
  )
}

/** Fetch the original file (auth header required) and open it in a new tab
 *  via a blob URL. Returns false when the file isn't stored. */
export async function openDocumentFile(
  workspaceId: string,
  eventId: string,
  documentId: string,
): Promise<boolean> {
  const resp = await fetch(
    `${BASE}/api/events/${eventId}/documents/${documentId}/file`,
    { headers: headers(workspaceId) },
  )
  if (!resp.ok) return false
  const blob = await resp.blob()
  const url = URL.createObjectURL(blob)
  window.open(url, '_blank', 'noopener')
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
  return true
}

export interface FixTarget {
  rule_code: string
  severity: 'CRITICAL_ERROR' | 'WARNING'
  message: string
  suggested_fix: string
  document_id: string
  file_name: string
  evidence: { file_name: string; location: string; quoted_snippet: string }[]
  location: string | null
  wrong_value: string | null
  suggested_value: string | null
}

export async function fetchFixTargets(
  workspaceId: string,
  eventId: string,
): Promise<{ targets: FixTarget[] }> {
  return unwrap(
    await fetch(`${BASE}/api/events/${eventId}/fix-targets`, {
      headers: headers(workspaceId),
    }),
  )
}

export async function generateMulti(
  workspaceId: string,
  eventId: string,
  rawNotes?: string,
): Promise<void> {
  const resp = await fetch(`${BASE}/api/events/${eventId}/generate-multi`, {
    method: 'POST',
    headers: { ...headers(workspaceId), 'Content-Type': 'application/json' },
    body: JSON.stringify({ raw_notes: rawNotes || null }),
  })
  await unwrapBlob(resp, 'dokumen_jana.docx')
}
