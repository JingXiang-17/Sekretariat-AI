/**
 * Audit mode landing — "Audit & Semak". One goal: pick an event and run the
 * verify -> audit -> export pipeline. Reuses the existing event flow pages
 * (documents/verify/audit) unchanged.
 */
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useDirectionalNavigate } from '../lib/navigation'
import { motion } from 'motion/react'
import { ChevronRight, FolderOpen, ShieldCheck } from 'lucide-react'
import * as api from '../lib/api'
import { useWorkspace } from '../context/WorkspaceContext'
import { Card, EmptyState, PrimaryCTA, Spinner } from '../components/ui'
import { StatusBadge } from '../components/AppLayout'
import type { EventItem } from '../lib/types'

const STAGE_LABEL: Record<string, string> = {
  CREATED: 'Start by uploading documents',
  INGESTED: 'Continue — review extracted fields',
  VERIFIED: 'Ready to run the audit',
  AUDITED: 'Audit done — export the report',
  EXPORTED: 'Exported — re-run any time',
}

export default function AuditHomePage() {
  const { workspaceId, ready } = useWorkspace()
  const { navigateTo } = useDirectionalNavigate()
  const [events, setEvents] = useState<EventItem[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!ready) return
    api
      .listEvents(workspaceId)
      .then((r) => setEvents(r.events))
      .catch((e) => setError(e instanceof Error ? e.message : 'Failed to load events.'))
  }, [ready, workspaceId])

  function resume(e: EventItem): string {
    switch (e.status) {
      case 'CREATED':
      case 'INGESTED':
        return `/events/${e.id}/documents`
      case 'VERIFIED':
        return `/events/${e.id}/audit`
      default:
        return `/events/${e.id}/audit`
    }
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      {/* 1) Clear page goal */}
      <h1 className="text-2xl font-semibold tracking-tight text-stone-900">Audit &amp; Semak</h1>
      <p className="mt-1 text-sm text-stone-500">
        Upload your Kertas Kerja and Minit Mesyuarat, verify the extracted fields, and get a
        compliance report with evidence.
      </p>

      {error && (
        <div className="mt-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2.5 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* 2) Focused workspace */}
      {events !== null && events.length === 0 ? (
        <Card className="mt-6">
          <EmptyState
            icon={<FolderOpen className="h-10 w-10" />}
            title="No events yet"
            description="Create your first event to start uploading documents."
          />
        </Card>
      ) : (
        <div className="mt-6 space-y-2.5">
          {events === null ? (
            <Card className="flex items-center justify-center gap-2 py-14 text-sm text-stone-500">
              <Spinner /> Loading events…
            </Card>
          ) : (
            events.map((e, i) => (
              <motion.div
                key={e.id}
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.18, ease: 'easeOut', delay: Math.min(i * 0.03, 0.15) }}
              >
                <Card
                  className="group cursor-pointer p-4 transition-all duration-150 hover:border-stone-400 hover:shadow-md"
                  onClick={() => navigateTo(resume(e))}
                >
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="font-medium text-stone-800">{e.title}</p>
                        <StatusBadge status={e.status} label={e.status_label} />
                      </div>
                      <p className="mt-1 text-xs text-stone-500">
                        {STAGE_LABEL[e.status] ?? ''} · {e.document_count} document
                        {e.document_count === 1 ? '' : 's'}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      <span className="hidden text-xs text-stone-400 group-hover:text-stone-600 sm:block">
                        Continue
                      </span>
                      <ChevronRight className="h-4 w-4 text-stone-400 transition-transform duration-150 group-hover:translate-x-0.5" />
                    </div>
                  </div>
                </Card>
              </motion.div>
            ))
          )}
        </div>
      )}

      {/* 3) One unmistakable primary action */}
      {events !== null && events.length > 0 && (
        <div className="mt-6 flex justify-end">
          <PrimaryCTA onClick={() => navigateTo('/events')}>
            <ShieldCheck className="h-4 w-4" /> Manage all events
          </PrimaryCTA>
        </div>
      )}
      {events !== null && events.length === 0 && (
        <div className="mt-6 flex justify-end">
          <PrimaryCTA onClick={() => navigateTo('/events')}>
            Create your first event
          </PrimaryCTA>
        </div>
      )}
      <p className="mt-4 text-xs text-stone-400">
        Want a blank template instead?{' '}
        <Link to="/create" className="font-medium text-amber-600 underline underline-offset-2 hover:text-amber-700">
          Use Jana Dokumen
        </Link>{' '}
        — no audit needed.
      </p>
    </div>
  )
}
