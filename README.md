# Sekretariat AI

Web app for university club secretariats (hackathon: ILMUcode Jom Bina 2026). It extracts structured fields from `.docx` / text-based `.pdf` club documents with source provenance, audits them with deterministic Python rules, and drafts formal Bahasa Melayu documents. The LLM (ILMU API) is used only for JSON extraction and BM drafting — never for math or comparisons.

## Live Backend
- **Base URL:** https://sekretariat-ai-production.up.railway.app
- **Interactive API Docs:** https://sekretariat-ai-production.up.railway.app/docs
- **Health Check:** https://sekretariat-ai-production.up.railway.app/health

## What's built

### No-login workspace model
- The frontend generates a workspace UUID in `localStorage` and sends `X-Workspace-ID` on every request.
- Every new workspace is auto-seeded with a ready-made **UM Chess Club sample event** (Kertas Kerja + Budget Tracker, pre-extracted with full provenance) so judges can try Verify → Audit → Generate with zero setup and zero LLM calls.
- A 12-character **recovery code** (e.g. `HWTB-NUDV-CTD7`) lets users return to their workspace from another device via `POST /api/workspaces/resolve`.

### Workflow (as implemented in the UI)
1. **Events** (`/events`) — dashboard with stats, search/filter, create/edit/delete, event isolation per workspace.
2. **Documents** (`/events/:id/documents`) — drag-and-drop upload (`.docx` / text-based `.pdf`, ≤10 MB, ≤5 per batch), SHA-256 extraction cache ("Reused from cache · instant"), detected doc type, live status, document deletion, workflow stepper with locked stages.
3. **Verify** (`/events/:id/verify`) — human-in-the-loop review: every extracted field beside its verbatim source quote, inline editing, confirm/reopen, progress counter, "Not found in document" for absent values, unsaved-changes guard. The sidebar auto-collapses here; Ctrl/Cmd + B toggles it.
4. **Audit** (`/events/:id/audit`) — deterministic engine (pure Python, zero LLM): budget line-item sums vs declared totals, cross-document budget parity, date & venue consistency (BM-safe parsing + config aliases), UM/HEP checklist sections/fields. Severity-filtered findings with evidence snippets and suggested fixes; `.docx`/`.pdf` export.
5. **Generate** (`/events/:id/generate/…`) — formal BM Minit Mesyuarat drafting from raw notes (zero-fabrication: missing slots render as `[TIDAK DINYATAKAN]`) and audit/paperwork export.

### Architecture
- **Frontend:** `frontend/` — React 19 + Vite + TypeScript, Tailwind CSS v4, Motion (animations), React Router, lucide-react. Collapsible sidebar (260/72px, localStorage `sidebar_collapsed`, Ctrl/Cmd+B, mobile Sheet drawer), custom shadcn-style primitives.
- **Backend:** `backend/` — FastAPI + SQLModel (SQLite WAL dev / PostgreSQL prod), python-docx + pdfplumber parsers, docxtpl rendering, single JSON error shape, workspace isolation (404 for other workspaces), LLM concurrency semaphore + daily call cap.
- **Deterministic audit:** `backend/app/audit_engine.py` + external config `backend/config/um_checklist.json` (editing the config changes audit behaviour without code changes).

## Setup

```bash
# Backend
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Windows; use .venv/bin/pip elsewhere
copy ..\.env.example .env                       # then fill in ILMU_API_KEY
.venv/Scripts/pytest -q                         # 55 tests
.venv/Scripts/uvicorn app.main:app --reload     # http://localhost:8000

# Frontend
cd frontend
npm install
npm run dev                                     # http://localhost:5173 (next free port if taken)
```

Frontend env: create `frontend/.env` with `VITE_API_BASE_URL=http://localhost:8000` (defaults to localhost:8000).

## Deployment notes
- Backend deploys via the `backend/Dockerfile` (Railway); set `ILMU_API_KEY`, and `FRONTEND_ORIGIN` to the deployed frontend URL for CORS.
- Frontend builds with `npm run build` (dist/) — deploy to Vercel/Netlify with `VITE_API_BASE_URL` pointing at the Railway backend.
- With no `ILMU_API_KEY` connectivity, upload/extraction and Minit drafting return a clean 503 message; the seeded sample event, verification, audit, and audit export all work without LLM access.
