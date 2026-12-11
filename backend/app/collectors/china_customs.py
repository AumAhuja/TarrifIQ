"""China Customs (GACC / MOF) collector with strict CAPTCHA detection & official-document fallback."""

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import requests
from playwright.sync_api import sync_playwright

from app.collectors.base_collector import BaseTariffCollector, CollectorResult
from app.config.settings import DATA_DIR, get_settings
from app.extractors.browser_extractor import detect_access_block
from app.extractors.excel_extractor import extract_tabular_file
from app.normalization.country_mapper import normalize_country_code
from app.normalization.hs_normalizer import normalize_hs_code


class ChinaCustomsCollector(BaseTariffCollector):
    source_id = "china_customs_portal"
    source_name = "China National Government Service Tariff Query Portal (GACC/MOF)"
    country_code = "CN"

    def __init__(self) -> None:
        self.settings = get_settings()
        self.official_url = self.settings.CHINA_PORTAL_URL

    def health_check(self) -> Dict[str, Any]:
        try:
            resp = requests.get(
                self.official_url,
                timeout=self.settings.REQUEST_TIMEOUT_SECONDS,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            has_captcha = "验证码" in resp.text or 'id="code"' in resp.text
            return {
                "source_id": self.source_id,
                "reachable": resp.status_code == 200,
                "status_code": resp.status_code,
                "captcha_gated": has_captcha,
                "status": "BLOCKED_OR_RESTRICTED" if has_captcha else ("CURRENT" if resp.status_code == 200 else "FAILED"),
                "note": "Portal requires 4-char image CAPTCHA (#code); official schedule document import supported." if has_captcha else None,
            }
        except Exception as exc:
            return {
                "source_id": self.source_id,
                "reachable": False,
                "status": "FAILED",
                "error": str(exc),
            }

    def _load_official_schedule_documents(self, hs_digits: str, exp_iso2: Optional[str], now: datetime) -> List[Dict[str, Any]]:
        raw_dir = DATA_DIR / "raw" / "china"
        if not raw_dir.exists():
            return []
        records: List[Dict[str, Any]] = []
        for fpath in sorted(raw_dir.glob("*")):
            if fpath.suffix.lower() not in {".csv", ".xlsx", ".xls"}:
                continue
            sheets = extract_tabular_file(fpath)
            for _sheet, rows in sheets.items():
                for row in rows:
                    row_hs = re.sub(r"[^0-9]", "", str(row.get("hs_code") or row.get("税号") or ""))
                    if row_hs and row_hs.startswith(hs_digits[:6]):
                        raw_zh = row.get("raw_product_description") or row.get("商品名称") or None
                        desc_en = row.get("product_description") or row.get("description_en") or raw_zh or f"HS {row_hs}"
                        records.append(
                            {
                                "importing_country": "CN",
                                "exporting_country": exp_iso2,
                                "country_of_origin": exp_iso2,
                                "hs_code": row_hs,
                                "hs_nomenclature_version": row.get("hs_nomenclature_version") or "PRC Customs Import & Export Tariff",
                                "product_description": desc_en,
                                "raw_product_description": raw_zh,
                                "duty_type": row.get("duty_type") or "MFN_DUTY",
                                "duty_scope": row.get("duty_scope") or "IMPORT",
                                "tariff_basis": row.get("tariff_basis") or "APPLIED",
                                "mfn_rate_raw": row.get("mfn_rate") or row.get("最惠国税率"),
                                "preferential_rate_raw": row.get("preferential_rate") or row.get("协定税率"),
                                "additional_duties_or_measures": [],
                                "effective_from": row.get("effective_from") or None,
                                "retrieved_at": now,
                                "source_id": self.source_id,
                                "source_name": f"China MOF/GACC Official Schedule ({fpath.name})",
                                "source_url": row.get("source_url") or "https://www.mof.gov.cn/",
                                "source_document": fpath.name,
                                "retrieval_method": "manual_import",
                                "verification_status": row.get("verification_status") or "MANUALLY_IMPORTED",
                                "notes": "Loaded from official PRC tariff schedule file; live portal gated by CAPTCHA.",
                            }
                        )
        return records

    def collect_tariff(
        self,
        hs_code: str,
        exporting_country: Optional[str] = None,
    ) -> CollectorResult:
        hs_norm = normalize_hs_code(hs_code)
        exp_iso2 = normalize_country_code(exporting_country)
        now = datetime.now(timezone.utc)

        captcha_reason: Optional[str] = None
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=self.settings.PLAYWRIGHT_HEADLESS)
                page = browser.new_page()
                page.set_default_timeout(self.settings.PLAYWRIGHT_TIMEOUT_MS)
                page.goto(self.official_url, wait_until="domcontentloaded")
                body_text = page.inner_text("body")
                captcha_present = page.locator("#code").count() > 0 or page.locator("#verifyImg").count() > 0
                block = detect_access_block(body_text, page.title())
                browser.close()

                if captcha_present or block:
                    captcha_reason = (
                        block
                        or "China GACC tariff query portal (jckspslPC) requires a 4-character image CAPTCHA (#code / 请输入验证码). "
                        "TradeLens does not bypass CAPTCHAs."
                    )
        except Exception as exc:
            captcha_reason = f"Unable to query China portal directly: {exc}"

        # Check official schedule files imported under data/raw/china/
        doc_records = self._load_official_schedule_documents(hs_norm.digits, exp_iso2, now)
        if doc_records:
            return CollectorResult(
                source_id=self.source_id,
                source_name=self.source_name,
                country=self.country_code,
                success=True,
                records=doc_records,
                retrieval_method="manual_import",
                status="BLOCKED_OR_RESTRICTED",
                error_message=captcha_reason,
                retrieved_at=now,
            )

        return CollectorResult(
            source_id=self.source_id,
            source_name=self.source_name,
            country=self.country_code,
            success=False,
            status="BLOCKED_OR_RESTRICTED",
            error_message=(
                captcha_reason
                or "China tariff query portal requires CAPTCHA verification and no official GACC/MOF schedule file is currently imported in backend/data/raw/china/."
            ),
            retrieved_at=now,
        )


ChinaCustomsConnector = ChinaCustomsCollector
