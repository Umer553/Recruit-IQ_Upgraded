"""Image resumes via OCR (optional [ocr] extra + Tesseract)."""

from __future__ import annotations

from recruitiq.config import ocr_available, resolve_tesseract_cmd
from recruitiq.parsing.document import ParsedDocument
from recruitiq.parsing.text import assess_text_quality, clean_ocr_noise, clean_text


def extract_text_from_image(image_path) -> ParsedDocument:
    if not ocr_available():
        return ParsedDocument(
            text="", extraction_method="image_ocr_unavailable", confidence=0.0, page_count=1,
            layouts=["empty"],
            warnings=["image resumes need OCR: install the [ocr] extra and Tesseract"],
        )
    import pytesseract
    from PIL import Image, ImageFilter

    pytesseract.pytesseract.tesseract_cmd = resolve_tesseract_cmd()
    img = Image.open(str(image_path))
    if img.mode != "L":
        img = img.convert("L")
    w, h = img.size
    if w < 1200:
        scale = 1200 / w
        img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    img = img.filter(ImageFilter.SHARPEN)

    raw = pytesseract.image_to_string(img, lang="eng", config="--oem 3 --psm 3")
    text = clean_text(clean_ocr_noise(raw))
    _, confidence = assess_text_quality(text)
    return ParsedDocument(text=text, extraction_method="image_ocr", confidence=confidence,
                          page_count=1, layouts=["single"])
