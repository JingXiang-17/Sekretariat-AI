# Sekretariat AI — Sprint Task Breakdown (5–8 Dec 2026)

**Submission Cutoff:** 8 Dec 2026, 12:00 PM MYT

## Team Roles & Deliverables

### Person 1: Backend & AI Extraction Lead
- [ ] Set up GitHub repo, database persistence, and public hosting (e.g., Railway) active through 14 Dec.
- [ ] Build DOCX and text-based PDF parsers (F1).
- [ ] Integrate hackathon **ILMU model** to classify document types (F2) and extract structured JSON fields with exact source references/snippets (F3).
- [ ] Build **Minit generator** endpoint (F9) using a strict zero-fabrication prompt (leaving missing info blank) once M1/M2 are stable.

### Person 2: Audit Engine & Logic Lead
- [ ] Build **deterministic audit engine** in plain code (no LLM math) to compare line-item budget totals, event dates, and venues across documents (F6).
- [ ] Create external JSON/YAML checklist config file for mandatory Kertas Kerja/HEP sections and build validator (F7).
- [ ] Format audit outputs with severity levels, source evidence snippets, and suggested fixes (F8).
- [ ] Implement DOCX/PDF export functionality for the audit report and Minit (F10).

### Person 3: Frontend & Demo Video Lead
- [ ] Build no-login web UI: document upload screen, editable human-in-the-loop review screen (F4), and audit report dashboard.
- [ ] Build Minit generator input/editor view (if backend ready).
- [ ] Pre-load/seed default UM Chess Club sample event so judges can test immediately with zero setup.
- [ ] Script, screen-record, and edit the **2-minute demo video** (real problem, live audit, user quote) on 7 Dec.

### Person 4: Product, User Testing & QA Lead
- [ ] Interview UM Chess Club secretariat immediately; collect 2–3 real events' documents (anonymized) and lock down exact HEP/club checklist rules.
- [ ] Populate JSON/YAML checklist config and prepare clean test datasets.
- [ ] Run live user testing with the secretariat on **6 Dec**, log her extraction corrections/time saved, and capture screenshot/quote proof in `docs/proof/`.
- [ ] Manage final submission checklist, repo hygiene (commits dated 1–7 Dec), and write the real-user one-liner.
