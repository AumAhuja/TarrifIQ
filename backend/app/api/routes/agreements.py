"""Free Trade Agreements and Rules of Origin endpoints."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.models import Agreement, OriginRule
from app.database.repositories import find_applicable_agreements, find_origin_rules_for_hs
from app.database.schemas import AgreementOut, OriginRuleOut
from app.database.session import get_db
from app.normalization.country_mapper import normalize_country_code

router = APIRouter(prefix="/agreements", tags=["Agreements"])


@router.get("", response_model=List[AgreementOut])
def api_list_agreements(
    importing_country: Optional[str] = Query(None),
    exporting_country: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    if importing_country and exporting_country:
        imp = normalize_country_code(importing_country)
        exp = normalize_country_code(exporting_country)
        return find_applicable_agreements(db, imp or "", exp or "")
    return db.query(Agreement).all()


@router.get("/{agreement_id}/rules", response_model=List[OriginRuleOut])
def api_get_agreement_rules(
    agreement_id: str,
    hs_code: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    ag = db.query(Agreement).filter(Agreement.agreement_id == agreement_id).first()
    if not ag:
        raise HTTPException(status_code=404, detail=f"Agreement '{agreement_id}' not found.")
    if hs_code:
        return find_origin_rules_for_hs(db, agreement_id, hs_code)
    return db.query(OriginRule).filter(OriginRule.agreement_id == agreement_id).order_by(OriginRule.hs_code_prefix).all()
