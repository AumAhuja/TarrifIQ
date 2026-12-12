"""Bill of Materials (BOM) CRUD, catalog search, and CSV/XLSX upload endpoints."""

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import case, desc, func, or_
from sqlalchemy.orm import Session

from app.database.models import BOM, BOMComponent, CatalogComponent, Product
from app.database.repositories import create_bom
from app.database.schemas import BOMCreateIn, BOMOut, BOMUpdateIn, CatalogComponentOut
from app.database.session import get_db
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph
from app.normalization.country_mapper import get_country_name, normalize_country_code
from app.normalization.hs_normalizer import normalize_hs_code, try_normalize_hs_code
from app.services.bom_enrichment_service import enrich_bom_components
from app.services.bom_validation_engine import (
    BOMParseError,
    PLACEHOLDER_STRINGS,
    build_components_from_raw_rows,
    detect_column_mapping,
    determine_field_requirements,
    parse_raw_upload_file,
    validate_bom_against_context,
)


def _normalize_component_dict(cdict: dict) -> dict:
    if cdict.get("supplier_country"):
        cdict["supplier_country"] = normalize_country_code(cdict["supplier_country"])

    raw_coo = str(cdict.get("country_of_origin") or "").strip()
    raw_code = str(cdict.get("origin_country_code") or "").strip()

    if raw_coo.lower() in PLACEHOLDER_STRINGS:
        raw_coo = ""
    if raw_code.lower() in PLACEHOLDER_STRINGS:
        raw_code = ""

    code_norm = normalize_country_code(raw_code) if raw_code else (normalize_country_code(raw_coo) if raw_coo else None)
    if raw_coo:
        cdict["country_of_origin"] = raw_coo
        cdict["origin_country_code"] = code_norm
    elif code_norm:
        cdict["origin_country_code"] = code_norm
        cdict["country_of_origin"] = get_country_name(code_norm) if code_norm else None
    else:
        cdict["country_of_origin"] = None
        cdict["origin_country_code"] = None

    raw_status = str(cdict.get("origin_status") or "").strip().upper()
    if raw_status in {"ORIGINATING", "NON_ORIGINATING", "DECLARED", "DECLARED_TEST", "UNKNOWN"}:
        cdict["origin_status"] = raw_status
    elif raw_status:
        cdict["origin_status"] = raw_status
    else:
        cdict["origin_status"] = "UNKNOWN"

    if cdict.get("hs_code"):
        norm_c = try_normalize_hs_code(cdict["hs_code"])
        cdict["hs_code"] = norm_c.digits if norm_c else cdict["hs_code"]
        if not cdict.get("original_hs_code"):
            cdict["original_hs_code"] = cdict["hs_code"]
    if not cdict.get("component_id"):
        cdict["component_id"] = str(uuid.uuid4())

    qty = float(cdict.get("quantity") or 1.0)
    qty = qty if qty > 0 else 1.0
    cdict["quantity"] = qty
    unit_p = cdict.get("unit_price")
    comp_c = cdict.get("component_cost")
    basis = (cdict.get("cost_basis") or "UNKNOWN").upper()

    if basis == "UNIT_X_QTY" and unit_p is not None:
        cdict["component_cost"] = round(float(unit_p) * qty, 4)
    elif comp_c is not None:
        cdict["cost_basis"] = "UNIT_X_QTY" if (unit_p is not None and basis == "UNIT_X_QTY") else "LINE_ITEM_TOTAL"
    elif unit_p is not None:
        cdict["component_cost"] = round(float(unit_p) * qty, 4)
        cdict["cost_basis"] = "UNIT_X_QTY"
    else:
        cdict["cost_basis"] = "UNKNOWN"

    if cdict.get("hs_human_confirmed") and cdict.get("hs_code"):
        cdict["hs_verification_status"] = "HUMAN_CONFIRMED"
    elif not cdict.get("hs_code"):
        cdict["hs_verification_status"] = "UNCLASSIFIED"
    return cdict

router = APIRouter(prefix="/bom", tags=["BOM"])


@router.get("", response_model=List[BOMOut])
def api_list_boms(
    search: Optional[str] = Query(None),
    user_only: bool = Query(False),
    validated_only: bool = Query(False),
    db: Session = Depends(get_db),
):
    q = db.query(BOM)
    if user_only or validated_only:
        q = q.filter(
            BOM.is_sample == False,  # noqa: E712
            BOM.verification_status == "USER_UPLOADED",
        )
    if validated_only:
        q = q.filter(
            BOM.workflow_state.in_(["READY_FOR_COMPLIANCE", "EVALUATED"]),
            BOM.hs_code.isnot(None),
            BOM.hs_code != "",
            BOM.hs_code != "000000",
        )
    if search:
        pat = f"%{search.strip()}%"
        q = q.filter(or_(BOM.product_name.ilike(pat), BOM.hs_code.ilike(pat), BOM.source_dataset.ilike(pat)))
    if user_only or validated_only:
        return q.order_by(desc(BOM.updated_at), desc(BOM.created_at)).limit(300).all()
    costed_rank = case((BOM.ex_works_price.isnot(None) & (BOM.ex_works_price > 0), 0), else_=1)
    demo_rank = case((BOM.verification_status == "ILLUSTRATIVE_DEMO", 0), else_=1)
    return q.order_by(costed_rank, demo_rank, desc(BOM.created_at)).limit(300).all()


class BOMRequirementsRequest(BaseModel):
    exporting_country: str = "IN"
    importing_country: str = "GB"
    hs_code: str = ""
    agreement_id: Optional[str] = None
    rvc_method_override: Optional[str] = None


class BOMMappingConfirmRequest(BaseModel):
    column_mapping: Dict[str, str]
    exporting_country: str = "IN"
    importing_country: str = "GB"
    hs_code: Optional[str] = None
    agreement_id: Optional[str] = None
    rvc_method_override: Optional[str] = None


class BOMRevalidateRequest(BOMUpdateIn):
    exporting_country: str = "IN"
    importing_country: str = "GB"
    agreement_id: Optional[str] = None
    rvc_method_override: Optional[str] = None


@router.post("/requirements")
def api_get_bom_requirements(payload: BOMRequirementsRequest, db: Session = Depends(get_db)):
    return determine_field_requirements(
        db,
        exporting_country=payload.exporting_country,
        importing_country=payload.importing_country,
        hs_code=payload.hs_code,
        agreement_id=payload.agreement_id,
        rvc_method_override=payload.rvc_method_override,
    )


@router.get("/catalog/components", response_model=List[CatalogComponentOut])
def api_search_catalog_components(
    q: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    limit: int = Query(30, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(CatalogComponent)
    if q:
        pat = f"%{q.strip()}%"
        query = query.filter(
            or_(
                CatalogComponent.mpn.ilike(pat),
                CatalogComponent.component_name.ilike(pat),
                CatalogComponent.manufacturer.ilike(pat),
                CatalogComponent.description.ilike(pat),
            )
        )
    if category:
        query = query.filter(CatalogComponent.category.ilike(f"%{category.strip()}%"))
    return query.limit(limit).all()


@router.get("/{bom_id}", response_model=BOMOut)
def api_get_bom(bom_id: str, db: Session = Depends(get_db)):
    bom = db.query(BOM).filter(BOM.bom_id == bom_id).first()
    if not bom:
        raise HTTPException(status_code=404, detail=f"BOM '{bom_id}' not found.")
    return bom


@router.post("", response_model=BOMOut)
def api_create_bom(payload: BOMCreateIn, db: Session = Depends(get_db)):
    try:
        hs_norm = normalize_hs_code(payload.hs_code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    data = payload.model_dump()
    data["hs_code"] = hs_norm.digits
    if not data.get("product_id"):
        prod = Product(
            product_id=str(uuid.uuid4()),
            product_name=data["product_name"],
            product_description=data.get("product_description"),
            hs_code=hs_norm.digits,
            hs_version=data.get("hs_version", "HS_2022"),
            source_dataset=data.get("source_dataset") or "User Created",
            verification_status=data.get("verification_status", "USER_ENTERED"),
        )
        db.add(prod)
        db.flush()
        data["product_id"] = prod.product_id

    data["components"] = [_normalize_component_dict(comp) for comp in data["components"]]

    bom = create_bom(db, data)
    rebuild_knowledge_graph(db)
    return bom


@router.put("/{bom_id}", response_model=BOMOut)
def api_update_bom(bom_id: str, payload: BOMUpdateIn, db: Session = Depends(get_db)):
    bom = db.query(BOM).filter(BOM.bom_id == bom_id).first()
    if not bom:
        raise HTTPException(status_code=404, detail=f"BOM '{bom_id}' not found.")

    if payload.product_name is not None:
        bom.product_name = payload.product_name
    if payload.product_description is not None:
        bom.product_description = payload.product_description
    if payload.hs_code is not None:
        try:
            bom.hs_code = normalize_hs_code(payload.hs_code).digits
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload.hs_version is not None:
        bom.hs_version = payload.hs_version
    if payload.final_product_value is not None:
        bom.final_product_value = payload.final_product_value
    if payload.ex_works_price is not None:
        bom.ex_works_price = payload.ex_works_price
    if payload.fob_value is not None:
        bom.fob_value = payload.fob_value
    if payload.customs_value is not None:
        bom.customs_value = payload.customs_value
    if payload.currency is not None:
        bom.currency = payload.currency.upper()
    if payload.notes is not None:
        bom.notes = payload.notes

    if payload.components is not None:
        db.query(BOMComponent).filter(BOMComponent.bom_id == bom_id).delete()
        for comp in payload.components:
            cdict = _normalize_component_dict(comp.model_dump())
            db.add(BOMComponent(bom_id=bom_id, **cdict))

    # Any raw PUT mutation requires revalidation before FTA compliance eligibility
    if any(
        v is not None
        for v in (
            payload.hs_code,
            payload.final_product_value,
            payload.ex_works_price,
            payload.fob_value,
            payload.customs_value,
            payload.currency,
            payload.components,
        )
    ):
        bom.workflow_state = "NEEDS_USER_INPUT"

    db.commit()
    db.refresh(bom)
    rebuild_knowledge_graph(db)
    return bom


@router.post("/{bom_id}/enrich")
def api_enrich_bom(
    bom_id: str,
    include_catalog_prices: bool = Query(True),
    include_linked_evidence: bool = Query(True),
    include_hs_suggestions: bool = Query(True),
    db: Session = Depends(get_db),
):
    try:
        stats = enrich_bom_components(
            db,
            bom_id,
            include_catalog_prices=include_catalog_prices,
            include_linked_evidence=include_linked_evidence,
            include_hs_suggestions=include_hs_suggestions,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    rebuild_knowledge_graph(db)
    bom = db.query(BOM).filter(BOM.bom_id == bom_id).first()
    return {"stats": stats, "bom": BOMOut.model_validate(bom)}


@router.post("/{bom_id}/duplicate-illustrative", response_model=BOMOut)
def api_duplicate_as_illustrative_bom(bom_id: str, db: Session = Depends(get_db)):
    src = db.query(BOM).filter(BOM.bom_id == bom_id).first()
    if not src:
        raise HTTPException(status_code=404, detail=f"BOM '{bom_id}' not found.")
    cloned_components = [
        _normalize_component_dict(
            {
                "component_id": str(uuid.uuid4()),
                "component_name": c.component_name,
                "hs_code": c.hs_code,
                "mpn": c.mpn,
                "manufacturer": c.manufacturer,
                "supplier_name": c.supplier_name,
                "supplier_country": c.supplier_country,
                "country_of_origin": c.country_of_origin,
                "origin_country_code": c.origin_country_code,
                "manufacturing_location": c.manufacturing_location,
                "manufacturing_process": c.manufacturing_process,
                "component_cost": c.component_cost,
                "unit_price": c.unit_price,
                "cost_basis": c.cost_basis,
                "price_source": c.price_source,
                "price_retrieval_date": c.price_retrieval_date,
                "price_verification_status": "ILLUSTRATIVE_UNVERIFIED"
                if (c.component_cost is not None or c.unit_price is not None)
                else "UNVERIFIED",
                "currency": c.currency,
                "quantity": c.quantity,
                "unit": c.unit,
                "component_mass": c.component_mass,
                "mass_unit": c.mass_unit,
                "material": c.material,
                "original_hs_code": c.original_hs_code or c.hs_code,
                "original_hs_version": c.original_hs_version or c.hs_version or "HS_2022",
                "suggested_hs_code": c.suggested_hs_code,
                "hs_confidence": c.hs_confidence,
                "hs_classification_source": c.hs_classification_source,
                "hs_verification_status": c.hs_verification_status,
                "hs_human_confirmed": bool(c.hs_human_confirmed),
                "hs_version": c.hs_version or "HS_2022",
                "origin_status": c.origin_status,
                "origin_evidence_type": "ILLUSTRATIVE_DEMO" if c.origin_status != "UNKNOWN" else None,
                "origin_verification_status": "ILLUSTRATIVE_UNVERIFIED" if c.origin_status != "UNKNOWN" else "UNKNOWN",
                "evidence_reference": f"Illustrative editable draft cloned from {src.product_name}",
                "verification_status": "ILLUSTRATIVE_DEMO",
                "datasheet_url": c.datasheet_url,
            }
        )
        for c in src.components
    ]
    base_name = src.product_name.replace(" [Illustrative Draft]", "").strip()
    clone = create_bom(
        db,
        {
            "product_id": src.product_id,
            "product_name": f"{base_name} [Illustrative Draft]"[:250],
            "product_description": f"Editable illustrative draft cloned from source BOM '{src.product_name}' (original preserved unchanged).",
            "hs_code": src.hs_code,
            "hs_version": src.hs_version or "HS_2022",
            "final_product_value": src.final_product_value,
            "ex_works_price": src.ex_works_price,
            "fob_value": src.fob_value,
            "customs_value": src.customs_value,
            "currency": src.currency,
            "source_dataset": f"DEMO_NAMESPACE::Editable Draft from {src.source_dataset or src.bom_id}",
            "verification_status": "ILLUSTRATIVE_DEMO",
            "data_quality_tag": "ILLUSTRATIVE_DEMO",
            "is_sample": True,
            "notes": f"Cloned from {src.bom_id} so original source data remains untouched.",
            "components": cloned_components,
        },
    )
    rebuild_knowledge_graph(db)
    return clone


@router.delete("/{bom_id}")
def api_delete_bom(bom_id: str, db: Session = Depends(get_db)):
    bom = db.query(BOM).filter(BOM.bom_id == bom_id).first()
    if not bom:
        raise HTTPException(status_code=404, detail=f"BOM '{bom_id}' not found.")
    db.delete(bom)
    db.commit()
    rebuild_knowledge_graph(db)
    return {"status": "deleted", "bom_id": bom_id}


@router.get("/{bom_id}/validate")
def api_validate_bom(
    bom_id: str,
    exporting_country: str = Query("IN"),
    importing_country: str = Query("GB"),
    hs_code: Optional[str] = Query(None),
    agreement_id: Optional[str] = Query(None),
    rvc_method_override: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    bom = db.query(BOM).filter(BOM.bom_id == bom_id).first()
    if not bom:
        raise HTTPException(status_code=404, detail=f"BOM '{bom_id}' not found.")
    report = validate_bom_against_context(
        db,
        bom,
        exporting_country=exporting_country,
        importing_country=importing_country,
        hs_code=hs_code or bom.hs_code,
        agreement_id=agreement_id,
        rvc_method_override=rvc_method_override,
    )
    bom.workflow_state = report["workflow_state"]
    bom.validation_report_json = report
    db.commit()
    db.refresh(bom)
    return {"bom": BOMOut.model_validate(bom), "validation_report": report}


@router.post("/{bom_id}/confirm-mapping")
def api_confirm_bom_mapping(
    bom_id: str,
    payload: BOMMappingConfirmRequest,
    db: Session = Depends(get_db),
):
    bom = db.query(BOM).filter(BOM.bom_id == bom_id).first()
    if not bom:
        raise HTTPException(status_code=404, detail=f"BOM '{bom_id}' not found.")
    headers = bom.original_headers_json or []
    raw_rows = bom.raw_upload_rows_json or []
    if not headers or not raw_rows:
        raise HTTPException(status_code=400, detail="Original uploaded headers/rows are unavailable for remapping.")

    new_mapping = detect_column_mapping(headers, mapping_override=payload.column_mapping)
    comp_dicts, extra_cols = build_components_from_raw_rows(raw_rows, new_mapping, default_currency=bom.currency)

    db.query(BOMComponent).filter(BOMComponent.bom_id == bom_id).delete()
    for cdict in comp_dicts:
        db.add(BOMComponent(bom_id=bom_id, **_normalize_component_dict(cdict)))
    bom.column_mapping_json = new_mapping
    bom.extra_columns_json = extra_cols
    db.flush()
    db.refresh(bom)

    report = validate_bom_against_context(
        db,
        bom,
        exporting_country=payload.exporting_country,
        importing_country=payload.importing_country,
        hs_code=payload.hs_code or bom.hs_code,
        agreement_id=payload.agreement_id,
        rvc_method_override=payload.rvc_method_override,
    )
    bom.workflow_state = report["workflow_state"]
    bom.validation_report_json = report
    db.commit()
    db.refresh(bom)
    rebuild_knowledge_graph(db)
    return {"bom": BOMOut.model_validate(bom), "validation_report": report}


@router.post("/{bom_id}/revalidate")
def api_revalidate_bom(
    bom_id: str,
    payload: BOMRevalidateRequest,
    db: Session = Depends(get_db),
):
    bom = db.query(BOM).filter(BOM.bom_id == bom_id).first()
    if not bom:
        raise HTTPException(status_code=404, detail=f"BOM '{bom_id}' not found.")

    if payload.product_name is not None:
        bom.product_name = payload.product_name
    if payload.product_description is not None:
        bom.product_description = payload.product_description
    if payload.hs_code is not None:
        try:
            bom.hs_code = normalize_hs_code(payload.hs_code).digits
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload.final_product_value is not None:
        bom.final_product_value = payload.final_product_value
    if payload.ex_works_price is not None:
        bom.ex_works_price = payload.ex_works_price
    if payload.fob_value is not None:
        bom.fob_value = payload.fob_value
    if payload.customs_value is not None:
        bom.customs_value = payload.customs_value
    if payload.currency is not None:
        bom.currency = payload.currency.upper()
    if payload.notes is not None:
        bom.notes = payload.notes

    now_iso = datetime.now(timezone.utc).isoformat()
    audit_log = list(bom.user_enrichments_json or [])

    if payload.components is not None:
        existing_by_id = {c.component_id: c for c in bom.components}
        db.query(BOMComponent).filter(BOMComponent.bom_id == bom_id).delete()
        tracked_fields = [
            "component_name", "hs_code", "hs_human_confirmed", "quantity", "unit_price", "component_cost",
            "currency", "country_of_origin", "origin_country_code", "origin_status", "supplier_name", "supplier_country",
            "manufacturing_process", "mpn",
        ]
        for comp in payload.components:
            cdict = comp.model_dump()
            prev = existing_by_id.get(cdict.get("component_id") or "")
            if prev:
                # Preserve immutable original upload snapshot and custom extra columns
                if not cdict.get("original_values_json") and prev.original_values_json:
                    cdict["original_values_json"] = prev.original_values_json
                if not cdict.get("extra_attributes_json") and prev.extra_attributes_json:
                    cdict["extra_attributes_json"] = prev.extra_attributes_json
                prov = dict(prev.enrichment_provenance_json or {})
                for fld in tracked_fields:
                    old_v = getattr(prev, fld, None)
                    new_v = cdict.get(fld)
                    if new_v != old_v and (new_v is not None or old_v is not None):
                        prov[fld] = {
                            "source": "USER_PROVIDED",
                            "entry_method": "INLINE_REVALIDATE_EDIT",
                            "timestamp": now_iso,
                            "verification_status": (
                                "SUPPLIER_VERIFIED"
                                if fld in {"country_of_origin", "origin_status"}
                                and cdict.get("origin_evidence_type") in {"CERTIFICATE_OF_ORIGIN", "VERIFIED_SUPPLIER_RECORD"}
                                else (
                                    "SUPPLIER_VERIFIED"
                                    if fld in {"unit_price", "component_cost"}
                                    and cdict.get("price_verification_status") in {"VERIFIED_INVOICE", "SUPPLIER_QUOTATION"}
                                    else "USER_PROVIDED"
                                )
                            ),
                            "original_value": (prev.original_values_json or {}).get(fld, old_v)
                            if isinstance(prev.original_values_json, dict)
                            else old_v,
                            "updated_value": new_v,
                        }
                        audit_log.append(
                            {
                                "component_id": cdict.get("component_id") or prev.component_id,
                                "field": fld,
                                **prov[fld],
                            }
                        )
                cdict["enrichment_provenance_json"] = prov

            norm_c = _normalize_component_dict(cdict)
            db.add(BOMComponent(bom_id=bom_id, **norm_c))

    bom.user_enrichments_json = audit_log[-250:]
    db.flush()
    db.refresh(bom)

    report = validate_bom_against_context(
        db,
        bom,
        exporting_country=payload.exporting_country,
        importing_country=payload.importing_country,
        hs_code=payload.hs_code or bom.hs_code,
        agreement_id=payload.agreement_id,
        rvc_method_override=payload.rvc_method_override,
    )
    bom.workflow_state = report["workflow_state"]
    bom.validation_report_json = report
    db.commit()
    db.refresh(bom)
    rebuild_knowledge_graph(db)
    return {"bom": BOMOut.model_validate(bom), "validation_report": report}


@router.post("/upload", response_model=BOMOut)
async def api_upload_bom(
    file: UploadFile = File(...),
    product_name: Optional[str] = Form(None),
    hs_code: str = Form(""),
    exporting_country: str = Form("IN"),
    importing_country: str = Form("GB"),
    agreement_id: Optional[str] = Form(None),
    rvc_method: Optional[str] = Form(None),
    final_product_value: Optional[float] = Form(None),
    ex_works_price: Optional[float] = Form(None),
    fob_value: Optional[float] = Form(None),
    currency: str = Form("USD"),
    replace_bom_id: Optional[str] = Form(None),
    update_existing: bool = Form(True),
    db: Session = Depends(get_db),
):
    raw_bytes = await file.read()
    filename = file.filename or "uploaded_bom.csv"
    try:
        headers, raw_rows = parse_raw_upload_file(raw_bytes, filename)
    except BOMParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    hs_digits = ""
    if hs_code and hs_code.strip():
        try:
            hs_digits = normalize_hs_code(hs_code).digits
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    col_mapping = detect_column_mapping(headers)
    comp_dicts, extra_cols = build_components_from_raw_rows(raw_rows, col_mapping, default_currency=currency)
    normalized_comps = [_normalize_component_dict(c) for c in comp_dicts]

    resolved_name = (product_name or "").strip() or Path(filename).stem

    # Update existing uploaded BOM in place when replacing active BOM or re-uploading same filename
    existing_bom: Optional[BOM] = None
    if replace_bom_id:
        existing_bom = (
            db.query(BOM)
            .filter(BOM.bom_id == replace_bom_id, BOM.verification_status == "USER_UPLOADED")
            .first()
        )
    elif update_existing:
        existing_bom = (
            db.query(BOM)
            .filter(
                BOM.verification_status == "USER_UPLOADED",
                BOM.is_sample == False,  # noqa: E712
                func.lower(BOM.original_filename) == filename.lower(),
            )
            .order_by(desc(BOM.updated_at), desc(BOM.created_at))
            .first()
        )

    if existing_bom:
        now_iso = datetime.now(timezone.utc).isoformat()
        existing_bom.product_name = (product_name or "").strip() or existing_bom.product_name or resolved_name[:250]
        if hs_digits:
            existing_bom.hs_code = hs_digits
        if final_product_value is not None:
            existing_bom.final_product_value = final_product_value
        if ex_works_price is not None:
            existing_bom.ex_works_price = ex_works_price
        if fob_value is not None:
            existing_bom.fob_value = fob_value
        existing_bom.currency = currency.upper()
        existing_bom.source_dataset = f"User Upload ({filename})"
        existing_bom.notes = f"Updated from user upload {filename} at {now_iso}"
        existing_bom.workflow_state = "ANALYZING"
        existing_bom.original_filename = filename
        existing_bom.original_headers_json = headers
        existing_bom.column_mapping_json = col_mapping
        existing_bom.raw_upload_rows_json = raw_rows
        existing_bom.extra_columns_json = extra_cols

        db.query(BOMComponent).filter(BOMComponent.bom_id == existing_bom.bom_id).delete()
        for cdict in normalized_comps:
            db.add(BOMComponent(bom_id=existing_bom.bom_id, **cdict))

        audit_log = list(existing_bom.user_enrichments_json or [])
        audit_log.append(
            {
                "field": "file_upload",
                "source": "USER_UPLOADED",
                "entry_method": "FILE_REUPLOAD_UPDATE",
                "timestamp": now_iso,
                "verification_status": "USER_UPLOADED",
                "updated_value": filename,
            }
        )
        existing_bom.user_enrichments_json = audit_log[-250:]
        if existing_bom.product_id:
            prod = db.query(Product).filter(Product.product_id == existing_bom.product_id).first()
            if prod:
                prod.product_name = existing_bom.product_name
                prod.hs_code = existing_bom.hs_code
        db.flush()
        db.refresh(existing_bom)
        bom = existing_bom
    else:
        bom = create_bom(
            db,
            {
                "product_name": resolved_name[:250],
                "hs_code": hs_digits or "000000",
                "final_product_value": final_product_value,
                "ex_works_price": ex_works_price,
                "fob_value": fob_value,
                "currency": currency.upper(),
                "source_dataset": f"User Upload ({filename})",
                "verification_status": "USER_UPLOADED",
                "data_quality_tag": "USER_UPLOADED",
                "is_sample": False,
                "notes": f"Uploaded from {filename}",
                "workflow_state": "ANALYZING",
                "original_filename": filename,
                "original_headers_json": headers,
                "column_mapping_json": col_mapping,
                "raw_upload_rows_json": raw_rows,
                "extra_columns_json": extra_cols,
                "components": normalized_comps,
            },
        )

    report = validate_bom_against_context(
        db,
        bom,
        exporting_country=exporting_country,
        importing_country=importing_country,
        hs_code=bom.hs_code,
        agreement_id=agreement_id,
        rvc_method_override=rvc_method,
    )
    bom.workflow_state = report["workflow_state"]
    bom.validation_report_json = report
    db.commit()
    db.refresh(bom)
    rebuild_knowledge_graph(db)
    return bom
