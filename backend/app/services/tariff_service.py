"""Tariff retrieval, normalization, and change-detection service."""

from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.collectors.base_collector import BaseTariffCollector, CollectorResult
from app.collectors.china_customs import ChinaCustomsCollector
from app.collectors.india_icegate import IndiaIcegateCollector
from app.collectors.uk_hmrc import UKHMRCCollector
from app.collectors.us_usitc import USITCCollector
from app.database.models import DataSource, TariffRecord, utc_now
from app.database.repositories import search_tariffs, upsert_tariff_record
from app.normalization.country_mapper import normalize_country_code
from app.normalization.hs_normalizer import normalize_hs_code
from app.normalization.tariff_normalizer import normalize_tariff_record


COLLECTORS: Dict[str, BaseTariffCollector] = {
    "GB": UKHMRCCollector(),
    "US": USITCCollector(),
    "IN": IndiaIcegateCollector(),
    "CN": ChinaCustomsCollector(),
}

SOURCE_ID_TO_COUNTRY: Dict[str, str] = {
    "uk_hmrc_api": "GB",
    "us_usitc_hts_api": "US",
    "india_icegate_portal": "IN",
    "china_customs_portal": "CN",
}


def refresh_tariff_for_route(
    db: Session,
    importing_country: str,
    hs_code: str,
    exporting_country: Optional[str] = None,
    live_fetch: bool = True,
) -> Dict[str, Any]:
    imp = normalize_country_code(importing_country)
    exp = normalize_country_code(exporting_country)
    hs_norm = normalize_hs_code(hs_code)

    collector = COLLECTORS.get(imp or "")
    if not collector:
        raise ValueError(f"No tariff collector registered for importing country '{importing_country}'.")

    if not live_fetch:
        cached = search_tariffs(db, importing_country=imp, exporting_country=exp, hs_code=hs_norm.digits)
        return {
            "source_id": collector.source_id,
            "live_fetch": False,
            "status": "CACHED",
            "records": cached,
            "changes_detected": 0,
        }

    src_row = db.query(DataSource).filter(DataSource.source_id == collector.source_id).first()
    if src_row:
        src_row.last_attempted_at = utc_now()
        db.commit()

    result: CollectorResult = collector.collect_tariff(hs_norm.digits, exporting_country=exp)

    saved_records: List[TariffRecord] = []
    total_changes = 0
    if result.success and result.records:
        for raw in result.records:
            normalized = normalize_tariff_record(raw)
            rec, _is_dup, changes = upsert_tariff_record(db, normalized)
            saved_records.append(rec)
            total_changes += len(changes)

    if src_row:
        src_row.status = result.status
        src_row.error_details = result.error_message
        if result.success:
            src_row.last_successful_at = result.retrieved_at
            src_row.records_extracted = (src_row.records_extracted or 0) + len(saved_records)
            src_row.changes_detected = (src_row.changes_detected or 0) + total_changes
            if result.document_hash:
                src_row.last_document_hash = result.document_hash
            if result.source_version:
                src_row.last_version = result.source_version
        db.commit()

    return {
        "source_id": collector.source_id,
        "live_fetch": True,
        "success": result.success,
        "status": result.status,
        "error_message": result.error_message,
        "records_saved": len(saved_records),
        "changes_detected": total_changes,
        "records": saved_records,
    }
