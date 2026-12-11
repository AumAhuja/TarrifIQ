from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "TradeLens — Cross-Border Tariff & FTA Compliance Intelligence"
    APP_ENV: str = "development"
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8000
    LOG_LEVEL: str = "INFO"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    # Default to SQLite in local dev if PostgreSQL env var not supplied; Docker Compose sets PostgreSQL
    DATABASE_URL: str = f"sqlite:///{(DATA_DIR / 'tradelens.db').as_posix()}"

    # Neo4j
    NEO4J_URI: str = "bolt://localhost:7687"
    NEO4J_USER: str = "neo4j"
    NEO4J_PASSWORD: str = "tradelens_neo4j"
    NEO4J_DATABASE: str = "neo4j"
    NEO4J_ENABLED: bool = True

    # Official APIs
    UK_HMRC_API_BASE: str = "https://www.trade-tariff.service.gov.uk/api/v2"
    UK_HMRC_API_KEY: str = ""
    US_USITC_API_BASE: str = "https://hts.usitc.gov/reststop"

    # Web portals
    INDIA_ICEGATE_URL: str = "https://www.icegate.gov.in/Webappl/Trade-Guide-on-Imports"
    CHINA_PORTAL_URL: str = "https://app.gjzwfw.gov.cn/jmopen/webapp/html5/jckspslPC/index.html"
    PLAYWRIGHT_HEADLESS: bool = True
    PLAYWRIGHT_TIMEOUT_MS: int = 25000

    # Scheduler
    SCHEDULER_ENABLED: bool = True
    DEFAULT_REFRESH_HOURS: int = 24
    REQUEST_TIMEOUT_SECONDS: int = 20

    # Optional LLM clause assistance
    OPENAI_API_KEY: str = ""
    LLM_EXTRACTION_MODEL: str = "gpt-4o-mini"

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return Settings()
