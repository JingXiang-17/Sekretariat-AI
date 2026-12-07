import { Link } from 'react-router-dom'
import { BookOpen, FileQuestion, ShieldCheck, Workflow } from 'lucide-react'
import { Card } from '../components/ui'

export default function HelpPage() {
  return (
    <div className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="text-2xl font-semibold tracking-tight text-stone-900">Help &amp; Templates</h1>
      <p className="mt-1 text-sm text-stone-500">
        How the workflow fits together, and what your documents should contain.
      </p>

      <Card className="mt-6 p-6">
        <div className="flex items-center gap-2.5">
          <Workflow className="h-5 w-5 text-amber-500" />
          <h2 className="font-semibold text-stone-800">The 4-step workflow</h2>
        </div>
        <ol className="mt-4 space-y-4 text-sm text-stone-600">
          <li>
            <p className="font-medium text-stone-800">1 · Documents</p>
            <p>
              Upload <code className="rounded bg-stone-100 px-1 font-mono text-xs">.docx</code> or
              text-based <code className="rounded bg-stone-100 px-1 font-mono text-xs">.pdf</code> files
              (Kertas Kerja, Minit, budget tracker). The ILMU model extracts fields with source
              quotes; identical files are cached by SHA-256 hash. Scanned/image PDFs cannot be read.
            </p>
          </li>
          <li>
            <p className="font-medium text-stone-800">2 · Verify</p>
            <p>
              Every extracted field appears next to its source snippet. Correct wrong values inline
              and confirm — this becomes the source of truth. Press <kbd className="rounded border border-stone-300 bg-stone-50 px-1 text-xs">Ctrl/Cmd + B</kbd> to
              give the review more room.
            </p>
          </li>
          <li>
            <p className="font-medium text-stone-800">3 · Audit</p>
            <p>
              Deterministic Python rules — no AI math — check budget sums, cross-document date/venue
              consistency, and mandatory HEP sections. Export the report as .docx/.pdf.
            </p>
          </li>
          <li>
            <p className="font-medium text-stone-800">4 · Generate</p>
            <p>
              Draft formal Bahasa Melayu Minit from raw notes, or export submission-ready paperwork.
              Missing facts stay <code className="rounded bg-stone-100 px-1 font-mono text-xs">[TIDAK DINYATAKAN]</code>.
            </p>
          </li>
        </ol>
      </Card>

      <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
        <Card className="p-5">
          <div className="flex items-center gap-2.5">
            <BookOpen className="h-5 w-5 text-sky-500" />
            <h2 className="font-semibold text-stone-800">Checklist cheat-sheet</h2>
          </div>
          <ul className="mt-3 space-y-1.5 text-sm text-stone-600">
            <li>· <b>Kertas Kerja</b>: Tujuan, Objektif, Tarikh/Masa/Tempat, Tentatif, AJK, Anggaran Belanjawan, Penutup</li>
            <li>· <b>Minit</b>: Kehadiran, Agenda, Keputusan, Tindakan</li>
            <li>· <b>Budget Tracker</b>: Perincian kos, Jumlah Belanjawan</li>
          </ul>
          <p className="mt-3 text-xs text-stone-400">
            The engine validates headings against these aliases (config/um_checklist.json).
          </p>
        </Card>
        <Card className="p-5">
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="h-5 w-5 text-emerald-500" />
            <h2 className="font-semibold text-stone-800">Trust rules</h2>
          </div>
          <ul className="mt-3 space-y-1.5 text-sm text-stone-600">
            <li>· Every extracted value carries a verbatim source quote</li>
            <li>· AI never does the audit math — plain Python does</li>
            <li>· Missing information is never invented, only flagged</li>
            <li>· Your data is isolated per workspace (no login needed)</li>
          </ul>
          <p className="mt-3 text-xs text-stone-400">
            Lost your workspace? <Link to="/recovery" className="text-amber-600 hover:underline">Use your recovery code</Link>.
          </p>
        </Card>
      </div>

      <Card className="mt-4 p-5">
        <div className="flex items-center gap-2.5">
          <FileQuestion className="h-5 w-5 text-stone-400" />
          <h2 className="font-semibold text-stone-800">Common issues</h2>
        </div>
        <dl className="mt-3 space-y-3 text-sm">
          <div>
            <dt className="font-medium text-stone-700">"Almost no text found" error</dt>
            <dd className="text-stone-500">The PDF is likely a scanned image — OCR is out of scope. Export it as text or .docx.</dd>
          </div>
          <div>
            <dt className="font-medium text-stone-700">A field says "Not found in document"</dt>
            <dd className="text-stone-500">The value genuinely isn't in the file (or the model couldn't verify it verbatim). Edit it manually if you know it.</dd>
          </div>
          <div>
            <dt className="font-medium text-stone-700">Audit locked</dt>
            <dd className="text-stone-500">Finish verification first — the audit only runs on verified data.</dd>
          </div>
        </dl>
      </Card>
    </div>
  )
}
