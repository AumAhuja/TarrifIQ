"""Database repository helpers for tariffs, historical snapshots, agreements, BOMs, and compliance analyses."""

import json
from typing import Dict, List, Optional, Tuple
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.database.models import (
    Agreement,
    BOM,
    BOMComponent,
    ComplianceAnalysis,
    DataSource,
    OriginRule,
    TariffChangeLog,
    TariffCommitment,
    TariffRecord,
    utc_now,
)


def upsert_tariff_record(db: Session, payload: Dict) -> Tuple[TariffRecord, bool, List[TariffChangeLog]]:
    """
    Insert a tariff record while preserving historical snapshots.
    Returns (record, is_duplicate, change_logs).
    """
    hs_code = payload["hs_code"]
    imp = payload["importing_country"]
    jur = payload.get("jurisdiction")
    exp = payload.get("exporting_country")
    duty_type = payload.get("duty_type", "MFN_DUTY")
    duty_scope = payload.get("duty_scope", "IMPORT")
    content_hash = payload["content_hash"]

    q_existing = db.query(TariffRecord).filter(
        TariffRecord.importing_country == imp,
        TariffRecord.exporting_country == exp,
        TariffRecord.hs_code == hs_code,
        TariffRecord.duty_type == duty_type,
        TariffRecord.duty_scope == duty_scope,
        TariffRecord.is_current == True,  # noqa: E712
    )
    if jur is not None:
        q_existing = q_existing.filter(TariffRecord.jurisdiction == jur)
    existing_current = q_existing.first()

    if existing_current and existing_current.content_hash == content_hash:
        # Identical snapshot already stored; update retrieved_at timestamp only
        existing_current.retrieved_at = payload.get("retrieved_at", utc_now())
        db.commit()
        db.refresh(existing_current)
        return existing_current, True, []

    change_logs: List[TariffChangeLog] = []
    if existing_current:
        # Archive previous snapshot instead of overwriting!
        existing_current.is_current = False

        tracked_fields = [
            ("mfn_rate", existing_current.mfn_rate, payload.get("mfn_rate")),
            ("mfn_rate_text", existing_current.mfn_rate_text, payload.get("mfn_rate_text")),
            ("preferential_rate", existing_current.preferential_rate, payload.get("preferential_rate")),
            ("preferential_rate_text", existing_current.preferential_rate_text, payload.get("preferential_rate_text")),
            ("effective_from", existing_current.effective_from, payload.get("effective_from")),
            (
                "additional_duties_or_measures",
                json.dumps(existing_current.additional_duties_or_measures or [], sort_keys=True),
                json.dumps(payload.get("additional_duties_or_measures") or [], sort_keys=True),
            ),
        ]
        for field_name, old_val, new_val in tracked_fields:
            if old_val != new_val:
                log = TariffChangeLog(
                    record_id=existing_current.record_id,
                    hs_code=hs_code,
                    importing_country=imp,
                    exporting_country=exp,
                    duty_type=duty_type,
                    field_changed=field_name,
                    old_value=None if old_val is None else str(old_val),
                    new_value=None if new_val is None else str(new_val),
                    effective_date=payload.get("effective_from"),
                    source_name=payload["source_name"],
                    source_url=payload["source_url"],
                )
                db.add(log)
                change_logs.append(log)

    new_record = TariffRecord(**payload, is_current=True)
    db.add(new_record)
    db.commit()
    db.refresh(new_record)
    return new_record, False, change_logs


def search_tariffs(
    db: Session,
    importing_country: Optional[str] = None,
    exporting_country: Optional[str] = None,
    hs_code: Optional[str] = None,
    query: Optional[str] = None,
    include_historical: bool = False,
    limit: int = 50,
) -> List[TariffRecord]:
    q = db.query(TariffRecord)
    if not include_historical:
        q = q.filter(TariffRecord.is_current == True)  # noqa: E712
    if importing_country:
        q = q.filter(TariffRecord.importing_country == importing_country.upper())
    if exporting_country:
        exp_upper = exporting_country.upper()
        q = q.filter(
            or_(
                TariffRecord.exporting_country == exp_upper,
                TariffRecord.exporting_country.is_(None),
            )
        )
    if hs_code:
        digits = "".join(ch for ch in hs_code if ch.isdigit())
        q = q.filter(TariffRecord.hs_code.like(f"{digits}%"))
    if query:
        like_pat = f"%{query.strip()}%"
        q = q.filter(
            or_(
                TariffRecord.product_description.ilike(like_pat),
                TariffRecord.raw_product_description.ilike(like_pat),
                TariffRecord.hs_code.ilike(like_pat),
            )
        )
    return q.order_by(desc(TariffRecord.retrieved_at)).limit(limit).all()


def get_tariff_history(
    db: Session,
    hs_code: Optional[str] = None,
    importing_country: Optional[str] = None,
    limit: int = 100,
) -> Tuple[List[TariffRecord], List[TariffChangeLog]]:
    rec_q = db.query(TariffRecord)
    log_q = db.query(TariffChangeLog)
    if hs_code:
        digits = "".join(ch for ch in hs_code if ch.isdigit())
        rec_q = rec_q.filter(TariffRecord.hs_code.like(f"{digits}%"))
        log_q = log_q.filter(TariffChangeLog.hs_code.like(f"{digits}%"))
    if importing_country:
        imp = importing_country.upper()
        rec_q = rec_q.filter(TariffRecord.importing_country == imp)
        log_q = log_q.filter(TariffChangeLog.importing_country == imp)

    snapshots = rec_q.order_by(desc(TariffRecord.retrieved_at)).limit(limit).all()
    changes = log_q.order_by(desc(TariffChangeLog.detected_at)).limit(limit).all()
    return snapshots, changes


def find_applicable_agreements(db: Session, country_a: str, country_b: str) -> List[Agreement]:
    a = country_a.upper()
    b = country_b.upper()
    agreements = db.query(Agreement).all()
    matched = []
    for ag in agreements:
        parties = [p.upper() for p in (ag.parties or [])]
        if a in parties and b in parties and a != b:
            matched.append(ag)
    return matched


def find_origin_rules_for_hs(db: Session, agreement_id: str, hs_code: str) -> List[OriginRule]:
    digits = "".join(ch for ch in hs_code if ch.isdigit())
    rules = db.query(OriginRule).filter(OriginRule.agreement_id == agreement_id).all()
    matched = []
    for rule in rules:
        prefix = "".join(ch for ch in rule.hs_code_prefix if ch.isdigit())
        if prefix and digits.startswith(prefix):
            matched.append(rule)
    # Sort longest/most-specific HS prefix first, preferring HUMAN_VERIFIED over unreviewed extractions
    matched.sort(
        key=lambda r: (
            len("".join(c for c in r.hs_code_prefix if c.isdigit())),
            1 if (r.verification_status or "").upper() == "HUMAN_VERIFIED" else 0,
        ),
        reverse=True,
    )
    return matched


def create_bom(db: Session, payload: Dict) -> BOM:
    components_data = payload.pop("components", [])
    bom = BOM(**payload)
    db.add(bom)
    db.flush()
    for comp in components_data:
        db.add(BOMComponent(bom_id=bom.bom_id, **comp))
    db.commit()
    db.refresh(bom)
    return bom


def save_compliance_analysis(db: Session, payload: Dict) -> ComplianceAnalysis:
    analysis = ComplianceAnalysis(**payload)
    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    return analysis


def list_data_sources(db: Session) -> List[DataSource]:
    return db.query(DataSource).order_by(DataSource.country, DataSource.source_id).all()


def get_commitments_for_route(
    db: Session, agreement_id: str, importing_country: str, exporting_country: str, hs_code: str
) -> List[TariffCommitment]:
    digits = "".join(ch for ch in hs_code if ch.isdigit())
    rows = (
        db.query(TariffCommitment)
        .filter(
            TariffCommitment.agreement_id == agreement_id,
            TariffCommitment.importing_country == importing_country.upper(),
            TariffCommitment.exporting_country == exporting_country.upper(),
        )
        .all()
    )
    matched = [r for r in rows if digits.startswith("".join(c for c in r.hs_code if c.isdigit()))]
    matched.sort(key=lambda r: len("".join(c for c in r.hs_code if c.isdigit())), reverse=True)
    return matched
