import { useState } from 'react'
import { Check, Copy, KeyRound } from 'lucide-react'
import { useCopy, useWorkspace } from '../context/WorkspaceContext'
import * as api from '../lib/api'
import { Button, Input } from './ui'
import { Dialog } from './overlays'

/** First-run dialog: shows the recovery code exactly once for a new workspace. */
export function WelcomeDialog() {
  const { isNew, workspaceCode } = useWorkspace()
  const [dismissed, setDismissed] = useState(false)
  const [copied, copy] = useCopy()

  if (!isNew || dismissed || !workspaceCode) return null

  return (
    <Dialog
      open
      onClose={() => setDismissed(true)}
      title="Your workspace is ready"
      description="A sample event has been pre-loaded so you can try the full workflow immediately. Save this recovery code to return to this workspace from another device or browser."
    >
      <div className="flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3">
        <KeyRound className="h-4 w-4 shrink-0 text-amber-600" />
        <code className="flex-1 font-mono text-sm font-semibold tracking-wider text-stone-800">
          {workspaceCode}
        </code>
        <Button variant="outline" size="sm" onClick={() => copy(workspaceCode)}>
          {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? 'Copied' : 'Copy'}
        </Button>
      </div>
      <p className="mt-3 text-xs text-stone-500">
        Keep it somewhere safe — it is the only way back in. There is no password reset.
      </p>
      <div className="mt-5 flex justify-end">
        <Button variant="gold" onClick={() => setDismissed(true)}>
          Got it — open my workspace
        </Button>
      </div>
    </Dialog>
  )
}

/** Restore an existing workspace with its recovery code (any page, via sidebar). */
export function RecoveryDialog() {
  const { showRecovery, closeRecovery, workspaceId, setRestored } = useWorkspace()
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit() {
    setBusy(true)
    setError(null)
    try {
      const info = await api.resolveWorkspace(code.trim())
      if (info.workspace_id !== workspaceId) {
        try {
          localStorage.setItem('workspace_id', info.workspace_id)
          localStorage.setItem('workspace_code', info.workspace_code)
        } catch {
          /* private browsing */
        }
        setRestored(true)
        window.location.reload()
      } else {
        setError('That code belongs to the workspace you are already in.')
      }
    } catch (e) {
      setError(e instanceof api.ApiError ? e.message : 'Could not resolve that code.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog
      open={showRecovery}
      onClose={closeRecovery}
      title="Restore workspace"
      description="Enter the recovery code you saved earlier to load your workspace on this device."
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (code.trim().length >= 4) void submit()
        }}
      >
        <Input
          value={code}
          onChange={(e) => setCode(e.target.value.toUpperCase())}
          placeholder="XXXX-XXXX-XXXX"
          className="font-mono tracking-wider"
          autoFocus
          aria-label="Recovery code"
        />
        {error && <p className="mt-2 text-xs text-red-600">{error}</p>}
        <div className="mt-5 flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={closeRecovery}>
            Cancel
          </Button>
          <Button type="submit" disabled={busy || code.trim().length < 4}>
            {busy ? 'Restoring…' : 'Restore workspace'}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
