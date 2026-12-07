import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { motion } from 'motion/react'
import {
  ChevronRight,
  FileText,
  FolderOpen,
  HelpCircle,
  KeyRound,
  LayoutDashboard,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  PenLine,
  Pencil,
  ShieldCheck,
  X,
} from 'lucide-react'
import { cn } from '../lib/utils'
import { SIDEBAR_KEY, useWorkspace } from '../context/WorkspaceContext'
import { Sheet, Tooltip } from './overlays'
import { Badge, Button } from './ui'
import type { EventItem } from '../lib/types'
import * as api from '../lib/api'

const STAGE_ORDER = ['CREATED', 'INGESTED', 'VERIFIED', 'AUDITED', 'EXPORTED'] as const


export function stageIndex(status: string): number {
  const i = STAGE_ORDER.indexOf(status as (typeof STAGE_ORDER)[number])
  return i < 0 ? 0 : i
}

/** Stages 3 and 4 unlock only once the event is VERIFIED (gate rule). */
export function auditUnlocked(status: string): boolean {
  return stageIndex(status) >= stageIndex('VERIFIED')
}

interface SidebarProps {
  collapsed: boolean
  onToggle: () => void
  event: EventItem | null
  onNavigate?: () => void
}

function SidebarNav({ collapsed, onToggle, event, onNavigate }: SidebarProps) {
  const navigate = useNavigate()
  const eid = event?.id

  const item = (
    to: string,
    icon: React.ReactNode,
    label: string,
    { disabled = false, sub = false }: { disabled?: boolean; sub?: boolean } = {},
  ) => {
    const link = (
      <NavLink
        to={to}
        tabIndex={collapsed ? -1 : 0}
        aria-disabled={disabled}
        onClick={(e) => {
          if (disabled) e.preventDefault()
          else onNavigate?.()
        }}
        className={({ isActive }) =>
          cn(
            'flex items-center gap-2.5 rounded-lg text-[13px] transition-colors',
            collapsed ? 'h-10 w-10 justify-center mx-auto' : 'px-3 h-9',
            sub && !collapsed && 'pl-9 h-8 text-[12.5px]',            disabled
              ? 'text-stone-500/50 cursor-not-allowed'
              : isActive
                ? 'bg-stone-800 text-white'
                : 'text-stone-300 hover:bg-stone-800/60 hover:text-white',
            !collapsed && 'min-h-[44px]',
          )
        }
      >
        {icon}
        {!collapsed && <span className="truncate">{label}</span>}
      </NavLink>
    )
    if (collapsed)
      return (
        <Tooltip label={label} key={to} className="block">
          {link}
        </Tooltip>
      )
    return <div key={to}>{link}</div>
  }

  return (
    <div className="flex h-full flex-col bg-stone-900 text-stone-200">
      {/* Branding */}
      <div className={cn('flex items-center gap-2.5 px-4 pt-5 pb-4', collapsed && 'justify-center px-2')}>
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-amber-500 font-serif text-lg font-bold text-stone-900 shadow">
          S
        </div>
        {!collapsed && (
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-white">Sekretariat AI</p>
            <p className="truncate text-[11px] text-stone-400">Club paperwork, verified.</p>
          </div>
        )}
      </div>

      <nav className="flex-1 overflow-y-auto nice-scroll px-3 pb-4 space-y-6">
        {/* GLOBAL */}
        {!collapsed && <SectionLabel>Global</SectionLabel>}
        {item('/events', <LayoutDashboard className="h-4 w-4 shrink-0" />, 'Events')}

        {/* CURRENT EVENT */}
        {!collapsed && <SectionLabel>Current Event</SectionLabel>}
        {eid ? (
          <>
            {!collapsed && (
              <div className="mx-3 mb-2 rounded-lg border border-stone-700/70 bg-stone-800/50 p-3">
                <div className="flex items-center gap-2">
                  <FolderOpen className="h-3.5 w-3.5 shrink-0 text-amber-400" />
                  <p className="truncate text-xs font-medium text-stone-100" title={event!.title}>
                    {event!.title}
                  </p>
                </div>
                <button
                  onClick={() => {
                    navigate('/events')
                    onNavigate?.()
                  }}
                  className="mt-1.5 flex items-center gap-1 text-[10.5px] text-stone-400 hover:text-amber-300"
                >
                  <X className="h-3 w-3" /> Switch event
                </button>
              </div>
            )}
            {collapsed && (
              <div className="mx-auto my-1 h-px w-8 bg-stone-700" aria-hidden />
            )}
            {item(`/events/${eid}/documents`, <FileText className="h-4 w-4 shrink-0" />, 'Documents')}
            {item(`/events/${eid}/verify`, <Pencil className="h-4 w-4 shrink-0" />, 'Verify')}
            {item(`/events/${eid}/audit`, <ShieldCheck className="h-4 w-4 shrink-0" />, 'Audit', {
              disabled: !auditUnlocked(event!.status),
            })}
            {!collapsed ? (
              <div className={cn('pl-3 space-y-0.5', !auditUnlocked(event!.status) && 'opacity-40')}>
                <p className="px-3 pt-2 pb-1 text-[10px] font-medium uppercase tracking-wider text-stone-500">
                  Generate
                </p>
                {item(`/events/${eid}/generate/minit`, <PenLine className="h-3.5 w-3.5 shrink-0" />, 'Minit Mesyuarat', { sub: true })}
                {item(`/events/${eid}/generate/paperwork`, <FileText className="h-3.5 w-3.5 shrink-0" />, 'Paperwork', { sub: true, disabled: !auditUnlocked(event!.status) })}
              </div>
            ) : (
              item(`/events/${eid}/generate/minit`, <PenLine className="h-4 w-4 shrink-0" />, 'Generate — Minit Mesyuarat')
            )}
          </>
        ) : (
          <div className={cn('rounded-lg border border-dashed border-stone-700 text-xs text-stone-500', collapsed ? 'mx-1 p-2' : 'm-1 p-3')}>
            {!collapsed && 'Open an event to see its workflow.'}
          </div>
        )}
      </nav>

      {/* BOTTOM */}
      <div className="border-t border-stone-800 px-3 py-3 space-y-1">
        {item(
          '/recovery',
          <KeyRound className="h-4 w-4 shrink-0" />,
          'Recovery Code',
        )}
        {item('/help', <HelpCircle className="h-4 w-4 shrink-0" />, 'Help & Templates')}
      </div>

      {/* Collapse toggle */}
      <button
        onClick={onToggle}
        className={cn(
          'group absolute top-16 -right-3 z-20 hidden lg:flex h-6 w-6 items-center justify-center',
          'rounded-full border border-stone-300 bg-white text-stone-500 shadow-sm',
          'hover:text-stone-900 hover:border-stone-400',
        )}
        aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
      >
        {collapsed ? (
          <PanelLeftOpen className="h-3.5 w-3.5" />
        ) : (
          <PanelLeftClose className="h-3.5 w-3.5" />
        )}
      </button>
    </div>
  )
}

function SectionLabel({ children }: { children: React.ReactNode }) {
  return (
    <p className="px-3 pt-2 pb-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-stone-500">
      {children}
    </p>
  )
}

// ---------- Layout ----------

export function AppLayout() {
  const { pathname } = useLocation()
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem(SIDEBAR_KEY) === 'true'
    } catch {
      return false
    }
  })
  const [mobileOpen, setMobileOpen] = useState(false)
  const [event, setEvent] = useState<EventItem | null>(null)

  const eventId = useMemo(() => {
    const m = pathname.match(/^\/events\/([^/]+)/)
    return m?.[1] ?? null
  }, [pathname])

  const toggle = useCallback(() => {
    setCollapsed((c) => {
      try {
        localStorage.setItem(SIDEBAR_KEY, String(!c))
      } catch {
        /* private browsing */
      }
      return !c
    })
  }, [])

  // Ctrl/Cmd + B toggles the sidebar
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b') {
        e.preventDefault()
        toggle()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [toggle])

  // Auto-collapse when entering the Verify page (wider workspace there)
  const isVerify = Boolean(pathname.match(/^\/events\/[^/]+\/verify/))
  const wasVerify = useRef(false)
  useEffect(() => {
    if (isVerify && !wasVerify.current) {
      setCollapsed(true)
    }
    wasVerify.current = isVerify
  }, [isVerify])

  // Load the current event for the sidebar header
  const { workspaceId, ready } = useWorkspace()
  useEffect(() => {
    if (!eventId || !ready) {
      if (!eventId) setEvent(null)
      return
    }
    let cancelled = false
    api
      .getEventOverview(workspaceId, eventId)
      .then((o) => {
        if (!cancelled) setEvent(o.event)
      })
      .catch(() => {
        if (!cancelled) setEvent(null)
      })
    return () => {
      cancelled = true
    }
  }, [workspaceId, eventId, pathname, ready])

  return (
    <div className="flex h-full">
      {/* Desktop sidebar */}
      <motion.aside
        className="relative hidden lg:block shrink-0"
        animate={{ width: collapsed ? 72 : 260 }}
        transition={{ duration: 0.2, ease: 'easeInOut' }}
      >
        <SidebarNav collapsed={collapsed} onToggle={toggle} event={event} />
      </motion.aside>

      {/* Mobile top bar + drawer */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-stone-200 bg-white px-4 py-2.5 lg:hidden">
          <Button variant="ghost" size="icon" onClick={() => setMobileOpen(true)} aria-label="Open menu">
            <Menu className="h-5 w-5" />
          </Button>
          <div className="flex items-center gap-2">
            <div className="flex h-7 w-7 items-center justify-center rounded-md bg-amber-500 font-serif text-sm font-bold text-stone-900">
              S
            </div>
            <span className="text-sm font-semibold">Sekretariat AI</span>
          </div>
        </header>

        <main className="min-w-0 flex-1 overflow-x-hidden overflow-y-auto nice-scroll">
          <Outlet />
        </main>
      </div>

      <Sheet open={mobileOpen} onClose={() => setMobileOpen(false)} label="Navigation">
        <SidebarNav
          collapsed={false}
          onToggle={() => setMobileOpen(false)}
          event={event}
          onNavigate={() => setMobileOpen(false)}
        />
      </Sheet>
    </div>
  )
}

// ---------- Workflow stepper (shared by event pages) ----------

export function WorkflowStepper({ eventId, status }: { eventId: string; status: string }) {
  const current = pathnameStage()
  const idx = stageIndex(status)
  const stages = [
    { key: 'documents', label: 'Documents', to: `/events/${eventId}/documents`, done: idx >= 1 },
    { key: 'verify', label: 'Verify', to: `/events/${eventId}/verify`, done: idx >= 2 },
    {
      key: 'audit',
      label: 'Audit',
      to: auditUnlocked(status) ? `/events/${eventId}/audit` : '#',
      done: idx >= 3,
      locked: !auditUnlocked(status),
    },
    {
      key: 'generate',
      label: 'Generate',
      to: auditUnlocked(status) ? `/events/${eventId}/generate/minit` : '#',
      done: idx >= 4,
      locked: !auditUnlocked(status),
    },
  ]
  const currentIdx = stages.findIndex((s) => s.key === current)

  function pathnameStage(): string {
    const m = window.location.pathname.match(/\/events\/[^/]+\/(\w+)/)
    return m?.[1] ?? 'documents'
  }

  return (
    <div className="flex flex-wrap items-center gap-x-1 gap-y-1.5">
      {stages.map((s, i) => {
        const active = s.key === current
        const content = (
          <div
            className={cn(
              'flex items-center gap-2 rounded-full px-3 py-1.5 text-xs font-medium transition-colors',
              s.locked && 'text-stone-400 cursor-not-allowed',
              active && !s.locked && 'bg-stone-900 text-white',
              !active && !s.locked && 'text-stone-500 hover:bg-stone-100',
            )}
          >
            <span
              className={cn(
                'flex h-4.5 w-4.5 h-5 w-5 items-center justify-center rounded-full text-[10px] font-semibold',
                s.done ? 'bg-amber-500 text-stone-900' : 'border border-current text-inherit',
              )}
            >
              {s.done ? '✓' : i + 1}
            </span>
            {s.label}
            {s.locked && <span className="text-[10px]">🔒</span>}
          </div>
        )
        return (
          <div key={s.key} className="flex items-center">
            {i > 0 && <ChevronRight className="mx-0.5 hidden h-3.5 w-3.5 text-stone-300 sm:block" />}
            {s.locked ? (
              <Tooltip label="Unlocks after verification">{content}</Tooltip>
            ) : (
              <Link to={s.to}>{content}</Link>
            )}
          </div>
        )
      })}
      <span className="sr-only">Current stage: {currentIdx + 1}</span>
    </div>
  )
}

export function StatusBadge({ status, label }: { status: string; label: string }) {
  const tone =
    status === 'CREATED' ? 'neutral' : status === 'INGESTED' ? 'amber' : status === 'VERIFIED' ? 'blue' : status === 'AUDITED' ? 'green' : 'stone'
  return <Badge tone={tone as 'neutral' | 'amber' | 'blue' | 'green' | 'stone'}>{label}</Badge>
}
