/**
 * Fullscreen document reader for AI Fix Suggestions — textbook "error
 * spotting" style: the whole document renders as a page, error lines are
 * marked in red with a strike-through on the wrong value and an attached
 * correction chip (Accept / edit / dismiss). Direct fix applies via PATCH.
 */
import { useEffect, useMemo, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Check, ExternalLink, FileText, Pencil, Quote, X } from 'lucide-react'
import * as api from '../lib/api'
import { cn } from '../lib/utils'
import { Button, Input, PrimaryCTA, Spinner } from './ui'

interface FixReaderProps {
  open: boolean
  onClose: () => void
  eventId: string
  suggestions: api.FixSuggestion[]
  onApply: (s: api.FixSuggestion) => Promise<void>
  applied: Set<string>
}

export function FixReader({ open, onClose, eventId, suggestions, onApply, applied }: FixReaderProps) {
  const [docs, setDocs] = useState<Record<string, api.DocumentContent>>({})
  const [loadingDoc, setLoadingDoc] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [edits, setEdits] = useState<Record<string, string>>({})
  const [docTabs, setDocTabs] = useState<string[]>([])
  const [activeDoc, setActiveDoc] = useState<string | null>(null)

  const workspaceId = useWorkspaceId()

  // doc ids implicated by suggestions
  const implicated = useMemo(() => {
    const ids: string[] = []
    for (const s of suggestions) {
      if (s.document_id && !ids.includes(s.document_id)) ids.push(s.document_id)
    }
    return ids
  }, [suggestions])

  // load every implicated document once when the reader opens
  useEffect(() => {
    if (!open || implicated.length === 0) return
    let cancelled = false
    ;(async () => {
      for (const docId of implicated) {
        if (docs[docId]) continue
        setLoadingDoc(docId)
        try {
          const content = await api.getDocumentContent(workspaceId, eventId, docId)
          if (!cancelled) {
            setDocs((d) => ({ ...d, [docId]: content }))
            setDocTabs((t) => (t.includes(docId) ? t : [...t, docId]))
            setActiveDoc((a) => a ?? docId)
          }
        } catch (e) {
          if (!cancelled) setError(e instanceof Error ? e.message : 'Could not open document.')
        } finally {
          if (!cancelled) setLoadingDoc(null)
        }
      }
    })()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, implicated.join(',')])

  function suggestionsFor(docId: string): api.FixSuggestion[] {
    return suggestions.filter((s) => s.document_id === docId)
  }

  const [noFileWarn, setNoFileWarn] = useState<string | null>(null)

  /** Open the original uploaded file (.docx/.pdf) in a new tab. */
  async function openOriginal(docId: string, fileName: string) {
    setNoFileWarn(null)
    const ok = await api.openDocumentFile(workspaceId, eventId, docId)
    if (!ok) {
      setNoFileWarn(
        `"${fileName}" was uploaded before file storage existed — re-upload it once to open the original here.`,
      )
    }
  }

  const content = activeDoc ? docs[activeDoc] : null

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="fixed inset-0 z-50 flex items-center justify-center p-2 sm:p-4"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.15 }}
        >
          <div
            className="absolute inset-0 bg-stone-950/50 backdrop-blur-[2px]"
            onClick={onClose}
            aria-hidden
          />
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label="Review fixes in document"
            className="relative z-10 flex h-full max-h-full w-full max-w-4xl flex-col overflow-hidden rounded-xl border border-stone-200 bg-white shadow-xl"
            initial={{ scale: 0.97, y: 10, opacity: 0 }}
            animate={{ scale: 1, y: 0, opacity: 1 }}
            exit={{ scale: 0.97, y: 10, opacity: 0 }}
            transition={{ duration: 0.18, ease: 'easeOut' }}
          >
            {/* Reader header */}
            <div className="flex shrink-0 items-center justify-between gap-3 border-b border-stone-200 px-4 py-3">
              <div className="flex min-w-0 items-center gap-2">
                <FileText className="h-4 w-4 shrink-0 text-stone-400" />
                <p className="truncate text-sm font-semibold text-stone-800">
                  Review suggestions — {suggestions.length} finding
                  {suggestions.length === 1 ? '' : 's'}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                {content && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void openOriginal(content.document_id, content.file_name)}
                  >
                    <ExternalLink className="h-3.5 w-3.5" /> Open original
                  </Button>
                )}
                <Button variant="ghost" size="icon" onClick={onClose} aria-label="Close reader">
                  <X className="h-4 w-4" />
                </Button>
              </div>
            </div>

            {/* Document tabs */}
            {docTabs.length > 1 && (
              <div className="flex shrink-0 gap-1 border-b border-stone-100 bg-stone-50/70 px-3 py-1.5">
                {docTabs.map((id) => (
                  <button
                    key={id}
                    onClick={() => setActiveDoc(id)}
                    className={cn(
                      'relative rounded-md px-3 py-1.5 text-xs font-medium transition-colors',
                      activeDoc === id ? 'bg-stone-900 text-white' : 'text-stone-500 hover:bg-stone-100',
                    )}
                  >
                    {docs[id]?.file_name ?? '…'}
                  </button>
                ))}
              </div>
            )}

            {/* Reader body — the document as a "page" */}
            <div className="nice-scroll min-h-0 flex-1 overflow-y-auto bg-stone-100 px-3 py-4 sm:px-6">
              {noFileWarn && (
                <p className="px-4 py-2 text-center text-xs text-amber-600">{noFileWarn}</p>
              )}
              {loadingDoc && (
                <div className="flex items-center justify-center gap-2 py-16 text-sm text-stone-500">
                  <Spinner /> Opening document…
                </div>
              )}
              {error && <p className="py-4 text-center text-xs text-red-600">{error}</p>}
              {content && (
                <div className="mx-auto max-w-3xl rounded-lg border border-stone-200 bg-white px-6 py-8 shadow-sm sm:px-10">
                  <p className="mb-4 truncate text-center text-xs font-medium uppercase tracking-wider text-stone-400">
                    {content.file_name}
                  </p>
                  {content.content_chunks.length === 0 ? (
                    <p className="py-8 text-center text-sm text-stone-400">
                      No stored text for this document (uploaded before this feature). Re-upload the
                      file to view it here.
                    </p>
                  ) : (
                    content.content_chunks.map((c) => (
                      <ErrorLine
                        key={c.id}
                        chunk={c}
                        suggestions={suggestionsFor(content.document_id)}
                        edits={edits}
                        setEdits={setEdits}
                        onApply={onApply}
                        applied={applied}
                      />
                    ))
                  )}
                </div>
              )}
              {!loadingDoc && !content && implicated.length === 0 && (
                <p className="py-16 text-center text-sm text-stone-400">
                  No documents are linked to the current suggestions.
                </p>
              )}
            </div>

            {/* Reader footer */}
            <div className="flex shrink-0 items-center justify-between gap-3 border-t border-stone-200 bg-white px-4 py-3">
              <p className="hidden text-xs text-stone-400 sm:block">
                Corrections apply to your verified data — re-run the audit after saving.
              </p>
              <PrimaryCTA onClick={onClose}>Done</PrimaryCTA>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

// ---------- one document line, annotated if a suggestion lives here ----------

function ErrorLine({
  chunk,
  suggestions,
  edits,
  setEdits,
  onApply,
  applied,
}: {
  chunk: api.DocContentChunk
  suggestions: api.FixSuggestion[]
  edits: Record<string, string>
  setEdits: React.Dispatch<React.SetStateAction<Record<string, string>>>
  onApply: (s: api.FixSuggestion) => Promise<void>
  applied: Set<string>
}) {
  const here = suggestions.filter((s) => _matches(s, chunk))
  if (here.length === 0) {
    const isHeading = chunk.kind === 'heading'
    return (
      <p
        className={cn(
          'py-1 text-[13px] leading-relaxed text-stone-700',
          isHeading && 'pt-3 font-semibold uppercase tracking-wide text-stone-800',
        )}
      >
        {chunk.text}
      </p>
    )
  }

  // Render each matching suggestion's annotation inline (textbook style)
  return (
    <div className="relative my-2">
      <p className="text-[13px] leading-relaxed text-stone-700">
        {here.map((s, i) => {
          const cur = (s.current ?? '').trim()
          const parts = cur && chunk.text.includes(cur) ? chunk.text.split(cur) : [chunk.text]
          return (
            <span key={i}>
              {parts.map((part, pi, arr) => (
                <span key={pi}>
                  {pi > 0 && (
                    <span className="relative">
                      <span className="rounded-sm bg-red-100 px-0.5 text-red-700 line-through decoration-red-400/80">
                        {cur}
                      </span>
                    </span>
                  )}
                  {pi < arr.length - 1 ? part : part}
                </span>
              ))}
            </span>
          )
        })}
      </p>
      {here.map((s) => {
        const key = `${s.field_name}:${s.suggested}`
        const isApplied = applied.has(key)
        const editKey = `${s.field_name}:${s.current}`
        const edited = edits[editKey] ?? s.suggested
        return (
          <div
            key={key}
            className="mt-1.5 rounded-lg border border-red-200 bg-red-50/60 px-3 py-2"
          >
            <div className="flex flex-wrap items-center gap-2">
              <code className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-stone-500">
                {s.field_name}
              </code>
              <span className="text-[11px] text-stone-500">{s.reason}</span>
            </div>
            <div className="mt-1.5 flex flex-col gap-2 sm:flex-row sm:items-center">
              <span className="flex items-center gap-1.5 text-xs text-red-600 line-through">
                <Quote className="h-3 w-3" /> {s.current}
              </span>
              <span className="hidden text-stone-300 sm:block">→</span>
              <span className="flex flex-1 items-center gap-2">
                {isApplied ? (
                  <span className="inline-flex items-center gap-1.5 rounded-md bg-emerald-50 px-2 py-1.5 text-xs font-medium text-emerald-700 ring-1 ring-inset ring-emerald-200">
                    <Check className="h-3.5 w-3.5" /> {edited}
                  </span>
                ) : (
                  <>
                    <Input
                      value={edited}
                      onChange={(e) => setEdits((m) => ({ ...m, [editKey]: e.target.value }))}
                      className="h-8 flex-1 text-xs"
                      aria-label={`Correction for ${s.field_name}`}
                    />
                    <Button size="sm" onClick={() => void onApply({ ...s, suggested: edited })}>
                      <Pencil className="h-3 w-3" /> Fix
                    </Button>
                  </>
                )}
              </span>
            </div>
          </div>
        )
      })}
    </div>
  )
}

function _matches(s: api.FixSuggestion, chunk: api.DocContentChunk): boolean {
  if (s.location && chunk.location && s.location.includes(chunk.location)) return true
  const cur = (s.current ?? '').trim()
  if (cur.length > 3 && chunk.text.includes(cur)) return true
  if (s.source_quote && chunk.text.includes(s.source_quote.slice(0, 40))) return true
  return false
}

// small helper hook to grab workspace id without circular imports
import { useWorkspace } from '../context/WorkspaceContext'
function useWorkspaceId(): string {
  return useWorkspace().workspaceId
}
