import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion } from 'motion/react'
import { CalendarDays, FolderOpen, MoreHorizontal, Pencil, Plus, Search, ShieldCheck, Trash2 } from 'lucide-react'
import * as api from '../lib/api'
import { useWorkspace } from '../context/WorkspaceContext'
import { StatusBadge } from '../components/AppLayout'
import { Button, Card, EmptyState, Input, Spinner, Textarea } from '../components/ui'
import { Dialog, Label } from '../components/overlays'
import { formatDateTime } from '../lib/utils'
import type { EventItem } from '../lib/types'

type Draft = { title: string; event_date: string; venue: string; description: string }

const EMPTY_DRAFT: Draft = { title: '', event_date: '', venue: '', description: '' }

export default function EventsPage() {
  const { workspaceId, ready } = useWorkspace()
  const navigate = useNavigate()
  const [events, setEvents] = useState<EventItem[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | 'awaiting' | 'ready'>('all')

  const [editorOpen, setEditorOpen] = useState(false)
  const [editing, setEditing] = useState<EventItem | null>(null)
  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT)
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<EventItem | null>(null)

  const refresh = useCallback(async () => {
    try {
      const { events } = await api.listEvents(workspaceId)
      setEvents(events)
      setLoadError(null)
    } catch (e) {
      setLoadError(e instanceof Error ? e.message : 'Failed to load events.')
    }
  }, [workspaceId])

  useEffect(() => {
    if (ready) void refresh()
  }, [ready, refresh])

  const filtered = useMemo(() => {
    if (!events) return null
    const q = query.trim().toLowerCase()
    return events.filter((e) => {
      const matchesQuery =
        !q ||
        e.title.toLowerCase().includes(q) ||
        (e.venue ?? '').toLowerCase().includes(q)
      const matchesStatus =
        statusFilter === 'all' ||
        (statusFilter === 'awaiting' && (e.status === 'CREATED' || e.status === 'INGESTED')) ||
        (statusFilter === 'ready' && stageRank(e.status) >= 2)
      return matchesQuery && matchesStatus
    })
  }, [events, query, statusFilter])

  const stats = useMemo(() => {
    if (!events) return { total: 0, awaiting: 0, ready: 0 }
    return {
      total: events.length,
      awaiting: events.filter((e) => e.status === 'INGESTED').length,
      ready: events.filter((e) => stageRank(e.status) >= 2).length,
    }
  }, [events])

  function stageRank(status: string): number {
    return ['CREATED', 'INGESTED', 'VERIFIED', 'AUDITED', 'EXPORTED'].indexOf(status)
  }

  function openCreate() {
    setEditing(null)
    setDraft(EMPTY_DRAFT)
    setFormError(null)
    setEditorOpen(true)
  }

  function openEdit(e: EventItem) {
    setEditing(e)
    setDraft({
      title: e.title,
      event_date: e.event_date ?? '',
      venue: e.venue ?? '',
      description: e.description ?? '',
    })
    setFormError(null)
    setEditorOpen(true)
  }

  async function save() {
    if (!draft.title.trim()) {
      setFormError('Event name is required.')
      return
    }
    setSaving(true)
    setFormError(null)
    try {
      if (editing) {
        await api.updateEvent(workspaceId, editing.id, draft)
      } else {
        const created = await api.createEvent(workspaceId, draft)
        setEditorOpen(false)
        navigate(`/events/${created.id}/documents`)
        return
      }
      setEditorOpen(false)
      await refresh()
    } catch (e) {
      setFormError(e instanceof Error ? e.message : 'Could not save the event.')
    } finally {
      setSaving(false)
    }
  }

  async function confirmDelete() {
    if (!deleteTarget) return
    setSaving(true)
    try {
      await api.deleteEvent(workspaceId, deleteTarget.id)
      setDeleteTarget(null)
      await refresh()
    } catch (e) {
      setFormError(e instanceof Error ? e.message : 'Delete failed.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="mx-auto max-w-6xl px-6 py-8">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-stone-900">Events</h1>
          <p className="mt-1 text-sm text-stone-500">
            Manage your club's events and their document workflows.
          </p>
        </div>
        <Button variant="default" onClick={openCreate}>
          <Plus className="h-4 w-4" /> New Event
        </Button>
      </div>

      {/* Summary cards */}
      <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
        <SummaryCard icon={<FolderOpen className="h-4 w-4" />} label="Total Events" value={stats.total} />
        <SummaryCard icon={<CalendarDays className="h-4 w-4" />} label="Awaiting Verification" value={stats.awaiting} tone="amber" />
        <SummaryCard icon={<ShieldCheck className="h-4 w-4" />} label="Ready to Generate" value={stats.ready} tone="green" />
      </div>

      {/* Search & filter */}
      <div className="mt-8 flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
        <div className="relative min-w-0 flex-1 sm:max-w-sm sm:min-w-[220px]">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-stone-400" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search events or venues…"
            className="pl-9 min-h-[44px]"
            aria-label="Search events"
          />
        </div>
        <div className="flex gap-1 rounded-lg border border-stone-200 bg-white p-1 overflow-x-auto">
          {(
            [
              ['all', 'All'],
              ['awaiting', 'Awaiting verification'],
              ['ready', 'Ready to generate'],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              onClick={() => setStatusFilter(key)}
              className={
                'whitespace-nowrap rounded-md px-2.5 py-2 text-xs font-medium transition-colors ' +
                (statusFilter === key
                  ? 'bg-stone-900 text-white'
                  : 'text-stone-500 hover:bg-stone-100')
              }
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* Table */}
      <Card className="mt-4 overflow-hidden">
        {events === null ? (
          <div className="flex items-center justify-center gap-2 py-16 text-sm text-stone-500">
            {loadError ? <span className="text-red-600">{loadError}</span> : <><Spinner /> Loading events…</>}
          </div>
        ) : filtered && filtered.length === 0 ? (
          events.length === 0 ? (
            <EmptyState
              icon={<FolderOpen className="h-10 w-10" />}
              title="No events yet"
              description="Create your first event to start uploading documents, or try the pre-loaded sample event."
              action={
                <Button variant="default" onClick={openCreate}>
                  <Plus className="h-4 w-4" /> Create your first event
                </Button>
              }
            />
          ) : (
            <EmptyState title="No events match your search" description="Try a different search term or filter." />
          )
        ) : (
          <>
            {/* Mobile: stacked cards */}
            <div className="divide-y divide-stone-100 lg:hidden">
              {filtered?.map((e) => (
                <div
                  key={e.id}
                  className="cursor-pointer px-4 py-3.5 transition-colors active:bg-amber-50/60"
                  onClick={() => navigate(`/events/${e.id}/documents`)}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-medium text-stone-800">{e.title}</p>
                      {e.venue && <p className="mt-0.5 text-xs text-stone-400">{e.venue}</p>}
                    </div>
                    <StatusBadge status={e.status} label={e.status_label} />
                  </div>
                  <div className="mt-2 flex items-center gap-4 text-xs text-stone-500">
                    <span className="tabular-nums">{e.document_count} document{e.document_count === 1 ? '' : 's'}</span>
                    <span>{formatDateTime(e.updated_at ?? e.created_at)}</span>
                  </div>
                  <div className="mt-3 flex items-center gap-2" onClick={(ev) => ev.stopPropagation()}>
                    <Button variant="outline" size="sm" className="min-h-[44px] flex-1" onClick={() => navigate(`/events/${e.id}/documents`)}>
                      Open <MoreHorizontal className="h-3.5 w-3.5" />
                    </Button>
                    <Button variant="ghost" size="icon" className="min-h-[44px] min-w-[44px] text-stone-500" onClick={() => openEdit(e)} aria-label={`Edit ${e.title}`}>
                      <Pencil className="h-4 w-4" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="icon"
                      className="min-h-[44px] min-w-[44px] text-red-500 hover:bg-red-50"
                      onClick={() => setDeleteTarget(e)}
                      aria-label={`Delete ${e.title}`}
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>

            {/* Desktop: table (unchanged) */}
            <div className="hidden overflow-x-auto nice-scroll lg:block">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-stone-200 bg-stone-50/60 text-left text-xs text-stone-500">
                    <th className="px-4 py-3 font-medium">Event</th>
                    <th className="px-4 py-3 font-medium">Documents</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3 font-medium">Updated</th>
                    <th className="px-4 py-3 font-medium text-right">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered?.map((e) => (
                    <tr
                      key={e.id}
                      className="group cursor-pointer border-b border-stone-100 transition-colors last:border-0 hover:bg-amber-50/40"
                      onClick={() => navigate(`/events/${e.id}/documents`)}
                    >
                      <td className="px-4 py-3.5">
                        <p className="font-medium text-stone-800">{e.title}</p>
                        {e.venue && <p className="mt-0.5 text-xs text-stone-400">{e.venue}</p>}
                      </td>
                      <td className="px-4 py-3.5">
                        <span className="tabular-nums text-stone-600">{e.document_count}</span>
                      </td>
                      <td className="px-4 py-3.5">
                        <StatusBadge status={e.status} label={e.status_label} />
                      </td>
                      <td className="px-4 py-3.5 text-stone-500">{formatDateTime(e.updated_at ?? e.created_at)}</td>
                      <td className="px-4 py-3.5 text-right" onClick={(ev) => ev.stopPropagation()}>
                        <div className="flex items-center justify-end gap-1 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
                          <Button variant="ghost" size="icon" onClick={() => openEdit(e)} aria-label={`Edit ${e.title}`}>
                            <Pencil className="h-4 w-4" />
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            className="text-red-500 hover:bg-red-50"
                            onClick={() => setDeleteTarget(e)}
                            aria-label={`Delete ${e.title}`}
                          >
                            <Trash2 className="h-4 w-4" />
                          </Button>
                          <Button variant="outline" size="sm" onClick={() => navigate(`/events/${e.id}/documents`)}>
                            Open <MoreHorizontal className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Card>

      {/* Create / edit dialog */}
      <Dialog
        open={editorOpen}
        onClose={() => setEditorOpen(false)}
        title={editing ? 'Edit event' : 'New event'}
        wide
      >
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            void save()
          }}
        >
          <div>
            <Label htmlFor="ev-title" className="mb-1.5 block">Event name *</Label>
            <Input
              id="ev-title"
              value={draft.title}
              onChange={(e) => setDraft((d) => ({ ...d, title: e.target.value }))}
              placeholder="e.g. Forum Kerjaya Graduan 2027"
              autoFocus
            />
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <Label htmlFor="ev-date" className="mb-1.5 block">Event date</Label>
              <Input
                id="ev-date"
                value={draft.event_date}
                onChange={(e) => setDraft((d) => ({ ...d, event_date: e.target.value }))}
                placeholder="e.g. 10 Mac 2027"
              />
            </div>
            <div>
              <Label htmlFor="ev-venue" className="mb-1.5 block">Venue</Label>
              <Input
                id="ev-venue"
                value={draft.venue}
                onChange={(e) => setDraft((d) => ({ ...d, venue: e.target.value }))}
                placeholder="e.g. Dewan Tunku Canselor"
              />
            </div>
          </div>
          <div>
            <Label htmlFor="ev-desc" className="mb-1.5 block">Description (optional)</Label>
            <Textarea
              id="ev-desc"
              rows={3}
              value={draft.description}
              onChange={(e) => setDraft((d) => ({ ...d, description: e.target.value }))}
              placeholder="What is this event about?"
            />
          </div>
          {formError && <p className="text-xs text-red-600">{formError}</p>}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={() => setEditorOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={saving}>
              {saving ? 'Saving…' : editing ? 'Save changes' : 'Create event'}
            </Button>
          </div>
        </form>
      </Dialog>

      {/* Delete confirmation */}
      <Dialog
        open={deleteTarget !== null}
        onClose={() => setDeleteTarget(null)}
        title="Delete this event?"
        description={
          deleteTarget
            ? `"${deleteTarget.title}" and its ${deleteTarget.document_count} uploaded document(s), extracted fields, and audit findings will be permanently removed.`
            : ''
        }
        footer={
          <>
            <Button variant="outline" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
            <Button variant="danger" onClick={() => void confirmDelete()} disabled={saving}>
              {saving ? 'Deleting…' : 'Delete event'}
            </Button>
          </>
        }
      />
    </div>
  )
}

function SummaryCard({
  icon,
  label,
  value,
  tone = 'neutral',
}: {
  icon: React.ReactNode
  label: string
  value: number
  tone?: 'neutral' | 'amber' | 'green'
}) {
  const iconTone =
    tone === 'amber'
      ? 'bg-amber-50 text-amber-600'
      : tone === 'green'
        ? 'bg-emerald-50 text-emerald-600'
        : 'bg-stone-100 text-stone-600'
  return (
    <motion.div
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      className="flex items-center gap-4 rounded-xl border border-stone-200 bg-white p-4 shadow-sm"
    >
      <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg ${iconTone}`}>
        {icon}
      </div>
      <div>
        <p className="text-2xl font-semibold tabular-nums text-stone-900">{value}</p>
        <p className="text-xs text-stone-500">{label}</p>
      </div>
    </motion.div>
  )
}
