"""BOM Dataset Connector ingesting real open-access BOM datasets (Figshare 95, TRANSIENCE, GitHub PCB BOM Library, HF 791)."""

import csv
import hashlib
import json
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import pandas as pd
import requests
from sqlalchemy.orm import Session

from app.config.settings import DATA_DIR
from app.database.models import BOM, BOMComponent, CatalogComponent, Product, Supplier
from app.services.bom_enrichment_service import suggest_component_hs

BOM_RAW_DIR = DATA_DIR / "raw" / "bom_datasets"
PCB_RAW_DIR = DATA_DIR / "raw" / "pcb_bom_library"

CATEGORY_TO_HS = {
    "RF Receivers, Transceivers": "854239",
    "Microcontrollers": "854231",
    "Capacitors": "853224",
    "Resistors": "853321",
    "Sensors": "903180",
    "Connectors": "853669",
    "Power Management": "854239",
}

FIGSHARE_SHEET_HS = {
    "basic mobile phone": ("851713", "Basic Mobile Phone"),
    "blu-ray player": ("852190", "Blu-ray Player"),
    "crt monitor": ("852842", "CRT Monitor"),
    "crt tv": ("852872", "CRT Television"),
    "dvd player": ("852190", "DVD Player"),
    "traditional desktop": ("847141", "Desktop Computer"),
    "integrated desktop": ("847141", "Integrated Desktop Computer"),
    "desktop": ("847141", "Desktop Computer"),
    "digital camcorder": ("852589", "Digital Camcorder"),
    "digital camera": ("852589", "Digital Camera"),
    "digital camcorders & camera": ("852589", "Digital Camcorder / Camera"),
    "drone": ("880622", "Unmanned Aircraft / Drone"),
    "e-reader": ("854370", "Electronic Book Reader"),
    "fitness tracker": ("851762", "Wearable Fitness Tracker"),
    "gaming console": ("950450", "Video Game Console"),
    "laptop": ("847130", "Laptop / Portable Computer"),
    "lcd monitor": ("852852", "LCD Monitor"),
    "lcd tv": ("852872", "LCD Television"),
    "led tv": ("852872", "LED Television"),
    "led monitor": ("852852", "LED Monitor"),
    "led tv & monitor": ("852852", "LED TV / Monitor"),
    "mp3 player": ("851981", "Portable MP3 Media Player"),
    "netbook": ("847130", "Netbook Portable Computer"),
    "plasma tv": ("852872", "Plasma Television"),
    "printer": ("844332", "Computer Printer"),
    "smartphone": ("851713", "Smartphone"),
    "smart & non-smart thermostat": ("903210", "Thermostat"),
    "tablet": ("847130", "Tablet Computer"),
    "vcr": ("852110", "Videocassette Recorder"),
}

MATERIAL_HS_HINTS = {
    "aluminum": "760612",
    "aluminium": "760612",
    "copper": "740911",
    "steel": "720839",
    "plastic": "392690",
    "casing": "392690",
    "housing": "392690",
    "chassis": "847330",
    "li-ion battery": "850760",
    "battery": "850760",
    "pcb": "853400",
    "flat panel glass": "700719",
    "crt glass": "701120",
    "other glass": "702000",
    "display": "852411",
    "screen": "852411",
    "board": "853400",
    "motherboard": "853400",
    "fan": "841459",
    "hard drive": "847170",
    "cd tray": "847170",
    "optical": "847170",
    "storage": "847170",
    "keyboard": "847160",
    "charger": "850440",
    "adapter": "850440",
    "power supply": "850440",
    "heatsink": "761699",
    "heat sink": "761699",
    "speaker": "851829",
    "camera": "852589",
    "sensor": "903180",
    "cable": "854442",
    "wire": "854442",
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
    """Ingests real open-access BOM & electronic component datasets and manages demo isolation."""

    def reclassify_legacy_demo_boms(self, db: Session) -> int:
        """
        Ensure legacy illustrative demo BOMs remain isolated in a clearly labeled DEMO namespace
        rather than appearing as verified production records.
        """
        updated = 0
        for bom in db.query(BOM).filter(BOM.verification_status == "ILLUSTRATIVE_DEMO").all():
            bom.data_quality_tag = "ILLUSTRATIVE_DEMO_DATA"
            if bom.source_dataset and not bom.source_dataset.startswith("DEMO_NAMESPACE::"):
                bom.source_dataset = f"DEMO_NAMESPACE::{bom.source_dataset}"
            updated += 1
        db.commit()
        return updated

    def ingest_hf_component_catalog(self, db: Session, max_items: int = 1000) -> int:
        """Verify/download and ingest HuggingFace mdnh/electronic-components-supply-chain (CC BY 4.0)."""
        BOM_RAW_DIR.mkdir(parents=True, exist_ok=True)
        hf_path = BOM_RAW_DIR / "hf_electronic_components.json"
        if not hf_path.exists():
            # Download dataset_clean.json directly from HuggingFace dataset repo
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
        inserted = 0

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
            inserted += 1

        db.commit()
        return db.query(CatalogComponent).count()

    def ingest_figshare_disassembly_boms(self, db: Session) -> Dict[str, int]:
        """
        Reconcile BOTH Figshare Disassembly workbooks (Disassembly_Detail_June2020.xlsx & Product_Bill_of_Materials_June2020.xlsx)
        and import ALL 95 reported consumer electronics products, preserving mass (g) and materials with NULL costs / UNKNOWN origins.
        """
        detail_path = BOM_RAW_DIR / "Disassembly_Detail_June2020.xlsx"
        pbom_path = BOM_RAW_DIR / "Product_Bill_of_Materials_June2020.xlsx"
        if not detail_path.exists() and not pbom_path.exists():
            return {"products_added": 0, "total_figshare_boms": 0}

        existing_names = {
            b.product_name.replace(" [Disassembly]", "").strip().lower()
            for b in db.query(BOM).filter(BOM.source_dataset.like("%figshare%")).all()
        }
        added = 0

        # 1. Extract all component-level disassembly products from Disassembly_Detail_June2020.xlsx
        if detail_path.exists():
            xl = pd.ExcelFile(detail_path)
            for sheet_name in xl.sheet_names:
                key = sheet_name.strip().lower()
                hs_code, cat_label = FIGSHARE_SHEET_HS.get(key, ("854370", sheet_name.strip()))
                df = pd.read_excel(xl, sheet_name=sheet_name)

                header_idx = None
                for idx, row in df.iterrows():
                    vals = [str(v).strip().lower() for v in row.values]
                    if "product name" in vals and "component" in vals:
                        header_idx = idx
                        break
                if header_idx is None:
                    continue

                headers = [str(v).strip() for v in df.iloc[header_idx].values]
                sub = df.iloc[header_idx + 1 :].copy()
                sub.columns = headers

                current_product: Optional[str] = None
                product_blocks: List[Tuple[str, List[Dict[str, Any]]]] = []
                components: List[Dict[str, Any]] = []

                for _, row in sub.iterrows():
                    pname = str(row.get("Product name") or "").strip()
                    comp_name = str(row.get("Component") or "").strip()
                    if pname and pname.lower() != "nan":
                        if current_product and components:
                            product_blocks.append((current_product, components))
                            components = []
                        current_product = pname
                    if not current_product or not comp_name or comp_name.lower() == "nan":
                        continue
                    if comp_name.lower().startswith("total"):
                        continue

                    mass_raw = row.get("Total mass (g)")
                    try:
                        mass_val = float(mass_raw) if pd.notna(mass_raw) else None
                    except Exception:
                        mass_val = None

                    mat_val = str(row.get("Primary material") or row.get("Material") or "").strip()
                    if mat_val.lower() == "nan":
                        mat_val = ""

                    components.append(
                        {
                            "component_name": comp_name[:250],
                            **_hs_hint_fields(comp_name),
                            "component_cost": None,
                            "unit_price": None,
                            "cost_basis": "UNKNOWN",
                            "price_verification_status": "UNVERIFIED",
                            "currency": "USD",
                            "quantity": 1.0,
                            "unit": "assembly",
                            "component_mass": mass_val,
                            "mass_unit": "g",
                            "material": mat_val or None,
                            "origin_status": "UNKNOWN",
                            "origin_verification_status": "UNKNOWN",
                            "evidence_reference": f"Figshare DOI 10.6084/m9.figshare.12513695 ({sheet_name.strip()} detail)",
                            "verification_status": "OFFICIAL_RESEARCH_DATASET",
                        }
                    )
                if current_product and components:
                    product_blocks.append((current_product, components))

                for prod_name, comps in product_blocks:
                    norm_name = prod_name.strip().lower()
                    if norm_name in existing_names:
                        continue
                    existing_names.add(norm_name)
                    pid = str(uuid.uuid4())
                    full_title = f"{prod_name} [Disassembly]"
                    db.add(
                        Product(
                            product_id=pid,
                            product_name=full_title[:250],
                            product_description=f"{cat_label} — Empirical disassembly BOM (Babbitt et al., Scientific Data 2020).",
                            hs_code=hs_code,
                            category=cat_label,
                            source_dataset="Figshare DOI:10.6084/m9.figshare.12513695",
                            verification_status="OFFICIAL_RESEARCH_DATASET",
                        )
                    )
                    db.flush()
                    bom = BOM(
                        product_id=pid,
                        product_name=full_title[:250],
                        product_description=f"{cat_label} — Empirical mass & component breakdown (cost=NULL, origin=UNKNOWN).",
                        hs_code=hs_code,
                        currency="USD",
                        source_dataset="Figshare DOI:10.6084/m9.figshare.12513695",
                        verification_status="OFFICIAL_RESEARCH_DATASET",
                        data_quality_tag="PUBLIC_RESEARCH_DATA",
                        is_sample=False,
                        notes="Disassembly_Detail_June2020.xlsx (Babbitt et al., 2020). Missing commercial cost/origin fields preserved as NULL/UNKNOWN.",
                    )
                    db.add(bom)
                    db.flush()
                    for c in comps:
                        db.add(BOMComponent(bom_id=bom.bom_id, **c))
                    added += 1
                db.commit()

        # 2. Reconcile any remaining products from Product_Bill_of_Materials_June2020.xlsx (95 products total)
        if pbom_path.exists():
            xl2 = pd.ExcelFile(pbom_path)
            mat_cols = [
                "Aluminum", "Copper", "Steel", "Plastic", "Li-ion battery", "PCB",
                "Flat panel glass", "CRT glass", "Other glass", "Other metals", "Others",
            ]
            for sheet_name in xl2.sheet_names:
                key = sheet_name.strip().lower()
                if key in {"summary", "references"}:
                    continue
                hs_code, cat_label = FIGSHARE_SHEET_HS.get(key, ("854370", sheet_name.strip()))
                df = pd.read_excel(xl2, sheet_name=sheet_name)

                header_idx = None
                for idx, row in df.iterrows():
                    vals = [str(v).strip().lower() for v in row.values]
                    if "product name" in vals:
                        header_idx = idx
                        break
                if header_idx is None:
                    continue

                headers = [str(v).strip() for v in df.iloc[header_idx].values]
                sub = df.iloc[header_idx + 1 :].copy()
                sub.columns = headers

                for _, row in sub.iterrows():
                    pname = str(row.get("Product name") or "").strip()
                    if not pname or pname.lower() in {"nan", "average", "maximum", "minimum", "total"}:
                        continue
                    norm_name = pname.lower()
                    if norm_name in existing_names:
                        continue

                    comps = []
                    for mc in mat_cols:
                        if mc in sub.columns:
                            raw_val = row.get(mc)
                            try:
                                mval = float(raw_val) if pd.notna(raw_val) else 0.0
                            except Exception:
                                mval = 0.0
                            if mval > 0:
                                comps.append(
                                    {
                                        "component_name": f"{mc} Fraction",
                                        **_hs_hint_fields(mc),
                                        "component_cost": None,
                                        "unit_price": None,
                                        "cost_basis": "UNKNOWN",
                                        "price_verification_status": "UNVERIFIED",
                                        "currency": "USD",
                                        "quantity": 1.0,
                                        "unit": "fraction",
                                        "component_mass": round(mval, 3),
                                        "mass_unit": "g",
                                        "material": mc,
                                        "origin_status": "UNKNOWN",
                                        "origin_verification_status": "UNKNOWN",
                                        "evidence_reference": f"Figshare DOI 10.6084/m9.figshare.12513695 ({sheet_name.strip()} BOM)",
                                        "verification_status": "OFFICIAL_RESEARCH_DATASET",
                                    }
                                )
                    if not comps:
                        continue
                    existing_names.add(norm_name)
                    pid = str(uuid.uuid4())
                    full_title = f"{pname} [Material BOM]"
                    db.add(
                        Product(
                            product_id=pid,
                            product_name=full_title[:250],
                            product_description=f"{cat_label} — Material composition BOM from Product_Bill_of_Materials_June2020.xlsx.",
                            hs_code=hs_code,
                            category=cat_label,
                            source_dataset="Figshare DOI:10.6084/m9.figshare.12513695",
                            verification_status="OFFICIAL_RESEARCH_DATASET",
                        )
                    )
                    db.flush()
                    bom = BOM(
                        product_id=pid,
                        product_name=full_title[:250],
                        product_description=f"{cat_label} — Reconciled empirical material BOM (cost=NULL, origin=UNKNOWN).",
                        hs_code=hs_code,
                        currency="USD",
                        source_dataset="Figshare DOI:10.6084/m9.figshare.12513695",
                        verification_status="OFFICIAL_RESEARCH_DATASET",
                        data_quality_tag="PUBLIC_RESEARCH_DATA",
                        is_sample=False,
                        notes="Product_Bill_of_Materials_June2020.xlsx. Missing supplier/cost/origin fields preserved as NULL/UNKNOWN.",
                    )
                    db.add(bom)
                    db.flush()
                    for c in comps:
                        db.add(BOMComponent(bom_id=bom.bom_id, **c))
                    added += 1
                db.commit()

        total_fig = db.query(BOM).filter(BOM.source_dataset.like("%figshare%")).count()
        return {"products_added": added, "total_figshare_boms": total_fig}

    def ingest_transience_database(self, db: Session) -> Dict[str, int]:
        """Download and ingest TRANSIENCE Product-Service Database (Zenodo 15517592, CC BY 4.0)."""
        BOM_RAW_DIR.mkdir(parents=True, exist_ok=True)
        dest = BOM_RAW_DIR / "TRANSIENCE_Product_Service_P_S_Database_v1.00.xlsx"
        if not dest.exists() or dest.stat().st_size < 10000:
            url = "https://zenodo.org/api/records/15517592/files/TRANSIENCE%20Product%20&%20Service%20(P&S)%20Database_v1.00.xlsx/content"
            resp = requests.get(url, timeout=60, headers={"User-Agent": "TradeLens/2.0"})
            resp.raise_for_status()
            dest.write_bytes(resp.content)

        sheet_hs_map = {
            "MInventory_batteries": ("850760", "Batteries & Energy Storage"),
            "MInventory_solar_pv": ("854143", "Solar PV Systems"),
            "MInventory_wind_turbines": ("850231", "Wind Turbines"),
            "MInventory_devices": ("847130", "Electronic Devices"),
            "MInventory_steel_vehicles": ("870380", "Passenger Vehicles"),
        }

        existing = {b.product_name for b in db.query(BOM).filter(BOM.source_dataset.like("%zenodo:15517592%")).all()}
        added = 0
        xl = pd.ExcelFile(dest)

        for sheet, (hs_code, category) in sheet_hs_map.items():
            if sheet not in xl.sheet_names:
                continue
            df = pd.read_excel(xl, sheet_name=sheet)
            if "Product" not in df.columns or "Material" not in df.columns:
                continue

            df["Product"] = df["Product"].ffill()
            mass_col = next((c for c in df.columns if "Mass (kg) [2025]" in str(c)), None)

            for prod_name, grp in df.groupby("Product", sort=False):
                pname = f"{str(prod_name).strip()} [TRANSIENCE]"
                if pname in existing or len(pname) < 12:
                    continue
                comps = []
                for _, r in grp.iterrows():
                    mgroup = str(r.get("Material Group") or "").strip()
                    mat = str(r.get("Material") or "").strip()
                    if not mat or mat.lower() == "nan":
                        continue
                    cname = f"{mgroup}: {mat}" if mgroup and mgroup.lower() != "nan" and mat.lower() == "total" else f"{mat} ({mgroup})"
                    mval = None
                    if mass_col and pd.notna(r.get(mass_col)):
                        try:
                            mval = round(float(r[mass_col]), 5)
                        except Exception:
                            mval = None
                    if mval is not None and mval <= 0:
                        continue
                    comps.append(
                        {
                            "component_name": cname[:250],
                            **_hs_hint_fields(cname),
                            "component_cost": None,
                            "unit_price": None,
                            "cost_basis": "UNKNOWN",
                            "price_verification_status": "UNVERIFIED",
                            "currency": "USD",
                            "quantity": 1.0,
                            "unit": "material_inventory",
                            "component_mass": mval,
                            "mass_unit": "kg",
                            "material": mat[:120],
                            "origin_status": "UNKNOWN",
                            "origin_verification_status": "UNKNOWN",
                            "evidence_reference": f"Zenodo 15517592 TRANSIENCE v1.00 ({sheet})",
                            "verification_status": "OFFICIAL_RESEARCH_DATASET",
                        }
                    )
                if not comps:
                    continue
                existing.add(pname)
                pid = str(uuid.uuid4())
                db.add(
                    Product(
                        product_id=pid,
                        product_name=pname[:250],
                        product_description=f"{category} — TRANSIENCE P&S Material Inventory v1.00 (CC BY 4.0).",
                        hs_code=hs_code,
                        category=category,
                        source_dataset="zenodo:15517592/TRANSIENCE_v1.00",
                        verification_status="OFFICIAL_RESEARCH_DATASET",
                    )
                )
                db.flush()
                bom = BOM(
                    product_id=pid,
                    product_name=pname[:250],
                    product_description=f"{category} — Preserved kg inventory (no synthetic costs; origins UNKNOWN).",
                    hs_code=hs_code,
                    currency="USD",
                    source_dataset="zenodo:15517592/TRANSIENCE_v1.00",
                    verification_status="OFFICIAL_RESEARCH_DATASET",
                    data_quality_tag="PUBLIC_RESEARCH_DATA",
                    is_sample=False,
                    notes="Zenodo Record 15517592 (CC BY 4.0). Not a manufacturer-issued costed BOM.",
                )
                db.add(bom)
                db.flush()
                for c in comps:
                    db.add(BOMComponent(bom_id=bom.bom_id, **c))
                added += 1
            db.commit()

        return {"products_added": added, "total_transience_boms": len(existing)}

    def ingest_pcb_bom_library(self, db: Session) -> Dict[str, int]:
        """Inspect ALL CSV, XLSX, and ODS files in Chiragb16/PCB-BOM-LIBRARY, deduplicate boards, and import unique BOMs."""
        if not PCB_RAW_DIR.exists():
            return {"files_scanned": 0, "unique_boards": 0, "duplicates_skipped": 0, "added": 0}

        existing_boms = db.query(BOM).filter(BOM.source_dataset.like("%PCB-BOM-LIBRARY%")).all()
        existing_titles = {b.product_name for b in existing_boms}

        seen_board_hashes = set()
        files_scanned = 0
        duplicates_skipped = 0
        added = 0

        data_files = sorted(
            p for p in PCB_RAW_DIR.iterdir()
            if p.is_file() and p.suffix.lower() in {".csv", ".xlsx", ".xls", ".ods"}
        )

        for fpath in data_files:
            files_scanned += 1
            rows: List[Dict[str, str]] = []
            try:
                if fpath.suffix.lower() == ".csv":
                    with fpath.open("r", encoding="utf-8", errors="ignore") as f:
                        rows = list(csv.DictReader(f))
                elif fpath.suffix.lower() in {".xlsx", ".xls"}:
                    df = pd.read_excel(fpath, dtype=str).fillna("")
                    rows = df.to_dict(orient="records")
                elif fpath.suffix.lower() == ".ods":
                    raw_rows = _parse_ods_rows(fpath)
                    if len(raw_rows) >= 2:
                        hdr = [str(c).strip() for c in raw_rows[0]]
                        for r in raw_rows[1:]:
                            rows.append({hdr[i]: (r[i] if i < len(r) else "") for i in range(len(hdr))})
            except Exception:
                continue

            components: List[Dict[str, Any]] = []
            sig_parts: List[str] = []
            for row in rows:
                norm_row = {str(k).strip().lower(): str(v).strip() for k, v in row.items() if k is not None}
                mpn = norm_row.get("manufacturer_part_number") or norm_row.get("mpn") or norm_row.get("part") or ""
                val = norm_row.get("value") or norm_row.get("comment") or norm_row.get("description") or norm_row.get("designator") or mpn
                if not val or val.lower() == "nan":
                    continue
                qty_raw = norm_row.get("qty") or norm_row.get("quantity") or "1"
                try:
                    qty = float(re.sub(r"[^0-9.]", "", qty_raw) or "1")
                    qty = qty if qty > 0 else 1.0
                except Exception:
                    qty = 1.0
                sup = "DigiKey / LCSC" if any(k in norm_row for k in ("digikey", "digikey part number", "lcsc", "lcpc part number")) else None
                sig_parts.append(f"{mpn or val}:{qty}")
                components.append(
                    {
                        "component_name": (f"{val} ({mpn})" if mpn and mpn != val else val)[:250],
                        "mpn": mpn[:120] if mpn else None,
                        **_hs_hint_fields(f"{val} {mpn}"),
                        "supplier_name": sup,
                        "component_cost": None,
                        "unit_price": None,
                        "cost_basis": "UNKNOWN",
                        "price_verification_status": "UNVERIFIED",
                        "currency": "USD",
                        "quantity": qty,
                        "unit": "pcs",
                        "origin_status": "UNKNOWN",
                        "origin_verification_status": "UNKNOWN",
                        "evidence_reference": f"github.com/Chiragb16/PCB-BOM-LIBRARY ({fpath.name})",
                        "verification_status": "OPEN_SOURCE_HARDWARE_BOM",
                    }
                )

            if not components:
                continue
            board_hash = hashlib.sha256("|".join(sorted(sig_parts)).encode("utf-8")).hexdigest()
            if board_hash in seen_board_hashes:
                duplicates_skipped += 1
                continue
            seen_board_hashes.add(board_hash)

            board_title = f"PCB Board — {fpath.stem.strip()} [PCB-BOM-LIBRARY]"
            if board_title in existing_titles or any(fpath.stem.lower() in t.lower() for t in existing_titles):
                continue

            stem_low = fpath.stem.lower()
            hs_code = "851762" if ("gateway" in stem_low or "sim" in stem_low) else ("850440" if "power" in stem_low else "853400")
            pid = str(uuid.uuid4())
            db.add(
                Product(
                    product_id=pid,
                    product_name=board_title[:250],
                    product_description=f"Open-source hardware PCB BOM parsed from {fpath.name}.",
                    hs_code=hs_code,
                    category="PCB Assembly",
                    source_dataset="github:Chiragb16/PCB-BOM-LIBRARY",
                    verification_status="OPEN_SOURCE_HARDWARE_BOM",
                )
            )
            db.flush()
            bom = BOM(
                product_id=pid,
                product_name=board_title[:250],
                product_description=f"Unique board from Chiragb16/PCB-BOM-LIBRARY ({fpath.name}; costs=NULL, origins=UNKNOWN).",
                hs_code=hs_code,
                currency="USD",
                source_dataset="github:Chiragb16/PCB-BOM-LIBRARY",
                verification_status="OPEN_SOURCE_HARDWARE_BOM",
                data_quality_tag="PUBLIC_RESEARCH_DATA",
                is_sample=False,
                notes=f"Unique fingerprint {board_hash[:12]}. Preserves NULL cost & UNKNOWN legal origin.",
            )
            db.add(bom)
            db.flush()
            for c in components:
                db.add(BOMComponent(bom_id=bom.bom_id, **c))
            db.commit()
            existing_titles.add(board_title)
            added += 1

        return {
            "files_scanned": files_scanned,
            "unique_boards": len(seen_board_hashes),
            "duplicates_skipped": duplicates_skipped,
            "added": added,
        }

    def seed_six_customs_demo_boms(self, db: Session) -> int:
        """Deprecated hardcoded seeder retained as no-op to enforce zero synthetic/hardcoded production data."""
        return 0
