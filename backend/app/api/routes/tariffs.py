"""Tariff search, refresh, and historical snapshot endpoints."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.repositories import get_tariff_history, search_tariffs
from app.database.schemas import TariffChangeLogOut, TariffRecordOut, TariffRefreshRequest
from app.database.session import get_db
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph
from app.normalization.country_mapper import normalize_country_code
from app.services.tariff_service import refresh_tariff_for_route

router = APIRouter(prefix="/tariffs", tags=["Tariffs"])


@router.get("/search", response_model=List[TariffRecordOut])
def api_search_tariffs(
    importing_country: Optional[str] = Query(None),
    exporting_country: Optional[str] = Query(None),
    hs_code: Optional[str] = Query(None),
    query: Optional[str] = Query(None),
    include_historical: bool = Query(False),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    imp = normalize_country_code(importing_country) if importing_country else None
    exp = normalize_country_code(exporting_country) if exporting_country else None
    return search_tariffs(
        db,
        importing_country=imp,
        exporting_country=exp,
        hs_code=hs_code,
        query=query,
        include_historical=include_historical,
        limit=limit,
    )


@router.post("/refresh")
def api_refresh_tariffs(payload: TariffRefreshRequest, db: Session = Depends(get_db)):
    try:
        res = refresh_tariff_for_route(
            db,
            importing_country=payload.importing_country,
            exporting_country=payload.exporting_country,
            hs_code=payload.hs_code,
            live_fetch=payload.live_fetch,
        )
        if res.get("records"):
            rebuild_knowledge_graph(db)
        return {
            "source_id": res["source_id"],
            "live_fetch": res["live_fetch"],
            "success": res.get("success", True),
            "status": res["status"],
            "error_message": res.get("error_message"),
            "records_saved": res.get("records_saved", len(res.get("records", []))),
            "changes_detected": res.get("changes_detected", 0),
            "records": [TariffRecordOut.model_validate(r).model_dump() for r in res.get("records", [])],
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Tariff refresh error: {exc}") from exc


@router.get("/history")
def api_tariff_history(
    hs_code: Optional[str] = Query(None),
    importing_country: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=300),
    db: Session = Depends(get_db),
):
    imp = normalize_country_code(importing_country) if importing_country else None
    snapshots, changes = get_tariff_history(db, hs_code=hs_code, importing_country=imp, limit=limit)
    return {
        "snapshots": [TariffRecordOut.model_validate(s).model_dump() for s in snapshots],
        "changes": [TariffChangeLogOut.model_validate(c).model_dump() for c in changes],
    }
