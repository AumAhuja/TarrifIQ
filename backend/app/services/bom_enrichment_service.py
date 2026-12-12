"""Component cost, Country of Origin evidence, and HS suggestion enrichment service.

Integrity rules:
- Never invents prices: missing catalog/supplier prices remain NULL.
- Distinguishes indicative catalog prices, supplier quotations, verified invoices, and user-entered prices.
- Never treats manufacturer country or supplier country as legal Country of Origin.
- Never marks keyword/category HS suggestions as human-verified or customs-confirmed.
"""

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.database.models import BOM, BOMComponent, CatalogComponent, OriginCertificate

KEYWORD_HS_HINTS: List[Tuple[str, str, float]] = [
    ("li-ion battery", "850760", 0.72),
    ("battery", "850760", 0.65),
    ("motherboard", "853400", 0.68),
    ("pcb", "853400", 0.65),
    ("circuit board", "853400", 0.65),
    ("board", "853400", 0.50),
    ("hard drive", "847170", 0.70),
    ("cd tray", "847170", 0.60),
    ("optical", "847170", 0.58),
    ("storage", "847170", 0.55),
    ("keyboard", "847160", 0.68),
    ("display", "852411", 0.62),
    ("screen", "852411", 0.60),
    ("flat panel glass", "700719", 0.62),
    ("crt glass", "701120", 0.65),
    ("other glass", "702000", 0.55),
    ("charger", "850440", 0.68),
    ("adapter", "850440", 0.62),
    ("power supply", "850440", 0.68),
    ("fan", "841459", 0.65),
    ("heatsink", "761699", 0.60),
    ("heat sink", "761699", 0.60),
    ("speaker", "851829", 0.62),
    ("camera", "852589", 0.62),
    ("sensor", "903180", 0.58),
    ("cable", "854442", 0.60),
    ("wire", "854442", 0.55),
    ("aluminum", "760612", 0.55),
    ("aluminium", "760612", 0.55),
    ("copper", "740911", 0.55),
    ("steel", "720839", 0.55),
    ("plastic", "392690", 0.52),
    ("casing", "392690", 0.52),
    ("housing", "392690", 0.52),
    ("chassis", "847330", 0.55),
]


def _norm_mpn(value: Optional[str]) -> str:
    if not value:
        return ""
    return re.sub(r"[^A-Z0-9]", "", value.upper())


def suggest_component_hs(
    text: str,
    category: Optional[str] = None,
    original_hs: Optional[str] = None,
    original_version: str = "HS_2022",
) -> Dict[str, Any]:
    """Produce a non-verified HS classification hint while preserving original HS metadata."""
    low = (text or "").lower()
    up = (text or "").upper()

    suggested: Optional[str] = None
    confidence: Optional[float] = None
    source: Optional[str] = None

    for kw, hs, conf in KEYWORD_HS_HINTS:
        if kw in low:
            suggested = hs
            confidence = conf
            source = "KEYWORD_HEURISTIC"
            break

    if not suggested:
        if any(k in up for k in ("ESP32", "STM32", "MCU", "RTC", "ATMEGA", "TPS", "LM3", "74HC")):
            suggested, confidence, source = "854239", 0.58, "ELECTRONIC_PART_HEURISTIC"
        elif any(k in up for k in ("MOSFET", "DIODE", "LED", "TVS", "BJT", "ZENER")):
            suggested, confidence, source = "854110", 0.58, "ELECTRONIC_PART_HEURISTIC"
        elif any(k in up for k in ("OHM", "KOHM", "MOHM", "RESISTOR")):
            suggested, confidence, source = "853321", 0.60, "ELECTRONIC_PART_HEURISTIC"
        elif any(k in up for k in ("CAPACITOR", "UF", "NF", "PF", "MLCC")):
            suggested, confidence, source = "853224", 0.60, "ELECTRONIC_PART_HEURISTIC"
        elif any(k in up for k in ("INDUCTOR", "FERRITE", "CHOKE", "UH", "MH")):
            suggested, confidence, source = "850450", 0.58, "ELECTRONIC_PART_HEURISTIC"
        elif any(k in up for k in ("HEADER", "USB", "CONNECTOR", "SOCKET", "JACK", "TERMINAL")):
            suggested, confidence, source = "853669", 0.58, "ELECTRONIC_PART_HEURISTIC"
        elif any(k in up for k in ("CRYSTAL", "XTAL", "MHZ", "KHZ", "OSCILLATOR")):
            suggested, confidence, source = "854160", 0.58, "ELECTRONIC_PART_HEURISTIC"

    return {
        "suggested_hs_code": suggested,
        "hs_confidence": confidence,
        "hs_classification_source": source,
        "hs_verification_status": "SUGGESTED_UNVERIFIED" if suggested else "UNCLASSIFIED",
        "hs_human_confirmed": False,
        "original_hs_code": original_hs,
        "original_hs_version": original_version or "HS_2022",
    }


def _find_catalog_match(db: Session, comp: BOMComponent) -> Optional[CatalogComponent]:
    """Match BOM component against CatalogComponent by MPN or manufacturer+name (never fabricates)."""
    if comp.mpn:
        exact = db.query(CatalogComponent).filter(CatalogComponent.mpn.ilike(comp.mpn.strip())).first()
        if exact:
            return exact
        target_norm = _norm_mpn(comp.mpn)
        if len(target_norm) >= 4:
            # Bounded prefix lookup for punctuation-variant MPNs
            prefix = comp.mpn.strip()[:4]
            candidates = db.query(CatalogComponent).filter(CatalogComponent.mpn.ilike(f"%{prefix}%")).limit(40).all()
            for cand in candidates:
                if _norm_mpn(cand.mpn) == target_norm:
                    return cand

    # Fallback: manufacturer + clean part token inside component_name
    tokens = [t for t in re.split(r"[\s(),/]+", comp.component_name or "") if len(t) >= 5]
    if comp.manufacturer and tokens:
        for tok in tokens[:3]:
            hit = (
                db.query(CatalogComponent)
                .filter(
                    CatalogComponent.manufacturer.ilike(f"%{comp.manufacturer.strip()}%"),
                    or_(CatalogComponent.mpn.ilike(f"%{tok}%"), CatalogComponent.component_name.ilike(f"%{tok}%")),
                )
                .first()
            )
            if hit:
                return hit

    for tok in tokens[:2]:
        if re.search(r"[A-Za-z]", tok) and re.search(r"\d", tok):
            hit = db.query(CatalogComponent).filter(CatalogComponent.mpn.ilike(tok)).first()
            if hit:
                return hit
    return None


def enrich_bom_components(
    db: Session,
    bom_id: str,
    *,
    include_catalog_prices: bool = True,
    include_linked_evidence: bool = True,
    include_hs_suggestions: bool = True,
) -> Dict[str, Any]:
    """
    Enrich a BOM's components from supplier catalog & linked origin evidence without fabricating values.
    """
    bom = db.query(BOM).filter(BOM.bom_id == bom_id).first()
    if not bom:
        raise ValueError(f"BOM '{bom_id}' not found.")

    certs = db.query(OriginCertificate).filter(OriginCertificate.bom_id == bom_id).all() if include_linked_evidence else []
    now_iso = datetime.now(timezone.utc).date().isoformat()

    stats = {
        "bom_id": bom_id,
        "components_scanned": len(bom.components),
        "prices_enriched_from_catalog": 0,
        "prices_still_missing": 0,
        "origins_linked_from_certificates": 0,
        "origins_still_unknown": 0,
        "hs_suggestions_added": 0,
        "suppliers_enriched": 0,
    }

    for comp in bom.components:
        # 1. Preserve original HS classification if present
        if comp.hs_code and not comp.original_hs_code:
            comp.original_hs_code = comp.hs_code
            comp.original_hs_version = comp.hs_version or "HS_2022"

        # 2. Catalog lookup (MPN / manufacturer)
        cat_hit = _find_catalog_match(db, comp) if (include_catalog_prices or include_hs_suggestions) else None

        if cat_hit:
            if not comp.manufacturer and cat_hit.manufacturer:
                comp.manufacturer = cat_hit.manufacturer
            if not comp.datasheet_url and cat_hit.datasheet_url:
                comp.datasheet_url = cat_hit.datasheet_url
            if not comp.supplier_name and cat_hit.suppliers_json:
                first_sup = cat_hit.suppliers_json[0].get("name")
                if first_sup:
                    comp.supplier_name = first_sup
                    stats["suppliers_enriched"] += 1

            # Enrich price ONLY when real catalog price exists AND not already verified/user-entered
            if include_catalog_prices and cat_hit.unit_price is not None:
                cur_pv = (comp.price_verification_status or "UNVERIFIED").upper()
                if cur_pv not in {"VERIFIED_INVOICE", "SUPPLIER_QUOTATION", "USER_ENTERED"} and (
                    comp.unit_price is None or comp.component_cost is None
                ):
                    qty = float(comp.quantity or 1.0)
                    comp.unit_price = round(float(cat_hit.unit_price), 4)
                    comp.currency = (cat_hit.currency or comp.currency or "USD").upper()
                    if comp.component_cost is None or (comp.cost_basis or "UNKNOWN").upper() in {"UNKNOWN", "UNIT_X_QTY"}:
                        comp.component_cost = round(comp.unit_price * qty, 4)
                        comp.cost_basis = "UNIT_X_QTY"
                    comp.price_source = f"SUPPLIER_CATALOG ({cat_hit.source_dataset})"
                    comp.price_retrieval_date = now_iso
                    comp.price_verification_status = "INDICATIVE_CATALOG"
                    stats["prices_enriched_from_catalog"] += 1

            if include_hs_suggestions and cat_hit.suggested_hs_code:
                if not comp.suggested_hs_code:
                    comp.suggested_hs_code = cat_hit.suggested_hs_code
                    comp.hs_confidence = cat_hit.confidence_score or 0.65
                    comp.hs_classification_source = f"CATALOG_CATEGORY ({cat_hit.source_dataset})"
                if not comp.hs_code:
                    comp.hs_code = cat_hit.suggested_hs_code
                    comp.hs_verification_status = "SUGGESTED_UNVERIFIED"
                    comp.hs_human_confirmed = False
                    stats["hs_suggestions_added"] += 1

        # 3. Fallback non-verified keyword HS suggestion (never marked verified!)
        if include_hs_suggestions and not comp.suggested_hs_code:
            hint = suggest_component_hs(
                f"{comp.component_name or ''} {comp.material or ''}",
                original_hs=comp.original_hs_code or comp.hs_code,
                original_version=comp.hs_version or "HS_2022",
            )
            if hint["suggested_hs_code"]:
                comp.suggested_hs_code = hint["suggested_hs_code"]
                comp.hs_confidence = hint["hs_confidence"]
                comp.hs_classification_source = hint["hs_classification_source"]
                if not comp.hs_code:
                    comp.hs_code = hint["suggested_hs_code"]
                    comp.hs_verification_status = "SUGGESTED_UNVERIFIED"
                    comp.hs_human_confirmed = False
                    stats["hs_suggestions_added"] += 1

        # 4. Linked OriginCertificate / Supplier Declaration enrichment (never assume manufacturer_country == CoO!)
        if include_linked_evidence and certs:
            matched_cert = next(
                (
                    c
                    for c in certs
                    if c.component_name
                    and (
                        c.component_name.strip().lower() in (comp.component_name or "").lower()
                        or (comp.component_name or "").lower() in c.component_name.strip().lower()
                    )
                ),
                None,
            )
            if not matched_cert:
                matched_cert = next((c for c in certs if not c.component_name), None)

            if matched_cert:
                ctype = (matched_cert.certificate_type or "SUPPLIER_DECLARATION").upper()
                if ctype in {"COO", "CERTIFICATE_OF_ORIGIN"}:
                    comp.origin_evidence_type = "CERTIFICATE_OF_ORIGIN"
                elif ctype in {"MANUFACTURING_RECORD", "VERIFIED_SUPPLIER_RECORD"}:
                    comp.origin_evidence_type = ctype
                else:
                    comp.origin_evidence_type = "SUPPLIER_DECLARATION"
                comp.evidence_reference = f"{matched_cert.document_name} ({matched_cert.issuing_organization})"
                if not comp.country_of_origin and matched_cert.country:
                    comp.country_of_origin = matched_cert.country
                comp.origin_verification_status = (
                    "VERIFIED"
                    if (matched_cert.verification_status or "").upper() in {"VERIFIED", "OFFICIAL_DOCUMENT"}
                    else "SUPPLIER_DECLARED"
                )
                stats["origins_linked_from_certificates"] += 1

        if comp.component_cost is None and comp.unit_price is None:
            stats["prices_still_missing"] += 1
        if (comp.origin_status or "UNKNOWN").upper() == "UNKNOWN" or not comp.country_of_origin:
            stats["origins_still_unknown"] += 1

    db.commit()
    db.refresh(bom)
    return stats
