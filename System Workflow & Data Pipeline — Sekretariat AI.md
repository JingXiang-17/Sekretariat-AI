# **System Workflow & Data Pipeline — Sekretariat AI**

# **1\. Workspace Isolation & Session Persistence**

* **`No-Login Access:`** `Client checks localStorage for a workspace UUID on load. If none exists, it generates a new UUID and a short human-readable recovery code, sending X-Workspace-ID on every API request.`  
* **`Auto-Seeding:`** `When the backend encounters an unseen X-Workspace-ID, it creates a new isolated workspace and clones one default sample event so concurrent users never overwrite each other's data.`  
* **`Cross-Device Recovery:`** `POST /api/workspaces/resolve maps a short workspace code back to its UUID.`

# **2\. Core Data Pipeline**

## **Stage 1: Document Ingestion & Extraction (`POST /api/events/{event_id}/documents`)**

* `Accept .docx and text-based .pdf files.`  
* `Compute SHA-256 file_hash. If an identical hash already exists, reuse cached extracted fields immediately without calling the LLM.`  
* `Parse document text and tables with page/paragraph location metadata (python-docx / pdfplumber).`  
* `Run parallel async extraction calls to the ILMU API (ILMU-GLM-5.3) to classify the document type and extract structured JSON fields (event_name, event_dates, venue, budget_items, budget_total, ajk_list, pics, decisions, approval_status, action_items, present_sections).`  
* `Every extracted value must store { location, quoted_snippet } verbatim from the source, and default to null if missing (no inference).`

## **Stage 2: Human-in-the-Loop (HITL) Verification (`PATCH /api/fields/{field_id}` & `POST /api/events/{event_id}/verify`)**

* `User inspects extracted fields side-by-side with their source quotes and edits any incorrect values inline (is_verified = true).`  
* `User confirms the review (POST /api/events/{event_id}/verify), transitioning the event status to VERIFIED.`  
* **`Gate Rule:`** `Audit and document generation endpoints reject events that have not reached VERIFIED status.`

## **Stage 3: Deterministic Compliance Audit (`POST /api/events/{event_id}/audit`)**

* `Pure Python rule evaluation over verified fields and an external JSON checklist config (zero LLM involvement):`  
1. **`Intra-document budget math:`** `Recompute line-item sums and flag mismatches against declared totals.`  
2. **`Cross-document budget parity:`** `Compare proposed/approved/actual totals across all documents in the event.`  
3. **`Date & venue consistency:`** `Normalize dates and compare event dates and venues across all documents.`  
4. **`Checklist validation:`** `Check required sections and mandatory fields against the external JSON config.`  
* `Save structured findings (rule_code, severity, message, conflicting_values, evidence_snippets, suggested_fix) and support .docx/.pdf export (GET /api/events/{event_id}/audit/export).`

## **Stage 4A: Formal BM Minit Generator (`POST /api/events/{event_id}/generate-minit`)**

* `Accept raw informal meeting notes (mixed BM, English, or Manglish) and basic meeting metadata.`  
* `Use ILMU-GLM-5.3 to structure the notes into formal Malaysian administrative Bahasa Melayu (Minit Mesyuarat structure: attendance, agenda items, decisions, action items with PIC and deadline).`  
* **`Zero-Fabrication Rule:`** `Any detail missing from the raw notes must be output as an explicit blank marker rather than guessed.`  
* `Inject the structured JSON into the provided .docx Minit template via docxtpl and return the rendered file.`

## **Stage 4B: Template Paperwork Generator (`POST /api/events/{event_id}/generate-paperwork`)**

* `Accept requested target document types and populate the user-provided .docx templates using verified Stage 2 event data (event metadata, budget tables, and AJK committee lists) via docxtpl.`  
* `Apply deterministic role-to-merit mappings from the external JSON config where applicable, leave unmapped fields as explicit blanks, and return the rendered .docx (or .zip bundle).`

# **3\. Event State Lifecycle & API Endpoints**

* **`States:`** `CREATED -> INGESTED -> VERIFIED -> AUDITED -> EXPORTED.`  
* **`Endpoints:`**  
  * `POST /api/workspaces/resolve — Resolve workspace recovery code to UUID`  
  * `GET / POST /api/events — List or create events in current workspace`  
  * `POST /api/events/{id}/documents — Upload files, check SHA-256 cache, extract fields`  
  * `GET /api/events/{id}/fields — Fetch extracted fields and source snippets`  
  * `PATCH /api/fields/{field_id} — Edit field value and mark verified`  
  * `POST /api/events/{id}/verify — Confirm verification and unlock audit/generation`  
  * `POST /api/events/{id}/audit — Run deterministic compliance checks`  
  * `GET /api/events/{id}/audit/export — Export audit report (.docx / .pdf)`  
  * `POST /api/events/{id}/generate-minit — Draft formal BM Minit and render .docx`  
  * `POST /api/events/{id}/generate-paperwork — Populate provided .docx paperwork templates from verified data`