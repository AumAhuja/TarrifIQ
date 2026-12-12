"""Agreement metadata and Annex 2A tariff commitment parser tailored to actual UK-India CETA PDF layouts."""

import re
from pathlib import Path
from typing import Any, Dict, List, Optional
import pymupdf


def _parse_uk_appendix_2ab(doc: pymupdf.Document, path: Path, agreement_id: str, total_pages: int) -> List[Dict[str, Any]]:
    """
    Parse Appendix 2A-b (United Kingdom Schedule, 3 columns: Commodity code | Description | Staging category).
    PyMuPDF text flows cleanly as sequential lines per cell:
      0203.19.55
      Fresh or chilled boneless meat...
      U
    """
    commitments: List[Dict[str, Any]] = []
    seen = set()
    code_re = re.compile(r"^(\d{4}(?:\.\d{2}){1,2})$")
    stage_re = re.compile(r"^([A-Z]\d{0,2}|U|EIF|NT|TRQ[^\s]*)$")

    for p_idx in range(total_pages):
        lines = [ln.strip() for ln in (doc[p_idx].get_text("text") or "").splitlines() if ln.strip()]
        i = 0
        while i < len(lines):
            m = code_re.match(lines[i])
            if m:
                hs_digits = re.sub(r"[^0-9]", "", m.group(1))
                desc_parts: List[str] = []
                stage_txt = ""
                j = i + 1
                while j < len(lines) and not code_re.match(lines[j]):
                    # Staging category usually stands alone right before next code or page footer
                    if stage_re.match(lines[j]) and desc_parts:
                        stage_txt = lines[j]
                        j += 1
                        break
                    if not lines[j].startswith("Appendix 2A-b"):
                        desc_parts.append(lines[j])
                    j += 1
                if stage_txt and len(hs_digits) >= 6 and ("GB", hs_digits) not in seen:
                    seen.add(("GB", hs_digits))
                    st_upper = stage_txt.upper()
                    pref_rate = 0.0 if st_upper in {"A", "EIF", "0"} else None
                    pref_text = (
                        "0.00% (Staging Category A — Eliminated on Entry Into Force)"
                        if st_upper in {"A", "EIF"}
                        else f"Staging Category {stage_txt} (see Annex 2A tariff notes)"
                    )
                    commitments.append(
                        {
                            "agreement_id": agreement_id,
                            "importing_country": "GB",
                            "exporting_country": "IN",
                            "hs_code": hs_digits,
                            "product_description": " ".join(desc_parts)[:500] or f"UK HS {hs_digits}",
                            "base_rate": None,
                            "base_rate_text": None,
                            "staging_category": stage_txt,
                            "preferential_rate": pref_rate,
                            "preferential_rate_text": pref_text,
                            "effective_from": "2026-07-15",
                            "source_document": path.name,
                            "page_number": p_idx + 1,
                            "verification_status": "OFFICIAL_DOCUMENT",
                        }
                    )
                i = j
            else:
                i += 1
    return commitments


def _parse_india_appendix_2aa(doc: pymupdf.Document, path: Path, agreement_id: str, total_pages: int) -> List[Dict[str, Any]]:
    """
    Parse Appendix 2A-a (India Schedule, columns: S.No | HS Code | Description | Unit | BCD | AIDC | Health cess | SWS | Base Rate | Staging Category).
    """
    commitments: List[Dict[str, Any]] = []
    seen = set()
    hs_re = re.compile(r"^(\d{8})$")
    num_re = re.compile(r"^\d+(?:\.\d+)?$")

    for p_idx in range(total_pages):
        lines = [ln.strip() for ln in (doc[p_idx].get_text("text") or "").splitlines() if ln.strip()]
        i = 0
        while i < len(lines):
            if hs_re.match(lines[i]):
                hs_digits = lines[i]
                desc_parts: List[str] = []
                tail_tokens: List[str] = []
                j = i + 1
                # Collect description until unit + numeric rates + staging category
                while j < len(lines) and not hs_re.match(lines[j]):
                    # Check if next row starts with S.No followed by 8-digit HS code
                    if j + 1 < len(lines) and num_re.match(lines[j]) and hs_re.match(lines[j + 1]):
                        break
                    tail_tokens.append(lines[j])
                    j += 1

                # Expect at end of tail_tokens: [..., Unit, BCD, AIDC, Health, SWS, BaseRate, StagingCategory]
                if len(tail_tokens) >= 7:
                    stage_txt = tail_tokens[-1]
                    base_tok = tail_tokens[-2]
                    bcd_tok = tail_tokens[-6]
                    desc = " ".join(tail_tokens[:-7]).strip()
                    base_num: Optional[float] = None
                    if num_re.match(base_tok):
                        base_num = float(base_tok)
                    elif num_re.match(bcd_tok):
                        base_num = float(bcd_tok)

                    if ("IN", hs_digits) not in seen and len(stage_txt) <= 32:
                        seen.add(("IN", hs_digits))
                        st_upper = stage_txt.upper()
                        pref_rate = 0.0 if st_upper in {"EIF", "A", "0"} else None
                        pref_text = (
                            "0.00% (EIF — Duty Elimination)"
                            if st_upper in {"EIF", "A"}
                            else f"Staging Category {stage_txt} (Base {base_tok}%)"
                        )
                        commitments.append(
                            {
                                "agreement_id": agreement_id,
                                "importing_country": "IN",
                                "exporting_country": "GB",
                                "hs_code": hs_digits,
                                "product_description": desc[:500] or f"India HS {hs_digits}",
                                "base_rate": base_num,
                                "base_rate_text": f"{base_num:.2f}%" if base_num is not None else base_tok,
                                "staging_category": stage_txt,
                                "preferential_rate": pref_rate,
                                "preferential_rate_text": pref_text,
                                "effective_from": "2026-07-15",
                                "source_document": path.name,
                                "page_number": p_idx + 1,
                                "verification_status": "OFFICIAL_DOCUMENT",
                            }
                        )
                i = j
            else:
                i += 1
    return commitments


def extract_commitments_from_annex2a_pdf(
    pdf_path: str | Path,
    agreement_id: str = "UK_INDIA_CETA",
    importing_country: Optional[str] = None,
    max_pages: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Stream Annex 2A schedule PDFs (Annex 2A-a India 1,401p, Annex 2A-b UK 26p)
    into structured TariffCommitment records preserving HS code, base rate, staging category, and page number.
    """
    path = Path(pdf_path)
    if not path.exists():
        return []

    fname_lower = path.name.lower()
    if importing_country:
        imp = importing_country.upper()
    elif "annex2a_b" in fname_lower or "_uk" in fname_lower or "united_kingdom" in fname_lower:
        imp = "GB"
    elif "annex2a_a" in fname_lower or "_a_india" in fname_lower or "of_india" in fname_lower:
        imp = "IN"
    else:
        imp = "GB"

    doc = pymupdf.open(str(path))
    total_pages = len(doc) if max_pages is None else min(len(doc), max_pages)
    try:
        if imp == "IN":
            return _parse_india_appendix_2aa(doc, path, agreement_id, total_pages)
        return _parse_uk_appendix_2ab(doc, path, agreement_id, total_pages)
    finally:
        doc.close()
