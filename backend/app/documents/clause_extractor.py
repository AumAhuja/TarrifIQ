"""Extracts structured Rules of Origin and legal clauses from FTA PDFs without inventing thresholds."""

import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from app.extractors.pdf_extractor import extract_pdf


def parse_psr_rule_expression(rule_text: str) -> Dict[str, Any]:
    """
    Parse a Product-Specific Rule text snippet into structured fields.
    Marks ambiguous or complex rules as requiring manual verification rather than guessing.
    """
    cleaned = " ".join(rule_text.split())
    upper = cleaned.upper()

    # Detect RVC / MaxNOM / VNM thresholds explicitly stated in text
    rvc_threshold: Optional[float] = None
    rvc_method: Optional[str] = None

    max_nom_match = re.search(r"MAXNOM\s*([0-9]+(?:\.[0-9]+)?)\s*%", upper)
    rvc_match = re.search(r"(?:RVC|REGIONAL VALUE CONTENT|QUALIFYING VALUE CONTENT|QVC)\s*(?:OF\s*(?:NOT LESS THAN|AT LEAST)?\s*)?([0-9]+(?:\.[0-9]+)?)\s*%", upper)
    vnm_match = re.search(r"VALUE OF NON-ORIGINATING MATERIALS[^0-9]*([0-9]+(?:\.[0-9]+)?)\s*%", upper)

    if max_nom_match:
        rvc_threshold = float(max_nom_match.group(1))
        rvc_method = "MAX_NOM"
    elif vnm_match:
        rvc_threshold = float(vnm_match.group(1))
        rvc_method = "MAX_NOM"
    elif "STANDARD QVC" in upper:
        # Annex 3A Headnote 9(f): 40% EXW build-down / 45% FOB build-down / 35% build-up
        rvc_threshold = 40.0
        rvc_method = "EX_WORKS"
    elif rvc_match:
        rvc_threshold = float(rvc_match.group(1))
        if "BUILD-UP" in upper or "BUILD UP" in upper:
            rvc_method = "BUILD_UP"
        elif "EX-WORKS" in upper or "EXW" in upper:
            rvc_method = "EX_WORKS"
        else:
            rvc_method = "BUILD_DOWN"

    # Detect Tariff Shift
    shift_level: Optional[str] = None
    if re.search(r"\bCTSH\b|CHANGE TO SUBHEADING|CHANGE IN TARIFF SUBHEADING", upper):
        shift_level = "CTSH"
    elif re.search(r"\bCTH\b|CHANGE TO HEADING|CHANGE IN TARIFF HEADING", upper):
        shift_level = "CTH"
    elif re.search(r"\bCC\b|CHANGE TO CHAPTER|CHANGE IN CHAPTER", upper):
        shift_level = "CC"

    is_wo = bool(re.search(r"\bWO\b|WHOLLY OBTAINED", upper))
    has_or = bool(re.search(r";\s*OR\b|\bOR\b", upper))
    has_and = bool(re.search(r"\bAND\b|\+", upper))

    if is_wo and not shift_level and rvc_threshold is None:
        return {
            "rule_type": "WO",
            "rule_logic": "SINGLE",
            "rvc_threshold": None,
            "rvc_method": None,
            "tariff_shift_level": None,
            "confidence_score": 0.9,
            "verification_status": "EXTRACTED_REQUIRES_REVIEW",
        }

    if shift_level and rvc_threshold is not None:
        return {
            "rule_type": "ALTERNATIVE" if has_or else "COMBINATION",
            "rule_logic": "OR" if has_or else "AND",
            "rvc_threshold": rvc_threshold,
            "rvc_method": rvc_method,
            "tariff_shift_level": shift_level,
            "confidence_score": 0.85,
            "verification_status": "EXTRACTED_REQUIRES_REVIEW",
        }

    if shift_level:
        return {
            "rule_type": shift_level,
            "rule_logic": "SINGLE",
            "rvc_threshold": None,
            "rvc_method": None,
            "tariff_shift_level": shift_level,
            "confidence_score": 0.85,
            "verification_status": "EXTRACTED_REQUIRES_REVIEW",
        }

    if rvc_threshold is not None:
        return {
            "rule_type": "RVC",
            "rule_logic": "SINGLE",
            "rvc_threshold": rvc_threshold,
            "rvc_method": rvc_method,
            "tariff_shift_level": None,
            "confidence_score": 0.8,
            "verification_status": "EXTRACTED_REQUIRES_REVIEW",
        }

    return {
        "rule_type": "UNPARSED",
        "rule_logic": "SINGLE",
        "rvc_threshold": None,
        "rvc_method": None,
        "tariff_shift_level": None,
        "confidence_score": 0.2,
        "verification_status": "CANNOT_PARSE_MANUAL_REVIEW",
    }


def extract_psr_from_annex3a_pdf(
    pdf_path: str | Path,
    source_url: str,
    agreement_id: str = "UK_INDIA_CETA",
    max_pages: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Extract Product-Specific Rules of Origin rows from Annex 3A PDF.
    Preserves exact legal text and page number for traceability.
    """
    extracted = extract_pdf(pdf_path, source_url=source_url, max_pages=max_pages, extract_tables=True, ocr_if_scanned=False)
    rules: List[Dict[str, Any]] = []
    seen_keys = set()

    hs_pattern = re.compile(r"(?:Chapter\s+)?(\d{2}(?:\d{2}(?:\.?\d{2})?)?)", re.I)

    for page in extracted.pages:
        for table in page.tables:
            for row in table:
                if len(row) < 2:
                    continue
                joined_head = row[0].strip()
                if not joined_head or "column 1" in joined_head.lower() or "chapter/" in joined_head.lower():
                    continue
                match = hs_pattern.search(joined_head)
                if not match:
                    continue
                hs_prefix = match.group(1).replace(".", "")
                if len(hs_prefix) not in {2, 4, 6}:
                    continue
                desc = row[1].strip() if len(row) >= 3 else ""
                rule_text = row[-1].strip() if len(row) >= 2 else ""
                if not rule_text or rule_text.lower() in {"product-specific rule", "product specific rule of origin", "origin rule", "psr", "(column 3)"}:
                    continue

                dedup_key = (hs_prefix, rule_text[:80])
                if dedup_key in seen_keys:
                    continue
                seen_keys.add(dedup_key)

                parsed = parse_psr_rule_expression(rule_text)
                rules.append(
                    {
                        "rule_id": f"{agreement_id}_PSR_{hs_prefix}_P{page.page_number}_{len(rules)+1}",
                        "agreement_id": agreement_id,
                        "hs_code_prefix": hs_prefix,
                        "hs_scope_description": desc or f"HS {hs_prefix}",
                        "legal_text": rule_text,
                        "source_document": Path(pdf_path).name,
                        "source_url": source_url,
                        "article_reference": "Chapter 3 (Rules of Origin)",
                        "annex_reference": "Annex 3A (Product-Specific Rules of Origin)",
                        "page_number": page.page_number,
                        "clause_reference": joined_head[:80],
                        **parsed,
                    }
                )

    return rules
