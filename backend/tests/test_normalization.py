"""Unit tests for HS code validation, tariff normalization, duplicate detection, and historical snapshotting."""

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.models import TariffRecord
from app.database.repositories import upsert_tariff_record
from app.database.session import Base
from app.normalization.hs_normalizer import hs_codes_share_level, normalize_hs_code
from app.normalization.tariff_normalizer import normalize_tariff_record, parse_rate_string


def test_hs_code_validation_and_leading_zeros():
    norm = normalize_hs_code("0808.10.00")
    assert norm.digits == "08081000"
    assert norm.chapter == "08"
    assert norm.heading == "0808"
    assert norm.subheading == "080810"

    with pytest.raises(ValueError):
        normalize_hs_code("85")  # too short

    with pytest.raises(ValueError):
        normalize_hs_code("001234")  # invalid chapter 00


def test_hs_shift_checks():
    assert hs_codes_share_level("850760", "850710", "CTH") is True
    assert hs_codes_share_level("850760", "853400", "CTH") is False
    assert hs_codes_share_level("850760", "850710", "CTSH") is False
    assert hs_codes_share_level("850760", None, "CTH") is None


def test_unknown_rate_never_zero():
    assert parse_rate_string(None) == (None, None, None)
    assert parse_rate_string("") == (None, None, None)
    assert parse_rate_string("N/A") == (None, None, None)
    assert parse_rate_string("Free") == (0.0, "Free", "%")
    assert parse_rate_string("3.4%") == (3.4, "3.4%", "%")

    rec = normalize_tariff_record(
        {
            "importing_country": "United States",
            "exporting_country": "India",
            "hs_code": "8507.60.00",
            "product_description": "Lithium-ion batteries",
            "mfn_rate_raw": None,
            "source_name": "USITC",
            "source_url": "https://hts.usitc.gov/",
        }
    )
    assert rec["importing_country"] == "US"
    assert rec["exporting_country"] == "IN"
    assert rec["mfn_rate"] is None  # Never coerced to 0.0!
    assert rec["hs_code"] == "85076000"


def test_duplicate_detection_and_historical_snapshotting():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()

    base_payload = normalize_tariff_record(
        {
            "importing_country": "GB",
            "exporting_country": "IN",
            "hs_code": "8507600018",
            "product_description": "Lithium-ion accumulator pack",
            "mfn_rate_raw": "2.0%",
            "effective_from": "2021-01-01",
            "source_name": "UK HMRC API",
            "source_url": "https://www.trade-tariff.service.gov.uk/commodities/8507600018",
        }
    )

    rec1, is_dup1, changes1 = upsert_tariff_record(db, base_payload)
    assert is_dup1 is False
    assert changes1 == []

    # Identical payload -> duplicate detected, no extra row created
    rec2, is_dup2, changes2 = upsert_tariff_record(db, base_payload)
    assert is_dup2 is True
    assert rec2.record_id == rec1.record_id
    assert db.query(TariffRecord).count() == 1

    # Updated rate -> previous snapshot archived (is_current=False), change logged
    updated_payload = normalize_tariff_record(
        {
            "importing_country": "GB",
            "exporting_country": "IN",
            "hs_code": "8507600018",
            "product_description": "Lithium-ion accumulator pack",
            "mfn_rate_raw": "1.5%",
            "effective_from": "2026-08-01",
            "source_name": "UK HMRC API",
            "source_url": "https://www.trade-tariff.service.gov.uk/commodities/8507600018",
        }
    )
    rec3, is_dup3, changes3 = upsert_tariff_record(db, updated_payload)
    assert is_dup3 is False
    assert len(changes3) >= 1
    assert db.query(TariffRecord).count() == 2
    assert db.query(TariffRecord).filter(TariffRecord.is_current == True).count() == 1  # noqa: E712
    assert rec3.effective_from == "2026-08-01"
    db.close()
