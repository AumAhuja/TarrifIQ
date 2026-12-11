"""PDF extraction using PyMuPDF and pdfplumber, with OCR fallback only for scanned pages."""

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional
import fitz  # PyMuPDF
import pdfplumber

from app.extractors.ocr_extractor import ocr_pdf_page


@dataclass
class PDFPageContent:
    page_number: int
    text: str
    tables: List[List[List[str]]] = field(default_factory=list)
    used_ocr: bool = False


@dataclass
class ExtractedPDF:
    file_path: str
    title: str
    source_url: Optional[str]
    sha256_hash: str
    page_count: int
    pages: List[PDFPageContent] = field(default_factory=list)


def extract_pdf(
    file_path: str | Path,
    source_url: Optional[str] = None,
    max_pages: Optional[int] = None,
    extract_tables: bool = True,
    ocr_if_scanned: bool = True,
) -> ExtractedPDF:
    path = Path(file_path)
    raw_bytes = path.read_bytes()
    sha256_hash = hashlib.sha256(raw_bytes).hexdigest()

    doc = fitz.open(path)
    meta_title = (doc.metadata or {}).get("title") or path.name
    total_pages = len(doc)
    limit = min(total_pages, max_pages) if max_pages else total_pages

    plumber_doc = pdfplumber.open(path) if extract_tables else None
    pages: List[PDFPageContent] = []

    try:
        for idx in range(limit):
            page = doc[idx]
            text = (page.get_text("text") or "").strip()
            used_ocr = False

            if len(text) < 25 and ocr_if_scanned:
                ocr_text = ocr_pdf_page(page)
                if ocr_text:
                    text = ocr_text
                    used_ocr = True

            page_tables: List[List[List[str]]] = []
            if plumber_doc is not None and idx < len(plumber_doc.pages):
                try:
                    raw_tables = plumber_doc.pages[idx].extract_tables() or []
                    for tbl in raw_tables:
                        cleaned = [[(c or "").strip() for c in row] for row in tbl if row and any(row)]
                        if cleaned:
                            page_tables.append(cleaned)
                except Exception:
                    pass

            pages.append(
                PDFPageContent(
                    page_number=idx + 1,
                    text=text,
                    tables=page_tables,
                    used_ocr=used_ocr,
                )
            )
    finally:
        if plumber_doc is not None:
            plumber_doc.close()
        doc.close()

    return ExtractedPDF(
        file_path=str(path),
        title=meta_title,
        source_url=source_url,
        sha256_hash=sha256_hash,
        page_count=total_pages,
        pages=pages,
    )
