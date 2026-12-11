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
        "title": "UK-India CETA Collection Page",
        "url": "https://www.gov.uk/government/collections/comprehensive-economic-and-trade-agreement-between-the-united-kingdom-and-india",
        "filename": "collection.html",
        "kind": "html",
    },
    {
        "doc_id": "uk_india_ceta_chapter2",
        "title": "UK-India CETA Chapter 2 — Trade in Goods",
        "url": "https://www.gov.uk/government/publications/uk-india-ceta-chapter-2-trade-in-goods",
        "filename": "chapter2_page.html",
        "kind": "html",
    },
    {
        "doc_id": "uk_india_ceta_chapter3",
        "title": "UK-India CETA Chapter 3 — Rules of Origin",
        "url": "https://www.gov.uk/government/publications/uk-india-ceta-chapter-3-rules-of-origin",
        "filename": "chapter3_page.html",
        "kind": "html",
    },
    {
        "doc_id": "uk_india_ceta_annex3a",
        "title": "UK-India CETA Annex 3A — Product-Specific Rules of Origin",
        "url": "https://assets.publishing.service.gov.uk/media/687e5e378adf4250705c96db/uk_india_ceta_annex3a_product_specific_rules_of_origin.pdf",
        "filename": "uk_india_ceta_annex3a_product_specific_rules_of_origin.pdf",
        "kind": "pdf",
    },
    {
        "doc_id": "uk_india_ceta_annex2a",
        "title": "UK-India CETA Annex 2A — Schedules of Tariff Commitments for Goods",
        "url": "https://assets.publishing.service.gov.uk/media/687f692d92957f2ec567c6ad/uk_india_ceta_annex2a_schedules_tariff_commitments_for_goods.pdf",
        "filename": "uk_india_ceta_annex2a_schedules_tariff_commitments_for_goods.pdf",
        "kind": "pdf",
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
