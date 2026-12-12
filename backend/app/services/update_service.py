"""Scheduled and manual source refresh service powered by APScheduler."""

from datetime import datetime, timezone
import logging
from typing import Any, Dict, Optional
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.database.models import DataSource, DatasetRegistry, SourceRetrievalLog, utc_now
from app.database.session import SessionLocal
from app.services.tariff_service import COLLECTORS, SOURCE_ID_TO_COUNTRY, refresh_tariff_for_route

logger = logging.getLogger("tradelens.scheduler")
scheduler = BackgroundScheduler(timezone="UTC")

SAMPLE_MONITOR_HS_CODES = ["850760"]


def refresh_single_source(db: Session, source_id: str, hs_code: str = "850760") -> Dict[str, Any]:
    src = db.query(DataSource).filter(DataSource.source_id == source_id).first()
    if not src:
        raise ValueError(f"Unknown source_id: {source_id}")

    country_code = SOURCE_ID_TO_COUNTRY.get(source_id)
    if country_code:
        return refresh_tariff_for_route(db, importing_country=country_code, hs_code=hs_code, live_fetch=True)

    # Document / secondary sources (e.g. CETA documents, CBIC/DGFT)
    src.last_attempted_at = utc_now()
    if source_id == "uk_india_ceta_docs":
        from app.documents.evidence_manager import download_uk_india_ceta_bundle
        manifest = download_uk_india_ceta_bundle()
        ok_count = sum(1 for m in manifest if m.get("status") == "DOWNLOADED")
        src.status = "CURRENT" if ok_count == len(manifest) else ("FAILED" if ok_count == 0 else "STALE")
        if ok_count > 0:
            src.last_successful_at = utc_now()
            src.records_extracted = ok_count
            src.error_details = None if ok_count == len(manifest) else "Some documents failed to download."
        else:
            src.error_details = "; ".join(m.get("error", "") for m in manifest if m.get("error"))
        db.commit()
        return {"source_id": source_id, "status": src.status, "manifest": manifest}

    # Generic reachability check
    import requests
    try:
        resp = requests.get(src.official_url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        if resp.status_code < 400:
            src.status = "CURRENT"
            src.last_successful_at = utc_now()
            src.error_details = None
        else:
            src.status = "FAILED"
            src.error_details = f"HTTP {resp.status_code}"
    except Exception as exc:
        src.status = "FAILED"
        src.error_details = str(exc)
    db.commit()
    return {"source_id": source_id, "status": src.status, "error": src.error_details}


def scheduled_source_check() -> None:
    """Periodic APScheduler job checking due sources, logging runs, and refreshing stale datasets incrementally."""
    db = SessionLocal()
    try:
        for source_id, collector in COLLECTORS.items():
            started = utc_now()
            try:
                hc = collector.health_check()
                src = db.query(DataSource).filter(DataSource.source_id == collector.source_id).first()
                if src:
                    src.last_attempted_at = started
                    if hc.get("reachable"):
                        src.last_successful_at = utc_now()
                        src.status = "CURRENT"
                        src.error_details = None
                    else:
                        src.status = hc.get("status", "FAILED")
                        src.error_details = hc.get("error")
                    db.add(
                        SourceRetrievalLog(
                            source_id=src.source_id,
                            attempted_at=started,
                            completed_at=utc_now(),
                            status=src.status,
                            extraction_method=src.collection_method,
                            records_fetched=0,
                            changes_detected=0,
                            error_message=src.error_details,
                        )
                    )
                    db.commit()
            except Exception as exc:
                logger.warning("Scheduled health check failed for %s: %s", source_id, exc)

        # Conditional ETag / Last-Modified availability check for due DatasetRegistry entries
        from app.services.acquisition_manager import TradeLensDataAcquisitionManager

        mgr = TradeLensDataAcquisitionManager()
        mgr.ensure_registry_initialized(db)
        now = datetime.now(timezone.utc)
        due = db.query(DatasetRegistry).all()
        for ds in due:
            if ds.next_refresh_at is None or ds.next_refresh_at.replace(tzinfo=timezone.utc) <= now:
                try:
                    mgr.check_source(db, ds.dataset_id)
                except Exception as exc:
                    logger.warning("Dataset availability check failed for %s: %s", ds.dataset_id, exc)
    finally:
        db.close()


def start_scheduler() -> None:
    settings = get_settings()
    if not settings.SCHEDULER_ENABLED:
        return
    if not scheduler.running:
        scheduler.add_job(
            scheduled_source_check,
            "interval",
            hours=settings.DEFAULT_REFRESH_HOURS,
            id="tradelens_periodic_source_check",
            replace_existing=True,
        )
        scheduler.start()


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
