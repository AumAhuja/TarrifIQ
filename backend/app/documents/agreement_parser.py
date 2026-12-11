"""Agreement metadata and Annex 2A tariff commitment parser."""

import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from app.extractors.pdf_extractor import extract_pdf


def extract_commitments_from_annex2a_pdf(
    pdf_path: str | Path,
    agreement_id: str = "UK_INDIA_CETA",
    max_pages: int = 30,
) -> List[Dict[str, Any]]:
    """
    Scan Annex 2A PDF tables for HS code tariff commitment lines.
    Returns structured candidate rows marked for review if staging format varies.
    """
    extracted = extract_pdf(pdf_path, max_pages=max_pages, extract_tables=True, ocr_if_scanned=False)
    commitments: List[Dict[str, Any]] = []
    hs_pattern = re.compile(r"\b(\d{6,10})\b")

    for page in extracted.pages:
        for table in page.tables:
            for row in table:
                if len(row) < 3:
                    continue
                first_col = row[0].replace(".", "").replace(" ", "")
                m = hs_pattern.search(first_col)
                if not m:
                    continue
                hs_code = m.group(1)
                desc = row[1].strip() if len(row) > 1 else f"HS {hs_code}"
                base_txt = row[2].strip() if len(row) > 2 else ""
                stage_txt = row[3].strip() if len(row) > 3 else ""

                base_num = None
                bm = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%", base_txt)
                if bm:
                    base_num = float(bm.group(1))
                elif base_txt.lower() in {"free", "0", "0%"}:
                    base_num = 0.0

                commitments.append(
                    {
                        "agreement_id": agreement_id,
                        "importing_country": "GB" if "uk" in page.text.lower() else "IN",
                        "exporting_country": "IN" if "uk" in page.text.lower() else "GB",
                        "hs_code": hs_code,
                        "product_description": desc,
                        "base_rate": base_num,
                        "base_rate_text": base_txt or None,
                        "staging_category": stage_txt or None,
                        "preferential_rate": 0.0 if stage_txt.upper() in {"A", "EIF", "0", "FREE"} else None,
                        "preferential_rate_text": "0% upon EIF (pending schedule verification)" if stage_txt.upper() in {"A", "EIF", "0"} else (stage_txt or None),
                        "effective_from": None,
                        "source_document": Path(pdf_path).name,
                        "page_number": page.page_number,
                        "verification_status": "EXTRACTED_REQUIRES_REVIEW",
                    }
                )
    return commitments
