"""Base collector interface and result structures for all country tariff connectors."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


@dataclass
class CollectorResult:
    source_id: str
    source_name: str
    country: str
    success: bool
    records: List[Dict[str, Any]] = field(default_factory=list)
    retrieval_method: str = "official_api"
    status: str = "CURRENT"  # CURRENT | FAILED | BLOCKED_OR_RESTRICTED | AWAITING_VERIFICATION | STALE
    error_message: Optional[str] = None
    document_hash: Optional[str] = None
    source_version: Optional[str] = None
    raw_metadata: Dict[str, Any] = field(default_factory=dict)
    retrieved_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class BaseTariffCollector(ABC):
    """Abstract base class implemented by all country-specific tariff collectors."""

    source_id: str
    source_name: str
    country_code: str
    official_url: str

    @abstractmethod
    def collect_tariff(
        self,
        hs_code: str,
        exporting_country: Optional[str] = None,
    ) -> CollectorResult:
        """Retrieve and normalize tariff data for a given HS code and optional exporting country."""

    @abstractmethod
    def health_check(self) -> Dict[str, Any]:
        """Verify live reachability of the official government portal or API."""
