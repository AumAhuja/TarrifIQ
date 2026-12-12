"""Data source monitoring, manual refresh, and official document fallback import endpoints."""

from datetime import datetime, timezone
from pathlib import Path
from typing import List
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.config.settings import DATA_DIR
from app.database.models import DataSource, DatasetRegistry
from app.database.repositories import list_data_sources, upsert_tariff_record
from app.database.schemas import DataSourceOut, DatasetRegistryOut
from app.database.session import get_db
from app.extractors.excel_extractor import extract_tabular_file
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph
from app.normalization.country_mapper import normalize_country_code
from app.normalization.tariff_normalizer import normalize_tariff_record
from app.services.acquisition_manager import TradeLensDataAcquisitionManager
from app.services.update_service import refresh_single_source

router = APIRouter(prefix="/sources", tags=["Data Sources"])


@router.get("", response_model=List[DataSourceOut])
def api_list_sources(db: Session = Depends(get_db)):
    return list_data_sources(db)


@router.get("/status")
def api_sources_status(db: Session = Depends(get_db)):
    sources = list_data_sources(db)
    counts = {}
    for s in sources:
        counts[s.status] = counts.get(s.status, 0) + 1
    return {
        "total_sources": len(sources),
        "status_breakdown": counts,
        "sources": [DataSourceOut.model_validate(s).model_dump() for s in sources],
    }


@router.post("/{source_id}/refresh")
def api_refresh_source(source_id: str, hs_code: str = "850760", db: Session = Depends(get_db)):
    try:
        res = refresh_single_source(db, source_id=source_id, hs_code=hs_code)
        rebuild_knowledge_graph(db)
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Refresh failed: {exc}") from exc


@router.post("/import-document")
async def api_import_official_document(
    file: UploadFile = File(...),
    country: str = Form(...),
    source_name: str = Form(...),
    source_url: str = Form(...),
    db: Session = Depends(get_db),
):
    """Official CSV/XLSX tariff schedule import workflow for CAPTCHA-gated or offline portals."""
    iso2 = normalize_country_code(country)
    folder_map = {"IN": "india", "CN": "china", "GB": "uk", "US": "usa"}
    folder = folder_map.get(iso2 or "", "other")
    dest_dir = DATA_DIR / "raw" / folder
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / Path(file.filename or "imported_schedule.csv").name
    content = await file.read()
    dest_path.write_bytes(content)

    try:
        sheets = extract_tabular_file(dest_path)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse schedule file: {exc}") from exc

    imported_count = 0
    now = datetime.now(timezone.utc)
    for _sheet, rows in sheets.items():
        for row in rows:
            hs_val = row.get("hs_code") or row.get("cth") or row.get("税号")
            if not hs_val:
                continue
            raw_record = {
                "importing_country": iso2,
                "exporting_country": row.get("exporting_country") or None,
                "hs_code": str(hs_val),
                "product_description": row.get("product_description") or row.get("description") or f"HS {hs_val}",
                "raw_product_description": row.get("raw_product_description") or row.get("商品名称"),
                "duty_type": row.get("duty_type") or "MFN_DUTY",
                "duty_scope": row.get("duty_scope") or "IMPORT",
                "mfn_rate_raw": row.get("mfn_rate") or row.get("最惠国税率"),
                "preferential_rate_raw": row.get("preferential_rate") or row.get("协定税率"),
                "effective_from": row.get("effective_from") or None,
                "retrieved_at": now,
                "source_name": source_name,
                "source_url": source_url,
                "source_document": dest_path.name,
                "retrieval_method": "manual_import",
                "verification_status": "MANUALLY_IMPORTED",
            }
            norm = normalize_tariff_record(raw_record)
            upsert_tariff_record(db, norm)
            imported_count += 1

    rebuild_knowledge_graph(db)
    return {
        "status": "imported",
        "country": iso2,
        "file_saved": str(dest_path),
        "records_imported": imported_count,
    }


@router.get("/datasets", response_model=List[DatasetRegistryOut])
def api_list_datasets(db: Session = Depends(get_db)):
    mgr = TradeLensDataAcquisitionManager()
    return mgr.ensure_registry_initialized(db)


@router.post("/datasets/{dataset_id}/check")
def api_check_dataset(dataset_id: str, db: Session = Depends(get_db)):
    try:
        return TradeLensDataAcquisitionManager().check_source(db, dataset_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/fetch")
def api_fetch_dataset(dataset_id: str, db: Session = Depends(get_db)):
    try:
        res = TradeLensDataAcquisitionManager().run_dataset(db, dataset_id)
        rebuild_knowledge_graph(db)
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/validate")
def api_validate_dataset(dataset_id: str, db: Session = Depends(get_db)):
    try:
        return TradeLensDataAcquisitionManager().validate_dataset(db, dataset_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/datasets/{dataset_id}/file")
def api_dataset_file_info(dataset_id: str, db: Session = Depends(get_db)):
    ds = db.query(DatasetRegistry).filter(DatasetRegistry.dataset_id == dataset_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail=f"Dataset '{dataset_id}' not found.")
    p = Path(ds.local_path) if ds.local_path else None
    exists = bool(p and p.exists())
    return {
        "dataset_id": ds.dataset_id,
        "local_path": ds.local_path,
        "exists": exists,
        "size_bytes": p.stat().st_size if exists and p.is_file() else None,
        "content_hash": ds.content_hash,
        "validation_report": ds.validation_report_json,
    }
