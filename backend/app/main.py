"""Main FastAPI application entry point for TradeLens."""

from contextlib import asynccontextmanager
from typing import Dict
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.api.routes import agreements, bom, compliance, evidence, graph, sources, tariffs
from app.config.settings import get_settings
from app.database.models import (
    Agreement,
    BOM,
    CatalogComponent,
    ComplianceAnalysis,
    Country,
    DataSource,
    OriginCertificate,
    OriginRule,
    Product,
    TariffChangeLog,
    TariffRecord,
)
from app.database.schemas import ComplianceAnalysisOut, CountryInfo, TariffChangeLogOut
from app.database.session import get_db, init_db
from app.knowledge_graph.neo4j_client import graph_client
from app.normalization.country_mapper import get_all_directional_routes, list_supported_countries
from app.services.currency_service import list_current_rates
from app.services.update_service import start_scheduler, stop_scheduler

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    graph_client.connect()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(
    title=settings.APP_NAME,
    version="2.0.0",
    description="Cross-Border Tariff & FTA Compliance Intelligence Platform",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(tariffs.router, prefix="/api")
app.include_router(bom.router, prefix="/api")
app.include_router(compliance.router, prefix="/api")
app.include_router(agreements.router, prefix="/api")
app.include_router(graph.router, prefix="/api")
app.include_router(sources.router, prefix="/api")
app.include_router(evidence.router, prefix="/api")


@app.get("/api/health", tags=["System"])
def health_check(db: Session = Depends(get_db)) -> Dict:
    tariff_count = db.query(TariffRecord).filter(TariffRecord.is_current == True).count()  # noqa: E712
    source_count = db.query(DataSource).count()
    neo4j_ok = graph_client.is_neo4j_connected()
    return {
        "status": "healthy",
        "database_dialect": db.bind.dialect.name if db.bind else "unknown",
        "neo4j_connected": neo4j_ok,
        "graph_backend": graph_client.mode,
        "current_tariff_records": tariff_count,
        "registered_sources": source_count,
        "boms_count": db.query(BOM).count(),
        "catalog_components_count": db.query(CatalogComponent).count(),
    }


@app.get("/api/countries", response_model=list[CountryInfo], tags=["System"])
def get_countries():
    return list_supported_countries()


@app.get("/api/dashboard/summary", tags=["System"])
def get_dashboard_summary(db: Session = Depends(get_db)):
    current_tariffs = db.query(TariffRecord).filter(TariffRecord.is_current == True).count()  # noqa: E712
    historical_snapshots = db.query(TariffRecord).count()
    sources_list = db.query(DataSource).all()
    connected_sources = sum(1 for s in sources_list if s.status == "CURRENT")
    pending_updates = sum(
        1 for s in sources_list if s.status in {"STALE", "AWAITING_VERIFICATION", "FAILED", "BLOCKED_OR_RESTRICTED"}
    )
    last_successful = max(
        (s.last_successful_at for s in sources_list if s.last_successful_at is not None),
        default=None,
    )
    analyses_count = db.query(ComplianceAnalysis).count()
    agreements_count = db.query(Agreement).count()
    rules_count = db.query(OriginRule).count()

    recent_changes = db.query(TariffChangeLog).order_by(desc(TariffChangeLog.detected_at)).limit(10).all()
    recent_analyses = db.query(ComplianceAnalysis).order_by(desc(ComplianceAnalysis.created_at)).limit(10).all()
    fx_rates = list_current_rates(db)

    return {
        "countries_supported": db.query(Country).count() or 4,
        "directional_routes_supported": len(get_all_directional_routes()),
        "tariff_records_collected": current_tariffs,
        "historical_snapshots_total": historical_snapshots,
        "data_sources_total": len(sources_list),
        "data_sources_connected": connected_sources,
        "pending_source_updates": pending_updates,
        "last_successful_refresh": last_successful.isoformat() if last_successful else None,
        "compliance_analyses_performed": analyses_count,
        "agreements_count": agreements_count,
        "origin_rules_count": rules_count,
        "products_count": db.query(Product).count(),
        "boms_count": db.query(BOM).count(),
        "catalog_components_count": db.query(CatalogComponent).count(),
        "origin_certificates_count": db.query(OriginCertificate).count(),
        "fx_rates": [
            {"pair": f"{r.base_currency}/{r.quote_currency}", "rate": r.rate, "rate_date": r.rate_date}
            for r in fx_rates
        ],
        "graph_backend": graph_client.mode,
        "recent_changes": [TariffChangeLogOut.model_validate(c).model_dump() for c in recent_changes],
        "recent_compliance_results": [ComplianceAnalysisOut.model_validate(a).model_dump() for a in recent_analyses],
    }
