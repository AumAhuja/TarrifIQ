"""Comprehensive tests for BOM enrichment, HS classification provenance, and unit/qty/total/FX RVC calculations."""

import sys
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.compliance.eligibility_service import run_compliance_analysis
from app.compliance.origin_rule_engine import evaluate_origin_rule
from app.compliance.rvc_calculator import calculate_rvc
from app.database.models import (
    Agreement,
    AgreementParty,
    BOM,
    BOMComponent,
    CatalogComponent,
    ComplianceAnalysis,
    CurrencyRate,
    OriginCertificate,
    OriginRule,
    TariffRecord,
)
from app.database.repositories import create_bom
from app.database.schemas import BOMOut
from app.database.session import Base, get_db
from app.main import app
from app.services.bom_enrichment_service import enrich_bom_components, suggest_component_hs


def _make_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)


def _seed_ceta_and_tariffs(db, rule_verification_status="HUMAN_VERIFIED"):
    db.add(
        Agreement(
            agreement_id="UK_INDIA_CETA",
            name="UK-India Comprehensive Economic and Trade Agreement",
            short_name="UK-India CETA",
            agreement_type="BILATERAL_FTA",
            parties=["GB", "IN"],
            status="IN_FORCE",
            source_url="https://www.gov.uk/government/collections/comprehensive-economic-and-trade-agreement-between-the-united-kingdom-and-india",
            verification_status="OFFICIAL_DOCUMENT",
        )
    )
    db.add(AgreementParty(agreement_id="UK_INDIA_CETA", country_code="GB"))
    db.add(AgreementParty(agreement_id="UK_INDIA_CETA", country_code="IN"))
    db.add(
        OriginRule(
            rule_id="CETA_8507",
            agreement_id="UK_INDIA_CETA",
            hs_code_prefix="8507",
            hs_scope_description="Lithium-ion accumulators",
            rule_type="COMBINATION",
            rule_logic="AND",
            rvc_threshold=40.0,
            rvc_method="BUILD_DOWN",
            tariff_shift_level="CTH",
            legal_text="CTH or RVC 40%",
            source_document="uk_india_ceta_annex3a.pdf",
            verification_status=rule_verification_status,
        )
    )
    db.add(
        TariffRecord(
            importing_country="GB",
            jurisdiction="GB",
            hs_code="850760",
            product_description="Lithium-ion accumulators",
            duty_type="MFN_DUTY",
            duty_scope="IMPORT",
            mfn_rate=2.0,
            mfn_rate_text="2.0%",
            source_name="HMRC UK Trade Tariff",
            source_url="https://www.trade-tariff.service.gov.uk/api/v2",
            verification_status="OFFICIAL_API",
            content_hash="test_mfn_850760",
        )
    )
    db.commit()


def test_1_pcb_bom_without_prices_retains_null_and_never_copies_manufacturer_country():
    Session = _make_session()
    db = Session()
    try:
        _seed_ceta_and_tariffs(db)
        # Seed one real catalog part (with Mfr Country = CN) and leave second part uncataloged
        db.add(
            CatalogComponent(
                mpn="ESP32-WROOM-32",
                component_name="ESP32-WROOM-32",
                manufacturer="Espressif",
                manufacturer_country="CN",
                category="RF Modules",
                description="WiFi + BLE MCU module",
                suppliers_json=[{"name": "DigiKey", "price": 3.5, "stock": 100}],
                unit_price=3.5,
                currency="USD",
                source_dataset="huggingface:mdnh/electronic-components-supply-chain",
                suggested_hs_code="854239",
            )
        )
        bom = create_bom(
            db,
            {
                "product_name": "Gateway PCB [PCB-BOM-LIBRARY]",
                "hs_code": "850760",
                "ex_works_price": 100.0,
                "currency": "USD",
                "verification_status": "OPEN_SOURCE_HARDWARE_BOM",
                "components": [
                    {
                        "component_name": "WiFi Module (ESP32-WROOM-32)",
                        "mpn": "ESP32-WROOM-32",
                        "quantity": 2.0,
                        "unit_price": None,
                        "component_cost": None,
                        "currency": "USD",
                        "origin_status": "UNKNOWN",
                    },
                    {
                        "component_name": "Custom Enclosure Screw",
                        "mpn": "UNLISTED-999",
                        "quantity": 4.0,
                        "unit_price": None,
                        "component_cost": None,
                        "currency": "USD",
                        "origin_status": "UNKNOWN",
                    },
                ],
            },
        )
        stats = enrich_bom_components(db, bom.bom_id)
        assert stats["prices_enriched_from_catalog"] == 1
        assert stats["prices_still_missing"] == 1
        assert stats["origins_still_unknown"] == 2

        db.refresh(bom)
        esp = next(c for c in bom.components if c.mpn == "ESP32-WROOM-32")
        screw = next(c for c in bom.components if c.mpn == "UNLISTED-999")

        # Catalog price multiplied by quantity, marked INDICATIVE_CATALOG, and NEVER copies Mfr Country -> CoO
        assert esp.unit_price == 3.5
        assert esp.component_cost == 7.0
        assert esp.cost_basis == "UNIT_X_QTY"
        assert esp.price_verification_status == "INDICATIVE_CATALOG"
        assert esp.country_of_origin is None
        assert esp.origin_status == "UNKNOWN"

        # Uncataloged screw remains NULL (never invented)
        assert screw.unit_price is None
        assert screw.component_cost is None
        assert screw.origin_status == "UNKNOWN"

        # Compliance must return INSUFFICIENT_DATA, never ELIGIBLE or NOT_ELIGIBLE
        res = run_compliance_analysis(db, "GB", "IN", "850760", bom_id=bom.bom_id)
        assert res["outcome"] == "INSUFFICIENT_DATA"
    finally:
        db.close()


def test_2_bom_with_missing_origins_returns_insufficient_data():
    Session = _make_session()
    db = Session()
    try:
        _seed_ceta_and_tariffs(db)
        bom = create_bom(
            db,
            {
                "product_name": "Costed But Missing Origin Pack",
                "hs_code": "850760",
                "ex_works_price": 1000.0,
                "currency": "USD",
                "components": [
                    {
                        "component_name": "Battery Cell Bank",
                        "hs_code": "850650",
                        "unit_price": 100.0,
                        "quantity": 4.0,
                        "component_cost": 400.0,
                        "cost_basis": "UNIT_X_QTY",
                        "currency": "USD",
                        "country_of_origin": None,
                        "origin_status": "UNKNOWN",
                    },
                    {
                        "component_name": "Aluminum Housing",
                        "hs_code": "761699",
                        "unit_price": 200.0,
                        "quantity": 1.0,
                        "component_cost": 200.0,
                        "cost_basis": "LINE_ITEM_TOTAL",
                        "currency": "USD",
                        "country_of_origin": "IN",
                        "origin_status": "ORIGINATING",
                    },
                ],
            },
        )
        res = run_compliance_analysis(db, "GB", "IN", "850760", bom_id=bom.bom_id)
        assert res["outcome"] == "INSUFFICIENT_DATA"
        saved = db.query(ComplianceAnalysis).filter(ComplianceAnalysis.analysis_id == res["analysis_id"]).first()
        assert any("origin" in m.lower() for m in saved.missing_information)
    finally:
        db.close()


def test_3_unit_price_and_quantity_gt_one_rvc_math():
    components = [
        {
            "component_name": "Imported Cell (4x)",
            "hs_code": "850650",
            "unit_price": 50.0,
            "quantity": 4.0,  # line_cost = 200.0
            "cost_basis": "UNIT_X_QTY",
            "currency": "USD",
            "country_of_origin": "CN",
            "origin_status": "NON_ORIGINATING",
        },
        {
            "component_name": "Domestic Busbar (10x)",
            "hs_code": "740911",
            "unit_price": 30.0,
            "quantity": 10.0,  # line_cost = 300.0
            "cost_basis": "UNIT_X_QTY",
            "currency": "USD",
            "country_of_origin": "IN",
            "origin_status": "ORIGINATING",
        },
    ]
    # Ex-Works = 800.0, VNM = 200.0 -> Build-Down RVC = (800 - 200) / 800 = 75.0%
    res_bd = calculate_rvc(components, threshold_pct=40.0, method="BUILD_DOWN", ex_works_price=800.0, product_currency="USD")
    assert res_bd["status"] == "PASS"
    assert res_bd["vnm"] == 200.0
    assert res_bd["vom"] == 300.0
    assert res_bd["calculated_pct"] == 75.0
    assert res_bd["line_items"][0]["line_cost"] == 200.0
    assert res_bd["line_items"][1]["line_cost"] == 300.0

    # Build-Up: 300 / 800 = 37.5% -> FAIL against 40%
    res_bu = calculate_rvc(components, threshold_pct=40.0, method="BUILD_UP", ex_works_price=800.0, product_currency="USD")
    assert res_bu["status"] == "FAIL"
    assert res_bu["calculated_pct"] == 37.5


def test_4_total_line_item_cost_never_double_multiplied_even_with_qty_gt_one():
    components = [
        {
            "component_name": "Copper Foil Roll (5 rolls total line cost)",
            "hs_code": "741011",
            "quantity": 5.0,
            "component_cost": 250.0,  # already line total, NOT 250 * 5 = 1250!
            "cost_basis": "LINE_ITEM_TOTAL",
            "currency": "USD",
            "country_of_origin": "CN",
            "origin_status": "NON_ORIGINATING",
        },
        {
            "component_name": "Indian Casing (2 pcs total line cost)",
            "hs_code": "761699",
            "quantity": 2.0,
            "component_cost": 550.0,
            "cost_basis": "LINE_ITEM_TOTAL",
            "currency": "USD",
            "country_of_origin": "IN",
            "origin_status": "ORIGINATING",
        },
    ]
    res = calculate_rvc(components, threshold_pct=40.0, method="BUILD_DOWN", ex_works_price=1000.0, product_currency="USD")
    assert res["status"] == "PASS"
    assert res["vnm"] == 250.0
    assert res["vom"] == 550.0
    assert res["calculated_pct"] == 75.0  # (1000 - 250)/1000 = 75%, would be -25% if erroneously multiplied!


def test_5_mixed_currencies_normalized_cleanly_or_rejected_if_unconverted():
    # Direct calculator call without prior normalization must block mixed currencies
    unconverted = [
        {"component_name": "A", "unit_price": 10.0, "quantity": 2.0, "currency": "USD", "country_of_origin": "CN", "origin_status": "NON_ORIGINATING"},
        {"component_name": "B", "component_cost": 5000.0, "currency": "INR", "country_of_origin": "IN", "origin_status": "ORIGINATING"},
    ]
    direct_res = calculate_rvc(unconverted, threshold_pct=40.0, ex_works_price=10000.0, product_currency="INR")
    assert direct_res["status"] == "INSUFFICIENT_DATA"

    # Full eligibility pipeline normalizes USD unit_price*qty & EUR line total into INR cleanly
    Session = _make_session()
    db = Session()
    try:
        _seed_ceta_and_tariffs(db)
        db.add(CurrencyRate(base_currency="USD", quote_currency="INR", rate=80.0, rate_date="2026-12-12", source_name="TEST"))
        db.add(CurrencyRate(base_currency="USD", quote_currency="EUR", rate=0.8, rate_date="2026-12-12", source_name="TEST"))
        bom = create_bom(
            db,
            {
                "product_name": "Mixed FX Pack",
                "hs_code": "850760",
                "ex_works_price": 20000.0,
                "currency": "INR",
                "components": [
                    {
                        "component_name": "US IC (10 pcs @ $5)",
                        "hs_code": "854239",
                        "unit_price": 5.0,
                        "quantity": 10.0,
                        "component_cost": 50.0,
                        "cost_basis": "UNIT_X_QTY",
                        "currency": "USD",  # 50 USD * 80 = 4000 INR (NON_ORIGINATING)
                        "country_of_origin": "US",
                        "origin_status": "NON_ORIGINATING",
                    },
                    {
                        "component_name": "EU Seal (50 EUR line total)",
                        "hs_code": "401693",
                        "quantity": 5.0,
                        "component_cost": 50.0,
                        "cost_basis": "LINE_ITEM_TOTAL",
                        "currency": "EUR",  # 50 EUR / 0.8 * 80 = 5000 INR (NON_ORIGINATING)
                        "country_of_origin": "DE",
                        "origin_status": "NON_ORIGINATING",
                    },
                    {
                        "component_name": "IN Pack Shell",
                        "hs_code": "761699",
                        "quantity": 1.0,
                        "component_cost": 8000.0,
                        "cost_basis": "LINE_ITEM_TOTAL",
                        "currency": "INR",
                        "country_of_origin": "IN",
                        "origin_status": "ORIGINATING",
                    },
                ],
            },
        )
        res = run_compliance_analysis(db, "GB", "IN", "850760", bom_id=bom.bom_id)
        assert res["outcome"] == "ELIGIBLE"
        saved = db.query(ComplianceAnalysis).filter(ComplianceAnalysis.analysis_id == res["analysis_id"]).first()
        # VNM = 4000 + 5000 = 9000 INR out of 20000 -> RVC = (20000 - 9000)/20000 = 55.0%
        assert saved.rvc_result["vnm"] == 9000.0
        assert saved.rvc_result["calculated_pct"] == 55.0
        assert len(saved.currency_normalization["conversions_applied"]) == 2
    finally:
        db.close()


def test_6_verified_supplier_origin_documents_and_enrichment_status():
    Session = _make_session()
    db = Session()
    try:
        bom = create_bom(
            db,
            {
                "product_name": "Certified Assembly",
                "hs_code": "850760",
                "ex_works_price": 5000.0,
                "currency": "INR",
                "components": [
                    {
                        "component_name": "Precision Motor Shaft",
                        "hs_code": "848310",
                        "hs_human_confirmed": True,
                        "hs_verification_status": "HUMAN_CONFIRMED",
                        "supplier_name": "Bharat Precision Ltd",
                        "supplier_country": "IN",
                        "unit_price": 500.0,
                        "quantity": 2.0,
                        "component_cost": 1000.0,
                        "cost_basis": "UNIT_X_QTY",
                        "price_verification_status": "VERIFIED_INVOICE",
                        "currency": "INR",
                        "manufacturing_process": "CNC turning & heat treatment",
                        "origin_status": "ORIGINATING",
                        "country_of_origin": None,
                    }
                ],
            },
        )
        db.add(
            OriginCertificate(
                document_name="Chamber of Commerce CoO #IN-991",
                certificate_type="COO",
                issuing_organization="FIEO India",
                country="IN",
                issue_date="2026-12-01",
                bom_id=bom.bom_id,
                component_name="Precision Motor Shaft",
                verification_status="VERIFIED",
            )
        )
        db.commit()

        stats = enrich_bom_components(db, bom.bom_id)
        assert stats["origins_linked_from_certificates"] == 1
        db.refresh(bom)
        out = BOMOut.model_validate(bom)
        comp = out.components[0]
        assert comp.origin_evidence_type == "CERTIFICATE_OF_ORIGIN"
        assert comp.origin_verification_status == "VERIFIED"
        assert comp.country_of_origin == "IN"
        assert comp.enrichment_status == "VERIFIED"
        assert out.enrichment_status == "VERIFIED"
    finally:
        db.close()


def test_7_illustrative_demo_isolation_and_hs_keyword_suggestion_never_verified():
    # Keyword HS suggestion must never mark verification_status as verified or human_confirmed=True
    hint = suggest_component_hs("Li-Ion Battery Cell Pack", original_hs="850790", original_version="HS_2017")
    assert hint["suggested_hs_code"] == "850760"
    assert hint["hs_verification_status"] == "SUGGESTED_UNVERIFIED"
    assert hint["hs_human_confirmed"] is False
    assert hint["original_hs_code"] == "850790"
    assert hint["original_hs_version"] == "HS_2017"

    # Cloned illustrative copy must keep original empirical BOM completely unchanged
    Session = _make_session()
    db = Session()
    try:
        app.dependency_overrides[get_db] = lambda: db
        orig_bom = create_bom(
            db,
            {
                "product_name": "Power Board [PCB-BOM-LIBRARY]",
                "hs_code": "850440",
                "verification_status": "OPEN_SOURCE_HARDWARE_BOM",
                "source_dataset": "github:Chiragb16/PCB-BOM-LIBRARY",
                "components": [
                    {
                        "component_name": "LM2596 Regulator",
                        "mpn": "LM2596S",
                        "quantity": 2.0,
                        "component_cost": None,
                        "unit_price": None,
                        "origin_status": "UNKNOWN",
                    }
                ],
            },
        )
        client = TestClient(app)
        resp = client.post(f"/api/bom/{orig_bom.bom_id}/duplicate-illustrative")
        assert resp.status_code == 200
        clone = resp.json()
        assert clone["bom_id"] != orig_bom.bom_id
        assert clone["verification_status"] == "ILLUSTRATIVE_DEMO"
        assert clone["is_sample"] is True
        assert "[Illustrative Draft]" in clone["product_name"]
        assert clone["enrichment_status"] == "INSUFFICIENT_DATA"  # Never invents fake costs on clone!

        # Original BOM stays untouched
        orig_check = client.get(f"/api/bom/{orig_bom.bom_id}").json()
        assert orig_check["verification_status"] == "OPEN_SOURCE_HARDWARE_BOM"
        assert orig_check["components"][0]["component_cost"] is None
    finally:
        app.dependency_overrides.clear()
        db.close()
