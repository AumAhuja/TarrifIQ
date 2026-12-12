"""End-to-end deterministic compliance analysis orchestrator with currency normalization & live tariff recovery."""

from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.compliance.origin_rule_engine import evaluate_origin_rule
from app.database.models import AssessmentEvidence, BOM, OriginCertificate
from app.database.repositories import (
    create_bom,
    find_applicable_agreements,
    find_origin_rules_for_hs,
    get_commitments_for_route,
    save_compliance_analysis,
    search_tariffs,
)
from app.normalization.country_mapper import get_country_name, normalize_country_code
from app.normalization.hs_normalizer import normalize_hs_code
from app.services.bom_validation_engine import validate_bom_against_context
from app.services.currency_service import convert_amount, get_latest_usd_rates


def _attempt_tariff_recovery(db: Session, imp: str, exp: str, hs_digits: str) -> List:
    """Recover missing import tariff records live from API-backed destination connectors."""
    if imp not in {"GB", "US"}:
        return []
    try:
        from app.services.tariff_service import refresh_tariff_for_route
        res = refresh_tariff_for_route(
            db,
            importing_country=imp,
            exporting_country=exp,
            hs_code=hs_digits,
            live_fetch=True,
        )
        if res.get("records"):
            return res["records"]
    except Exception:
        pass
    return []


def run_compliance_analysis(
    db: Session,
    importing_country: str,
    exporting_country: str,
    hs_code: str,
    bom_id: Optional[str] = None,
    bom_payload: Optional[Dict[str, Any]] = None,
    product_name: Optional[str] = None,
    agreement_id: Optional[str] = None,
    rvc_method_override: Optional[str] = None,
    assessment_date: Optional[str] = None,
) -> Dict[str, Any]:
    imp = normalize_country_code(importing_country)
    exp = normalize_country_code(exporting_country)
    if not imp or not exp or imp == exp:
        raise ValueError("importing_country and exporting_country must be two distinct valid countries.")

    hs_norm = normalize_hs_code(hs_code)

    # 1. Resolve or persist BOM
    bom_obj: Optional[BOM] = None
    if bom_id:
        bom_obj = db.query(BOM).filter(BOM.bom_id == bom_id).first()
        if not bom_obj:
            raise ValueError(f"BOM '{bom_id}' not found.")
    elif bom_payload:
        bom_data = {**bom_payload}
        bom_data["hs_code"] = normalize_hs_code(bom_data.get("hs_code") or hs_norm.digits).digits
        bom_obj = create_bom(db, bom_data)

    target_currency = (bom_obj.currency if bom_obj else "INR").upper()
    currency_norm_info: Dict[str, Any] = {
        "target_currency": target_currency,
        "conversions_applied": [],
        "rate_date": None,
        "source": None,
    }

    normalized_components: List[Dict[str, Any]] = []
    if bom_obj:
        rates_map, fx_date, fx_source = get_latest_usd_rates(db)
        currency_norm_info["rate_date"] = fx_date
        currency_norm_info["source"] = fx_source
        for c in bom_obj.components:
            qty = float(c.quantity or 1.0)
            unit_p = c.unit_price
            basis = (getattr(c, "cost_basis", None) or "UNKNOWN").upper()
            if basis == "UNIT_X_QTY" and unit_p is not None:
                comp_cost = round(float(unit_p) * qty, 4)
            elif c.component_cost is not None:
                comp_cost = float(c.component_cost)
                basis = "LINE_ITEM_TOTAL"
            elif unit_p is not None:
                comp_cost = round(float(unit_p) * qty, 4)
                basis = "UNIT_X_QTY"
            else:
                comp_cost = None

            comp_curr = (c.currency or target_currency).upper()
            if comp_curr != target_currency:
                if comp_cost is not None:
                    converted = convert_amount(db, comp_cost, comp_curr, target_currency)
                    if converted is not None:
                        currency_norm_info["conversions_applied"].append(
                            {
                                "component_name": c.component_name,
                                "original": f"{comp_cost} {comp_curr}",
                                "converted": f"{converted} {target_currency}",
                            }
                        )
                        comp_cost = converted
                        if unit_p is not None:
                            unit_p = round(converted / qty, 6)
                        comp_curr = target_currency
                elif unit_p is not None:
                    converted_unit = convert_amount(db, unit_p, comp_curr, target_currency)
                    if converted_unit is not None:
                        unit_p = converted_unit
                        comp_cost = round(unit_p * qty, 4)
                        comp_curr = target_currency
            coo_iso = normalize_country_code(getattr(c, "origin_country_code", None) or c.country_of_origin)
            normalized_components.append(
                {
                    "component_id": c.component_id,
                    "component_name": c.component_name,
                    "hs_code": c.hs_code,
                    "supplier_country": c.supplier_country,
                    "country_of_origin": coo_iso or c.country_of_origin,
                    "declared_country_name": c.country_of_origin,
                    "origin_country_code": coo_iso,
                    "component_cost": comp_cost,
                    "unit_price": unit_p,
                    "cost_basis": basis,
                    "currency": comp_curr,
                    "quantity": qty,
                    "unit": c.unit,
                    "component_mass": c.component_mass,
                    "mass_unit": c.mass_unit,
                    "manufacturing_process": c.manufacturing_process,
                    "origin_status": c.origin_status,
                    "declared_origin_status": c.origin_status,
                    "evidence_reference": c.evidence_reference,
                    "price_verification_status": getattr(c, "price_verification_status", "UNVERIFIED"),
                    "origin_verification_status": getattr(c, "origin_verification_status", "UNKNOWN"),
                    "hs_human_confirmed": bool(getattr(c, "hs_human_confirmed", False)),
                }
            )

    bom_dict: Dict[str, Any] = {
        "bom_id": bom_obj.bom_id if bom_obj else None,
        "product_name": (bom_obj.product_name if bom_obj else product_name) or f"HS {hs_norm.formatted}",
        "hs_code": hs_norm.digits,
        "final_product_value": bom_obj.final_product_value if bom_obj else None,
        "ex_works_price": bom_obj.ex_works_price if bom_obj else None,
        "fob_value": bom_obj.fob_value if bom_obj else None,
        "customs_value": bom_obj.customs_value if bom_obj else None,
        "currency": target_currency,
        "components": normalized_components,
    }

    # 2. Retrieve destination country import tariff & exporting country export duty separately
    tariffs = search_tariffs(db, importing_country=imp, exporting_country=exp, hs_code=hs_norm.digits, limit=15)
    if not tariffs:
        tariffs = _attempt_tariff_recovery(db, imp, exp, hs_norm.digits)

    mfn_record = next((t for t in tariffs if t.duty_type == "MFN_DUTY" and t.duty_scope == "IMPORT"), None)
    pref_record = next((t for t in tariffs if t.duty_type == "PREFERENTIAL_DUTY" and t.duty_scope == "IMPORT"), None)
    export_records = search_tariffs(db, importing_country=exp, hs_code=hs_norm.digits, limit=10)
    export_duty_rec = next((t for t in export_records if t.duty_scope == "EXPORT"), None)

    tariff_comparison: Dict[str, Any] = {
        "importing_country": imp,
        "exporting_country": exp,
        "mfn_rate": mfn_record.mfn_rate if mfn_record else None,
        "mfn_rate_text": mfn_record.mfn_rate_text if mfn_record else None,
        "mfn_source": mfn_record.source_name if mfn_record else None,
        "mfn_source_url": mfn_record.source_url if mfn_record else None,
        "mfn_effective_from": mfn_record.effective_from if mfn_record else None,
        "mfn_retrieved_at": mfn_record.retrieved_at.isoformat() if mfn_record else None,
        "mfn_verification_status": mfn_record.verification_status if mfn_record else None,
        "preferential_rate": pref_record.preferential_rate if pref_record else None,
        "preferential_rate_text": pref_record.preferential_rate_text if pref_record else None,
        "vat_or_gst_text": mfn_record.vat_or_gst_text if mfn_record else None,
        "additional_measures": mfn_record.additional_duties_or_measures if mfn_record else [],
        "export_measures_from_origin": export_duty_rec.additional_duties_or_measures if export_duty_rec else [],
        "export_source_url": export_duty_rec.source_url if export_duty_rec else None,
    }

    # Check uploaded Origin Certificates linked to this BOM
    certs = []
    if bom_obj:
        certs = db.query(OriginCertificate).filter(OriginCertificate.bom_id == bom_obj.bom_id).all()

    # 3. Discover applicable agreements (never invent FTAs; never return NOT_ELIGIBLE when no FTA exists!)
    agreements = find_applicable_agreements(db, imp, exp)
    in_force_agreements = [a for a in agreements if a.status == "IN_FORCE"]

    selected_agreement = None
    if agreement_id:
        selected_agreement = next((a for a in agreements if a.agreement_id == agreement_id), None)
        if not selected_agreement:
            raise ValueError(f"Agreement '{agreement_id}' does not apply to route {exp} -> {imp}.")
    elif in_force_agreements:
        selected_agreement = in_force_agreements[0]
    elif agreements:
        selected_agreement = agreements[0]

    if not selected_agreement:
        explanation = (
            f"No Free Trade Agreement or preferential trade arrangement is in force between "
            f"{get_country_name(exp)} ({exp}) and {get_country_name(imp)} ({imp}). "
            f"Standard MFN import tariff applies ({tariff_comparison['mfn_rate_text'] or 'see destination schedule'}); "
            f"FTA-specific RVC and tariff-shift checks were not executed."
        )
        saved = save_compliance_analysis(
            db,
            {
                "bom_id": bom_dict["bom_id"],
                "importing_country": imp,
                "exporting_country": exp,
                "hs_code": hs_norm.digits,
                "product_name": bom_dict["product_name"],
                "agreement_id": None,
                "assessment_date": assessment_date,
                "outcome": "NO_APPLICABLE_FTA",
                "rule_applied_id": None,
                "rule_summary": "No applicable FTA exists for this bilateral corridor; MFN treatment applies.",
                "rvc_result": None,
                "tariff_shift_result": None,
                "process_check_result": None,
                "inputs_used": {
                    "route": f"{exp} -> {imp}",
                    "hs_code": hs_norm.digits,
                    "assessment_date": assessment_date,
                    "components_count": len(bom_dict["components"]),
                },
                "missing_information": [],
                "tariff_comparison": tariff_comparison,
                "currency_normalization": currency_norm_info,
                "citations": (
                    [
                        {
                            "source_document": mfn_record.source_name,
                            "source_url": mfn_record.source_url,
                            "verification_status": mfn_record.verification_status,
                        }
                    ]
                    if mfn_record
                    else []
                ),
                "explanation": explanation,
            },
        )
        return saved.__dict__

    # Check tariff commitment schedule under the agreement
    commitments = get_commitments_for_route(db, selected_agreement.agreement_id, imp, exp, hs_norm.digits)
    if commitments:
        c = commitments[0]
        tariff_comparison["preferential_rate"] = c.preferential_rate
        tariff_comparison["preferential_rate_text"] = c.preferential_rate_text
        tariff_comparison["staging_category"] = c.staging_category
        tariff_comparison["commitment_source_document"] = c.source_document
        tariff_comparison["commitment_page_number"] = c.page_number

    # 4. Retrieve Product-Specific Origin Rule
    rules = find_origin_rules_for_hs(db, selected_agreement.agreement_id, hs_norm.digits)
    if not rules:
        saved = save_compliance_analysis(
            db,
            {
                "bom_id": bom_dict["bom_id"],
                "importing_country": imp,
                "exporting_country": exp,
                "hs_code": hs_norm.digits,
                "product_name": bom_dict["product_name"],
                "agreement_id": selected_agreement.agreement_id,
                "assessment_date": assessment_date,
                "outcome": "REQUIRES_HUMAN_REVIEW",
                "rule_applied_id": None,
                "rule_summary": f"No parsed product-specific rule found for HS {hs_norm.formatted} under {selected_agreement.short_name}.",
                "rvc_result": None,
                "tariff_shift_result": None,
                "process_check_result": None,
                "inputs_used": {
                    "route": f"{exp} -> {imp}",
                    "hs_code": hs_norm.digits,
                    "agreement": selected_agreement.name,
                    "assessment_date": assessment_date,
                },
                "missing_information": [f"Verified Product-Specific Rule for HS {hs_norm.formatted} under {selected_agreement.short_name}"],
                "tariff_comparison": tariff_comparison,
                "currency_normalization": currency_norm_info,
                "citations": [
                    {
                        "source_document": selected_agreement.source_document,
                        "source_url": selected_agreement.source_url,
                        "agreement_status": selected_agreement.status,
                    }
                ],
                "explanation": (
                    f"{selected_agreement.name} ({selected_agreement.status}) covers {exp}->{imp}, "
                    f"but no verified Product-Specific Rule or tariff concession for HS {hs_norm.formatted} is loaded. "
                    "Human legal review required."
                ),
            },
        )
        return saved.__dict__

    rule = rules[0]
    rule_dict = {
        "rule_id": rule.rule_id,
        "rule_type": rule.rule_type,
        "rule_logic": rule.rule_logic,
        "rvc_threshold": rule.rvc_threshold,
        "rvc_method": rule.rvc_method,
        "tariff_shift_level": rule.tariff_shift_level,
        "specific_manufacturing_process": rule.specific_manufacturing_process,
        "exceptions_and_tolerances": rule.exceptions_and_tolerances,
        "verification_status": rule.verification_status,
    }

    if not bom_obj:
        saved = save_compliance_analysis(
            db,
            {
                "bom_id": None,
                "importing_country": imp,
                "exporting_country": exp,
                "hs_code": hs_norm.digits,
                "product_name": bom_dict["product_name"],
                "agreement_id": selected_agreement.agreement_id,
                "assessment_date": assessment_date,
                "outcome": "INSUFFICIENT_DATA",
                "rule_applied_id": rule.rule_id,
                "rule_summary": rule.legal_text,
                "rvc_result": None,
                "tariff_shift_result": None,
                "process_check_result": None,
                "inputs_used": {
                    "route": f"{exp} -> {imp}",
                    "hs_code": hs_norm.digits,
                    "agreement_id": selected_agreement.agreement_id,
                    "assessment_date": assessment_date,
                },
                "missing_information": ["Bill of Materials (BOM) is required to evaluate component origins, HS codes, and costs."],
                "tariff_comparison": tariff_comparison,
                "currency_normalization": currency_norm_info,
                "citations": [
                    {
                        "rule_id": rule.rule_id,
                        "source_document": rule.source_document,
                        "source_url": rule.source_url,
                        "article_reference": rule.article_reference,
                        "annex_reference": rule.annex_reference,
                        "page_number": rule.page_number,
                        "clause_reference": rule.clause_reference,
                        "legal_text": rule.legal_text,
                    }
                ],
                "explanation": "Applicable OriginRule retrieved, but no BOM was selected (Rule Lookup Only mode).",
            },
        )
        return saved.__dict__

    # Resolve DECLARED / DECLARED_TEST origins against the agreement parties without mutating stored BOM values
    originating_parties = set(selected_agreement.parties or []) or {exp}
    for nc in bom_dict["components"]:
        raw_st = (nc.get("origin_status") or "UNKNOWN").upper()
        if raw_st in {"DECLARED", "DECLARED_TEST"}:
            coo_code = nc.get("origin_country_code") or normalize_country_code(nc.get("country_of_origin"))
            if coo_code:
                nc["origin_status"] = "ORIGINATING" if coo_code in originating_parties else "NON_ORIGINATING"
            else:
                nc["origin_status"] = "UNKNOWN"

    eval_res = evaluate_origin_rule(
        rule=rule_dict,
        bom=bom_dict,
        de_minimis_pct=selected_agreement.tolerance_de_minimis_pct,
        rvc_method_override=rvc_method_override,
    )

    outcome = eval_res["outcome"]
    explanation = eval_res["explanation"]

    # Strict validation gate: incomplete/invalid mandatory fields cannot yield ELIGIBLE or NOT_ELIGIBLE
    if bom_obj:
        val_report = validate_bom_against_context(
            db,
            bom_obj,
            exporting_country=exp,
            importing_country=imp,
            hs_code=hs_norm.digits,
            agreement_id=selected_agreement.agreement_id,
            rvc_method_override=rvc_method_override,
        )
        bom_obj.validation_report_json = val_report
        if val_report["workflow_state"] in {"NEEDS_USER_INPUT", "VALIDATION_FAILED"} and rule.verification_status != "CANNOT_PARSE_MANUAL_REVIEW":
            outcome = "INSUFFICIENT_DATA"
            red_msgs: List[str] = []
            hv = val_report.get("header_valuation") or {}
            if hv.get("color") == "RED" and hv.get("explanation"):
                red_msgs.append(hv["explanation"])
            for cr in val_report.get("components", []):
                for cell in (cr.get("cells") or {}).values():
                    if cell.get("color") == "RED":
                        red_msgs.append(f"{cr.get('component_name')}: {cell.get('field')} — {cell.get('explanation')}")
            merged_missing = list(dict.fromkeys([*(eval_res.get("missing_information") or []), *red_msgs]))
            eval_res["missing_information"] = merged_missing
            explanation = (
                f"BOM validation gate blocked compliance clearance ({val_report['workflow_state']}): "
                "complete or fix missing/invalid required fields before evaluation."
            )
            bom_obj.workflow_state = val_report["workflow_state"]
        elif outcome == "INSUFFICIENT_DATA":
            bom_obj.workflow_state = "NEEDS_USER_INPUT"
        else:
            bom_obj.workflow_state = "EVALUATED"

    if selected_agreement.status != "IN_FORCE":
        outcome = "REQUIRES_HUMAN_REVIEW"
        explanation = (
            f"{explanation} Agreement '{selected_agreement.name}' currently has status '{selected_agreement.status}' "
            "(not yet in force); preferential rates cannot be claimed until entry into force."
        )

    citations = [
        {
            "rule_id": rule.rule_id,
            "source_document": rule.source_document,
            "source_url": rule.source_url or selected_agreement.source_url,
            "article_reference": rule.article_reference,
            "annex_reference": rule.annex_reference,
            "page_number": rule.page_number,
            "clause_reference": rule.clause_reference,
            "verification_status": rule.verification_status,
            "legal_text": rule.legal_text,
            "agreement_status": selected_agreement.status,
            "entry_into_force_date": selected_agreement.entry_into_force_date,
        }
    ]
    for cert in certs:
        citations.append(
            {
                "certificate_id": cert.cert_id,
                "document_name": cert.document_name,
                "certificate_type": cert.certificate_type,
                "issuing_organization": cert.issuing_organization,
                "verification_status": cert.verification_status,
                "issue_date": cert.issue_date,
            }
        )

    saved = save_compliance_analysis(
        db,
        {
            "bom_id": bom_dict["bom_id"],
            "importing_country": imp,
            "exporting_country": exp,
            "hs_code": hs_norm.digits,
            "product_name": bom_dict["product_name"],
            "agreement_id": selected_agreement.agreement_id,
            "assessment_date": assessment_date,
            "outcome": outcome,
            "rule_applied_id": rule.rule_id,
            "rule_summary": rule.legal_text,
            "rvc_result": eval_res.get("rvc_result"),
            "tariff_shift_result": eval_res.get("tariff_shift_result"),
            "process_check_result": eval_res.get("process_check_result"),
            "inputs_used": {
                "route": f"{exp} -> {imp}",
                "hs_code": hs_norm.digits,
                "agreement_id": selected_agreement.agreement_id,
                "bom_id": bom_dict["bom_id"],
                "assessment_date": assessment_date,
                "component_count": len(bom_dict["components"]),
                "final_product_value": bom_dict["final_product_value"],
                "ex_works_price": bom_dict["ex_works_price"],
                "fob_value": bom_dict["fob_value"],
                "currency": bom_dict["currency"],
                "origin_certificates_linked": len(certs),
            },
            "missing_information": eval_res.get("missing_information", []),
            "tariff_comparison": tariff_comparison,
            "currency_normalization": currency_norm_info,
            "citations": citations,
            "explanation": explanation,
        },
    )

    # Persist normalized AssessmentEvidence items
    db.add(
        AssessmentEvidence(
            analysis_id=saved.analysis_id,
            evidence_type="LEGAL_RULE",
            source_table="origin_rules",
            source_record_id=rule.rule_id,
            summary=f"{selected_agreement.short_name}: {rule.legal_text}",
            citation_url=rule.source_url or selected_agreement.source_url,
            page_number=rule.page_number,
        )
    )
    if mfn_record:
        db.add(
            AssessmentEvidence(
                analysis_id=saved.analysis_id,
                evidence_type="TARIFF_SCHEDULE",
                source_table="tariff_records",
                source_record_id=mfn_record.record_id,
                summary=f"Destination MFN: {mfn_record.mfn_rate_text}",
                citation_url=mfn_record.source_url,
            )
        )
    db.commit()
    db.refresh(saved)

    return {"analysis_id": saved.analysis_id, "outcome": saved.outcome}
