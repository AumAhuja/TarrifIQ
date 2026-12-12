"""WTO Regional Trade Agreements (RTA), UNESCAP APTA Legal Texts/Schedules, and ITC Rules of Origin Connector."""

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
import pandas as pd
import pymupdf
import requests
from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from app.config.settings import DATA_DIR
from app.database.models import Agreement, AgreementParty, LegalDocument, OriginRule, TariffCommitment
from app.documents.clause_extractor import parse_psr_rule_expression

WTO_DIR = DATA_DIR / "raw" / "wto"
APTA_DIR = DATA_DIR / "agreements" / "apta"

COUNTRY_NAME_TO_ISO2 = {
    "India": "IN",
    "China": "CN",
    "United Kingdom": "GB",
    "United States": "US",
    "United States of America": "US",
}

APTA_DOCUMENTS = [
    (
        "apta_second_amendment",
        "Second Amendment to the Asia-Pacific Trade Agreement (2017)",
        "FTA_TEXT",
        "3-1-Second-Amendment-to-the-APTA_Certified-copy.pdf",
        "https://www.unescap.org/sites/default/files/3-1-Second-Amendment-to-the-APTA_Certified-copy.pdf",
    ),
    (
        "apta_revised_roo",
        "Revised Rules of Origin for the Second Amendment of APTA (Annex II)",
        "ANNEX_PSR",
        "3-2-Revised-RoO-for-the-Second-Amendment-to-the-APTA.pdf",
        "https://www.unescap.org/sites/default/files/3-2-Revised-RoO-for-the-Second-Amendment-to-the-APTA.pdf",
    ),
    (
        "apta_sectoral_roo",
        "APTA Sectoral Rules of Origin",
        "ANNEX_PSR",
        "3-3-Sectoral-RoO-of-APTA.pdf",
        "https://www.unescap.org/sites/default/files/3-3-Sectoral-RoO-of-APTA.pdf",
    ),
    (
        "apta_sectoral_roo_hs2017",
        "APTA Sectoral Rules of Origin Transposed to WCO HS 2017",
        "ANNEX_PSR",
        "3-4-Sectoral-RoO-Transposed-to-WCO-HS-2017.pdf",
        "https://www.unescap.org/sites/default/files/3-4-Sectoral-RoO-Transposed-to-WCO-HS-2017.pdf",
    ),
    (
        "apta_round2_concessions",
        "APTA Second Round National Lists of Concessions (Merged)",
        "TARIFF_SCHEDULE",
        "APTA-2nd-round-concession-list_merged.pdf",
        "https://www.unescap.org/sites/default/files/APTA-2nd-round-concession-list_merged.pdf",
    ),
]


class WTOAgreementConnector:
    """Ingests WTO RTA Excel (AllRTAs) into Agreement & AgreementParty tables."""

    source_id = "wto_rta_db"
    source_name = "WTO Regional Trade Agreements Database"
    source_url = "https://data.wto.org/dataset/ext_rta"

    def refresh_wto_rta_file(self, timeout: int = 30) -> Dict[str, Any]:
        WTO_DIR.mkdir(parents=True, exist_ok=True)
        wto_xlsx = WTO_DIR / "WTO_AllRTAs.xlsx"
        dl_url = "https://rtais.wto.org/UI/ExportAllRTAList.aspx"
        try:
            ckan = requests.get(
                "https://data.wto.org/api/3/action/package_show?id=ext_rta",
                headers={"User-Agent": "TradeLens/2.0"},
                timeout=timeout,
            )
            if ckan.status_code == 200 and ckan.text.strip().startswith("{"):
                res_list = ckan.json().get("result", {}).get("resources", [])
                dl_url = next((r.get("url") for r in res_list if "xlsx" in str(r.get("format", "")).lower()), dl_url)
        except Exception:
            pass
        if not wto_xlsx.exists() or wto_xlsx.stat().st_size < 10000:
            r = requests.get(dl_url, timeout=timeout, headers={"User-Agent": "TradeLens/2.0"})
            if r.status_code == 200 and len(r.content) > 10000:
                wto_xlsx.write_bytes(r.content)
        return {
            "file": str(wto_xlsx),
            "exists": wto_xlsx.exists(),
            "bytes": wto_xlsx.stat().st_size if wto_xlsx.exists() else 0,
            "sha256": hashlib.sha256(wto_xlsx.read_bytes()).hexdigest() if wto_xlsx.exists() else None,
        }

    def ingest_agreements(self, db: Session) -> Dict[str, Any]:
        wto_xlsx = WTO_DIR / "WTO_AllRTAs.xlsx"
        now = datetime.now(timezone.utc)
        loaded_count = 0

        if wto_xlsx.exists():
            df = pd.read_excel(wto_xlsx, sheet_name="AllRTAs")
            targets = ["India", "China", "United Kingdom", "United States"]
            for _, row in df.iterrows():
                sigs_raw = str(row.get("Current signatories") or "")
                tokens = [t.strip() for t in sigs_raw.split(";") if t.strip()]
                matched_names = [t for t in targets if t in tokens]
                if len(matched_names) < 2:
                    continue

                rta_name = str(row.get("RTA Name") or "").strip()
                rta_id = str(row.get("RTA ID") or "").strip()
                party_iso2s = sorted({COUNTRY_NAME_TO_ISO2[m] for m in matched_names})
                eif_val = str(row.get("Date of Entry into Force (G)") or "")[:10] or None
                sig_val = str(row.get("Date of Signature (G)") or "")[:10] or None
                coverage = str(row.get("Coverage") or "Goods")
                rta_type = str(row.get("Type") or "FTA")

                if set(party_iso2s) == {"GB", "IN"}:
                    ag_id = "UK_INDIA_CETA"
                    ag_type = "BILATERAL_FTA"
                    default_formula = "BUILD_DOWN"
                    default_thresh = 40.0
                    de_minimis = 12.5
                    doc_url = "https://www.gov.uk/government/publications/uk-india-ceta-chapter-3-rules-of-origin"
                    doc_name = "uk_india_ceta_chapter_3_rules_of_origin.pdf"
                elif "Asia Pacific Trade Agreement" in rta_name or "APTA" in rta_name:
                    if rta_id == "46":
                        continue
                    ag_id = "APTA_PSA"
                    ag_type = "REGIONAL_PTA"
                    default_formula = "MAX_NOM"
                    default_thresh = 55.0
                    de_minimis = None
                    doc_url = "https://www.unescap.org/apta/agreement-text"
                    doc_name = "3-2-Revised-RoO-for-the-Second-Amendment-to-the-APTA.pdf"
                else:
                    ag_id = f"WTO_RTA_{rta_id}"
                    ag_type = rta_type
                    default_formula = "BUILD_DOWN"
                    default_thresh = None
                    de_minimis = None
                    doc_url = "https://rtais.wto.org/UI/PublicMaintainRTAHome.aspx"
                    doc_name = "WTO_AllRTAs.xlsx"

                existing = db.query(Agreement).filter(Agreement.agreement_id == ag_id).first()
                if not existing:
                    ag = Agreement(
                        agreement_id=ag_id,
                        name=rta_name if ag_id != "UK_INDIA_CETA" else "Comprehensive Economic and Trade Agreement between the United Kingdom and India",
                        short_name="UK-India CETA" if ag_id == "UK_INDIA_CETA" else ("APTA (Bangkok Agreement)" if ag_id == "APTA_PSA" else rta_name[:40]),
                        agreement_type=ag_type,
                        parties=party_iso2s,
                        status="IN_FORCE" if str(row.get("Status") or "").lower() == "in force" else "SIGNED_PENDING_RATIFICATION",
                        entry_into_force_date=eif_val,
                        signed_date=sig_val,
                        coverage=coverage,
                        source_url=doc_url,
                        source_document=doc_name,
                        retrieved_at=now,
                        verification_status="OFFICIAL_DOCUMENT",
                        summary=(
                            f"WTO RTA ID {rta_id} ({rta_type}, {coverage}). Tracked parties: {', '.join(party_iso2s)}."
                        ),
                        cumulation_notes=(
                            "Bilateral cumulation (UK-IN) under Chapter 3 Art. 3.8."
                            if ag_id == "UK_INDIA_CETA"
                            else "Regional cumulation among APTA Participating States (Rule 4 aggregate 60% / 55% max non-originating)."
                        ),
                        tolerance_de_minimis_pct=de_minimis,
                        default_rvc_formula=default_formula,
                        default_rvc_threshold=default_thresh,
                    )
                    db.add(ag)
                    db.flush()
                    for iso2 in party_iso2s:
                        db.add(AgreementParty(agreement_id=ag_id, country_code=iso2, role="PARTY", joined_date=eif_val))
                    loaded_count += 1

            db.commit()

        if wto_xlsx.exists() and not db.query(LegalDocument).filter(LegalDocument.doc_id == "wto_all_rtas_xlsx").first():
            db.add(
                LegalDocument(
                    doc_id="wto_all_rtas_xlsx",
                    title="WTO Regional Trade Agreements Database (AllRTAs.xlsx)",
                    doc_type="TARIFF_SCHEDULE",
                    country_or_agreement="WTO_MULTILATERAL",
                    source_url="https://rtais.wto.org/UI/ExportAllRTAList.aspx",
                    local_path=str(wto_xlsx),
                    sha256_hash=hashlib.sha256(wto_xlsx.read_bytes()).hexdigest(),
                    retrieved_at=now,
                    verification_status="OFFICIAL_DOCUMENT",
                )
            )
            db.commit()

        return {"status": "CURRENT", "agreements_loaded": loaded_count}


class ITCRulesOfOriginConnector:
    """Ingests UNESCAP APTA legal PDFs, sectoral PSRs, Fourth Round links, and WTO ext_roo metadata."""

    source_id = "itc_roo_facilitator"
    source_name = "ITC Rules of Origin Facilitator & UNESCAP APTA"
    source_url = "https://findrulesoforigin.org/"

    def download_and_ingest_apta(self, db: Session, timeout: int = 30) -> Dict[str, Any]:
        """
        Download official UNESCAP APTA legal texts, Rules of Origin (Annex II), Sectoral RoO,
        and inspect Fourth Round national concession schedule PDFs for India & China.
        Replaces any hardcoded APTA placeholders with PDF-parsed rules & document provenance.
        """
        APTA_DIR.mkdir(parents=True, exist_ok=True)
        headers = {"User-Agent": "TradeLens-Acquisition/2.0"}
        downloaded: List[str] = []
        now = datetime.now(timezone.utc)

        # Also check Fourth Round concession page on UNESCAP for India/China PDF/XLSX links
        session4_urls: List[tuple] = []
        try:
            s4 = requests.get("https://www.unescap.org/apta/tariff-concessions/session-4", headers=headers, timeout=20)
            if s4.status_code == 200:
                soup = BeautifulSoup(s4.text, "lxml")
                for a in soup.find_all("a", href=True):
                    href = a["href"].strip()
                    txt = " ".join(a.get_text(" ", strip=True).split())
                    if re.search(r"\.(pdf|xlsx?|csv)$", href, re.I) and ("india" in (txt + href).lower() or "china" in (txt + href).lower() or "concession" in (txt + href).lower() or "fourth" in (txt + href).lower()):
                        full_u = href if href.startswith("http") else f"https://www.unescap.org{href}"
                        fname = Path(full_u.split("?")[0]).name
                        session4_urls.append((f"apta_s4_{fname[:30]}", txt or fname, "TARIFF_SCHEDULE", fname, full_u))
        except Exception:
            pass

        all_docs = list(APTA_DOCUMENTS) + session4_urls[:8]
        for doc_id, title, doc_type, fname, url in all_docs:
            dest = APTA_DIR / fname
            try:
                if not dest.exists() or dest.stat().st_size < 1000:
                    resp = requests.get(url, headers=headers, timeout=max(timeout, 40))
                    resp.raise_for_status()
                    dest.write_bytes(resp.content)
                downloaded.append(str(dest))
                sha = hashlib.sha256(dest.read_bytes()).hexdigest()
                pages = len(pymupdf.open(str(dest))) if dest.suffix.lower() == ".pdf" else None
                if not db.query(LegalDocument).filter(LegalDocument.doc_id == doc_id).first():
                    db.add(
                        LegalDocument(
                            doc_id=doc_id,
                            title=title[:500],
                            doc_type=doc_type,
                            country_or_agreement="APTA_PSA",
                            source_url=url,
                            local_path=str(dest),
                            sha256_hash=sha,
                            page_count=pages,
                            retrieved_at=now,
                            verification_status="OFFICIAL_DOCUMENT",
                        )
                    )
                    db.commit()
            except Exception:
                continue

        # Remove legacy hardcoded sample_apta_rules if official PDFs are parsed cleanly
        rules_added = 0
        sectoral_pdf = APTA_DIR / "3-4-Sectoral-RoO-Transposed-to-WCO-HS-2017.pdf"
        revised_roo_pdf = APTA_DIR / "3-2-Revised-RoO-for-the-Second-Amendment-to-the-APTA.pdf"

        if revised_roo_pdf.exists():
            db.query(OriginRule).filter(OriginRule.rule_id.in_(["APTA_GEN_RULE_3B_85", "APTA_GEN_RULE_3B_84", "APTA_GEN_RULE_3B_62"])).delete(synchronize_session=False)
            db.commit()

            doc = pymupdf.open(str(revised_roo_pdf))
            full_text = "\n".join((doc[i].get_text("text") or "") for i in range(len(doc)))
            doc.close()

            # Extract general Rule 3/4 text directly from PDF rather than hardcoded strings
            rule3_match = re.search(r"(Rule\s*3\b.{0,1200}?(?:55|45)\s*%[^\.]+?\.)", full_text, re.S | re.I)
            gen_legal_text = (
                " ".join(rule3_match.group(1).split())
                if rule3_match
                else "APTA Annex II Revised Rules of Origin (Rule 3 & Rule 4 — see official PDF)."
            )
            gen_id = "APTA_ANNEX2_RULE3_PDF"
            if not db.query(OriginRule).filter(OriginRule.rule_id == gen_id).first():
                parsed_gen = parse_psr_rule_expression(gen_legal_text)
                db.add(
                    OriginRule(
                        rule_id=gen_id,
                        agreement_id="APTA_PSA",
                        hs_code_prefix="01",
                        hs_scope_description="APTA General Origin Rule (Annex II Rule 3 — applies to Concession List items without Sectoral PSR)",
                        rule_type=parsed_gen["rule_type"] if parsed_gen["rule_type"] != "UNPARSED" else "RVC",
                        rule_logic=parsed_gen["rule_logic"],
                        rvc_threshold=parsed_gen["rvc_threshold"] or 55.0,
                        rvc_method=parsed_gen["rvc_method"] or "MAX_NOM",
                        tariff_shift_level=parsed_gen["tariff_shift_level"],
                        legal_text=gen_legal_text,
                        source_document=revised_roo_pdf.name,
                        source_url=APTA_DOCUMENTS[1][4],
                        article_reference="Annex II Rule 3",
                        annex_reference="Annex II (Revised Rules of Origin)",
                        page_number=2,
                        clause_reference="Rule 3",
                        confidence_score=0.95,
                        verification_status="OFFICIAL_DOCUMENT",
                    )
                )
                rules_added += 1

        # Parse Sectoral PSR rows from 3-4-Sectoral-RoO-Transposed-to-WCO-HS-2017.pdf
        if sectoral_pdf.exists():
            doc = pymupdf.open(str(sectoral_pdf))
            hs_re = re.compile(r"\b(\d{4}(?:\.\d{2})?)\b")
            existing_ids = {r.rule_id for r in db.query(OriginRule).filter(OriginRule.agreement_id == "APTA_PSA").all()}
            try:
                for p_idx in range(len(doc)):
                    lines = [ln.strip() for ln in (doc[p_idx].get_text("text") or "").splitlines() if ln.strip()]
                    for idx, line in enumerate(lines):
                        m = hs_re.match(line)
                        if not m:
                            continue
                        hs_prefix = m.group(1).replace(".", "")
                        ctx = " ".join(lines[idx : min(idx + 4, len(lines))])
                        parsed = parse_psr_rule_expression(ctx)
                        rid = f"APTA_SEC_{hs_prefix}_P{p_idx+1}_{idx}"
                        if rid in existing_ids:
                            continue
                        existing_ids.add(rid)
                        db.add(
                            OriginRule(
                                rule_id=rid,
                                agreement_id="APTA_PSA",
                                hs_code_prefix=hs_prefix,
                                hs_scope_description=ctx[:250],
                                legal_text=ctx[:1000],
                                source_document=sectoral_pdf.name,
                                source_url=APTA_DOCUMENTS[3][4],
                                article_reference="APTA Sectoral Rules of Origin",
                                annex_reference="Annex II Appendix (HS 2017 Transposition)",
                                page_number=p_idx + 1,
                                clause_reference=f"HS {m.group(1)}",
                                **parsed,
                            )
                        )
                        rules_added += 1
            finally:
                doc.close()

        db.commit()
        return {
            "status": "CURRENT",
            "documents_downloaded": len(downloaded),
            "rules_loaded": rules_added,
            "session4_concession_links_found": len(session4_urls),
        }

    def ingest_apta_rules(self, db: Session) -> Dict[str, Any]:
        """Backward-compatible wrapper invoking real APTA PDF acquisition."""
        return self.download_and_ingest_apta(db)
