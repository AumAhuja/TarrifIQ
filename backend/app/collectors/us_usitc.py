"""Official USITC Harmonized Tariff Schedule (HTS) REST API collector."""

import hashlib
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import requests

from app.collectors.base_collector import BaseTariffCollector, CollectorResult
from app.config.settings import get_settings
from app.normalization.country_mapper import normalize_country_code
from app.normalization.hs_normalizer import normalize_hs_code


# US HTS Special Program Indicators mapped to eligible ISO2 countries (sample core mappings)
US_SPECIAL_PROGRAM_COUNTRIES: Dict[str, List[str]] = {
    "AU": ["AU"],
    "BH": ["BH"],
    "CA": ["S", "S+"],
    "CL": ["CL"],
    "CO": ["CO"],
    "IL": ["IL"],
    "JO": ["JO"],
    "KR": ["KR"],
    "MA": ["MA"],
    "MX": ["S", "S+"],
    "OM": ["OM"],
    "PA": ["PA"],
    "PE": ["PE"],
    "SG": ["SG"],
}


class USITCCollector(BaseTariffCollector):
    source_id = "us_usitc_hts_api"
    source_name = "USITC Harmonized Tariff Schedule REST API"
    country_code = "US"

    def __init__(self) -> None:
        self.settings = get_settings()
        self.base_url = self.settings.US_USITC_API_BASE.rstrip("/")
        self.official_url = self.base_url

    def health_check(self) -> Dict[str, Any]:
        try:
            resp = requests.get(
                f"{self.base_url}/search",
                params={"keyword": "8507.60"},
                timeout=self.settings.REQUEST_TIMEOUT_SECONDS,
            )
            return {
                "source_id": self.source_id,
                "reachable": resp.status_code == 200,
                "status_code": resp.status_code,
                "status": "CURRENT" if resp.status_code == 200 else "FAILED",
            }
        except Exception as exc:
            return {
                "source_id": self.source_id,
                "reachable": False,
                "status": "FAILED",
                "error": str(exc),
            }

    def get_current_revision(self) -> Dict[str, Optional[str]]:
        try:
            r = requests.get(f"{self.base_url}/releaseList", timeout=10)
            if r.status_code == 200:
                revs = r.json()
                cur = next((x for x in revs if str(x.get("status", "")).lower() == "current"), revs[0] if revs else None)
                if cur:
                    return {
                        "name": cur.get("description") or cur.get("name"),
                        "release_date": cur.get("releaseStartDate"),
                    }
        except Exception:
            pass
        return {"name": "USITC HTS REST API", "release_date": None}

    def export_hts_range(self, hts_from: str, hts_to: str) -> List[Dict[str, Any]]:
        """Call USITC /exportList?format=JSON&from=...&to=...&styles=false endpoint."""
        resp = requests.get(
            f"{self.base_url}/exportList",
            params={"format": "JSON", "from": hts_from, "to": hts_to, "styles": "false"},
            timeout=max(self.settings.REQUEST_TIMEOUT_SECONDS, 30),
        )
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, list) else []

    def fetch_hts_chapter(self, chapter_two_digits: str) -> List[Dict[str, Any]]:
        """Download all HTSUS lines for a 2-digit chapter (e.g. '85' -> 8500 to 8599)."""
        ch = str(chapter_two_digits).zfill(2)
        return self.export_hts_range(f"{ch}00", f"{ch}99")

    def _parse_special_for_country(self, special_text: Optional[str], exp_iso2: Optional[str]) -> Optional[str]:
        if not special_text or not exp_iso2:
            return None
        indicators = US_SPECIAL_PROGRAM_COUNTRIES.get(exp_iso2, [])
        # Also match ISO-2 country indicator directly inside Special column parentheses per USITC General Note 3(c)
        if exp_iso2 not in indicators and exp_iso2 not in {"IN", "CN", "GB"}:
            indicators = [exp_iso2]
        if not indicators:
            return None
        for ind in indicators:
            if re.search(rf"\b{re.escape(ind)}\b", special_text):
                if "free" in special_text.lower():
                    return "Free"
                return special_text
        return None

    def collect_tariff(
        self,
        hs_code: str,
        exporting_country: Optional[str] = None,
    ) -> CollectorResult:
        hs_norm = normalize_hs_code(hs_code)
        exp_iso2 = normalize_country_code(exporting_country)
        now = datetime.now(timezone.utc)

        # Format keyword with dot if 6+ digits so USITC search finds exact HTS lines
        keyword = hs_norm.formatted if len(hs_norm.digits) >= 6 else hs_norm.digits
        try:
            resp = requests.get(
                f"{self.base_url}/search",
                params={"keyword": keyword},
                timeout=self.settings.REQUEST_TIMEOUT_SECONDS,
            )
            resp.raise_for_status()
            rows = resp.json()
            if not isinstance(rows, list) or not rows:
                # Fallback to raw digits
                resp = requests.get(
                    f"{self.base_url}/search",
                    params={"keyword": hs_norm.digits[:6]},
                    timeout=self.settings.REQUEST_TIMEOUT_SECONDS,
                )
                resp.raise_for_status()
                rows = resp.json()

            doc_hash = hashlib.sha256(resp.content).hexdigest()
            matched_rows = [
                r for r in (rows or [])
                if re.sub(r"[^0-9]", "", str(r.get("htsno") or "")).startswith(hs_norm.digits[:6])
            ]
            # Prefer rows that actually carry a General rate
            rated_rows = [r for r in matched_rows if (r.get("general") or "").strip()]
            selected = rated_rows[:3] if rated_rows else matched_rows[:2]

            if not selected:
                return CollectorResult(
                    source_id=self.source_id,
                    source_name=self.source_name,
                    country=self.country_code,
                    success=False,
                    status="FAILED",
                    error_message=f"No USITC HTS tariff lines found matching HS {hs_norm.digits}.",
                    retrieved_at=now,
                )

            rev_info = self.get_current_revision()
            records: List[Dict[str, Any]] = []
            for row in selected:
                hts_digits = re.sub(r"[^0-9]", "", str(row.get("htsno") or hs_norm.digits))
                general_rate = (row.get("general") or "").strip() or None
                special_text = (row.get("special") or "").strip() or None
                pref_rate = self._parse_special_for_country(special_text, exp_iso2)

                additional_measures: List[Dict[str, Any]] = []
                if row.get("additionalDuties"):
                    additional_measures.append(
                        {
                            "measure_type": "US HTS Additional Duties / Section 301 / Trade Remedies",
                            "rate_text": str(row["additionalDuties"]),
                            "notes": "Verify Chapter 99 subheadings for origin-specific surcharges (e.g. China Section 301).",
                        }
                    )
                if exp_iso2 == "CN":
                    additional_measures.append(
                        {
                            "measure_type": "Section 301 / Chapter 99 Notice",
                            "rate_text": None,
                            "notes": "Exports from China (CN) may be subject to USTR Section 301 additional tariffs under HTS Chapter 99; verify applicable 9903 subheading.",
                        }
                    )
                if special_text:
                    additional_measures.append(
                        {
                            "measure_type": "US HTS Special Programs",
                            "rate_text": special_text,
                            "notes": "Preferential programs listed on USITC line; applies only to eligible countries with valid origin claim.",
                        }
                    )

                units = row.get("units") or []
                unit_str = ", ".join(units) if isinstance(units, list) and units else None

                records.append(
                    {
                        "importing_country": "US",
                        "exporting_country": exp_iso2,
                        "country_of_origin": exp_iso2,
                        "hs_code": hts_digits,
                        "hs_nomenclature_version": rev_info.get("name") or "US HTS (Current Revision)",
                        "product_description": (row.get("description") or f"HTS {row.get('htsno')}").strip(),
                        "duty_type": "MFN_DUTY",
                        "duty_scope": "IMPORT",
                        "tariff_basis": "APPLIED",
                        "mfn_rate_raw": general_rate,
                        "preferential_rate_raw": pref_rate,
                        "currency_or_unit_if_applicable": unit_str,
                        "additional_duties_or_measures": additional_measures,
                        "agreement_id": None,
                        "published_at": rev_info.get("release_date"),
                        "effective_from": row.get("effectivePeriod") or rev_info.get("release_date"),
                        "retrieved_at": now,
                        "source_id": self.source_id,
                        "source_organization": "U.S. International Trade Commission (USITC)",
                        "source_name": self.source_name,
                        "source_url": f"https://hts.usitc.gov/?query={row.get('htsno') or hs_norm.formatted}",
                        "source_document": f"{self.base_url}/search?keyword={keyword}",
                        "source_version": rev_info.get("name") or "USITC REST API",
                        "retrieval_method": "official_api",
                        "verification_status": "LIVE_RETRIEVED",
                        "notes": "USITC HTS covers US IMPORT duties only; does not cover US export controls (EAR/BIS) or export duties.",
                    }
                )

            return CollectorResult(
                source_id=self.source_id,
                source_name=self.source_name,
                country=self.country_code,
                success=True,
                records=records,
                retrieval_method="official_api",
                status="CURRENT",
                document_hash=doc_hash,
                source_version="USITC HTS REST",
                retrieved_at=now,
            )
        except Exception as exc:
            return CollectorResult(
                source_id=self.source_id,
                source_name=self.source_name,
                country=self.country_code,
                success=False,
                status="FAILED",
                error_message=str(exc),
                retrieved_at=now,
            )
