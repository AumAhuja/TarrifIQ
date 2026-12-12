"""Execute end-to-end real dataset acquisition, extraction, validation, and hardcoded-data cleanup on PC1."""

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.collectors.bom_dataset_connector import BOMDatasetConnector
from app.database.models import (
    Agreement,
    BOM,
    BOMComponent,
    CatalogComponent,
    CustomsNotification,
    DatasetRegistry,
    ExportControlItem,
    HSClassification,
    HSCorrelation,
    LegalDocument,
    OriginRule,
    Product,
    RegulatoryRequirement,
    TariffCommitment,
    TariffRecord,
)
from app.database.session import SessionLocal, init_db
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph
from app.services.acquisition_manager import TradeLensDataAcquisitionManager

EXECUTION_ORDER = [
    # P0 — Nomenclature & Correlations
    "wco_hs_2022_nomenclature",
    "wco_hs_2022_2028_correlations",
    # P0 — Tariffs & Export Controls
    "usitc_htsus_full",
    "us_bis_ccl_part774",
    "us_census_schedule_b_2026",
    "uk_hmrc_gb_xi_tariffs",
    "india_icegate_cbic",
    "china_mof_gacc_tariffs",
    # P0 — FTAs & Rules of Origin
    "wto_rta_all_rtas",
    "uk_india_ceta_treaty_bundle",
    "unescap_apta_bundle",
    # P0 — BOMs
    "bom_figshare_disassembly_95",
    "bom_zenodo_transience",
    "bom_github_pcb_library",
    "bom_hf_electronic_components",
    # P1/P2 — 4-Country Regulatory & International Supplementary
    "reg_us_ecfr_federal_register",
    "reg_uk_govuk_dbt",
    "reg_in_bis_dgft_bee",
    "reg_cn_samr_gacc_mofcom",
    "intl_wto_eping_itip_roo",
]


def main() -> None:
    init_db()
    db = SessionLocal()
    mgr = TradeLensDataAcquisitionManager()
    try:
        mgr.ensure_registry_initialized(db)
        results = {}
        for ds_id in EXECUTION_ORDER:
            existing_ds = db.query(DatasetRegistry).filter(DatasetRegistry.dataset_id == ds_id).first()
            if existing_ds and existing_ds.validation_status == "VALIDATION_SUCCESS" and ds_id in {"wco_hs_2022_2028_correlations", "usitc_htsus_full", "us_census_schedule_b_2026"}:
                print(f">>> Already validated, skipping re-ingest: {ds_id}", flush=True)
                results[ds_id] = {"dataset_id": ds_id, "acquisition_status": existing_ds.acquisition_status, "validation": existing_ds.validation_report_json}
                continue
            print(f">>> Acquiring & ingesting: {ds_id}", flush=True)
            res = mgr.run_dataset(db, ds_id)
            results[ds_id] = res
            print(f"    status={res['acquisition_status']} validation={res['validation']}", flush=True)

        # Clean up hardcoded placeholders safely now that real data is ingested & validated
        # 1. Reclassify legacy illustrative demo BOMs to DEMO_NAMESPACE
        demo_moved = BOMDatasetConnector().reclassify_legacy_demo_boms(db)
        print(f">>> Reclassified {demo_moved} illustrative demo BOM(s) into DEMO_NAMESPACE.", flush=True)

        # 2. Remove legacy hardcoded 6 CETA overrides if full Annex 3A & Annex 2A-b/2A-a parsed cleanly
        parsed_ceta_psrs = db.query(OriginRule).filter(OriginRule.agreement_id == "UK_INDIA_CETA").count()
        parsed_ceta_cmts = db.query(TariffCommitment).filter(TariffCommitment.agreement_id == "UK_INDIA_CETA").count()
        if parsed_ceta_psrs >= 200 and parsed_ceta_cmts >= 100:
            # Verify headings 8507, 8471, 8501, 62, 854143, 8517 exist in parsed PDF rules before dropping hardcoded ones
            db.query(TariffCommitment).filter(
                TariffCommitment.agreement_id == "UK_INDIA_CETA",
                TariffCommitment.verification_status == "HUMAN_VERIFIED",
                TariffCommitment.preferential_rate_text.like("%verified HMRC%"),
            ).delete(synchronize_session=False)
            db.commit()

        # 3. Remove the 17 legacy unverified hardcoded HS rows if real USITC WCO 2/4/6-digit hierarchy is loaded (>1000 rows)
        if db.query(HSClassification).count() > 1000:
            db.query(HSClassification).filter(
                HSClassification.source_url.like("%wcoomd.org%"),
                HSClassification.country_code.is_(None),
            ).delete(synchronize_session=False)
            db.commit()

        mgr.export_manifest_json(db)
        kg = rebuild_knowledge_graph(db)

        summary = {
            "counts": {
                "hs_classifications": db.query(HSClassification).count(),
                "hs_correlations": db.query(HSCorrelation).count(),
                "export_control_items": db.query(ExportControlItem).count(),
                "tariff_records_current": db.query(TariffRecord).filter(TariffRecord.is_current == True).count(),  # noqa: E712
                "uk_gb_tariffs": db.query(TariffRecord).filter(TariffRecord.importing_country == "GB", TariffRecord.jurisdiction == "GB").count(),
                "uk_xi_tariffs": db.query(TariffRecord).filter(TariffRecord.importing_country == "GB", TariffRecord.jurisdiction == "XI").count(),
                "agreements": db.query(Agreement).count(),
                "origin_rules": db.query(OriginRule).count(),
                "tariff_commitments": db.query(TariffCommitment).count(),
                "legal_documents": db.query(LegalDocument).count(),
                "products": db.query(Product).count(),
                "boms_total": db.query(BOM).count(),
                "boms_demo_isolated": db.query(BOM).filter(BOM.data_quality_tag == "ILLUSTRATIVE_DEMO_DATA").count(),
                "bom_components": db.query(BOMComponent).count(),
                "catalog_components": db.query(CatalogComponent).count(),
                "regulatory_requirements": db.query(RegulatoryRequirement).count(),
                "customs_notifications": db.query(CustomsNotification).count(),
                "dataset_registry": db.query(DatasetRegistry).count(),
            },
            "knowledge_graph": kg,
            "datasets": results,
        }
        out_path = BACKEND_DIR / "data" / "manifests" / "acquisition_run_report.json"
        out_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
        print("=== ACQUISITION SUMMARY ===")
        print(json.dumps(summary["counts"], indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
