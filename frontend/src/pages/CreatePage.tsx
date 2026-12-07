/**
 * Create mode — standalone template-driven document generator (Jana Dokumen).
 * Pick a template -> fill/auto-extract fields -> preview & download directly,
 * with no forced audit workflow. Uses the existing backend endpoints behind
 * the scenes (events + generate-minit / generate-paperwork).
 */
import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { AnimatePresence, motion } from 'motion/react'
import {
  ArrowRight,
  ChevronRight,
  Download,
  FileText,
  Layers,
  Info,
  Lock,
  NotebookPen,
  ScrollText,
  Sparkles,
} from 'lucide-react'
import * as api from '../lib/api'
import { useWorkspace } from '../context/WorkspaceContext'
import { Badge, Button, Card, Input, PrimaryCTA, Spinner, Textarea } from '../components/ui'
import { UploadDropzone } from '../components/upload'
import { Label } from '../components/overlays'
import { cn } from '../lib/utils'
import type { EventItem } from '../lib/types'

type TemplateId = 'other' | 'kertas_kerja' | 'minit'

const TEMPLATES: {
  id: TemplateId
  name: string
  desc: string
  icon: React.ReactNode
  auditFirst?: boolean
}[] = [
  {
    id: 'minit',
    name: 'Minit Mesyuarat',
    desc: 'Turn informal meeting notes into formal BM minutes — attendance, decisions, action items.',
    icon: <NotebookPen className="h-5 w-5" />,
  },
  {
    id: 'kertas_kerja',
    name: 'Kertas Kerja',
    desc: 'Event paper summary from verified data: program info, budget table, AJK list.',
    icon: <ScrollText className="h-5 w-5" />,
    auditFirst: true,
  },
  {
    id: 'other',
    name: 'Other Documents',
    desc: 'Borang 8, Borang 2, Kertas Kerja, and any other borang — upload your templates and data; the system classifies and orders them.',
    icon: <Layers className="h-5 w-5" />,
    auditFirst: true,
  },
]

const SAMPLE_NOTES = `Mesyuarat JK Kelab Catur UM - 2 Nov 2026, 8pm di DK A FCSK.
Hadir: Faiz (pengerusi), Izzah (setiausaha), Wei Jian (bendahari), Aina.
1. Bajet kejohanan - Wei Jian kata jumlah approved RM750 tapi line items added up RM780. JK decide trim makanan to RM350 supaya match RM750 total. Izzah to update budget tracker by 7 Nov.
2. Venue - confirm Dewan Kuliah A ok untuk 14-15 Nov. Aina will book via HEP portal before 10 Nov.
3. Cenderahati - Faiz survey medal price, max RM400. Submit quotation by 5 Nov.
4. Perkara lain: perlu borang 8 untuk pinjaman PA system.`

export default function CreatePage() {
  const { workspaceId, ready } = useWorkspace()
  const navigate = useNavigate()

  // step 1 = pick, step 2 = fill, step 3 = download
  const [step, setStep] = useState<1 | 2 | 3>(1)
  // step transition direction: entering a deeper step slides from the right,
  // going back slides from the left — always opposite of the previous action
  const [stepDir, setStepDir] = useState<'forward' | 'back'>('forward')
  function goStep(next: 1 | 2 | 3, back: boolean) {
    setStepDir(back ? 'back' : 'forward')
    setStep(next)
  }
  const [template, setTemplate] = useState<TemplateId | null>(null)
  const [events, setEvents] = useState<EventItem[] | null>(null)
  const [eventId, setEventId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)

  // minit fields
  const [notes, setNotes] = useState('')
  const [meta, setMeta] = useState({ title: '', date: '', time: '', venue: '', chairperson: '' })

  // 'other' flow: separate template + data uploads, many-to-many
  const [otherTemplates, setOtherTemplates] = useState<File[]>([])
  const [otherData, setOtherData] = useState<File[]>([])
  const [otherEventId, setOtherEventId] = useState<string | null>(null)
  const [otherUploading, setOtherUploading] = useState<'templates' | 'data' | null>(null)

  useEffect(() => {
    if (!ready) return
    api
      .listEvents(workspaceId)
      .then((r) => setEvents(r.events))
      .catch((e) => setError(e instanceof Error ? e.message : 'Failed to load events.'))
  }, [ready, workspaceId])

  const selected = TEMPLATES.find((t) => t.id === template) ?? null
  const event = events?.find((e) => e.id === eventId) ?? null
  const eventVerified = event ? ['VERIFIED', 'AUDITED', 'EXPORTED'].includes(event.status) : false

  function pick(id: TemplateId) {
    setTemplate(id)
    setError(null)
    setNotice(null)
    goStep(2, false)
  }

  function chooseEvent(id: string) {
    setEventId(id)
    // preload known metadata for minit convenience
    const e = events?.find((x) => x.id === id)
    if (e) {
      setMeta((m) => ({
        ...m,
        title: m.title || e.title.replace(/\s*\(Sample\)\s*$/i, ''),
        date: m.date || e.event_date || '',
        venue: m.venue || e.venue || '',
      }))
    }
  }

  /** 'Other Documents' flow: upload templates and data docs into one working
   *  event (many-to-many). The classifier labels each file (Borang 8, Borang 2,
   *  etc.) and generation orders them by type — the user never orders anything. */
  async function uploadOtherFiles(kind: 'templates' | 'data', files: File[]) {
    if (files.length === 0) return
    setOtherUploading(kind)
    setError(null)
    try {
      let eid = otherEventId
      if (!eid) {
        const created = await api.createEvent(workspaceId, {
          title: 'Jana — Other Documents',
          description: 'Working event for the Other Documents generator.',
        })
        eid = created.id
        setOtherEventId(eid)
      }
      await api.uploadDocuments(workspaceId, eid, files)
      if (kind === 'templates') {
        setOtherTemplates((prev) => [...prev, ...files])
      } else {
        setOtherData((prev) => [...prev, ...files])
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Upload failed.')
    } finally {
      setOtherUploading(null)
    }
  }

  /** #8: upload an existing document as the template's data source. Creates a
   * throwaway event behind the scenes, uploads, and auto-selects it. */
  const [uploadingTemplate, setUploadingTemplate] = useState(false)
  async function uploadAsTemplate(files: File[]) {
    if (files.length === 0) return
    setUploadingTemplate(true)
    setError(null)
    try {
      const name = files[0].name.replace(/\.(docx|pdf)$/i, '').slice(0, 80)
      const created = await api.createEvent(workspaceId, {
        title: name || 'Generated document',
        description: `Created from template upload in Jana Dokumen (${selected?.name ?? 'template'}).`,
      })
      await api.uploadDocuments(workspaceId, created.id, files)
      await api.verifyEvent(workspaceId, created.id)
      const r = await api.listEvents(workspaceId)
      setEvents(r.events)
      setEventId(created.id)
      const e = r.events.find((x) => x.id === created.id)
      if (e) {
        setMeta((m) => ({
          ...m,
          title: m.title || e.title.replace(/\s*\(Sample\)\s*$/i, ''),
          date: m.date || e.event_date || '',
          venue: m.venue || e.venue || '',
        }))
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Template upload failed.')
    } finally {
      setUploadingTemplate(false)
    }
  }

  const canGenerate =
    template === 'minit'
      ? Boolean(eventId) && notes.trim().length >= 20
      : template === 'other'
        ? Boolean(otherEventId) && (otherData.length > 0 || notes.trim().length >= 20)
        : Boolean(eventId)

  const generate = useCallback(async () => {
    const activeEventId = template === 'other' ? otherEventId : eventId
    if (!activeEventId || !template) return
    setBusy(true)
    setError(null)
    try {
      if (template === 'other') {
        await api.generateMulti(workspaceId, activeEventId, notes.trim() || undefined)
      } else if (template === 'minit') {
        await api.generateMinit(workspaceId, activeEventId, {
          raw_notes: notes.trim(),
          meeting_title: meta.title || undefined,
          meeting_date: meta.date || undefined,
          meeting_time: meta.time || undefined,
          meeting_venue: meta.venue || undefined,
          chairperson: meta.chairperson || undefined,
        })
      } else {
        await api.generatePaperwork(workspaceId, activeEventId)
      }
      goStep(3, false)
    } catch (e) {
      const msg = e instanceof Error ? e.message : 'Generation failed.'
      if (msg.includes('VERIFIED') || msg.includes('verified')) {
        setNotice('This event needs its fields verified first — the document is generated from verified data only.')
      } else {
        setError(msg)
      }
    } finally {
      setBusy(false)
    }
  }, [eventId, template, workspaceId, notes, meta, otherEventId, otherTemplates.length, otherData.length])

  function reset() {
    goStep(1, true)
    setTemplate(null)
    setEventId(null)
    setOtherTemplates([])
    setOtherData([])
    setOtherEventId(null)
    setNotes('')
    setMeta({ title: '', date: '', time: '', venue: '', chairperson: '' })
    setError(null)
    setNotice(null)
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      {/* 1) Clear page goal */}
      <h1 className="text-2xl font-semibold tracking-tight text-stone-900">Jana Dokumen</h1>
      <p className="mt-1 text-sm text-stone-500">
        Pick a club template, fill in the facts, download a formal BM document. No audit needed.
      </p>

      {error && (
        <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700">
          {error}
        </div>
      )}

      <AnimatePresence mode="wait" initial={false}>
        {/* 2) Focused workspace */}
        {step === 1 && (
          <motion.div
            key="pick"
            initial={{ opacity: 0, x: stepDir === 'forward' ? 16 : -16 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: stepDir === 'forward' ? -16 : 16 }}
            transition={{ duration: 0.18, ease: 'easeOut' }}
            className="mt-6"
          >
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {TEMPLATES.map((t) => (
                <Card
                  key={t.id}
                  className="group cursor-pointer p-5 transition-all duration-150 hover:border-amber-300 hover:shadow-md active:scale-[0.98] active:shadow-none"
                  onClick={() => pick(t.id)}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div
                      className={cn(
                        'flex h-10 w-10 shrink-0 items-center justify-center rounded-lg',
                        t.id === 'minit' ? 'bg-stone-100 text-stone-700' : 'bg-stone-100 text-stone-600',
                      )}
                    >
                      {t.icon}
                    </div>
                    {t.auditFirst && (
                      <Badge tone="neutral" className="shrink-0">
                        Uses verified data
                      </Badge>
                    )}
                  </div>
                  <h2 className="mt-3 font-semibold text-stone-800">{t.name}</h2>
                  <p className="mt-1 text-sm text-stone-500">{t.desc}</p>
                </Card>
              ))}
            </div>
          </motion.div>
        )}

        {step === 2 && selected && template === 'other' && (
          <motion.div
            key="fill-other"
            initial={{ opacity: 0, x: stepDir === 'forward' ? 16 : -16 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: stepDir === 'forward' ? -16 : 16 }}
            transition={{ duration: 0.18, ease: 'easeOut' }}
            className="mt-6"
          >
            <button
              className="flex items-center gap-1 text-xs text-stone-500 hover:text-stone-800"
              onClick={() => goStep(1, true)}
            >
              <ChevronRight className="h-3 w-3 rotate-180" /> Change template
            </button>

            <Card className="mt-3 p-5">
              <Label className="text-sm">1 · Upload your document templates</Label>
              <p className="mt-1 text-xs text-stone-400">
                Any Borang 8, Borang 2, or other borang — as many as you need. The AI
                classifies each one automatically; you never label anything.
              </p>
              <div className="mt-2">
                <UploadDropzone
                  aria-label="Upload document templates"
                  accept=".docx,.pdf"
                  uploading={otherUploading === 'templates'}
                  hint={
                    <p className="text-sm font-medium text-stone-700">
                      Drop templates here (Borang 8, Borang 2, …) —{' '}
                      <span className="text-stone-900 underline decoration-stone-300 underline-offset-2">browse</span>
                    </p>
                  }
                  onFiles={(files) => void uploadOtherFiles('templates', files)}
                />
              </div>
              {otherTemplates.length > 0 && (
                <ul className="mt-2 space-y-1">
                  {otherTemplates.map((f) => (
                    <li key={f.name} className="flex items-center gap-1.5 text-xs text-stone-500">
                      <FileText className="h-3 w-3 shrink-0" /> {f.name}
                    </li>
                  ))}
                </ul>
              )}

              <div className="mt-5">
                <Label className="text-sm">2 · Upload your project data</Label>
                <p className="mt-1 text-xs text-stone-400">
                  Existing documents about the current project — Kertas Kerja, budget
                  trackers, minutes, anything. Same many-to-many flow; the system
                  matches data to templates and orders everything by document type.
                </p>
                <div className="mt-2">
                  <UploadDropzone
                    aria-label="Upload project data documents"
                    accept=".docx,.pdf"
                    uploading={otherUploading === 'data'}
                    hint={
                      <p className="text-sm font-medium text-stone-700">
                        Drop project documents here —{' '}
                        <span className="text-stone-900 underline decoration-stone-300 underline-offset-2">browse</span>
                      </p>
                    }
                    onFiles={(files) => void uploadOtherFiles('data', files)}
                  />
                </div>
                {otherData.length > 0 && (
                  <ul className="mt-2 space-y-1">
                    {otherData.map((f) => (
                      <li key={f.name} className="flex items-center gap-1.5 text-xs text-stone-500">
                        <FileText className="h-3 w-3 shrink-0" /> {f.name}
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="mt-5">
                <div className="flex items-center justify-between">
                  <Label className="text-sm">3 · Or type your notes (optional)</Label>
                  <button className="text-xs text-stone-500 hover:text-stone-900" onClick={() => setNotes(SAMPLE_NOTES)}>
                    Insert sample notes
                  </button>
                </div>
                <Textarea
                  rows={7}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Anything else the generated document should cover — mixed BM/English/Manglish is fine."
                  className="mt-2 font-mono text-[13px]"
                />
              </div>

              {notice && (
                <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-700">
                  {notice}
                </div>
              )}
            </Card>

            {/* One unmistakable primary action */}
            <div className="mt-5 flex justify-end">
              <PrimaryCTA onClick={() => void generate()} disabled={!canGenerate || busy}>
                {busy ? <Spinner className="h-4 w-4" /> : <Sparkles className="h-4 w-4" />}
                {busy ? 'Generating…' : 'Generate documents (.docx)'}
              </PrimaryCTA>
            </div>
          </motion.div>
        )}

        {step === 2 && selected && template !== 'other' && (
          <motion.div
            key="fill"
            initial={{ opacity: 0, x: stepDir === 'forward' ? 16 : -16 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: stepDir === 'forward' ? -16 : 16 }}
            transition={{ duration: 0.18, ease: 'easeOut' }}
            className="mt-6"
          >
            <button
              className="flex items-center gap-1 text-xs text-stone-500 hover:text-stone-800"
              onClick={() => goStep(1, true)}
            >
              <ChevronRight className="h-3 w-3 rotate-180" /> Change template
            </button>

            <Card className="mt-3 p-5">
              {/* Source picker */}
              <Label className="text-sm">1 · Choose a data source (optional)</Label>
              <p className="mt-1 text-xs text-stone-400">
                {selected.auditFirst
                  ? 'This template is filled from an event\u2019s verified fields. Pick the event, or create one in Audit mode first.'
                  : 'Link an event to prefill metadata, or just type below.'}
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                {events === null ? (
                  <Spinner />
                ) : events.length === 0 ? (
                  <p className="text-xs text-stone-400">No events yet.</p>
                ) : (
                  events.slice(0, 6).map((e) => (
                    <button
                      key={e.id}
                      onClick={() => chooseEvent(e.id)}
                      className={cn(
                        'relative rounded-lg border px-3 py-2 text-xs font-medium transition-colors duration-150 min-h-[36px]',
                        eventId === e.id
                          ? 'border-stone-900 bg-stone-900 text-white'
                          : 'border-stone-200 bg-white text-stone-600 hover:border-stone-400',
                      )}
                    >
                      <span className="inline-flex items-center gap-1.5 max-w-[220px] truncate">
                        {e.title}
                      </span>
                    </button>
                  ))
                )}
              </div>

              {/* #8: upload an existing document as template source */}
              <div className="mt-3">
                <UploadDropzone
                  aria-label={`Upload a ${selected.name} file`}
                  accept=".docx,.pdf"
                  uploading={uploadingTemplate}
                  hint={
                    <p className="text-sm font-medium text-stone-700">
                      Or upload your existing {selected.name} file —{' '}
                      <span className="text-stone-900 underline decoration-stone-300 underline-offset-2">browse</span>
                    </p>
                  }
                  onFiles={(files) => void uploadAsTemplate(files)}
                />
                <p className="mt-1 text-[11px] text-stone-400">
                  The file&apos;s extracted fields become the data source. The system detects the
                  document type automatically — labels like Borang 2 / Borang 8 are just output
                  templates, any matching upload works.
                </p>
              </div>

              {event && !eventVerified && selected.auditFirst && (
                <p className="mt-2 flex items-center gap-1.5 text-xs text-amber-600">
                  <Lock className="h-3.5 w-3.5" /> This event isn&apos;t verified yet — verify it in Audit
                  mode so its fields can be used.
                </p>
              )}

              {/* Fill section */}
              {template === 'minit' ? (
                <div className="mt-5">
                  <div className="flex items-center justify-between">
                    <Label className="text-sm">2 · Raw meeting notes *</Label>
                    <button className="text-xs text-stone-500 hover:text-stone-900" onClick={() => setNotes(SAMPLE_NOTES)}>
                      Insert sample notes
                    </button>
                  </div>
                  <Textarea
                    rows={12}
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="e.g. Mesyuarat ahli JK kelab, tarikh, siapa hadir, apa dibincang, keputusan, siapa buat apa dan bila deadline…"
                    className="mt-2 min-h-[44px] font-mono text-[13px]"
                  />
                  <p className="mt-1.5 text-xs text-stone-400">
                    {notes.trim().length < 20
                      ? `At least 20 characters (${notes.trim().length}/20).`
                      : `${notes.trim().length} characters`}
                  </p>
                  <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <Label htmlFor="c-title" className="mb-1.5 block">Meeting title</Label>
                      <Input id="c-title" value={meta.title} onChange={(e) => setMeta((m) => ({ ...m, title: e.target.value }))} />
                    </div>
                    <div>
                      <Label htmlFor="c-chair" className="mb-1.5 block">Chairperson</Label>
                      <Input id="c-chair" value={meta.chairperson} onChange={(e) => setMeta((m) => ({ ...m, chairperson: e.target.value }))} placeholder="e.g. Ahmad Faiz" />
                    </div>
                    <div>
                      <Label htmlFor="c-date" className="mb-1.5 block">Date</Label>
                      <Input id="c-date" value={meta.date} onChange={(e) => setMeta((m) => ({ ...m, date: e.target.value }))} placeholder="e.g. 2 November 2026" />
                    </div>
                    <div>
                      <Label htmlFor="c-time" className="mb-1.5 block">Time</Label>
                      <Input id="c-time" value={meta.time} onChange={(e) => setMeta((m) => ({ ...m, time: e.target.value }))} placeholder="e.g. 8.00 malam" />
                    </div>
                    <div className="sm:col-span-2">
                      <Label htmlFor="c-venue" className="mb-1.5 block">Venue</Label>
                      <Input id="c-venue" value={meta.venue} onChange={(e) => setMeta((m) => ({ ...m, venue: e.target.value }))} />
                    </div>
                  </div>
                </div>
              ) : (
                <div className="mt-5 flex items-start gap-1.5 text-xs text-stone-500">
                  <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  <p>
                    {selected.name} is generated from the event&apos;s verified fields (program info,
                    budget table, AJK list). Anything missing renders as{' '}
                    <code className="rounded bg-stone-100 px-1 font-mono">[TIDAK DINYATAKAN]</code> — never
                    invented.
                  </p>
                </div>
              )}

              {notice && (
                <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-sm text-amber-700">
                  {notice}
                  <button
                    className="mt-1 block text-xs font-medium text-amber-800 underline underline-offset-2"
                    onClick={() => eventId && navigate(`/events/${eventId}/verify`)}
                  >
                    Go to Verify for this event
                  </button>
                </div>
              )}
            </Card>

            {/* 3) One unmistakable primary action */}
            <div className="mt-5 flex justify-end">
              <PrimaryCTA onClick={() => void generate()} disabled={!canGenerate || busy}>
                {busy ? <Spinner className="h-4 w-4" /> : <Sparkles className="h-4 w-4" />}
                {busy
                  ? 'Generating…'
                  : template === 'minit'
                    ? 'Generate Minit (.docx)'
                    : `Generate ${selected.name} (.docx)`}
              </PrimaryCTA>
            </div>
          </motion.div>
        )}

        {step === 3 && (
          <motion.div
            key="done"
            initial={{ opacity: 0, x: stepDir === 'forward' ? 16 : -16 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: stepDir === 'forward' ? -16 : 16 }}
            transition={{ duration: 0.18, ease: 'easeOut' }}
            className="mt-6"
          >
            <Card className="p-8 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-emerald-50 text-emerald-600">
                <Download className="h-6 w-6" />
              </div>
              <h2 className="mt-3 font-semibold text-stone-800">Your document is downloaded</h2>
              <p className="mx-auto mt-1 max-w-sm text-sm text-stone-500">
                Check your downloads folder. The file is a formatted .docx you can edit in Word before
                submission.
              </p>
              <div className="mt-5 flex flex-col items-center justify-center gap-2 sm:flex-row">
                <Button variant="outline" onClick={() => goStep(2, true)}>
                  Generate another
                </Button>
                <PrimaryCTA onClick={reset}>
                  New document <ArrowRight className="h-4 w-4" />
                </PrimaryCTA>
              </div>
            </Card>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
