"""Reference component catalog connector (HuggingFace Electronic Components) & ODS/HS utilities.

Predefined research/sample BOMs (Figshare, Zenodo TRANSIENCE, GitHub PCB BOM Library, illustrative demos)
have been removed so BOM evaluation operates strictly on user-uploaded or user-created BOMs.
"""

import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests
from sqlalchemy.orm import Session

from app.config.settings import DATA_DIR
from app.database.models import (
    AssessmentEvidence,
    BOM,
    CatalogComponent,
    ComplianceAnalysis,
    Product,
    Supplier,
)
from app.services.bom_enrichment_service import suggest_component_hs

BOM_RAW_DIR = DATA_DIR / "raw" / "bom_datasets"

CATEGORY_TO_HS = {
    "RF Receivers, Transceivers": "854239",
    "Microcontrollers": "854231",
    "Capacitors": "853224",
    "Resistors": "853321",
    "Sensors": "903180",
    "Connectors": "853669",
    "Power Management": "854239",
}


def _guess_component_hs(text: str) -> Optional[str]:
    return suggest_component_hs(text).get("suggested_hs_code")


def _hs_hint_fields(text: str) -> Dict[str, Any]:
    hint = suggest_component_hs(text)
    return {
        "hs_code": hint["suggested_hs_code"],
        "suggested_hs_code": hint["suggested_hs_code"],
        "hs_confidence": hint["hs_confidence"],
        "hs_classification_source": hint["hs_classification_source"],
        "hs_verification_status": hint["hs_verification_status"],
        "hs_human_confirmed": False,
        "hs_version": "HS_2022",
    }


def _parse_ods_rows(ods_path: Path) -> List[List[str]]:
    """Parse an OpenDocument Spreadsheet (.ods) using stdlib zipfile + XML without external dependencies."""
    rows_out: List[List[str]] = []
    ns = {
        "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
        "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    }
    with zipfile.ZipFile(ods_path, "r") as zf:
        xml_bytes = zf.read("content.xml")
    root = ET.fromstring(xml_bytes)
    for row_el in root.findall(".//table:table-row", ns):
        row_vals: List[str] = []
        for cell in row_el.findall("table:table-cell", ns):
            rep = int(cell.attrib.get(f"{{{ns['table']}}}number-columns-repeated", "1") or "1")
            txt = " ".join("".join(p.itertext()) for p in cell.findall("text:p", ns)).strip()
            for _ in range(min(rep, 20)):
                row_vals.append(txt)
        if any(row_vals):
            rows_out.append(row_vals)
    return rows_out


class BOMDatasetConnector:
    """Manages the electronic component reference catalog (HF 791 MPNs) and purges predefined BOMs."""

    def purge_predefined_boms(self, db: Session) -> Dict[str, int]:
        """Remove all predefined/sample/illustrative BOMs while keeping user-uploaded/user-created BOMs."""
        all_boms = db.query(BOM).all()
        target_boms: List[BOM] = []
        for b in all_boms:
            src = (b.source_dataset or "").lower()
            vstat = (b.verification_status or "").upper()
            pname = b.product_name or ""
            is_predefined = (
                vstat in {"OFFICIAL_RESEARCH_DATASET", "OPEN_SOURCE_HARDWARE_BOM", "ILLUSTRATIVE_DEMO"}
                or b.is_sample
                or "figshare" in src
                or "zenodo" in src
                or "pcb-bom-library" in src
                or "demo_namespace" in src
                or "[Disassembly]" in pname
                or "[TRANSIENCE]" in pname
            )
            if is_predefined:
                target_boms.append(b)

        bom_ids = [b.bom_id for b in target_boms]
        product_ids = [b.product_id for b in target_boms if b.product_id]
        analyses_deleted = 0

        if bom_ids:
            analyses = db.query(ComplianceAnalysis).filter(ComplianceAnalysis.bom_id.in_(bom_ids)).all()
            analysis_ids = [a.analysis_id for a in analyses]
            if analysis_ids:
                db.query(AssessmentEvidence).filter(AssessmentEvidence.analysis_id.in_(analysis_ids)).delete(
                    synchronize_session=False
                )
            analyses_deleted = (
                db.query(ComplianceAnalysis)
                .filter(ComplianceAnalysis.bom_id.in_(bom_ids))
                .delete(synchronize_session=False)
            )
            for b in target_boms:
                db.delete(b)
            db.flush()

        products_deleted = 0
        # Also remove any orphaned predefined products
        remaining_bom_pids = {row[0] for row in db.query(BOM.product_id).filter(BOM.product_id.isnot(None)).all()}
        orphan_products = db.query(Product).all()
        for prod in orphan_products:
            psrc = (prod.source_dataset or "").lower()
            pvstat = (prod.verification_status or "").upper()
            if prod.product_id not in remaining_bom_pids and (
                prod.product_id in product_ids
                or pvstat in {"OFFICIAL_RESEARCH_DATASET", "OPEN_SOURCE_HARDWARE_BOM", "ILLUSTRATIVE_DEMO"}
                or "figshare" in psrc
                or "zenodo" in psrc
                or "pcb-bom-library" in psrc
                or "demo_namespace" in psrc
                or "[Disassembly]" in (prod.product_name or "")
                or "[TRANSIENCE]" in (prod.product_name or "")
            ):
                db.delete(prod)
                products_deleted += 1

        db.commit()
        return {
            "boms_removed": len(bom_ids),
            "products_removed": products_deleted,
            "analyses_removed": analyses_deleted,
        }

    def ingest_hf_component_catalog(self, db: Session, max_items: int = 1000) -> int:
        """Verify/download and ingest HuggingFace mdnh/electronic-components-supply-chain (CC BY 4.0)."""
        BOM_RAW_DIR.mkdir(parents=True, exist_ok=True)
        hf_path = BOM_RAW_DIR / "hf_electronic_components.json"
        if not hf_path.exists():
            url = "https://huggingface.co/datasets/mdnh/electronic-components-supply-chain/resolve/main/dataset_clean.json"
            resp = requests.get(url, timeout=45, headers={"User-Agent": "TradeLens/2.0"})
            resp.raise_for_status()
            hf_path.write_bytes(resp.content)

        existing_cnt = db.query(CatalogComponent).count()
        records = json.loads(hf_path.read_text(encoding="utf-8"))
        if existing_cnt >= len(records):
            return existing_cnt

        existing_mpns = {c.mpn for c in db.query(CatalogComponent.mpn).all() if c.mpn}
        seen_suppliers = {s.supplier_name for s in db.query(Supplier.supplier_name).all()}

        for item in records[:max_items]:
            mpn = item.get("mpn")
            if mpn and mpn in existing_mpns:
                continue
            suppliers = item.get("suppliers") or []
            first_price = None
            total_stock = 0
            for s in suppliers:
                if first_price is None and s.get("price") is not None:
                    try:
                        first_price = float(s["price"])
                    except Exception:
                        pass
                if s.get("stock"):
                    try:
                        total_stock += int(s["stock"])
                    except Exception:
                        pass
                sname = s.get("name")
                if sname and sname not in seen_suppliers:
                    seen_suppliers.add(sname)
                    db.add(
                        Supplier(
                            supplier_name=sname,
                            supplier_country=None,
                            source_dataset="huggingface:mdnh/electronic-components-supply-chain",
                            verification_status="PUBLIC_RESEARCH_DATA",
                        )
                    )

            cat = item.get("category") or ""
            suggested_hs = next((hs for k, hs in CATEGORY_TO_HS.items() if k.lower() in cat.lower()), "854239")

            db.add(
                CatalogComponent(
                    mpn=mpn,
                    component_name=mpn or item.get("description") or "Electronic Component",
                    manufacturer=item.get("manufacturer"),
                    manufacturer_country=item.get("manufacturer_country"),
                    category=cat,
                    description=item.get("description"),
                    suppliers_json=suppliers[:5],
                    unit_price=first_price,
                    currency="USD" if first_price is not None else None,
                    stock=total_stock or None,
                    datasheet_url=(item.get("datasheets") or [None])[0],
                    confidence_score=item.get("confidence_score"),
                    risk_score=item.get("risk_score"),
                    source_dataset="huggingface:mdnh/electronic-components-supply-chain",
                    attribution="CC BY 4.0 (mdnh/electronic-components-supply-chain; Nexar/Octopart terms apply). Manufacturer country != legal country of origin.",
                    suggested_hs_code=suggested_hs,
                )
            )
            if mpn:
                existing_mpns.add(mpn)

        db.commit()
        return db.query(CatalogComponent).count()
