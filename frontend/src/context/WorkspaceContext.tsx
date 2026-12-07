import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { generate } from '../utils/uuid'
import * as api from '../lib/api'

const WS_KEY = 'workspace_id'
const CODE_KEY = 'workspace_code'
export const SIDEBAR_KEY = 'sidebar_collapsed'

interface WorkspaceState {
  workspaceId: string
  workspaceCode: string
  isNew: boolean
  ready: boolean
  restored: boolean
  setRestored: (v: boolean) => void
  showRecovery: boolean
  openRecovery: () => void
  closeRecovery: () => void
}

const WorkspaceCtx = createContext<WorkspaceState | null>(null)

function readUuid(): string {
  try {
    const existing = localStorage.getItem(WS_KEY)
    if (existing && /^[0-9a-f-]{36}$/i.test(existing)) return existing
    const fresh = generate()
    localStorage.setItem(WS_KEY, fresh)
    localStorage.removeItem(CODE_KEY)
    return fresh
  } catch {
    return generate() // private browsing: per-session memory only
  }
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [workspaceId] = useState(readUuid)
  const [workspaceCode, setWorkspaceCode] = useState('')
  const [isNew, setIsNew] = useState(false)
  const [ready, setReady] = useState(false)
  const [restored, setRestored] = useState(false)
  const [showRecovery, setShowRecovery] = useState(false)

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const hadCode = Boolean(localStorage.getItem(CODE_KEY))
        const info = await api.initWorkspace(workspaceId)
        if (cancelled) return
        setWorkspaceCode(info.workspace_code)
        try {
          localStorage.setItem(CODE_KEY, info.workspace_code)
        } catch {
          /* private browsing */
        }
        if (!hadCode && info.workspace_code) setIsNew(true)
      } catch {
        // Backend offline: the app still renders; requests will surface errors.
      } finally {
        if (!cancelled) setReady(true)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [workspaceId])

  const value = useMemo<WorkspaceState>(
    () => ({
      workspaceId,
      workspaceCode,
      isNew,
      ready,
      restored,
      setRestored,
      showRecovery,
      openRecovery: () => setShowRecovery(true),
      closeRecovery: () => setShowRecovery(false),
    }),
    [workspaceId, workspaceCode, isNew, ready, restored, showRecovery],
  )

  return <WorkspaceCtx.Provider value={value}>{children}</WorkspaceCtx.Provider>
}

export function useWorkspace(): WorkspaceState {
  const ctx = useContext(WorkspaceCtx)
  if (!ctx) throw new Error('useWorkspace must be used within WorkspaceProvider')
  return ctx
}

/** Copy-to-clipboard with a transient "copied" state. */
export function useCopy(): [boolean, (text: string) => void] {
  const [copied, setCopied] = useState(false)
  const copy = useCallback((text: string) => {
    navigator.clipboard?.writeText(text).then(
      () => {
        setCopied(true)
        window.setTimeout(() => setCopied(false), 1600)
      },
      () => {},
    )
  }, [])
  return [copied, copy]
}
