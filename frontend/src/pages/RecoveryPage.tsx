import { useState } from 'react'
import { Check, Copy, KeyRound, RotateCcw } from 'lucide-react'
import { useCopy, useWorkspace } from '../context/WorkspaceContext'
import * as api from '../lib/api'
import { Button, Card, Input } from '../components/ui'

export default function RecoveryPage() {
  const { workspaceId, workspaceCode } = useWorkspace()
  const [copied, copy] = useCopy()
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function restore() {
    setBusy(true)
    setError(null)
    try {
      const info = await api.resolveWorkspace(code.trim())
      try {
        localStorage.setItem('workspace_id', info.workspace_id)
        localStorage.setItem('workspace_code', info.workspace_code)
      } catch {
        /* private browsing */
      }
      window.location.reload()
    } catch (e) {
      setError(e instanceof api.ApiError ? e.message : 'Could not resolve that code.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mx-auto max-w-2xl px-6 py-10">
      <h1 className="text-2xl font-semibold tracking-tight text-stone-900">Recovery Code</h1>
      <p className="mt-1 text-sm text-stone-500">
        There is no login. Your workspace lives in this browser — the recovery code is the only way
        back in from another device.
      </p>

      <Card className="mt-6 p-5">
        <p className="text-xs font-medium uppercase tracking-wider text-stone-400">
          This workspace's code
        </p>
        <div className="mt-2 flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3">
          <KeyRound className="h-4 w-4 shrink-0 text-amber-600" />
          <code className="flex-1 font-mono text-sm font-semibold tracking-wider text-stone-800">
            {workspaceCode || '…'}
          </code>
          {workspaceCode && (
            <Button variant="outline" size="sm" onClick={() => copy(workspaceCode)}>
              {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? 'Copied' : 'Copy'}
            </Button>
          )}
        </div>
        <p className="mt-2 text-xs text-stone-400">
          Workspace ID (for API calls): <code className="font-mono">{workspaceId}</code>
        </p>
      </Card>

      <Card className="mt-4 p-5">
        <p className="text-xs font-medium uppercase tracking-wider text-stone-400">
          Restore another workspace
        </p>
        <form
          className="mt-2 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (code.trim().length >= 4) void restore()
          }}
        >
          <Input
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
            placeholder="XXXX-XXXX-XXXX"
            className="font-mono tracking-wider"
            aria-label="Recovery code"
          />
          <Button type="submit" disabled={busy || code.trim().length < 4}>
            {busy ? 'Restoring…' : <><RotateCcw className="h-4 w-4" /> Restore</>}
          </Button>
        </form>
        {error && <p className="mt-2 text-xs text-red-600">{error}</p>}
        <p className="mt-2 text-xs text-stone-400">
          This replaces the workspace in this browser. Your current code stays valid.
        </p>
      </Card>
    </div>
  )
}
