"""Deterministic Rules of Origin evaluator emitting canonical compliance outcomes."""

from typing import Any, Dict, List, Optional
from app.compliance.rvc_calculator import calculate_rvc
from app.compliance.tariff_shift_checker import check_tariff_shift


def evaluate_origin_rule(
    rule: Dict[str, Any],
    bom: Dict[str, Any],
    de_minimis_pct: Optional[float] = None,
    rvc_method_override: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Evaluate an OriginRule against a BOM and return one of:
    ELIGIBLE | NOT_ELIGIBLE | INSUFFICIENT_DATA | REQUIRES_HUMAN_REVIEW
    """
    verification_status = (rule.get("verification_status") or "").upper()
    rule_type = (rule.get("rule_type") or "UNPARSED").upper()
    rule_logic = (rule.get("rule_logic") or "SINGLE").upper()

    if verification_status == "CANNOT_PARSE_MANUAL_REVIEW" or rule_type == "UNPARSED":
        return {
            "outcome": "REQUIRES_HUMAN_REVIEW",
            "rvc_result": None,
            "tariff_shift_result": None,
            "process_check_result": None,
            "missing_information": ["Product-specific origin rule could not be parsed automatically and requires legal review."],
            "explanation": (
                f"Origin rule {rule.get('rule_id')} is marked '{verification_status}'. "
                "TradeLens will not auto-approve or invent criteria."
            ),
        }

    components = bom.get("components", [])
    if not components:
        return {
            "outcome": "INSUFFICIENT_DATA",
            "rvc_result": None,
            "tariff_shift_result": None,
            "process_check_result": None,
            "missing_information": ["Bill of Materials contains no components."],
            "explanation": "Cannot evaluate Rules of Origin without component-level BOM data.",
        }

    missing_info: List[str] = []

    if rule_type == "WO":
        unknowns = [c["component_name"] for c in components if (c.get("origin_status") or "UNKNOWN").upper() == "UNKNOWN"]
        if unknowns:
            return {
                "outcome": "INSUFFICIENT_DATA",
                "rvc_result": None,
                "tariff_shift_result": None,
                "process_check_result": {"applicable": True, "status": "INSUFFICIENT_DATA", "detail": f"Unknown origin on: {', '.join(unknowns)}"},
                "missing_information": [f"Origin status required for wholly-obtained verification: {', '.join(unknowns)}"],
                "explanation": "Wholly Obtained (WO) rule requires verified origin for all materials.",
            }
        non_orig = [c["component_name"] for c in components if (c.get("origin_status") or "").upper() != "ORIGINATING"]
        if non_orig:
            return {
                "outcome": "NOT_ELIGIBLE",
                "rvc_result": None,
                "tariff_shift_result": None,
                "process_check_result": {"applicable": True, "status": "FAIL", "non_originating": non_orig},
                "missing_information": [],
                "explanation": f"Product fails Wholly Obtained (WO) rule due to non-originating materials: {', '.join(non_orig)}.",
            }
        if verification_status != "HUMAN_VERIFIED":
            return {
                "outcome": "REQUIRES_HUMAN_REVIEW",
                "rvc_result": None,
                "tariff_shift_result": None,
                "process_check_result": {"applicable": True, "status": "PASS"},
                "missing_information": [],
                "explanation": "All components are originating, but the extracted legal rule awaits human verification.",
            }
        return {
            "outcome": "ELIGIBLE",
            "rvc_result": None,
            "tariff_shift_result": None,
            "process_check_result": {"applicable": True, "status": "PASS", "detail": "All materials verified originating."},
            "missing_information": [],
            "explanation": "All components are originating; satisfies Wholly Obtained (WO) rule.",
        }

    shift_result = check_tariff_shift(
        final_hs_code=bom["hs_code"],
        components=components,
        shift_level=rule.get("tariff_shift_level"),
        de_minimis_pct=de_minimis_pct,
        final_product_value=bom.get("ex_works_price") or bom.get("fob_value") or bom.get("final_product_value"),
    )
    if shift_result.get("missing_information"):
        missing_info.extend(shift_result["missing_information"])

    rvc_result = calculate_rvc(
        components=components,
        threshold_pct=rule.get("rvc_threshold"),
        method=rvc_method_override or rule.get("rvc_method"),
        fob_value=bom.get("fob_value"),
        ex_works_price=bom.get("ex_works_price"),
        final_product_value=bom.get("final_product_value"),
        customs_value=bom.get("customs_value"),
        product_currency=bom.get("currency", "INR"),
    )
    if rvc_result.get("missing_information"):
        missing_info.extend(rvc_result["missing_information"])

    spec_proc = rule.get("specific_manufacturing_process")
    process_result = None
    if spec_proc:
        recorded_processes = [c.get("manufacturing_process") for c in components if c.get("manufacturing_process")]
        if not recorded_processes:
            missing_info.append(f"Manufacturing process evidence missing for required process: {spec_proc}")
            process_result = {
                "applicable": True,
                "status": "INSUFFICIENT_DATA",
                "required_process": spec_proc,
                "observed_processes": [],
                "explanation": "No component manufacturing process descriptions supplied.",
            }
        else:
            process_result = {
                "applicable": True,
                "status": "REQUIRES_REVIEW" if verification_status != "HUMAN_VERIFIED" else "OBSERVED",
                "required_process": spec_proc,
                "observed_processes": recorded_processes,
                "explanation": "Manufacturing processes recorded; verify technical equivalence with legal process rule.",
            }

    active_statuses = []
    if shift_result.get("applicable"):
        active_statuses.append(("tariff_shift", shift_result["status"]))
    if rvc_result.get("applicable"):
        active_statuses.append(("rvc", rvc_result["status"]))
    if process_result and process_result.get("applicable"):
        active_statuses.append(("process", process_result["status"]))

    if not active_statuses:
        return {
            "outcome": "REQUIRES_HUMAN_REVIEW",
            "rvc_result": rvc_result,
            "tariff_shift_result": shift_result,
            "process_check_result": process_result,
            "missing_information": ["No machine-evaluable criteria present in OriginRule."],
            "explanation": "OriginRule lacks deterministic criteria; human compliance review required.",
        }

    needs_rule_review = verification_status in {"EXTRACTED_REQUIRES_REVIEW", "UNVERIFIED"}

    if rule_logic == "OR":
        if any(st == "PASS" for _, st in active_statuses):
            passed_names = [name for name, st in active_statuses if st == "PASS"]
            if needs_rule_review:
                outcome = "REQUIRES_HUMAN_REVIEW"
                explanation = (
                    f"BOM satisfied alternative criteria ({', '.join(passed_names)}), "
                    "but the underlying rule/concession status is marked for human legal review."
                )
            else:
                outcome = "ELIGIBLE"
                explanation = f"Product qualifies under alternative rule ({rule_type}): satisfied {', '.join(passed_names)}."
        elif any(st == "INSUFFICIENT_DATA" for _, st in active_statuses):
            outcome = "INSUFFICIENT_DATA"
            explanation = "Alternative criteria did not pass and required BOM cost, origin, or HS data is missing."
        elif all(st == "FAIL" for _, st in active_statuses):
            outcome = "NOT_ELIGIBLE"
            explanation = f"Product failed all alternative origin criteria ({rule_type})."
        else:
            outcome = "REQUIRES_HUMAN_REVIEW"
            explanation = "Specific process or rule status requires human compliance review."
    else:
        if any(st == "INSUFFICIENT_DATA" for _, st in active_statuses):
            outcome = "INSUFFICIENT_DATA"
            explanation = "Missing required BOM cost, origin, HS code, or valuation data prevents definitive determination."
        elif any(st == "FAIL" for _, st in active_statuses):
            outcome = "NOT_ELIGIBLE"
            failed_parts = [name for name, st in active_statuses if st == "FAIL"]
            explanation = f"Product fails mandatory origin requirement(s): {', '.join(failed_parts)}."
        elif any(st == "REQUIRES_REVIEW" for _, st in active_statuses):
            outcome = "REQUIRES_HUMAN_REVIEW"
            explanation = "Quantitative criteria passed, but specific manufacturing process requires human legal review."
        elif all(st in {"PASS", "OBSERVED"} for _, st in active_statuses):
            if needs_rule_review:
                outcome = "REQUIRES_HUMAN_REVIEW"
                explanation = (
                    "BOM satisfies quantitative rule criteria, but the extracted legal rule/concession schedule "
                    "still requires human verification."
                )
            else:
                outcome = "ELIGIBLE"
                explanation = "All applicable product-specific Rules of Origin criteria are satisfied."
        else:
            outcome = "REQUIRES_HUMAN_REVIEW"
            explanation = "Compliance determination requires human review."

    return {
        "outcome": outcome,
        "rvc_result": rvc_result,
        "tariff_shift_result": shift_result,
        "process_check_result": process_result,
        "missing_information": list(dict.fromkeys(missing_info)),
        "explanation": explanation,
    }
