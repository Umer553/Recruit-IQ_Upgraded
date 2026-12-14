from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ParsedDocument:
    """Text extracted from one resume, with line structure preserved."""

    text: str
    extraction_method: str   # pdfplumber | ocr | docx | image_ocr | text | *_unavailable
    confidence: float        # 0.0-1.0 text-quality estimate
    page_count: int
    layouts: list[str] = field(default_factory=list)      # per page: single | columns | empty
    warnings: list[str] = field(default_factory=list)
    title_lines: list[str] = field(default_factory=list)  # largest-font lines on page 1
