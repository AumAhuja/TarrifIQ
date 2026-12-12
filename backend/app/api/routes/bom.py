"""Bill of Materials (BOM) CRUD, catalog search, and CSV/XLSX upload endpoints."""

import io
import re
import uuid
from typing import List, Optional
import pandas as pd
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import case, desc, or_
from sqlalchemy.orm import Session

from app.database.models import BOM, BOMComponent, CatalogComponent, Product
from app.database.repositories import create_bom
from app.database.schemas import BOMCreateIn, BOMOut, BOMUpdateIn, CatalogComponentOut
from app.database.session import get_db
from app.knowledge_graph.graph_builder import rebuild_knowledge_graph
from app.normalization.country_mapper import normalize_country_code
from app.normalization.hs_normalizer import normalize_hs_code, try_normalize_hs_code

router = APIRouter(prefix="/bom", tags=["BOM"])


@router.get("", response_model=List[BOMOut])
def api_list_boms(
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    q = db.query(BOM)
    if search:
        pat = f"%{search.strip()}%"
        q = q.filter(or_(BOM.product_name.ilike(pat), BOM.hs_code.ilike(pat), BOM.source_dataset.ilike(pat)))
    costed_rank = case((BOM.ex_works_price.isnot(None) & (BOM.ex_works_price > 0), 0), else_=1)
    demo_rank = case((BOM.verification_status == "ILLUSTRATIVE_DEMO", 0), else_=1)
    return q.order_by(costed_rank, demo_rank, desc(BOM.created_at)).limit(300).all()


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

    for comp in data["components"]:
        if comp.get("supplier_country"):
            comp["supplier_country"] = normalize_country_code(comp["supplier_country"])
        if comp.get("country_of_origin"):
            comp["country_of_origin"] = normalize_country_code(comp["country_of_origin"])
        if comp.get("hs_code"):
            norm_c = try_normalize_hs_code(comp["hs_code"])
            comp["hs_code"] = norm_c.digits if norm_c else comp["hs_code"]
        if not comp.get("component_id"):
            comp["component_id"] = str(uuid.uuid4())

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
            cdict = comp.model_dump()
            if cdict.get("supplier_country"):
                cdict["supplier_country"] = normalize_country_code(cdict["supplier_country"])
            if cdict.get("country_of_origin"):
                cdict["country_of_origin"] = normalize_country_code(cdict["country_of_origin"])
            if cdict.get("hs_code"):
                norm_c = try_normalize_hs_code(cdict["hs_code"])
                cdict["hs_code"] = norm_c.digits if norm_c else cdict["hs_code"]
            if not cdict.get("component_id"):
                cdict["component_id"] = str(uuid.uuid4())
            db.add(BOMComponent(bom_id=bom_id, **cdict))

    db.commit()
    db.refresh(bom)
    rebuild_knowledge_graph(db)
    return bom


@router.delete("/{bom_id}")
def api_delete_bom(bom_id: str, db: Session = Depends(get_db)):
    bom = db.query(BOM).filter(BOM.bom_id == bom_id).first()
    if not bom:
        raise HTTPException(status_code=404, detail=f"BOM '{bom_id}' not found.")
    db.delete(bom)
    db.commit()
    rebuild_knowledge_graph(db)
    return {"status": "deleted", "bom_id": bom_id}


@router.post("/upload", response_model=BOMOut)
async def api_upload_bom(
    file: UploadFile = File(...),
    product_name: str = Form("Uploaded Product BOM"),
    hs_code: str = Form("850760"),
    final_product_value: Optional[float] = Form(None),
    ex_works_price: Optional[float] = Form(None),
    fob_value: Optional[float] = Form(None),
    currency: str = Form("INR"),
    db: Session = Depends(get_db),
):
    try:
        hs_norm = normalize_hs_code(hs_code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    raw_bytes = await file.read()
    filename = (file.filename or "bom.csv").lower()

    try:
        if filename.endswith(".csv"):
            df = pd.read_csv(io.BytesIO(raw_bytes), dtype=str).fillna("")
        elif filename.endswith((".xlsx", ".xls")):
            df = pd.read_excel(io.BytesIO(raw_bytes), dtype=str).fillna("")
        else:
            raise HTTPException(status_code=400, detail="Only .csv, .xlsx, or .xls BOM files are supported.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse BOM file: {exc}") from exc

    df.columns = [re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_") for c in df.columns]
    components = []
    total_cost = 0.0
    has_any_cost = False

    for row in df.to_dict(orient="records"):
        name = (row.get("component_name") or row.get("component") or row.get("name") or row.get("value") or "").strip()
        if not name:
            continue
        cost_str = str(row.get("component_cost") or row.get("cost") or row.get("price") or "").replace(",", "").strip()
        cost_val: Optional[float] = None
        if cost_str:
            try:
                cost_val = float(cost_str)
                total_cost += cost_val
                has_any_cost = True
            except ValueError:
                cost_val = None

        qty_str = str(row.get("quantity") or row.get("component_quantity") or row.get("qty") or "1").replace(",", "").strip()
        try:
            qty_val = float(qty_str) if qty_str else 1.0
        except ValueError:
            qty_val = 1.0

        mass_str = str(row.get("component_mass") or row.get("mass") or "").replace(",", "").strip()
        mass_val: Optional[float] = None
        if mass_str:
            try:
                mass_val = float(mass_str)
            except ValueError:
                mass_val = None

        origin_country = normalize_country_code(row.get("country_of_origin") or row.get("origin_country") or row.get("origin"))
        supplier_country = normalize_country_code(row.get("supplier_country") or row.get("supplier"))
        comp_hs = try_normalize_hs_code(row.get("component_hs_code") or row.get("hs_code"))
        origin_status = (row.get("origin_status") or "").strip().upper()
        if origin_status not in {"ORIGINATING", "NON_ORIGINATING", "UNKNOWN"}:
            origin_status = "UNKNOWN"

        components.append(
            {
                "component_id": str(uuid.uuid4()),
                "component_name": name,
                "hs_code": comp_hs.digits if comp_hs else (row.get("hs_code") or None),
                "mpn": (row.get("mpn") or row.get("manufacturer_part_number") or "").strip() or None,
                "supplier_name": (row.get("supplier_name") or "").strip() or None,
                "supplier_country": supplier_country,
                "country_of_origin": origin_country,
                "component_cost": cost_val,
                "currency": (row.get("currency") or currency).upper(),
                "quantity": qty_val if qty_val > 0 else 1.0,
                "unit": (row.get("component_unit") or row.get("unit") or "unit").strip(),
                "component_mass": mass_val,
                "mass_unit": (row.get("mass_unit") or "g").strip(),
                "manufacturing_process": (row.get("manufacturing_process") or row.get("process") or "").strip() or None,
                "origin_status": origin_status,
                "evidence_reference": (row.get("evidence_source") or row.get("evidence_reference") or row.get("evidence") or "").strip() or None,
                "verification_status": "USER_UPLOADED",
            }
        )

    if not components:
        raise HTTPException(status_code=400, detail="No valid BOM component rows found in uploaded file.")

    bom = create_bom(
        db,
        {
            "product_name": product_name,
            "hs_code": hs_norm.digits,
            "final_product_value": final_product_value or (total_cost if has_any_cost and total_cost > 0 else None),
            "ex_works_price": ex_works_price,
            "fob_value": fob_value,
            "currency": currency.upper(),
            "source_dataset": f"User Upload ({file.filename})",
            "verification_status": "USER_UPLOADED",
            "is_sample": False,
            "notes": f"Uploaded from {file.filename}",
            "components": components,
        },
    )
    rebuild_knowledge_graph(db)
    return bom
