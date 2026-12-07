import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AnimatePresence, motion } from 'motion/react'
import {
  AlertOctagon,
  AlertTriangle,
  ChevronRight,
  CheckCircle2,
  Download,
  FileText,
  Lock,
  Play,
  Quote,
  RefreshCw,
  Sparkles,
} from 'lucide-react'
import * as api from '../lib/api'
import type { FixSuggestion } from '../lib/api'
import { useWorkspace } from '../context/WorkspaceContext'
import { StatusBadge, WorkflowStepper } from '../components/AppLayout'
import { Button, Card, EmptyState, Input, PrimaryCTA, Spinner } from '../components/ui'
import { Tooltip } from '../components/overlays'
import { FixReader } from '../components/FixReader'
import { cn } from '../lib/utils'
import type { AuditFinding, AuditResponse, EventItem, Severity } from '../lib/types'

const SEVERITY_META: Record<Severity, { label: string; icon: React.ReactNode; card: string; ring: string; text: string }> = {
  CRITICAL_ERROR: {
    label: 'Critical',
    icon: <AlertOctagon className="h-4 w-4" />,
    card: 'bg-red-50 border-red-200',
    ring: 'bg-red-100 text-red-600',
    text: 'text-red-700',
  },
  WARNING: {
    label: 'Warning',
    icon: <AlertTriangle className="h-4 w-4" />,
    card: 'bg-amber-50 border-amber-200',
    ring: 'bg-amber-100 text-amber-600',
    text: 'text-amber-700',
  },
  PASSED: {
    label: 'Passed',
    icon: <CheckCircle2 className="h-4 w-4" />,
    card: 'bg-emerald-50 border-emerald-200',
    ring: 'bg-emerald-100 text-emerald-600',
    text: 'text-emerald-700',
  },
}

const RULE_FAMILIES: Record<string, string> = {
  BUDGET_SUM: 'Budget mathematics',
  BUDGET_PARITY: 'Budget mathematics',
  BUDGET_TOTAL: 'Budget mathematics',
  DATE: 'Date & venue consistency',
  VENUE: 'Date & venue consistency',
  SECTION: 'University checklist',
  FIELD: 'University checklist',
}

function ruleFamily(rule: string): string {
  for (const prefix of ['BUDGET_PARITY', 'BUDGET_SUM', 'BUDGET_TOTAL', 'DATE', 'VENUE', 'SECTION', 'FIELD']) {
    if (rule.startsWith(prefix)) return RULE_FAMILIES[prefix]
  }
  return 'Other checks'
}

export default function AuditPage() {
  const { eventId } = useParams<{ eventId: string }>()
  const { workspaceId, ready } = useWorkspace()
  const navigate = useNavigate()

  const [event, setEvent] = useState<EventItem | null>(null)
  const [audit, setAudit] = useState<AuditResponse | null>(null)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState<Severity | 'all'>('all')
  const [exporting, setExporting] = useState<'docx' | 'pdf' | null>(null)
  const [expanded, setExpanded] = useState<Record<number, boolean>>({})
  const [fixPanelOpen, setFixPanelOpen] = useState(false)
  const [readerOpen, setReaderOpen] = useState(false)
  const [suggestions, setSuggestions] = useState<FixSuggestion[] | null>(null)
  const [suggesting, setSuggesting] = useState(false)
  const [applied, setApplied] = useState<Set<string>>(new Set())
  const [fixError, setFixError] = useState<string | null>(null)
  // document viewer: content of the doc the selected suggestion lives in
  const [docContent, setDocContent] = useState<api.DocumentContent | null>(null)
  const [docLoading, setDocLoading] = useState(false)
  const [activeSuggestion, setActiveSuggestion] = useState<number | null>(null)

  const load = useCallback(async () => {
    if (!eventId) return
    try {
      const overview = await api.getEventOverview(workspaceId, eventId)
      setEvent(overview.event)
      if (['VERIFIED', 'AUDITED', 'EXPORTED'].includes(overview.event.status)) {
        try {
          setAudit(await api.getAudit(workspaceId, eventId))
        } catch {
          setAudit(null) // not run yet
        }
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load event.')
    }
  }, [workspaceId, eventId])

  useEffect(() => {
    if (ready) void load()
  }, [ready, load])

  async function run() {
    if (!eventId) return
    setRunning(true)
    setError(null)
    try {
      const result = await api.runAudit(workspaceId, eventId)
      setAudit(result)
      setEvent((e) => (e ? { ...e, status: result.status } : e))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Audit failed.')
    } finally {
      setRunning(false)
    }
  }

  async function exportReport(format: 'docx' | 'pdf') {
    if (!eventId) return
    setExporting(format)
    try {
      await api.exportAudit(workspaceId, eventId, format)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Export failed.')
    } finally {
      setExporting(null)
    }
  }

  /** Ask the AI for suggested corrections to warning-level fields (#2). */
  async function loadSuggestions() {
    if (!eventId) return
    setSuggesting(true)
    setFixError(null)
    try {
      const { suggestions } = await api.fetchFixSuggestions(workspaceId, eventId)
      setSuggestions(suggestions)
      if (suggestions.length > 0) {
        setReaderOpen(true) // fullscreen error-spotting reader
      } else {
        setFixPanelOpen(true) // shows the "no safe fixes" note inline
      }
    } catch (e) {
      setFixError(e instanceof Error ? e.message : 'Could not get fix suggestions.')
    } finally {
      setSuggesting(false)
    }
  }

  /** Open the document a suggestion came from, so the user sees where it
   *  lands — the stored chunk text with the relevant lines highlighted. */
  async function openDocument(documentId: string, suggestionIndex: number) {
    if (!eventId) return
    setActiveSuggestion(suggestionIndex)
    setDocLoading(true)
    try {
      setDocContent(await api.getDocumentContent(workspaceId, eventId, documentId))
    } catch (e) {
      setFixError(e instanceof Error ? e.message : 'Could not open the document.')
    } finally {
      setDocLoading(false)
    }
  }

  /** Save the (possibly hand-edited) suggested value via the normal PATCH
   *  endpoint — the user has seen it in the document first. */
  async function applySuggestion(s: FixSuggestion) {
    setFixError(null)
    try {
      const fields = await api.getFields(workspaceId, eventId!)
      const match = fields.fields.find(
        (f) => f.field_name === s.field_name && f.document_id === s.document_id,
      ) ?? fields.fields.find((f) => f.field_name === s.field_name)
      if (!match) {
        setFixError(`Field "${s.field_name}" not found.`)
        return
      }
      await api.patchField(workspaceId, match.id, s.suggested)
      setApplied((a) => new Set(a).add(`${s.field_name}:${s.suggested}`))
    } catch (e) {
      setFixError(e instanceof Error ? e.message : 'Apply failed.')
    }
  }

  const counts = audit?.summary.counts ?? { CRITICAL_ERROR: 0, WARNING: 0, PASSED: 0 }
  const verdictMeta = useMemo(() => {
    if (!audit) return null
    const v = audit.summary.verdict
    if (v === 'FAIL') return { label: 'Fail — critical errors found', tone: 'bg-red-600' }
    if (v === 'PASS_WITH_WARNINGS') return { label: 'Pass with warnings', tone: 'bg-amber-500' }
    return { label: 'Pass — fully compliant', tone: 'bg-emerald-600' }
  }, [audit])

  const findings = useMemo(() => {
    if (!audit) return []
    if (filter === 'all') return audit.findings
    return audit.findings.filter((f) => f.severity === filter)
  }, [audit, filter])

  const findingsRef = useRef<HTMLDivElement>(null)

  /** Filter to a severity and smooth-scroll the findings into view (#4). */
  function jumpTo(severity: Severity) {
    setFilter(severity)
    window.setTimeout(() => {
      findingsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 60)
  }

  if (event && !['VERIFIED', 'AUDITED', 'EXPORTED'].includes(event.status)) {
    return (
      <div className="mx-auto max-w-6xl px-6 py-16">
        <EmptyState
          icon={<Lock className="h-10 w-10" />}
          title="Audit is locked until verification"
          description="Confirm the extracted fields first — the audit runs on verified data only (gate rule)."
          action={
            eventId && (
              <Button variant="outline" onClick={() => navigate(`/events/${eventId}/verify`)}>
                Go to Verify
              </Button>
            )
          }
        />
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-6xl px-6 py-8">
      {/* Header */}
      <nav className="flex items-center gap-1.5 text-xs text-stone-400" aria-label="Breadcrumb">
        <Link to="/events" className="hover:text-stone-600">Events</Link>
        <ChevronRight className="h-3 w-3" />
        <span className="text-stone-600">{event?.title ?? '…'}</span>
      </nav>
      <div className="mt-2 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight text-stone-900">Compliance Audit</h1>
            {event && <StatusBadge status={event.status} label={event.status_label} />}
          </div>
          <p className="mt-1 max-w-xl text-sm text-stone-500">
            Deterministic Python rules — budget arithmetic, cross-document consistency, and the UM/HEP
            checklist. No AI decides compliance.
          </p>
        </div>
        {event && <WorkflowStepper eventId={event.id} status={event.status} />}
      </div>

      {error && (
        <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* Summary cards — click to filter + scroll to findings (#4) */}
      <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <SummaryStat tone="red" label="Critical Errors" value={counts.CRITICAL_ERROR} icon={<AlertOctagon className="h-4 w-4" />} onClick={() => jumpTo('CRITICAL_ERROR')} />
        <SummaryStat tone="amber" label="Warnings" value={counts.WARNING} icon={<AlertTriangle className="h-4 w-4" />} onClick={() => jumpTo('WARNING')} />
        <SummaryStat tone="green" label="Passed" value={counts.PASSED} icon={<CheckCircle2 className="h-4 w-4" />} onClick={() => jumpTo('PASSED')} />
      </div>

      {/* Verdict + run/export */}
      <div className="mt-5 flex flex-col gap-3 rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:gap-3">
        <div className="flex items-center gap-3">
          {running ? (
            <span className="flex items-center gap-2 text-sm text-stone-600">
              <Spinner /> Running deterministic rules…
            </span>
          ) : verdictMeta ? (
            <span className={cn('rounded-full px-3 py-1 text-xs font-semibold text-white', verdictMeta.tone)}>
              {verdictMeta.label}
            </span>
          ) : (
            <span className="text-sm text-stone-500">No audit run yet.</span>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="gold" className="min-h-[44px] sm:min-h-9" onClick={() => void run()} disabled={running}>
            {running ? <RefreshCw className="h-4 w-4 animate-spin" /> : audit ? <RefreshCw className="h-4 w-4" /> : <Play className="h-4 w-4" />}
            {audit ? 'Re-run audit' : 'Run audit'}
          </Button>
          {audit && (
            <>
              <Button variant="outline" className="min-h-[44px] sm:min-h-9" onClick={() => void exportReport('docx')} disabled={exporting !== null}>
                {exporting === 'docx' ? <Spinner className="h-3.5 w-3.5" /> : <Download className="h-4 w-4" />} .docx
              </Button>
              <Tooltip label="PDF export uses BM-safe fonts" side="top">
                <Button variant="outline" className="min-h-[44px] sm:min-h-9" onClick={() => void exportReport('pdf')} disabled={exporting !== null}>
                  {exporting === 'pdf' ? <Spinner className="h-3.5 w-3.5" /> : <Download className="h-4 w-4" />} .pdf
                </Button>
              </Tooltip>
            </>
          )}
        </div>
      </div>

      {/* AI fix suggestions (#2) — warnings only; critical values stay manual */}
      {audit && (counts.WARNING > 0 || counts.CRITICAL_ERROR > 0) && (
        <div className="mt-4">
          {!fixPanelOpen ? (
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between rounded-xl border border-stone-200 bg-white px-4 py-3 shadow-sm">
              <p className="text-sm text-stone-600">
                Flagged issues can be fixed here — preview each change and save, or let the AI draft
                corrections. Critical values (totals, dates, venue) always need your manual review.
              </p>
              <PrimaryCTA onClick={() => void loadSuggestions()} disabled={suggesting} className="shrink-0">
                {suggesting ? <Spinner className="h-4 w-4" /> : <Sparkles className="h-4 w-4" />}
                {suggesting ? 'Analysing…' : 'AI Fix Suggestions'}
              </PrimaryCTA>
            </div>
          ) : (
            <Card className="mt-1 p-4">
              <div className="flex items-center justify-between gap-3">
                <p className="text-sm font-semibold text-stone-800">AI-suggested corrections</p>
                <Button variant="ghost" size="sm" onClick={() => setFixPanelOpen(false)}>Hide</Button>
              </div>
              {fixError && <p className="mt-2 text-xs text-red-600">{fixError}</p>}
              {suggestions !== null && suggestions.length === 0 && (
                <p className="mt-2 text-xs text-stone-500">
                  No safe automatic fixes available — please review the flagged fields manually below.
                </p>
              )}
              {(suggestions ?? []).length > 0 && (
                <div className="mt-3 grid grid-cols-1 gap-4 lg:grid-cols-2">
                  {/* LEFT — suggestion list */}
                  <ul className="space-y-2.5">
                    {(suggestions ?? []).map((s, i) => {
                      const key = `${s.field_name}:${s.suggested}`
                      const isApplied = applied.has(key)
                      const isActive = activeSuggestion === i
                      return (
                        <li
                          key={i}
                          className={cn(
                            'rounded-lg border p-3 transition-colors',
                            isActive ? 'border-amber-300 bg-amber-50/40' : 'border-stone-200 bg-stone-50/60',
                          )}
                        >
                          <div className="flex flex-wrap items-center gap-2">
                            <code className="rounded bg-stone-900/5 px-1.5 py-0.5 font-mono text-[10.5px] text-stone-600">
                              {s.field_name}
                            </code>
                            <span className="text-[11px] text-stone-400">{s.reason}</span>
                          </div>
                          <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                            <div>
                              <p className="text-[10px] font-semibold uppercase tracking-wider text-stone-400">Current</p>
                              <Input value={s.current} readOnly className="mt-1 text-xs text-stone-400" />
                            </div>
                            <div>
                              <p className="text-[10px] font-semibold uppercase tracking-wider text-stone-500">Preview (editable)</p>
                              <Input
                                value={s.suggested}
                                onChange={(e: React.ChangeEvent<HTMLInputElement>) => {
                                  const v = e.target.value
                                  setSuggestions((list) =>
                                    list!.map((x, xi) => (xi === i ? { ...x, suggested: v } : x)),
                                  )
                                }}
                                onFocus={() => s.document_id && void openDocument(s.document_id, i)}
                                className="mt-1 text-xs"
                                aria-label={`Preview suggestion for ${s.field_name}`}
                              />
                            </div>
                          </div>
                          <div className="mt-2 flex items-center justify-between gap-2">
                            <button
                              className="text-[11px] text-stone-500 underline decoration-stone-300 underline-offset-2 hover:text-stone-800"
                              onClick={() => s.document_id && void openDocument(s.document_id, i)}
                            >
                              Show in document
                            </button>
                            <Button
                              variant={isApplied ? 'ghost' : 'default'}
                              size="sm"
                              disabled={isApplied}
                              onClick={() => void applySuggestion({ ...s, suggested: s.suggested })}
                            >
                              {isApplied ? '✓ Saved' : 'Save change'}
                            </Button>
                          </div>
                        </li>
                      )
                    })}
                  </ul>

                  {/* RIGHT — document viewer with the fix location highlighted */}
                  <div className="min-w-0">
                    {docLoading ? (
                      <div className="flex h-full items-center justify-center gap-2 rounded-lg border border-stone-200 bg-stone-50/60 py-16 text-sm text-stone-500">
                        <Spinner /> Opening document…
                      </div>
                    ) : docContent ? (
                      <div className="overflow-hidden rounded-lg border border-stone-200">
                        <div className="flex items-center justify-between gap-2 border-b border-stone-200 bg-stone-50/80 px-3 py-2">
                          <p className="flex items-center gap-1.5 truncate text-xs font-medium text-stone-700">
                            <FileText className="h-3.5 w-3.5 shrink-0 text-stone-400" />
                            {docContent.file_name}
                          </p>
                          <span className="text-[10px] uppercase tracking-wider text-stone-400">
                            extracted text
                          </span>
                        </div>
                        <div className="nice-scroll max-h-[420px] overflow-y-auto bg-white px-3 py-2">
                          {docContent.content_chunks.length === 0 ? (
                            <p className="py-8 text-center text-xs text-stone-400">
                              No stored text for this document (uploaded before this feature). Re-upload
                              the file to view it here.
                            </p>
                          ) : (
                            docContent.content_chunks.map((c) => (
                              <DocChunk
                                key={c.id}
                                chunk={c}
                                highlight={_highlightFor(c, suggestions ?? [], docContent.document_id)}
                              />
                            ))
                          )}
                        </div>
                      </div>
                    ) : (
                      <div className="flex h-full items-center justify-center rounded-lg border border-dashed border-stone-300 bg-stone-50/40 px-6 py-16 text-center text-xs text-stone-400">
                        Select a suggestion to open its document and see where the fix lands.
                      </div>
                    )}
                  </div>
                </div>
              )}
              <p className="mt-3 text-[11px] text-stone-400">
                Totals, dates, venue and budget lines are excluded from AI suggestions — edit those by
                hand in Verify, then re-run the audit.
              </p>
            </Card>
          )}
        </div>
      )}

      {/* Findings */}
      {!audit && !running ? (
        <Card className="mt-6">
          <EmptyState
            icon={<Play className="h-10 w-10" />}
            title="Run the audit to see findings"
            description="The engine recomputes every budget sum, compares dates and venues across documents, and validates required sections against um_checklist.json."
          />
        </Card>
      ) : (
        <>
          {/* Filters */}
          <div className="mt-6 flex flex-wrap items-center gap-1 rounded-lg border border-stone-200 bg-white p-1 sm:w-fit">
            {(
              [
                ['all', `All (${audit?.findings.length ?? 0})`],
                ['CRITICAL_ERROR', `Critical (${counts.CRITICAL_ERROR})`],
                ['WARNING', `Warnings (${counts.WARNING})`],
                ['PASSED', `Passed (${counts.PASSED})`],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                onClick={() => setFilter(key)}
                className={cn(
                  'rounded-md px-2.5 py-2 text-xs font-medium transition-colors',
                  filter === key ? 'bg-stone-900 text-white' : 'text-stone-500 hover:bg-stone-100',
                )}
              >
                {label}
              </button>
            ))}
          </div>

          <div ref={findingsRef} className="mt-4 scroll-mt-20 space-y-2.5">
            {findings.length === 0 && (
              <Card className="px-4 py-8 text-center text-sm text-stone-400">
                No findings in this category.
              </Card>
            )}
            {findings.map((f, i) => (
              <FindingCard
                key={`${f.rule_code}-${i}`}
                f={f}
                open={expanded[i] ?? f.severity === 'CRITICAL_ERROR'}
                onToggle={() => setExpanded((s) => ({ ...s, [i]: !(s[i] ?? f.severity === 'CRITICAL_ERROR') }))}
              />
            ))}
          </div>
        </>
      )}
      <FixReader
        open={readerOpen}
        onClose={() => setReaderOpen(false)}
        eventId={eventId ?? ''}
        suggestions={suggestions ?? []}
        applied={applied}
        onApply={async (sug) => { await applySuggestion(sug) }}
      />
    </div>
  )
}

function SummaryStat({
  tone,
  label,
  value,
  icon,
  onClick,
}: {
  tone: 'red' | 'amber' | 'green'
  label: string
  value: number
  icon: React.ReactNode
  onClick?: () => void
}) {
  const tones = {
    red: 'text-red-600 bg-red-50',
    amber: 'text-amber-600 bg-amber-50',
    green: 'text-emerald-600 bg-emerald-50',
  }
  return (
    <motion.div
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      onClick={onClick}
      role={onClick ? 'button' : undefined}
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={onClick ? (e) => { if (e.key === 'Enter' || e.key === ' ') onClick() } : undefined}
      className={cn(
        'flex items-center gap-4 rounded-xl border border-stone-200 bg-white p-4 shadow-sm',
        onClick && 'cursor-pointer transition-shadow duration-150 hover:shadow-md',
      )}
    >
      <div className={cn('flex h-10 w-10 shrink-0 items-center justify-center rounded-lg', tones[tone])}>
        {icon}
      </div>
      <div>
        <p className="text-2xl font-semibold tabular-nums text-stone-900">{value}</p>
        <p className="text-xs text-stone-500">{label}</p>
      </div>
    </motion.div>
  )
}

function FindingCard({ f, open, onToggle }: { f: AuditFinding; open: boolean; onToggle: () => void }) {
  const meta = SEVERITY_META[f.severity]
  const values = f.conflicting_values
    ? Object.entries(f.conflicting_values as Record<string, unknown>).map(
        ([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : String(v)}`,
      )
    : []
  const evidence = f.evidence_snippets ?? []
  return (
    <Card className={cn('overflow-hidden', meta.card)}>
      <button className="flex w-full items-start gap-3 px-4 py-3.5 text-left" onClick={onToggle} aria-expanded={open}>
        <span className={cn('mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full', meta.ring)}>
          {meta.icon}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2">
            <span className={cn('text-[11px] font-semibold uppercase tracking-wider', meta.text)}>
              {meta.label}
            </span>
            <code className="rounded bg-stone-900/5 px-1.5 py-0.5 font-mono text-[10.5px] text-stone-600">
              {f.rule_code}
            </code>
            <span className="text-[10.5px] text-stone-400">{ruleFamily(f.rule_code)}</span>
          </span>
          <span className="mt-1 block text-sm text-stone-800">{f.message}</span>
        </span>
        <motion.span animate={{ rotate: open ? 90 : 0 }} className="mt-1 shrink-0 text-stone-400">
          <ChevronRight className="h-4 w-4" />
        </motion.span>
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.16 }}
            className="overflow-hidden"
          >
            <div className="border-t border-stone-200/60 px-4 py-3 space-y-3">
              {values.length > 0 && (
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-stone-500">
                    Conflicting values
                  </p>
                  <ul className="mt-1 space-y-0.5 text-xs text-stone-600">
                    {values.map((v, i) => (
                      <li key={i} className="font-mono">{v}</li>
                    ))}
                  </ul>
                </div>
              )}
              {evidence.length > 0 && (
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-stone-500">
                    Evidence from source documents
                  </p>
                  <ul className="mt-1.5 space-y-2">
                    {evidence.map((ev, i) => (
                      <li key={i} className="rounded-lg border border-stone-200 bg-white p-2.5">
                        <p className="flex items-center gap-1.5 text-[11px] text-stone-500">
                          <FileText className="h-3 w-3" />
                          {ev.file_name}
                          {ev.location ? <span>· {ev.location}</span> : null}
                        </p>
                        {ev.quoted_snippet && (
                          <p className="mt-1 font-serif text-[12.5px] leading-relaxed text-stone-600">
                            <Quote className="mr-1 inline h-3 w-3 text-amber-500" />
                            {ev.quoted_snippet}
                          </p>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {f.suggested_fix && (
                <div className="rounded-lg bg-white/70 p-2.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-stone-500">
                    Suggested fix
                  </p>
                  <p className="mt-0.5 text-xs text-stone-700">{f.suggested_fix}</p>
                </div>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </Card>
  )
}

// ---------- document viewer helpers ----------

function _highlightFor(
  chunk: api.DocContentChunk,
  suggestions: api.FixSuggestion[],
  documentId: string,
): api.FixSuggestion | null {
  /** The chunk where this fix lands: match the suggestion's location string
   *  against the chunk location, or the current value's text in the chunk. */
  for (const s of suggestions) {
    if (s.document_id !== documentId) continue
    if (s.location && chunk.location && s.location.includes(chunk.location)) return s
    const cur = (s.current ?? '').trim()
    if (cur.length > 3 && chunk.text.includes(cur)) return s
    if (s.source_quote && chunk.text.includes(s.source_quote.slice(0, 40))) return s
  }
  return null
}

function DocChunk({
  chunk,
  highlight,
}: {
  chunk: api.DocContentChunk
  highlight: api.FixSuggestion | null
}) {
  return (
    <div
      className={cn(
        'border-l-2 py-1.5 pl-2.5 text-[12.5px] leading-relaxed text-stone-700',
        highlight ? 'border-amber-400 bg-amber-50/70' : 'border-transparent',
      )}
    >
      {highlight ? (
        <span>
          {highlight.current && chunk.text.includes(highlight.current) ? (
            <>
              {chunk.text.split(highlight.current).map((part, i, arr) => (
                <span key={i}>
                  {part}
                  {i < arr.length - 1 && (
                    <mark className="evidence-highlight rounded-sm px-0.5 text-stone-900">
                      {highlight.current}
                    </mark>
                  )}
                </span>
              ))}
            </>
          ) : (
            <span>{chunk.text}</span>
          )}
          <span className="ml-1.5 inline-flex items-center rounded-full bg-amber-100 px-1.5 py-0.5 text-[9.5px] font-semibold uppercase tracking-wider text-amber-700">
            fix here
          </span>
        </span>
      ) : (
        chunk.text
      )}
    </div>
  )
}
