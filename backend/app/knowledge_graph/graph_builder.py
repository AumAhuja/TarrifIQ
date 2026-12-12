"""Builds and synchronizes the TradeLens Knowledge Graph using Section 6 classes & relationships."""

from typing import Dict
from sqlalchemy.orm import Session

from app.database.models import (
    Agreement,
    BOM,
    ComplianceAnalysis,
    CustomsNotification,
    LegalDocument,
    OriginRule,
    Product,
    TariffRecord,
)
from app.knowledge_graph.neo4j_client import KnowledgeGraphClient, graph_client
from app.normalization.country_mapper import CORE_COUNTRIES, EXTRA_COUNTRIES, get_all_directional_routes


def rebuild_knowledge_graph(db: Session, client: KnowledgeGraphClient = graph_client) -> Dict[str, int]:
    """
    Populate Knowledge Graph with Section 6 nodes & relationships:
    Product, BOM, Component, Supplier, Country, ManufacturingProcess, HSCode,
    TradeAgreement, RulesOfOrigin, TariffRate, CustomsNotification, LegalDocument, ComplianceAssessment.
    """
    client.is_neo4j_connected()
    client.clear_graph()

    # 1. Countries & 12 Directional Corridors
    for iso2, meta in CORE_COUNTRIES.items():
        client.upsert_node(
            f"country:{iso2}",
            "Country",
            {"name": meta["name"], "iso2": iso2, "authority": meta["customs_authority"]},
        )
    for iso2, cname in EXTRA_COUNTRIES.items():
        if len(iso2) == 2:
            client.upsert_node(f"country:{iso2}", "Country", {"name": cname, "iso2": iso2})

    for exp, imp in get_all_directional_routes():
        client.upsert_edge(f"country:{exp}", f"country:{imp}", "EXPORTS_TO", {"route": f"{exp}->{imp}"})

    # 2. TradeAgreements, Parties, RulesOfOrigin, LegalDocuments
    for ag in db.query(Agreement).all():
        fta_id = f"fta:{ag.agreement_id}"
        client.upsert_node(
            fta_id,
            "TradeAgreement",
            {
                "name": ag.name,
                "short_name": ag.short_name,
                "agreement_type": ag.agreement_type,
                "status": ag.status,
                "entry_into_force": ag.entry_into_force_date,
            },
        )
        for p in ag.parties or []:
            client.upsert_edge(f"country:{p}", fta_id, "PARTY_TO")

    for doc in db.query(LegalDocument).all():
        doc_id = f"doc:{doc.doc_id}"
        client.upsert_node(doc_id, "LegalDocument", {"title": doc.title, "url": doc.source_url, "type": doc.doc_type})

    # Keep focused PSR rules in graph (plus any matched by BOM HS prefixes)
    bom_hs_prefixes = {b.hs_code[:4] for b in db.query(BOM).all() if b.hs_code}
    rules = db.query(OriginRule).all()
    for r in rules:
        if not (r.verification_status == "HUMAN_VERIFIED" or r.hs_code_prefix[:4] in bom_hs_prefixes or r.agreement_id == "APTA_PSA"):
            continue
        rule_id = f"rule:{r.rule_id}"
        client.upsert_node(
            rule_id,
            "RulesOfOrigin",
            {
                "rule_id": r.rule_id,
                "hs_prefix": r.hs_code_prefix,
                "rule_type": r.rule_type,
                "rvc_threshold": r.rvc_threshold,
                "tariff_shift_level": r.tariff_shift_level,
                "legal_text": r.legal_text[:180],
                "verification_status": r.verification_status,
            },
        )
        client.upsert_edge(f"fta:{r.agreement_id}", rule_id, "CONTAINS")

        hs_id = f"hs:{r.hs_code_prefix}"
        client.upsert_node(hs_id, "HSCode", {"code": r.hs_code_prefix, "description": r.hs_scope_description[:140]})
        client.upsert_edge(rule_id, hs_id, "APPLIES_TO")

        doc_id = f"doc:{r.source_document}"
        client.upsert_node(doc_id, "LegalDocument", {"title": r.source_document, "url": r.source_url})
        client.upsert_edge(doc_id, rule_id, "SUPPORTS", {"page": r.page_number, "article": r.article_reference})

    # 3. TariffRates & CustomsNotifications (include all IN/GB/CN rows + US rows matching active BOMs/analyses)
    active_hs_prefixes = set(bom_hs_prefixes) | {a.hs_code[:4] for a in db.query(ComplianceAnalysis).all() if a.hs_code}
    us_graph_count = 0
    for t in db.query(TariffRecord).filter(TariffRecord.is_current == True).all():  # noqa: E712
        if t.importing_country == "US" and t.hs_code[:4] not in active_hs_prefixes:
            if us_graph_count >= 120:
                continue
            us_graph_count += 1
        hs_id = f"hs:{t.hs_code}"
        client.upsert_node(hs_id, "HSCode", {"code": t.hs_code, "description": t.product_description[:160]})
        tariff_id = f"tariff:{t.record_id}"
        client.upsert_node(
            tariff_id,
            "TariffRate",
            {
                "importing_country": t.importing_country,
                "exporting_country": t.exporting_country or "ALL",
                "duty_type": t.duty_type,
                "duty_scope": t.duty_scope,
                "mfn_rate": t.mfn_rate,
                "mfn_rate_text": t.mfn_rate_text,
                "preferential_rate": t.preferential_rate,
                "verification_status": t.verification_status,
            },
        )
        client.upsert_edge(tariff_id, hs_id, "APPLIES_TO")
        client.upsert_edge(tariff_id, f"country:{t.importing_country}", "APPLIES_TO")
        if t.agreement_id:
            client.upsert_edge(tariff_id, f"fta:{t.agreement_id}", "GOVERNED_BY")

    for notif in db.query(CustomsNotification).all():
        nid = f"notif:{notif.id}"
        client.upsert_node(nid, "CustomsNotification", {"number": notif.notification_number, "title": notif.title[:160]})

    # 4. Products -> BOM -> Components -> Suppliers / Countries / Processes / HSCodes
    for prod in db.query(Product).all():
        client.upsert_node(
            f"product:{prod.product_id}",
            "Product",
            {"name": prod.product_name, "hs_code": prod.hs_code, "category": prod.category, "source": prod.source_dataset},
        )
        hs_id = f"hs:{prod.hs_code}"
        client.upsert_node(hs_id, "HSCode", {"code": prod.hs_code, "description": prod.product_name})
        client.upsert_edge(f"product:{prod.product_id}", hs_id, "CLASSIFIED_UNDER")

    for bom in db.query(BOM).all():
        prod_node_id = f"product:{bom.product_id or bom.bom_id}"
        if bom.product_id is None:
            client.upsert_node(
                prod_node_id,
                "Product",
                {"name": bom.product_name, "hs_code": bom.hs_code, "is_sample": bom.is_sample},
            )
            hs_id = f"hs:{bom.hs_code}"
            client.upsert_node(hs_id, "HSCode", {"code": bom.hs_code, "description": bom.product_name})
            client.upsert_edge(prod_node_id, hs_id, "CLASSIFIED_UNDER")

        bom_node_id = f"bom:{bom.bom_id}"
        client.upsert_node(
            bom_node_id,
            "BOM",
            {"name": bom.product_name, "hs_code": bom.hs_code, "currency": bom.currency, "value": bom.ex_works_price or bom.final_product_value},
        )
        client.upsert_edge(prod_node_id, bom_node_id, "HAS_BOM")

        for comp in bom.components:
            comp_id = f"component:{bom.bom_id}:{comp.id}"
            client.upsert_node(
                comp_id,
                "Component",
                {
                    "name": comp.component_name,
                    "hs_code": comp.hs_code,
                    "origin_status": comp.origin_status,
                    "cost": comp.component_cost,
                    "mass_g": comp.component_mass,
                    "currency": comp.currency,
                },
            )
            client.upsert_edge(bom_node_id, comp_id, "CONTAINS", {"qty": comp.quantity, "cost": comp.component_cost})

            if comp.hs_code:
                chs_id = f"hs:{comp.hs_code}"
                client.upsert_node(chs_id, "HSCode", {"code": comp.hs_code, "description": comp.component_name})
                client.upsert_edge(comp_id, chs_id, "CLASSIFIED_UNDER")

            if comp.supplier_name or comp.supplier_country:
                sup_label = comp.supplier_name or f"Supplier ({comp.supplier_country})"
                sup_id = f"supplier:{sup_label}:{comp.id}"
                client.upsert_node(sup_id, "Supplier", {"name": sup_label, "country": comp.supplier_country})
                client.upsert_edge(comp_id, sup_id, "SUPPLIED_BY")

            if comp.country_of_origin:
                client.upsert_node(
                    f"country:{comp.country_of_origin}",
                    "Country",
                    {"name": EXTRA_COUNTRIES.get(comp.country_of_origin, comp.country_of_origin), "iso2": comp.country_of_origin},
                )
                client.upsert_edge(comp_id, f"country:{comp.country_of_origin}", "ORIGINATES_IN")

            if comp.manufacturing_process:
                proc_id = f"process:{comp.id}"
                client.upsert_node(proc_id, "ManufacturingProcess", {"name": comp.manufacturing_process})
                client.upsert_edge(comp_id, proc_id, "UNDERGOES")

    # 5. ComplianceAssessments
    for a in db.query(ComplianceAnalysis).all():
        ca_id = f"assessment:{a.analysis_id}"
        client.upsert_node(
            ca_id,
            "ComplianceAssessment",
            {"outcome": a.outcome, "route": f"{a.exporting_country}->{a.importing_country}", "hs_code": a.hs_code},
        )
        if a.bom_id:
            bom_rec = db.query(BOM).filter(BOM.bom_id == a.bom_id).first()
            target_prod = f"product:{bom_rec.product_id or bom_rec.bom_id}" if bom_rec else f"product:{a.bom_id}"
            client.upsert_edge(ca_id, target_prod, "EVALUATES")
        if a.rule_applied_id:
            client.upsert_edge(ca_id, f"rule:{a.rule_applied_id}", "APPLIES_RULE")

    client.flush()
    summary = client.get_full_graph()
    return {"nodes": summary["node_count"], "edges": summary["edge_count"]}
