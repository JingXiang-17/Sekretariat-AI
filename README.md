# Sekretariat AI

Web app for university club secretariats (hackathon: ILMUcode Jom Bina 2026). It extracts structured fields from `.docx` / text-based `.pdf` club documents with source provenance, audits them with deterministic Python rules, and drafts formal Bahasa Melayu documents. The LLM (ILMU API) is used only for JSON extraction and BM drafting — never for math or comparisons.

## Current Progress (5 Dec 2026)

### Done — Person 1 track (ingestion, extraction, hosting)
The backend skeleton is built, tested, and committed:

- **`backend/app/config.py`** — pydantic-settings; fails fast if `ILMU_API_KEY` is missing; all env vars from AGENTS.md.
- **`backend/app/errors.py`** — one JSON error shape everywhere (`{"error": {"code", "message"}}`) with the status-code table from the hardening skill.
- **`backend/app/database.py`** — async engine; SQLite WAL + busy-timeout fallback; `create_all`, no migrations.
- **`backend/app/llm.py`** — shared `AsyncOpenAI` client (timeout 60, 3 retries), `asyncio.Semaphore` concurrency limit, in-memory daily LLM-call cap.
- **`backend/app/parsers.py`** — DOCX (body order + tables + headers/footers + headings) and PDF (1-based pages) → ordered `Chunk(c1, c2, ...)`; scanned-PDF / corrupt-file errors; `present_sections` from headings; compaction (dedupe, header/footer removal).
- **`backend/app/normalize.py`** — RM amounts via `Decimal` (2dp); Malay/English months; day-first dates; ranges (`5–6 Dis 2026`); unparseable → `null` + warning.
- **`backend/app/extractor.py`** — fast-model classification, one main-model extraction call at `temperature=0`, JSON-mode with fallback, one retry, and **code-side provenance verification** (unknown chunk id or non-verbatim value → `null` + warning; never fabricated).
- **`backend/app/router_ingest.py`** — `POST /api/events`, upload (magic-byte + extension checks, SHA-256 cache, zero LLM calls on hit), `GET fields`, `PATCH field`, `POST verify`; workspace UUID isolation (404 for other workspaces).
- **`backend/app/main.py`** — CORS, error handlers, lifespan init, `/health`.
- **Infra** — `requirements.txt`, Railway `Dockerfile` (`--proxy-headers`), `Procfile.txt`, `.gitignore`, `.env.example`, `pytest.ini`.
- **Tests** — 4 files under `backend/tests/` (parsers, normalisers, provenance, routes with mocked LLM). **Status: `pytest -q` → 20 passed, 1 skipped** (skip needs `fpdf` extra).
- Committed in 7 small commits with clear messages.
- Railway deployment.

### Not started (other tracks / later)
- `auditor.py` (Person 2), `drafter.py` + DOCX/PDF export (Person 2), checklist config, frontend (Person 3), real anonymised fixtures (Person 4).

### Open items
- `models.py` is a **placeholder** (clearly marked) so the app boots; the models owner must replace it. Pending schema proposals: `Document.raw_llm_output` (JSON, for the cache) and indexes on `workspace_id`, `(workspace_id, file_hash)`, `event_id`.
- `POST /api/events` was added by this track (workflow doc lists it) — confirm ownership.
- Confirm ILMU model names / base URL against ILMU's docs; add real `ILMU_API_KEY` to `.env`.

## Setup

```bash
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Windows; use .venv/bin/pip elsewhere
copy ..\.env.example .env                       # then fill in ILMU_API_KEY
.venv/Scripts/pytest -q
.venv/Scripts/uvicorn app.main:app --reload
```

## Live Backend
- **Base URL:** https://sekretariat-ai-production.up.railway.app
- **Interactive API Docs:** https://sekretariat-ai-production.up.railway.app/docs
- **Health Check:** https://sekretariat-ai-production.up.railway.app/health

## Docs
See `PRD — Sekretariat AI.md`, `TRD — Sekretariat AI.md`, `System Workflow & Data Pipeline — Sekretariat AI.md`, `TASKS.md`, and `skills/` for the pipeline rules this code follows.
