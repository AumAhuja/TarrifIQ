"""Database session and engine management supporting PostgreSQL and SQLite."""

from pathlib import Path
from typing import Generator
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import declarative_base, sessionmaker, Session

from app.config.settings import get_settings

settings = get_settings()

connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    db_path = settings.DATABASE_URL.replace("sqlite:///", "", 1)
    if db_path and db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    connect_args = {"check_same_thread": False}

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
    future=True,
)

if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)
Base = declarative_base()


def _ensure_sqlite_columns() -> None:
    """Safely add newly introduced columns to existing SQLite tables without losing historical rows."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    migrations = {
        "hs_classifications": [
            ("section", "VARCHAR(16)"),
            ("data_quality_tag", "VARCHAR(48) NOT NULL DEFAULT 'VERIFIED_REAL_DATA'"),
        ],
        "tariff_records": [
            ("jurisdiction", "VARCHAR(16)"),
            ("trade_program", "VARCHAR(128)"),
            ("exemption_code", "VARCHAR(128)"),
            ("additional_code", "VARCHAR(64)"),
            ("data_quality_tag", "VARCHAR(48) NOT NULL DEFAULT 'VERIFIED_REAL_DATA'"),
        ],
        "boms": [
            ("data_quality_tag", "VARCHAR(48) NOT NULL DEFAULT 'PUBLIC_RESEARCH_DATA'"),
            ("workflow_state", "VARCHAR(32) NOT NULL DEFAULT 'NEEDS_USER_INPUT'"),
            ("original_filename", "VARCHAR(256)"),
            ("original_headers_json", "TEXT"),
            ("column_mapping_json", "TEXT"),
            ("raw_upload_rows_json", "TEXT"),
            ("extra_columns_json", "TEXT"),
            ("validation_report_json", "TEXT"),
            ("user_enrichments_json", "TEXT"),
        ],
        "bom_components": [
            ("material", "VARCHAR(128)"),
            ("unit_price", "FLOAT"),
            ("cost_basis", "VARCHAR(32) NOT NULL DEFAULT 'UNKNOWN'"),
            ("price_source", "VARCHAR(64)"),
            ("price_retrieval_date", "VARCHAR(32)"),
            ("price_verification_status", "VARCHAR(48) NOT NULL DEFAULT 'UNVERIFIED'"),
            ("original_hs_code", "VARCHAR(16)"),
            ("original_hs_version", "VARCHAR(32) DEFAULT 'HS_2022'"),
            ("suggested_hs_code", "VARCHAR(16)"),
            ("hs_confidence", "FLOAT"),
            ("hs_classification_source", "VARCHAR(64)"),
            ("hs_verification_status", "VARCHAR(48) NOT NULL DEFAULT 'UNCLASSIFIED'"),
            ("hs_human_confirmed", "BOOLEAN NOT NULL DEFAULT 0"),
            ("hs_version", "VARCHAR(32) NOT NULL DEFAULT 'HS_2022'"),
            ("origin_evidence_type", "VARCHAR(48)"),
            ("origin_verification_status", "VARCHAR(48) NOT NULL DEFAULT 'UNKNOWN'"),
            ("origin_country_code", "VARCHAR(16)"),
            ("original_values_json", "TEXT"),
            ("extra_attributes_json", "TEXT"),
            ("enrichment_provenance_json", "TEXT"),
        ],
    }
    with engine.begin() as conn:
        for table, cols in migrations.items():
            existing = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()}
            if not existing:
                continue
            for col_name, col_def in cols:
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}"))


def init_db() -> None:
    """Create all relational tables if they do not exist and apply safe additive migrations."""
    from app.database import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    _ensure_sqlite_columns()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a transactional database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
