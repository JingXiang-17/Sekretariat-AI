"""Parser tests: locations preserved, DOCX table in order, 1-based pages, scanned PDF raises."""
import pytest

from app.errors import NoExtractableTextError, ParseError
from app.parsers import Chunk, check_magic_bytes, compact, parse_docx, parse_pdf, present_sections


def test_chunk_ids_sequential():
    rows = [("Section: A", "heading", "Alpha"), ("Section: A", "paragraph", "Body text"), ("", "paragraph", "  ")]
    from app.parsers import _make_chunks
    chunks = _make_chunks(rows)
    assert [c.id for c in chunks] == ["c1", "c2"]  # empty text dropped, ids sequential
    assert chunks[1].location == "Section: A"


def test_magic_bytes():
    check_magic_bytes(b"%PDF-1.4 ...", "x.pdf")
    check_magic_bytes(b"PK\x03\x04...", "x.docx")
    with pytest.raises(ParseError):
        check_magic_bytes(b"not a pdf", "x.pdf")
    with pytest.raises(ParseError):
        check_magic_bytes(b"PK\x03\x04", "x.txt")


def test_parse_docx_real_file():
    # Real small DOCX built in test; requires python-docx installed
    from docx import Document
    import io

    doc = Document()
    doc.add_heading("Maklumat Program", level=1)
    doc.add_paragraph("Nama Program: Kejohanan Catur Terbuka UM 2026")
    table = doc.add_table(rows=2, cols=2)
    table.rows[0].cells[0].text = "Hadiah Johan"
    table.rows[0].cells[1].text = "RM 500.00"
    buf = io.BytesIO()
    doc.save(buf)
    chunks = parse_docx(buf.getvalue())

    kinds = [c.kind for c in chunks]
    assert "heading" in kinds and "table_row" in kinds
    # heading appears before its paragraph and before the table (order preserved)
    ids = {c.text: c.id for c in chunks}
    assert ids["Maklumat Program"] < ids["Nama Program: Kejohanan Catur Terbuka UM 2026"]
    assert any(c.location.startswith("Table 1, Row") for c in chunks)


def test_parse_pdf_scanned_raises():
    # A "valid" PDF header with no extractable text -> unreadable (ParseError family)
    minimal = b"%PDF-1.4\n%%EOF\n"
    with pytest.raises((NoExtractableTextError, ParseError)):
        parse_pdf(minimal)


def test_parse_pdf_pages_1based(tmp_path):
    # Skip if no PDF-writing lib; pdfplumber is read-only, so we only test
    # the 1-based contract via a trivially crafted fixture when available.
    pytest.importorskip("fpdf")
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(text="Nama Program: Kejohanan Catur Terbuka UM 2026.tarikh ujian")
    pdf.add_page()
    pdf.cell(text="Second page content for pagination test")
    data = bytes(pdf.output())

    chunks = parse_pdf(data)
    locs = [c.location for c in chunks]
    assert "Page 1" in locs and "Page 2" in locs
    assert locs.index("Page 1") < locs.index("Page 2")


def test_present_sections_from_headings():
    chunks = [
        Chunk("c1", "Section: Pengenalan", "heading", "Pengenalan"),
        Chunk("c2", "Section: Bajet", "heading", "Bajet"),
        Chunk("c3", "Section: Bajet", "heading", "Bajet"),  # duplicate
        Chunk("c4", "Body", "paragraph", "text"),
    ]
    assert present_sections(chunks) == ["Pengenalan", "Bajet"]


def test_is_pdf_heading():
    from app.parsers import _is_pdf_heading
    assert _is_pdf_heading("1.0 TUJUAN PROGRAM")
    assert _is_pdf_heading("2. OBJEKTIF")
    assert _is_pdf_heading("B) TENTATIF PROGRAM")
    assert _is_pdf_heading("ANGGARAN BELANJAWAN")
    assert _is_pdf_heading("Bajet") is False          # title-case, unnumbered
    assert _is_pdf_heading("Nama Program: Kejohanan Catur Terbuka UM 2026") is False
    assert _is_pdf_heading("This is a normal sentence line that is long") is False
    assert _is_pdf_heading("1. 2. 3.") is False       # digits only, no letters


def test_parse_pdf_detects_heading_kinds():
    """PDFs have no Word heading styles; numbered outline lines must be
    marked as heading chunks so present_sections() is non-empty."""
    pytest.importorskip("fpdf")
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(text="1.0 TUJUAN PROGRAM")
    pdf.ln()
    pdf.cell(text="Menggalakkan penglibatan pelajar dalam sukan catur.")
    pdf.ln()
    pdf.cell(text="2.0 OBJEKTIF PROGRAM")
    pdf.ln()
    pdf.cell(text="Meningkatkan hubungan antara universiti.")
    data = bytes(pdf.output())

    chunks = parse_pdf(data)
    kinds = {c.text: c.kind for c in chunks}
    assert kinds["1.0 TUJUAN PROGRAM"] == "heading"
    assert kinds["2.0 OBJEKTIF PROGRAM"] == "heading"
    assert kinds["Menggalakkan penglibatan pelajar dalam sukan catur."] == "paragraph"
    assert present_sections(chunks) == ["1.0 TUJUAN PROGRAM", "2.0 OBJEKTIF PROGRAM"]


def test_compact_dedupes_and_renumbers():
    chunks = [
        Chunk("c1", "Page 1", "paragraph", "Same header line"),
        Chunk("c2", "Page 2", "paragraph", "Same header line"),
        Chunk("c3", "Page 3", "paragraph", "Same header line"),
        Chunk("c4", "Page 1", "paragraph", "Unique content A"),
        Chunk("c5", "Page 2", "paragraph", "Unique content A"),
    ]
    out = compact(chunks)
    texts = [c.text for c in out]
    assert texts.count("Unique content A") == 1
    assert "Same header line" not in texts  # repeated on all pages = header
    assert [c.id for c in out] == [f"c{i}" for i in range(1, len(out) + 1)]
