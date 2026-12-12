"""Deterministic Change in Tariff Classification (CC / CTH / CTSH) checker."""

from typing import Any, Dict, List, Optional
from app.normalization.hs_normalizer import hs_codes_share_level, try_normalize_hs_code


def check_tariff_shift(
    final_hs_code: str,
    components: List[Dict[str, Any]],
    shift_level: Optional[str],
    de_minimis_pct: Optional[float] = None,
    final_product_value: Optional[float] = None,
) -> Dict[str, Any]:
    if not shift_level:
        return {
            "applicable": False,
            "status": "NOT_APPLICABLE",
            "explanation": "Applicable OriginRule does not specify a tariff classification shift.",
        }

    level = shift_level.upper()
    final_norm = try_normalize_hs_code(final_hs_code)
    if not final_norm:
        return {
            "applicable": True,
            "status": "INSUFFICIENT_DATA",
            "level": level,
            "missing_information": [f"Final product HS code '{final_hs_code}' is invalid or incomplete."],
            "component_checks": [],
            "explanation": "Cannot evaluate tariff shift without a valid final product HS code.",
        }

    missing: List[str] = []
    failing_components: List[Dict[str, Any]] = []
    component_checks: List[Dict[str, Any]] = []
    non_shifting_value = 0.0

    for comp in components:
        name = comp.get("component_name", "Unnamed component")
        origin_status = (comp.get("origin_status") or "UNKNOWN").upper()
        comp_hs = comp.get("hs_code")

        if origin_status == "ORIGINATING":
            component_checks.append(
                {
                    "component_name": name,
                    "hs_code": comp_hs,
                    "origin_status": origin_status,
                    "shift_satisfied": True,
                    "reason": "Originating material; tariff shift not required.",
                }
            )
            continue

        if origin_status == "UNKNOWN":
            missing.append(f"Origin status unknown for component '{name}'; cannot verify if tariff shift is required.")
            component_checks.append(
                {
                    "component_name": name,
                    "hs_code": comp_hs,
                    "origin_status": origin_status,
                    "shift_satisfied": None,
                    "reason": "Origin status is UNKNOWN.",
                }
            )
            continue

        same_level = hs_codes_share_level(final_hs_code, comp_hs, level)
        if same_level is None:
            missing.append(
                f"HS code missing or too short for non-originating component '{name}' (required for {level} check)."
            )
            component_checks.append(
                {
                    "component_name": name,
                    "hs_code": comp_hs,
                    "origin_status": origin_status,
                    "shift_satisfied": None,
                    "reason": f"Missing or insufficient HS code digits for {level} comparison.",
                }
            )
            continue

        shifted = not same_level
        if not shifted:
            raw_total = comp.get("component_cost")
            unit_p = comp.get("unit_price")
            qty = float(comp.get("quantity") or 1.0)
            basis = (comp.get("cost_basis") or "UNKNOWN").upper()
            if basis == "UNIT_X_QTY" and unit_p is not None:
                resolved_cost: Optional[float] = round(float(unit_p) * qty, 4)
            elif raw_total is not None:
                resolved_cost = float(raw_total)
            elif unit_p is not None:
                resolved_cost = round(float(unit_p) * qty, 4)
            else:
                resolved_cost = None

            if de_minimis_pct is not None and resolved_cost is None:
                missing.append(
                    f"Cost missing for non-shifting component '{name}' required to evaluate {de_minimis_pct}% de minimis tolerance."
                )
            cost = resolved_cost or 0.0
            non_shifting_value += cost
            detail = (
                f"Non-originating '{name}' (HS {comp_hs}) shares {level} classification with final product "
                f"(HS {final_hs_code}); tariff shift {level} NOT satisfied."
            )
            failing_components.append({"component_name": name, "hs_code": comp_hs, "cost": resolved_cost, "detail": detail})
            component_checks.append(
                {
                    "component_name": name,
                    "hs_code": comp_hs,
                    "origin_status": origin_status,
                    "shift_satisfied": False,
                    "reason": detail,
                }
            )
        else:
            component_checks.append(
                {
                    "component_name": name,
                    "hs_code": comp_hs,
                    "origin_status": origin_status,
                    "shift_satisfied": True,
                    "reason": f"Non-originating material (HS {comp_hs}) underwent required {level} shift to HS {final_hs_code}.",
                }
            )

    if missing:
        return {
            "applicable": True,
            "status": "INSUFFICIENT_DATA",
            "level": level,
            "missing_information": missing,
            "failing_components": failing_components,
            "component_checks": component_checks,
            "explanation": "Tariff shift evaluation incomplete due to missing component HS codes or origin status.",
        }

    if failing_components:
        if de_minimis_pct is not None and final_product_value and final_product_value > 0:
            non_shift_pct = round((non_shifting_value / final_product_value) * 100.0, 2)
            if non_shift_pct <= de_minimis_pct:
                return {
                    "applicable": True,
                    "status": "PASS",
                    "level": level,
                    "de_minimis_applied": True,
                    "non_shifting_pct": non_shift_pct,
                    "de_minimis_limit_pct": de_minimis_pct,
                    "failing_components": failing_components,
                    "component_checks": component_checks,
                    "missing_information": [],
                    "explanation": (
                        f"Non-shifting materials represent {non_shift_pct}% of product value, "
                        f"within the {de_minimis_pct}% de minimis tolerance."
                    ),
                }

        return {
            "applicable": True,
            "status": "FAIL",
            "level": level,
            "de_minimis_applied": False,
            "failing_components": failing_components,
            "component_checks": component_checks,
            "missing_information": [],
            "explanation": "; ".join(fc["detail"] for fc in failing_components),
        }

    return {
        "applicable": True,
        "status": "PASS",
        "level": level,
        "failing_components": [],
        "component_checks": component_checks,
        "missing_information": [],
        "explanation": f"All non-originating materials satisfy the {level} tariff classification shift.",
    }
