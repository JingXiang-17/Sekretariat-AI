"""Kertas Kerja (event paper) .docx rendering — template-based paperwork with
ZERO LLM calls. Values come straight from verified ExtractedField rows;
any missing slot becomes the explicit blank marker [TIDAK DINYATAKAN]
(zero-fabrication, same rule as minit_export).

Generated documents use Bahasa Melayu (formal club paperwork). All helper
output for non-document purposes stays plain/English where relevant.
"""
import json
import re
from decimal import Decimal, InvalidOperation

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


def extract_text(value, fallback: str = BLANK) -> str:
    """Shared unwrapper: never let {"raw": ..., "normalised": ...} dicts
    (or their stringified forms) leak into a paragraph or table cell.

    - dict with "normalised"/"raw" -> str(normalised or raw or fallback)
    - stringified python/json dict -> parsed and unwrapped the same way
    - anything else -> cleaned str(value)
    """
    if value is None:
        return fallback
    # stringified dict (json '{"raw": ...}' or python "{'raw': ...}")
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("{") and text.endswith("}"):
            for loader in (json.loads, _ast_literal):
                try:
                    parsed = loader(text)
                except Exception:
                    continue
                if isinstance(parsed, dict):
                    value = parsed
                    break
    if isinstance(value, dict):
        if "normalised" in value or "raw" in value:
            inner = value.get("normalised")
            if inner is None or (isinstance(inner, str) and not inner.strip()):
                inner = value.get("raw")
            # nested wrapper (e.g. {"raw": {"raw": ...}}) — unwrap once more
            if isinstance(inner, dict) and ("normalised" in inner or "raw" in inner):
                return extract_text(inner, fallback)
            if isinstance(inner, (dict, list)):
                return extract_text(inner, fallback) if isinstance(inner, dict) else _join_list(inner, fallback)
            if inner is None:
                return fallback
            return str(inner).strip() or fallback
        # plain dict (a budget/ajk row): render its human-readable parts
        return _join_list(list(value.values()), fallback)
    if isinstance(value, (list, tuple)):
        return _join_list(value, fallback)
    text = str(value).strip()
    return text or fallback


def _join_list(values, fallback: str) -> str:
    parts = []
    for v in values:
        if v is None or (isinstance(v, str) and not v.strip()):
            continue
        if isinstance(v, dict):
            v = extract_text(v, "")
        if isinstance(v, (dict, list)):
            continue
        text = str(v).strip()
        if text:
            parts.append(text)
    return " · ".join(parts) if parts else fallback


def _ast_literal(text: str):
    import ast
    return ast.literal_eval(text)


def format_money(value) -> str:
    """'160', 160.0, 'RM 160' -> '160.00'. Returns BLANK when unparseable."""
    text = extract_text(value, "")
    if not text:
        return BLANK
    m = re.findall(r"\d[\d,]*(?:\.\d+)?", text)
    if not m:
        return BLANK
    try:
        return str(Decimal(m[-1].replace(",", "")).quantize(Decimal("0.01")))
    except (InvalidOperation, ValueError):
        return BLANK


def _rows_from_field(field_value) -> list[dict]:
    """ExtractedField.field_value is JSON {"raw","normalised"}; budget/ajk rows
    hold one JSON dict per row. Tolerates plain-text values (user edits)."""
    text = extract_text(field_value, "")
    if not text:
        text = str(field_value or "")
    for candidate in (text, str(field_value or "")):
        c = candidate.strip()
        if c.startswith("{") and c.endswith("}"):
            for loader in (json.loads, _ast_literal):
                try:
                    item = loader(c)
                except Exception:
                    continue
                if isinstance(item, dict):
                    return [item]
    return []


def _money(item: dict, tiers=("proposed_rm", "approved_rm", "actual_rm")) -> str:
    for tier in tiers:
        value = item.get(tier)
        if value is None:
            continue
        formatted = format_money(value)
        if formatted != BLANK:
            return formatted
    return BLANK


def _item_cells(item: dict, field_name: str) -> tuple[str, ...]:
    if field_name == "budget_items":
        return extract_text(item.get("item")), _money(item)
    return extract_text(item.get("name")), extract_text(item.get("role"))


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
    # prefer the declared total; when absent but items exist, show the computed sum
    proposed = _first_scalar_raw(fields, "budget_total_proposed")
    if proposed != BLANK:
        shown = f"RM {format_money(proposed)}"
    else:
        shown = _computed_total(fields)
    para = doc.add_paragraph()
    para.add_run("Jumlah Cadangan: ").bold = True
    para.add_run(shown)
    for field_name, label in (
        ("budget_total_approved", "Jumlah Diluluskan"),
        ("budget_total_actual", "Jumlah Sebenar"),
    ):
        value = _first_scalar_raw(fields, field_name)
        para = doc.add_paragraph()
        para.add_run(f"{label}: ").bold = True
        para.add_run(f"RM {format_money(value)}" if value != BLANK else BLANK)

    doc.add_heading("AJK Pelaksana", level=1)
    _add_table(doc, fields, "ajk_list")

    doc.add_heading("Nota", level=1)
    doc.add_paragraph(
        f"Dokumen ini dijana daripada medan yang telah disemak dalam sistem. "
        f"Sebarang maklumat yang tiada ditandakan {BLANK}.")

    return io_bytes(doc)


def _first_scalar(fields: dict, field_name: str) -> str:
    value = _first_scalar_raw(fields, field_name)
    if value == BLANK:
        return BLANK
    # keep human-readable scalars as-is; money fields are formatted by callers
    return value


def _first_scalar_raw(fields: dict, field_name: str) -> str:
    for row in fields.get(field_name, []):
        text = extract_text(row.get("field_value"), "")
        if text:
            return text
    return BLANK


def _computed_total(fields: dict) -> str:
    """Sum of budget item amounts (Python Decimal), formatted 'RM x.00'."""
    total = Decimal("0.00")
    any_item = False
    for row in fields.get("budget_items", []):
        for item in _rows_from_field(row.get("field_value")):
            formatted = _money(item)
            if formatted == BLANK:
                continue
            any_item = True
            total += Decimal(formatted)
    if not any_item:
        return BLANK
    return f"RM {total.quantize(Decimal('0.01'))}"


def _add_table(doc, fields: dict, field_name: str) -> None:
    header = TABLE_FIELDS[field_name]
    rows = []
    for row in fields.get(field_name, []):
        for item in _rows_from_field(row.get("field_value")):
            cells = _item_cells(item, field_name)
            # a budget row with no parseable amount still shows the description
            if field_name == "budget_items" and cells[1] == BLANK and cells[0] == BLANK:
                continue
            rows.append(cells)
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
