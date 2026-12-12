"""WCO HS Nomenclature, HS 2022-2028 Correlation Tables, USITC Full HTS, BIS CCL, and Census Schedule B connector."""

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import pymupdf
import requests
from sqlalchemy.orm import Session

from app.config.settings import DATA_DIR
from app.database.models import ExportControlItem, HSClassification, HSCorrelation, HSVersion
from app.database.repositories import upsert_tariff_record
from app.normalization.hs_normalizer import try_normalize_hs_code
from app.normalization.tariff_normalizer import normalize_tariff_record

NOMENCLATURE_RAW_DIR = DATA_DIR / "raw" / "nomenclature"
TARIFF_US_RAW_DIR = DATA_DIR / "raw" / "tariffs" / "us"

WCO_CORRELATION_DOCS = [
    (
        "wco_corr_2028_to_2022",
        "table-i-correlating-the-hs-2028-version-to-the-hs-2022-version.pdf",
        "https://www.wcoomd.org/-/media/wco/public/global/pdf/topics/nomenclature/instruments-and-tools/hs-nomenclature-2028/table-i-correlating-the-hs-2028-version-to-the-hs-2022-version.pdf?la=en",
        "HS_2028",
        "HS_2022",
    ),
    (
        "wco_corr_2022_to_2028",
        "tables-ii-correlating-the-hs-2022-version-to-the-hs-2028-version.pdf",
        "https://www.wcoomd.org/-/media/wco/public/global/pdf/topics/nomenclature/instruments-and-tools/hs-nomenclature-2028/tables-ii-correlating-the-hs-2022-version-to-the-hs-2028-version.pdf?la=en",
        "HS_2022",
        "HS_2028",
    ),
]


class WCOClassificationConnector:
    """Manages WCO international HS versions, 2022-2028 correlations, national extensions, BIS CCL & Schedule B."""

    source_id = "wco_hs_nomenclature"
    source_name = "WCO Harmonized System Nomenclature"
    source_url = "https://www.wcoomd.org/en/topics/nomenclature/instrument-and-tools/hs-nomenclature-2022-edition.aspx"

    def ensure_hs_versions(self, db: Session) -> None:
        versions = [
            {
                "version_code": "HS_2022",
                "label": "WCO Harmonized System 2022 Edition",
                "effective_from": "2022-01-01",
                "effective_to": "2027-12-31",
                "status": "ACTIVE",
                "source_url": self.source_url,
                "notes": "Current international 6-digit HS standard used by IN, CN, GB, US and UK-India CETA.",
            },
            {
                "version_code": "HS_2028",
                "label": "WCO Harmonized System 2028 Edition (Scheduled)",
                "effective_from": "2028-01-01",
                "effective_to": None,
                "status": "SCHEDULED",
                "source_url": "https://www.wcoomd.org/en/topics/nomenclature/instrument-and-tools/hs-nomenclature-2028-edition/correlation-tables-hs-2022-2028.aspx",
                "notes": "Scheduled WCO HS edition effective 1 Jan 2028; correlations loaded from official WCO Table I & II.",
            },
        ]
        for v in versions:
            if not db.query(HSVersion).filter(HSVersion.version_code == v["version_code"]).first():
                db.add(HSVersion(**v))
        db.commit()

    def seed_hs_nomenclature(self, db: Session) -> int:
        """Initialize HS versions without inserting hardcoded synthetic nomenclature."""
        self.ensure_hs_versions(db)
        return 0

    def ingest_wco_correlations(self, db: Session, timeout: int = 25) -> Dict[str, Any]:
        """Download and parse WCO HS 2022 <-> HS 2028 Correlation Table PDFs preserving 1:1, 1:many, many:1, and partial mappings."""
        self.ensure_hs_versions(db)
        NOMENCLATURE_RAW_DIR.mkdir(parents=True, exist_ok=True)
        headers = {"User-Agent": "TradeLens-Acquisition/2.0"}
        raw_rows: List[Dict[str, Any]] = []
        downloaded_files: List[str] = []

        for _doc_id, fname, url, src_ver, tgt_ver in WCO_CORRELATION_DOCS:
            dest = NOMENCLATURE_RAW_DIR / fname
            if not dest.exists() or dest.stat().st_size < 1000:
                resp = requests.get(url, headers=headers, timeout=timeout)
                resp.raise_for_status()
                dest.write_bytes(resp.content)
            downloaded_files.append(str(dest))

            doc = pymupdf.open(str(dest))
            try:
                pair_re = re.compile(r"\b(\d{4}\.\d{2})\b")
                for p_idx in range(len(doc)):
                    text = doc[p_idx].get_text("text") or ""
                    for line in text.splitlines():
                        codes = pair_re.findall(line)
                        if len(codes) >= 2:
                            s_code = codes[0].replace(".", "")
                            t_code = codes[1].replace(".", "")
                            is_partial = "ex" in line.lower()
                            raw_rows.append(
                                {
                                    "source_version": src_ver,
                                    "target_version": tgt_ver,
                                    "source_code": s_code,
                                    "target_code": t_code,
                                    "is_partial": is_partial,
                                    "notes": line.strip()[:300],
                                    "source_url": url,
                                }
                            )
            finally:
                doc.close()

        # Classify 1:1 vs 1:many vs many:1 relationships per source_version->target_version
        src_targets: Dict[tuple, set] = {}
        tgt_sources: Dict[tuple, set] = {}
        for r in raw_rows:
            k_st = (r["source_version"], r["target_version"], r["source_code"])
            k_ts = (r["source_version"], r["target_version"], r["target_code"])
            src_targets.setdefault(k_st, set()).add(r["target_code"])
            tgt_sources.setdefault(k_ts, set()).add(r["source_code"])

        existing = {
            (c.source_version, c.target_version, c.source_code, c.target_code)
            for c in db.query(HSCorrelation).all()
        }
        inserted = 0
        for r in raw_rows:
            key = (r["source_version"], r["target_version"], r["source_code"], r["target_code"])
            if key in existing:
                continue
            existing.add(key)
            n_out = len(src_targets[(r["source_version"], r["target_version"], r["source_code"])])
            n_in = len(tgt_sources[(r["source_version"], r["target_version"], r["target_code"])])
            if n_out > 1 and n_in == 1:
                mtype = "ONE_TO_MANY"
            elif n_in > 1 and n_out == 1:
                mtype = "MANY_TO_ONE"
            elif n_out > 1 or n_in > 1 or r["is_partial"]:
                mtype = "PARTIAL"
            else:
                mtype = "ONE_TO_ONE"

            db.add(
                HSCorrelation(
                    source_version=r["source_version"],
                    target_version=r["target_version"],
                    source_code=r["source_code"],
                    target_code=r["target_code"],
                    mapping_type=mtype,
                    is_partial=r["is_partial"] or mtype != "ONE_TO_ONE",
                    notes=r["notes"],
                    source_url=r["source_url"],
                    verification_status="OFFICIAL_DOCUMENT",
                )
            )
            inserted += 1
        db.commit()
        return {"files": downloaded_files, "extracted": len(raw_rows), "inserted": inserted}

    def ingest_usitc_full_hs_and_tariffs(
        self,
        db: Session,
        chapters: Optional[List[int]] = None,
        timeout: int = 35,
    ) -> Dict[str, Any]:
        """
        Fetch full USITC HTSUS Chapters 01-99 dynamically from latest releaseList,
        storing international 4/6-digit descriptions separate from US 8/10-digit national tariff lines.
        """
        from app.collectors.us_usitc import USITCCollector

        self.ensure_hs_versions(db)
        TARIFF_US_RAW_DIR.mkdir(parents=True, exist_ok=True)
        NOMENCLATURE_RAW_DIR.mkdir(parents=True, exist_ok=True)

        usitc = USITCCollector()
        rev = usitc.get_current_revision()
        rev_name = rev.get("name") or "USITC HTS Current"
        rev_date = rev.get("release_date")

        target_chapters = chapters or [ch for ch in range(1, 98) if ch != 77]
        hs_existing = {
            (row.hs_code, row.hs_version, row.country_code or "")
            for row in db.query(HSClassification).all()
        }

        from concurrent.futures import ThreadPoolExecutor

        def _fetch_ch(ch_num: int):
            ch_str = str(ch_num).zfill(2)
            cache_file = TARIFF_US_RAW_DIR / f"usitc_hts_ch{ch_str}.json"
            if cache_file.exists() and cache_file.stat().st_size > 200:
                return ch_num, json.loads(cache_file.read_text(encoding="utf-8")), None
            try:
                rows = usitc.fetch_hts_chapter(ch_str)
                if rows:
                    cache_file.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
                return ch_num, rows, None
            except Exception as exc:
                return ch_num, [], str(exc)

        all_raw_rows: List[Dict[str, Any]] = []
        hs_added = 0
        tariff_saved = 0
        failed_chapters: List[int] = []
        now = datetime.now(timezone.utc)

        with ThreadPoolExecutor(max_workers=6) as pool:
            fetched_chapters = list(pool.map(_fetch_ch, target_chapters))

        for ch, rows, err in fetched_chapters:
            ch_str = str(ch).zfill(2)
            if err and not rows:
                failed_chapters.append(ch)
                continue

            all_raw_rows.extend(rows)
            for r in rows:
                htsno_raw = str(r.get("htsno") or "").strip()
                digits = re.sub(r"[^0-9]", "", htsno_raw)
                desc = " ".join(str(r.get("description") or "").split()).strip()
                if not digits or not desc or len(digits) < 4:
                    continue

                if len(digits) == 4:
                    key = (digits, "HS_2022", "")
                    if key not in hs_existing:
                        hs_existing.add(key)
                        db.add(
                            HSClassification(
                                hs_code=digits,
                                hs_version="HS_2022",
                                level="HEADING",
                                parent_code=digits[:2],
                                country_code=None,
                                description=desc,
                                source_url="https://hts.usitc.gov/",
                                data_quality_tag="VERIFIED_REAL_DATA",
                            )
                        )
                        hs_added += 1
                elif len(digits) == 6:
                    key = (digits, "HS_2022", "")
                    if key not in hs_existing:
                        hs_existing.add(key)
                        db.add(
                            HSClassification(
                                hs_code=digits,
                                hs_version="HS_2022",
                                level="SUBHEADING",
                                parent_code=digits[:4],
                                country_code=None,
                                description=desc,
                                source_url="https://hts.usitc.gov/",
                                data_quality_tag="VERIFIED_REAL_DATA",
                            )
                        )
                        hs_added += 1
                elif len(digits) >= 8:
                    key_nat = (digits, "HS_2022", "US")
                    if key_nat not in hs_existing:
                        hs_existing.add(key_nat)
                        db.add(
                            HSClassification(
                                hs_code=digits,
                                hs_version="HS_2022",
                                level="NATIONAL",
                                parent_code=digits[:6],
                                country_code="US",
                                description=desc,
                                source_url="https://hts.usitc.gov/",
                                data_quality_tag="VERIFIED_REAL_DATA",
                            )
                        )
                        hs_added += 1

                    # Store rated 8/10-digit MFN tariff records cleanly (separate national tariff schedule)
                    general_rate = (r.get("general") or "").strip()
                    if general_rate:
                        special_txt = (r.get("special") or "").strip() or None
                        add_duties = (r.get("additionalDuties") or "").strip() or None
                        measures = []
                        if special_txt:
                            measures.append({"measure_type": "US HTS Special Programs", "rate_text": special_txt})
                        if add_duties:
                            measures.append({"measure_type": "US Additional Duties / Ch.99", "rate_text": add_duties})

                        raw_rec = {
                            "importing_country": "US",
                            "jurisdiction": "US",
                            "exporting_country": None,
                            "country_of_origin": None,
                            "hs_code": digits,
                            "hs_nomenclature_version": rev_name,
                            "product_description": desc,
                            "duty_type": "MFN_DUTY",
                            "duty_scope": "IMPORT",
                            "tariff_basis": "APPLIED",
                            "mfn_rate_raw": general_rate,
                            "preferential_rate_raw": None,
                            "trade_program": special_txt,
                            "additional_duties_or_measures": measures,
                            "effective_from": rev_date,
                            "retrieved_at": now,
                            "source_id": "us_usitc_hts_api",
                            "source_organization": "U.S. International Trade Commission (USITC)",
                            "source_name": f"USITC HTSUS Bulk Release ({rev_name})",
                            "source_url": f"https://hts.usitc.gov/search?query={htsno_raw}",
                            "source_document": f"usitc_hts_ch{ch_str}.json",
                            "source_version": rev_name,
                            "retrieval_method": "official_api",
                            "verification_status": "LIVE_RETRIEVED",
                            "data_quality_tag": "VERIFIED_REAL_DATA",
                        }
                        norm = normalize_tariff_record(raw_rec)
                        _rec, is_dup, _chg = upsert_tariff_record(db, norm)
                        if not is_dup:
                            tariff_saved += 1

            db.commit()

        return {
            "revision": rev_name,
            "release_date": rev_date,
            "chapters_processed": len(target_chapters) - len(failed_chapters),
            "failed_chapters": failed_chapters,
            "raw_rows_total": len(all_raw_rows),
            "hs_classifications_added": hs_added,
            "tariff_records_added": tariff_saved,
        }

    def ingest_bis_ccl_part774(self, db: Session, timeout: int = 35) -> Dict[str, Any]:
        """Download and parse US BIS Commerce Control List (15 CFR Part 774 XML) via eCFR / govinfo bulkdata."""
        NOMENCLATURE_RAW_DIR.mkdir(parents=True, exist_ok=True)
        titles_resp = requests.get("https://www.ecfr.gov/api/versioner/v1/titles.json", timeout=timeout)
        titles_resp.raise_for_status()
        titles = titles_resp.json().get("titles", [])
        t15 = next((t for t in titles if str(t.get("number")) == "15"), None)
        as_of_date = (t15 or {}).get("latest_issue_date") or datetime.now(timezone.utc).strftime("%Y-%m-%d")

        candidate_urls = [
            (f"us_bis_ccl_part774_{as_of_date}.xml", f"https://www.ecfr.gov/api/versioner/v1/full/{as_of_date}/title-15.xml?part=774"),
            ("us_bis_ccl_part774_2026-12-01.xml", "https://www.ecfr.gov/api/versioner/v1/full/2026-12-01/title-15.xml?part=774"),
            ("us_ecfr_title15_bulk.xml", "https://www.govinfo.gov/bulkdata/ECFR/title-15/ECFR-title15.xml"),
        ]
        dest: Optional[Path] = None
        used_url = candidate_urls[0][1]
        for fname, u in candidate_urls:
            p = NOMENCLATURE_RAW_DIR / fname
            if p.exists() and p.stat().st_size > 10000:
                dest = p
                used_url = u
                break
            try:
                xml_resp = requests.get(u, timeout=max(timeout, 45))
                if xml_resp.status_code == 200 and len(xml_resp.content) > 10000:
                    p.write_bytes(xml_resp.content)
                    dest = p
                    used_url = u
                    break
            except Exception:
                continue
        if dest is None:
            raise RuntimeError("All official eCFR / govinfo Title 15 Part 774 endpoints returned non-200 or empty payload.")

        tree = ET.fromstring(dest.read_bytes())
        eccn_re = re.compile(r"\b([0-9][A-E][0-9]{3})\b")
        seen_codes = {
            row.code
            for row in db.query(ExportControlItem).filter(ExportControlItem.control_type == "CCL_ECCN").all()
        }
        inserted = 0
        extracted = 0

        for elem in tree.iter():
            text_blob = " ".join("".join(elem.itertext()).split())
            if not text_blob or len(text_blob) < 12:
                continue
            m = eccn_re.match(text_blob)
            if not m:
                continue
            code = m.group(1)
            extracted += 1
            if code in seen_codes:
                continue
            seen_codes.add(code)
            reason_match = re.search(r"Reason for Control:\s*([^\.]+)", text_blob, re.I)
            lic_match = re.search(r"License Requirements(.{0,300})", text_blob, re.I)
            db.add(
                ExportControlItem(
                    country_code="US",
                    control_type="CCL_ECCN",
                    code=code,
                    parent_code=f"Cat {code[0]} Group {code[1]}",
                    title=text_blob[:300],
                    description=text_blob[:1500],
                    control_reasons=reason_match.group(1).strip() if reason_match else None,
                    license_requirements=lic_match.group(1).strip() if lic_match else None,
                    effective_from=as_of_date,
                    source_url=used_url,
                    source_document=dest.name,
                    verification_status="OFFICIAL_DOCUMENT",
                )
            )
            inserted += 1
        db.commit()
        return {"as_of_date": as_of_date, "file": str(dest), "extracted": extracted, "inserted": inserted}

    def ingest_census_schedule_b(self, db: Session, timeout: int = 35) -> Dict[str, Any]:
        """Download and parse US Census Bureau Schedule B 2026 PDF separately from import HTSUS."""
        NOMENCLATURE_RAW_DIR.mkdir(parents=True, exist_ok=True)
        url = "https://www.census.gov/foreign-trade/schedules/b/2026/scheduleballchapters.pdf"
        dest = NOMENCLATURE_RAW_DIR / "us_census_schedule_b_2026.pdf"
        if not dest.exists() or dest.stat().st_size < 10000:
            resp = requests.get(url, headers={"User-Agent": "TradeLens/2.0"}, timeout=max(timeout, 60))
            resp.raise_for_status()
            dest.write_bytes(resp.content)

        doc = pymupdf.open(str(dest))
        seen = {
            row.code
            for row in db.query(ExportControlItem).filter(ExportControlItem.control_type == "SCHEDULE_B").all()
        }
        code_re = re.compile(r"\b(\d{4}\.\d{2}\.\d{4})\b")
        inserted = 0
        extracted = 0
        try:
            for p_idx in range(len(doc)):
                txt = doc[p_idx].get_text("text") or ""
                for line in txt.splitlines():
                    m = code_re.search(line)
                    if not m:
                        continue
                    code = m.group(1).replace(".", "")
                    extracted += 1
                    if code in seen:
                        continue
                    seen.add(code)
                    title = line.replace(m.group(1), "").strip(" .:-") or f"Schedule B {m.group(1)}"
                    db.add(
                        ExportControlItem(
                            country_code="US",
                            control_type="SCHEDULE_B",
                            code=code,
                            parent_code=code[:6],
                            title=title[:400],
                            description=line.strip()[:800],
                            effective_from="2026-01-01",
                            source_url=url,
                            source_document=dest.name,
                            verification_status="OFFICIAL_DOCUMENT",
                        )
                    )
                    inserted += 1
        finally:
            doc.close()
        db.commit()
        return {"file": str(dest), "pages": len(pymupdf.open(str(dest))), "extracted": extracted, "inserted": inserted}
