import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useDirectionalNavigate } from '../lib/navigation'
import {
  ArrowLeft,
  ChevronRight,
  Download,
  FileDown,
  Info,
  Lock,
  Sparkles,
} from 'lucide-react'
import * as api from '../lib/api'
import { useWorkspace } from '../context/WorkspaceContext'
import { StatusBadge, WorkflowStepper } from '../components/AppLayout'
import { Badge, Button, Card, EmptyState, Input, Spinner, Textarea } from '../components/ui'
import { Label } from '../components/overlays'
import type { EventItem } from '../lib/types'

const SAMPLE_NOTES = `Mesyuarat JK Kelab Catur UM - 2 Nov 2026, 8pm di DK A FCSK.
Hadir: Faiz (pengerusi), Izzah (setiausaha), Wei Jian (bendahari), Aina.
1. Bajet kejohanan - Wei Jian kata jumlah approved RM750 tapi line items added up RM780. JK decide trim makanan to RM350 supaya match RM750 total. Izzah to update budget tracker by 7 Nov.
2. Venue - confirm Dewan Kuliah A ok untuk 14-15 Nov. Aina will book via HEP portal before 10 Nov.
3. Cenderahati - Faiz survey medal price, max RM400. Submit quotation by 5 Nov.
4. Perkara lain: perlu borang 8 untuk pinjaman PA system.`

export default function GeneratePage() {
  const { eventId, kind } = useParams<{ eventId: string; kind: string }>()
  const { workspaceId, ready } = useWorkspace()
  const { navigateTo } = useDirectionalNavigate()

  const [event, setEvent] = useState<EventItem | null>(null)
  const [error, setError] = useState<string | null>(null)

  const [notes, setNotes] = useState('')
  const [meta, setMeta] = useState({ title: '', date: '', time: '', venue: '', chairperson: '' })
  const [generating, setGenerating] = useState(false)

  useEffect(() => {
    if (!eventId || !ready) return
    api
      .getEventOverview(workspaceId, eventId)
      .then((o) => {
        setEvent(o.event)
        setMeta((m) => ({
          ...m,
          title: o.event.title.replace(/\s*\(Sample\)\s*$/i, ''),
          date: o.event.event_date ?? '',
          venue: o.event.venue ?? '',
        }))
      })
      .catch((e) => setError(e instanceof Error ? e.message : 'Failed to load event.'))
  }, [workspaceId, eventId, ready])

  const isMinit = kind === 'minit'
  const verified = event ? ['VERIFIED', 'AUDITED', 'EXPORTED'].includes(event.status) : false

  if (event && !verified) {
    return (
      <div className="mx-auto max-w-6xl px-6 py-16">
        <EmptyState
          icon={<Lock className="h-10 w-10" />}
          title="Generation is locked until verification"
          description="Confirm the extracted fields first — generated documents use verified data."
          action={
            eventId && (
              <Button variant="outline" onClick={() => navigateTo(`/events/${eventId}/verify`)}>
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
            <h1 className="text-2xl font-semibold tracking-tight text-stone-900">
              {isMinit ? 'Generate — Minit Mesyuarat' : 'Generate — Paperwork'}
            </h1>
            {event && <StatusBadge status={event.status} label={event.status_label} />}
          </div>
          <p className="mt-1 max-w-xl text-sm text-stone-500">
            {isMinit
              ? 'Paste your informal meeting notes (BM, English, or Manglish). The ILMU model structures them into formal Bahasa Melayu minutes — anything missing stays [TIDAK DINYATAKAN], never invented.'
              : 'Export the audit report or submit-ready paperwork derived from your verified event data.'}
          </p>
        </div>
        {event && <WorkflowStepper eventId={event.id} status={event.status} />}
      </div>

      {error && (
        <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700">
          {error}
        </div>
      )}

      {isMinit ? (
        <div className="mt-6 grid grid-cols-1 gap-5 lg:grid-cols-5">
          {/* Notes input */}
          <Card className="lg:col-span-3 p-5">
            <div className="flex items-center justify-between">
              <Label className="text-sm">Raw meeting notes *</Label>
              <button
                className="text-xs text-amber-600 hover:underline"
                onClick={() => setNotes(SAMPLE_NOTES)}
              >
                Insert sample notes
              </button>
            </div>
            <Textarea
              rows={14}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="e.g. Mesyuarat ahli JK kelab, tarikh, siapa hadir, apa dibincang, keputusan, siapa buat apa dan bila deadline…"
              className="mt-2 font-mono text-[13px]"
            />
            <p className="mt-1.5 text-xs text-stone-400">
              {notes.trim().length < 20
                ? `At least 20 characters (${notes.trim().length}/20).`
                : `${notes.trim().length} characters`}
            </p>

            <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <Label htmlFor="g-title" className="mb-1.5 block">Meeting title</Label>
                <Input id="g-title" value={meta.title} onChange={(e) => setMeta((m) => ({ ...m, title: e.target.value }))} />
              </div>
              <div>
                <Label htmlFor="g-chair" className="mb-1.5 block">Chairperson</Label>
                <Input id="g-chair" value={meta.chairperson} onChange={(e) => setMeta((m) => ({ ...m, chairperson: e.target.value }))} placeholder="e.g. Ahmad Faiz" />
              </div>
              <div>
                <Label htmlFor="g-date" className="mb-1.5 block">Date</Label>
                <Input id="g-date" value={meta.date} onChange={(e) => setMeta((m) => ({ ...m, date: e.target.value }))} placeholder="e.g. 2 November 2026" />
              </div>
              <div>
                <Label htmlFor="g-time" className="mb-1.5 block">Time</Label>
                <Input id="g-time" value={meta.time} onChange={(e) => setMeta((m) => ({ ...m, time: e.target.value }))} placeholder="e.g. 8.00 malam" />
              </div>
              <div className="sm:col-span-2">
                <Label htmlFor="g-venue" className="mb-1.5 block">Venue</Label>
                <Input id="g-venue" value={meta.venue} onChange={(e) => setMeta((m) => ({ ...m, venue: e.target.value }))} />
              </div>
            </div>

            <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between sm:gap-3">
              <p className="flex items-start gap-1.5 text-xs text-stone-400">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                Metadata you fill here overrides anything parsed from the notes.
              </p>
              <Button
                variant="outline"
                size="lg"
                className="min-h-[44px] shrink-0"
                disabled={generating || notes.trim().length < 20}
                onClick={async () => {
                  if (!eventId) return
                  setGenerating(true)
                  setError(null)
                  try {
                    await api.generateMinit(workspaceId, eventId, {
                      raw_notes: notes.trim(),
                      meeting_title: meta.title || undefined,
                      meeting_date: meta.date || undefined,
                      meeting_time: meta.time || undefined,
                      meeting_venue: meta.venue || undefined,
                      chairperson: meta.chairperson || undefined,
                    })
                  } catch (e) {
                    setError(e instanceof Error ? e.message : 'Generation failed.')
                  } finally {
                    setGenerating(false)
                  }
                }}
              >
                {generating ? <Spinner className="h-4 w-4" /> : <Sparkles className="h-4 w-4" />}
                {generating ? 'Drafting formal BM…' : 'Generate Minit (.docx)'}
              </Button>
            </div>
          </Card>

          {/* Explainer */}
          <div className="lg:col-span-2 space-y-4">
            <Card className="p-5">
              <Badge tone="amber">Zero-fabrication rule</Badge>
              <p className="mt-3 text-sm leading-relaxed text-stone-600">
                The drafter only uses facts present in your notes or metadata. Missing slots are
                rendered as <code className="rounded bg-stone-100 px-1 font-mono text-xs">[TIDAK DINYATAKAN]</code> —
                the renderer enforces this in code, regardless of what the model returns.
              </p>
            </Card>
            <Card className="p-5">
              <p className="text-sm font-medium text-stone-700">What you get</p>
              <ul className="mt-2 space-y-1.5 text-sm text-stone-600">
                <li>· Maklumat mesyuarat (tarikh, masa, tempat, pengerusi)</li>
                <li>· Kehadiran (nama &amp; jawatan)</li>
                <li>· Perkara dibincang — perbincangan &amp; keputusan</li>
                <li>· Tindakan susulan dengan PIC dan tamat tempoh</li>
              </ul>
              <p className="mt-3 text-xs text-stone-400">
                Downloaded as a formatted .docx you can edit in Word before submission.
              </p>
            </Card>
          </div>
        </div>
      ) : (
        <div className="mt-6 grid grid-cols-1 gap-5 md:grid-cols-2">
          {/* Paperwork export cards */}
          <Card className="p-6">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-emerald-50 text-emerald-600">
              <FileDown className="h-5 w-5" />
            </div>
            <h2 className="mt-3 font-semibold text-stone-800">Audit report export</h2>
            <p className="mt-1 text-sm text-stone-500">
              The compliance audit as a formal BM report (.docx or .pdf) with evidence appendix —
              attach it to your HEP submission.
            </p>
            <div className="mt-4 flex gap-2">
              <Button
                variant="outline"
                onClick={async () => {
                  if (!eventId) return
                  try {
                    await api.exportAudit(workspaceId, eventId, 'docx')
                  } catch (e) {
                    setError(e instanceof Error ? e.message : 'Export failed.')
                  }
                }}
              >
                <Download className="h-4 w-4" /> .docx
              </Button>
              <Button
                variant="outline"
                onClick={async () => {
                  if (!eventId) return
                  try {
                    await api.exportAudit(workspaceId, eventId, 'pdf')
                  } catch (e) {
                    setError(e instanceof Error ? e.message : 'Export failed.')
                  }
                }}
              >
                <Download className="h-4 w-4" /> .pdf
              </Button>
            </div>
          </Card>
          <Card className="p-6">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
              <Sparkles className="h-5 w-5" />
            </div>
            <h2 className="mt-3 font-semibold text-stone-800">Minit Mesyuarat</h2>
            <p className="mt-1 text-sm text-stone-500">
              Turn informal meeting notes into formal BM minutes with attendance, decisions, and
              action items.
            </p>
            <Button
              variant="outline"
              className="mt-4"
              onClick={() => eventId && navigateTo(`/events/${eventId}/generate/minit`)}
            >
              Draft Minit <ArrowLeft className="h-4 w-4 rotate-180" />
            </Button>
          </Card>
        </div>
      )}
    </div>
  )
}
