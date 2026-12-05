# Sekretariat AI

Web app for university club secretariats (hackathon: ILMUcode Jom Bina 2026). It extracts structured fields from `.docx` / text-based `.pdf` club documents with source provenance, audits them with deterministic Python rules, and drafts formal Bahasa Melayu documents. The LLM (ILMU API) is used only for JSON extraction and BM drafting — never for math or comparisons.

## Live Backend
- **Base URL:** https://sekretariat-ai-production.up.railway.app
- **Interactive API Docs:** https://sekretariat-ai-production.up.railway.app/docs
- **Health Check:** https://sekretariat-ai-production.up.railway.app/health

## Current Progress (5 Dec 2026)

### Done — Person 1 track (ingestion, extraction, hosting)
The backend pipeline is built, tested, live on Railway, and committed:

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
- **Tests & Live Verification** — 4 test suites under `backend/tests/` (`pytest -q` → **20 passed, 1 skipped**; skip needs optional `fpdf` extra) plus live end-to-end smoke test against `ilmu-glm-5.3-flash` (`https://api.ilmu.ai/v1`) and live Railway deployment verified.
- Committed in 8 small commits with clear messages.

### Not started (other tracks / later)
- `auditor.py` (Person 2), `drafter.py` + DOCX/PDF export (Person 2), checklist config, frontend (Person 3), real anonymised fixtures (Person 4).

### Open items
- `models.py` is a **placeholder** (clearly marked) so the app boots; the models owner must replace it. Pending schema proposals: `Document.raw_llm_output` (JSON, for the cache) and non-unique indexes on `workspace_id`, `(workspace_id, file_hash)`, and `event_id` (**do not** add a unique constraint on `(workspace_id, file_hash)`, as SHA-256 caching reuses hashes across multiple events in the same workspace).
- `POST /api/events` was added by this track (workflow doc lists it) — confirm ownership.

## Setup

```bash
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Windows; use .venv/bin/pip elsewhere
copy ..\.env.example .env                       # then fill in ILMU_API_KEY
.venv/Scripts/pytest -q
.venv/Scripts/uvicorn app.main:app --reload
