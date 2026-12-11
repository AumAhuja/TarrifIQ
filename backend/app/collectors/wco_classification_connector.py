"""WCO HS Nomenclature & multi-version HS classification connector (HS 2022 & scheduled HS 2028)."""

from sqlalchemy.orm import Session
from app.database.models import HSClassification, HSVersion


class WCOClassificationConnector:
    """Manages WCO international HS versions and 2/4/6-digit hierarchy separate from national tariff lines."""

    source_id = "wco_hs_nomenclature"
    source_name = "WCO Harmonized System Nomenclature"
    source_url = "https://www.wcoomd.org/en/topics/nomenclature/instrument-and-tools/hs-nomenclature-2022-edition.aspx"

    def seed_hs_nomenclature(self, db: Session) -> int:
        versions = [
            {
                "version_code": "HS_2022",
                "label": "WCO Harmonized System 2022 Edition",
                "effective_from": "2022-01-01",
                "effective_to": "2027-12-31",
                "status": "ACTIVE",
                "source_url": self.source_url,
                "notes": "Current international 6-digit HS standard used by IN, CN, GB, US and UK-India CETA Annex 3A.",
            },
            {
                "version_code": "HS_2028",
                "label": "WCO Harmonized System 2028 Edition (Scheduled)",
                "effective_from": "2028-01-01",
                "effective_to": None,
                "status": "SCHEDULED",
                "source_url": "https://www.wcoomd.org/en/topics/nomenclature/instrument-and-tools/",
                "notes": "Scheduled next WCO HS cycle entering into force 1 January 2028; national correlation tables will map HS 2022 -> HS 2028.",
            },
        ]
        for v in versions:
            if not db.query(HSVersion).filter(HSVersion.version_code == v["version_code"]).first():
                db.add(HSVersion(**v))
        db.commit()

        core_nodes = [
            ("62", "CHAPTER", None, "Articles of apparel and clothing accessories, not knitted or crocheted"),
            ("6205", "HEADING", "62", "Men's or boys' shirts"),
            ("620520", "SUBHEADING", "6205", "Men's or boys' shirts of cotton"),
            ("84", "CHAPTER", None, "Nuclear reactors, boilers, machinery and mechanical appliances; parts thereof"),
            ("8471", "HEADING", "84", "Automatic data processing machines and units thereof"),
            ("847130", "SUBHEADING", "8471", "Portable automatic data processing machines, weighing <= 10 kg"),
            ("85", "CHAPTER", None, "Electrical machinery and equipment and parts thereof; sound/TV recorders"),
            ("8501", "HEADING", "85", "Electric motors and generators (excluding generating sets)"),
            ("850152", "SUBHEADING", "8501", "Other AC motors, multi-phase, of an output > 750 W but <= 75 kW"),
            ("8507", "HEADING", "85", "Electric accumulators, including separators therefor"),
            ("850760", "SUBHEADING", "8507", "Lithium-ion electric accumulators"),
            ("8517", "HEADING", "85", "Telephone sets, including smartphones; apparatus for transmission/reception"),
            ("851713", "SUBHEADING", "8517", "Smartphones"),
            ("8534", "HEADING", "85", "Printed circuits"),
            ("853400", "SUBHEADING", "8534", "Printed circuits"),
            ("8541", "HEADING", "85", "Semiconductor devices; photosensitive semiconductor devices; LEDs"),
            ("854143", "SUBHEADING", "8541", "Photovoltaic cells assembled in modules or made up into panels"),
        ]
        added = 0
        for code, level, parent, desc in core_nodes:
            if not db.query(HSClassification).filter(
                HSClassification.hs_code == code, HSClassification.hs_version == "HS_2022"
            ).first():
                db.add(
                    HSClassification(
                        hs_code=code,
                        hs_version="HS_2022",
                        level=level,
                        parent_code=parent,
                        country_code=None,
                        description=desc,
                        source_url=self.source_url,
                    )
                )
                added += 1
        db.commit()
        return added
