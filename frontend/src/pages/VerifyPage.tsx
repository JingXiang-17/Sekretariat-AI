import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AnimatePresence, motion } from 'motion/react'
import {
  AlertCircle,
  BadgeCheck,
  Check,
  ChevronRight,
  FileText,
  Pencil,
  Quote,
  RotateCcw,
  Save,
  Search,
  ShieldAlert,
} from 'lucide-react'
import * as api from '../lib/api'
import { useWorkspace } from '../context/WorkspaceContext'
import { StatusBadge, WorkflowStepper } from '../components/AppLayout'
import { Badge, Button, Card, EmptyState, Input, Spinner } from '../components/ui'
import { Dialog } from '../components/overlays'
import { cn, docTypeLabel } from '../lib/utils'
import type { ExtractedFieldItem } from '../lib/types'

type FieldValue = { raw: string | null; normalised: unknown }

interface UiField extends ExtractedFieldItem {
  editedValue: string | null
  dirty: boolean
  saving: boolean
  saveError: string | null
}

const SECTIONS: { key: string; label: string; match: (f: { field_name: string }) => boolean }[] = [
  { key: 'event', label: 'Event Information', match: (f) => ['event_name', 'event_dates', 'venue', 'approval_status'].includes(f.field_name) },
  { key: 'budget', label: 'Budget', match: (f) => f.field_name.startsWith('budget_') },
  { key: 'ajk', label: 'AJK / Committee', match: (f) => f.field_name === 'ajk_list' },
  { key: 'actions', label: 'Action Items', match: (f) => f.field_name === 'action_items' },
  { key: 'decisions', label: 'Decisions & PICs', match: (f) => f.field_name === 'decisions' || f.field_name === 'pics' },
]

const FIELD_LABELS: Record<string, string> = {
  event_name: 'Event name',
  event_dates: 'Event date(s)',
  venue: 'Venue',
  approval_status: 'Approval status',
  budget_items: 'Budget item',
  budget_total_proposed: 'Total — proposed',
  budget_total_approved: 'Total — approved',
  budget_total_actual: 'Total — actual',
  ajk_list: 'AJK member',
  pics: 'Person in charge',
  decisions: 'Decision',
  action_items: 'Action item',
}

function fieldLabel(name: string, index: number): string {
  const base = FIELD_LABELS[name] ?? name
  const repeating = ['budget_items', 'ajk_list', 'action_items', 'decisions', 'pics'].includes(name)
  return repeating ? `${base} ${index + 1}` : base
}

/** Pretty-render a stored field value (raw JSON strings for table rows etc.). */
function displayValue(value: FieldValue): string {
  const raw = value?.raw
  if (raw === null || raw === undefined) return ''
  const text = String(raw)
  try {
    const parsed = JSON.parse(text)
    if (Array.isArray(parsed)) return parsed.filter((x) => x !== null && x !== '').join(' · ')
    if (parsed && typeof parsed === 'object') {
      const parts: string[] = []
      for (const [k, v] of Object.entries(parsed)) {
        if (k === 'chunk_id' || k === 'location' || k === 'quoted_snippet' || v === null) continue
        const sub = typeof v === 'object' ? (v as { raw?: string })?.raw ?? '' : v
        if (sub !== '' && sub !== null && sub !== undefined) parts.push(String(sub))
      }
      return parts.join(' · ')
    }
    return String(parsed)
  } catch {
    return text
  }
}

function dateNormalised(value: FieldValue): string | null {
  const n = value?.normalised
  if (!n) return null
  if (typeof n === 'string') return n
  if (typeof n === 'object') {
    const range = n as { start?: string; end?: string }
    if (range.start && range.end && range.start !== range.end)
      return `${range.start} → ${range.end}`
    if (range.start) return range.start
  }
  return null
}

export default function VerifyPage() {
  const { eventId } = useParams<{ eventId: string }>()
  const { workspaceId, ready } = useWorkspace()
  const navigate = useNavigate()

  const [fields, setFields] = useState<UiField[] | null>(null)
  const [eventStatus, setEventStatus] = useState<string | null>(null)
  const [eventTitle, setEventTitle] = useState<string | null>(null)
  const [openSections, setOpenSections] = useState<Record<string, boolean>>({})
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [confirmError, setConfirmError] = useState<string | null>(null)
  const [confirming, setConfirming] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [unsavedDialog, setUnsavedDialog] = useState(false)

  useEffect(() => {
    if (!eventId || !ready) return
    let cancelled = false
    ;(async () => {
      try {
        const [fieldsResp, overview] = await Promise.all([
          api.getFields(workspaceId, eventId),
          api.getEventOverview(workspaceId, eventId),
        ])
        if (cancelled) return
        setEventStatus(overview.event.status)
        setEventTitle(overview.event.title)
        const ui: UiField[] = fieldsResp.fields.map((f) => ({
          ...f,
          editedValue: null,
          dirty: false,
          saving: false,
          saveError: null,
        }))
        setFields(ui)
        const first = SECTIONS.find((s) => ui.some((f) => s.match(f)))
        setOpenSections(Object.fromEntries(SECTIONS.map((s) => [s.key, s.key === first?.key])))
        setSelectedId(ui[0]?.id ?? null)
      } catch (e) {
        if (!cancelled) setLoadError(e instanceof Error ? e.message : 'Failed to load fields.')
      }
    })()
    return () => {
      cancelled = true
    }
  }, [workspaceId, eventId, ready])

  const filtered = useMemo(() => {
    if (!fields) return null
    const q = query.trim().toLowerCase()
    if (!q) return fields
    return fields.filter(
      (f) =>
        FIELD_LABELS[f.field_name]?.toLowerCase().includes(q) ||
        displayValue(f.field_value).toLowerCase().includes(q) ||
        (f.file_name ?? '').toLowerCase().includes(q),
    )
  }, [fields, query])

  const progress = useMemo(() => {
    if (!fields || fields.length === 0) return { done: 0, total: 0 }
    return { done: fields.filter((f) => f.is_verified).length, total: fields.length }
  }, [fields])

  const selected = fields?.find((f) => f.id === selectedId) ?? null
  const hasDirty = fields?.some((f) => f.dirty) ?? false

  /** Confirm every unverified field in a section in one go (batch #3). */
  async function confirmSection(sectionKey: string, sectionFields: UiField[]) {
    const targets = sectionFields.filter((f) => !f.is_verified && !f.dirty)
    if (targets.length === 0) return
    setFields((fs) => fs!.map((x) => (targets.some((t) => t.id === x.id) ? { ...x, saving: true, saveError: null } : x)))
    const results = await Promise.allSettled(
      targets.map((f) => api.patchField(workspaceId, f.id, f.field_value.raw ?? '')),
    )
    const okIds = new Set(
      results.map((r, i) => (r.status === 'fulfilled' ? targets[i].id : null)).filter(Boolean),
    )
    setFields((fs) =>
      fs!.map((x) =>
        okIds.has(x.id)
          ? { ...x, saving: false, is_verified: true }
          : targets.some((t) => t.id === x.id)
            ? { ...x, saving: false, saveError: 'Batch confirm failed — try again.' }
            : x,
      ),
    )
    void sectionKey
  }

  async function saveField(f: UiField) {
    if (f.dirty === false || f.editedValue === null) return
    setFields((fs) => fs!.map((x) => (x.id === f.id ? { ...x, saving: true, saveError: null } : x)))
    try {
      await api.patchField(workspaceId, f.id, f.editedValue)
      setFields((fs) =>
        fs!.map((x) =>
          x.id === f.id
            ? { ...x, saving: false, dirty: false, is_verified: true, field_value: { raw: f.editedValue, normalised: null } }
            : x,
        ),
      )
    } catch (e) {
      setFields((fs) =>
        fs!.map((x) => (x.id === f.id ? { ...x, saving: false, saveError: e instanceof Error ? e.message : 'Save failed.' } : x)),
      )
    }
  }

  /** Confirm without editing — marks the field verified as-is. */
  async function confirmField(f: UiField) {
    setFields((fs) => fs!.map((x) => (x.id === f.id ? { ...x, saving: true, saveError: null } : x)))
    try {
      await api.patchField(workspaceId, f.id, f.field_value.raw ?? '')
      setFields((fs) => fs!.map((x) => (x.id === f.id ? { ...x, saving: false, is_verified: true } : x)))
    } catch (e) {
      setFields((fs) =>
        fs!.map((x) => (x.id === f.id ? { ...x, saving: false, saveError: e instanceof Error ? e.message : 'Save failed.' } : x)),
      )
    }
  }

  async function reopenField(f: UiField) {
    // Backend PATCH always re-verifies; reopen locally only.
    setFields((fs) => fs!.map((x) => (x.id === f.id ? { ...x, is_verified: false } : x)))
  }

  function startEdit(f: UiField) {
    setFields((fs) =>
      fs!.map((x) => (x.id === f.id ? { ...x, editedValue: displayValue(x.field_value), dirty: true } : x)),
    )
  }

  async function confirmVerification() {
    if (!eventId) return
    if (hasDirty) {
      setUnsavedDialog(true)
      return
    }
    setConfirming(true)
    setConfirmError(null)
    try {
      await api.verifyEvent(workspaceId, eventId)
      navigate(`/events/${eventId}/audit`)
    } catch (e) {
      setConfirmError(e instanceof Error ? e.message : 'Verification failed.')
    } finally {
      setConfirming(false)
    }
  }

  if (loadError) {
    return (
      <div className="mx-auto max-w-6xl px-6 py-16">
        <EmptyState
          icon={<AlertCircle className="h-10 w-10" />}
          title="Could not load fields"
          description={loadError}
          action={<Button onClick={() => navigate('/events')}>Back to Events</Button>}
        />
      </div>
    )
  }

  if (fields !== null && fields.length === 0) {
    return (
      <div className="mx-auto max-w-6xl px-6 py-16">
        <EmptyState
          icon={<FileText className="h-10 w-10" />}
          title="Nothing to verify yet"
          description="Upload documents first — extracted fields will appear here for review."
          action={eventId && <Button onClick={() => navigate(`/events/${eventId}/documents`)}>Go to Documents</Button>}
        />
      </div>
    )
  }

  const pct = progress.total ? Math.round((progress.done / progress.total) * 100) : 0

  return (
    <div className="mx-auto max-w-[1400px] px-4 py-8 sm:px-6">
      {/* Header */}
      <nav className="flex items-center gap-1.5 text-xs text-stone-400" aria-label="Breadcrumb">
        <Link to="/events" className="hover:text-stone-600">Events</Link>
        <ChevronRight className="h-3 w-3" />
        <span className="text-stone-600">{eventTitle ?? '…'}</span>
      </nav>
      <div className="mt-2 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight text-stone-900">Verify Extracted Fields</h1>
            {eventStatus && <StatusBadge status={eventStatus} label={eventStatus} />}
          </div>
          <p className="mt-1 text-sm text-stone-500">
            Check every extracted value against its source quote. Correct anything the model got wrong —
            the audit runs on what you confirm here.
          </p>
        </div>
        {eventId && <WorkflowStepper eventId={eventId} status={eventStatus ?? 'INGESTED'} />}
      </div>

      {/* Progress */}
      <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:gap-3">
        <div className="h-2 min-w-[120px] flex-1 overflow-hidden rounded-full bg-stone-200">
          <motion.div
            className="h-full rounded-full bg-emerald-500"
            animate={{ width: `${pct}%` }}
            transition={{ duration: 0.3 }}
          />
        </div>
        <span className="text-sm font-medium tabular-nums text-stone-700">
          {progress.done} / {progress.total} fields verified
        </span>
        <div className="relative w-full sm:w-auto">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-stone-400" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter fields…"
            className="h-8 w-full pl-8 text-xs sm:w-44 min-h-[44px] sm:min-h-8"
            aria-label="Filter fields"
          />
        </div>
      </div>

      {/* Two columns */}
      <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-5">
        {/* LEFT — fields */}
        <div className="lg:col-span-3 space-y-4">
          {fields === null ? (
            <Card className="flex items-center justify-center gap-2 py-14 text-sm text-stone-500">
              <Spinner /> Loading fields…
            </Card>
          ) : (
            SECTIONS.map((section) => {
              const sFields = filtered?.filter((f) => section.match(f)) ?? []
              if (sFields.length === 0) return null
              const open = openSections[section.key]
              const sDone = sFields.filter((f) => f.is_verified).length
              return (
                <Card key={section.key} className="overflow-hidden">
                  <button
                    className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-stone-50/60"
                    onClick={() => setOpenSections((s) => ({ ...s, [section.key]: !s[section.key] }))}
                    aria-expanded={open}
                  >
                    <motion.span animate={{ rotate: open ? 90 : 0 }} className="text-stone-400">
                      <ChevronRight className="h-4 w-4" />
                    </motion.span>
                    <span className="text-sm font-semibold text-stone-800">{section.label}</span>
                    <Badge tone={sDone === sFields.length ? 'green' : 'amber'} className="ml-1">
                      {sDone}/{sFields.length}
                    </Badge>
                    {(() => {
                      const unverified = sFields.filter((f) => !f.is_verified && !f.dirty).length
                      return unverified > 0 ? (
                        <span
                          className="ml-auto flex shrink-0 items-center gap-1.5"
                          onClick={(e) => {
                            e.stopPropagation()
                          }}
                        >
                          <input
                            type="checkbox"
                            id={`check-all-${section.key}`}
                            className="h-4 w-4 accent-amber-500"
                            aria-label={`Confirm all ${unverified} field(s) in ${section.label}`}
                            onChange={(e) => {
                              e.stopPropagation()
                              if (e.target.checked) void confirmSection(section.key, sFields)
                              e.target.checked = false
                            }}
                          />
                          <label
                            htmlFor={`check-all-${section.key}`}
                            className="cursor-pointer text-[11px] text-stone-500 select-none"
                            onClick={(e) => e.stopPropagation()}
                          >
                            Confirm all ({unverified})
                          </label>
                        </span>
                      ) : null
                    })()}
                  </button>
                  <AnimatePresence initial={false}>
                    {open && (
                      <motion.div
                        initial={{ height: 0, opacity: 0 }}
                        animate={{ height: 'auto', opacity: 1 }}
                        exit={{ height: 0, opacity: 0 }}
                        transition={{ duration: 0.18 }}
                        className="overflow-hidden"
                      >
                        <div className="divide-y divide-stone-100 border-t border-stone-100">
                          {sFields.map((f, i) => (
                            <FieldRow
                              key={f.id}
                              field={f}
                              label={fieldLabel(f.field_name, i)}
                              selected={f.id === selectedId}
                              onSelect={() => setSelectedId(f.id)}
                              onEdit={() => startEdit(f)}
                              onConfirm={() => void confirmField(f)}
                              onReopen={() => void reopenField(f)}
                              onSave={() => void saveField(f)}
                              onChange={(v) =>
                                setFields((fs) =>
                                  fs!.map((x) => (x.id === f.id ? { ...x, editedValue: v, dirty: true } : x)),
                                )
                              }
                              onUnsavedNav={() => setUnsavedDialog(true)}
                            />
                          ))}
                        </div>
                      </motion.div>
                    )}
                  </AnimatePresence>
                </Card>
              )
            })
          )}
        </div>

        {/* RIGHT — evidence */}
        <div className="lg:col-span-2">
          <div className="lg:sticky lg:top-6">
            <EvidencePanel field={selected} />
          </div>
        </div>
      </div>

      {/* Confirm bar */}
      <div className="sticky bottom-4 mt-6 flex flex-col gap-3 rounded-xl border border-stone-200 bg-white/95 px-4 py-3 shadow-lg backdrop-blur sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:gap-3">
        <div className="text-xs text-stone-500">
          {progress.total - progress.done > 0 ? (
            <span className="inline-flex items-center gap-1.5">
              <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-amber-500" />
              {progress.total - progress.done} field(s) not yet reviewed. Unverified fields are
              auto-accepted when you confirm — reviewing them is recommended.
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 text-emerald-600">
              <BadgeCheck className="h-3.5 w-3.5" /> All fields reviewed. Ready to lock in.
            </span>
          )}
        </div>
        <Button variant="gold" size="lg" className="min-h-[44px] shrink-0" onClick={() => setConfirmOpen(true)} disabled={progress.total === 0}>
          Confirm Verification
        </Button>
      </div>

      {/* Confirm dialog */}
      <Dialog
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        title="Confirm verification?"
        description={
          <>
            Verified data becomes the source of truth for the audit and generated documents.
            {progress.total - progress.done > 0 && (
              <span className="mt-1 block text-amber-600">
                {progress.total - progress.done} unreviewed field(s) will be accepted as extracted.
              </span>
            )}
          </>
        }
        footer={
          <>
            <Button variant="outline" onClick={() => setConfirmOpen(false)}>
              Keep editing
            </Button>
            <Button variant="gold" onClick={() => void confirmVerification()} disabled={confirming}>
              {confirming ? 'Confirming…' : 'Confirm & unlock Audit'}
            </Button>
          </>
        }
      >
        {confirmError && <p className="text-xs text-red-600">{confirmError}</p>}
      </Dialog>

      {/* Unsaved-changes guard */}
      <Dialog
        open={unsavedDialog}
        onClose={() => setUnsavedDialog(false)}
        title="Unsaved edits"
        description="Some field edits have not been saved yet. Save them first — confirming now would discard your corrections."
        footer={
          <Button variant="outline" onClick={() => setUnsavedDialog(false)}>
            Back to editing
          </Button>
        }
      />
    </div>
  )
}

// ---------- field row ----------

function FieldRow({
  field: f,
  label,
  selected,
  onSelect,
  onEdit,
  onConfirm,
  onReopen,
  onSave,
  onChange,
  onUnsavedNav,
}: {
  field: UiField
  label: string
  selected: boolean
  onSelect: () => void
  onEdit: () => void
  onConfirm: () => void
  onReopen: () => void
  onSave: () => void
  onChange: (v: string) => void
  onUnsavedNav: () => void
}) {
  const value = f.editedValue ?? displayValue(f.field_value)
  const norm = !f.dirty ? dateNormalised(f.field_value) : null
  const missing = !value && !f.dirty

  return (
    <div
      className={cn(
        'cursor-pointer px-4 py-3 transition-colors',
        selected ? 'bg-amber-50/60' : 'hover:bg-stone-50/50',
      )}
      onClick={() => {
        if (f.dirty) {
          onUnsavedNav()
        }
        onSelect()
      }}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          <span className="truncate text-xs font-medium text-stone-500">{label}</span>
          {f.is_verified && !f.dirty && (
            <Badge tone="green">
              <Check className="h-3 w-3" /> Verified
            </Badge>
          )}
          {f.dirty && <Badge tone="amber">Edited — unsaved</Badge>}
          {missing && !f.is_verified && (
            <Badge tone="neutral" className="italic">Not found in document</Badge>
          )}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1 sm:flex-row sm:items-center" onClick={(e) => e.stopPropagation()}>
          {f.dirty ? (
            <Button variant="outline" size="sm" className="min-h-[44px] sm:min-h-8" onClick={onSave} disabled={f.saving}>
              {f.saving ? <Spinner className="h-3 w-3" /> : <Save className="h-3.5 w-3.5" />} Save
            </Button>
          ) : f.is_verified ? (
            <Button variant="ghost" size="sm" onClick={onReopen} className="min-h-[44px] sm:min-h-8 text-stone-400">
              <RotateCcw className="h-3.5 w-3.5" /> Reopen
            </Button>
          ) : (
            <>
              <Button variant="ghost" size="sm" className="min-h-[44px] sm:min-h-8" onClick={onEdit}>
                <Pencil className="h-3.5 w-3.5" /> Edit
              </Button>
              <Button variant="outline" size="sm" className="min-h-[44px] sm:min-h-8" onClick={onConfirm} disabled={f.saving}>
                {f.saving ? <Spinner className="h-3 w-3" /> : <Check className="h-3.5 w-3.5" />} Confirm
              </Button>
            </>
          )}
        </div>
      </div>

      <div className="mt-1.5">
        {f.dirty ? (
          <Input
            value={f.editedValue ?? ''}
            onChange={(e) => onChange(e.target.value)}
            onClick={(e) => e.stopPropagation()}
            autoFocus
            aria-label={`Edit ${label}`}
          />
        ) : missing ? (
          <p className="text-sm italic text-stone-400">Not found in document</p>
        ) : (
          <p className="text-sm text-stone-800">{value}</p>
        )}
        {norm && <p className="mt-0.5 text-[11px] text-stone-400">Normalised: {norm}</p>}
        {f.saveError && <p className="mt-1 text-xs text-red-600">{f.saveError}</p>}
      </div>

      {f.file_name && !f.dirty && (
        <p className="mt-1.5 flex items-center gap-1 text-[11px] text-stone-400">
          <FileText className="h-3 w-3" /> {f.file_name}
          {f.location ? <span>· {f.location}</span> : null}
        </p>
      )}
    </div>
  )
}

// ---------- evidence panel ----------

function EvidencePanel({ field }: { field: UiField | null }) {
  if (!field) {
    return (
      <Card className="flex h-full items-center justify-center px-6 py-16 text-center text-sm text-stone-400">
        Select a field to see its source evidence.
      </Card>
    )
  }
  const snippet = field.source_quote ?? ''
  const quote = field.field_value.raw ? snippet : ''
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-stone-100 px-4 py-3">
        <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-stone-400">
          <Quote className="h-3 w-3" /> Source Evidence
        </p>
        <p className="mt-1 truncate text-sm font-medium text-stone-800" title={field.file_name ?? ''}>
          {field.file_name ?? 'Unknown file'}
        </p>
        <p className="text-xs text-stone-400">
          {field.location ? `${field.location}` : 'Location not recorded'}
          {field.field_value.raw ? null : ' · value not found in document'}
        </p>
      </div>
      <div className="nice-scroll max-h-[420px] overflow-y-auto px-4 py-3">
        {snippet ? (
          <p className="font-serif text-[13.5px] leading-relaxed text-stone-700">
            <span className="text-amber-500">&ldquo;</span>
            <span className={cn(quote && 'evidence-highlight')}>{snippet}</span>
            <span className="text-amber-500">&rdquo;</span>
          </p>
        ) : (
          <p className="text-sm italic text-stone-400">
            No quoted snippet was stored for this field.
          </p>
        )}
        <p className="mt-3 border-t border-stone-100 pt-2 text-[11px] text-stone-400">
          Field <code className="rounded bg-stone-100 px-1 font-mono">{field.field_name}</code>
          {field.file_name ? ` · ${docTypeLabel('') ? '' : ''}` : ''}
        </p>
      </div>
    </Card>
  )
}
