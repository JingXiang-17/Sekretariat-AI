"""Deterministic compliance audit engine (F6, F7, F8). Pure Python + Decimal,
zero LLM calls.

Input is plain dicts (DB rows), so the engine is unit-testable without the
database. All comparisons use Decimal for money and ISO dates for calendars;
every finding carries verbatim evidence {file_name, location, quoted_snippet}
from the source extraction rows.

Rule families:
  BUDGET_SUM_*      intra-document line-item vs declared total, per tier
  BUDGET_PARITY_*   declared totals across documents, per tier
  DATE_*            cross-document event date consistency (BM/English safe)
  VENUE_*           cross-document venue consistency via config aliases
  SECTION_*         mandatory/recommended sections vs um_checklist.json
  FIELD_*           mandatory extracted fields vs um_checklist.json
"""
import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from .normalize import MONTHS, normalize_amount, normalize_date

PASSED = "PASSED"
WARNING = "WARNING"
CRITICAL_ERROR = "CRITICAL_ERROR"
SEVERITY_ORDER = {CRITICAL_ERROR: 0, WARNING: 1, PASSED: 2}

TIERS = ("proposed", "approved", "actual")
RANGE_DAY_CAP = 62  # guard against absurd ranges exploding into day lists

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "um_checklist.json"

_checklist_cache: dict | None = None


def load_checklist(path: Path | str | None = None) -> dict:
    """Load the external UM/HEP checklist config (cached for the default path)."""
    global _checklist_cache
    if path is None and _checklist_cache is not None:
        return _checklist_cache
    data = json.loads(Path(path or CONFIG_PATH).read_text(encoding="utf-8"))
    if path is None:
        _checklist_cache = data
    return data


@dataclass
class Finding:
    rule_code: str
    severity: str
    message: str
    conflicting_values: object = None
    evidence_snippets: list = field(default_factory=list)
    suggested_fix: str = ""

    def to_row(self, event_id: str, workspace_id: str) -> dict:
        return {
            "event_id": event_id,
            "workspace_id": workspace_id,
            "rule_code": self.rule_code,
            "severity": self.severity,
            "message": self.message,
            "conflicting_values": json.dumps(self.conflicting_values, default=str),
            "evidence_snippets": json.dumps(self.evidence_snippets, default=str),
            "suggested_fix": self.suggested_fix,
        }


def _evidence(file_name: str, row: dict) -> dict:
    return {
        "file_name": file_name,
        "location": row.get("location") or "",
        "quoted_snippet": (row.get("source_quote") or "")[:300],
    }


def _field_payload(row: dict) -> dict:
    """ExtractedField.field_value is JSON {"raw": ..., "normalised": ...}."""
    try:
        value = json.loads(row.get("field_value") or "null")
    except (TypeError, json.JSONDecodeError):
        return {"raw": None, "normalised": None}
    if isinstance(value, dict):
        return value
    return {"raw": value, "normalised": None}


def _raw_text(payload: dict) -> str | None:
    raw = payload.get("raw")
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


def _amount(raw) -> Decimal | None:
    """Amounts may arrive as 'RM 1,250', '1250.00', Decimal, or a
    {"raw", "normalised"} payload where normalised can be null. Always
    Decimal at 2dp; None if unparseable."""
    if raw is None:
        return None
    if isinstance(raw, dict):
        payload = raw
        raw = payload.get("normalised")
        if raw is None:
            raw = payload.get("raw")
    if raw is None:
        return None
    if isinstance(raw, Decimal):
        return raw.quantize(Decimal("0.01"))
    return normalize_amount(str(raw)).value


@dataclass
class _Doc:
    id: str
    file_name: str
    doc_type: str
    present_sections: list
    rows: list  # raw field rows belonging to this document

    def rows_for(self, field_name: str) -> list:
        return [r for r in self.rows if r.get("field_name") == field_name]


BUDGET_SUM_TOLERANCE = Decimal("0.01")


def _doc_budget_sections(doc: _Doc) -> list:
    """Parsed budget_sections rows: [{section_name, items: [{description,
    line_total}], declared_total}] with line_total as raw text (e.g. "RM160",
    "RM RM 40") that _amount resolves to Decimal."""
    sections = []
    for row in doc.rows_for("budget_sections"):
        payload = _field_payload(row)
        section = None
        for candidate in (payload.get("normalised"), payload.get("raw")):
            if isinstance(candidate, dict):
                section = candidate
                break
            if isinstance(candidate, str) and candidate.strip().startswith("{"):
                try:
                    section = json.loads(candidate)
                except json.JSONDecodeError:
                    section = None
                if section:
                    break
        if not isinstance(section, dict):
            continue
        items = []
        for it in section.get("items") or []:
            if isinstance(it, dict):
                items.append({
                    "description": it.get("description"),
                    "line_total": _amount(it.get("line_total")),
                    "row": row,
                })
        declared = _amount(section.get("declared_total")) if section.get("declared_total") else None
        sections.append({
            "section_name": section.get("section_name") or "Budget",
            "items": [i for i in items if i["line_total"] is not None],
            "skipped_items": [i for i in items if i["line_total"] is None],
            "declared_total": declared,
            "row": row,
        })
    return sections


def _budget_item_tier_amount(row: dict, tier: str) -> Decimal | None:
    """A budget_items row's value is one item: {"item": ..., "proposed_rm":
    {"raw","normalised"}, ...} stored as a JSON string in raw or as a dict in
    normalised (user edits may also replace it with plain text)."""
    payload = _field_payload(row)
    item = None
    for candidate in (payload.get("raw"), payload.get("normalised")):
        if isinstance(candidate, dict):
            item = candidate
            break
        if isinstance(candidate, str) and candidate.strip().startswith("{"):
            try:
                item = json.loads(candidate)
            except json.JSONDecodeError:
                item = None
            if item:
                break
    if not isinstance(item, dict):
        return None
    return _amount(item.get(f"{tier}_rm"))


def _declared_total(doc: _Doc, tier: str) -> Decimal | None:
    rows = doc.rows_for(f"budget_total_{tier}")
    for row in rows:
        payload = _field_payload(row)
        # normalised may be stored as a JSON-serialised Decimal string
        value = payload.get("normalised")
        if value is None:
            value = payload.get("raw")
        amount = _amount(value)
        if amount is not None:
            return amount
    return None


# ---------- BM date handling for cross-document comparison ----------

def _iso_dates_from_value(payload: dict) -> tuple[list, bool]:
    """Return (sorted ISO date strings, unparseable?) from one event_dates row.
    Ranges '5-6 Dis 2026' expand to each day (capped). Defensive: recursion
    output is flattened in case normalised holds nested lists."""
    normalised = payload.get("normalised")
    if isinstance(normalised, dict):
        try:
            start = date.fromisoformat(str(normalised["start"]))
            end = date.fromisoformat(str(normalised.get("end", normalised["start"])))
        except (ValueError, KeyError, TypeError):
            return [], False
        if end < start:
            return [], True
        days = min((end - start).days + 1, RANGE_DAY_CAP)
        return [(start + timedelta(days=i)).isoformat() for i in range(days)], False
    if isinstance(normalised, str):
        try:
            return [date.fromisoformat(normalised).isoformat()], False
        except ValueError:
            pass
    raw = _raw_text(payload)
    if raw is None:
        return [], False
    got = normalize_date(raw)
    if got.value is None:
        return [], bool(got.warning)
    if isinstance(got.value, list):
        flat: list = []
        for v in got.value:
            iso, _ = _iso_dates_from_value({"normalised": v})
            flat.extend(iso)
        return flat, False
    return _iso_dates_from_value({"normalised": got.value})


def _doc_date_set(doc: _Doc) -> list:
    dates: set = set()
    for row in doc.rows_for("event_dates"):
        payload = _field_payload(row)
        iso, _ = _iso_dates_from_value(payload)
        for value in iso:
            # defensive: flatten any nested lists before adding to the set
            if isinstance(value, list):
                dates.update(str(v) for v in value)
            else:
                dates.add(str(value))
    return sorted(dates)


def _doc_venue(doc: _Doc, checklist: dict) -> str | None:
    for row in doc.rows_for("venue"):
        raw = _raw_text(_field_payload(row))
        if raw:
            return _normalize_venue(raw, checklist)
    return None


def _norm_key(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", str(text).lower()).strip()


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip()


def _normalize_venue(raw: str, checklist: dict) -> str:
    """Map a venue through the config alias table to its canonical name;
    otherwise return the collapsed original casing."""
    key = _norm_key(raw)
    aliases = checklist.get("venue_aliases", {})
    for alias, canonical in aliases.items():
        if _norm_key(alias) == key:
            return canonical
    for alias, canonical in aliases.items():
        alias_key = _norm_key(alias)
        if len(alias_key) < 3:
            # short acronyms (DKA, DTC) only match as whole words, not substrings
            if re.search(rf"(^| ){re.escape(alias_key)}( |$)", key):
                return canonical
        elif alias_key in key:
            return canonical
    return _collapse(raw)


# ---------- section matching ----------

_LEADING_NUMBERS = re.compile(
    r"^\s*(?:(?:\d+(?:[.,]\d+)*|[a-z]|[ivx]+)\s+)+"
)


def _heading_key(text: str) -> str:
    """Normalize a section heading for matching: lowercase, punctuation to
    spaces, strip leading outline numbers (1., 2.0, B, iii) and collapse
    whitespace."""
    key = _norm_key(text)
    key = _LEADING_NUMBERS.sub("", key).strip()
    return key or _norm_key(text)


def _section_found(aliases: list, present_sections: list) -> bool:
    present = [_heading_key(s) for s in present_sections]
    for alias in aliases:
        alias_key = _heading_key(alias)
        if not alias_key:
            continue
        for heading in present:
            if not heading:
                continue
            if alias_key == heading or alias_key in heading or heading in alias_key:
                return True
    return False


# ---------- rule implementations ----------

def _check_budget_intra(doc: _Doc, out: list) -> None:
    # Preferred source: LLM-extracted budget sections (Sumber Kewangan /
    # Anggaran Perbelanjaan), each with its own declared_total. All arithmetic
    # is Decimal in Python; the LLM never computes sums (skill rule: no LLM math).
    sections = _doc_budget_sections(doc)
    if sections:
        _check_budget_sections(doc, sections, out)
        return
    # Legacy fallback: tier-based budget_items + budget_total_* rows.
    item_rows = doc.rows_for("budget_items")
    any_budget = bool(item_rows) or any(
        _declared_total(doc, t) is not None for t in TIERS
    )
    if not any_budget:
        return
    _check_budget_tiers(doc, item_rows, out)


def _check_budget_sections(doc: _Doc, sections: list, out: list) -> None:
    for sec in sections:
        name = sec["section_name"]
        amounts = [i["line_total"] for i in sec["items"]]
        declared = sec["declared_total"]
        if not amounts and declared is None:
            continue
        evidence = [ _evidence(doc.file_name, i["row"]) for i in sec["items"] ]
        if sec["skipped_items"]:
            evidence += [ _evidence(doc.file_name, i["row"]) for i in sec["skipped_items"] ]
        if declared is not None and amounts:
            # computed strictly in Python (Decimal), rounded to 2dp
            computed = sum(amounts, Decimal("0.00")).quantize(Decimal("0.01"))
            if abs(computed - declared) > BUDGET_SUM_TOLERANCE:
                out.append(Finding(
                    "BUDGET_SUM_MISMATCH", CRITICAL_ERROR,
                    f"{doc.file_name} ({name}): sum of line items "
                    f"(RM {computed}) does not match the declared total "
                    f"(RM {declared}).",
                    {"computed_total": str(computed), "declared_total": str(declared),
                     "section_name": name},
                    evidence,
                    f"Correct the declared total in {name} to RM {computed} or fix "
                    f"the line items in {doc.file_name}.",
                ))
            else:
                out.append(Finding(
                    "BUDGET_SUM_OK", PASSED,
                    f"{doc.file_name} ({name}): line items sum to the declared "
                    f"total (RM {declared}).",
                    {"total": str(declared), "section_name": name},
                    evidence,
                ))
        elif declared is None and amounts:
            out.append(Finding(
                "BUDGET_TOTAL_MISSING", WARNING,
                f"{doc.file_name} ({name}): line items are listed but the section "
                f"states no declared total.",
                {"line_item_count": len(amounts), "section_name": name},
                evidence,
                f"State the section total in {name} so the sum can be verified.",
            ))


def _check_budget_tiers(doc: _Doc, item_rows: list, out: list) -> None:
    for tier in TIERS:
        declared = _declared_total(doc, tier)
        amounts = [a for a in (_budget_item_tier_amount(r, tier) for r in item_rows) if a is not None]
        if declared is not None and amounts:
            computed = sum(amounts, Decimal("0.00"))
            if computed != declared:
                out.append(Finding(
                    "BUDGET_SUM_MISMATCH", CRITICAL_ERROR,
                    f"{doc.file_name}: sum of {tier} budget items (RM {computed}) "
                    f"does not match the declared {tier} total (RM {declared}).",
                    {"computed_total": str(computed), "declared_total": str(declared)},
                    [_evidence(doc.file_name, r) for r in doc.rows_for(f"budget_total_{tier}")[:1]] +
                    [_evidence(doc.file_name, r) for r in item_rows],
                    f"Correct the declared {tier} total to RM {computed} or fix the "
                    f"line items in {doc.file_name}.",
                ))
            else:
                out.append(Finding(
                    "BUDGET_SUM_OK", PASSED,
                    f"{doc.file_name}: {tier} line items sum exactly to the declared "
                    f"total (RM {declared}).",
                    {"total": str(declared)},
                    [_evidence(doc.file_name, r) for r in item_rows],
                ))
        elif declared is None and amounts:
            out.append(Finding(
                "BUDGET_TOTAL_MISSING", WARNING,
                f"{doc.file_name}: {tier} budget items are listed but no declared "
                f"{tier} total was extracted.",
                {"line_item_count": len(amounts)},
                [_evidence(doc.file_name, r) for r in item_rows],
                f"State the {tier} total in {doc.file_name} so the sum can be verified.",
            ))


def _check_budget_parity(docs: list, out: list) -> None:
    for tier in TIERS:
        totals = {}
        for doc in docs:
            declared = _declared_total(doc, tier)
            if declared is not None:
                totals[doc.file_name] = declared
        if len(totals) < 2:
            continue
        distinct = sorted(set(totals.values()), key=str)
        if len(distinct) > 1:
            out.append(Finding(
                "BUDGET_PARITY_MISMATCH", CRITICAL_ERROR,
                f"Declared {tier} totals differ across documents: "
                + ", ".join(f"{name} RM {total}" for name, total in sorted(totals.items())) + ".",
                {name: str(total) for name, total in sorted(totals.items())},
                [_evidence(doc.file_name, doc.rows_for(f"budget_total_{tier}")[0])
                 for doc in docs if _declared_total(doc, tier) is not None],
                f"Reconcile the {tier} totals so every document in the event states "
                f"the same amount.",
            ))
        else:
            out.append(Finding(
                "BUDGET_PARITY_OK", PASSED,
                f"All documents state the same {tier} total "
                f"(RM {distinct[0]}).",
                {"total": str(distinct[0])},
            ))


def _check_dates(docs: list, out: list) -> None:
    for doc in docs:
        for row in doc.rows_for("event_dates"):
            payload = _field_payload(row)
            iso, unparseable = _iso_dates_from_value(payload)
            if unparseable:
                out.append(Finding(
                    "DATE_UNPARSEABLE", WARNING,
                    f"{doc.file_name}: event date '{_raw_text(payload)}' could not be "
                    f"normalised to a calendar date.",
                    {"raw": _raw_text(payload)},
                    [_evidence(doc.file_name, row)],
                    "Correct the date format in the document, or edit the field value "
                    "before re-running the audit.",
                ))
    dated = {doc.file_name: _doc_date_set(doc) for doc in docs}
    dated = {name: dates for name, dates in dated.items() if dates}
    if len(dated) < 2:
        return
    date_sets = [set(d) for d in dated.values()]
    all_equal = all(s == date_sets[0] for s in date_sets)
    if all_equal:
        out.append(Finding(
            "DATE_CONSISTENCY_OK", PASSED,
            "Event dates are consistent across all documents.",
            {name: dates for name, dates in sorted(dated.items())},
        ))
        return
    any_disjoint = any(
        not a & b for i, a in enumerate(date_sets) for b in date_sets[i + 1:]
    )
    severity = CRITICAL_ERROR if any_disjoint else WARNING
    out.append(Finding(
        "DATE_MISMATCH", severity,
        "Event dates differ across documents: "
        + "; ".join(f"{name}: {', '.join(dates)}" for name, dates in sorted(dated.items())) + ".",
        {name: dates for name, dates in sorted(dated.items())},
        [_evidence(doc.file_name, doc.rows_for("event_dates")[0])
         for doc in docs if _doc_date_set(doc)],
        "Align the event dates in every document (same start and end date) "
        "before submission.",
    ))


def _check_venues(docs: list, out: list, checklist: dict) -> None:
    venues = {}
    for doc in docs:
        venue = _doc_venue(doc, checklist)
        if venue:
            venues[doc.file_name] = venue
    if len(venues) < 2:
        return
    distinct = sorted(set(venues.values()))
    if len(distinct) > 1:
        out.append(Finding(
            "VENUE_MISMATCH", CRITICAL_ERROR,
            "Venue differs across documents: "
            + "; ".join(f"{name}: {venue}" for name, venue in sorted(venues.items())) + ".",
            {name: venue for name, venue in sorted(venues.items())},
            [_evidence(doc.file_name, doc.rows_for("venue")[0])
             for doc in docs if _doc_venue(doc, checklist)],
            "State the same venue (same hall/room) in every document, or edit the "
            "venue fields if one document is wrong.",
        ))
    else:
        out.append(Finding(
            "VENUE_CONSISTENCY_OK", PASSED,
            f"Venue is consistent across all documents ({distinct[0]}).",
            {"venue": distinct[0]},
        ))


def _check_checklist(doc: _Doc, out: list, checklist: dict) -> None:
    doc_config = checklist.get("doc_types", {}).get(doc.doc_type)
    if not doc_config:
        return
    severities = checklist.get("severities", {})
    present = doc.present_sections or []

    missing_mandatory = []
    for section in doc_config.get("mandatory_sections", []):
        if not _section_found(section.get("aliases", []), present):
            missing_mandatory.append(section["name"])
        else:
            pass
    if missing_mandatory:
        out.append(Finding(
            "SECTION_MISSING", severities.get("missing_mandatory_section", CRITICAL_ERROR),
            f"{doc.file_name} ({doc_config.get('label', doc.doc_type)}): mandatory "
            f"section(s) not found: {', '.join(missing_mandatory)}.",
            {"missing_sections": missing_mandatory, "present_sections": present},
            [],
            f"Add the missing section(s) to {doc.file_name} with the standard HEP "
            f"heading(s): {', '.join(missing_mandatory)}.",
        ))
    else:
        out.append(Finding(
            "SECTION_CHECK_OK", PASSED,
            f"{doc.file_name}: all mandatory sections are present.",
            {"sections_checked": [s["name"] for s in doc_config.get("mandatory_sections", [])]},
        ))

    missing_recommended = [
        s["name"] for s in doc_config.get("recommended_sections", [])
        if not _section_found(s.get("aliases", []), present)
    ]
    if missing_recommended:
        out.append(Finding(
            "SECTION_RECOMMENDED_MISSING", severities.get("missing_recommended_section", WARNING),
            f"{doc.file_name}: recommended section(s) not found: "
            f"{', '.join(missing_recommended)}.",
            {"missing_sections": missing_recommended},
            [],
            f"Consider adding {', '.join(missing_recommended)} — usually expected by "
            f"HEP reviewers.",
        ))

    mandatory_fields = [
        f["field_name"] for f in doc_config.get("mandatory_fields", [])
        if not any(_raw_text(_field_payload(r)) for r in doc.rows_for(f["field_name"]))
    ]
    if mandatory_fields:
        out.append(Finding(
            "FIELD_MISSING", severities.get("missing_mandatory_field", WARNING),
            f"{doc.file_name}: mandatory field(s) absent or empty: "
            f"{', '.join(mandatory_fields)}.",
            {"missing_fields": mandatory_fields},
            [],
            f"Fill in {', '.join(mandatory_fields)} in {doc.file_name}, or edit the "
            f"extracted values in the review screen.",
        ))
    else:
        out.append(Finding(
            "FIELD_CHECK_OK", PASSED,
            f"{doc.file_name}: all mandatory fields are present.",
            {"fields_checked": [f["field_name"] for f in doc_config.get("mandatory_fields", [])]},
        ))


# ---------- entrypoint ----------

def run_audit(documents: list, fields: list, checklist: dict | None = None) -> list:
    """Evaluate all rules over one event's data.

    documents: [{id, file_name, doc_type, present_sections: [str]}]
    fields:    ExtractedField rows [{document_id, field_name, field_value,
               source_quote, location}] (JSON field_value).
    Returns Findings sorted CRITICAL_ERROR -> WARNING -> PASSED.
    """
    checklist = checklist or load_checklist()
    rows_by_doc: dict = {}
    for row in fields:
        rows_by_doc.setdefault(row.get("document_id"), []).append(row)

    docs = [
        _Doc(
            id=d["id"],
            file_name=d.get("file_name") or "unknown",
            doc_type=d.get("doc_type") or "other",
            present_sections=d.get("present_sections") or [],
            rows=rows_by_doc.get(d["id"], []),
        )
        for d in documents
    ]

    out: list = []
    for doc in docs:
        _check_budget_intra(doc, out)
        _check_checklist(doc, out, checklist)
    if len(docs) > 1:
        _check_budget_parity(docs, out)
        _check_dates(docs, out)
        _check_venues(docs, out, checklist)

    out.sort(key=lambda f: (SEVERITY_ORDER.get(f.severity, 9), f.rule_code, f.message))
    return out


def summarize(findings: list) -> dict:
    counts = {CRITICAL_ERROR: 0, WARNING: 0, PASSED: 0}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
    if counts[CRITICAL_ERROR]:
        verdict = "FAIL"
    elif counts[WARNING]:
        verdict = "PASS_WITH_WARNINGS"
    else:
        verdict = "PASS"
    return {"counts": counts, "verdict": verdict}
