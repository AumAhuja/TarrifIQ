"""Dynamic BOM ingestion, intelligent column mapping, rule-aware field requirement engine, and cell validation."""

import io
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
import pandas as pd
from sqlalchemy.orm import Session

from app.database.repositories import find_applicable_agreements, find_origin_rules_for_hs
from app.normalization.country_mapper import get_country_name, normalize_country_code
from app.normalization.hs_normalizer import try_normalize_hs_code
from app.services.bom_enrichment_service import suggest_component_hs

CANONICAL_FIELDS = [
    "component_name",
    "mpn",
    "description",
    "quantity",
    "unit",
    "unit_price",
    "component_cost",
    "currency",
    "country_of_origin",
    "origin_country_code",
    "origin_status",
    "supplier_name",
    "supplier_country",
    "manufacturer",
    "hs_code",
    "hs_version",
    "manufacturing_process",
    "component_mass",
    "mass_unit",
    "evidence_reference",
]

# Exact/high-confidence normalized header aliases -> (target_field, confidence, needs_confirmation)
HEADER_ALIASES: Dict[str, Tuple[str, float, bool]] = {
    "component_name": ("component_name", 0.99, False),
    "component": ("component_name", 0.96, False),
    "part_name": ("component_name", 0.95, False),
    "item": ("component_name", 0.92, False),
    "item_name": ("component_name", 0.95, False),
    "material_name": ("component_name", 0.92, False),
    "name": ("component_name", 0.90, False),
    "comment": ("component_name", 0.88, False),
    "mpn": ("mpn", 0.99, False),
    "manufacturer_part_number": ("mpn", 0.99, False),
    "mfr_part_number": ("mpn", 0.97, False),
    "part_number": ("mpn", 0.95, False),
    "part_no": ("mpn", 0.94, False),
    "p_n": ("mpn", 0.92, False),
    "sku": ("mpn", 0.88, False),
    "part": ("mpn", 0.72, True),
    "component_description": ("description", 0.96, False),
    "description": ("description", 0.92, False),
    "desc": ("description", 0.78, True),
    "quantity": ("quantity", 0.99, False),
    "qty": ("quantity", 0.98, False),
    "count": ("quantity", 0.93, False),
    "component_quantity": ("quantity", 0.99, False),
    "qnty": ("quantity", 0.95, False),
    "units": ("quantity", 0.76, True),
    "unit": ("unit", 0.96, False),
    "uom": ("unit", 0.98, False),
    "unit_of_measure": ("unit", 0.99, False),
    "component_unit": ("unit", 0.98, False),
    "unit_price": ("unit_price", 0.99, False),
    "unit_cost": ("unit_price", 0.99, False),
    "price_per_unit": ("unit_price", 0.98, False),
    "unit_rate": ("unit_price", 0.95, False),
    "cost_per_unit": ("unit_price", 0.96, False),
    "component_cost": ("component_cost", 0.99, False),
    "total_cost": ("component_cost", 0.99, False),
    "total_line_cost": ("component_cost", 0.99, False),
    "line_cost": ("component_cost", 0.98, False),
    "line_total": ("component_cost", 0.98, False),
    "line_item_cost": ("component_cost", 0.99, False),
    "extended_cost": ("component_cost", 0.98, False),
    "extended_price": ("component_cost", 0.98, False),
    "amount": ("component_cost", 0.76, True),
    "cost": ("component_cost", 0.88, False),
    "price": ("unit_price", 0.72, True),  # Ambiguous unit vs total -> confirm with user!
    "value": ("component_name", 0.68, True),  # Often KiCad/EDA component value (e.g. "10uF"), not price!
    "currency": ("currency", 0.99, False),
    "curr": ("currency", 0.92, False),
    "ccy": ("currency", 0.95, False),
    "country_of_origin": ("country_of_origin", 0.99, False),
    "declared_country_of_origin": ("country_of_origin", 0.99, False),
    "country_of_origin_name": ("country_of_origin", 0.99, False),
    "declared_origin": ("country_of_origin", 0.98, False),
    "origin_country": ("country_of_origin", 0.98, False),
    "coo": ("country_of_origin", 0.97, False),
    "origin": ("country_of_origin", 0.95, False),
    "origin_country_code": ("origin_country_code", 0.99, False),
    "country_code": ("origin_country_code", 0.96, False),
    "coo_code": ("origin_country_code", 0.98, False),
    "country": ("country_of_origin", 0.65, True),  # Could be supplier vs origin -> ask confirmation
    "origin_status": ("origin_status", 0.99, False),
    "originating_status": ("origin_status", 0.98, False),
    "supplier_name": ("supplier_name", 0.99, False),
    "manufacturer_or_supplier": ("supplier_name", 0.97, False),
    "supplier": ("supplier_name", 0.93, False),
    "vendor": ("supplier_name", 0.93, False),
    "vendor_name": ("supplier_name", 0.96, False),
    "distributor": ("supplier_name", 0.90, False),
    "supplier_country": ("supplier_country", 0.99, False),
    "vendor_country": ("supplier_country", 0.96, False),
    "ship_from": ("supplier_country", 0.85, True),
    "manufacturer": ("manufacturer", 0.99, False),
    "mfr": ("manufacturer", 0.96, False),
    "maker": ("manufacturer", 0.90, False),
    "brand": ("manufacturer", 0.78, True),
    "hs_code": ("hs_code", 0.99, False),
    "component_hs_code": ("hs_code", 0.99, False),
    "suggested_hs_code": ("hs_code", 0.90, False),
    "hs": ("hs_code", 0.93, False),
    "tariff_code": ("hs_code", 0.95, False),
    "hts": ("hs_code", 0.92, False),
    "commodity_code": ("hs_code", 0.94, False),
    "hs_version": ("hs_version", 0.98, False),
    "manufacturing_process": ("manufacturing_process", 0.99, False),
    "process": ("manufacturing_process", 0.90, False),
    "operation": ("manufacturing_process", 0.76, True),
    "component_mass": ("component_mass", 0.99, False),
    "mass": ("component_mass", 0.94, False),
    "weight": ("component_mass", 0.92, False),
    "mass_unit": ("mass_unit", 0.98, False),
    "evidence_reference": ("evidence_reference", 0.99, False),
    "evidence_source": ("evidence_reference", 0.98, False),
    "origin_evidence": ("evidence_reference", 0.97, False),
    "certificate": ("evidence_reference", 0.88, False),
}

PLACEHOLDER_STRINGS = {"", "nan", "none", "null", "n/a", "na", "tbd", "unknown", "-", "--", "?"}
VALID_ISO2_CODES = {
    "IN", "CN", "GB", "XI", "US", "JP", "DE", "KR", "TW", "FR", "IT", "ES", "NL", "BE", "SE", "CH",
    "CA", "MX", "BR", "SG", "MY", "TH", "VN", "ID", "PH", "AU", "NZ", "AE", "SA", "TR", "PL", "CZ",
    "HU", "AT", "FI", "DK", "NO", "IE", "PT", "GR", "RO", "IL", "ZA", "EG", "HK", "BD", "LK", "PK",
}
VALID_CURRENCY_CODES = {"INR", "USD", "GBP", "CNY", "EUR", "JPY", "KRW", "TWD", "CHF", "CAD", "AUD", "SGD", "HKD", "AED", "MXN"}


class BOMParseError(ValueError):
    """Raised when an uploaded BOM file is unreadable, corrupted, or contains no rows."""


def _norm_header(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(header).strip().lower()).strip("_")


def parse_raw_upload_file(raw_bytes: bytes, filename: str) -> Tuple[List[str], List[Dict[str, Any]]]:
    """Read CSV or XLSX/XLS upload cleanly without discarding columns or mutating original values."""
    if not raw_bytes or len(raw_bytes.strip()) == 0:
        raise BOMParseError("Uploaded file is empty.")

    low = (filename or "bom.csv").lower()
    try:
        if low.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(raw_bytes), dtype=str, keep_default_na=False)
        elif low.endswith((".xlsx", ".xls")):
            df = pd.read_excel(io.BytesIO(raw_bytes), dtype=str, keep_default_na=False)
        else:
            raise BOMParseError("Unsupported BOM file format. Upload .csv, .xlsx, or .xls.")
    except BOMParseError:
        raise
    except Exception as exc:
        raise BOMParseError(f"Failed to parse uploaded BOM file '{filename}': {exc}") from exc

    headers = [str(c).strip() for c in df.columns if str(c).strip() and not str(c).startswith("Unnamed:")]
    if not headers:
        raise BOMParseError("No recognizable column headers found in uploaded BOM.")

    raw_rows: List[Dict[str, Any]] = []
    for rec in df.to_dict(orient="records"):
        clean_row = {str(k).strip(): ("" if rec[k] is None else str(rec[k]).strip()) for k in df.columns}
        if any(v for v in clean_row.values()):
            raw_rows.append(clean_row)

    if not raw_rows:
        raise BOMParseError("Uploaded BOM contains column headers but zero data rows.")

    return headers, raw_rows


def detect_column_mapping(
    headers: List[str],
    mapping_override: Optional[Dict[str, str]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Infer target canonical fields or extra columns for each header, flagging uncertain mappings."""
    mapping: Dict[str, Dict[str, Any]] = {}
    used_targets: Dict[str, str] = {}

    for h in headers:
        if mapping_override and h in mapping_override:
            chosen = mapping_override[h]
            mapping[h] = {
                "target_field": chosen,
                "confidence": 1.0,
                "needs_confirmation": False,
                "confirmed": True,
                "method": "USER_CONFIRMED",
            }
            if chosen != "extra_attribute":
                used_targets[chosen] = h
            continue

        nh = _norm_header(h)
        if nh in HEADER_ALIASES:
            target, conf, needs_conf = HEADER_ALIASES[nh]
            # Avoid silently double-mapping two different headers to the exact same canonical field
            if target in used_targets:
                mapping[h] = {
                    "target_field": "extra_attribute",
                    "suggested_field": target,
                    "confidence": 0.55,
                    "needs_confirmation": True,
                    "confirmed": False,
                    "method": "DUPLICATE_TARGET_CONFLICT",
                }
            else:
                mapping[h] = {
                    "target_field": target,
                    "confidence": conf,
                    "needs_confirmation": needs_conf,
                    "confirmed": not needs_conf,
                    "method": "EXACT_ALIAS" if not needs_conf else "FUZZY_ALIAS",
                }
                used_targets[target] = h
        else:
            mapping[h] = {
                "target_field": "extra_attribute",
                "confidence": 1.0,
                "needs_confirmation": False,
                "confirmed": True,
                "method": "PRESERVED_EXTRA_COLUMN",
            }

    return mapping


def _parse_float(raw: Any) -> Tuple[Optional[float], bool]:
    """Parse float strictly. Returns (value_or_none, is_invalid_nonempty)."""
    if raw is None:
        return None, False
    s = str(raw).replace(",", "").strip()
    if s.lower() in PLACEHOLDER_STRINGS:
        return None, False
    try:
        return float(s), False
    except ValueError:
        return None, True


def build_components_from_raw_rows(
    raw_rows: List[Dict[str, Any]],
    mapping: Dict[str, Dict[str, Any]],
    default_currency: str = "USD",
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Transform immutable raw rows using detected/confirmed mapping without discarding custom columns."""
    reverse_map: Dict[str, str] = {}
    extra_cols: List[str] = []
    for src_col, meta in mapping.items():
        tgt = meta.get("target_field")
        if tgt and tgt != "extra_attribute":
            reverse_map[tgt] = src_col
        else:
            extra_cols.append(src_col)

    components: List[Dict[str, Any]] = []
    for idx, row in enumerate(raw_rows):
        def raw_for(target: str) -> str:
            src = reverse_map.get(target)
            return str(row.get(src, "")).strip() if src else ""

        comp_name = raw_for("component_name") or raw_for("description") or raw_for("mpn") or f"Row {idx + 1}"
        mpn_raw = raw_for("mpn") or None
        qty_raw = raw_for("quantity")
        qty_val, qty_invalid = _parse_float(qty_raw)

        unit_price_raw = raw_for("unit_price")
        unit_price_val, _ = _parse_float(unit_price_raw)

        total_cost_raw = raw_for("component_cost")
        total_cost_val, _ = _parse_float(total_cost_raw)

        cost_basis = "UNKNOWN"
        resolved_total = None
        if total_cost_val is not None:
            resolved_total = total_cost_val
            cost_basis = "LINE_ITEM_TOTAL"
        elif unit_price_val is not None and qty_val is not None and qty_val > 0 and not qty_invalid:
            resolved_total = round(unit_price_val * qty_val, 4)
            cost_basis = "UNIT_X_QTY"

        curr_raw = (raw_for("currency") or default_currency or "USD").upper()
        coo_raw = raw_for("country_of_origin")
        coo_code_raw = raw_for("origin_country_code")
        coo_clean = coo_raw if coo_raw and coo_raw.lower() not in PLACEHOLDER_STRINGS else None
        coo_code_norm = (
            normalize_country_code(coo_code_raw)
            if coo_code_raw and coo_code_raw.lower() not in PLACEHOLDER_STRINGS
            else (normalize_country_code(coo_clean) if coo_clean else None)
        )
        # Retain readable name ("China") if provided alongside ISO code ("CN"); if only code given, retain readable name or code
        coo_retained = coo_clean or (get_country_name(coo_code_norm) if coo_code_norm else None)

        sup_country_raw = raw_for("supplier_country")
        sup_country_norm = (
            normalize_country_code(sup_country_raw)
            if sup_country_raw and sup_country_raw.lower() not in PLACEHOLDER_STRINGS
            else None
        )

        orig_status_raw = raw_for("origin_status").strip().upper()
        if orig_status_raw in {"ORIGINATING", "NON_ORIGINATING", "DECLARED", "DECLARED_TEST", "UNKNOWN"}:
            orig_status = orig_status_raw
        elif orig_status_raw:
            orig_status = orig_status_raw
        elif coo_retained and coo_code_norm:
            orig_status = "DECLARED"
        else:
            orig_status = "UNKNOWN"

        hs_col_src = _norm_header(reverse_map.get("hs_code") or "")
        hs_is_suggested_col = "suggested" in hs_col_src
        hs_raw = raw_for("hs_code")
        hs_norm = try_normalize_hs_code(hs_raw) if hs_raw and hs_raw.lower() not in PLACEHOLDER_STRINGS else None
        hs_digits = hs_norm.digits if hs_norm else (hs_raw if hs_raw and hs_raw.lower() not in PLACEHOLDER_STRINGS else None)
        hs_ver = raw_for("hs_version") or "HS_2022"
        hint = suggest_component_hs(f"{comp_name} {raw_for('description')}", original_hs=hs_digits, original_version=hs_ver)

        mass_val, _ = _parse_float(raw_for("component_mass"))

        extra_attrs = {col: row.get(col, "") for col in extra_cols if col in row}
        now_iso = datetime.now(timezone.utc).isoformat()
        provenance: Dict[str, Any] = {}
        for tgt in CANONICAL_FIELDS:
            src_h = reverse_map.get(tgt)
            if src_h and row.get(src_h, "") != "":
                provenance[tgt] = {
                    "source": "USER_PROVIDED",
                    "entry_method": "BOM_FILE_UPLOAD",
                    "timestamp": now_iso,
                    "verification_status": "USER_UPLOADED",
                    "original_value": row.get(src_h),
                    "updated_value": row.get(src_h),
                }

        components.append(
            {
                "component_name": comp_name[:250],
                "mpn": mpn_raw[:120] if mpn_raw else None,
                "manufacturer": (raw_for("manufacturer") or None),
                "supplier_name": (raw_for("supplier_name") or None),
                "supplier_country": sup_country_norm,
                "country_of_origin": coo_retained,
                "origin_country_code": coo_code_norm,
                "component_cost": resolved_total,
                "unit_price": unit_price_val,
                "cost_basis": cost_basis,
                "price_source": "USER_UPLOAD" if resolved_total is not None or unit_price_val is not None else None,
                "price_verification_status": "USER_ENTERED"
                if (resolved_total is not None or unit_price_val is not None)
                else "UNVERIFIED",
                "currency": curr_raw,
                "quantity": qty_val if (qty_val is not None and qty_val > 0) else 1.0,
                "unit": raw_for("unit") or "unit",
                "component_mass": mass_val,
                "mass_unit": raw_for("mass_unit") or "g",
                "manufacturing_process": (raw_for("manufacturing_process") or None),
                "hs_code": hs_digits,
                "original_hs_code": hs_digits,
                "original_hs_version": hs_ver,
                "suggested_hs_code": hs_digits if hs_is_suggested_col else hint["suggested_hs_code"],
                "hs_confidence": hint["hs_confidence"],
                "hs_classification_source": (
                    "USER_UPLOAD_SUGGESTED" if (hs_digits and hs_is_suggested_col) else ("USER_UPLOAD" if hs_digits else hint["hs_classification_source"])
                ),
                "hs_verification_status": (
                    "SUGGESTED_UNVERIFIED" if (hs_digits and hs_is_suggested_col) else ("USER_ENTERED" if hs_digits else hint["hs_verification_status"])
                ),
                "hs_human_confirmed": False,
                "hs_version": hs_ver,
                "origin_status": orig_status,
                "origin_evidence_type": "SUPPLIER_DECLARATION" if (orig_status != "UNKNOWN" and coo_code_norm) else None,
                "origin_verification_status": "SUPPLIER_DECLARED"
                if (orig_status != "UNKNOWN" and coo_code_norm)
                else "UNKNOWN",
                "evidence_reference": (raw_for("evidence_reference") or None),
                "verification_status": "USER_UPLOADED",
                "original_values_json": {**row, "__mapped_columns": reverse_map},
                "extra_attributes_json": extra_attrs,
                "enrichment_provenance_json": provenance,
            }
        )

    return components, extra_cols


def determine_field_requirements(
    db: Session,
    exporting_country: str,
    importing_country: str,
    hs_code: str,
    agreement_id: Optional[str] = None,
    rvc_method_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Dynamically compute REQUIRED / CONDITIONAL / OPTIONAL fields from corridor, FTA, PSR, and RVC formula."""
    exp = (normalize_country_code(exporting_country) or exporting_country or "IN").upper()
    imp = (normalize_country_code(importing_country) or importing_country or "GB").upper()
    hs_norm = try_normalize_hs_code(hs_code or "")
    hs_digits = hs_norm.digits if hs_norm else ""

    agreements = find_applicable_agreements(db, imp, exp) if exp != imp else []
    in_force = [a for a in agreements if a.status == "IN_FORCE"]
    selected_ag = None
    if agreement_id:
        selected_ag = next((a for a in agreements if a.agreement_id == agreement_id), None)
    if not selected_ag:
        selected_ag = in_force[0] if in_force else (agreements[0] if agreements else None)

    matched_rule = None
    if selected_ag and hs_digits:
        rules = find_origin_rules_for_hs(db, selected_ag.agreement_id, hs_digits)
        matched_rule = rules[0] if rules else None

    has_fta = selected_ag is not None
    rvc_method = (
        rvc_method_override
        or (matched_rule.rvc_method if matched_rule and matched_rule.rvc_method else None)
        or (selected_ag.default_rvc_formula if selected_ag else None)
        or "BUILD_DOWN"
    ).upper()
    needs_rvc = bool(
        has_fta and ((matched_rule and matched_rule.rvc_threshold is not None) or (not matched_rule and rvc_method_override))
    )
    needs_shift = bool(has_fta and matched_rule and matched_rule.tariff_shift_level)
    needs_process = bool(has_fta and matched_rule and matched_rule.specific_manufacturing_process)
    is_wo = bool(has_fta and matched_rule and (matched_rule.rule_type or "").upper() == "WO")

    valuation_field = "ex_works_price" if rvc_method in {"EX_WORKS", "EXW", "MAX_NOM"} else "fob_value"

    fields: Dict[str, Dict[str, str]] = {
        "component_name": {"requirement": "REQUIRED", "reason": "Identifies each BOM line item."},
        "quantity": {
            "requirement": "REQUIRED" if needs_rvc else "OPTIONAL",
            "reason": "Required to verify unit cost * quantity line-item totals under RVC."
            if needs_rvc
            else "Optional when RVC valuation is not active.",
        },
        "unit_price": {
            "requirement": "CONDITIONAL" if needs_rvc else "OPTIONAL",
            "reason": "Required alongside quantity unless total line-item cost is directly supplied."
            if needs_rvc
            else "Optional under MFN / non-RVC evaluation.",
        },
        "component_cost": {
            "requirement": "REQUIRED" if needs_rvc else "OPTIONAL",
            "reason": f"Mandatory for {rvc_method} Regional Value Content (threshold {matched_rule.rvc_threshold}%)."
            if needs_rvc and matched_rule
            else ("Mandatory for RVC calculation." if needs_rvc else "Optional when rule does not require RVC."),
        },
        "currency": {
            "requirement": "REQUIRED" if needs_rvc else "OPTIONAL",
            "reason": "Required to normalize component prices to product valuation currency."
            if needs_rvc
            else "Optional when component pricing is omitted.",
        },
        "country_of_origin": {
            "requirement": "REQUIRED" if has_fta else "OPTIONAL",
            "reason": f"Mandatory to establish originating vs non-originating material under {selected_ag.short_name}."
            if has_fta and selected_ag
            else "Optional when no preferential FTA applies (standard MFN corridor).",
        },
        "origin_status": {
            "requirement": "REQUIRED" if has_fta else "OPTIONAL",
            "reason": f"Mandatory originating classification under {selected_ag.short_name} Rules of Origin."
            if has_fta and selected_ag
            else "Optional on non-FTA MFN corridor.",
        },
        "hs_code": {
            "requirement": "REQUIRED" if needs_shift else ("CONDITIONAL" if is_wo or needs_rvc else "OPTIONAL"),
            "reason": f"Mandatory for {matched_rule.tariff_shift_level} tariff-shift verification under {selected_ag.short_name}."
            if needs_shift and matched_rule and selected_ag
            else "Helpful for Customs/BOM audit; optional when rule requires only RVC or no FTA applies.",
        },
        "manufacturing_process": {
            "requirement": "REQUIRED" if needs_process else "OPTIONAL",
            "reason": f"Mandatory specific process required: {matched_rule.specific_manufacturing_process}"
            if needs_process and matched_rule
            else "Optional supporting production evidence.",
        },
        "supplier_name": {"requirement": "OPTIONAL", "reason": "Useful supply-chain traceability metadata."},
        "supplier_country": {"requirement": "OPTIONAL", "reason": "Informational only (Supplier Country != Origin)."},
        "mpn": {"requirement": "OPTIONAL", "reason": "Useful for catalog lookup; not legally mandatory for compliance."},
        "manufacturer": {"requirement": "OPTIONAL", "reason": "Informational manufacturer attribution."},
        "component_mass": {"requirement": "OPTIONAL", "reason": "Optional physical weight reference."},
        valuation_field: {
            "requirement": "REQUIRED" if needs_rvc else "OPTIONAL",
            "reason": f"Final {valuation_field.replace('_', ' ').title()} required as denominator for {rvc_method} RVC."
            if needs_rvc
            else "Optional when rule does not calculate RVC.",
        },
    }

    return {
        "exporting_country": exp,
        "importing_country": imp,
        "hs_code": hs_digits or hs_code,
        "has_applicable_fta": has_fta,
        "agreement_id": selected_ag.agreement_id if selected_ag else None,
        "agreement_name": selected_ag.short_name if selected_ag else None,
        "agreement_status": selected_ag.status if selected_ag else "NO_AGREEMENT",
        "rule_id": matched_rule.rule_id if matched_rule else None,
        "rule_type": matched_rule.rule_type if matched_rule else None,
        "rule_logic": matched_rule.rule_logic if matched_rule else None,
        "rule_summary": matched_rule.legal_text if matched_rule else "Standard MFN treatment (no FTA rule)",
        "rvc_threshold": matched_rule.rvc_threshold if matched_rule else None,
        "rvc_method": rvc_method if needs_rvc else None,
        "tariff_shift_level": matched_rule.tariff_shift_level if matched_rule else None,
        "specific_manufacturing_process": matched_rule.specific_manufacturing_process if matched_rule else None,
        "valuation_field": valuation_field,
        "needs_rvc": needs_rvc,
        "needs_shift": needs_shift,
        "needs_process": needs_process,
        "fields": fields,
    }


def validate_bom_against_context(
    db: Session,
    bom: Any,
    exporting_country: str = "IN",
    importing_country: str = "GB",
    hs_code: Optional[str] = None,
    agreement_id: Optional[str] = None,
    rvc_method_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate every BOM header & component cell strictly (GREEN/RED/YELLOW) and emit exact workflow state."""
    req_profile = determine_field_requirements(
        db,
        exporting_country=exporting_country,
        importing_country=importing_country,
        hs_code=hs_code or bom.hs_code,
        agreement_id=agreement_id,
        rvc_method_override=rvc_method_override,
    )
    field_specs = req_profile["fields"]
    val_field = req_profile["valuation_field"]
    exp = req_profile["exporting_country"]
    imp = req_profile["importing_country"]

    # Inspect uncertain header mappings
    col_map = getattr(bom, "column_mapping_json", None) or {}
    uncertain_mappings = [
        {"header": h, **meta}
        for h, meta in col_map.items()
        if isinstance(meta, dict) and meta.get("needs_confirmation") and not meta.get("confirmed")
    ]

    valid_req = 0
    missing_req = 0
    invalid_cnt = 0
    optional_missing = 0

    # Header Finished Product HS check (never allow placeholder 000000 to verify cleanly!)
    raw_final_hs = (hs_code or getattr(bom, "hs_code", None) or "").strip()
    parsed_final_hs = try_normalize_hs_code(raw_final_hs) if raw_final_hs and raw_final_hs != "000000" else None
    if parsed_final_hs:
        header_hs_cell = {
            "field": "hs_code",
            "requirement": "REQUIRED",
            "color": "GREEN",
            "status": "VALID",
            "value": parsed_final_hs.digits,
            "explanation": f"Valid Finished Product HS {parsed_final_hs.digits}.",
        }
        valid_req += 1
    elif not raw_final_hs or raw_final_hs == "000000":
        header_hs_cell = {
            "field": "hs_code",
            "requirement": "REQUIRED",
            "color": "RED",
            "status": "MISSING_REQUIRED",
            "value": None,
            "explanation": "Enter the Finished Product HS code (6–10 digits, e.g. 850760) in Section 1 and click Revalidate BOM.",
        }
        missing_req += 1
    else:
        header_hs_cell = {
            "field": "hs_code",
            "requirement": "REQUIRED",
            "color": "RED",
            "status": "INVALID",
            "value": raw_final_hs,
            "explanation": f"Finished Product HS '{raw_final_hs}' is invalid (expected 4–10 digits, chapters 01–99).",
        }
        invalid_cnt += 1

    # Header final valuation check
    denom_val = (
        bom.ex_works_price
        if val_field == "ex_works_price"
        else bom.fob_value
    ) or bom.ex_works_price or bom.fob_value or bom.final_product_value
    val_req = field_specs[val_field]["requirement"]
    if denom_val is not None and float(denom_val) > 0:
        header_val_cell = {
            "field": val_field,
            "requirement": val_req,
            "color": "GREEN",
            "status": "VALID",
            "value": float(denom_val),
            "explanation": f"Valid positive {val_field.replace('_', ' ')} ({denom_val} {bom.currency}).",
        }
        if val_req == "REQUIRED":
            valid_req += 1
    elif denom_val is not None and float(denom_val) <= 0:
        header_val_cell = {
            "field": val_field,
            "requirement": val_req,
            "color": "RED",
            "status": "INVALID",
            "value": denom_val,
            "explanation": f"{val_field.replace('_', ' ')} must be strictly greater than 0.",
        }
        invalid_cnt += 1
    else:
        is_req = val_req == "REQUIRED"
        header_val_cell = {
            "field": val_field,
            "requirement": val_req,
            "color": "RED" if is_req else "YELLOW",
            "status": "MISSING_REQUIRED" if is_req else "OPTIONAL_MISSING",
            "value": None,
            "explanation": field_specs[val_field]["reason"],
        }
        if is_req:
            missing_req += 1
        else:
            optional_missing += 1

    component_results: List[Dict[str, Any]] = []
    seen_sigs: Dict[str, List[int]] = {}
    comps = list(bom.components or [])

    for idx, c in enumerate(comps):
        orig_raw = getattr(c, "original_values_json", None) or {}
        mapped_cols = orig_raw.get("__mapped_columns", {}) if isinstance(orig_raw, dict) else {}

        def orig_str(field: str) -> Optional[str]:
            col = mapped_cols.get(field)
            if col and col in orig_raw:
                return str(orig_raw[col])
            return None

        cells: Dict[str, Dict[str, Any]] = {}

        def record_cell(
            field: str,
            color: str,
            status: str,
            norm_val: Any,
            explanation: str,
            req_override: Optional[str] = None,
        ):
            nonlocal valid_req, missing_req, invalid_cnt, optional_missing
            req_kind = req_override or field_specs.get(field, {}).get("requirement", "OPTIONAL")
            cells[field] = {
                "field": field,
                "requirement": req_kind,
                "color": color,
                "status": status,
                "original_value": orig_str(field),
                "normalized_value": norm_val,
                "explanation": explanation,
            }
            if status == "INVALID":
                invalid_cnt += 1
            elif color == "RED":
                missing_req += 1
            elif color == "YELLOW":
                optional_missing += 1
            elif color == "GREEN" and req_kind in {"REQUIRED", "CONDITIONAL"}:
                valid_req += 1

        # 1. component_name
        cname = (c.component_name or "").strip()
        if not cname or cname.lower() in PLACEHOLDER_STRINGS or len(cname) < 2:
            record_cell("component_name", "RED", "MISSING_REQUIRED", cname or None, "Component name is missing or placeholder.")
        else:
            record_cell("component_name", "GREEN", "VALID", cname, "Valid component description/name.")

        def _user_edited(fld: str) -> bool:
            prov = getattr(c, "enrichment_provenance_json", None) or {}
            entry = prov.get(fld)
            return isinstance(entry, dict) and entry.get("entry_method") != "BOM_FILE_UPLOAD"

        # 2. quantity (check raw upload presence & validity if uploaded!)
        qty_col = mapped_cols.get("quantity")
        raw_qty = orig_raw.get(qty_col) if qty_col else None
        qty_edited = _user_edited("quantity")
        qty_req = field_specs["quantity"]["requirement"]
        if qty_col and raw_qty is not None and not qty_edited:
            parsed_q, bad_q = _parse_float(raw_qty)
            if bad_q or (parsed_q is not None and parsed_q <= 0):
                record_cell("quantity", "RED", "INVALID", raw_qty, f"Quantity '{raw_qty}' must be a positive number.")
            elif parsed_q is None:
                c_color = "RED" if qty_req == "REQUIRED" else "YELLOW"
                c_stat = "MISSING_REQUIRED" if qty_req == "REQUIRED" else "OPTIONAL_MISSING"
                record_cell("quantity", c_color, c_stat, None, "Quantity cell was blank in uploaded file.")
            else:
                record_cell("quantity", "GREEN", "VALID", parsed_q, f"Valid quantity ({parsed_q}).")
        elif c.quantity is None or float(c.quantity) <= 0:
            record_cell("quantity", "RED", "INVALID", c.quantity, "Quantity must be > 0.")
        elif not qty_col and not qty_edited and c.unit_price is not None and (c.cost_basis or "") == "UNKNOWN":
            c_color = "RED" if qty_req == "REQUIRED" else "YELLOW"
            record_cell("quantity", c_color, "MISSING_REQUIRED" if qty_req == "REQUIRED" else "OPTIONAL_MISSING", None, "Quantity missing for unit price.")
        else:
            record_cell("quantity", "GREEN", "VALID", float(c.quantity), f"Valid quantity ({float(c.quantity)}).")

        # 3. unit_price & 4. component_cost
        cost_req = field_specs["component_cost"]["requirement"]
        up_col = mapped_cols.get("unit_price")
        raw_up = orig_raw.get(up_col) if up_col else None
        _, bad_up = _parse_float(raw_up) if (up_col and not _user_edited("unit_price")) else (None, False)
        tc_col = mapped_cols.get("component_cost")
        raw_tc = orig_raw.get(tc_col) if tc_col else None
        _, bad_tc = _parse_float(raw_tc) if (tc_col and not _user_edited("component_cost")) else (None, False)

        eff_cost = None
        if (c.cost_basis or "").upper() == "UNIT_X_QTY" and c.unit_price is not None:
            eff_cost = round(float(c.unit_price) * float(c.quantity or 1.0), 4)
        elif c.component_cost is not None:
            eff_cost = round(float(c.component_cost), 4)
        elif c.unit_price is not None:
            eff_cost = round(float(c.unit_price) * float(c.quantity or 1.0), 4)

        if bad_up or (c.unit_price is not None and float(c.unit_price) < 0):
            record_cell("unit_price", "RED", "INVALID", raw_up or c.unit_price, "Unit price must be a non-negative number.")
        elif c.unit_price is not None:
            record_cell("unit_price", "GREEN", "VALID", float(c.unit_price), f"Valid unit price ({c.unit_price} {c.currency}).")
        else:
            need_unit = cost_req == "REQUIRED" and eff_cost is None
            record_cell(
                "unit_price",
                "RED" if need_unit else "YELLOW",
                "MISSING_REQUIRED" if need_unit else "OPTIONAL_MISSING",
                None,
                "Unit price missing (enter unit price × qty or direct line total)."
                if need_unit
                else "Optional unit price not provided.",
            )

        # Consistency check if both unit_price and explicit component_cost exist and disagree wildly
        unit_total_mismatch = False
        if c.unit_price is not None and c.component_cost is not None and c.quantity and float(c.quantity) > 0:
            expected = round(float(c.unit_price) * float(c.quantity), 4)
            if expected > 0 and abs(float(c.component_cost) - expected) / expected > 0.02 and (c.cost_basis or "") == "UNIT_X_QTY":
                unit_total_mismatch = True

        if bad_tc or (c.component_cost is not None and float(c.component_cost) < 0) or unit_total_mismatch:
            record_cell(
                "component_cost",
                "RED",
                "INVALID",
                raw_tc or c.component_cost,
                "Line cost is non-numeric, negative, or inconsistent with unit_price × quantity.",
            )
        elif eff_cost is not None:
            record_cell(
                "component_cost",
                "GREEN",
                "VALID",
                eff_cost,
                f"Valid line total ({eff_cost} {c.currency}; basis: {c.cost_basis or 'LINE_ITEM_TOTAL'}).",
            )
        else:
            record_cell(
                "component_cost",
                "RED" if cost_req == "REQUIRED" else "YELLOW",
                "MISSING_REQUIRED" if cost_req == "REQUIRED" else "OPTIONAL_MISSING",
                None,
                field_specs["component_cost"]["reason"],
            )

        # 5. currency
        cur = (c.currency or "").strip().upper()
        cur_req = field_specs["currency"]["requirement"]
        if not cur:
            record_cell("currency", "RED" if cur_req == "REQUIRED" else "YELLOW", "MISSING_REQUIRED" if cur_req == "REQUIRED" else "OPTIONAL_MISSING", None, "Currency missing.")
        elif cur not in VALID_CURRENCY_CODES:
            record_cell("currency", "RED", "INVALID", cur, f"Unrecognized currency code '{cur}'. Use 3-letter ISO (USD, INR, GBP, CNY, EUR).")
        else:
            record_cell("currency", "GREEN", "VALID", cur, f"Valid ISO currency ({cur}).")

        # 6. country_of_origin & origin_country_code & 7. origin_status
        coo_col = mapped_cols.get("country_of_origin")
        raw_coo = orig_raw.get(coo_col, "") if coo_col else ""
        coo_edited = _user_edited("country_of_origin") or _user_edited("origin_country_code")
        coo_text = (c.country_of_origin or "").strip()
        coo_code_stored = (getattr(c, "origin_country_code", None) or "").strip().upper()
        coo_iso = normalize_country_code(coo_code_stored or coo_text)
        orig_req = field_specs["country_of_origin"]["requirement"]

        if coo_col and raw_coo and raw_coo.lower() not in PLACEHOLDER_STRINGS and not coo_edited and normalize_country_code(raw_coo) is None:
            record_cell("country_of_origin", "RED", "INVALID", raw_coo, f"Unrecognized Country of Origin '{raw_coo}'. Provide valid country name or ISO-2 code.")
        elif not coo_text and not coo_code_stored:
            record_cell(
                "country_of_origin",
                "RED" if orig_req == "REQUIRED" else "YELLOW",
                "MISSING_REQUIRED" if orig_req == "REQUIRED" else "OPTIONAL_MISSING",
                None,
                field_specs["country_of_origin"]["reason"],
            )
        elif not coo_iso or coo_iso not in VALID_ISO2_CODES:
            record_cell("country_of_origin", "RED", "INVALID", coo_text or coo_code_stored, f"Invalid/unsupported Country of Origin '{coo_text or coo_code_stored}'.")
        else:
            disp_origin = f"{coo_text} ({coo_iso})" if (coo_text and coo_text.upper() != coo_iso) else coo_iso
            record_cell("country_of_origin", "GREEN", "VALID", disp_origin, f"Valid declared origin: {disp_origin}.")

        os_val = (c.origin_status or "UNKNOWN").strip().upper()
        if os_val in {"UNKNOWN", ""}:
            record_cell(
                "origin_status",
                "RED" if orig_req == "REQUIRED" else "YELLOW",
                "MISSING_REQUIRED" if orig_req == "REQUIRED" else "OPTIONAL_MISSING",
                "UNKNOWN",
                field_specs["origin_status"]["reason"],
            )
        elif os_val not in {"ORIGINATING", "NON_ORIGINATING", "DECLARED", "DECLARED_TEST"}:
            record_cell("origin_status", "RED", "INVALID", os_val, f"Unsupported origin status '{os_val}'.")
        elif os_val == "ORIGINATING" and req_profile["has_applicable_fta"] and coo_iso and coo_iso not in {exp, imp}:
            record_cell(
                "origin_status",
                "RED",
                "INVALID",
                os_val,
                f"Inconsistency: '{coo_iso}' cannot be ORIGINATING under bilateral {exp}<->{imp} FTA.",
            )
        elif os_val in {"DECLARED", "DECLARED_TEST"} and (not coo_iso or coo_iso not in VALID_ISO2_CODES):
            record_cell(
                "origin_status",
                "RED" if orig_req == "REQUIRED" else "YELLOW",
                "MISSING_REQUIRED" if orig_req == "REQUIRED" else "OPTIONAL_MISSING",
                os_val,
                f"Origin status is '{os_val}', but valid Country of Origin is missing.",
            )
        else:
            record_cell(
                "origin_status",
                "GREEN",
                "VALID",
                os_val,
                f"Origin status preserved ({os_val}) for {coo_text or coo_iso}.",
            )

        # 8. hs_code (conditionally required for NON_ORIGINATING/UNKNOWN when rule uses tariff shift!)
        hs_raw_val = (c.hs_code or "").strip()
        shift_needed_for_row = req_profile["needs_shift"] and os_val != "ORIGINATING"
        hs_req_kind = "REQUIRED" if shift_needed_for_row else field_specs["hs_code"]["requirement"]
        parsed_hs = try_normalize_hs_code(hs_raw_val) if hs_raw_val else None

        if hs_raw_val and not parsed_hs:
            record_cell(
                "hs_code",
                "RED",
                "INVALID",
                hs_raw_val,
                f"Invalid HS code '{hs_raw_val}' — expected 4–10 numeric digits.",
                req_override=hs_req_kind,
            )
        elif not hs_raw_val:
            is_r = hs_req_kind == "REQUIRED"
            record_cell(
                "hs_code",
                "RED" if is_r else "YELLOW",
                "MISSING_REQUIRED" if is_r else "OPTIONAL_MISSING",
                None,
                field_specs["hs_code"]["reason"],
                req_override=hs_req_kind,
            )
        elif (c.hs_verification_status or "").upper() == "SUGGESTED_UNVERIFIED" and not c.hs_human_confirmed:
            # Never silently treat unconfirmed heuristic suggestion as legally verified green!
            record_cell(
                "hs_code",
                "RED" if shift_needed_for_row else "YELLOW",
                "MISSING_REQUIRED" if shift_needed_for_row else "OPTIONAL_MISSING",
                parsed_hs.digits,
                f"HS {parsed_hs.digits} is an unverified keyword suggestion — human confirmation required.",
                req_override=hs_req_kind,
            )
        else:
            record_cell("hs_code", "GREEN", "VALID", parsed_hs.digits, f"Valid HS {parsed_hs.digits} ({c.hs_version or 'HS_2022'}).")

        # 9. manufacturing_process & 10. optional metadata (supplier_name, mpn)
        proc_req = field_specs["manufacturing_process"]["requirement"]
        if c.manufacturing_process:
            record_cell("manufacturing_process", "GREEN", "VALID", c.manufacturing_process, "Process step recorded.")
        else:
            record_cell(
                "manufacturing_process",
                "RED" if proc_req == "REQUIRED" else "YELLOW",
                "MISSING_REQUIRED" if proc_req == "REQUIRED" else "OPTIONAL_MISSING",
                None,
                field_specs["manufacturing_process"]["reason"],
            )

        if c.supplier_name or c.supplier_country:
            record_cell("supplier_name", "GREEN", "VALID", c.supplier_name or c.supplier_country, "Supplier recorded.")
        else:
            record_cell("supplier_name", "YELLOW", "OPTIONAL_MISSING", None, "Optional supplier name/country not provided.")

        if c.mpn:
            record_cell("mpn", "GREEN", "VALID", c.mpn, "MPN recorded.")
        else:
            record_cell("mpn", "YELLOW", "OPTIONAL_MISSING", None, "Optional MPN not provided.")

        row_has_red = any(cell["color"] == "RED" for cell in cells.values())
        row_has_yellow = any(cell["color"] == "YELLOW" for cell in cells.values())
        row_status = "RED" if row_has_red else ("YELLOW" if row_has_yellow else "GREEN")

        sig = f"{cname.lower()}|{(c.mpn or '').lower()}|{(c.hs_code or '')}"
        seen_sigs.setdefault(sig, []).append(idx + 1)

        component_results.append(
            {
                "component_id": c.component_id,
                "row_index": idx + 1,
                "component_name": cname,
                "row_status": row_status,
                "extra_attributes": getattr(c, "extra_attributes_json", None) or {},
                "provenance": getattr(c, "enrichment_provenance_json", None) or {},
                "cells": cells,
            }
        )

    duplicate_warnings = [
        {"signature": sig, "rows": rows} for sig, rows in seen_sigs.items() if len(rows) > 1
    ]

    if not comps or invalid_cnt > 0:
        workflow_state = "VALIDATION_FAILED"
    elif missing_req > 0 or len(uncertain_mappings) > 0:
        workflow_state = "NEEDS_USER_INPUT"
    else:
        workflow_state = "READY_FOR_COMPLIANCE"

    total_req_denom = valid_req + missing_req + sum(
        1 for cr in component_results for cell in cr["cells"].values() if cell["status"] == "INVALID" and cell["requirement"] in {"REQUIRED", "CONDITIONAL"}
    )
    completion_pct = round((valid_req / total_req_denom) * 100.0, 1) if total_req_denom > 0 else 100.0

    return {
        "workflow_state": workflow_state,
        "requirement_profile": req_profile,
        "header_hs_code": header_hs_cell,
        "header_valuation": header_val_cell,
        "uncertain_mappings": uncertain_mappings,
        "duplicate_warnings": duplicate_warnings,
        "summary": {
            "total_components": len(comps),
            "valid_required_fields": valid_req,
            "missing_required_fields": missing_req,
            "invalid_fields": invalid_cnt,
            "optional_missing_fields": optional_missing,
            "completion_pct": completion_pct,
        },
        "components": component_results,
    }
