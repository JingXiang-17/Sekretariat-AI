import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AnimatePresence, motion } from 'motion/react'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  Clock,
  FileWarning,
  FileText,
  RefreshCw,
  Trash2,
  UploadCloud,
} from 'lucide-react'
import * as api from '../lib/api'
import { useWorkspace } from '../context/WorkspaceContext'
import { StatusBadge, WorkflowStepper } from '../components/AppLayout'
import { Badge, Button, Card, EmptyState, Spinner } from '../components/ui'
import { Dialog, Tooltip } from '../components/overlays'
import { docTypeLabel, formatBytes, formatDateTime } from '../lib/utils'
import type { DocumentItem, EventItem } from '../lib/types'

// accepted upload types handled by input accept attribute
const MAX_BYTES = 10 * 1024 * 1024

interface Rejection {
  file_name: string
  reason: string
}

export default function DocumentsPage() {
  const { eventId } = useParams<{ eventId: string }>()
  const { workspaceId, ready } = useWorkspace()
  const navigate = useNavigate()

  const [event, setEvent] = useState<EventItem | null>(null)
  const [docs, setDocs] = useState<DocumentItem[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [progress, setProgress] = useState(0)
  const [rejections, setRejections] = useState<Rejection[]>([])
  const [deleteTarget, setDeleteTarget] = useState<DocumentItem | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const pollRef = useRef<number | null>(null)

  const refresh = useCallback(async () => {
    if (!eventId) return
    try {
      const overview = await api.getEventOverview(workspaceId, eventId)
      setEvent(overview.event)
      setDocs(overview.documents)
      setLoadError(null)
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : 'Failed to load event.')
    }
  }, [workspaceId, eventId])

  useEffect(() => {
    if (ready) void refresh()
  }, [ready, refresh])

  // Poll while any document is mid-extraction (status stays live)
  useEffect(() => {
    if (!docs || docs.every((d) => d.extraction_state === 'done')) {
      if (pollRef.current) {
        window.clearInterval(pollRef.current)
        pollRef.current = null
      }
      return
    }
    if (pollRef.current) return
    pollRef.current = window.setInterval(() => void refresh(), 2500)
    return () => {
      if (pollRef.current) {
        window.clearInterval(pollRef.current)
        pollRef.current = null
      }
    }
  }, [docs, refresh])

  function validateFiles(files: File[]): { ok: File[]; rejected: Rejection[] } {
    const ok: File[] = []
    const rejected: Rejection[] = []
    for (const f of files) {
      const name = f.name.toLowerCase()
      if (!name.endsWith('.docx') && !name.endsWith('.pdf')) {
        rejected.push({
          file_name: f.name,
          reason: 'Only .docx and text-based .pdf files are supported.',
        })
      } else if (f.size > MAX_BYTES) {
        rejected.push({ file_name: f.name, reason: `File is larger than 10 MB (${formatBytes(f.size)}).` })
      } else if (f.size === 0) {
        rejected.push({ file_name: f.name, reason: 'File is empty.' })
      } else {
        ok.push(f)
      }
    }
    return { ok, rejected }
  }

  async function handleFiles(files: File[]) {
    if (!eventId || files.length === 0) return
    const { ok, rejected } = validateFiles(files)
    if (rejected.length) setRejections(rejected)
    if (ok.length === 0) return
    if (ok.length > 5) {
      setRejections((r) => [...r, { file_name: 'Multiple files', reason: 'Maximum 5 files per upload request — splitting large batches.' }])
    }
    setUploading(true)
    setProgress(0)
    try {
      const batches: File[][] = []
      for (let i = 0; i < ok.length; i += 5) batches.push(ok.slice(i, i + 5))
      for (const batch of batches) {
        await api.uploadDocuments(workspaceId, eventId, batch, setProgress)
      }
      await refresh()
    } catch (e) {
      setRejections((r) => [
        ...r,
        {
          file_name: 'Upload failed',
          reason: e instanceof Error ? e.message : 'The upload could not be completed.',
        },
      ])
    } finally {
      setUploading(false)
    }
  }

  async function confirmDelete() {
    if (!eventId || !deleteTarget) return
    try {
      await api.deleteDocument(workspaceId, eventId, deleteTarget.id)
      setDeleteTarget(null)
      await refresh()
    } catch (e) {
      setRejections((r) => [...r, { file_name: deleteTarget.file_name, reason: e instanceof Error ? e.message : 'Delete failed.' }])
      setDeleteTarget(null)
    }
  }

  if (loadError && !event) {
    return (
      <div className="mx-auto max-w-6xl px-6 py-16">
        <EmptyState
          icon={<FileWarning className="h-10 w-10" />}
          title="Event not found"
          description={loadError}
          action={<Button onClick={() => navigate('/events')}>Back to Events</Button>}
        />
      </div>
    )
  }

  const allDone = (docs ?? []).every((d) => d.extraction_state === 'done')
  const anyUsable = (docs ?? []).some((d) => d.extraction_state === 'done' && d.field_count > 0)
  const continueEnabled = !uploading && allDone && anyUsable

  return (
    <div className="mx-auto max-w-6xl px-6 py-8">
      {/* Breadcrumb */}
      <nav className="flex items-center gap-1.5 text-xs text-stone-400" aria-label="Breadcrumb">
        <Link to="/events" className="hover:text-stone-600">Events</Link>
        <ChevronRight className="h-3 w-3" />
        <span className="text-stone-600">{event?.title ?? '…'}</span>
      </nav>

      {/* Header */}
      <div className="mt-2 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight text-stone-900">Documents</h1>
            {event && <StatusBadge status={event.status} label={event.status_label} />}
          </div>
          <p className="mt-1 max-w-xl text-sm text-stone-500">
            Upload Kertas Kerja, Minit Mesyuarat, or budget documents. Fields are extracted
            with the ILMU model and every value keeps its source quote.
          </p>
        </div>
        {event && <WorkflowStepper eventId={event.id} status={event.status} />}
      </div>

      {/* Upload zone */}
      <div
        role="button"
        tabIndex={0}
        aria-label="Upload documents"
        className={`mt-6 flex flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors ${
          dragging
            ? 'border-amber-400 bg-amber-50'
            : 'border-stone-300 bg-white hover:border-stone-400 hover:bg-stone-50/60'
        } ${uploading ? 'pointer-events-none opacity-60' : 'cursor-pointer'}`}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') inputRef.current?.click()
        }}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragging(false)
          void handleFiles(Array.from(e.dataTransfer.files))
        }}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".docx,.pdf"
          multiple
          hidden
          onChange={(e) => {
            void handleFiles(Array.from(e.target.files ?? []))
            e.target.value = ''
          }}
        />
        {uploading ? (
          <>
            <div className="h-10 w-10 rounded-full border-2 border-amber-400 border-t-transparent animate-spin" />
            <p className="text-sm font-medium text-stone-700">Extracting…</p>
            <div className="mt-1 h-1.5 w-56 overflow-hidden rounded-full bg-stone-200">
              <motion.div
                className="h-full bg-amber-500"
                animate={{ width: `${Math.round(progress * 100)}%` }}
                transition={{ duration: 0.2 }}
              />
            </div>
          </>
        ) : (
          <>
            <UploadCloud className={`h-9 w-9 ${dragging ? 'text-amber-500' : 'text-stone-400'}`} />
            <p className="text-sm font-medium text-stone-700">
              Drag &amp; drop documents, or <span className="text-amber-600 underline decoration-amber-300 underline-offset-2">browse files</span>
            </p>
            <p className="text-xs text-stone-400">
              .docx or text-based .pdf · up to 10 MB each · up to 5 per batch
            </p>
          </>
        )}
      </div>

      {/* Rejections */}
      <AnimatePresence>
        {rejections.length > 0 && (
          <motion.div
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            className="mt-4 space-y-2"
          >
            {rejections.map((r, i) => (
              <div
                key={i}
                className="flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700"
              >
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                <div>
                  <p className="font-medium">{r.file_name}</p>
                  <p className="text-xs text-red-600/90">{r.reason}</p>
                </div>
                <button
                  className="ml-auto text-red-400 hover:text-red-600"
                  onClick={() => setRejections((rs) => rs.filter((_, j) => j !== i))}
                  aria-label="Dismiss"
                >
                  ✕
                </button>
              </div>
            ))}
          </motion.div>
        )}
      </AnimatePresence>

      {/* Files table */}
      <Card className="mt-6 overflow-hidden">
        {docs === null ? (
          <div className="flex items-center justify-center gap-2 py-14 text-sm text-stone-500">
            <Spinner /> Loading documents…
          </div>
        ) : docs.length === 0 ? (
          <EmptyState
            icon={<FileText className="h-10 w-10" />}
            title="No documents uploaded yet"
            description="Upload a Kertas Kerja, Minit Mesyuarat, or budget tracker to begin. Identical re-uploads are served instantly from the extraction cache."
          />
        ) : (
          <>
            {/* Mobile: stacked cards */}
            <div className="divide-y divide-stone-100 lg:hidden">
              {docs.map((d) => {
                const processing = d.extraction_state !== 'done'
                return (
                  <div key={d.id} className="px-4 py-3.5">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex min-w-0 items-center gap-2.5">
                        <FileText className="h-4 w-4 shrink-0 text-stone-400" />
                        <div className="min-w-0">
                          <p className="break-all font-medium text-stone-800">{d.file_name}</p>
                          <p className="text-xs text-stone-400">{formatDateTime(d.uploaded_at)}</p>
                        </div>
                      </div>
                      <Badge tone={d.doc_type === 'other' ? 'neutral' : 'blue'}>{docTypeLabel(d.doc_type)}</Badge>
                    </div>
                    <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
                      {processing ? (
                        <span className="inline-flex items-center gap-1.5 font-medium text-amber-600">
                          <RefreshCw className="h-3.5 w-3.5 animate-spin" /> Extracting…
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1.5 font-medium text-emerald-600">
                          <CheckCircle2 className="h-3.5 w-3.5" /> Done
                          {d.cached && <span className="text-amber-500">· Reused from cache</span>}
                        </span>
                      )}
                      <span className="text-stone-500 tabular-nums">
                        {d.field_count > 0 ? `${d.field_count} fields` : 'No fields yet'}
                      </span>
                    </div>
                    <div className="mt-3 flex items-center justify-end gap-1">
                      <Button variant="ghost" size="icon" className="min-h-[44px] min-w-[44px] text-stone-400" disabled aria-label="View original">
                        <Clock className="h-4 w-4" />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        className="min-h-[44px] min-w-[44px] text-red-500 hover:bg-red-50"
                        onClick={() => setDeleteTarget(d)}
                        aria-label={`Delete ${d.file_name}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </div>
                  </div>
                )
              })}
            </div>

            {/* Desktop: table (unchanged) */}
            <div className="hidden overflow-x-auto nice-scroll lg:block">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-stone-200 bg-stone-50/60 text-left text-xs text-stone-500">
                    <th className="px-4 py-3 font-medium">File</th>
                    <th className="px-4 py-3 font-medium">Detected Type</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3 font-medium">Fields</th>
                    <th className="px-4 py-3 font-medium text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {docs.map((d) => {
                    const processing = d.extraction_state !== 'done'
                    return (
                      <tr key={d.id} className="border-b border-stone-100 last:border-0 hover:bg-stone-50/50">
                        <td className="px-4 py-3.5">
                          <div className="flex items-center gap-2.5">
                            <FileText className="h-4 w-4 shrink-0 text-stone-400" />
                            <div className="min-w-0">
                              <p className="truncate font-medium text-stone-800" title={d.file_name}>
                                {d.file_name}
                              </p>
                              <p className="text-xs text-stone-400">{formatDateTime(d.uploaded_at)}</p>
                            </div>
                          </div>
                        </td>
                        <td className="px-4 py-3.5">
                          <Badge tone={d.doc_type === 'other' ? 'neutral' : 'blue'}>{docTypeLabel(d.doc_type)}</Badge>
                        </td>
                        <td className="px-4 py-3.5">
                          {processing ? (
                            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-amber-600">
                              <RefreshCw className="h-3.5 w-3.5 animate-spin" /> Extracting…
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-600">
                              <CheckCircle2 className="h-3.5 w-3.5" /> Done
                              {d.cached && <span className="text-amber-500">· Reused from cache · instant</span>}
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-3.5 text-stone-500">
                          {d.field_count > 0 ? (
                            <span className="tabular-nums">
                              {d.field_count}
                              <span className="text-stone-400"> fields</span>
                            </span>
                          ) : (
                            <span className="text-xs text-stone-400">—</span>
                          )}
                        </td>
                        <td className="px-4 py-3.5 text-right">
                          <div className="flex items-center justify-end gap-1">
                            <Tooltip label="Not stored — re-upload from your device to view the original" side="top">
                              <Button variant="ghost" size="icon" disabled aria-label="View">
                                <Clock className="h-4 w-4" />
                              </Button>
                            </Tooltip>
                            <Button
                              variant="ghost"
                              size="icon"
                              className="text-red-500 hover:bg-red-50"
                              onClick={() => setDeleteTarget(d)}
                              aria-label={`Delete ${d.file_name}`}
                            >
                              <Trash2 className="h-4 w-4" />
                            </Button>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Card>

      {/* Continue */}
      <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between sm:gap-4">
        <p className="text-xs text-stone-400">
          {uploading
            ? 'Extraction is running — Continue unlocks when every file finishes.'
            : !anyUsable
              ? 'Upload at least one document with extracted fields to continue.'
              : 'All documents processed. Review the extracted fields next.'}
        </p>
        <Button
          variant="gold"
          size="lg"
          className="min-h-[44px] shrink-0"
          disabled={!continueEnabled}
          onClick={() => eventId && navigate(`/events/${eventId}/verify`)}
        >
          Continue to Verify <ArrowRight className="h-4 w-4" />
        </Button>
      </div>

      <Dialog
        open={deleteTarget !== null}
        onClose={() => setDeleteTarget(null)}
        title="Remove this document?"
        description={
          deleteTarget
            ? `"${deleteTarget.file_name}" and its ${deleteTarget.field_count} extracted field(s) will be removed from this event. The file itself stays on your device.`
            : ''
        }
        footer={
          <>
            <Button variant="outline" onClick={() => setDeleteTarget(null)}>Cancel</Button>
            <Button variant="danger" onClick={() => void confirmDelete()}>Remove document</Button>
          </>
        }
      />
    </div>
  )
}
