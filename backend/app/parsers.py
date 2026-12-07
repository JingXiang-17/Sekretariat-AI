"""Parse DOCX/PDF uploads into ordered Chunks with location metadata.

Chunk ids are sequential per document: c1, c2, ... (extraction skill §1).
`present_sections` comes from heading chunks here, not from the LLM.
"""
import io
import logging
import re
from dataclasses import dataclass

from .errors import NoExtractableTextError, ParseError

logger = logging.getLogger(__name__)

MIN_TOTAL_CHARS = 50

# A PDF line that looks like an outline entry (1., 2.0, 1.1, B) or a short
# ALL-CAPS line is treated as a heading. Word-style headings don't exist in
# extracted PDF text, so structure must be re-detected from line shape.
# Forms: "1. Tajuk", "2.0 Tajuk", "1.1.3 Tajuk", "B) Tajuk".
_NUMBERED_HEADING = re.compile(
    r"^(?:(?:\d+(?:\.\d+)+)|(?:\d+[\.\):])|(?:[A-Z][\.\):]))\s+\S"
)
_MIN_HEADING_CHARS = 3
_MAX_HEADING_WORDS = 12


def _is_pdf_heading(line: str) -> bool:
    """Heuristic heading detection for a single extracted PDF line."""
    text = line.strip()
    if len(text) < _MIN_HEADING_CHARS or len(text.split()) > _MAX_HEADING_WORDS:
        return False
    if not any(ch.isalpha() for ch in text):
        return False  # digits/punctuation only, e.g. "1. 2. 3." or "RM 500.00"
    if _NUMBERED_HEADING.match(text):
        return True
    # Short ALL-CAPS line (allow digits, punctuation, brackets, roman numerals)
    letters = [ch for ch in text if ch.isalpha()]
    if letters and all(ch.isupper() for ch in letters):
        return True
    return False


@dataclass
class Chunk:
    id: str
    location: str
    kind: str  # "paragraph" | "heading" | "table_row"
    text: str


def _make_chunks(rows: list[tuple[str, str, str]]) -> list[Chunk]:
    """rows: (location, kind, text). Assigns ids c1..cN in order."""
    chunks = []
    for i, (location, kind, text) in enumerate(rows, start=1):
        text = text.strip()
        if not text:
            continue
        chunks.append(Chunk(id=f"c{i}", location=location, kind=kind, text=text))
    return chunks


def check_magic_bytes(data: bytes, filename: str) -> None:
    """Validate extension AND first bytes (hardening skill §2)."""
    name = filename.lower()
    if name.endswith(".pdf"):
        if not data.startswith(b"%PDF"):
            raise ParseError("File is not a valid PDF.")
    elif name.endswith(".docx"):
        if not data.startswith(b"PK\x03\x04"):
            raise ParseError("File is not a valid DOCX.")
    else:
        raise ParseError("Only .docx and text-based .pdf are supported.")


def parse_docx(data: bytes) -> list[Chunk]:
    from docx import Document as DocxDocument
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        doc = DocxDocument(io.BytesIO(data))
    except Exception as exc:
        raise ParseError(f"Could not read DOCX: {exc}") from exc

    # Warn: text boxes cannot be read by python-docx (extraction skill §1)
    try:
        doc.element.body
    except Exception:
        pass
    logger.info("parse_docx: reading body children; text boxes are not supported")

    rows: list[tuple[str, str, str]] = []
    current_heading = ""
    table_no = 0

    for child in doc.element.body:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            style = (para.style.name or "").lower()
            if style.startswith("heading") or style.startswith("title"):
                current_heading = text
                rows.append((f"Section: {current_heading}", "heading", text))
            else:
                location = f"Section: {current_heading}" if current_heading else "Body"
                rows.append((location, "paragraph", text))
        elif tag == "tbl":
            table_no += 1
            table = Table(child, doc)
            for r, row in enumerate(table.rows, start=1):
                cells = [c.text.strip() for c in row.cells]
                rows.append(
                    (f"Table {table_no}, Row {r}", "table_row", " | ".join(cells))
                )

    # Headers and footers (extraction skill §1)
    for section in doc.sections:
        for hf, label in ((section.header, "Header"), (section.footer, "Footer")):
            for para in hf.paragraphs:
                text = para.text.strip()
                if text:
                    rows.append((f"{label} of Section", "paragraph", text))

    chunks = _make_chunks(rows)
    _require_text(chunks)
    return chunks


def parse_pdf(data: bytes) -> list[Chunk]:
    import pdfplumber

    rows: list[tuple[str, str, str]] = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page_no, page in enumerate(pdf.pages, start=1):
                text = page.extract_text() or ""
                for line in text.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    kind = "heading" if _is_pdf_heading(line) else "paragraph"
                    rows.append((f"Page {page_no}", kind, line))
                for t, table in enumerate(page.extract_tables(), start=1):
                    for r, row in enumerate(table, start=1):
                        cells = [str(c).strip() if c is not None else "" for c in row]
                        rows.append(
                            (f"Page {page_no}, Table {t}, Row {r}", "table_row", " | ".join(cells))
                        )
    except Exception as exc:
        msg = str(exc)
        if "password" in msg.lower() or "encrypt" in msg.lower():
            raise ParseError("PDF is encrypted and cannot be read.")
        raise ParseError(f"Could not read PDF: {msg}") from exc

    chunks = _make_chunks(rows)
    _require_text(chunks)
    return chunks


def _require_text(chunks: list[Chunk]) -> None:
    total = sum(len(c.text) for c in chunks)
    if total < MIN_TOTAL_CHARS:
        raise NoExtractableTextError(
            "Almost no text found — the file may be a scanned image PDF, "
            "which is not supported."
        )


def present_sections(chunks: list[Chunk]) -> list[str]:
    """Heading chunks, in document order (deduped)."""
    seen: dict[str, None] = {}
    for c in chunks:
        if c.kind == "heading" and c.text not in seen:
            seen[c.text] = None
    return list(seen)


def compact(chunks: list[Chunk]) -> list[Chunk]:
    """Compaction before sending to the LLM (token-efficient skill):
    dedupe identical chunks, drop lines repeated on many pages (headers/footers)."""
    seen: set[str] = set()
    # A line appearing in more than half the chunks is a repeated header/footer
    threshold = max(2, len(chunks) // 2)
    text_counts: dict[str, int] = {}
    for c in chunks:
        text_counts[c.text] = text_counts.get(c.text, 0) + 1

    out: list[Chunk] = []
    for c in chunks:
        if c.text in seen:
            continue
        if text_counts[c.text] > threshold:
            continue  # likely a repeated header/footer
        seen.add(c.text)
        out.append(Chunk(id=f"c{len(out) + 1}", location=c.location, kind=c.kind, text=c.text))
    return out