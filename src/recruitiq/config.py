"""
Run settings and optional-tool discovery.

Nothing here is hardcoded to an operating system. External OCR tools are found
through environment variables or PATH:

    RECRUITIQ_TESSERACT_CMD   full path to the tesseract binary (or TESSERACT_CMD)
    RECRUITIQ_POPPLER_PATH    folder that contains pdftoppm (or POPPLER_PATH)

Every feature that touches the network is off unless a Settings flag turns it on.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """Options for one screening run. Defaults are offline and deterministic."""

    today: date | None = None        # resolves "Present"; None = date.today()
    use_semantic: bool = False       # sentence-transformers similarity (downloads a model)
    use_bert_ner: bool = False       # sends resume text to the HuggingFace Inference API
    allow_llm: bool = False          # sends the JD to the Anthropic API for unknown domains
    blind: bool = False              # hide names/contact details in exported results

    @property
    def network_features(self) -> list[str]:
        """Names of enabled options that may use the network."""
        flags = {"use_semantic": self.use_semantic, "use_bert_ner": self.use_bert_ner,
                 "allow_llm": self.allow_llm}
        return [name for name, on in flags.items() if on]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["today"] = self.today.isoformat() if self.today else None
        return d


# ---------------------------------------------------------------------------
# Optional external tools
# ---------------------------------------------------------------------------
def resolve_tesseract_cmd() -> str | None:
    """Tesseract binary from $RECRUITIQ_TESSERACT_CMD / $TESSERACT_CMD, else PATH."""
    for var in ("RECRUITIQ_TESSERACT_CMD", "TESSERACT_CMD"):
        value = os.environ.get(var)
        if value and Path(value).exists():
            return value
    return shutil.which("tesseract")


def resolve_poppler_path() -> str | None:
    """Poppler bin folder from $RECRUITIQ_POPPLER_PATH / $POPPLER_PATH; None means use PATH."""
    for var in ("RECRUITIQ_POPPLER_PATH", "POPPLER_PATH"):
        value = os.environ.get(var)
        if value and Path(value).is_dir():
            return value
    return None


def _importable(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def ocr_available() -> bool:
    """pytesseract importable and a tesseract binary found."""
    return _importable("pytesseract") and resolve_tesseract_cmd() is not None


def pdf_ocr_available() -> bool:
    """PDF OCR additionally needs pdf2image and Poppler's pdftoppm."""
    return (ocr_available() and _importable("pdf2image")
            and bool(resolve_poppler_path() or shutil.which("pdftoppm")))


def feature_report() -> dict:
    """What optional features this installation can use (for `recruitiq doctor`)."""
    return {
        "ocr_images": ocr_available(),
        "ocr_pdf": pdf_ocr_available(),
        "tesseract": resolve_tesseract_cmd(),
        "poppler_path": resolve_poppler_path() or shutil.which("pdftoppm"),
        "semantic_extra_installed": _importable("sentence_transformers"),
        "spacy_installed": _importable("spacy"),
        "requests_installed": _importable("requests"),
    }
