"""Resume text extraction: PDF (layout-aware), DOCX, plain text, images (optional OCR)."""

from __future__ import annotations

from pathlib import Path

from recruitiq.parsing.document import ParsedDocument
from recruitiq.parsing.image import extract_text_from_image
from recruitiq.parsing.pdf import extract_text_from_pdf, extract_text_pdfplumber
from recruitiq.parsing.text import assess_text_quality, clean_text, extract_text_from_txt
from recruitiq.parsing.word import extract_text_from_docx

_EXTENSION_MAP = {
    ".pdf": extract_text_from_pdf,
    ".docx": extract_text_from_docx,
    ".txt": extract_text_from_txt,
    ".md": extract_text_from_txt,
    ".jpg": extract_text_from_image,
    ".jpeg": extract_text_from_image,
    ".png": extract_text_from_image,
    ".bmp": extract_text_from_image,
    ".tiff": extract_text_from_image,
    ".tif": extract_text_from_image,
    ".webp": extract_text_from_image,
}

SUPPORTED_EXTENSIONS = frozenset(_EXTENSION_MAP)


def extract_text(file_path) -> ParsedDocument:
    """Parse any supported resume file. Raises ValueError for unsupported types."""
    ext = Path(file_path).suffix.lower()
    parser = _EXTENSION_MAP.get(ext)
    if parser is None:
        raise ValueError(f"Unsupported file format '{ext}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}")
    return parser(file_path)


__all__ = [
    "ParsedDocument", "SUPPORTED_EXTENSIONS", "extract_text", "extract_text_from_pdf",
    "extract_text_pdfplumber", "extract_text_from_docx", "extract_text_from_txt",
    "extract_text_from_image", "clean_text", "assess_text_quality",
]
