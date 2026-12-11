"""India ICEGATE Playwright collector with official CBIC/DGFT document fallback."""

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests
from playwright.sync_api import sync_playwright

from app.collectors.base_collector import BaseTariffCollector, CollectorResult
from app.config.settings import DATA_DIR, get_settings
from app.extractors.browser_extractor import detect_access_block
from app.extractors.excel_extractor import extract_tabular_file
from app.normalization.country_mapper import normalize_country_code
from app.normalization.hs_normalizer import normalize_hs_code

ICEGATE_COUNTRY_OPTION_MAP = {
    "GB": "GB,UNITED KINGDOM",
    "CN": "CN,CHINA",
    "US": "US,UNITED STATES",
    "JP": "JP,JAPAN",
    "DE": "DE,GERMANY",
    "KR": "KR,KOREA,REPUBLIC OF",
    "AE": "AE,UNITED ARAB EMIRATES",
    "AU": "AU,AUSTRALIA",
}


class IndiaIcegateCollector(BaseTariffCollector):
    source_id = "india_icegate_portal"
    source_name = "India ICEGATE Trade Guide on Imports"
    country_code = "IN"

    def __init__(self) -> None:
        self.settings = get_settings()
        self.official_url = self.settings.INDIA_ICEGATE_URL

    def health_check(self) -> Dict[str, Any]:
        try:
            resp = requests.get(
                self.official_url,
                timeout=self.settings.REQUEST_TIMEOUT_SECONDS,
                headers={"User-Agent": "Mozilla/5.0"},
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

    def _parse_duty_page(self, page_text: str) -> Dict[str, Any]:
        bcd_rate: Optional[str] = None
        aidc_rate: Optional[str] = None
        swc_rate: Optional[str] = None
        igst_rate: Optional[str] = None
        total_duty: Optional[str] = None
        description: Optional[str] = None
        ccr_notes: Optional[str] = None
        notifications: List[str] = []

        for line in page_text.splitlines():
            clean = line.strip()
            if not clean:
                continue
            if clean.startswith("DESCRIPTION FOR CTH:"):
                description = clean.replace("DESCRIPTION FOR CTH:", "").strip()
            elif clean.startswith("Basic Customs Duty(BCD)"):
                m = re.search(r"([0-9]+(?:\.[0-9]+)?)", clean)
                if m:
                    bcd_rate = f"{m.group(1)}%"
            elif clean.startswith("Customs AIDC"):
                m = re.search(r"([0-9]+(?:\.[0-9]+)?)", clean)
                if m:
                    aidc_rate = f"{m.group(1)}%"
            elif clean.startswith("Social Welfare Surcharge"):
                m = re.search(r"([0-9]+(?:\.[0-9]+)?)", clean)
                if m:
                    swc_rate = f"{m.group(1)}%"
            elif clean.startswith("Total Duty"):
                m = re.search(r"([0-9]+(?:\.[0-9]+)?)", clean)
                if m:
                    total_duty = f"{m.group(1)}%"
            elif clean.startswith("Compulsory compliance Requirements"):
                ccr_notes = clean[:600]
            elif re.fullmatch(r"\d{3}/\d{4}(?:-[A-Za-z0-9()]+)?", clean):
                if len(notifications) < 15 and clean not in notifications:
                    notifications.append(clean)

        # IGST appears on line after "GST Duty" notification list as standalone number like "18"
        gst_block = re.search(r"GST Duty.*?(\b\d{1,2}(?:\.\d+)?)\s*\n\s*Compensation Cess", page_text, re.S)
        if gst_block:
            igst_rate = f"{gst_block.group(1)}%"

        return {
            "description": description,
            "bcd_rate": bcd_rate,
            "aidc_rate": aidc_rate,
            "swc_rate": swc_rate,
            "igst_rate": igst_rate,
            "total_duty": total_duty,
            "notifications": notifications,
            "ccr_notes": ccr_notes,
        }

    def _fallback_manual_documents(self, hs_digits: str, exp_iso2: Optional[str], now: datetime) -> List[Dict[str, Any]]:
        raw_dir = DATA_DIR / "raw" / "india"
        if not raw_dir.exists():
            return []
        records: List[Dict[str, Any]] = []
        for fpath in sorted(raw_dir.glob("*")):
            if fpath.suffix.lower() not in {".csv", ".xlsx", ".xls"}:
                continue
            sheets = extract_tabular_file(fpath)
            for _sheet, rows in sheets.items():
                for row in rows:
                    row_hs = re.sub(r"[^0-9]", "", str(row.get("hs_code") or row.get("cth") or ""))
                    if row_hs and row_hs.startswith(hs_digits[:6]):
                        records.append(
                            {
                                "importing_country": "IN",
                                "exporting_country": exp_iso2,
                                "country_of_origin": exp_iso2,
                                "hs_code": row_hs,
                                "hs_nomenclature_version": "ITC(HS) 2022",
                                "product_description": row.get("product_description") or row.get("description") or f"CTH {row_hs}",
                                "duty_type": row.get("duty_type") or "MFN_DUTY",
                                "duty_scope": row.get("duty_scope") or "IMPORT",
                                "tariff_basis": "APPLIED",
                                "mfn_rate_raw": row.get("mfn_rate") or row.get("bcd_rate"),
                                "preferential_rate_raw": row.get("preferential_rate"),
                                "additional_duties_or_measures": [],
                                "effective_from": row.get("effective_from") or None,
                                "retrieved_at": now,
                                "source_id": self.source_id,
                                "source_name": f"India CBIC/DGFT Official Import ({fpath.name})",
                                "source_url": "https://www.cbic.gov.in/",
                                "source_document": fpath.name,
                                "retrieval_method": "manual_import",
                                "verification_status": "MANUALLY_IMPORTED",
                                "notes": "Loaded from local official document fallback because live ICEGATE portal was unavailable.",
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
        cth_query = hs_norm.digits[:8]

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=self.settings.PLAYWRIGHT_HEADLESS)
                context = browser.new_context(viewport={"width": 1366, "height": 900})
                page = context.new_page()
                page.set_default_timeout(self.settings.PLAYWRIGHT_TIMEOUT_MS)

                captured_desc_json: Optional[Dict[str, Any]] = None

                def _on_response(response):
                    nonlocal captured_desc_json
                    if "Desc_details" in response.url and "Notes" not in response.url and response.status == 200:
                        try:
                            captured_desc_json = response.json()
                        except Exception:
                            pass

                page.on("response", _on_response)
                page.goto(self.official_url, wait_until="domcontentloaded")

                body_text = page.inner_text("body")
                block = detect_access_block(body_text, page.title())
                if block:
                    browser.close()
                    return CollectorResult(
                        source_id=self.source_id,
                        source_name=self.source_name,
                        country=self.country_code,
                        success=False,
                        status="BLOCKED_OR_RESTRICTED",
                        error_message=block,
                        retrieved_at=now,
                    )

                page.locator("input[name=cth]").fill(cth_query)
                if exp_iso2 and exp_iso2 in ICEGATE_COUNTRY_OPTION_MAP:
                    try:
                        page.locator("select[name=cntrycd]").select_option(ICEGATE_COUNTRY_OPTION_MAP[exp_iso2])
                    except Exception:
                        pass

                page.click("#submitbutton")
                page.wait_for_selector("#tmptest1 .row.rowh", timeout=20000)

                rows = page.locator("#tmptest1 .row.rowh")
                target_idx = 0
                matched_itc_row = None
                for i in range(rows.count()):
                    txt = rows.nth(i).inner_text()
                    if txt.strip().startswith(cth_query[:6]):
                        target_idx = i
                        if txt.strip().startswith(cth_query):
                            break

                rows.nth(target_idx).click()
                page.wait_for_load_state("networkidle", timeout=20000)
                page.wait_for_timeout(2000)

                duty_text = page.inner_text("body")
                final_url = page.url
                browser.close()

            parsed = self._parse_duty_page(duty_text)
            if captured_desc_json and isinstance(captured_desc_json.get("rsAllCth"), list):
                for item in captured_desc_json["rsAllCth"]:
                    if str(item.get("itc_code", "")).startswith(cth_query[:6]) and len(str(item.get("itc_code", ""))) == 8:
                        matched_itc_row = item
                        if str(item.get("itc_code")) == cth_query:
                            break

            resolved_hs = (matched_itc_row or {}).get("itc_code") or cth_query
            desc = parsed["description"] or (matched_itc_row or {}).get("itc_desc") or f"India ITC(HS) {resolved_hs}"
            bcd_raw = parsed["bcd_rate"] or (
                f"{matched_itc_row['rta']}%" if matched_itc_row and matched_itc_row.get("rta") is not None else None
            )

            additional_measures: List[Dict[str, Any]] = []
            if parsed["aidc_rate"]:
                additional_measures.append({"measure_type": "Customs AIDC", "rate_text": parsed["aidc_rate"]})
            if parsed["swc_rate"]:
                additional_measures.append(
                    {"measure_type": "Social Welfare Surcharge (SWS on BCD)", "rate_text": parsed["swc_rate"]}
                )
            if parsed["igst_rate"]:
                additional_measures.append({"measure_type": "IGST (GST Duty)", "rate_text": parsed["igst_rate"]})
            if parsed["total_duty"]:
                additional_measures.append(
                    {
                        "measure_type": "ICEGATE Effective Total Duty Calculator (BCD+SWS+AIDC+IGST)",
                        "rate_text": parsed["total_duty"],
                        "notes": "Computed by ICEGATE portal; exemption notifications may alter effective duty.",
                    }
                )
            if matched_itc_row and matched_itc_row.get("itchs_policy"):
                additional_measures.append(
                    {"measure_type": "ITC(HS) Import Policy", "rate_text": matched_itc_row["itchs_policy"]}
                )
            if parsed["notifications"]:
                additional_measures.append(
                    {
                        "measure_type": "Applicable Customs Notifications (Sample)",
                        "rate_text": ", ".join(parsed["notifications"][:8]),
                    }
                )

            doc_hash = hashlib.sha256(duty_text.encode("utf-8", errors="ignore")).hexdigest()
            records = [
                {
                    "importing_country": "IN",
                    "exporting_country": exp_iso2,
                    "country_of_origin": exp_iso2,
                    "hs_code": str(resolved_hs),
                    "hs_nomenclature_version": "India Customs Tariff / ITC(HS)",
                    "product_description": desc,
                    "duty_type": "MFN_DUTY",
                    "duty_scope": "IMPORT",
                    "tariff_basis": "APPLIED",
                    "mfn_rate_raw": bcd_raw,
                    "preferential_rate_raw": None,
                    "vat_or_gst_rate_raw": parsed["igst_rate"],
                    "currency_or_unit_if_applicable": (matched_itc_row or {}).get("uqc") or "%",
                    "additional_duties_or_measures": additional_measures,
                    "agreement_id": None,
                    "effective_from": None,
                    "retrieved_at": now,
                    "source_id": self.source_id,
                    "source_organization": "Central Board of Indirect Taxes and Customs (CBIC)",
                    "source_name": self.source_name,
                    "source_url": final_url or self.official_url,
                    "source_document": "ICEGATE I4C Structure-of-Duty-for-selected-Tariff",
                    "source_version": "Live ICEGATE Query",
                    "retrieval_method": "playwright_browser",
                    "verification_status": "LIVE_RETRIEVED",
                    "notes": parsed["ccr_notes"] or "Extracted live via Playwright browser automation from ICEGATE.",
                }
            ]

            return CollectorResult(
                source_id=self.source_id,
                source_name=self.source_name,
                country=self.country_code,
                success=True,
                records=records,
                retrieval_method="playwright_browser",
                status="CURRENT",
                document_hash=doc_hash,
                source_version="ICEGATE Live",
                retrieved_at=now,
            )
        except Exception as exc:
            # Try manual official document fallback if live ICEGATE fails
            fallback_recs = self._fallback_manual_documents(hs_norm.digits, exp_iso2, now)
            if fallback_recs:
                return CollectorResult(
                    source_id=self.source_id,
                    source_name=self.source_name,
                    country=self.country_code,
                    success=True,
                    records=fallback_recs,
                    retrieval_method="manual_import",
                    status="STALE",
                    error_message=f"Live ICEGATE lookup failed ({exc}); served manually imported official CBIC/DGFT records.",
                    retrieved_at=now,
                )
            return CollectorResult(
                source_id=self.source_id,
                source_name=self.source_name,
                country=self.country_code,
                success=False,
                status="FAILED",
                error_message=f"ICEGATE Playwright extraction error: {exc}",
                retrieved_at=now,
            )


IndiaICEGATEConnector = IndiaIcegateCollector
