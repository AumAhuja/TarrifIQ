"""Deterministic Regional Value Content (RVC), Net Cost, and MaxNOM calculator."""

from typing import Any, Dict, List, Optional


def calculate_rvc(
    components: List[Dict[str, Any]],
    threshold_pct: Optional[float],
    method: Optional[str] = None,
    fob_value: Optional[float] = None,
    ex_works_price: Optional[float] = None,
    final_product_value: Optional[float] = None,
    customs_value: Optional[float] = None,
    product_currency: str = "INR",
) -> Dict[str, Any]:
    """
    Calculate Regional Value Content (Build-Down, Build-Up, Net Cost) or MaxNOM.
    Never assumes a universal threshold; never guesses unknown component origins or missing costs.
    """
    if threshold_pct is None:
        return {
            "applicable": False,
            "status": "NOT_APPLICABLE",
            "explanation": "Applicable OriginRule does not specify an RVC or MaxNOM threshold.",
        }

    missing: List[str] = []
    currencies = {product_currency.upper()}

    vom = 0.0
    vnm = 0.0
    total_component_cost = 0.0

    for comp in components:
        name = comp.get("component_name", "Unnamed component")
        comp_curr = (comp.get("currency") or product_currency).upper()
        currencies.add(comp_curr)

        origin_status = (comp.get("origin_status") or "UNKNOWN").upper()
        cost = comp.get("component_cost")
        if cost is None:
            missing.append(f"Cost missing for component '{name}'")
            continue

        cost_val = float(cost)
        total_component_cost += cost_val

        if origin_status == "UNKNOWN" or not comp.get("country_of_origin"):
            missing.append(
                f"Origin status or country_of_origin missing/unknown for component '{name}'"
            )
            continue

        if origin_status == "ORIGINATING":
            vom += cost_val
        elif origin_status == "NON_ORIGINATING":
            vnm += cost_val
        else:
            missing.append(f"Unrecognized origin_status '{origin_status}' for component '{name}'")

    if len(currencies) > 1:
        missing.append(
            f"Mixed currencies detected across BOM ({', '.join(sorted(currencies))}); currency normalization required before RVC calculation."
        )

    effective_method = (method or "BUILD_DOWN").upper()
    if effective_method in {"EX_WORKS", "EXW", "MAX_NOM"}:
        denominator = ex_works_price or fob_value or final_product_value or customs_value
        denom_label = (
            "Ex-Works Price"
            if ex_works_price or denominator is None
            else ("FOB Value" if fob_value else ("Final Product Value" if final_product_value else "Customs Value"))
        )
    elif effective_method == "NET_COST":
        denominator = total_component_cost if total_component_cost > 0 else (ex_works_price or final_product_value)
        denom_label = "Net Production Cost"
    else:
        denominator = fob_value or ex_works_price or final_product_value or customs_value
        denom_label = (
            "FOB Value"
            if fob_value or denominator is None
            else ("Ex-Works Price" if ex_works_price else ("Final Product Value" if final_product_value else "Customs Value"))
        )

    if denominator is None or denominator <= 0:
        missing.append(f"{denom_label} (final product valuation) is required for RVC calculation.")

    if missing:
        return {
            "applicable": True,
            "status": "INSUFFICIENT_DATA",
            "method": effective_method,
            "threshold_pct": threshold_pct,
            "calculated_pct": None,
            "vom": round(vom, 2),
            "vnm": round(vnm, 2),
            "denominator": denominator,
            "denominator_label": denom_label,
            "currency": product_currency.upper(),
            "missing_information": missing,
            "explanation": "Cannot compute definitive RVC/MaxNOM due to missing cost, origin, or valuation inputs.",
        }

    if effective_method == "BUILD_UP":
        calculated_pct = round((vom / denominator) * 100.0, 2)
        passed = calculated_pct >= threshold_pct
        formula = f"(VOM / {denom_label}) * 100 = ({vom:,.2f} / {denominator:,.2f}) * 100 = {calculated_pct}%"
        comparison = f"{calculated_pct}% {'>=' if passed else '<'} {threshold_pct}% minimum RVC"
    elif effective_method == "MAX_NOM":
        calculated_pct = round((vnm / denominator) * 100.0, 2)
        passed = calculated_pct <= threshold_pct
        formula = f"(VNM / {denom_label}) * 100 = ({vnm:,.2f} / {denominator:,.2f}) * 100 = {calculated_pct}%"
        comparison = f"{calculated_pct}% {'<=' if passed else '>'} {threshold_pct}% maximum non-originating content"
    elif effective_method == "NET_COST":
        calculated_pct = round(((denominator - vnm) / denominator) * 100.0, 2)
        passed = calculated_pct >= threshold_pct
        formula = f"(({denom_label} - VNM) / {denom_label}) * 100 = (({denominator:,.2f} - {vnm:,.2f}) / {denominator:,.2f}) * 100 = {calculated_pct}%"
        comparison = f"{calculated_pct}% {'>=' if passed else '<'} {threshold_pct}% minimum Net Cost RVC"
    else:  # BUILD_DOWN
        calculated_pct = round(((denominator - vnm) / denominator) * 100.0, 2)
        passed = calculated_pct >= threshold_pct
        formula = f"(({denom_label} - VNM) / {denom_label}) * 100 = (({denominator:,.2f} - {vnm:,.2f}) / {denominator:,.2f}) * 100 = {calculated_pct}%"
        comparison = f"{calculated_pct}% {'>=' if passed else '<'} {threshold_pct}% minimum RVC"

    return {
        "applicable": True,
        "status": "PASS" if passed else "FAIL",
        "method": effective_method,
        "threshold_pct": threshold_pct,
        "calculated_pct": calculated_pct,
        "vom": round(vom, 2),
        "vnm": round(vnm, 2),
        "denominator": round(denominator, 2),
        "denominator_label": denom_label,
        "currency": product_currency.upper(),
        "formula": formula,
        "comparison": comparison,
        "missing_information": [],
        "explanation": f"RVC check {'passed' if passed else 'failed'}: {comparison}.",
    }
