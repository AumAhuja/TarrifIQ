"""Currency FX normalization and Origin Evidence / Certificate management endpoints."""

from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.config.settings import DATA_DIR
from app.database.models import HSClassification, HSVersion, OriginCertificate
from app.database.schemas import CurrencyRateOut, OriginCertificateIn, OriginCertificateOut
from app.database.session import get_db
from app.normalization.country_mapper import normalize_country_code
from app.services.currency_service import list_current_rates, refresh_fx_rates

router = APIRouter(tags=["Currency, Evidence & HS"])


@router.get("/currency/rates", response_model=List[CurrencyRateOut])
def api_list_currency_rates(db: Session = Depends(get_db)):
    return list_current_rates(db)


@router.post("/currency/refresh")
def api_refresh_currency_rates(db: Session = Depends(get_db)):
    return refresh_fx_rates(db)


@router.get("/evidence", response_model=List[OriginCertificateOut])
def api_list_evidence(bom_id: Optional[str] = Query(None), db: Session = Depends(get_db)):
    q = db.query(OriginCertificate)
    if bom_id:
        q = q.filter(OriginCertificate.bom_id == bom_id)
    return q.order_by(desc(OriginCertificate.created_at)).limit(100).all()


@router.post("/evidence", response_model=OriginCertificateOut)
def api_create_evidence(payload: OriginCertificateIn, db: Session = Depends(get_db)):
    data = payload.model_dump()
    data["country"] = normalize_country_code(data["country"]) or data["country"].upper()
    cert = OriginCertificate(**data)
    db.add(cert)
    db.commit()
    db.refresh(cert)
    return cert


@router.post("/evidence/upload", response_model=OriginCertificateOut)
async def api_upload_evidence_document(
    file: UploadFile = File(...),
    document_name: str = Form(...),
    certificate_type: str = Form("COO"),
    issuing_organization: str = Form(...),
    country: str = Form(...),
    issue_date: str = Form(...),
    valid_to: Optional[str] = Form(None),
    bom_id: Optional[str] = Form(None),
    component_name: Optional[str] = Form(None),
    notes: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    ev_dir = DATA_DIR / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(file.filename or "certificate.pdf").name
    dest = ev_dir / safe_name
    dest.write_bytes(await file.read())

    cert = OriginCertificate(
        document_name=document_name,
        certificate_type=certificate_type.upper(),
        issuing_organization=issuing_organization,
        country=normalize_country_code(country) or country.upper(),
        issue_date=issue_date,
        valid_to=valid_to,
        bom_id=bom_id or None,
        component_name=component_name or None,
        verification_status="USER_UPLOADED",
        source_or_file_ref=str(dest),
        notes=notes,
    )
    db.add(cert)
    db.commit()
    db.refresh(cert)
    return cert


@router.delete("/evidence/{cert_id}")
def api_delete_evidence(cert_id: str, db: Session = Depends(get_db)):
    cert = db.query(OriginCertificate).filter(OriginCertificate.cert_id == cert_id).first()
    if not cert:
        raise HTTPException(status_code=404, detail="Certificate not found.")
    db.delete(cert)
    db.commit()
    return {"status": "deleted", "cert_id": cert_id}


@router.get("/hs/versions")
def api_hs_versions(db: Session = Depends(get_db)):
    return db.query(HSVersion).all()


@router.get("/hs/classifications")
def api_hs_classifications(q: Optional[str] = Query(None), db: Session = Depends(get_db)):
    query = db.query(HSClassification)
    if q:
        pat = f"%{q.strip()}%"
        query = query.filter((HSClassification.hs_code.ilike(pat)) | (HSClassification.description.ilike(pat)))
    return query.order_by(HSClassification.hs_code).limit(100).all()
