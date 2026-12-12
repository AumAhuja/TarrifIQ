"""Unified tariff record normalization and canonical content hashing."""

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.normalization.country_mapper import normalize_country_code
from app.normalization.hs_normalizer import normalize_hs_code


VALID_DUTY_TYPES = {
    "MFN_DUTY",
    "PREFERENTIAL_DUTY",
    "ANTI_DUMPING_DUTY",
    "COUNTERVAILING_DUTY",
    "SAFEGUARD_DUTY",
    "OTHER_CHARGE",
}


def parse_rate_string(rate_input: Any) -> Tuple[Optional[float], Optional[str], Optional[str]]:
    """
    Parse a tariff rate representation into (numeric_ad_valorem_pct, rate_text, unit_if_specific).
    Unknown / missing / N/A values MUST return (None, None, None) — never 0.0!
    """
    if rate_input is None:
        return None, None, None

    if isinstance(rate_input, (int, float)):
        val = float(rate_input)
        return val, f"{val:g}%", "%"

    text = str(rate_input).strip()
    if not text or text.lower() in {"null", "none", "n/a", "na", "unknown", "-", "--"}:
        return None, None, None

    lower = text.lower()
    if lower in {"free", "duty free", "duty-free", "exempt", "nil", "0", "0%", "0.0%"}:
        return 0.0, text, "%"

    # Pure percentage like "1.3%", "7.5 %", "15"
    pct_match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*%?", text)
    if pct_match:
        val = float(pct_match.group(1))
        return val, f"{val:g}%", "%"

    # Compound or specific duty e.g. "10% + $0.50/kg" or "$2.50/kg" or "5.5 cents/kg"
    lead_pct = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*%", text)
    unit_match = re.search(r"(/[a-zA-Z0-9\s]+|per\s+[a-zA-Z0-9]+|cents/[a-zA-Z]+|\$[0-9.]+/[a-zA-Z]+)", text, re.I)
    unit_str = unit_match.group(0).strip() if unit_match else "specific/compound"
    if lead_pct:
        return float(lead_pct.group(1)), text, unit_str

    return None, text, unit_str


def compute_tariff_content_hash(canonical_dict: Dict[str, Any]) -> str:
    """Compute SHA-256 hash over semantic tariff fields for duplicate & change detection."""
    hash_payload = {
        "importing_country": canonical_dict.get("importing_country"),
        "jurisdiction": canonical_dict.get("jurisdiction"),
        "exporting_country": canonical_dict.get("exporting_country"),
        "country_of_origin": canonical_dict.get("country_of_origin"),
        "hs_code": canonical_dict.get("hs_code"),
        "duty_type": canonical_dict.get("duty_type"),
        "duty_scope": canonical_dict.get("duty_scope"),
        "mfn_rate": canonical_dict.get("mfn_rate"),
        "mfn_rate_text": canonical_dict.get("mfn_rate_text"),
        "preferential_rate": canonical_dict.get("preferential_rate"),
        "preferential_rate_text": canonical_dict.get("preferential_rate_text"),
        "additional_duties_or_measures": canonical_dict.get("additional_duties_or_measures") or [],
        "agreement_id": canonical_dict.get("agreement_id"),
        "effective_from": canonical_dict.get("effective_from"),
        "effective_to": canonical_dict.get("effective_to"),
        "source_version": canonical_dict.get("source_version"),
    }
    encoded = json.dumps(hash_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def normalize_tariff_record(raw: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convert a raw collector dictionary into the unified TradeLens TariffRecord payload.
    Enforces null-instead-of-zero semantics and required provenance fields.
    """
    imp = normalize_country_code(raw.get("importing_country"))
    if not imp:
        raise ValueError("importing_country is required")

    exp = normalize_country_code(raw.get("exporting_country"))
    origin = normalize_country_code(raw.get("country_of_origin")) or exp

    hs_norm = normalize_hs_code(str(raw["hs_code"]))

    duty_type = str(raw.get("duty_type") or "MFN_DUTY").upper()
    if duty_type not in VALID_DUTY_TYPES:
        duty_type = "OTHER_CHARGE"

    mfn_num, mfn_text, mfn_unit = parse_rate_string(raw.get("mfn_rate_raw", raw.get("mfn_rate")))
    if raw.get("mfn_rate_text"):
        mfn_text = str(raw["mfn_rate_text"])

    pref_num, pref_text, pref_unit = parse_rate_string(raw.get("preferential_rate_raw", raw.get("preferential_rate")))
    if raw.get("preferential_rate_text"):
        pref_text = str(raw["preferential_rate_text"])

    other_pref_num, other_pref_text, _ = parse_rate_string(raw.get("other_preferential_rate"))
    if raw.get("other_preferential_text"):
        other_pref_text = str(raw["other_preferential_text"])

    vat_num, vat_text, _ = parse_rate_string(raw.get("vat_or_gst_rate_raw", raw.get("vat_or_gst_rate")))
    if raw.get("vat_or_gst_text"):
        vat_text = str(raw["vat_or_gst_text"])

    unit = raw.get("currency_or_unit_if_applicable") or mfn_unit or pref_unit

    measures: List[Dict[str, Any]] = list(raw.get("additional_duties_or_measures") or [])

    retrieved_at = raw.get("retrieved_at")
    if retrieved_at is None:
        retrieved_at = datetime.now(timezone.utc)
    elif isinstance(retrieved_at, str):
        retrieved_at = datetime.fromisoformat(retrieved_at.replace("Z", "+00:00"))

    raw_verif = str(raw.get("verification_status") or "UNVERIFIED").upper()
    if raw_verif == "VERIFIED_LIVE":
        raw_verif = "LIVE_RETRIEVED"
    elif raw_verif == "CACHED_OFFICIAL":
        raw_verif = "CACHED"
    elif raw_verif == "UNVERIFIED_EXTRACTION":
        raw_verif = "UNVERIFIED"

    canonical = {
        "record_id": raw.get("record_id") or str(uuid.uuid4()),
        "importing_country": imp,
        "jurisdiction": raw.get("jurisdiction") or ("XI" if str(raw.get("importing_country", "")).strip().upper() == "XI" else imp),
        "exporting_country": exp,
        "country_of_origin": origin,
        "hs_code": hs_norm.digits,
        "hs_nomenclature_version": raw.get("hs_nomenclature_version") or "HS 2022",
        "product_description": (raw.get("product_description") or "").strip() or f"HS {hs_norm.formatted}",
        "raw_product_description": raw.get("raw_product_description"),
        "duty_type": duty_type,
        "duty_scope": str(raw.get("duty_scope") or "IMPORT").upper(),
        "tariff_basis": str(raw.get("tariff_basis") or "APPLIED").upper(),
        "mfn_rate": mfn_num,
        "mfn_rate_text": mfn_text,
        "preferential_rate": pref_num,
        "preferential_rate_text": pref_text,
        "other_preferential_rate": other_pref_num,
        "other_preferential_text": other_pref_text,
        "vat_or_gst_rate": vat_num,
        "vat_or_gst_text": vat_text,
        "currency_or_unit_if_applicable": unit,
        "additional_duties_or_measures": measures,
        "agreement_id": raw.get("agreement_id"),
        "trade_program": raw.get("trade_program"),
        "exemption_code": raw.get("exemption_code"),
        "additional_code": raw.get("additional_code"),
        "published_at": raw.get("published_at"),
        "effective_from": raw.get("effective_from"),
        "effective_to": raw.get("effective_to"),
        "retrieved_at": retrieved_at,
        "source_id": raw.get("source_id"),
        "source_organization": raw.get("source_organization"),
        "source_name": raw["source_name"],
        "source_url": raw["source_url"],
        "source_document": raw.get("source_document"),
        "source_version": raw.get("source_version"),
        "retrieval_method": raw.get("retrieval_method") or "official_api",
        "verification_status": raw_verif,
        "data_quality_tag": raw.get("data_quality_tag") or "VERIFIED_REAL_DATA",
        "notes": raw.get("notes"),
    }
    canonical["content_hash"] = compute_tariff_content_hash(canonical)
    return canonical
