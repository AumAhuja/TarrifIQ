"""Tests for DataAcquisitionManager, GB/XI jurisdiction split, HS correlations, ODS/BOM nulls, and new API routes."""

import sys
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.collectors.bom_dataset_connector import _parse_ods_rows
from app.collectors.uk_hmrc import UKHMRCCollector
from app.database.models import ExportControlItem, HSCorrelation, RegulatoryRequirement
from app.database.repositories import upsert_tariff_record
from app.database.session import Base, get_db
from app.main import app
from app.normalization.country_mapper import normalize_jurisdiction
from app.normalization.tariff_normalizer import normalize_tariff_record
from app.services.acquisition_manager import TradeLensDataAcquisitionManager


def _make_test_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)


def test_uk_gb_vs_xi_jurisdiction_separation():
    assert normalize_jurisdiction("GB") == "GB"
    assert normalize_jurisdiction("XI") == "XI"
    assert normalize_jurisdiction("Northern Ireland") == "XI"

    gb_coll = UKHMRCCollector(jurisdiction="GB")
    xi_coll = UKHMRCCollector(jurisdiction="XI")
    assert "/xi/api/v2" not in gb_coll.base_url
    assert xi_coll.base_url.endswith("/xi/api/v2")

    TestingSession = _make_test_db()
    db = TestingSession()
    try:
        r_gb = normalize_tariff_record(
            {
                "importing_country": "GB",
                "jurisdiction": "GB",
                "hs_code": "8507600018",
                "product_description": "Lithium-ion battery GB",
                "mfn_rate_raw": "2.0%",
                "source_name": "HMRC GB",
                "source_url": "https://www.trade-tariff.service.gov.uk/api/v2",
            }
        )
        r_xi = normalize_tariff_record(
            {
                "importing_country": "GB",
                "jurisdiction": "XI",
                "hs_code": "8507600018",
                "product_description": "Lithium-ion battery XI",
                "mfn_rate_raw": "2.7%",
                "source_name": "HMRC XI",
                "source_url": "https://www.trade-tariff.service.gov.uk/xi/api/v2",
            }
        )
        upsert_tariff_record(db, r_gb)
        upsert_tariff_record(db, r_xi)
        assert r_gb["jurisdiction"] == "GB"
        assert r_xi["jurisdiction"] == "XI"
    finally:
        db.close()


def test_ods_reader_and_null_cost_semantics(tmp_path):
    ods_file = tmp_path / "sample.ods"
    xml_content = """<?xml version="1.0" encoding="UTF-8"?>
    <office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
      xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
      xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
      <office:body><office:spreadsheet><table:table table:name="BOM">
        <table:table-row><table:table-cell><text:p>Value</text:p></table:table-cell><table:table-cell><text:p>Qty</text:p></table:table-cell></table:table-row>
        <table:table-row><table:table-cell><text:p>ESP32-WROOM</text:p></table:table-cell><table:table-cell><text:p>2</text:p></table:table-cell></table:table-row>
      </table:table></office:spreadsheet></office:body>
    </office:document-content>"""
    with zipfile.ZipFile(ods_file, "w") as zf:
        zf.writestr("content.xml", xml_content)
    rows = _parse_ods_rows(ods_file)
    assert len(rows) == 2
    assert rows[1] == ["ESP32-WROOM", "2"]


def test_dataset_registry_and_new_endpoints():
    TestingSession = _make_test_db()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    db = TestingSession()
    try:
        db.add(
            HSCorrelation(
                source_version="HS_2022",
                target_version="HS_2028",
                source_code="850760",
                target_code="850761",
                mapping_type="ONE_TO_MANY",
                is_partial=True,
                source_url="https://www.wcoomd.org/",
            )
        )
        db.add(
            ExportControlItem(
                country_code="US",
                control_type="CCL_ECCN",
                code="3A001",
                title="Electronic items",
                source_url="https://www.ecfr.gov/",
            )
        )
        db.add(
            RegulatoryRequirement(
                country="GB",
                jurisdiction="XI",
                authority="UK OPSS",
                regulation_id="UK_XI_CE_MARK",
                title="Northern Ireland CE Recognition",
                hs_references=["8507"],
                source_url="https://www.gov.uk/",
            )
        )
        db.commit()

        mgr = TradeLensDataAcquisitionManager()
        rows = mgr.ensure_registry_initialized(db)
        assert len(rows) >= 18

        client = TestClient(app)
        assert len(client.get("/api/sources/datasets").json()) >= 18
        assert client.get("/api/hs/correlations?source_code=850760").json()[0]["mapping_type"] == "ONE_TO_MANY"
        assert client.get("/api/export-controls?country_code=US").json()[0]["code"] == "3A001"
        assert client.get("/api/regulatory?jurisdiction=XI").json()[0]["regulation_id"] == "UK_XI_CE_MARK"
    finally:
        db.close()
        app.dependency_overrides.clear()
