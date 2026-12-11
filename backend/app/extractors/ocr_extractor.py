"""OCR extractor used strictly for scanned PDF pages or image documents."""

import io
from typing import Optional
from PIL import Image


def ocr_pdf_page(fitz_page) -> Optional[str]:
    """Render a PyMuPDF page to PNG and extract text via Tesseract if available."""
    try:
        import pytesseract
    except ImportError:
        return None

    try:
        pix = fitz_page.get_pixmap(dpi=200)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        text = pytesseract.image_to_string(img)
        return text.strip() or None
    except Exception:
        return None
