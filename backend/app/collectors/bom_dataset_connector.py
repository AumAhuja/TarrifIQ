"""BOM Dataset Connector ingesting Figshare Disassembly (95 products), HuggingFace (791 components), GitHub PCB BOMs, and 6 domain BOMs."""

import csv
import json
import pathlib
import uuid
from typing import Any, Dict, List
import pandas as pd
from sqlalchemy.orm import Session

from app.config.settings import DATA_DIR
from app.database.models import BOM, BOMComponent, CatalogComponent, Product, Supplier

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


class BOMDatasetConnector:
    """Ingests real open-access BOM & electronic component datasets plus 6 core trade compliance product BOMs."""

    def ingest_hf_component_catalog(self, db: Session, max_items: int = 791) -> int:
        hf_path = BOM_RAW_DIR / "hf_electronic_components.json"
        if not hf_path.exists():
            return 0
        if db.query(CatalogComponent).count() > 0:
            return db.query(CatalogComponent).count()

        records = json.loads(hf_path.read_text(encoding="utf-8"))
        seen_suppliers = set()
        inserted = 0

        for item in records[:max_items]:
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
                    if not db.query(Supplier).filter(Supplier.supplier_name == sname).first():
                        db.add(
                            Supplier(
                                supplier_name=sname,
                                supplier_country=None,  # Distributor HQ != component country of origin
                                source_dataset="mdnh/electronic-components-supply-chain",
                                verification_status="OFFICIAL_RESEARCH_DATASET",
                            )
                        )

            cat = item.get("category") or ""
            suggested_hs = next((hs for k, hs in CATEGORY_TO_HS.items() if k.lower() in cat.lower()), "854239")

            db.add(
                CatalogComponent(
                    mpn=item.get("mpn"),
                    component_name=item.get("mpn") or item.get("description") or "Electronic Component",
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
                    attribution="CC BY 4.0 (mdnh/electronic-components-supply-chain; underlying Nexar/Octopart metadata subject to source terms). Manufacturer country != Country of Origin.",
                    suggested_hs_code=suggested_hs,
                )
            )
            inserted += 1

        db.commit()
        return inserted

    def ingest_figshare_disassembly_boms(self, db: Session) -> int:
        """
        Parse representative consumer electronic products from Disassembly_Detail_June2020.xlsx
        (DOI: 10.6084/m9.figshare.12513695 / 11306792).
        Preserves exact mass (g) measurements; leaves missing cost/supplier/origin as NULL/UNKNOWN.
        """
        xlsx_path = BOM_RAW_DIR / "Disassembly_Detail_June2020.xlsx"
        if not xlsx_path.exists():
            return 0

        target_sheets = [
            ("Laptop", "847130", "Portable automatic data processing machines (Laptop)"),
            ("Smartphone", "851713", "Smartphones (Disassembly empirical BOM)"),
            ("Tablet ", "847130", "Tablet computing device (Disassembly empirical BOM)"),
            ("Drone ", "880622", "Unmanned aircraft / Drone (Disassembly empirical BOM)"),
            ("Gaming console", "950450", "Video game console (Disassembly empirical BOM)"),
        ]
        created = 0
        for sheet_name, hs_code, desc in target_sheets:
            try:
                df = pd.read_excel(xlsx_path, sheet_name=sheet_name)
            except Exception:
                continue

            # Find header row containing 'Product name' and 'Component'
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

            # Take first complete product block from this sheet
            current_product = None
            components: List[Dict[str, Any]] = []
            for _, row in sub.iterrows():
                pname = str(row.get("Product name") or "").strip()
                comp_name = str(row.get("Component") or "").strip()
                if pname and pname.lower() != "nan":
                    if current_product and components:
                        break
                    current_product = pname
                if not current_product or not comp_name or comp_name.lower() in {"nan", "total mass (g)"}:
                    if comp_name.lower() == "total mass (g)" and components:
                        break
                    continue

                mass_raw = row.get("Total mass (g)")
                try:
                    mass_val = float(mass_raw) if pd.notna(mass_raw) else None
                except Exception:
                    mass_val = None

                # Infer approximate component HS only as suggested classification or leave None
                comp_hs = None
                cl = comp_name.lower()
                if "battery" in cl:
                    comp_hs = "850760"
                elif "display" in cl or "screen" in cl:
                    comp_hs = "852411"
                elif "board" in cl or "pcb" in cl or "motherboard" in cl:
                    comp_hs = "853400"
                elif "fan" in cl:
                    comp_hs = "841459"
                elif "hard drive" in cl or "storage" in cl:
                    comp_hs = "847170"
                elif "keyboard" in cl:
                    comp_hs = "847160"

                components.append(
                    {
                        "component_name": comp_name,
                        "hs_code": comp_hs,
                        "component_cost": None,  # Disassembly dataset has mass, not cost!
                        "currency": "USD",
                        "quantity": 1.0,
                        "unit": "assembly",
                        "component_mass": mass_val,
                        "mass_unit": "g",
                        "origin_status": "UNKNOWN",
                        "evidence_reference": f"Figshare DOI 10.6084/m9.figshare.12513695 ({sheet_name.strip()} sheet)",
                        "verification_status": "OFFICIAL_RESEARCH_DATASET",
                    }
                )

            if current_product and components:
                existing = db.query(BOM).filter(BOM.product_name == f"{current_product} [Disassembly]").first()
                if not existing:
                    prod_id = str(uuid.uuid4())
                    db.add(
                        Product(
                            product_id=prod_id,
                            product_name=f"{current_product} [Disassembly]",
                            product_description=desc,
                            hs_code=hs_code,
                            category=sheet_name.strip(),
                            source_dataset="Figshare DOI:10.6084/m9.figshare.12513695",
                            verification_status="OFFICIAL_RESEARCH_DATASET",
                        )
                    )
                    db.flush()
                    bom = BOM(
                        product_id=prod_id,
                        product_name=f"{current_product} [Disassembly]",
                        product_description=f"{desc} — Empirical mass-only disassembly BOM (origins & costs require user entry).",
                        hs_code=hs_code,
                        currency="USD",
                        source_dataset="Figshare DOI:10.6084/m9.figshare.12513695",
                        verification_status="OFFICIAL_RESEARCH_DATASET",
                        is_sample=True,
                        notes="Empirical disassembly mass data (Babbitt et al., Scientific Data 2020). Missing supplier, origin, and cost fields are intentionally NULL/UNKNOWN.",
                    )
                    db.add(bom)
                    db.flush()
                    for c in components:
                        db.add(BOMComponent(bom_id=bom.bom_id, **c))
                    db.commit()
                    created += 1

        return created

    def ingest_pcb_bom_library(self, db: Session) -> int:
        """Import open-source hardware PCB BOM examples from GitHub Chiragb16/PCB-BOM-LIBRARY."""
        if not PCB_RAW_DIR.exists():
            return 0
        targets = [
            ("gateway.csv", "IoT Gateway PCB Assembly (ESP32-WROOM)", "851762"),
            ("power.csv", "Embedded Power Distribution PCB", "850440"),
        ]
        created = 0
        for fname, title, hs_code in targets:
            fpath = PCB_RAW_DIR / fname
            if not fpath.exists() or db.query(BOM).filter(BOM.product_name == title).first():
                continue
            components = []
            with fpath.open("r", encoding="utf-8", errors="ignore") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    mpn = (row.get("MANUFACTURER_PART_NUMBER") or row.get("Mpn") or "").strip()
                    val = (row.get("Value") or row.get("Comment") or mpn or "PCB Part").strip()
                    qty_raw = (row.get("Qty") or "1").strip()
                    try:
                        qty = float(qty_raw) if float(qty_raw) > 0 else 1.0
                    except Exception:
                        qty = 1.0
                    components.append(
                        {
                            "component_name": f"{val} ({mpn})" if mpn and mpn != val else val,
                            "mpn": mpn or None,
                            "hs_code": "854239" if "ESP" in val.upper() or "IC" in val.upper() else "853224",
                            "supplier_name": "DigiKey / LCSC (from PCB BOM Library)",
                            "component_cost": None,  # Not provided in source CSV
                            "currency": "USD",
                            "quantity": qty,
                            "unit": "pcs",
                            "origin_status": "UNKNOWN",
                            "evidence_reference": f"github.com/Chiragb16/PCB-BOM-LIBRARY ({fname})",
                            "verification_status": "OPEN_SOURCE_HARDWARE_BOM",
                        }
                    )
            if components:
                prod_id = str(uuid.uuid4())
                db.add(
                    Product(
                        product_id=prod_id,
                        product_name=title,
                        product_description="Open-source PCB BOM imported from Chiragb16/PCB-BOM-LIBRARY.",
                        hs_code=hs_code,
                        category="PCB Assembly",
                        source_dataset="github:Chiragb16/PCB-BOM-LIBRARY",
                        verification_status="OPEN_SOURCE_HARDWARE_BOM",
                    )
                )
                db.flush()
                bom = BOM(
                    product_id=prod_id,
                    product_name=title,
                    product_description="Open-source PCB BOM (component costs and legal origins require verification).",
                    hs_code=hs_code,
                    currency="USD",
                    source_dataset="github:Chiragb16/PCB-BOM-LIBRARY",
                    verification_status="OPEN_SOURCE_HARDWARE_BOM",
                    is_sample=True,
                    notes="Imported from GitHub Chiragb16/PCB-BOM-LIBRARY; missing prices/origins preserved as NULL/UNKNOWN.",
                )
                db.add(bom)
                db.flush()
                for c in components[:20]:
                    db.add(BOMComponent(bom_id=bom.bom_id, **c))
                db.commit()
                created += 1
        return created

    def seed_six_customs_demo_boms(self, db: Session) -> int:
        """
        Ensure all 6 required product categories have customs-ready illustrative BOMs
        explicitly labeled ILLUSTRATIVE_DEMO (distinct from empirical research datasets).
        """
        demos = [
            {
                "product_name": "EV Lithium-Ion Battery Pack (48V/100Ah)",
                "product_description": "Illustrative EV traction battery pack assembled in India for UK/US/CN compliance evaluation.",
                "hs_code": "850760",
                "category": "Energy Storage / EV",
                "ex_works_price": 85000.0,
                "fob_value": 85000.0,
                "currency": "INR",
                "components": [
                    ("Battery cells", "850760", "CN", "CN", 40000.0, "Cell manufacturing and electrolyte filling", "NON_ORIGINATING", "Illustrative CN cell supplier invoice"),
                    ("Circuit board (BMS PCB)", "853400", "JP", "JP", 10000.0, "PCB fabrication and SMT assembly", "NON_ORIGINATING", "Illustrative JP PCB datasheet"),
                    ("Aluminum thermal casing", "761699", "IN", "IN", 15000.0, "Aluminum stamping and enclosure machining", "ORIGINATING", "Illustrative IN mill certificate"),
                    ("Module welding, BMS integration & testing", "850760", "IN", "IN", 20000.0, "Laser tab welding, BMS firmware calibration & thermal testing", "ORIGINATING", "Illustrative IN assembly work order"),
                ],
            },
            {
                "product_name": "Enterprise Laptop Computer (14-inch)",
                "product_description": "Illustrative portable automatic data processing machine (HS 8471.30).",
                "hs_code": "847130",
                "category": "Consumer Electronics",
                "ex_works_price": 45000.0,
                "fob_value": 45000.0,
                "currency": "INR",
                "components": [
                    ("Processor & SoC Motherboard", "847330", "TW", "TW", 16000.0, "Semiconductor packaging & SMT motherboard assembly", "NON_ORIGINATING", "Illustrative TW semiconductor invoice"),
                    ("IPS LCD Display Module", "852411", "CN", "CN", 8500.0, "TFT panel lamination", "NON_ORIGINATING", "Illustrative CN display invoice"),
                    ("Li-ion Laptop Battery Pack", "850760", "IN", "IN", 4500.0, "Battery pack assembly & protection circuit", "ORIGINATING", "Illustrative IN supplier declaration"),
                    ("Magnesium Chassis & Final System Integration", "847130", "IN", "IN", 16000.0, "CNC chassis fabrication, BIOS provisioning & burn-in", "ORIGINATING", "Illustrative IN manufacturing log"),
                ],
            },
            {
                "product_name": "Industrial 3-Phase AC Electric Motor (15 kW)",
                "product_description": "Illustrative multi-phase AC electric motor (HS 8501.52).",
                "hs_code": "850152",
                "category": "Industrial Machinery",
                "ex_works_price": 32000.0,
                "fob_value": 32000.0,
                "currency": "INR",
                "components": [
                    ("Electrical steel stator laminations", "722511", "IN", "IN", 9500.0, "Silicon steel stamping & annealing", "ORIGINATING", "Illustrative IN steel mill certificate"),
                    ("Enameled copper winding wire", "854411", "IN", "IN", 7500.0, "Copper rod drawing & enamel insulation", "ORIGINATING", "Illustrative IN wire certificate"),
                    ("Precision ball bearings", "848210", "DE", "DE", 3500.0, "Bearing grinding & raceway heat treatment", "NON_ORIGINATING", "Illustrative DE bearing invoice"),
                    ("Cast-iron housing, rotor balancing & winding", "850300", "IN", "IN", 11500.0, "Sand casting, CNC machining, coil insertion & load testing", "ORIGINATING", "Illustrative IN factory job sheet"),
                ],
            },
            {
                "product_name": "Men's Woven Cotton Dress Shirt",
                "product_description": "Illustrative woven cotton garment (HS 6205.20).",
                "hs_code": "620520",
                "category": "Textiles & Apparel",
                "ex_works_price": 1200.0,
                "fob_value": 1200.0,
                "currency": "INR",
                "components": [
                    ("Combed cotton woven shirting fabric", "520832", "IN", "IN", 620.0, "Spinning, weaving & reactive dyeing in India", "ORIGINATING", "Illustrative IN textile mill declaration"),
                    ("Interlining & polyester buttons", "392690", "CN", "CN", 80.0, "Button molding", "NON_ORIGINATING", "Illustrative CN trim invoice"),
                    ("Cutting, stitching, finishing & inspection", "620520", "IN", "IN", 500.0, "Pattern cutting, multi-needle stitching & garment washing", "ORIGINATING", "Illustrative IN garment factory log"),
                ],
            },
            {
                "product_name": "Monocrystalline Solar PV Module (550W)",
                "product_description": "Illustrative assembled photovoltaic solar panel (HS 8541.43).",
                "hs_code": "854143",
                "category": "Renewable Energy",
                "ex_works_price": 14000.0,
                "fob_value": 14000.0,
                "currency": "INR",
                "components": [
                    ("Monocrystalline silicon solar cells", "854142", "CN", "CN", 6800.0, "Wafer doping & PERC cell fabrication", "NON_ORIGINATING", "Illustrative CN cell invoice"),
                    ("Tempered low-iron solar glass", "700719", "IN", "IN", 2200.0, "Float glass tempering & AR coating", "ORIGINATING", "Illustrative IN glass certificate"),
                    ("Anodized aluminum frame & EVA encapsulant", "761090", "IN", "IN", 2400.0, "Aluminum extrusion & anodizing", "ORIGINATING", "Illustrative IN extrusion certificate"),
                    ("Stringing, vacuum lamination & EL testing", "854143", "IN", "IN", 2600.0, "Tabbing-stringing, lamination & flash testing", "ORIGINATING", "Illustrative IN module assembly log"),
                ],
            },
            {
                "product_name": "5G Smartphone Handset (128GB)",
                "product_description": "Illustrative 5G cellular smartphone (HS 8517.13).",
                "hs_code": "851713",
                "category": "Consumer Electronics",
                "ex_works_price": 22000.0,
                "fob_value": 22000.0,
                "currency": "INR",
                "components": [
                    ("AMOLED touchscreen display", "852491", "KR", "KR", 5500.0, "OLED deposition & digitizer bonding", "NON_ORIGINATING", "Illustrative KR display invoice"),
                    ("5G RF & Application Processor SoC", "854231", "TW", "TW", 6200.0, "Wafer foundry & BGA packaging", "NON_ORIGINATING", "Illustrative TW chipset invoice"),
                    ("Lithium-polymer battery", "850760", "IN", "IN", 1800.0, "Cell pouch assembly", "ORIGINATING", "Illustrative IN battery invoice"),
                    ("PCBA SMT, enclosure & RF calibration", "851713", "IN", "IN", 8500.0, "Surface-mount assembly, final integration & SAR/RF testing", "ORIGINATING", "Illustrative IN EMS factory log"),
                ],
            },
        ]

        added = 0
        for d in demos:
            if db.query(BOM).filter(BOM.product_name == d["product_name"]).first():
                continue
            prod_id = str(uuid.uuid4())
            db.add(
                Product(
                    product_id=prod_id,
                    product_name=d["product_name"],
                    product_description=d["product_description"],
                    hs_code=d["hs_code"],
                    category=d["category"],
                    source_dataset="TradeLens Illustrative Customs BOM",
                    verification_status="ILLUSTRATIVE_DEMO",
                )
            )
            db.flush()
            bom = BOM(
                product_id=prod_id,
                product_name=d["product_name"],
                product_description=d["product_description"],
                hs_code=d["hs_code"],
                final_product_value=d["ex_works_price"],
                ex_works_price=d["ex_works_price"],
                fob_value=d["fob_value"],
                currency=d["currency"],
                source_dataset="TradeLens Illustrative Customs BOM",
                verification_status="ILLUSTRATIVE_DEMO",
                is_sample=True,
                notes="ILLUSTRATIVE SAMPLE DATA — Replace supplier/origin/cost entries with verified commercial invoices & CoOs for production rulings.",
            )
            db.add(bom)
            db.flush()
            for cname, chs, sup_c, orig_c, cost, proc, status, ev in d["components"]:
                db.add(
                    BOMComponent(
                        bom_id=bom.bom_id,
                        component_name=cname,
                        hs_code=chs,
                        supplier_country=sup_c,
                        country_of_origin=orig_c,
                        component_cost=cost,
                        currency=d["currency"],
                        quantity=1.0,
                        unit="unit",
                        manufacturing_process=proc,
                        origin_status=status,
                        evidence_reference=ev,
                        verification_status="ILLUSTRATIVE_DEMO",
                    )
                )
            db.commit()
            added += 1
        return added
