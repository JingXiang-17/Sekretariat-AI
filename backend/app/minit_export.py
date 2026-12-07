"""Formal BM Minit Mesyuarat rendering (F4/F10, workflow doc stage 4A).

Renders a structured Minit dict into .docx: docxtpl when
templates/minit_template.docx exists, otherwise a clean python-docx layout.
Zero-Fabrication Rule: any missing value becomes the explicit blank marker
[TIDAK DINYATAKAN] — never inferred, never guessed.

The router (router_minit) owns LLM drafting; this module only renders.
"""
import io
import json
import re
from pathlib import Path

BLANK = "[TIDAK DINYATAKAN]"

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
MINIT_TEMPLATE = TEMPLATES_DIR / "minit_template.docx"


def _blank(value) -> str:
    """Return the value as a string, or the explicit blank marker if absent/empty."""
    if value is None:
        return BLANK
    if isinstance(value, str):
        text = value.strip()
        return text if text else BLANK
    if isinstance(value, (list, dict)):
        return json.dumps(value, default=str)
    return str(value)


def _normalize_minit(minit: dict) -> dict:
    """Fill every expected slot, so Jinja/python-docx rendering can never
    produce a silently missing field (zero-fabrication skill)."""
    attendance = minit.get("attendance") or []
    agenda_items = minit.get("agenda_items") or []
    action_items = minit.get("action_items") or []

    return {
        "meeting_title": _blank(minit.get("meeting_title")),
        "meeting_date": _blank(minit.get("meeting_date")),
        "meeting_time": _blank(minit.get("meeting_time")),
        "meeting_venue": _blank(minit.get("meeting_venue")),
        "chairperson": _blank(minit.get("chairperson")),
        "attendance": [
            {"name": _blank(a.get("name")), "role": _blank(a.get("role"))}
            for a in attendance if isinstance(a, dict)
        ],
        "agenda_items": [
            {
                "title": _blank(a.get("title")),
                "discussion": _blank(a.get("discussion")),
                "decision": _blank(a.get("decision")),
            }
            for a in agenda_items if isinstance(a, dict)
        ],
        "action_items": [
            {"task": _blank(a.get("task")), "pic": _blank(a.get("pic")),
             "deadline": _blank(a.get("deadline"))}
            for a in action_items if isinstance(a, dict)
        ],
    }


def _sanitize(value: str) -> str:
    """docxtpl runs Jinja2: strip template syntax characters from data values."""
    return re.sub(r"[{}]", "", str(value))


def render_minit_docx(minit: dict) -> bytes:
    """Render the Minit to .docx bytes. Uses docxtpl + the club template when
    present; otherwise falls back to a clean python-docx layout."""
    data = _normalize_minit(minit)
    if MINIT_TEMPLATE.exists():
        return _render_with_docxtpl(data)
    return _render_with_python_docx(data)


def _render_with_docxtpl(data: dict) -> bytes:
    from docxtpl import DocxTemplate

    tpl = DocxTemplate(str(MINIT_TEMPLATE))
    context = {
        **{k: _sanitize(v) for k, v in data.items()
           if not isinstance(v, list)},
        "attendance": [{k: _sanitize(v) for k, v in a.items()} for a in data["attendance"]],
        "agenda_items": [{k: _sanitize(v) for k, v in a.items()} for a in data["agenda_items"]],
        "action_items": [{k: _sanitize(v) for k, v in a.items()} for a in data["action_items"]],
    }
    tpl.render(context)
    buf = io.BytesIO()
    tpl.save(buf)
    return buf.getvalue()


def _render_with_python_docx(data: dict) -> bytes:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    doc.add_heading(data["meeting_title"], level=0)
    doc.add_heading("Maklumat Mesyuarat", level=1)
    for label, value in (
        ("Tarikh", data["meeting_date"]),
        ("Masa", data["meeting_time"]),
        ("Tempat", data["meeting_venue"]),
        ("Pengerusi", data["chairperson"]),
    ):
        para = doc.add_paragraph()
        para.add_run(f"{label}: ").bold = True
        para.add_run(value)

    doc.add_heading("Kehadiran", level=1)
    if data["attendance"]:
        table = doc.add_table(rows=1, cols=2)
        table.style = "Table Grid"
        table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Nama", "Jawatan"
        for member in data["attendance"]:
            row = table.add_row().cells
            row[0].text, row[1].text = member["name"], member["role"]
    else:
        doc.add_paragraph(BLANK)

    doc.add_heading("Perkara Dibincang", level=1)
    if data["agenda_items"]:
        for i, item in enumerate(data["agenda_items"], start=1):
            doc.add_heading(f"{i}. {item['title']}", level=2)
            doc.add_paragraph("Perbincangan: " + item["discussion"])
            para = doc.add_paragraph()
            para.add_run("Keputusan: ").bold = True
            para.add_run(item["decision"])
    else:
        doc.add_paragraph(BLANK)

    doc.add_heading("Tindakan", level=1)
    if data["action_items"]:
        table = doc.add_table(rows=1, cols=3)
        table.style = "Table Grid"
        header = table.rows[0].cells
        header[0].text, header[1].text, header[2].text = "Tugas", "PIC", "Tamat Tempoh"
        for item in data["action_items"]:
            row = table.add_row().cells
            row[0].text, row[1].text, row[2].text = (
                item["task"], item["pic"], item["deadline"])
            for cell in row:
                for p in cell.paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(10)
    else:
        doc.add_paragraph(BLANK)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
