"""Mocked integration tests for external government collectors, CETA PSR parser, and FastAPI endpoints."""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.collectors.india_icegate import IndiaIcegateCollector
from app.collectors.uk_hmrc import UKHMRCCollector
from app.collectors.us_usitc import USITCCollector
from app.database.models import Agreement, OriginRule
from app.database.session import Base, get_db
from app.documents.clause_extractor import parse_psr_rule_expression
from app.main import app


def test_uk_hmrc_collector_mocked():
    search_json = {
        "data": {"attributes": {"entry": {"endpoint": "subheadings", "id": "8507600000-80"}}}
    }
    subheading_json = {
        "included": [
            {"type": "commodity", "attributes": {"declarable": True, "goods_nomenclature_item_id": "8507600018"}}
        ]
    }
    commodity_json = {
        "data": {"id": "8507600018", "attributes": {"description": "Lithium-ion accumulator pack"}},
        "included": [
            {"type": "measure_type", "id": "103", "attributes": {"id": "103", "description": "Third country duty"}},
            {"type": "measure_type", "id": "142", "attributes": {"id": "142", "description": "Tariff preference"}},
            {"type": "geographical_area", "id": "1011", "attributes": {"id": "1011", "description": "ERGA OMNES"}},
            {"type": "geographical_area", "id": "IN", "attributes": {"id": "IN", "description": "India"}},
            {"type": "duty_expression", "id": "d1", "attributes": {"base": "2.00 %"}},
            {"type": "duty_expression", "id": "d2", "attributes": {"base": "0.00 %"}},
            {
                "type": "measure",
                "id": "m1",
                "attributes": {"effective_start_date": "2021-01-01T00:00:00.000Z"},
                "relationships": {
                    "measure_type": {"data": {"id": "103"}},
                    "geographical_area": {"data": {"id": "1011"}},
                    "duty_expression": {"data": {"id": "d1"}},
                },
            },
            {
                "type": "measure",
                "id": "m2",
                "attributes": {"effective_start_date": "2026-07-15T00:00:00.000Z"},
                "relationships": {
                    "measure_type": {"data": {"id": "142"}},
                    "geographical_area": {"data": {"id": "IN"}},
                    "duty_expression": {"data": {"id": "d2"}},
                },
            },
        ],
    }

    def fake_get(url, **_kwargs):
        resp = MagicMock()
        resp.status_code = 200
        resp.content = b"{}"
        if "/search" in url:
            resp.json.return_value = search_json
        elif "/subheadings/" in url:
            resp.json.return_value = subheading_json
        else:
            resp.json.return_value = commodity_json
        return resp

    with patch("app.collectors.uk_hmrc.requests.get", side_effect=fake_get):
        res = UKHMRCCollector().collect_tariff("850760", exporting_country="IN")
        assert res.success is True
        assert len(res.records) == 2
        mfn = next(r for r in res.records if r["duty_type"] == "MFN_DUTY")
        pref = next(r for r in res.records if r["duty_type"] == "PREFERENTIAL_DUTY")
        assert mfn["mfn_rate_raw"] == "2.00 %"
        assert pref["preferential_rate_raw"] == "0.00 %"
        assert pref["effective_from"] == "2026-07-15"


def test_usitc_collector_mocked():
    mock_rows = [
        {
            "htsno": "8507.60.00",
            "description": "Lithium-ion batteries",
            "general": "3.4%",
            "special": "Free (A,AU,CA,KR,SG)",
            "additionalDuties": None,
            "units": ["No."],
        }
    ]
    resp = MagicMock()
    resp.status_code = 200
    resp.content = b"[]"
    resp.json.return_value = mock_rows

    with patch("app.collectors.us_usitc.requests.get", return_value=resp):
        res = USITCCollector().collect_tariff("850760", exporting_country="IN")
        assert res.success is True
        assert res.records[0]["mfn_rate_raw"] == "3.4%"
        assert res.records[0]["preferential_rate_raw"] is None  # India not in special list


def test_icegate_duty_page_parser():
    sample_text = """
    DESCRIPTION FOR CTH: ELECTRIC ACCUMULATORS; Lithium-ion;
    Basic Customs Duty(BCD)\t20
    Customs AIDC\t20
    Social Welfare Surcharge(SWC)\t10
    GST Duty
    009/2025-1
    18
    Compensation Cess(CC)\t0
    Total Duty\t49.152
    """
    parsed = IndiaIcegateCollector()._parse_duty_page(sample_text)
    assert parsed["bcd_rate"] == "20%"
    assert parsed["aidc_rate"] == "20%"
    assert parsed["swc_rate"] == "10%"
    assert parsed["igst_rate"] == "18%"
    assert parsed["total_duty"] == "49.152%"


def test_ceta_psr_expression_parser():
    p1 = parse_psr_rule_expression("CTH or QVC 40%")
    assert p1["rule_type"] == "ALTERNATIVE"
    assert p1["rule_logic"] == "OR"
    assert p1["tariff_shift_level"] == "CTH"
    assert p1["rvc_threshold"] == 40.0

    p2 = parse_psr_rule_expression("Wholly obtained")
    assert p2["rule_type"] == "WO"


def test_fastapi_compliance_no_fta_route():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    # Seed only UK-India CETA, NOT China-US
    db = TestingSession()
    db.add(
        Agreement(
            agreement_id="UK_INDIA_CETA",
            name="UK-India CETA",
            short_name="UK-India CETA",
            parties=["GB", "IN"],
            status="IN_FORCE",
            entry_into_force_date="2026-07-15",
            source_url="https://www.gov.uk/",
        )
    )
    db.add(
        OriginRule(
            rule_id="R1",
            agreement_id="UK_INDIA_CETA",
            hs_code_prefix="8507",
            hs_scope_description="Electric accumulators",
            rule_type="ALTERNATIVE",
            rule_logic="OR",
            rvc_threshold=40.0,
            rvc_method="BUILD_DOWN",
            tariff_shift_level="CTH",
            legal_text="CTH or QVC 40%",
            source_document="annex3a.pdf",
            verification_status="HUMAN_VERIFIED",
        )
    )
    db.commit()
    db.close()

    with TestClient(app) as client:
        # Missing FTA between CN and US must return NO_APPLICABLE_FTA (never NOT_ELIGIBLE or invented FTA)
        r = client.post(
            "/api/compliance/analyze",
            json={
                "importing_country": "US",
                "exporting_country": "CN",
                "hs_code": "850760",
                "product_name": "Battery Pack",
            },
        )
        assert r.status_code == 200
        data = r.json()
        assert data["outcome"] == "NO_APPLICABLE_FTA"
        assert data["agreement_id"] is None

        # BOM create, update, and delete CRUD test
        b_res = client.post(
            "/api/bom",
            json={
                "product_name": "Test Motor",
                "hs_code": "850152",
                "ex_works_price": 10000,
                "currency": "INR",
                "components": [
                    {"component_name": "Copper coil", "hs_code": "854411", "component_cost": 4000, "origin_status": "ORIGINATING", "country_of_origin": "IN"}
                ],
            },
        )
        assert b_res.status_code == 200
        bid = b_res.json()["bom_id"]
        upd = client.put(f"/api/bom/{bid}", json={"product_name": "Renamed Motor"})
        assert upd.status_code == 200 and upd.json()["product_name"] == "Renamed Motor"
        dele = client.delete(f"/api/bom/{bid}")
        assert dele.status_code == 200

    app.dependency_overrides.clear()
