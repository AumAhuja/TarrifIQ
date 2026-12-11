"""FTA compliance analysis, 12-corridor discovery matrix, and report retrieval endpoints."""

from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.compliance.eligibility_service import run_compliance_analysis
from app.database.models import ComplianceAnalysis, OriginRule
from app.database.repositories import find_applicable_agreements, search_tariffs
from app.database.schemas import ComplianceAnalysisOut, ComplianceAnalyzeRequest
from app.database.session import get_db
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph
from app.normalization.country_mapper import get_all_directional_routes, get_country_name
from app.services.report_service import format_compliance_report

router = APIRouter(prefix="/compliance", tags=["Compliance"])


@router.get("/corridors")
def api_list_corridors(db: Session = Depends(get_db)):
    """Return status, applicable FTAs, and MFN availability across all 12 directional corridors."""
    corridors = []
    for exp, imp in get_all_directional_routes():
        agreements = find_applicable_agreements(db, imp, exp)
        in_force = [a for a in agreements if a.status == "IN_FORCE"]
        tariffs = search_tariffs(db, importing_country=imp, exporting_country=exp, limit=5)
        mfn = next((t for t in tariffs if t.duty_type == "MFN_DUTY" and t.duty_scope == "IMPORT"), None)
        ag = in_force[0] if in_force else (agreements[0] if agreements else None)
        rules_count = (
            db.query(OriginRule).filter(OriginRule.agreement_id == ag.agreement_id).count()
            if ag
            else 0
        )
        corridors.append(
            {
                "route": f"{exp}->{imp}",
                "exporting_country": exp,
                "exporting_name": get_country_name(exp),
                "importing_country": imp,
                "importing_name": get_country_name(imp),
                "has_fta": ag is not None and ag.status == "IN_FORCE",
                "agreement_id": ag.agreement_id if ag else None,
                "agreement_name": ag.short_name if ag else None,
                "agreement_status": ag.status if ag else "NO_AGREEMENT",
                "entry_into_force_date": ag.entry_into_force_date if ag else None,
                "origin_rules_count": rules_count,
                "sample_mfn_rate": mfn.mfn_rate_text if mfn else None,
                "expected_baseline_status": "ELIGIBLE_OR_RULE_CHECK" if (ag and ag.status == "IN_FORCE") else "NO_APPLICABLE_FTA",
            }
        )
    return corridors


@router.get("", response_model=List[ComplianceAnalysisOut])
def api_list_analyses(db: Session = Depends(get_db)):
    return db.query(ComplianceAnalysis).order_by(desc(ComplianceAnalysis.created_at)).limit(50).all()


@router.post("/analyze", response_model=ComplianceAnalysisOut)
def api_analyze_compliance(payload: ComplianceAnalyzeRequest, db: Session = Depends(get_db)):
    try:
        bom_dict = payload.bom.model_dump() if payload.bom else None
        result = run_compliance_analysis(
            db,
            importing_country=payload.importing_country,
            exporting_country=payload.exporting_country,
            hs_code=payload.hs_code,
            bom_id=payload.bom_id,
            bom_payload=bom_dict,
            product_name=payload.product_name,
            agreement_id=payload.agreement_id,
            rvc_method_override=payload.rvc_method_override,
            assessment_date=payload.assessment_date,
        )
        rebuild_knowledge_graph(db)
        obj = db.query(ComplianceAnalysis).filter(ComplianceAnalysis.analysis_id == result["analysis_id"]).first()
        return obj
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Compliance analysis error: {exc}") from exc


@router.get("/{analysis_id}")
def api_get_compliance_analysis(analysis_id: str, db: Session = Depends(get_db)):
    analysis = db.query(ComplianceAnalysis).filter(ComplianceAnalysis.analysis_id == analysis_id).first()
    if not analysis:
        raise HTTPException(status_code=404, detail=f"Compliance analysis '{analysis_id}' not found.")
    return {
        **ComplianceAnalysisOut.model_validate(analysis).model_dump(),
        "report": format_compliance_report(analysis),
    }
