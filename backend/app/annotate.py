"""Annotate findings directly inside the ORIGINAL document bytes.

- .docx: python-docx highlights the offending runs (WD_COLOR_INDEX.YELLOW)
  and appends a "[AUDIT] ..." comment-style annotation paragraph right after
  the flagged paragraph, plus a fix note ("Fix dicadangkan: ...").
- .pdf: pypdf + fpdf2 overlay — we cannot reflow a PDF, so each page's
  matching text line gets a yellow highlight rect and a margin note box with
  the error + recommended fix (English, per the non-document language rule).

Anchoring is text-search based: each finding's evidence (quoted_snippet,
wrong value, declared totals) is searched in the document; lines that match
are annotated. Nothing is silently changed — text stays, marks are added.
"""
import io
import re
from pathlib import Path

from docx import Document as DocxDocument
from docx.enum.text import WD_COLOR_INDEX
from pypdf import PdfReader, PdfWriter
from fpdf import FPDF


def annotate_document(content: bytes, file_name: str, targets: list) -> bytes:
    """Return annotated bytes for .docx / .pdf; passthrough for anything else.
    targets: FixTarget dicts (message, wrong_value, suggested_value,
    evidence[{quoted_snippet, location}], rule_code, severity)."""
    name = (file_name or "").lower()
    if name.endswith(".docx"):
        return _annotate_docx(content, targets)
    if name.endswith(".pdf"):
        return _annotate_pdf(content, targets)
    return content


# ---------- shared anchoring ----------

def _anchor_texts(target: dict) -> list[str]:
    """Strings that identify where this finding lives, best-first."""
    keys = []
    wrong = (target.get("wrong_value") or "").strip()
    if wrong:
        keys.append(wrong)
    for ev in target.get("evidence") or []:
        snippet = (ev.get("quoted_snippet") or "").strip()
        if snippet:
            # the snippet itself, then its first lines (PDF rows)
            keys.append(snippet)
            for line in snippet.split("\n"):
                line = line.strip()
                if len(line) >= 6:
                    keys.append(line)
    return keys


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


# ---------- DOCX ----------

def _annotate_docx(content: bytes, targets: list) -> bytes:
    doc = DocxDocument(io.BytesIO(content))
    note_no = 0

    for target in targets:
        anchors = _anchor_texts(target)
        if not anchors:
            continue
        hits = 0
        for para in list(doc.paragraphs):
            if hits >= 3:  # annotate up to 3 lines per finding
                break
            p_norm = _norm(para.text)
            anchor = next((a for a in anchors if _norm(a) and _norm(a) in p_norm), None)
            if anchor is None:
                # table cells too
                continue
            hits += 1
            _highlight_in_paragraph(para, anchor)
            note_no += 1
            _insert_note_after(doc, para, _note_text(target), note_no)
        if hits == 0:
            # try table cells (budget tables live there)
            for table in doc.tables:
                done = False
                for row in table.rows:
                    for cell in row.cells:
                        for para in cell.paragraphs:
                            p_norm = _norm(para.text)
                            anchor = next((a for a in anchors if _norm(a) and _norm(a) in p_norm), None)
                            if anchor is not None:
                                hits += 1
                                note_no += 1
                                _highlight_in_paragraph(para, anchor)
                                para.add_run("  ⚠ " + _note_text(target, short=True))
                                done = hits >= 2
                                break
                        if done:
                            break
                    if done:
                        break
                if done:
                    break

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _highlight_in_paragraph(para, anchor: str) -> None:
    """Yellow-highlight the anchor text inside the paragraph's runs."""
    anchor_norm = _norm(anchor)
    for run in para.runs:
        r_norm = _norm(run.text)
        if r_norm and anchor_norm and anchor_norm in r_norm:
            run.font.highlight_color = WD_COLOR_INDEX.YELLOW


def _insert_note_after(doc, para, text: str, note_no: int) -> None:
    """A comment-style annotation paragraph directly below the flagged one."""
    from docx.shared import Pt

    new_para = _insert_paragraph_after(para)
    run = new_para.add_run(f"[AUDIT {note_no}] {text}")
    run.font.highlight_color = WD_COLOR_INDEX.BRIGHT_GREEN
    run.font.size = Pt(9)


def _insert_paragraph_after(para):
    from docx.oxml.ns import qn
    from copy import deepcopy
    from docx.text.paragraph import Paragraph

    new_p = deepcopy(para._p)
    # clear copied content, keep paragraph properties
    for child in list(new_p):
        if child.tag != qn("w:pPr"):
            new_p.remove(child)
    para._p.addnext(new_p)
    return Paragraph(new_p, para._parent)


def _note_text(target: dict, short: bool = False) -> str:
    wrong = target.get("wrong_value")
    suggested = target.get("suggested_value")
    fix = f" | Recommended fix: {suggested}" if suggested else ""
    base = f"{target.get('rule_code', 'FINDING')}: {target.get('message', '')}{fix}"
    return base if not short else f"{target.get('rule_code')}{fix}"


# ---------- PDF ----------

def _annotate_pdf(content: bytes, targets: list) -> bytes:
    reader = PdfReader(io.BytesIO(content))
    writer = PdfWriter()
    notes: list[str] = []  # margin note lines, per page
    page_notes: dict[int, list[str]] = {}

    for page_no, page in enumerate(reader.pages):
        try:
            page_text = page.extract_text() or ""
        except Exception:
            page_text = ""
        lines = [l.strip() for l in page_text.splitlines() if l.strip()]

        for target in targets:
            anchors = _anchor_texts(target)
            if not anchors:
                continue
            hits = 0
            for line in lines:
                if hits >= 2:
                    break
                line_norm = _norm(line)
                anchor = next((a for a in anchors if _norm(a) and _norm(a) in line_norm), None)
                if anchor is None:
                    continue
                hits += 1
                note_no = len(notes) + 1
                notes.append(_note_text(target))
                page_notes.setdefault(page_no, []).append(f"[{note_no}] {notes[-1]}")
                # mark the line: wrap the wrong value with markers when present
                marked = line
                wrong = (target.get("wrong_value") or "").strip()
                if wrong and wrong in line:
                    marked = line.replace(
                        wrong, f"[[HL]]{wrong}[[/HL]]", 1)
                else:
                    marked = f"[[HL]]{line}[[/HL]]"
                idx = lines.index(line) if line in lines else None
                if idx is not None:
                    lines[idx] = marked

    if not page_notes:
        return content  # nothing matched — hand back the original

    # Render: each original page followed by (or overlaid with) note boxes.
    # Simplest robust approach: overlay a notes strip on the RIGHT MARGIN of
    # each page with the annotations for that page.
    for page_no, page in enumerate(reader.pages):
        writer.add_page(page)
        pnotes = page_notes.get(page_no, [])
        if not pnotes:
            continue
        media = page.mediabox
        w, h = float(media.width), float(media.height)
        overlay = _notes_overlay(w, h, pnotes)
        if overlay is not None:
            writer.pages[-1].merge_page(overlay)

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _notes_overlay(width: float, height: float, notes: list[str]):
    """Yellow note boxes in the right margin of the page. Each note is
    line-clipped so long messages never break the layout, and lines are
    rendered manually (fixed x) to avoid multi_cell x-reset quirks."""
    margin_w = 150.0
    if width < 300:  # too small a page — skip overlay
        return None
    box_x0 = max(width - margin_w - 6, 6)
    pdf = FPDF(unit="pt", format=(width, height))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    y = 14.0
    for text in notes:
        wrapped_lines = _wrap(text, 34).splitlines()[:12]
        if len(wrapped_lines) == 12:
            wrapped_lines[-1] = wrapped_lines[-1][:31] + "…"
        box_h = 8 + len(wrapped_lines) * 9 + 6
        if y + box_h > height - 12:
            break
        pdf.set_fill_color(255, 244, 179)   # amber-100
        pdf.set_draw_color(217, 119, 6)     # amber-600
        pdf.set_text_color(69, 26, 3)       # amber-950
        pdf.rect(box_x0, y, margin_w, box_h, style="DF")
        pdf.set_font("Helvetica", "B", size=7)
        for line in wrapped_lines:
            pdf.set_xy(box_x0 + 4, y + 4)
            pdf.cell(margin_w - 8, 9, line)
            y += 9
        y += 14  # gap after the box (4pt padding + 6 + 4)
    out = io.BytesIO()
    pdf.output(out)
    from pypdf import PdfReader as _R
    page = _R(out).pages[0]
    return page if (page.extract_text() or "").strip() else None


def _wrap(text: str, width: int) -> str:
    words = text.split()
    lines, cur = [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return "\n".join(lines)
