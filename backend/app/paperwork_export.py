"""Kertas Kerja (event paper) .docx rendering — template-based paperwork with
ZERO LLM calls. Values come straight from verified ExtractedField rows;
any missing slot becomes the explicit blank marker [TIDAK DINYATAKAN]
(zero-fabrication, same rule as minit_export).

No .docx template file exists in the repo, so this uses a clean python-docx
layout matching minit_export.py's fallback style.
"""
import json

from .minit_export import BLANK, _blank

# Slot order for the summary section (um_checklist.json kertas_kerja mandatory fields)
SCALARS = (
    ("event_name", "Nama Program"),
    ("event_dates", "Tarikh Program"),
    ("venue", "Tempat"),
    ("organizer", "Anjuran"),
    ("objective", "Objektif"),
)

TABLE_FIELDS = {"budget_items": ("Butiran", "Jumlah (RM)"), "ajk_list": ("Nama", "Jawatan")}


def _rows_from_field(field_value: str) -> list[dict]:
    """ExtractedField.field_value is JSON {"raw","normalised"}; budget/ajk rows
    hold one JSON dict per row. Tolerates plain-text values (user edits)."""
    try:
        payload = json.loads(field_value or "null")
    except (TypeError, json.JSONDecodeError):
        return []
    if not isinstance(payload, dict):
        return []
    for candidate in (payload.get("raw"), payload.get("normalised")):
        if isinstance(candidate, dict):
            return [candidate]
        if isinstance(candidate, str) and candidate.strip().startswith("{"):
            try:
                item = json.loads(candidate)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                return [item]
    return []


def _money(item: dict, tiers=("proposed_rm", "approved_rm", "actual_rm")) -> str:
    for tier in tiers:
        value = item.get(tier)
        if value is None:
            continue
        if isinstance(value, dict):
            value = value.get("normalised") or value.get("raw")
        if value is not None:
            return _blank(value)
    return BLANK


def _item_cells(item: dict, field_name: str) -> tuple[str, ...]:
    if field_name == "budget_items":
        return _blank(item.get("item")), _money(item)
    return _blank(item.get("name")), _blank(item.get("role"))


def render_paperwork_docx(event_title: str, fields: dict) -> bytes:
    """fields: {field_name: [ExtractedField-like dicts with field_value]}.
    Renders Kertas Kerja summary + tables; missing slots show BLANK."""
    from docx import Document

    doc = Document()
    name = _first_scalar(fields, "event_name")
    doc.add_heading(name if name != BLANK else (event_title or BLANK), level=0)

    doc.add_heading("Maklumat Program", level=1)
    for field_name, label in SCALARS:
        para = doc.add_paragraph()
        para.add_run(f"{label}: ").bold = True
        para.add_run(_first_scalar(fields, field_name))

    doc.add_heading("Belanjawan", level=1)
    _add_table(doc, fields, "budget_items")

    doc.add_heading("Jumlah", level=1)
    for field_name, label in (
        ("budget_total_proposed", "Jumlah Cadangan"),
        ("budget_total_approved", "Jumlah Diluluskan"),
        ("budget_total_actual", "Jumlah Sebenar"),
    ):
        para = doc.add_paragraph()
        para.add_run(f"{label}: ").bold = True
        para.add_run(_first_scalar(fields, field_name))

    doc.add_heading("AJK Pelaksana", level=1)
    _add_table(doc, fields, "ajk_list")

    doc.add_heading("Nota", level=1)
    doc.add_paragraph(
        f"Dokumen ini dijana daripada medan yang telah disemak dalam sistem. "
        f"Sebarang maklumat yang tiada ditandakan {BLANK}.")

    buf = io_bytes(doc)
    return buf


def _first_scalar(fields: dict, field_name: str) -> str:
    for row in fields.get(field_name, []):
        value = row.get("field_value") or ""
        try:
            payload = json.loads(value)
        except (TypeError, json.JSONDecodeError):
            payload = {"raw": value}
        if isinstance(payload, dict):
            text = payload.get("normalised")
            if text is None:
                text = payload.get("raw")
            if isinstance(text, (dict, list)):
                text = json.dumps(text, default=str)
            if text is not None and str(text).strip():
                return str(text)
        elif value.strip():
            return value
    return BLANK


def _add_table(doc, fields: dict, field_name: str) -> None:
    header = TABLE_FIELDS[field_name]
    rows = []
    for row in fields.get(field_name, []):
        for item in _rows_from_field(row.get("field_value")):
            rows.append(_item_cells(item, field_name))
    if not rows:
        doc.add_paragraph(BLANK)
        return
    table = doc.add_table(rows=1, cols=len(header))
    table.style = "Table Grid"
    for i, label in enumerate(header):
        table.rows[0].cells[i].text = label
    for cells in rows:
        row = table.add_row().cells
        for i, value in enumerate(cells):
            row[i].text = value


def io_bytes(doc) -> "bytes":
    import io
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
