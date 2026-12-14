"""DOCX resumes: paragraphs and tables in document order."""

from __future__ import annotations

from recruitiq.parsing.document import ParsedDocument
from recruitiq.parsing.text import assess_text_quality, clean_text


def extract_text_from_docx(docx_path) -> ParsedDocument:
    """
    Body paragraphs and tables in document order (resume templates often use
    tables for layout); merged cells are read once; headers and footers last.
    python-docx has no page count, so page_count is 1.
    """
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(docx_path))
    parts: list[str] = []
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            parts.append(Paragraph(child, doc).text)
        elif tag == "tbl":
            seen = set()
            for row in Table(child, doc).rows:
                for cell in row.cells:
                    if id(cell._tc) in seen:
                        continue
                    seen.add(id(cell._tc))
                    parts.extend(p.text for p in cell.paragraphs)
                parts.append("")
    for section in doc.sections:
        for hf in (section.header, section.footer):
            try:
                if not hf.is_linked_to_previous:
                    parts.extend(p.text for p in hf.paragraphs)
            except Exception:
                pass

    text = clean_text("\n".join(parts))
    _, confidence = assess_text_quality(text)
    return ParsedDocument(text=text, extraction_method="docx", confidence=confidence,
                          page_count=1, layouts=["single"])
