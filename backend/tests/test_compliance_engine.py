"""Unit tests for deterministic RVC, Net Cost, Tariff Shift, Origin Rule Engine, and missing BOM handling."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.compliance.origin_rule_engine import evaluate_origin_rule
from app.compliance.rvc_calculator import calculate_rvc
from app.compliance.tariff_shift_checker import check_tariff_shift


SAMPLE_EV_COMPONENTS = [
    {
        "component_name": "Battery cells",
        "hs_code": "850760",
        "supplier_country": "CN",
        "country_of_origin": "CN",
        "component_cost": 40000,
        "currency": "INR",
        "origin_status": "NON_ORIGINATING",
    },
    {
        "component_name": "Circuit board",
        "hs_code": "853400",
        "supplier_country": "JP",
        "country_of_origin": "JP",
        "component_cost": 10000,
        "currency": "INR",
        "origin_status": "NON_ORIGINATING",
    },
    {
        "component_name": "Casing",
        "hs_code": "761699",
        "supplier_country": "IN",
        "country_of_origin": "IN",
        "component_cost": 15000,
        "currency": "INR",
        "origin_status": "ORIGINATING",
    },
    {
        "component_name": "Assembly and processing",
        "hs_code": "850760",
        "supplier_country": "IN",
        "country_of_origin": "IN",
        "component_cost": 20000,
        "currency": "INR",
        "origin_status": "ORIGINATING",
    },
]


def test_rvc_build_down_build_up_max_nom_and_net_cost():
    res_bd = calculate_rvc(SAMPLE_EV_COMPONENTS, threshold_pct=40.0, method="BUILD_DOWN", ex_works_price=85000, product_currency="INR")
    assert res_bd["status"] == "PASS"
    assert res_bd["calculated_pct"] == 41.18

    res_bu = calculate_rvc(SAMPLE_EV_COMPONENTS, threshold_pct=45.0, method="BUILD_UP", ex_works_price=85000, product_currency="INR")
    assert res_bu["status"] == "FAIL"
    assert res_bu["calculated_pct"] == 41.18

    res_mn = calculate_rvc(SAMPLE_EV_COMPONENTS, threshold_pct=55.0, method="MAX_NOM", fob_value=85000, product_currency="INR")
    assert res_mn["status"] == "FAIL"  # 50000/85000 = 58.82% > 55%

    res_nc = calculate_rvc(SAMPLE_EV_COMPONENTS, threshold_pct=40.0, method="NET_COST", product_currency="INR")
    assert res_nc["status"] == "PASS"
    assert res_nc["calculated_pct"] == 41.18


def test_rvc_missing_origin_or_cost_returns_insufficient_data():
    comps = [
        *SAMPLE_EV_COMPONENTS[:3],
        {"component_name": "Thermal paste", "hs_code": "391000", "component_cost": None, "currency": "INR", "origin_status": "UNKNOWN"},
    ]
    res = calculate_rvc(comps, threshold_pct=40.0, ex_works_price=87000, product_currency="INR")
    assert res["status"] == "INSUFFICIENT_DATA"
    assert len(res["missing_information"]) >= 1


def test_tariff_shift_checker_cth_and_de_minimis():
    shift_fail = check_tariff_shift("850760", SAMPLE_EV_COMPONENTS, "CTH")
    assert shift_fail["status"] == "FAIL"
    assert shift_fail["failing_components"][0]["component_name"] == "Battery cells"

    small_non_shift = [
        {"component_name": "Minor terminal", "hs_code": "850790", "component_cost": 5000, "origin_status": "NON_ORIGINATING"},
        {"component_name": "Housing", "hs_code": "761699", "component_cost": 95000, "origin_status": "ORIGINATING"},
    ]
    shift_dm = check_tariff_shift("850760", small_non_shift, "CTH", de_minimis_pct=12.5, final_product_value=100000)
    assert shift_dm["status"] == "PASS"
    assert shift_dm["de_minimis_applied"] is True


def test_origin_rule_engine_outcomes():
    verified_rule = {
        "rule_id": "UK_INDIA_CETA_8507",
        "rule_type": "ALTERNATIVE",
        "rule_logic": "OR",
        "rvc_threshold": 40.0,
        "rvc_method": "BUILD_DOWN",
        "tariff_shift_level": "CTH",
        "verification_status": "HUMAN_VERIFIED",
    }
    bom = {"hs_code": "850760", "ex_works_price": 85000, "currency": "INR", "components": SAMPLE_EV_COMPONENTS}
    assert evaluate_origin_rule(verified_rule, bom)["outcome"] == "ELIGIBLE"

    # Unverified extracted rule -> REQUIRES_HUMAN_REVIEW
    extracted_rule = {**verified_rule, "verification_status": "EXTRACTED_REQUIRES_REVIEW"}
    assert evaluate_origin_rule(extracted_rule, bom)["outcome"] == "REQUIRES_HUMAN_REVIEW"

    # Unparsed rule -> REQUIRES_HUMAN_REVIEW
    unparsed_rule = {"rule_id": "UNPARSED_1", "rule_type": "UNPARSED", "verification_status": "CANNOT_PARSE_MANUAL_REVIEW"}
    assert evaluate_origin_rule(unparsed_rule, bom)["outcome"] == "REQUIRES_HUMAN_REVIEW"
