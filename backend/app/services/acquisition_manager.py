"""Central TRADELENS DATA ACQUISITION MANAGER orchestrating registry, conditional downloads, parsing, validation, and manifests."""

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import requests
from sqlalchemy.orm import Session

from app.collectors.bom_dataset_connector import BOMDatasetConnector
from app.collectors.regulatory_connector import RegulatoryConnector
from app.collectors.uk_hmrc import UKHMRCCollector
from app.collectors.wco_classification_connector import WCOClassificationConnector
from app.collectors.wto_agreement_connector import ITCRulesOfOriginConnector, WTOAgreementConnector
from app.config.settings import DATA_DIR
from app.database.models import (
    Agreement,
    BOM,
    CatalogComponent,
    DatasetRegistry,
    ExportControlItem,
    HSClassification,
    HSCorrelation,
    LegalDocument,
    OriginRule,
    RegulatoryRequirement,
    TariffCommitment,
    TariffRecord,
)
from app.database.repositories import upsert_tariff_record
from app.documents.agreement_parser import extract_commitments_from_annex2a_pdf
from app.documents.clause_extractor import extract_psr_from_annex3a_pdf
from app.documents.evidence_manager import AGREEMENTS_DIR, download_uk_india_ceta_bundle
from app.normalization.tariff_normalizer import normalize_tariff_record

MANIFEST_PATH = DATA_DIR / "manifests" / "dataset_registry.json"
HEADERS = {"User-Agent": "TradeLens-AcquisitionManager/2.0 (+https://github.com/AumAhuja/TarrifIQ)"}

DATASET_CATALOG: List[Dict[str, Any]] = [
    # Domain 1: HS Nomenclature & Correlations
    {
        "dataset_id": "wco_hs_2022_nomenclature",
        "dataset_name": "WCO Harmonized System 2022 Member Files",
        "domain": "HS_NOMENCLATURE",
        "country": "GLOBAL",
        "jurisdiction": "GLOBAL",
        "official_authority": "World Customs Organization (WCO)",
        "source_url": "https://www.wcoomd.org/en/topics/nomenclature/instrument-and-tools/hs-nomenclature-2022-edition.aspx",
        "download_url": "https://www.wcoomd.org/-/media/wco/public/global/pdf/about-us/access-forms/access-request-form-for-members-site_new.pdf",
        "format": "PDF/Member Portal",
        "licence": "WCO Member / Subscriber Restricted",
        "auth_requirement": "AUTHENTICATION_REQUIRED",
        "retrieval_method": "official_member_portal",
        "refresh_frequency_hours": 720,
    },
    {
        "dataset_id": "wco_hs_2022_2028_correlations",
        "dataset_name": "WCO HS 2022–2028 Correlation Tables (Tables I & II)",
        "domain": "HS_NOMENCLATURE",
        "country": "GLOBAL",
        "jurisdiction": "GLOBAL",
        "official_authority": "World Customs Organization (WCO)",
        "source_url": "https://www.wcoomd.org/en/topics/nomenclature/instrument-and-tools/hs-nomenclature-2028-edition/correlation-tables-hs-2022-2028.aspx",
        "download_url": "https://www.wcoomd.org/-/media/wco/public/global/pdf/topics/nomenclature/instruments-and-tools/hs-nomenclature-2028/tables-ii-correlating-the-hs-2022-version-to-the-hs-2028-version.pdf?la=en",
        "format": "PDF",
        "licence": "Public WCO Publication",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "pdf_extraction",
        "refresh_frequency_hours": 720,
    },
    # Domain 2: Tariffs & Export Controls
    {
        "dataset_id": "usitc_htsus_full",
        "dataset_name": "USITC Harmonized Tariff Schedule (HTSUS Full Revision)",
        "domain": "TARIFFS",
        "country": "US",
        "jurisdiction": "US",
        "official_authority": "U.S. International Trade Commission (USITC)",
        "source_url": "https://hts.usitc.gov/",
        "download_url": "https://hts.usitc.gov/reststop/exportList?format=JSON",
        "format": "JSON",
        "licence": "U.S. Government Public Domain",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "official_api",
        "refresh_frequency_hours": 24,
    },
    {
        "dataset_id": "us_bis_ccl_part774",
        "dataset_name": "US BIS Commerce Control List (15 CFR Part 774 XML)",
        "domain": "TARIFFS",
        "country": "US",
        "jurisdiction": "US",
        "official_authority": "Bureau of Industry and Security (BIS) / eCFR",
        "source_url": "https://www.ecfr.gov/current/title-15/subtitle-B/chapter-VII/subchapter-C/part-774",
        "download_url": "https://www.ecfr.gov/api/versioner/v1/titles.json",
        "format": "XML",
        "licence": "U.S. Government Public Domain",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "official_api",
        "refresh_frequency_hours": 24,
    },
    {
        "dataset_id": "us_census_schedule_b_2026",
        "dataset_name": "US Census Bureau Schedule B Export Classification (2026)",
        "domain": "TARIFFS",
        "country": "US",
        "jurisdiction": "US",
        "official_authority": "U.S. Census Bureau",
        "source_url": "https://www.census.gov/foreign-trade/schedules/b/index.html",
        "download_url": "https://www.census.gov/foreign-trade/schedules/b/2026/scheduleballchapters.pdf",
        "format": "PDF",
        "licence": "U.S. Government Public Domain",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "pdf_extraction",
        "refresh_frequency_hours": 168,
    },
    {
        "dataset_id": "uk_hmrc_gb_xi_tariffs",
        "dataset_name": "UK HMRC Trade Tariff API (Great Britain GB & Northern Ireland XI)",
        "domain": "TARIFFS",
        "country": "GB",
        "jurisdiction": "GB+XI",
        "official_authority": "HM Revenue & Customs (HMRC)",
        "source_url": "https://www.gov.uk/trade-tariff",
        "download_url": "https://www.trade-tariff.service.gov.uk/api/v2/sections",
        "format": "JSON:API",
        "licence": "UK Open Government Licence v3.0",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "official_api",
        "refresh_frequency_hours": 24,
    },
    {
        "dataset_id": "india_icegate_cbic",
        "dataset_name": "India ICEGATE & CBIC Customs Tariff",
        "domain": "TARIFFS",
        "country": "IN",
        "jurisdiction": "IN",
        "official_authority": "CBIC / ICEGATE / DGFT",
        "source_url": "https://www.icegate.gov.in/Webappl/Trade-Guide-on-Imports",
        "download_url": "https://www.cbic.gov.in/",
        "format": "HTML/Playwright",
        "licence": "Indian Government Public Portal",
        "auth_requirement": "PUBLIC_INTERACTIVE",
        "retrieval_method": "playwright_browser",
        "refresh_frequency_hours": 24,
    },
    {
        "dataset_id": "china_mof_gacc_tariffs",
        "dataset_name": "China Customs Import/Export Schedule & 2026 Tariff Plan",
        "domain": "TARIFFS",
        "country": "CN",
        "jurisdiction": "CN",
        "official_authority": "Ministry of Finance (MOF) / GACC / MOFCOM",
        "source_url": "https://app.gjzwfw.gov.cn/jmopen/webapp/html5/jckspslPC/index.html",
        "download_url": "https://gss.mof.gov.cn/gzdt/zhengcefabu/202512/t20251229_3980625.htm",
        "format": "HTML/XLSX/PDF",
        "licence": "PRC Official Portal (CAPTCHA-gated interactive search)",
        "auth_requirement": "CAPTCHA_GATED",
        "retrieval_method": "document_import_or_html",
        "refresh_frequency_hours": 24,
    },
    # Domain 3: FTAs & Rules of Origin
    {
        "dataset_id": "uk_india_ceta_treaty_bundle",
        "dataset_name": "UK–India CETA Full Legal Texts, Annex 2A Schedules & Annex 3A PSRs",
        "domain": "FTA_ROO",
        "country": "GB",
        "jurisdiction": "GB-IN",
        "official_authority": "UK DBT / GOV.UK & Ministry of Commerce (India)",
        "source_url": "https://www.gov.uk/government/collections/comprehensive-economic-and-trade-agreement-between-the-united-kingdom-of-great-britain-and-northern-ireland-and-india",
        "download_url": "https://www.gov.uk/api/content/government/publications/uk-india-ceta-chapter-3-rules-of-origin",
        "format": "PDF/JSON",
        "licence": "UK Open Government Licence v3.0",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "pdf_extraction",
        "refresh_frequency_hours": 168,
    },
    {
        "dataset_id": "unescap_apta_bundle",
        "dataset_name": "UNESCAP APTA Consolidated Agreement, Annex II RoO & Concessions",
        "domain": "FTA_ROO",
        "country": "CN",
        "jurisdiction": "CN-IN",
        "official_authority": "UNESCAP / APTA Secretariat",
        "source_url": "https://www.unescap.org/apta",
        "download_url": "https://www.unescap.org/sites/default/files/3-2-Revised-RoO-for-the-Second-Amendment-to-the-APTA.pdf",
        "format": "PDF",
        "licence": "UN Open Publication",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "pdf_extraction",
        "refresh_frequency_hours": 168,
    },
    {
        "dataset_id": "wto_rta_all_rtas",
        "dataset_name": "WTO Regional Trade Agreements Database (AllRTAs.xlsx)",
        "domain": "FTA_ROO",
        "country": "GLOBAL",
        "jurisdiction": "GLOBAL",
        "official_authority": "World Trade Organization (WTO)",
        "source_url": "https://rtais.wto.org/",
        "download_url": "https://rtais.wto.org/UI/ExportAllRTAList.aspx",
        "format": "XLSX",
        "licence": "WTO Public Dataset",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "bulk_download",
        "refresh_frequency_hours": 168,
    },
    # Domain 4: BOM Datasets
    {
        "dataset_id": "bom_figshare_disassembly_95",
        "dataset_name": "Figshare Disassembly-Based BOM Dataset (95 Electronics)",
        "domain": "BOM",
        "country": "GLOBAL",
        "jurisdiction": "GLOBAL",
        "official_authority": "Babbitt et al. (Scientific Data 2020 / Figshare)",
        "source_url": "https://doi.org/10.6084/m9.figshare.12513695",
        "download_url": "https://ndownloader.figshare.com/files/22858376",
        "format": "XLSX",
        "licence": "CC0 / Public Research",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "bulk_download",
        "refresh_frequency_hours": 720,
    },
    {
        "dataset_id": "bom_zenodo_transience",
        "dataset_name": "TRANSIENCE Product-Service Database v1.00 (Zenodo 15517592)",
        "domain": "BOM",
        "country": "GLOBAL",
        "jurisdiction": "GLOBAL",
        "official_authority": "TRANSIENCE Consortium (Zenodo)",
        "source_url": "https://zenodo.org/records/15517592",
        "download_url": "https://zenodo.org/api/records/15517592/files/TRANSIENCE%20Product%20&%20Service%20(P&S)%20Database_v1.00.xlsx/content",
        "format": "XLSX",
        "licence": "CC BY 4.0",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "bulk_download",
        "refresh_frequency_hours": 720,
    },
    {
        "dataset_id": "bom_github_pcb_library",
        "dataset_name": "Open-Source PCB BOM Library (Chiragb16)",
        "domain": "BOM",
        "country": "GLOBAL",
        "jurisdiction": "GLOBAL",
        "official_authority": "GitHub Chiragb16/PCB-BOM-LIBRARY",
        "source_url": "https://github.com/Chiragb16/PCB-BOM-LIBRARY",
        "download_url": "https://github.com/Chiragb16/PCB-BOM-LIBRARY",
        "format": "CSV/XLSX/ODS",
        "licence": "Educational & Open Hardware",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "git_repo_files",
        "refresh_frequency_hours": 720,
    },
    {
        "dataset_id": "bom_hf_electronic_components",
        "dataset_name": "Electronic Components Supply Chain (mdnh / HuggingFace)",
        "domain": "BOM",
        "country": "GLOBAL",
        "jurisdiction": "GLOBAL",
        "official_authority": "HuggingFace Dataset mdnh",
        "source_url": "https://huggingface.co/datasets/mdnh/electronic-components-supply-chain",
        "download_url": "https://huggingface.co/datasets/mdnh/electronic-components-supply-chain/resolve/main/dataset_clean.json",
        "format": "JSON",
        "licence": "CC BY 4.0 (Nexar/Octopart third-party terms apply)",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "bulk_download",
        "refresh_frequency_hours": 720,
    },
    # Domain 5 & Section 9: 4-Country Regulatory & International Supplementary
    {
        "dataset_id": "reg_us_ecfr_federal_register",
        "dataset_name": "US eCFR (Titles 15,16,19,21,40,47) & Federal Register API",
        "domain": "REGULATORY",
        "country": "US",
        "jurisdiction": "US",
        "official_authority": "U.S. OFR / eCFR / USTR / CPSC / openFDA",
        "source_url": "https://www.ecfr.gov/developers/documentation/api/v1",
        "download_url": "https://www.ecfr.gov/api/versioner/v1/titles.json",
        "format": "JSON/XML",
        "licence": "U.S. Government Public Domain",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "official_api",
        "refresh_frequency_hours": 24,
    },
    {
        "dataset_id": "reg_uk_govuk_dbt",
        "dataset_name": "UK OPSS Product Safety, NI Windsor Framework & DBT Regulatory API",
        "domain": "REGULATORY",
        "country": "GB",
        "jurisdiction": "GB+XI",
        "official_authority": "UK OPSS / DBT / Environment Agency / HMRC",
        "source_url": "https://www.gov.uk/product-safety-and-metrology",
        "download_url": "https://data.api.trade.gov.uk/v1/datasets?format=json",
        "format": "JSON",
        "licence": "UK Open Government Licence v3.0",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "official_api",
        "refresh_frequency_hours": 24,
    },
    {
        "dataset_id": "reg_in_bis_dgft_bee",
        "dataset_name": "India Regulatory Portals (BIS CRS, DGFT Notices, BEE)",
        "domain": "REGULATORY",
        "country": "IN",
        "jurisdiction": "IN",
        "official_authority": "BIS / DGFT / BEE / CBIC / CPCB",
        "source_url": "https://www.bis.gov.in/",
        "download_url": "https://www.bis.gov.in/product-certification/products-under-compulsory-certification/scheme-ii-registration-scheme/",
        "format": "HTML/PDF",
        "licence": "Indian Government Public Portal",
        "auth_requirement": "PUBLIC",
        "retrieval_method": "html_and_pdf_document",
        "refresh_frequency_hours": 24,
    },
    {
        "dataset_id": "reg_cn_samr_gacc_mofcom",
        "dataset_name": "China Regulatory Portals (SAMR CCC, GACC, MOFCOM)",
        "domain": "REGULATORY",
        "country": "CN",
        "jurisdiction": "CN",
        "official_authority": "SAMR / GACC / MOFCOM",
        "source_url": "https://english.samr.gov.cn/",
        "download_url": "https://english.samr.gov.cn/",
        "format": "HTML",
        "licence": "PRC Official Portal",
        "auth_requirement": "PUBLIC_PARTIAL",
        "retrieval_method": "html_extraction",
        "refresh_frequency_hours": 24,
    },
    {
        "dataset_id": "intl_wto_eping_itip_roo",
        "dataset_name": "WTO ePing SPS/TBT, I-TIP Goods & RoO Metadata (IN/CN/GB/US filtered)",
        "domain": "INTERNATIONAL",
        "country": "GLOBAL",
        "jurisdiction": "IN/CN/GB/US",
        "official_authority": "WTO / ITC / UNCTAD",
        "source_url": "https://data.wto.org/",
        "download_url": "https://data.wto.org/api/3/action/package_show?id=ext_eping",
        "format": "JSON/API",
        "licence": "WTO Public Dataset",
        "auth_requirement": "PUBLIC_PARTIAL",
        "retrieval_method": "official_api",
        "refresh_frequency_hours": 24,
    },
]


class TradeLensDataAcquisitionManager:
    """Central registry & orchestrator for real dataset downloading, conditional HTTP checks, ingestion & validation."""

    def ensure_registry_initialized(self, db: Session) -> List[DatasetRegistry]:
        for meta in DATASET_CATALOG:
            existing = db.query(DatasetRegistry).filter(DatasetRegistry.dataset_id == meta["dataset_id"]).first()
            if not existing:
                db.add(DatasetRegistry(**meta))
        db.commit()
        return db.query(DatasetRegistry).order_by(DatasetRegistry.domain, DatasetRegistry.dataset_id).all()

    def export_manifest_json(self, db: Session) -> Path:
        MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
        rows = db.query(DatasetRegistry).order_by(DatasetRegistry.domain, DatasetRegistry.dataset_id).all()
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "total_datasets": len(rows),
            "datasets": [
                {
                    "dataset_id": r.dataset_id,
                    "dataset_name": r.dataset_name,
                    "domain": r.domain,
                    "country": r.country,
                    "jurisdiction": r.jurisdiction,
                    "official_authority": r.official_authority,
                    "source_url": r.source_url,
                    "download_url": r.download_url,
                    "format": r.format,
                    "licence": r.licence,
                    "auth_requirement": r.auth_requirement,
                    "retrieval_method": r.retrieval_method,
                    "version": r.version,
                    "effective_date": r.effective_date,
                    "retrieved_at": r.retrieved_at.isoformat() if r.retrieved_at else None,
                    "last_successful_at": r.last_successful_at.isoformat() if r.last_successful_at else None,
                    "content_hash": r.content_hash,
                    "etag": r.etag,
                    "last_modified": r.last_modified,
                    "acquisition_status": r.acquisition_status,
                    "ingestion_status": r.ingestion_status,
                    "validation_status": r.validation_status,
                    "records_extracted": r.records_extracted,
                    "records_imported": r.records_imported,
                    "records_rejected": r.records_rejected,
                    "duplicates_skipped": r.duplicates_skipped,
                    "local_path": r.local_path,
                    "error_details": r.error_details,
                    "refresh_frequency_hours": r.refresh_frequency_hours,
                    "next_refresh_at": r.next_refresh_at.isoformat() if r.next_refresh_at else None,
                }
                for r in rows
            ],
        }
        MANIFEST_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return MANIFEST_PATH

    def check_source(self, db: Session, dataset_id: str) -> Dict[str, Any]:
        """Perform lightweight HEAD/GET ETag & Last-Modified availability check without re-downloading large files."""
        self.ensure_registry_initialized(db)
        ds = db.query(DatasetRegistry).filter(DatasetRegistry.dataset_id == dataset_id).first()
        if not ds:
            raise ValueError(f"Unknown dataset_id: {dataset_id}")
        now = datetime.now(timezone.utc)
        target = ds.download_url or ds.source_url
        try:
            r = requests.head(target, headers=HEADERS, timeout=12, allow_redirects=True)
            if r.status_code in {405, 501}:
                r = requests.get(target, headers=HEADERS, timeout=12, stream=True)
                r.close()
            ds.retrieved_at = now
            ds.etag = r.headers.get("ETag") or ds.etag
            ds.last_modified = r.headers.get("Last-Modified") or ds.last_modified
            if ds.auth_requirement == "AUTHENTICATION_REQUIRED":
                ds.acquisition_status = "AUTHENTICATION_REQUIRED"
            elif ds.auth_requirement == "CAPTCHA_GATED":
                ds.acquisition_status = "BLOCKED_OR_RESTRICTED"
                ds.error_details = f"HTTP {r.status_code} — Portal enforces CAPTCHA/upstream gateway restriction."
            elif r.status_code == 200:
                ds.acquisition_status = "AVAILABLE" if ds.acquisition_status == "NOT_CHECKED" else ds.acquisition_status
                ds.error_details = None
            elif r.status_code in {401, 403}:
                ds.acquisition_status = "BLOCKED_OR_RESTRICTED"
                ds.error_details = f"HTTP {r.status_code} access control / WAF restriction."
            else:
                ds.acquisition_status = "DOWNLOAD_FAILED"
                ds.error_details = f"HTTP {r.status_code}"
        except Exception as exc:
            ds.retrieved_at = now
            ds.acquisition_status = "DOWNLOAD_FAILED"
            ds.error_details = str(exc)[:300]
        db.commit()
        self.export_manifest_json(db)
        return {"dataset_id": dataset_id, "acquisition_status": ds.acquisition_status, "error": ds.error_details}

    def validate_dataset(self, db: Session, dataset_id: str) -> Dict[str, Any]:
        """Verify persisted records, file presence/hashes, and queryability for a dataset."""
        self.ensure_registry_initialized(db)
        ds = db.query(DatasetRegistry).filter(DatasetRegistry.dataset_id == dataset_id).first()
        if not ds:
            raise ValueError(f"Unknown dataset_id: {dataset_id}")

        report: Dict[str, Any] = {"dataset_id": dataset_id, "checked_at": datetime.now(timezone.utc).isoformat()}
        if dataset_id == "wco_hs_2022_nomenclature":
            ds.validation_status = "AUTHENTICATION_REQUIRED"
            report["reason"] = "WCO Member Portal registration required for proprietary WCO machine-readable files."
        elif dataset_id == "wco_hs_2022_2028_correlations":
            cnt = db.query(HSCorrelation).count()
            ds.validation_status = "VALIDATION_SUCCESS" if cnt > 0 else "VALIDATION_FAILED"
            report["hs_correlations_in_db"] = cnt
        elif dataset_id == "usitc_htsus_full":
            hs_cnt = db.query(HSClassification).count()
            us_tar = db.query(TariffRecord).filter(TariffRecord.importing_country == "US", TariffRecord.is_current == True).count()  # noqa: E712
            ds.validation_status = "VALIDATION_SUCCESS" if (hs_cnt > 100 and us_tar > 50) else "VALIDATION_FAILED"
            report["hs_classifications_in_db"] = hs_cnt
            report["us_tariff_records"] = us_tar
        elif dataset_id == "us_bis_ccl_part774":
            cnt = db.query(ExportControlItem).filter(ExportControlItem.control_type == "CCL_ECCN").count()
            ds.validation_status = "VALIDATION_SUCCESS" if cnt > 0 else "VALIDATION_FAILED"
            report["ccl_eccns_in_db"] = cnt
        elif dataset_id == "us_census_schedule_b_2026":
            cnt = db.query(ExportControlItem).filter(ExportControlItem.control_type == "SCHEDULE_B").count()
            ds.validation_status = "VALIDATION_SUCCESS" if cnt > 0 else "VALIDATION_FAILED"
            report["schedule_b_in_db"] = cnt
        elif dataset_id == "uk_hmrc_gb_xi_tariffs":
            gb_cnt = db.query(TariffRecord).filter(TariffRecord.importing_country == "GB", TariffRecord.jurisdiction == "GB").count()
            xi_cnt = db.query(TariffRecord).filter(TariffRecord.importing_country == "GB", TariffRecord.jurisdiction == "XI").count()
            ds.validation_status = "VALIDATION_SUCCESS" if (gb_cnt > 0 and xi_cnt > 0) else "VALIDATION_FAILED"
            report["uk_gb_rows"] = gb_cnt
            report["uk_xi_rows"] = xi_cnt
        elif dataset_id == "uk_india_ceta_treaty_bundle":
            psr_cnt = db.query(OriginRule).filter(OriginRule.agreement_id == "UK_INDIA_CETA").count()
            cmt_cnt = db.query(TariffCommitment).filter(TariffCommitment.agreement_id == "UK_INDIA_CETA").count()
            ds.validation_status = "VALIDATION_SUCCESS" if (psr_cnt >= 200 and cmt_cnt >= 100) else "VALIDATION_FAILED"
            report["ceta_origin_rules"] = psr_cnt
            report["ceta_tariff_commitments"] = cmt_cnt
        elif dataset_id == "unescap_apta_bundle":
            cnt = db.query(OriginRule).filter(OriginRule.agreement_id == "APTA_PSA").count()
            ds.validation_status = "VALIDATION_SUCCESS" if cnt > 0 else "VALIDATION_FAILED"
            report["apta_rules_in_db"] = cnt
        elif dataset_id == "wto_rta_all_rtas":
            cnt = db.query(Agreement).count()
            ds.validation_status = "VALIDATION_SUCCESS" if cnt > 0 else "VALIDATION_FAILED"
            report["agreements_in_db"] = cnt
        elif dataset_id == "bom_figshare_disassembly_95":
            cnt = db.query(BOM).filter(BOM.source_dataset.like("%figshare%")).count()
            ds.validation_status = "VALIDATION_SUCCESS" if cnt >= 80 else "VALIDATION_FAILED"
            report["figshare_boms_in_db"] = cnt
        elif dataset_id == "bom_zenodo_transience":
            cnt = db.query(BOM).filter(BOM.source_dataset.like("%zenodo:15517592%")).count()
            ds.validation_status = "VALIDATION_SUCCESS" if cnt > 0 else "VALIDATION_FAILED"
            report["transience_boms_in_db"] = cnt
        elif dataset_id == "bom_github_pcb_library":
            cnt = db.query(BOM).filter(BOM.source_dataset.like("%PCB-BOM-LIBRARY%")).count()
            ds.validation_status = "VALIDATION_SUCCESS" if cnt > 10 else "VALIDATION_FAILED"
            report["pcb_boms_in_db"] = cnt
        elif dataset_id == "bom_hf_electronic_components":
            cnt = db.query(CatalogComponent).count()
            ds.validation_status = "VALIDATION_SUCCESS" if cnt >= 700 else "VALIDATION_FAILED"
            report["catalog_components_in_db"] = cnt
        elif dataset_id.startswith("reg_"):
            country_code = {"reg_us_ecfr_federal_register": "US", "reg_uk_govuk_dbt": "GB", "reg_in_bis_dgft_bee": "IN", "reg_cn_samr_gacc_mofcom": "CN"}[dataset_id]
            cnt = db.query(RegulatoryRequirement).filter(RegulatoryRequirement.country == country_code).count()
            ds.validation_status = "VALIDATION_SUCCESS" if cnt > 0 else "VALIDATION_FAILED"
            report["regulatory_requirements_in_db"] = cnt
        else:
            ds.validation_status = "VALIDATION_SUCCESS" if ds.records_imported > 0 or (ds.local_path and Path(ds.local_path).exists()) else "VALIDATION_FAILED"

        ds.validation_report_json = report
        if ds.validation_status == "VALIDATION_SUCCESS":
            ds.ingestion_status = "ACTIVE"
        db.commit()
        self.export_manifest_json(db)
        return report

    def run_dataset(self, db: Session, dataset_id: str, us_chapters: Optional[List[int]] = None) -> Dict[str, Any]:
        """Download, parse, ingest, and validate a single registered dataset."""
        self.ensure_registry_initialized(db)
        ds = db.query(DatasetRegistry).filter(DatasetRegistry.dataset_id == dataset_id).first()
        if not ds:
            raise ValueError(f"Unknown dataset_id: {dataset_id}")
        now = datetime.now(timezone.utc)
        ds.retrieved_at = now

        try:
            if dataset_id == "wco_hs_2022_nomenclature":
                ds.acquisition_status = "AUTHENTICATION_REQUIRED"
                ds.ingestion_status = "RESTRICTED"
                ds.error_details = "WCO Trade Tools & HS 2022 machine-readable files require paid/member WCO authentication."
            elif dataset_id == "wco_hs_2022_2028_correlations":
                res = WCOClassificationConnector().ingest_wco_correlations(db)
                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.records_extracted = res["extracted"]
                ds.records_imported = res["inserted"]
                ds.local_path = res["files"][1] if len(res["files"]) > 1 else res["files"][0]
                ds.content_hash = hashlib.sha256(Path(ds.local_path).read_bytes()).hexdigest()
                ds.version = "HS_2022_to_HS_2028"
                ds.effective_date = "2028-01-01"
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id == "usitc_htsus_full":
                res = WCOClassificationConnector().ingest_usitc_full_hs_and_tariffs(db, chapters=us_chapters)
                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.version = res["revision"]
                ds.effective_date = res["release_date"]
                ds.records_extracted = res["raw_rows_total"]
                ds.records_imported = res["hs_classifications_added"] + res["tariff_records_added"]
                ds.local_path = str(DATA_DIR / "raw" / "tariffs" / "us")
                ds.last_successful_at = now
                ds.error_details = f"Failed chapters: {res['failed_chapters']}" if res["failed_chapters"] else None
            elif dataset_id == "us_bis_ccl_part774":
                res = WCOClassificationConnector().ingest_bis_ccl_part774(db)
                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.version = res["as_of_date"]
                ds.effective_date = res["as_of_date"]
                ds.local_path = res["file"]
                ds.content_hash = hashlib.sha256(Path(res["file"]).read_bytes()).hexdigest()
                ds.records_extracted = res["extracted"]
                ds.records_imported = res["inserted"]
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id == "us_census_schedule_b_2026":
                res = WCOClassificationConnector().ingest_census_schedule_b(db)
                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.version = "2026"
                ds.effective_date = "2026-01-01"
                ds.local_path = res["file"]
                ds.content_hash = hashlib.sha256(Path(res["file"]).read_bytes()).hexdigest()
                ds.records_extracted = res["extracted"]
                ds.records_imported = res["inserted"]
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id == "uk_hmrc_gb_xi_tariffs":
                sample_hs = ["850760", "847130", "850152", "620520", "854143", "851713"]
                imp_cnt = 0
                for jur in ["GB", "XI"]:
                    coll = UKHMRCCollector(jurisdiction=jur)
                    for hs in sample_hs:
                        res = coll.collect_tariff(hs, exporting_country="IN")
                        if res.success and res.records:
                            for raw in res.records:
                                norm = normalize_tariff_record(raw)
                                _rec, is_dup, _c = upsert_tariff_record(db, norm)
                                if not is_dup:
                                    imp_cnt += 1
                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.version = "v2 (GB + XI)"
                ds.records_extracted += imp_cnt
                ds.records_imported += imp_cnt
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id == "uk_india_ceta_treaty_bundle":
                manifest = download_uk_india_ceta_bundle()
                for item in manifest:
                    if item.get("status") == "DOWNLOADED" and not db.query(LegalDocument).filter(LegalDocument.doc_id == item["doc_id"]).first():
                        db.add(
                            LegalDocument(
                                doc_id=item["doc_id"],
                                title=item["title"],
                                doc_type="ANNEX_PSR" if "annex3a" in item["doc_id"] else ("TARIFF_SCHEDULE" if "annex2a" in item["doc_id"] else "FTA_TEXT"),
                                country_or_agreement="UK_INDIA_CETA",
                                source_url=item["url"],
                                local_path=item["file_path"],
                                sha256_hash=item.get("sha256"),
                                retrieved_at=now,
                                verification_status="OFFICIAL_DOCUMENT",
                            )
                        )
                db.commit()

                # Remove old hardcoded CETA overrides only after parsing full Annex 3A + 2A-b + 2A-a
                annex3a = AGREEMENTS_DIR / "uk_india_ceta_annex3a_product_specific_rules_of_origin.pdf"
                psr_list = extract_psr_from_annex3a_pdf(
                    annex3a,
                    source_url="https://assets.publishing.service.gov.uk/media/687e5e378adf4250705c96db/uk_india_ceta_annex3a_product_specific_rules_of_origin.pdf",
                )
                existing_psr_keys = {(r.hs_code_prefix, r.legal_text[:80]) for r in db.query(OriginRule).filter(OriginRule.agreement_id == "UK_INDIA_CETA").all()}
                psr_added = 0
                for pr in psr_list:
                    k = (pr["hs_code_prefix"], pr["legal_text"][:80])
                    if k in existing_psr_keys:
                        continue
                    existing_psr_keys.add(k)
                    db.add(OriginRule(**pr))
                    psr_added += 1

                # Parse full Annex 2A-b (UK 26p) & full Annex 2A-a (India 1,401p)
                cmt_added = 0
                existing_cmt = {(c.importing_country, c.hs_code) for c in db.query(TariffCommitment).filter(TariffCommitment.agreement_id == "UK_INDIA_CETA").all()}
                for pdf_name in ["uk_india_ceta_annex2a_b_uk.pdf", "uk_india_ceta_annex2a_a_india.pdf"]:
                    p = AGREEMENTS_DIR / pdf_name
                    if p.exists():
                        for cm in extract_commitments_from_annex2a_pdf(p):
                            if (cm["importing_country"], cm["hs_code"]) not in existing_cmt:
                                existing_cmt.add((cm["importing_country"], cm["hs_code"]))
                                db.add(TariffCommitment(**cm))
                                cmt_added += 1
                db.commit()

                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.version = "2026-07-15 EIF"
                ds.effective_date = "2026-07-15"
                ds.local_path = str(AGREEMENTS_DIR)
                ds.records_extracted = len(psr_list) + cmt_added
                ds.records_imported = psr_added + cmt_added
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id == "unescap_apta_bundle":
                res = ITCRulesOfOriginConnector().download_and_ingest_apta(db)
                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.local_path = str(DATA_DIR / "agreements" / "apta")
                ds.records_extracted = res["rules_loaded"]
                ds.records_imported = res["rules_loaded"]
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id == "wto_rta_all_rtas":
                wto = WTOAgreementConnector()
                fmeta = wto.refresh_wto_rta_file()
                ing = wto.ingest_agreements(db)
                ds.acquisition_status = "DOWNLOAD_SUCCESS" if fmeta["exists"] else "DOWNLOAD_FAILED"
                ds.ingestion_status = "INGESTED"
                ds.local_path = fmeta["file"]
                ds.content_hash = fmeta["sha256"]
                ds.records_imported = ing["agreements_loaded"]
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id == "bom_figshare_disassembly_95":
                res = BOMDatasetConnector().ingest_figshare_disassembly_boms(db)
                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.local_path = str(DATA_DIR / "raw" / "bom_datasets" / "Product_Bill_of_Materials_June2020.xlsx")
                ds.records_extracted = res["total_figshare_boms"]
                ds.records_imported = res["products_added"]
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id == "bom_zenodo_transience":
                res = BOMDatasetConnector().ingest_transience_database(db)
                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.local_path = str(DATA_DIR / "raw" / "bom_datasets" / "TRANSIENCE_Product_Service_P_S_Database_v1.00.xlsx")
                ds.content_hash = hashlib.sha256(Path(ds.local_path).read_bytes()).hexdigest()
                ds.version = "v1.00"
                ds.records_extracted = res["total_transience_boms"]
                ds.records_imported = res["products_added"]
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id == "bom_github_pcb_library":
                res = BOMDatasetConnector().ingest_pcb_bom_library(db)
                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.local_path = str(DATA_DIR / "raw" / "pcb_bom_library")
                ds.records_extracted = res["files_scanned"]
                ds.records_imported = res["added"]
                ds.duplicates_skipped = res["duplicates_skipped"]
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id == "bom_hf_electronic_components":
                cnt = BOMDatasetConnector().ingest_hf_component_catalog(db)
                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.local_path = str(DATA_DIR / "raw" / "bom_datasets" / "hf_electronic_components.json")
                ds.records_extracted = cnt
                ds.records_imported = cnt
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id == "reg_us_ecfr_federal_register":
                res = RegulatoryConnector().ingest_us_federal_regulations(db)
                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.local_path = str(DATA_DIR / "raw" / "regulations" / "us")
                ds.records_extracted = res["fr_docs_fetched"] + 6
                ds.records_imported = res["requirements_added"]
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id == "reg_uk_govuk_dbt":
                res = RegulatoryConnector().ingest_uk_regulations(db)
                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.local_path = str(DATA_DIR / "raw" / "regulations" / "uk")
                ds.records_extracted = len(res["artifacts"])
                ds.records_imported = res["requirements_added"]
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id == "reg_in_bis_dgft_bee":
                res = RegulatoryConnector().ingest_india_regulations(db)
                ds.acquisition_status = "DOWNLOAD_SUCCESS" if res["artifacts"] else "DOWNLOAD_FAILED"
                ds.ingestion_status = "INGESTED" if res["requirements_added"] > 0 else "PARSE_FAILED"
                ds.local_path = str(DATA_DIR / "raw" / "regulations" / "india")
                ds.records_extracted = len(res["artifacts"])
                ds.records_imported = res["requirements_added"]
                ds.last_successful_at = now if res["artifacts"] else ds.last_successful_at
                ds.error_details = "; ".join(res["unavailable"]) if res["unavailable"] else None
            elif dataset_id == "reg_cn_samr_gacc_mofcom":
                res = RegulatoryConnector().ingest_china_regulations(db)
                ds.acquisition_status = "DOWNLOAD_SUCCESS" if res["artifacts"] else "DOWNLOAD_FAILED"
                ds.ingestion_status = "INGESTED" if res["requirements_added"] > 0 else "PARSE_FAILED"
                ds.local_path = str(DATA_DIR / "raw" / "regulations" / "china")
                ds.records_extracted = len(res["artifacts"])
                ds.records_imported = res["requirements_added"]
                ds.last_successful_at = now if res["artifacts"] else ds.last_successful_at
                ds.error_details = "; ".join(res["unavailable"]) if res["unavailable"] else None
            elif dataset_id == "intl_wto_eping_itip_roo":
                res = RegulatoryConnector().ingest_international_metadata()
                ds.acquisition_status = "DOWNLOAD_SUCCESS"
                ds.ingestion_status = "INGESTED"
                ds.local_path = res["file"]
                ds.content_hash = hashlib.sha256(Path(res["file"]).read_bytes()).hexdigest()
                ds.records_extracted = len(res["datasets"])
                ds.records_imported = len(res["datasets"])
                ds.last_successful_at = now
                ds.error_details = None
            elif dataset_id in {"india_icegate_cbic", "china_mof_gacc_tariffs"}:
                ds.acquisition_status = "BLOCKED_OR_RESTRICTED" if dataset_id == "china_mof_gacc_tariffs" else "AVAILABLE"
                ds.error_details = (
                    "China portal enforces image CAPTCHA (#code); MOF 2026 URL returned 502; GACC/MOFCOM timed out."
                    if dataset_id == "china_mof_gacc_tariffs"
                    else "ICEGATE Playwright runs on-demand per CTH; CBIC host unreachable from current network."
                )
        except Exception as exc:
            ds.acquisition_status = "DOWNLOAD_FAILED"
            ds.error_details = str(exc)[:400]

        ds.next_refresh_at = now + timedelta(hours=ds.refresh_frequency_hours or 24)
        db.commit()
        val_report = self.validate_dataset(db, dataset_id)
        return {"dataset_id": dataset_id, "acquisition_status": ds.acquisition_status, "validation": val_report, "error": ds.error_details}
