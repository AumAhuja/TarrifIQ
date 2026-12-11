"""WTO Regional Trade Agreements (RTA) & ITC FTA Registry connector."""

import json
import pathlib
from datetime import datetime, timezone
from typing import Any, Dict, List
import pandas as pd
from sqlalchemy.orm import Session

from app.config.settings import DATA_DIR
from app.database.models import Agreement, AgreementParty, LegalDocument, OriginRule, TariffCommitment

WTO_DIR = DATA_DIR / "raw" / "wto"

COUNTRY_NAME_TO_ISO2 = {
    "India": "IN",
    "China": "CN",
    "United Kingdom": "GB",
    "United States": "US",
    "United States of America": "US",
}


class WTOAgreementConnector:
    """Ingests WTO RTA Excel (AllRTAs) & ITC FTA registry into Agreement & AgreementParty tables."""

    source_id = "wto_rta_db"
    source_name = "WTO Regional Trade Agreements Database"
    source_url = "https://data.wto.org/dataset/ext_rta"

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

                # Normalize canonical agreement_ids for our core corridors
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
                        # Accession of China record (merged logically into APTA_PSA)
                        continue
                    ag_id = "APTA_PSA"
                    ag_type = "REGIONAL_PTA"
                    default_formula = "MAX_NOM"
                    default_thresh = 55.0  # APTA Rule 3(b): non-originating <= 55% FOB (i.e. >= 45% originating)
                    de_minimis = None
                    doc_url = "https://rtais.wto.org/UI/PublicShowMemberRTAIDCard.aspx?rtaid=140"
                    doc_name = "WTO_AllRTAs.xlsx"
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
                            f"WTO RTA ID {rta_id} ({rta_type}, {coverage}). Parties among tracked countries: {', '.join(party_iso2s)}. "
                            + (
                                "Asia-Pacific Trade Agreement (APTA) provides Margin of Preference (MOP) reductions on scheduled tariff lines among Bangladesh, China, India, Republic of Korea, Lao PDR, Mongolia, and Sri Lanka."
                                if ag_id == "APTA_PSA"
                                else "Comprehensive bilateral FTA entered into force 15 July 2026."
                            )
                        ),
                        cumulation_notes=(
                            "Bilateral cumulation (UK-IN) under Chapter 3 Art. 3.8."
                            if ag_id == "UK_INDIA_CETA"
                            else "Regional cumulation among APTA Participating States (minimum 60% aggregate regional content under APTA Rule 4)."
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

        # Record LegalDocument provenance for WTO_AllRTAs.xlsx
        if wto_xlsx.exists() and not db.query(LegalDocument).filter(LegalDocument.doc_id == "wto_all_rtas_xlsx").first():
            db.add(
                LegalDocument(
                    doc_id="wto_all_rtas_xlsx",
                    title="WTO Regional Trade Agreements Database (AllRTAs.xlsx)",
                    doc_type="TARIFF_SCHEDULE",
                    country_or_agreement="WTO_MULTILATERAL",
                    source_url="https://rtais.wto.org/UI/ExportAllRTAList.aspx",
                    local_path=str(wto_xlsx),
                    retrieved_at=now,
                    verification_status="OFFICIAL_DOCUMENT",
                )
            )
            db.commit()

        return {"status": "CURRENT", "agreements_loaded": loaded_count}


class ITCRulesOfOriginConnector:
    """Ingests ITC Rules of Origin Facilitator metadata & official APTA / CETA rule provisions."""

    source_id = "itc_roo_facilitator"
    source_name = "ITC Rules of Origin Facilitator & WTO RoO"
    source_url = "https://findrulesoforigin.org/"

    def ingest_apta_rules(self, db: Session) -> Dict[str, Any]:
        """
        Seed verifiable APTA general origin rules (Rule 3: non-originating content <= 55% FOB,
        i.e., >= 45% regional value content) flagged appropriately:
        APTA concessions only apply to HS lines on each country's APTA National List of Concessions.
        """
        ag = db.query(Agreement).filter(Agreement.agreement_id == "APTA_PSA").first()
        if not ag:
            return {"status": "SKIPPED", "rules_loaded": 0}

        sample_apta_rules = [
            {
                "rule_id": "APTA_GEN_RULE_3B_85",
                "hs_code_prefix": "85",
                "hs_scope_description": "Chapter 85 — Electrical machinery, equipment and parts (Lithium-ion accumulators, motors, solar cells)",
                "rule_type": "RVC",
                "rule_logic": "SINGLE",
                "rvc_threshold": 55.0,
                "rvc_method": "MAX_NOM",
                "tariff_shift_level": None,
                "legal_text": (
                    "APTA Rules of Origin Rule 3(b): Products not wholly produced or obtained shall be originating "
                    "if the total value of non-originating materials, parts or produce does not exceed 55% of the FOB value "
                    "(equivalent to minimum 45% regional value content), and final process of manufacture is performed in the territory of the exporting Participating State."
                ),
                "source_document": "APTA Consolidated Rules of Origin (Rule 3(b)) / ITC RoO Facilitator (FtaId 68)",
                "source_url": "https://findrulesoforigin.org/en/home/agreements",
                "article_reference": "APTA Rules of Origin, Rule 3(b) & Rule 4",
                "annex_reference": "Annex II (Rules of Origin)",
                "page_number": 1,
                "clause_reference": "Rule 3(b) - 55% Max Non-Originating FOB",
                "certification_requirements": "APTA Certificate of Origin issued by designated government authority (e.g. EIC India / CCPIT or GACC China).",
                "verification_status": "EXTRACTED_REQUIRES_REVIEW",
            },
            {
                "rule_id": "APTA_GEN_RULE_3B_84",
                "hs_code_prefix": "84",
                "hs_scope_description": "Chapter 84 — Nuclear reactors, boilers, machinery, computers and mechanical appliances",
                "rule_type": "RVC",
                "rule_logic": "SINGLE",
                "rvc_threshold": 55.0,
                "rvc_method": "MAX_NOM",
                "tariff_shift_level": None,
                "legal_text": (
                    "APTA Rules of Origin Rule 3(b): Non-originating materials <= 55% FOB (minimum 45% APTA regional value content) "
                    "subject to HS line inclusion in the importing Participating State's APTA National List of Concessions."
                ),
                "source_document": "APTA Consolidated Rules of Origin (Rule 3(b)) / ITC RoO Facilitator (FtaId 68)",
                "source_url": "https://findrulesoforigin.org/en/home/agreements",
                "article_reference": "APTA Rules of Origin, Rule 3(b)",
                "annex_reference": "Annex II (Rules of Origin)",
                "page_number": 1,
                "clause_reference": "Rule 3(b) - 55% Max Non-Originating FOB",
                "certification_requirements": "APTA Certificate of Origin (Form APTA).",
                "verification_status": "EXTRACTED_REQUIRES_REVIEW",
            },
            {
                "rule_id": "APTA_GEN_RULE_3B_62",
                "hs_code_prefix": "62",
                "hs_scope_description": "Chapter 62 — Articles of apparel and clothing accessories, not knitted or crocheted",
                "rule_type": "RVC",
                "rule_logic": "SINGLE",
                "rvc_threshold": 55.0,
                "rvc_method": "MAX_NOM",
                "tariff_shift_level": None,
                "legal_text": (
                    "APTA Rules of Origin Rule 3(b): Non-originating materials <= 55% FOB; "
                    "Margin of Preference applies only if HS subheading is listed in the importing country's APTA schedule."
                ),
                "source_document": "APTA Consolidated Rules of Origin (Rule 3(b)) / ITC RoO Facilitator (FtaId 68)",
                "source_url": "https://findrulesoforigin.org/en/home/agreements",
                "article_reference": "APTA Rules of Origin, Rule 3(b)",
                "annex_reference": "Annex II (Rules of Origin)",
                "page_number": 1,
                "clause_reference": "Rule 3(b)",
                "certification_requirements": "APTA Certificate of Origin (Form APTA).",
                "verification_status": "EXTRACTED_REQUIRES_REVIEW",
            },
        ]

        added = 0
        for r in sample_apta_rules:
            if not db.query(OriginRule).filter(OriginRule.rule_id == r["rule_id"]).first():
                db.add(OriginRule(agreement_id="APTA_PSA", confidence_score=0.85, **r))
                added += 1
        db.commit()
        return {"status": "CURRENT", "rules_loaded": added}
