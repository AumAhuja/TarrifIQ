"""Comprehensive tests for user-driven BOM upload, header mapping, dynamic validation (GREEN/RED/YELLOW), provenance, and strict RVC gate."""

import sys
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.models import Agreement, AgreementParty, CurrencyRate, OriginRule, TariffRecord
from app.database.session import Base, get_db
from app.main import app


def _setup_client():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()

    db.add(
        Agreement(
            agreement_id="UK_INDIA_CETA",
            name="UK-India CETA",
            short_name="UK-India CETA",
            agreement_type="BILATERAL_FTA",
            parties=["GB", "IN"],
            status="IN_FORCE",
            source_url="https://www.gov.uk/",
            verification_status="OFFICIAL_DOCUMENT",
        )
    )
    db.add(AgreementParty(agreement_id="UK_INDIA_CETA", country_code="GB"))
    db.add(AgreementParty(agreement_id="UK_INDIA_CETA", country_code="IN"))
    db.add(
        OriginRule(
            rule_id="CETA_8501",
            agreement_id="UK_INDIA_CETA",
            hs_code_prefix="8501",
            hs_scope_description="Electric motors",
            rule_type="COMBINATION",
            rule_logic="AND",
            rvc_threshold=40.0,
            rvc_method="EX_WORKS",
            tariff_shift_level="CTH",
            legal_text="CTH and RVC 40% (EXW)",
            source_document="uk_india_ceta_annex3a.pdf",
            verification_status="HUMAN_VERIFIED",
        )
    )
    db.add(
        TariffRecord(
            importing_country="GB",
            jurisdiction="GB",
            hs_code="850152",
            product_description="Electric AC Motor",
            duty_type="MFN_DUTY",
            duty_scope="IMPORT",
            mfn_rate=2.0,
            mfn_rate_text="2.0%",
            source_name="HMRC",
            source_url="https://www.trade-tariff.service.gov.uk/",
            verification_status="OFFICIAL_API",
            content_hash="test_mfn_850152",
        )
    )
    db.add(CurrencyRate(base_currency="USD", quote_currency="INR", rate=80.0, rate_date="2026-12-12", source_name="TEST"))
    db.add(CurrencyRate(base_currency="USD", quote_currency="EUR", rate=0.8, rate_date="2026-12-12", source_name="TEST"))
    db.commit()

    def override():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override
    return TestClient(app), db


def test_1_complete_bom_ready_for_compliance_and_evaluates():
    client, db = _setup_client()
    try:
        csv_data = (
            "Component Name,HS Code,Qty,Unit Cost,Currency,Country of Origin,Origin Status,Supplier,Manufacturing Process\n"
            "Stator Core,722519,2,150,USD,IN,ORIGINATING,Tata Steel,Lamination stamping\n"
            "Copper Winding,854411,5,40,USD,CN,NON_ORIGINATING,Jiangxi Copper,Wire drawing\n"
        )
        r = client.post(
            "/api/bom/upload",
            files={"file": ("motor_bom.csv", csv_data.encode(), "text/csv")},
            data={
                "product_name": "Industrial Motor",
                "hs_code": "850152",
                "exporting_country": "IN",
                "importing_country": "GB",
                "ex_works_price": "800",
                "currency": "USD",
            },
        )
        assert r.status_code == 200
        bom = r.json()
        rep = bom["validation_report_json"]
        assert bom["workflow_state"] == "READY_FOR_COMPLIANCE"
        assert rep["summary"]["missing_required_fields"] == 0
        assert rep["summary"]["invalid_fields"] == 0
        assert rep["components"][0]["cells"]["unit_price"]["color"] == "GREEN"
        assert rep["components"][1]["cells"]["component_cost"]["normalized_value"] == 200.0

        # Evaluate compliance -> ELIGIBLE, state -> EVALUATED
        comp_res = client.post(
            "/api/compliance/analyze",
            json={"bom_id": bom["bom_id"], "exporting_country": "IN", "importing_country": "GB", "hs_code": "850152"},
        )
        assert comp_res.status_code == 200
        ans = comp_res.json()
        assert ans["outcome"] == "ELIGIBLE"
        assert ans["rvc_result"]["vnm"] == 200.0
        assert ans["rvc_result"]["calculated_pct"] == 75.0
        assert client.get(f"/api/bom/{bom['bom_id']}").json()["workflow_state"] == "EVALUATED"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_2_bom_missing_unit_costs_blocks_compliance_as_red():
    client, db = _setup_client()
    try:
        csv_data = (
            "Component Name,HS Code,Qty,Unit Cost,Currency,Country of Origin,Origin Status\n"
            "Rotor Assembly,850300,2,,USD,CN,NON_ORIGINATING\n"
        )
        r = client.post(
            "/api/bom/upload",
            files={"file": ("missing_cost.csv", csv_data.encode(), "text/csv")},
            data={"hs_code": "850152", "exporting_country": "IN", "importing_country": "GB", "ex_works_price": "500", "currency": "USD"},
        )
        bom = r.json()
        assert bom["workflow_state"] == "NEEDS_USER_INPUT"
        assert bom["validation_report_json"]["components"][0]["cells"]["component_cost"]["color"] == "RED"

        # Compliance gate cannot emit ELIGIBLE or NOT_ELIGIBLE
        ans = client.post(
            "/api/compliance/analyze",
            json={"bom_id": bom["bom_id"], "exporting_country": "IN", "importing_country": "GB", "hs_code": "850152"},
        ).json()
        assert ans["outcome"] == "INSUFFICIENT_DATA"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_3_and_4_missing_origins_and_missing_quantities_are_red():
    client, db = _setup_client()
    try:
        csv_data = (
            "Component Name,HS Code,Qty,Unit Cost,Currency,Country of Origin,Origin Status\n"
            "Cast Iron Frame,732510,,50,USD,,UNKNOWN\n"
        )
        r = client.post(
            "/api/bom/upload",
            files={"file": ("missing_qty_origin.csv", csv_data.encode(), "text/csv")},
            data={"hs_code": "850152", "exporting_country": "IN", "importing_country": "GB", "ex_works_price": "500", "currency": "USD"},
        )
        bom = r.json()
        assert bom["workflow_state"] == "NEEDS_USER_INPUT"
        cells = bom["validation_report_json"]["components"][0]["cells"]
        assert cells["quantity"]["color"] == "RED"
        assert cells["country_of_origin"]["color"] == "RED"
        assert cells["origin_status"]["color"] == "RED"

        ans = client.post(
            "/api/compliance/analyze",
            json={"bom_id": bom["bom_id"], "exporting_country": "IN", "importing_country": "GB", "hs_code": "850152"},
        ).json()
        assert ans["outcome"] == "INSUFFICIENT_DATA"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_5_optional_fields_missing_are_yellow_but_allow_ready_for_compliance():
    client, db = _setup_client()
    try:
        # Missing Supplier, MPN, Process -> YELLOW optional, NOT RED!
        csv_data = (
            "Component Name,HS Code,Qty,Unit Cost,Currency,Country of Origin,Origin Status\n"
            "Stator Laminations,722519,1,300,USD,IN,ORIGINATING\n"
        )
        r = client.post(
            "/api/bom/upload",
            files={"file": ("opt_missing.csv", csv_data.encode(), "text/csv")},
            data={"hs_code": "850152", "exporting_country": "IN", "importing_country": "GB", "ex_works_price": "500", "currency": "USD"},
        )
        bom = r.json()
        rep = bom["validation_report_json"]
        assert bom["workflow_state"] == "READY_FOR_COMPLIANCE"
        cells = rep["components"][0]["cells"]
        assert cells["supplier_name"]["color"] == "YELLOW"
        assert cells["mpn"]["color"] == "YELLOW"
        assert cells["manufacturing_process"]["color"] == "YELLOW"
        assert rep["summary"]["optional_missing_fields"] >= 3
        assert rep["summary"]["missing_required_fields"] == 0
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_6_and_9_custom_column_names_uncertain_remap_and_extra_columns_preserved():
    client, db = _setup_client()
    try:
        # "Price" is uncertain (unit vs total), "Part No" -> mpn, "COO" -> origin, plus custom RoHS + Layer columns
        csv_data = (
            "Item Name,Part No,Count,Price,CCY,COO,Originating Status,Tariff Code,RoHS Compliance,PCB Layers\n"
            "Sensor Chip,SEN-101,4,25,USD,CN,NON_ORIGINATING,854239,RoHS-3,4-Layer\n"
        )
        r = client.post(
            "/api/bom/upload",
            files={"file": ("alt_headers.csv", csv_data.encode(), "text/csv")},
            data={"hs_code": "850152", "exporting_country": "IN", "importing_country": "GB", "ex_works_price": "300", "currency": "USD"},
        )
        bom = r.json()
        assert bom["column_mapping_json"]["Part No"]["target_field"] == "mpn"
        assert bom["column_mapping_json"]["COO"]["target_field"] == "country_of_origin"
        assert "RoHS Compliance" in bom["extra_columns_json"]
        assert "PCB Layers" in bom["extra_columns_json"]
        assert bom["components"][0]["extra_attributes_json"]["RoHS Compliance"] == "RoHS-3"
        assert bom["workflow_state"] == "NEEDS_USER_INPUT"  # Uncertain "Price" mapping awaits confirmation!

        # Confirm "Price" -> unit_price cleanly re-parses 25 * 4 = 100 and unlocks READY_FOR_COMPLIANCE
        remap = client.post(
            f"/api/bom/{bom['bom_id']}/confirm-mapping",
            json={
                "column_mapping": {"Price": "unit_price"},
                "exporting_country": "IN",
                "importing_country": "GB",
                "hs_code": "850152",
            },
        )
        assert remap.status_code == 200
        remapped = remap.json()["bom"]
        assert remapped["components"][0]["unit_price"] == 25.0
        assert remapped["components"][0]["component_cost"] == 100.0
        assert remapped["components"][0]["extra_attributes_json"]["PCB Layers"] == "4-Layer"
        assert remapped["workflow_state"] == "READY_FOR_COMPLIANCE"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_7_mixed_currencies_upload_and_rvc():
    client, db = _setup_client()
    try:
        csv_data = (
            "Component Name,HS Code,Qty,Unit Cost,Total Cost,Currency,Country of Origin,Origin Status\n"
            "US Controller,854239,10,5,,USD,US,NON_ORIGINATING\n"
            "EU Housing,761699,1,,50,EUR,DE,NON_ORIGINATING\n"
            "Indian Winding,854411,1,,8000,INR,IN,ORIGINATING\n"
        )
        r = client.post(
            "/api/bom/upload",
            files={"file": ("mixed_fx.csv", csv_data.encode(), "text/csv")},
            data={"hs_code": "850152", "exporting_country": "IN", "importing_country": "GB", "ex_works_price": "20000", "currency": "INR"},
        )
        bom = r.json()
        assert bom["workflow_state"] == "READY_FOR_COMPLIANCE"
        ans = client.post(
            "/api/compliance/analyze",
            json={"bom_id": bom["bom_id"], "exporting_country": "IN", "importing_country": "GB", "hs_code": "850152"},
        ).json()
        assert ans["outcome"] == "ELIGIBLE"
        assert ans["rvc_result"]["vnm"] == 9000.0
        assert ans["rvc_result"]["calculated_pct"] == 55.0
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_8_corrupted_empty_and_invalid_populated_values_fail_validation():
    client, db = _setup_client()
    try:
        # Corrupted / unsupported / empty file
        bad_empty = client.post(
            "/api/bom/upload",
            files={"file": ("empty.csv", b"", "text/csv")},
            data={"hs_code": "850152"},
        )
        assert bad_empty.status_code == 400

        bad_ext = client.post(
            "/api/bom/upload",
            files={"file": ("malware.txt", b"hello", "text/plain")},
            data={"hs_code": "850152"},
        )
        assert bad_ext.status_code == 400

        # Invalid populated fields (negative unit cost, invalid currency, invalid country, invalid HS code) -> VALIDATION_FAILED (RED)
        invalid_csv = (
            "Component Name,HS Code,Qty,Unit Cost,Currency,Country of Origin,Origin Status\n"
            "Bad Part,NOT_HS,-2,-15,FAKEM,ZZ,ORIGINATING\n"
        )
        r = client.post(
            "/api/bom/upload",
            files={"file": ("invalid_fields.csv", invalid_csv.encode(), "text/csv")},
            data={"hs_code": "850152", "exporting_country": "IN", "importing_country": "GB", "ex_works_price": "500", "currency": "USD"},
        )
        bom = r.json()
        rep = bom["validation_report_json"]
        assert bom["workflow_state"] == "VALIDATION_FAILED"
        assert rep["summary"]["invalid_fields"] >= 4
        cells = rep["components"][0]["cells"]
        for bad_fld in ("hs_code", "quantity", "unit_price", "currency", "country_of_origin"):
            assert cells[bad_fld]["color"] == "RED"
            assert cells[bad_fld]["status"] == "INVALID"

        # Blocked from false compliance clearance
        ans = client.post(
            "/api/compliance/analyze",
            json={"bom_id": bom["bom_id"], "exporting_country": "IN", "importing_country": "GB", "hs_code": "850152"},
        ).json()
        assert ans["outcome"] == "INSUFFICIENT_DATA"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_10_duplicate_components_detected_and_user_revalidate_preserves_provenance():
    client, db = _setup_client()
    try:
        csv_data = (
            "Component Name,MPN,HS Code,Qty,Unit Cost,Currency,Country of Origin,Origin Status\n"
            "Resistor 10k,R10K,853321,10,1,USD,,UNKNOWN\n"
            "Resistor 10k,R10K,853321,10,1,USD,CN,NON_ORIGINATING\n"
        )
        r = client.post(
            "/api/bom/upload",
            files={"file": ("dup_and_edit.csv", csv_data.encode(), "text/csv")},
            data={"hs_code": "850152", "exporting_country": "IN", "importing_country": "GB", "ex_works_price": "100", "currency": "USD"},
        )
        bom = r.json()
        rep = bom["validation_report_json"]
        assert len(rep["duplicate_warnings"]) == 1
        assert rep["duplicate_warnings"][0]["rows"] == [1, 2]
        assert bom["workflow_state"] == "NEEDS_USER_INPUT"

        # Complete missing origin on row 1 via /revalidate -> provenance preserved & transitions to READY_FOR_COMPLIANCE
        updated_comps = bom["components"]
        updated_comps[0]["country_of_origin"] = "IN"
        updated_comps[0]["origin_status"] = "ORIGINATING"

        reval = client.post(
            f"/api/bom/{bom['bom_id']}/revalidate",
            json={
                "components": updated_comps,
                "exporting_country": "IN",
                "importing_country": "GB",
                "hs_code": "850152",
            },
        )
        assert reval.status_code == 200
        reval_data = reval.json()
        assert reval_data["validation_report"]["workflow_state"] == "READY_FOR_COMPLIANCE"
        c0 = reval_data["bom"]["components"][0]
        assert c0["enrichment_provenance_json"]["country_of_origin"]["source"] == "USER_PROVIDED"
        assert c0["enrichment_provenance_json"]["country_of_origin"]["updated_value"] == "IN"
        # Immutable raw upload rows remain intact
        assert reval_data["bom"]["raw_upload_rows_json"][0]["Origin Status"] == "UNKNOWN"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_11_country_of_origin_name_code_and_declared_status_preserved():
    client, db = _setup_client()
    try:
        # Matches exact user spreadsheet schema: declared_country_of_origin, origin_country_code, total_line_cost, suggested_hs_code, origin_status
        csv_data = (
            "component_id,component_description,manufacturer_or_supplier,manufacturer_part_number,quantity,unit_of_measure,unit_cost,currency,total_line_cost,declared_country_of_origin,origin_country_code,suggested_hs_code,origin_status\n"
            "BAT-1,Battery cell,EVE Energy,MPN-1,10,pcs,10,INR,100,China,CN,850760,DECLARED\n"
            "BMS-1,BMS PCB,India Controls,MPN-2,1,pcs,200,INR,200,India,IN,853400,DECLARED\n"
            "FUSE-1,HV Fuse,Littelfuse,MPN-3,2,pcs,25,INR,50,Japan,JP,853610,DECLARED_TEST\n"
            "CONN-1,HV connector,TE Connectivity,MPN-4,1,pcs,50,INR,50,Unknown,,853690,UNKNOWN\n"
        )
        r = client.post(
            "/api/bom/upload",
            files={"file": ("TradeLens_Custom_EV_BOM_Test.csv", csv_data.encode(), "text/csv")},
            data={
                "product_name": "EV Pack CoO Test",
                "hs_code": "850152",
                "exporting_country": "IN",
                "importing_country": "GB",
                "ex_works_price": "500",
                "currency": "INR",
            },
        )
        assert r.status_code == 200
        bom = r.json()
        comps = bom["components"]
        rep = bom["validation_report_json"]

        # Verify column mappings for declared_country_of_origin, origin_country_code, total_line_cost
        assert bom["column_mapping_json"]["declared_country_of_origin"]["target_field"] == "country_of_origin"
        assert bom["column_mapping_json"]["origin_country_code"]["target_field"] == "origin_country_code"
        assert bom["column_mapping_json"]["total_line_cost"]["target_field"] == "component_cost"

        # 1. Retained values (China/CN/DECLARED, India/IN/DECLARED, Japan/JP/DECLARED_TEST)
        assert comps[0]["country_of_origin"] == "China"
        assert comps[0]["origin_country_code"] == "CN"
        assert comps[0]["origin_status"] == "DECLARED"
        assert comps[1]["country_of_origin"] == "India"
        assert comps[1]["origin_country_code"] == "IN"
        assert comps[1]["origin_status"] == "DECLARED"
        assert comps[2]["country_of_origin"] == "Japan"
        assert comps[2]["origin_country_code"] == "JP"
        assert comps[2]["origin_status"] == "DECLARED_TEST"

        # 2. Missing/Unknown stays None / UNKNOWN and RED under IN->GB FTA
        assert comps[3]["country_of_origin"] is None
        assert comps[3]["origin_country_code"] is None
        assert comps[3]["origin_status"] == "UNKNOWN"
        assert rep["components"][0]["cells"]["country_of_origin"]["color"] == "GREEN"
        assert rep["components"][0]["cells"]["origin_status"]["color"] == "GREEN"
        assert rep["components"][3]["cells"]["country_of_origin"]["color"] == "RED"
        assert rep["components"][3]["cells"]["origin_status"]["color"] == "RED"
        assert bom["workflow_state"] == "NEEDS_USER_INPUT"

        # 3. Missing origin blocks false eligibility
        blocked = client.post(
            "/api/compliance/analyze",
            json={"bom_id": bom["bom_id"], "exporting_country": "IN", "importing_country": "GB", "hs_code": "850152"},
        ).json()
        assert blocked["outcome"] == "INSUFFICIENT_DATA"

        # 4. Under no-FTA route CN->US, missing origin is YELLOW (optional), NOT RED
        opt_val = client.get(
            f"/api/bom/{bom['bom_id']}/validate",
            params={"exporting_country": "CN", "importing_country": "US", "hs_code": "850152"},
        ).json()["validation_report"]
        assert opt_val["components"][3]["cells"]["country_of_origin"]["color"] == "YELLOW"
        assert opt_val["components"][3]["cells"]["origin_status"]["color"] == "YELLOW"

        # 5. Complete missing connector origin as India/IN + confirm HS -> RVC resolves CN (100) + JP (50) as VNM = 150 / 500 = 70% RVC
        comps[3]["country_of_origin"] = "India"
        comps[3]["origin_country_code"] = "IN"
        comps[3]["origin_status"] = "DECLARED"
        for c in comps:
            c["hs_human_confirmed"] = True
        reval = client.post(
            f"/api/bom/{bom['bom_id']}/revalidate",
            json={"components": comps, "exporting_country": "IN", "importing_country": "GB", "hs_code": "850152"},
        ).json()
        assert reval["validation_report"]["workflow_state"] == "READY_FOR_COMPLIANCE"
        # Existing China/India/Japan declarations preserved cleanly after revalidate
        assert reval["bom"]["components"][0]["origin_status"] == "DECLARED"
        assert reval["bom"]["components"][0]["country_of_origin"] == "China"

        ok_ans = client.post(
            "/api/compliance/analyze",
            json={"bom_id": bom["bom_id"], "exporting_country": "IN", "importing_country": "GB", "hs_code": "850152"},
        ).json()
        assert ok_ans["outcome"] == "ELIGIBLE"
        assert ok_ans["rvc_result"]["vnm"] == 150.0  # CN 100 + JP 50
        assert ok_ans["rvc_result"]["vom"] == 250.0  # IN 200 + IN 50
        assert ok_ans["rvc_result"]["calculated_pct"] == 70.0  # (500 - 150)/500
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_12_user_uploaded_boms_only_and_in_place_update():
    client, db = _setup_client()
    try:
        # 1. Create a legacy/manual USER_ENTERED BOM — must NOT show up when user_only=true
        client.post(
            "/api/bom",
            json={
                "product_name": "Manual Legacy Test",
                "hs_code": "850152",
                "currency": "USD",
                "verification_status": "USER_ENTERED",
                "is_sample": False,
                "components": [{"component_name": "X", "quantity": 1, "origin_status": "UNKNOWN"}],
            },
        )

        # 2. Upload user BOM file v1
        csv_v1 = "Component Name,Qty,Unit Price,Declared Country of Origin,Origin Status,HS Code\nStator,1,50,India,DECLARED,850300\n"
        r1 = client.post(
            "/api/bom/upload",
            files={"file": ("my_motor.csv", csv_v1.encode(), "text/csv")},
            data={"hs_code": "850152", "exporting_country": "IN", "importing_country": "GB", "ex_works_price": "200", "currency": "USD"},
        )
        assert r1.status_code == 200
        bom1 = r1.json()
        assert bom1["verification_status"] == "USER_UPLOADED"

        # user_only=true returns ONLY USER_UPLOADED BOMs (not USER_ENTERED)
        listed = client.get("/api/bom", params={"user_only": "true"}).json()
        assert len(listed) == 1
        assert listed[0]["bom_id"] == bom1["bom_id"]

        # 3. Re-upload updated file with same filename -> updates in place instead of duplicating!
        csv_v2 = (
            "Component Name,Qty,Unit Price,Declared Country of Origin,Origin Status,HS Code\n"
            "Stator,2,55,India,DECLARED,850300\n"
            "Rotor,1,40,India,DECLARED,850300\n"
        )
        r2 = client.post(
            "/api/bom/upload",
            files={"file": ("my_motor.csv", csv_v2.encode(), "text/csv")},
            data={"hs_code": "850152", "exporting_country": "IN", "importing_country": "GB", "ex_works_price": "250", "currency": "USD"},
        )
        assert r2.status_code == 200
        bom2 = r2.json()
        assert bom2["bom_id"] == bom1["bom_id"]
        assert len(bom2["components"]) == 2
        assert any(log.get("entry_method") == "FILE_REUPLOAD_UPDATE" for log in (bom2.get("user_enrichments_json") or []))

        # Still only 1 uploaded BOM in list
        listed_after = client.get("/api/bom", params={"user_only": "true"}).json()
        assert len(listed_after) == 1

        # 4. Explicit replace_bom_id updates in place even with a new filename
        r3 = client.post(
            "/api/bom/upload",
            files={"file": ("my_motor_v2.csv", csv_v2.encode(), "text/csv")},
            data={
                "hs_code": "850152",
                "exporting_country": "IN",
                "importing_country": "GB",
                "ex_works_price": "300",
                "currency": "USD",
                "replace_bom_id": bom1["bom_id"],
            },
        )
        assert r3.status_code == 200
        bom3 = r3.json()
        assert bom3["bom_id"] == bom1["bom_id"]
        assert bom3["original_filename"] == "my_motor_v2.csv"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_13_missing_finished_hs_blocks_ready_until_revalidated():
    client, db = _setup_client()
    try:
        csv_data = (
            "Component Name,HS Code,Qty,Unit Price,Currency,Declared Country of Origin,Origin Status\n"
            "Stator Core,722519,2,150,USD,India,DECLARED\n"
        )
        # Upload WITHOUT Finished Product HS -> placeholder 000000 MUST mark header_hs_code RED & NEEDS_USER_INPUT
        r = client.post(
            "/api/bom/upload",
            files={"file": ("no_hs.csv", csv_data.encode(), "text/csv")},
            data={"exporting_country": "IN", "importing_country": "GB", "ex_works_price": "500", "currency": "USD"},
        )
        assert r.status_code == 200
        bom = r.json()
        assert bom["workflow_state"] == "NEEDS_USER_INPUT"
        assert bom["validation_report_json"]["header_hs_code"]["color"] == "RED"

        # Supply real Finished Product HS on revalidate -> transitions cleanly to READY_FOR_COMPLIANCE
        reval = client.post(
            f"/api/bom/{bom['bom_id']}/revalidate",
            json={"hs_code": "850152", "exporting_country": "IN", "importing_country": "GB"},
        )
        assert reval.status_code == 200
        data = reval.json()
        assert data["validation_report"]["header_hs_code"]["color"] == "GREEN"
        assert data["validation_report"]["workflow_state"] == "READY_FOR_COMPLIANCE"
    finally:
        app.dependency_overrides.clear()
        db.close()


def test_14_only_validated_ready_boms_listed_for_fta():
    client, db = _setup_client()
    try:
        # 1. Incomplete BOM (NEEDS_USER_INPUT - missing Finished HS)
        csv_data = (
            "Component Name,HS Code,Qty,Unit Price,Currency,Declared Country of Origin,Origin Status\n"
            "Stator Core,722519,2,150,USD,India,DECLARED\n"
        )
        r = client.post(
            "/api/bom/upload",
            files={"file": ("unvalidated.csv", csv_data.encode(), "text/csv")},
            data={"exporting_country": "IN", "importing_country": "GB", "ex_works_price": "500", "currency": "USD"},
        )
        assert r.status_code == 200
        bom = r.json()
        assert bom["workflow_state"] == "NEEDS_USER_INPUT"

        # validated_only=true MUST NOT return unvalidated BOMs for FTA selection
        fta_boms_before = client.get("/api/bom", params={"user_only": "true", "validated_only": "true"}).json()
        assert fta_boms_before == []

        # 2. Validate BOM -> transitions to READY_FOR_COMPLIANCE and appears in FTA validated list
        reval = client.post(
            f"/api/bom/{bom['bom_id']}/revalidate",
            json={"hs_code": "850152", "exporting_country": "IN", "importing_country": "GB"},
        )
        assert reval.status_code == 200
        assert reval.json()["validation_report"]["workflow_state"] == "READY_FOR_COMPLIANCE"

        fta_boms_after = client.get("/api/bom", params={"user_only": "true", "validated_only": "true"}).json()
        assert len(fta_boms_after) == 1
        assert fta_boms_after[0]["bom_id"] == bom["bom_id"]

        # 3. Any PUT component edit resets workflow_state out of FTA until revalidated
        upd = client.put(f"/api/bom/{bom['bom_id']}", json={"ex_works_price": 450})
        assert upd.status_code == 200
        assert client.get("/api/bom", params={"user_only": "true", "validated_only": "true"}).json() == []
    finally:
        app.dependency_overrides.clear()
        db.close()
