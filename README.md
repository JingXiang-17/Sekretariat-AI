# Sekretariat AI

Web app for university club secretariats (hackathon: ILMUcode Jom Bina 2026). It extracts structured fields from `.docx` / text-based `.pdf` club documents with source provenance, audits them with deterministic Python rules, and drafts formal Bahasa Melayu documents. The LLM (ILMU API) is used only for JSON extraction, document classification, and BM drafting — never for math or comparisons.

## Live Links
- **App (frontend):** https://sekretariat-ai.vercel.app
- **Backend (Railway):** https://sekretariat-ai-production.up.railway.app
- **Interactive API Docs:** https://sekretariat-ai-production.up.railway.app/docs
- **Health Check:** https://sekretariat-ai-production.up.railway.app/health

## The app in one minute

Two standalone modes (top-level navigation — sidebar on desktop, slide-over drawer on mobile):

1. **Audit & Semak** — upload existing Kertas Kerja / Minit Mesyuarat / budget documents → the ILMU model extracts every field with a verbatim source quote → you verify each value (human-in-the-loop) → a **deterministic Python engine** audits budget arithmetic, cross-document date/venue consistency, and the UM/HEP checklist → export the compliance report as `.docx`/`.pdf`. Flagged errors can be opened **inside the original document** — the served copy carries yellow highlights on the offending lines and margin notes with the recommended fix (e.g. `computed RM 780.00 vs declared RM 750.00 → fix to RM 780.00`).
2. **Jana Dokumen (Create)** — standalone template-driven generator, no audit needed:
   - **Minit Mesyuarat** — paste raw meeting notes (BM/English/Manglish), get formal BM minutes.
   - **Kertas Kerja** — event paper from verified data: program info, budget table, AJK list.
   - **Other Documents** — many-to-many: upload any document templates (Borang 8, Borang 2, any other borang) *and* your project data documents, or just type notes. The AI classifies each upload (Borang 8 / Borang 2 / kertas kerja / lain-lain), the system orders them by type, and one combined formal `.docx` is generated. You never label or order anything.

Zero fabrication everywhere: missing values render as `[TIDAK DINYATAKAN]` — the model is forbidden from inventing facts, and code-side provenance verification rejects any extracted value that doesn't appear verbatim in its cited source chunk.

## What's built

### No-login workspace model
- The frontend generates a workspace UUID in `localStorage` and sends `X-Workspace-ID` on every request.
- Every new workspace is auto-seeded with a ready-made **UM Chess Club sample event** (Kertas Kerja + Budget Tracker, pre-extracted with full provenance, with real stored file bytes so "open the original annotated document" works) — judges can try Verify → Audit → Open document with zero setup and zero LLM calls. The sample deliberately contains a budget mismatch (RM 780 vs RM 750) and a date discrepancy so the audit surfaces real findings.
- A 12-character **recovery code** (e.g. `HWTB-NUDV-CTD7`) lets users return to their workspace from another device via `POST /api/workspaces/resolve`.

### Audit workflow (as implemented in the UI)
1. **Events dashboard** (`/audit`) — every event as a resumable card ("Ready to run the audit", …) routing to wherever the user left off.
2. **Documents** (`/events/:id/documents`) — drag-and-drop upload (`.docx` / text-based `.pdf`, ≤10 MB each, any count), SHA-256 extraction cache ("Reused from cache · instant"), AI-detected doc type (incl. borang labels), live extraction status, original file bytes stored for in-document annotation.
3. **Verify** (`/events/:id/verify`) — every extracted field beside its verbatim source quote, inline editing, per-category "Confirm all" batch checkbox, progress counter, unsaved-changes guard.
4. **Audit** (`/events/:id/audit`) — deterministic engine (pure Python + Decimal, zero LLM): budget section sums (`Sumber Kewangan` / `Anggaran Perbelanjaan` separately, formula-aware line items like `RM 8 X 20 = RM160`), cross-document budget parity, BM-safe date & venue consistency, UM/HEP checklist from `backend/config/um_checklist.json`. Clickable severity cards, evidence snippets, suggested fixes, `.docx`/`.pdf` export, and **"Open original document"** serving the annotated copy of the real file.
5. **Generate** — Minit drafting and paperwork export, plus the many-to-many `generate-multi` flow (see Jana Dokumen above).

### Architecture
- **Frontend:** `frontend/` — React 19 + Vite + TypeScript, Tailwind CSS v4, Motion, React Router, lucide-react. Gemini-style collapsible sidebar (fully removed when collapsed, floating hamburger, slide-over drawer at any width), directional page/step transitions, responsive mobile/tablet layouts, 60-30-10 color hierarchy (amber reserved for the single primary CTA per view).
- **Backend:** `backend/` — FastAPI + SQLAlchemy async (SQLite WAL dev / PostgreSQL prod), python-docx + pdfplumber parsing, python-docx + fpdf2 rendering, **in-document annotation** (`annotate.py`: docx highlights + notes, pdf overlay boxes), single JSON error shape, workspace isolation (404 for other workspaces), LLM concurrency semaphore + daily call cap.
- **Deterministic audit:** `backend/app/audit_engine.py` + external config `backend/config/um_checklist.json` (editing the config changes audit behaviour without code changes).

## Setup

```bash
# Backend
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Windows; use .venv/bin/pip elsewhere
copy ..\.env.example .env                       # then fill in ILMU_API_KEY
.venv/Scripts/pytest -q                         # 88 tests
.venv/Scripts/uvicorn app.main:app --reload     # http://localhost:8000

# Frontend
cd frontend
npm install
npm run dev                                     # http://localhost:5173
```

Frontend env: create `frontend/.env` with `VITE_API_BASE_URL=http://localhost:8000` (defaults to localhost:8000).

## Deployment notes
- Backend deploys via the `backend/Dockerfile` (Railway); set `ILMU_API_KEY`, and `FRONTEND_ORIGIN` to the deployed frontend URL for CORS (all `*.vercel.app` previews are allowed via a wildcard CORS regex).
- Frontend builds with `npm run build` (dist/) — deployed to Vercel with `VITE_API_BASE_URL` pointing at the Railway backend.
- With no `ILMU_API_KEY` connectivity, upload/extraction and Minit drafting return a clean 503 message; the seeded sample event, verification, audit, and audit export all work without LLM access.
