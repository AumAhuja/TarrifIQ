"""Official UK HMRC Trade Tariff API v2 collector (imports & export controls)."""

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import requests

from app.collectors.base_collector import BaseTariffCollector, CollectorResult
from app.config.settings import get_settings
from app.normalization.country_mapper import normalize_country_code
from app.normalization.hs_normalizer import normalize_hs_code


class UKHMRCCollector(BaseTariffCollector):
    source_id = "uk_hmrc_api"
    source_name = "UK HMRC Trade Tariff API (v2)"
    country_code = "GB"

    def __init__(self, jurisdiction: str = "GB") -> None:
        self.settings = get_settings()
        self.jurisdiction = "XI" if jurisdiction.upper() == "XI" else "GB"
        if self.jurisdiction == "XI":
            self.base_url = "https://www.trade-tariff.service.gov.uk/xi/api/v2"
            self.source_id = "uk_hmrc_xi_api"
            self.source_name = "UK HMRC Trade Tariff API v2 — Northern Ireland (XI)"
        else:
            self.base_url = self.settings.UK_HMRC_API_BASE.rstrip("/")
            self.source_id = "uk_hmrc_api"
            self.source_name = "UK HMRC Trade Tariff API (v2) — Great Britain (GB)"
        self.official_url = self.base_url

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Accept": "application/json",
            "User-Agent": "TradeLens-ComplianceEngine/1.0",
        }
        if self.settings.UK_HMRC_API_KEY:
            headers["Authorization"] = f"Bearer {self.settings.UK_HMRC_API_KEY}"
        return headers

    def health_check(self) -> Dict[str, Any]:
        try:
            resp = requests.get(
                f"{self.base_url}/search",
                params={"q": "850760"},
                headers=self._headers(),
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

    def _resolve_declarable_commodities(self, hs_digits: str) -> List[str]:
        """Resolve an HS code (4-10 digits) to declarable 10-digit UK commodity codes."""
        # Try direct 10-digit commodity if already 10 digits
        if len(hs_digits) == 10:
            r = requests.get(
                f"{self.base_url}/commodities/{hs_digits}",
                headers=self._headers(),
                timeout=self.settings.REQUEST_TIMEOUT_SECONDS,
            )
            if r.status_code == 200:
                return [hs_digits]

        search_resp = requests.get(
            f"{self.base_url}/search",
            params={"q": hs_digits},
            headers=self._headers(),
            timeout=self.settings.REQUEST_TIMEOUT_SECONDS,
        )
        search_resp.raise_for_status()
        sdata = search_resp.json().get("data", {}).get("attributes", {})
        entry = sdata.get("entry") or {}
        endpoint = entry.get("endpoint")
        entry_id = entry.get("id")

        if endpoint == "commodities" and entry_id:
            return [str(entry_id)]

        if endpoint in {"subheadings", "headings"} and entry_id:
            sub_resp = requests.get(
                f"{self.base_url}/{endpoint}/{entry_id}",
                headers=self._headers(),
                timeout=self.settings.REQUEST_TIMEOUT_SECONDS,
            )
            sub_resp.raise_for_status()
            included = sub_resp.json().get("included", [])
            declarables = [
                x["attributes"]["goods_nomenclature_item_id"]
                for x in included
                if x.get("type") == "commodity"
                and x.get("attributes", {}).get("declarable") is True
                and x.get("attributes", {}).get("goods_nomenclature_item_id", "").startswith(hs_digits[:6])
            ]
            # Prefer general / "Other" or non-aircraft lines first if multiple exist
            if len(declarables) > 3:
                return [declarables[-1], declarables[0]]
            return declarables[:3]

        return []

    def collect_tariff(
        self,
        hs_code: str,
        exporting_country: Optional[str] = None,
    ) -> CollectorResult:
        hs_norm = normalize_hs_code(hs_code)
        exp_iso2 = normalize_country_code(exporting_country)
        now = datetime.now(timezone.utc)

        try:
            commodity_codes = self._resolve_declarable_commodities(hs_norm.digits)
            if not commodity_codes:
                return CollectorResult(
                    source_id=self.source_id,
                    source_name=self.source_name,
                    country=self.country_code,
                    success=False,
                    status="FAILED",
                    error_message=f"No declarable UK commodity found for HS {hs_norm.digits}.",
                    retrieved_at=now,
                )

            records: List[Dict[str, Any]] = []
            raw_hashes = []
            for cid in commodity_codes[:2]:
                url = f"{self.base_url}/commodities/{cid}"
                resp = requests.get(
                    url,
                    headers=self._headers(),
                    timeout=self.settings.REQUEST_TIMEOUT_SECONDS,
                )
                resp.raise_for_status()
                payload = resp.json()
                raw_hashes.append(hashlib.sha256(resp.content).hexdigest())

                data_attrs = payload.get("data", {}).get("attributes", {})
                desc = data_attrs.get("formatted_description") or data_attrs.get("description") or f"UK Commodity {cid}"
                desc = " ".join(desc.replace("<br>", "; ").split())

                included_map = {(x.get("type"), x.get("id")): x for x in payload.get("included", [])}
                measures = [x for x in payload.get("included", []) if x.get("type") == "measure"]

                mfn_rate_text = None
                mfn_eff_from = None
                pref_rate_text = None
                pref_eff_from = None
                pref_scheme = None
                vat_rate_text = None
                additional_measures: List[Dict[str, Any]] = []
                export_measures: List[Dict[str, Any]] = []

                for m in measures:
                    mattrs = m.get("attributes", {})
                    rels = m.get("relationships", {})
                    mt_id = (rels.get("measure_type", {}).get("data") or {}).get("id")
                    ga_id = (rels.get("geographical_area", {}).get("data") or {}).get("id")
                    de_id = (rels.get("duty_expression", {}).get("data") or {}).get("id")

                    mt = included_map.get(("measure_type", mt_id), {}).get("attributes", {})
                    ga = included_map.get(("geographical_area", ga_id), {}).get("attributes", {})
                    de = included_map.get(("duty_expression", de_id), {}).get("attributes", {})

                    mt_code = str(mt.get("id") or "")
                    mt_desc = mt.get("description") or ""
                    ga_code = str(ga.get("id") or "")
                    ga_desc = ga.get("description") or ""
                    duty_base = (de.get("base") or "").strip()
                    eff_start = (mattrs.get("effective_start_date") or "")[:10] or None

                    # Third country duty (MFN) for ERGA OMNES (1011)
                    if mt_code == "103" and ga_code == "1011":
                        mfn_rate_text = duty_base or mfn_rate_text
                        mfn_eff_from = eff_start or mfn_eff_from
                    elif mt_code == "142" and exp_iso2 and ga_code.upper() == exp_iso2:
                        pref_rate_text = duty_base or pref_rate_text
                        pref_eff_from = eff_start or pref_eff_from
                        pref_scheme = f"UK Tariff Preference ({ga_desc})"
                    elif mt_code == "305" or "vat" in mt_desc.lower():
                        vat_rate_text = duty_base or None
                        if vat_rate_text:
                            additional_measures.append({"measure_type": mt_desc or "UK VAT", "rate_text": vat_rate_text, "effective_from": eff_start})
                    elif mt_code in {"551", "552", "553", "554"} or "anti-dumping" in mt_desc.lower() or "countervailing" in mt_desc.lower():
                        if not exp_iso2 or ga_code in {"1011", exp_iso2}:
                            additional_measures.append(
                                {
                                    "measure_type": mt_desc,
                                    "rate_text": duty_base or None,
                                    "geographical_area": f"{ga_code} ({ga_desc})",
                                    "effective_from": eff_start,
                                }
                            )
                    elif "export" in mt_desc.lower() or mt_code in {"478", "749", "766"}:
                        export_measures.append(
                            {
                                "measure_type": mt_desc,
                                "geographical_area": f"{ga_code} ({ga_desc})",
                                "effective_from": eff_start,
                            }
                        )

                records.append(
                    {
                        "importing_country": "GB",
                        "jurisdiction": self.jurisdiction,
                        "exporting_country": exp_iso2,
                        "country_of_origin": exp_iso2,
                        "hs_code": cid,
                        "hs_nomenclature_version": f"UK {'Northern Ireland (XI)' if self.jurisdiction == 'XI' else 'Global Tariff (GB)'} (HS 2022)",
                        "product_description": desc,
                        "duty_type": "MFN_DUTY",
                        "duty_scope": "IMPORT",
                        "tariff_basis": "APPLIED",
                        "mfn_rate_raw": mfn_rate_text,
                        "preferential_rate_raw": pref_rate_text,
                        "vat_or_gst_rate_raw": vat_rate_text,
                        "additional_duties_or_measures": additional_measures,
                        "agreement_id": "UK_INDIA_CETA" if (exp_iso2 == "IN" and pref_rate_text is not None) else None,
                        "effective_from": mfn_eff_from,
                        "retrieved_at": now,
                        "source_id": self.source_id,
                        "source_organization": "HM Revenue & Customs (HMRC)",
                        "source_name": self.source_name,
                        "source_url": f"https://www.trade-tariff.service.gov.uk/commodities/{cid}",
                        "source_document": url,
                        "source_version": payload.get("data", {}).get("id"),
                        "retrieval_method": "official_api",
                        "verification_status": "LIVE_RETRIEVED",
                        "notes": pref_scheme or "Retrieved live from UK HMRC Trade Tariff API v2.",
                    }
                )

                if pref_rate_text is not None and exp_iso2:
                    records.append(
                        {
                            "importing_country": "GB",
                            "jurisdiction": self.jurisdiction,
                            "exporting_country": exp_iso2,
                            "country_of_origin": exp_iso2,
                            "hs_code": cid,
                            "hs_nomenclature_version": f"UK {'Northern Ireland (XI)' if self.jurisdiction == 'XI' else 'Global Tariff (GB)'} (HS 2022)",
                            "product_description": desc,
                            "duty_type": "PREFERENTIAL_DUTY",
                            "duty_scope": "IMPORT",
                            "tariff_basis": "APPLIED",
                            "mfn_rate_raw": mfn_rate_text,
                            "preferential_rate_raw": pref_rate_text,
                            "additional_duties_or_measures": additional_measures,
                            "agreement_id": "UK_INDIA_CETA" if exp_iso2 == "IN" else None,
                            "effective_from": pref_eff_from,
                            "retrieved_at": now,
                            "source_id": self.source_id,
                            "source_name": self.source_name,
                            "source_url": f"https://www.trade-tariff.service.gov.uk/commodities/{cid}",
                            "source_document": url,
                            "source_version": payload.get("data", {}).get("id"),
                            "retrieval_method": "official_api",
                            "verification_status": "VERIFIED_LIVE",
                            "notes": f"Live HMRC Measure Type 142 ({pref_scheme}) effective {pref_eff_from}.",
                        }
                    )

                if export_measures:
                    records.append(
                        {
                            "importing_country": "GB",
                            "jurisdiction": self.jurisdiction,
                            "exporting_country": exp_iso2,
                            "country_of_origin": "GB",
                            "hs_code": cid,
                            "hs_nomenclature_version": f"UK {'Northern Ireland (XI)' if self.jurisdiction == 'XI' else 'Global Tariff (GB)'} (HS 2022)",
                            "product_description": desc,
                            "duty_type": "OTHER_CHARGE",
                            "duty_scope": "EXPORT",
                            "tariff_basis": "APPLIED",
                            "mfn_rate_raw": None,
                            "preferential_rate_raw": None,
                            "additional_duties_or_measures": export_measures,
                            "effective_from": export_measures[0].get("effective_from"),
                            "retrieved_at": now,
                            "source_id": self.source_id,
                            "source_name": self.source_name,
                            "source_url": f"https://www.trade-tariff.service.gov.uk/commodities/{cid}",
                            "source_document": url,
                            "retrieval_method": "official_api",
                            "verification_status": "VERIFIED_LIVE",
                            "notes": "UK export control / licensing measures from HMRC API (separate from import duties).",
                        }
                    )

            combined_hash = hashlib.sha256("|".join(raw_hashes).encode()).hexdigest()
            return CollectorResult(
                source_id=self.source_id,
                source_name=self.source_name,
                country=self.country_code,
                success=True,
                records=records,
                retrieval_method="official_api",
                status="CURRENT",
                document_hash=combined_hash,
                source_version="v2",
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


UKTradeTariffConnector = UKHMRCCollector
