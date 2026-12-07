/**
 * Fullscreen "review in document" reader. Opens the ORIGINAL uploaded file
 * in a new tab, and renders the extracted text with every flagged error
 * highlighted in place + a one-click fix chip (deterministic suggested
 * value, editable before applying). Fixes apply via PATCH; no user
 * guesswork required.
 */
import { useEffect, useMemo, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { AlertOctagon, AlertTriangle, Check, ExternalLink, FileText, Pencil, X } from 'lucide-react'
import * as api from '../lib/api'
import { useWorkspace } from '../context/WorkspaceContext'
import { cn } from '../lib/utils'
import { Button, Input, PrimaryCTA, Spinner } from './ui'

interface FixReaderProps {
  open: boolean
  onClose: () => void
  eventId: string
  targets: api.FixTarget[]
  onApply: (t: api.FixTarget, value: string) => Promise<void>
  applied: Set<string>
}

export function FixReader({ open, onClose, eventId, targets, onApply, applied }: FixReaderProps) {
  const { workspaceId } = useWorkspace()
  const [docs, setDocs] = useState<Record<string, api.DocumentContent>>({})
  const [loading, setLoading] = useState(false)
  const [noFileWarn, setNoFileWarn] = useState<string | null>(null)
  const [edits, setEdits] = useState<Record<string, string>>({})
  const [activeDoc, setActiveDoc] = useState<string | null>(null)

  const implicatedKey = useMemo(
    () => [...new Set(targets.map((t) => t.document_id))].join(','),
    [targets],
  )
  const implicated = useMemo(
    () => (implicatedKey ? implicatedKey.split(',') : []),
    [implicatedKey],
  )

  // load implicated documents + auto-open the first ORIGINAL file in a new tab
  useEffect(() => {
    if (!open || implicated.length === 0) return
    let cancelled = false
    ;(async () => {
      setLoading(true)
      for (const docId of implicated) {
        try {
          const content = await api.getDocumentContent(workspaceId, eventId, docId)
          if (cancelled) return
          setDocs((d) => ({ ...d, [docId]: content }))
          setActiveDoc((a) => a ?? docId)
        } catch {
          /* individual doc failures are non-fatal */
        }
      }
      if (!cancelled) setLoading(false)
      const first = implicated[0]
      const ok = await api.openDocumentFile(workspaceId, eventId, first)
      if (!ok && !cancelled) {
        const name = targets.find((t) => t.document_id === first)?.file_name ?? 'document'
        setNoFileWarn(
          `"${name}" was uploaded before file storage existed — re-upload it once to open the original.`,
        )
      }
    })()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, implicatedKey])

  /** Open the original uploaded file (.docx/.pdf) in a new tab. */
  async function openOriginal(docId: string, fileName: string) {
    setNoFileWarn(null)
    const ok = await api.openDocumentFile(workspaceId, eventId, docId)
    if (!ok) {
      setNoFileWarn(
        `"${fileName}" was uploaded before file storage existed — re-upload it once to open the original.`,
      )
    }
  }

  function targetsFor(docId: string): api.FixTarget[] {
    return targets.filter((t) => t.document_id === docId)
  }

  const content = activeDoc ? docs[activeDoc] : null
  const docIds = Object.keys(docs)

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
            aria-label="Review findings in document"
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
                  Review in document — {targets.length} finding{targets.length === 1 ? '' : 's'}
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
            {docIds.length > 1 && (
              <div className="flex shrink-0 gap-1 overflow-x-auto border-b border-stone-100 bg-stone-50/70 px-3 py-1.5">
                {docIds.map((id) => (
                  <button
                    key={id}
                    onClick={() => setActiveDoc(id)}
                    className={cn(
                      'whitespace-nowrap rounded-md px-3 py-1.5 text-xs font-medium transition-colors',
                      activeDoc === id ? 'bg-stone-900 text-white' : 'text-stone-500 hover:bg-stone-100',
                    )}
                  >
                    {docs[id]?.file_name ?? '…'}
                  </button>
                ))}
              </div>
            )}

            {/* Reader body */}
            <div className="nice-scroll min-h-0 flex-1 overflow-y-auto bg-stone-100 px-3 py-4 sm:px-6">
              {noFileWarn && (
                <p className="px-4 py-2 text-center text-xs text-amber-600">{noFileWarn}</p>
              )}
              {loading && (
                <div className="flex items-center justify-center gap-2 py-16 text-sm text-stone-500">
                  <Spinner /> Opening document…
                </div>
              )}
              {content && (
                <div className="mx-auto max-w-3xl rounded-lg border border-stone-200 bg-white px-6 py-8 shadow-sm sm:px-10">
                  <p className="mb-4 truncate text-center text-xs font-medium uppercase tracking-wider text-stone-400">
                    {content.file_name}
                  </p>
                  {content.content_chunks.length === 0 ? (
                    <p className="py-8 text-center text-sm text-stone-400">
                      No stored text for this document — use Open original.
                    </p>
                  ) : (
                    content.content_chunks.map((c) => (
                      <AnnotatedLine
                        key={c.id}
                        chunk={c}
                        targets={targetsFor(content.document_id)}
                        edits={edits}
                        setEdits={setEdits}
                        onApply={onApply}
                        applied={applied}
                      />
                    ))
                  )}
                </div>
              )}
              {!loading && docIds.length === 0 && (
                <p className="py-16 text-center text-sm text-stone-400">
                  No documents are linked to the current findings.
                </p>
              )}
            </div>

            {/* Reader footer */}
            <div className="flex shrink-0 items-center justify-between gap-3 border-t border-stone-200 bg-white px-4 py-3">
              <p className="hidden text-xs text-stone-400 sm:block">
                The original file opens in a new tab; fixes here apply to your verified data —
                re-run the audit after saving.
              </p>
              <PrimaryCTA onClick={onClose}>Done</PrimaryCTA>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

// ---------- one document line, annotated when a finding lives here ----------

function AnnotatedLine({
  chunk,
  targets,
  edits,
  setEdits,
  onApply,
  applied,
}: {
  chunk: api.DocContentChunk
  targets: api.FixTarget[]
  edits: Record<string, string>
  setEdits: React.Dispatch<React.SetStateAction<Record<string, string>>>
  onApply: (t: api.FixTarget, value: string) => Promise<void>
  applied: Set<string>
}) {
  const here = targets.filter((t) => _matches(t, chunk))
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
  return (
    <div className="relative my-2">
      <p className="text-[13px] leading-relaxed text-stone-700">
        {_withWrongMarked(chunk.text, here[0])}
      </p>
      {here.map((t) => {
        const key = `${t.rule_code}:${t.document_id}:${t.wrong_value ?? t.location}`
        const isApplied = applied.has(key)
        const edited = edits[key] ?? t.suggested_value ?? ''
        const critical = t.severity === 'CRITICAL_ERROR'
        return (
          <div
            key={key}
            className={cn(
              'mt-1.5 rounded-lg border px-3 py-2',
              critical ? 'border-red-200 bg-red-50/60' : 'border-amber-200 bg-amber-50/60',
            )}
          >
            <div className="flex flex-wrap items-center gap-2">
              {critical ? (
                <AlertOctagon className="h-3.5 w-3.5 shrink-0 text-red-500" />
              ) : (
                <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-500" />
              )}
              <code className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-stone-500">
                {t.rule_code}
              </code>
              <span className="text-[11px] text-stone-500">{t.message}</span>
            </div>
            <div className="mt-1.5 flex flex-col gap-2 sm:flex-row sm:items-center">
              {t.wrong_value && (
                <span className="text-xs font-medium text-red-600 line-through">
                  {t.wrong_value}
                </span>
              )}
              {t.wrong_value && <span className="hidden text-stone-300 sm:block">→</span>}
              <span className="flex flex-1 items-center gap-2">
                {isApplied ? (
                  <span className="inline-flex items-center gap-1.5 rounded-md bg-emerald-50 px-2 py-1.5 text-xs font-medium text-emerald-700 ring-1 ring-inset ring-emerald-200">
                    <Check className="h-3.5 w-3.5" /> {edited}
                  </span>
                ) : t.suggested_value ? (
                  <>
                    <Input
                      value={edited}
                      onChange={(e) => setEdits((m) => ({ ...m, [key]: e.target.value }))}
                      className="h-8 flex-1 text-xs"
                      aria-label={`Fix for ${t.rule_code}`}
                    />
                    <Button size="sm" onClick={() => void onApply(t, edited)}>
                      <Pencil className="h-3 w-3" /> Apply fix
                    </Button>
                  </>
                ) : (
                  <span className="text-xs text-stone-400">{t.suggested_fix}</span>
                )}
              </span>
            </div>
          </div>
        )
      })}
    </div>
  )
}

function _matches(t: api.FixTarget, chunk: api.DocContentChunk): boolean {
  if (t.location && chunk.location && t.location.includes(chunk.location)) return true
  if (t.wrong_value && chunk.text.includes(t.wrong_value)) return true
  for (const ev of t.evidence ?? []) {
    if (ev.location && chunk.location && ev.location.includes(chunk.location)) return true
    if (ev.quoted_snippet && chunk.text.includes(ev.quoted_snippet.slice(0, 40))) return true
  }
  return false
}

/** Mark the wrong value inside the line text (red strike-through). */
function _withWrongMarked(text: string, t: api.FixTarget): React.ReactNode {
  const wrong = (t.wrong_value ?? '').trim()
  if (!wrong || !text.includes(wrong)) return text
  const parts = text.split(wrong)
  return parts.map((part, i, arr) => (
    <span key={i}>
      {part}
      {i < arr.length - 1 && (
        <span className="rounded-sm bg-red-100 px-0.5 text-red-700 line-through decoration-red-400/80">
          {wrong}
        </span>
      )}
    </span>
  ))
}
