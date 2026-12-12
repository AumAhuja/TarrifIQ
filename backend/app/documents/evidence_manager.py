"""Downloads and tracks official legal documents (PDFs/HTML) with SHA-256 checksums."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
import requests

from app.config.settings import DATA_DIR

AGREEMENTS_DIR = DATA_DIR / "agreements" / "india_uk_ceta"

UK_INDIA_CETA_SOURCES: List[Dict[str, str]] = [
    {
        "doc_id": "uk_india_ceta_collection",
        "title": "UK-India CETA Official Collection Page",
        "url": "https://www.gov.uk/government/collections/comprehensive-economic-and-trade-agreement-between-the-united-kingdom-of-great-britain-and-northern-ireland-and-india",
        "filename": "collection.html",
        "kind": "html",
    },
    {
        "doc_id": "uk_india_ceta_preamble",
        "title": "UK-India CETA Title Page, Table of Contents and Preamble",
        "url": "https://www.gov.uk/api/content/government/publications/uk-india-ceta-title-page-table-of-contents-and-preamble",
        "filename": "preamble_content.json",
        "kind": "govuk_api",
    },
    {
        "doc_id": "uk_india_ceta_chapter2",
        "title": "UK-India CETA Chapter 2 — Trade in Goods (Page)",
        "url": "https://www.gov.uk/government/publications/uk-india-ceta-chapter-2-trade-in-goods",
        "filename": "chapter2_page.html",
        "kind": "html",
    },
    {
        "doc_id": "uk_india_ceta_chapter2_pdf",
        "title": "UK-India CETA Chapter 2 — Trade in Goods (PDF)",
        "url": "https://assets.publishing.service.gov.uk/media/687e518d9914d1f63267c605/uk_india_ceta_chapter_2_trade_in_goods.pdf",
        "filename": "uk_india_ceta_chapter_2_trade_in_goods.pdf",
        "kind": "pdf",
    },
    {
        "doc_id": "uk_india_ceta_chapter3",
        "title": "UK-India CETA Chapter 3 — Rules of Origin (Page)",
        "url": "https://www.gov.uk/government/publications/uk-india-ceta-chapter-3-rules-of-origin",
        "filename": "chapter3_page.html",
        "kind": "html",
    },
    {
        "doc_id": "uk_india_ceta_chapter3_pdf",
        "title": "UK-India CETA Chapter 3 — Rules of Origin (PDF)",
        "url": "https://assets.publishing.service.gov.uk/media/687e58acae8555bab409a070/uk_india_ceta_chapter_3_rules_of_origin.pdf",
        "filename": "uk_india_ceta_chapter_3_rules_of_origin.pdf",
        "kind": "pdf",
    },
    {
        "doc_id": "uk_india_ceta_annex3a",
        "title": "UK-India CETA Annex 3A — Product-Specific Rules of Origin",
        "url": "https://assets.publishing.service.gov.uk/media/687e5e378adf4250705c96db/uk_india_ceta_annex3a_product_specific_rules_of_origin.pdf",
        "filename": "uk_india_ceta_annex3a_product_specific_rules_of_origin.pdf",
        "kind": "pdf",
    },
    {
        "doc_id": "uk_india_ceta_annex3b",
        "title": "UK-India CETA Annex 3B — Origin Declaration Template",
        "url": "https://assets.publishing.service.gov.uk/media/687e5e56791bb4d8c309a068/uk_india_ceta_annex3b_origin_declaration_template.pdf",
        "filename": "uk_india_ceta_annex3b_origin_declaration_template.pdf",
        "kind": "pdf",
    },
    {
        "doc_id": "uk_india_ceta_annex3c",
        "title": "UK-India CETA Annex 3C — Certificate of Origin Template",
        "url": "https://assets.publishing.service.gov.uk/media/687e5e758adf4250705c96dc/uk_india_ceta_annex3C_certificate_of_origin_template.pdf",
        "filename": "uk_india_ceta_annex3C_certificate_of_origin_template.pdf",
        "kind": "pdf",
    },
    {
        "doc_id": "uk_india_ceta_annex3d",
        "title": "UK-India CETA Annex 3D — Framework for Authentication Process",
        "url": "https://assets.publishing.service.gov.uk/media/687e5ea6791bb4d8c309a069/uk_india_ceta_annex3d_framework_for_authentication_process_of_origin_declaration.pdf",
        "filename": "uk_india_ceta_annex3d_framework_for_authentication_process_of_origin_declaration.pdf",
        "kind": "pdf",
    },
    {
        "doc_id": "uk_india_ceta_annex3e",
        "title": "UK-India CETA Annex 3E — Data Protection & Processing",
        "url": "https://assets.publishing.service.gov.uk/media/687e5ec488c74f0fd15c96e0/uk_india_ceta_annex3e_data_protection_and_processing_of_personal_information.pdf",
        "filename": "uk_india_ceta_annex3e_data_protection_and_processing_of_personal_information.pdf",
        "kind": "pdf",
    },
    {
        "doc_id": "uk_india_ceta_modalities",
        "title": "UK-India CETA — Modalities of Authentication Process",
        "url": "https://assets.publishing.service.gov.uk/media/6a561263822fbe6b8245c8ba/modalities-of-the-authentication-process-for-origin-declarations.pdf",
        "filename": "modalities-of-the-authentication-process-for-origin-declarations.pdf",
        "kind": "pdf",
    },
    {
        "doc_id": "uk_india_ceta_annex2a",
        "title": "UK-India CETA Annex 2A — Schedules of Tariff Commitments for Goods",
        "url": "https://assets.publishing.service.gov.uk/media/687f692d92957f2ec567c6ad/uk_india_ceta_annex2a_schedules_tariff_commitments_for_goods.pdf",
        "filename": "uk_india_ceta_annex2a_schedules_tariff_commitments_for_goods.pdf",
        "kind": "pdf",
    },
    {
        "doc_id": "uk_india_ceta_annex2a_a_india",
        "title": "UK-India CETA Appendix 2A-a — Schedule of Tariff Commitments of India",
        "url": "https://assets.publishing.service.gov.uk/media/687f696b8adf4250705c9773/uk_india_ceta_annex2a_a_schedules_tariff_commitments_of_india.pdf",
        "filename": "uk_india_ceta_annex2a_a_india.pdf",
        "kind": "pdf",
    },
    {
        "doc_id": "uk_india_ceta_annex2a_b_uk",
        "title": "UK-India CETA Appendix 2A-b — Schedule of Tariff Commitments of the United Kingdom",
        "url": "https://assets.publishing.service.gov.uk/media/687f69a177a3acd9f4d0e1cc/uk_india_ceta_annex2a_b_schedules_tariff_commitments_of_united_kingdom.pdf",
        "filename": "uk_india_ceta_annex2a_b_uk.pdf",
        "kind": "pdf",
    },
    {
        "doc_id": "uk_india_ceta_chapter6_sps",
        "title": "UK-India CETA Chapter 6 — Sanitary and Phytosanitary Measures",
        "url": "https://www.gov.uk/api/content/government/publications/uk-india-ceta-chapter-6-sanitary-and-phytosanitary-measures",
        "filename": "chapter6_sps_content.json",
        "kind": "govuk_api",
    },
    {
        "doc_id": "uk_india_ceta_chapter7_tbt",
        "title": "UK-India CETA Chapter 7 — Technical Barriers to Trade",
        "url": "https://www.gov.uk/api/content/government/publications/uk-india-ceta-chapter-7-technical-barriers-to-trade",
        "filename": "chapter7_tbt_content.json",
        "kind": "govuk_api",
    },
]


def download_official_file(url: str, dest_path: Path, timeout: int = 30) -> Dict[str, Any]:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    headers = {
        "User-Agent": "TradeLens-DocumentIngestor/1.0 (+https://github.com/tradelens)",
    }
    resp = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True)
    resp.raise_for_status()
    dest_path.write_bytes(resp.content)
    sha256 = hashlib.sha256(resp.content).hexdigest()
    return {
        "url": resp.url,
        "file_path": str(dest_path),
        "size_bytes": len(resp.content),
        "sha256": sha256,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }


def download_uk_india_ceta_bundle(target_dir: Path = AGREEMENTS_DIR) -> List[Dict[str, Any]]:
    target_dir.mkdir(parents=True, exist_ok=True)
    manifest: List[Dict[str, Any]] = []
    for item in UK_INDIA_CETA_SOURCES:
        dest = target_dir / item["filename"]
        try:
            meta = download_official_file(item["url"], dest)
            manifest.append({**item, "status": "DOWNLOADED", **meta})
        except Exception as exc:
            manifest.append({**item, "status": "FAILED", "error": str(exc), "file_path": str(dest)})

    (target_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return manifest
