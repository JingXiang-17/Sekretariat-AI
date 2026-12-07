"""Audit report rendering (F10): .docx via python-docx, .pdf via fpdf2.

Both are pure-Python (no LibreOffice/WeasyPrint) so the backend deploys
cleanly on Railway/Render. fpdf2 core fonts are latin-1 only; BM text is
fully latin-1 safe, but evidence snippets are defensively transliterated
for the PDF path so unusual characters never crash an export.
"""
import html
import unicodedata

SEVERITY_LABEL_BM = {
    "PASSED": "LULUS",
    "WARNING": "AMARAN",
    "CRITICAL_ERROR": "RALAT KRITIKAL",
}

SEVERITY_COLORS = {
    "PASSED": (0x1B, 0x5E, 0x20),      # green
    "WARNING": (0xE6, 0x5C, 0x00),     # orange
    "CRITICAL_ERROR": (0xB7, 0x1C, 0x1C),  # red
}


def _latin1(text: str) -> str:
    """fpdf2 core-font safe: NFKD-transliterate then drop anything non-latin-1."""
    text = unicodedata.normalize("NFKD", str(text))
    return text.encode("latin-1", "replace").decode("latin-1")


def _snippets(findings: list) -> list:
    seen: set = set()
    out = []
    for f in findings:
        for ev in _get(f, "evidence_snippets") or []:
            key = (ev.get("file_name"), ev.get("location"), ev.get("quoted_snippet"))
            if key not in seen:
                seen.add(key)
                out.append(ev)
    return out


def _get(finding, key: str, default=None):
    """Findings arrive as dicts (router) or dataclasses (unit tests)."""
    if isinstance(finding, dict):
        return finding.get(key, default)
    return getattr(finding, key, default)


def _wrap(text: str, width: int) -> str:
    return html.escape(str(text))[:width]


# ---------- DOCX ----------

def render_audit_docx(title: str, findings: list, counts: dict, verdict: str) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    doc = Document()
    doc.add_heading(title, level=0)
    intro = doc.add_paragraph("Laporan audit pematuhan dijana secara automatik oleh "
                              "Sekretariat AI — penilaian peraturan ditentukan secara "
                              "deterministik (tiada AI dalam pengiraan).")
    intro.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # Executive summary table
    doc.add_heading("Ringkasan Eksekutif", level=1)
    table = doc.add_table(rows=5, cols=2)
    table.style = "Table Grid"
    rows = [
        ("Keputusan", verdict),
        ("Jumlah Ralat Kritikal", str(counts.get("CRITICAL_ERROR", 0))),
        ("Jumlah Amaran", str(counts.get("WARNING", 0))),
        ("Jumlah Semakan Lulus", str(counts.get("PASSED", 0))),
        ("Jumlah Penemuan", str(sum(counts.get(s, 0) for s in counts))),
    ]
    for i, (label, value) in enumerate(rows):
        table.cell(i, 0).text = label
        table.cell(i, 1).text = value

    # Findings
    doc.add_heading("Penemuan Audit", level=1)
    for f in findings:
        severity = _get(f, "severity", "PASSED")
        color = RGBColor(*SEVERITY_COLORS.get(severity, (0, 0, 0)))
        para = doc.add_paragraph()
        run = para.add_run(f"[{SEVERITY_LABEL_BM.get(severity, severity)}] "
                           f"{_get(f, 'rule_code', '')} — {_get(f, 'message', '')}")
        run.bold = True
        run.font.color.rgb = color

        values = _get(f, "conflicting_values")
        if values:
            doc.add_paragraph("Nilai berkonflik: " + str(values))
        if _get(f, "suggested_fix"):
            doc.add_paragraph("Cadangan pembetulan: " + str(_get(f, "suggested_fix")))

    # Evidence appendix
    snippets = _snippets(findings)
    if snippets:
        doc.add_heading("Lampiran: Petikan Sumber", level=1)
        for ev in snippets:
            para = doc.add_paragraph()
            run = para.add_run(f"{ev.get('file_name', '?')} — {ev.get('location', '?')}")
            run.italic = True
            quote = (ev.get("quoted_snippet") or "").strip()
            if quote:
                qp = doc.add_paragraph(f'"{quote}"')
                for r in qp.runs:
                    r.font.size = Pt(9)

    # Footer: generated date handled by callers via title/metadata if needed
    import io
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------- PDF ----------

def render_audit_pdf(title: str, findings: list, counts: dict, verdict: str) -> bytes:
    from fpdf import FPDF

    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_title(_latin1(title))
    pdf.add_page()

    pdf.set_font("helvetica", "B", 16)
    pdf.multi_cell(0, 9, _latin1(title), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 9)
    pdf.multi_cell(0, 5, _latin1("Laporan audit pematuhan dijana secara automatik oleh "
                                 "Sekretariat AI — penilaian peraturan ditentukan secara "
                                 "deterministik (tiada AI dalam pengiraan)."),
                   align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    # Executive summary
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, _latin1("Ringkasan Eksekutif"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    summary = [
        ("Keputusan", verdict),
        ("Jumlah Ralat Kritikal", str(counts.get("CRITICAL_ERROR", 0))),
        ("Jumlah Amaran", str(counts.get("WARNING", 0))),
        ("Jumlah Semakan Lulus", str(counts.get("PASSED", 0))),
    ]
    col_w = (pdf.epw - 4) / 2
    for label, value in summary:
        pdf.cell(col_w, 7, _latin1(f"{label}: {value}"), border=1)
        pdf.ln()
    pdf.ln(3)

    # Findings
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 8, _latin1("Penemuan Audit"), new_x="LMARGIN", new_y="NEXT")
    for f in findings:
        severity = _get(f, "severity", "PASSED")
        rgb = SEVERITY_COLORS.get(severity, (0, 0, 0))
        if pdf.get_y() > 265:
            pdf.add_page()
        pdf.set_font("helvetica", "B", 10)
        pdf.set_text_color(*rgb)
        label = SEVERITY_LABEL_BM.get(severity, severity)
        pdf.multi_cell(0, 5, _latin1(f"[{label}] {_get(f, 'rule_code', '')} — "
                                     f"{_get(f, 'message', '')}"),
                       new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0, 0, 0)
        pdf.set_font("helvetica", "", 9)
        values = _get(f, "conflicting_values")
        if values:
            pdf.multi_cell(0, 4.5, _latin1(f"Nilai berkonflik: {values}"),
                           new_x="LMARGIN", new_y="NEXT")
        if _get(f, "suggested_fix"):
            pdf.multi_cell(0, 4.5, _latin1(f"Cadangan pembetulan: {_get(f, 'suggested_fix')}"),
                           new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)

    # Evidence appendix
    snippets = _snippets(findings)
    if snippets:
        pdf.add_page()
        pdf.set_font("helvetica", "B", 12)
        pdf.cell(0, 8, _latin1("Lampiran: Petikan Sumber"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 9)
        for ev in snippets:
            pdf.set_font("helvetica", "I", 9)
            pdf.multi_cell(0, 4.5, _latin1(f"{ev.get('file_name', '?')} — "
                                           f"{ev.get('location', '?')}"),
                           new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("helvetica", "", 9)
            quote = (ev.get("quoted_snippet") or "").strip()
            if quote:
                pdf.multi_cell(0, 4.5, _latin1(f'"{quote}"'),
                               new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1.5)

    return bytes(pdf.output())
