# **PRD — Sekretariat AI**

# **1\. Product Summary**

A web app for university club secretariats that:

1. Extracts structured event fields with source provenance from uploaded `.docx` and text-based `.pdf` files.  
2. Runs deterministic Python validation rules (budget arithmetic, cross-document date/venue consistency, config-driven required sections) to produce an evidence-backed audit report.  
3. Populates formal Bahasa Melayu club `.docx` templates (*Minit Mesyuarat*, *Kertas Kerja Projek*, *Borang 8*) using verified event data and informal meeting notes without fabricating missing facts.

# **2\. Tech Stack & Architecture**

* **Frontend:** React (Vite \+ TypeScript) \+ Tailwind CSS \+ Watermelon UI. No login; generate `workspace_id` UUID in `localStorage` and send via `X-Workspace-ID` header (plus optional short workspace code recovery).  
* **Backend:** Python FastAPI \+ Pydantic (`async` routes).  
* **Parsers & Export:** `python-docx` and `pdfplumber` for extraction with page/section citations; `docxtpl` for `.docx` template injection.  
* **LLM:** YTL AI Labs ILMU API (`ILMU-GLM-5.3` / `ILMU-GLM-5.3 Flash` at `https://api.ilmu.ai/v1` via `AsyncOpenAI`) used strictly for JSON extraction and formal Bahasa Melayu drafting.  
* **Database:** PostgreSQL (or SQLite WAL fallback) via SQLModel. Deduplicate uploads via SHA-256 `file_hash`.

# **3\. Core Features & Requirements**

## **F1. Document Upload & Structured Extraction (Must-Have)**

* Accept `.docx` and text-based `.pdf` uploads (*Kertas Kerja*, *Minit Mesyuarat*, *Budget Tracker*).  
* Compute SHA-256 `file_hash`; return cached extraction if hash exists.  
* Extract JSON fields: `event_name`, `event_dates`, `venue`, `budget_items` (line item, proposed/approved/actual amount), `budget_total`, `ajk_list` (name, matric\_no, role), `pics`, `decisions`, `approval_status`, `action_items` (task, pic, deadline), and `present_sections`.  
* Attach provenance to every extracted field: `{ file_name, location, quoted_snippet }`.

## **F2. Human-in-the-Loop Verification UI (Must-Have)**

* Display extracted fields side-by-side with `quoted_snippet`.  
* Allow inline editing and confirmation (`is_verified = true`) before running the audit or generating documents.

## **F3. Deterministic Compliance Auditor (Must-Have)**

* Execute pure Python checks (no LLM math/logic):  
  1. Recompute `sum(budget_items)` and compare against stated `budget_total` within each file and across documents.  
  2. Compare `event_dates` and `venue` across all documents in the event.  
  3. Validate `present_sections` and required fields against `config/um_checklist.json`.  
* Output `AuditFinding` records: `{ rule_code, severity (PASSED | WARNING | CRITICAL_ERROR), conflicting_values, evidence_snippets, suggested_fix }`.  
* Export audit report to `.docx` or `.pdf`.

## **F4. Formal BM Minit Generator (Should-Have)**

* Input: Raw notes in mixed BM, English, or Manglish.  
* Output: Structured formal Bahasa Melayu *Minit Mesyuarat* (attendance, agenda, decisions, action items with PIC and deadline).  
* Constraint: Never invent missing facts; output `[TIDAK DINYATAKAN]` blanks for absent values.  
* Support in-app editing and `.docx` export via `templates/minit_template.docx`.

## **F5. Template Paperwork Generator (Should-Have)**

* Populate pre-loaded `templates/kertas_kerja_template.docx` and `templates/borang_8_template.docx` using verified F1/F2 event data, budget tables, and AJK role/merit mappings via `docxtpl`.  
* Leave unmapped fields as explicit blanks; export ready-to-submit `.docx` files.

# **4\. Data Models**

* `Workspace`: `id (UUID)`, `workspace_code`, `created_at`  
* `Event`: `id (UUID)`, `workspace_id`, `title`, `status`, `created_at` (auto-seed one isolated sample event per new workspace)  
* `Document`: `id (UUID)`, `event_id`, `file_name`, `file_hash`, `doc_type`, `uploaded_at`  
* `ExtractedField`: `id (UUID)`, `document_id`, `field_name`, `field_value (JSON)`, `source_quote`, `location`, `is_verified`  
* `AuditFinding`: `id (UUID)`, `event_id`, `rule_code`, `severity`, `message`, `evidence (JSON)`

# **5\. Non-Goals (Out of Scope)**

* User authentication / passwords / OAuth  
* OCR for scanned image PDFs  
* Multi-club role permissions  
* External university portal integrations

# 

# 

# 

