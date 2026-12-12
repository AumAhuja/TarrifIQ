"""Normalized SQLAlchemy ORM models for TradeLens covering all 23 trade compliance entities."""

import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    Index,
)
from sqlalchemy.orm import relationship

from app.database.session import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Country(Base):
    """1. Supported countries and customs authorities."""

    __tablename__ = "countries"

    iso2 = Column(String(8), primary_key=True)
    iso3 = Column(String(8), nullable=False)
    name = Column(String(128), nullable=False)
    customs_authority = Column(String(256), nullable=False)
    primary_source_url = Column(Text, nullable=False)
    default_currency = Column(String(8), nullable=False, default="USD")


class HSVersion(Base):
    """8. Harmonized System nomenclature revisions (HS 2022, HS 2028, etc.)."""

    __tablename__ = "hs_versions"

    version_code = Column(String(32), primary_key=True)  # e.g. HS_2022, HS_2028
    label = Column(String(128), nullable=False)
    effective_from = Column(String(32), nullable=False)
    effective_to = Column(String(32), nullable=True)
    status = Column(String(32), nullable=False, default="ACTIVE")  # ACTIVE | SCHEDULED | SUPERSEDED
    source_url = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)


class HSClassification(Base):
    """7. International 6-digit HS hierarchy separate from national 8/10-digit tariff lines."""

    __tablename__ = "hs_classifications"

    id = Column(Integer, primary_key=True, autoincrement=True)
    hs_code = Column(String(16), nullable=False, index=True)
    hs_version = Column(String(32), ForeignKey("hs_versions.version_code"), nullable=False, default="HS_2022")
    level = Column(String(24), nullable=False)  # CHAPTER | HEADING | SUBHEADING | NATIONAL
    section = Column(String(16), nullable=True)
    parent_code = Column(String(16), nullable=True)
    country_code = Column(String(8), nullable=True)  # NULL for international 2/4/6-digit WCO HS
    description = Column(Text, nullable=False)
    chapter_notes = Column(Text, nullable=True)
    source_url = Column(Text, nullable=True)
    data_quality_tag = Column(String(48), nullable=False, default="VERIFIED_REAL_DATA")


class Product(Base):
    """2. Normalized catalog of products linked to BOMs and HS classifications."""

    __tablename__ = "products"

    product_id = Column(String(64), primary_key=True, default=new_uuid)
    product_name = Column(String(256), nullable=False)
    product_description = Column(Text, nullable=True)
    hs_code = Column(String(16), nullable=False, index=True)
    hs_version = Column(String(32), nullable=False, default="HS_2022")
    category = Column(String(128), nullable=True)
    source_dataset = Column(String(128), nullable=True)
    verification_status = Column(String(48), nullable=False, default="OFFICIAL_DOCUMENT")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class Supplier(Base):
    """5. Supply chain vendors/distributors/manufacturers."""

    __tablename__ = "suppliers"

    supplier_id = Column(String(64), primary_key=True, default=new_uuid)
    supplier_name = Column(String(256), nullable=False, index=True)
    supplier_country = Column(String(8), nullable=True)
    source_dataset = Column(String(128), nullable=True)
    verification_status = Column(String(48), nullable=False, default="UNVERIFIED")
    metadata_json = Column(JSON, nullable=False, default=dict)


class ManufacturingProcess(Base):
    """6. Manufacturing processes and substantial transformation metadata."""

    __tablename__ = "manufacturing_processes"

    process_id = Column(String(64), primary_key=True, default=new_uuid)
    process_name = Column(String(256), nullable=False)
    description = Column(Text, nullable=True)
    location_country = Column(String(8), nullable=True)
    is_simple_assembly = Column(Boolean, nullable=False, default=False)


class CatalogComponent(Base):
    """Reusable electronic/disassembly component library (HuggingFace 791 + Figshare 95)."""

    __tablename__ = "catalog_components"

    id = Column(Integer, primary_key=True, autoincrement=True)
    mpn = Column(String(128), nullable=True, index=True)
    component_name = Column(String(256), nullable=False, index=True)
    manufacturer = Column(String(256), nullable=True)
    manufacturer_country = Column(String(64), nullable=True)
    category = Column(String(128), nullable=True, index=True)
    description = Column(Text, nullable=True)
    suppliers_json = Column(JSON, nullable=False, default=list)
    unit_price = Column(Float, nullable=True)
    currency = Column(String(8), nullable=True)
    stock = Column(Integer, nullable=True)
    datasheet_url = Column(Text, nullable=True)
    confidence_score = Column(Float, nullable=True)
    risk_score = Column(Float, nullable=True)
    source_dataset = Column(String(128), nullable=False)
    attribution = Column(Text, nullable=True)
    suggested_hs_code = Column(String(16), nullable=True)


class TariffRecord(Base):
    """12-15. Unified normalized tariff record (MFN, Preferential, Export Duties, Trade Remedies)."""

    __tablename__ = "tariff_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    record_id = Column(String(64), unique=True, nullable=False, default=new_uuid, index=True)
    importing_country = Column(String(8), nullable=False, index=True)
    jurisdiction = Column(String(16), nullable=True, index=True)  # GB | XI | national
    exporting_country = Column(String(8), nullable=True, index=True)
    country_of_origin = Column(String(8), nullable=True, index=True)

    hs_code = Column(String(16), nullable=False, index=True)
    hs_nomenclature_version = Column(String(32), nullable=False, default="HS 2022")
    product_description = Column(Text, nullable=False)
    raw_product_description = Column(Text, nullable=True)

    duty_type = Column(String(48), nullable=False, default="MFN_DUTY", index=True)
    duty_scope = Column(String(24), nullable=False, default="IMPORT")  # IMPORT | EXPORT
    tariff_basis = Column(String(24), nullable=False, default="APPLIED")  # APPLIED | BOUND | COMMITMENT

    mfn_rate = Column(Float, nullable=True)  # Null = unknown, NEVER 0 when missing
    mfn_rate_text = Column(String(128), nullable=True)
    preferential_rate = Column(Float, nullable=True)
    preferential_rate_text = Column(String(128), nullable=True)
    other_preferential_rate = Column(Float, nullable=True)
    other_preferential_text = Column(String(128), nullable=True)
    vat_or_gst_rate = Column(Float, nullable=True)
    vat_or_gst_text = Column(String(64), nullable=True)
    currency_or_unit_if_applicable = Column(String(64), nullable=True)
    additional_duties_or_measures = Column(JSON, nullable=False, default=list)

    agreement_id = Column(String(64), nullable=True, index=True)
    trade_program = Column(String(128), nullable=True)
    exemption_code = Column(String(128), nullable=True)
    additional_code = Column(String(64), nullable=True)
    published_at = Column(String(32), nullable=True)
    effective_from = Column(String(32), nullable=True)
    effective_to = Column(String(32), nullable=True)
    retrieved_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    source_id = Column(String(64), nullable=True, index=True)
    source_organization = Column(String(256), nullable=True)
    source_name = Column(String(256), nullable=False)
    source_url = Column(Text, nullable=False)
    source_document = Column(String(512), nullable=True)
    source_version = Column(String(128), nullable=True)
    retrieval_method = Column(String(48), nullable=False, default="official_api")
    verification_status = Column(String(48), nullable=False, default="UNVERIFIED", index=True)

    content_hash = Column(String(64), nullable=False, index=True)
    is_current = Column(Boolean, nullable=False, default=True, index=True)
    data_quality_tag = Column(String(48), nullable=False, default="VERIFIED_REAL_DATA")
    notes = Column(Text, nullable=True)

    __table_args__ = (
        Index("ix_tariff_route_hs", "importing_country", "exporting_country", "hs_code", "is_current"),
    )


class TariffChangeLog(Base):
    """Audit trail of detected tariff rate, measure, or status changes."""

    __tablename__ = "tariff_change_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    record_id = Column(String(64), nullable=False, index=True)
    hs_code = Column(String(16), nullable=False, index=True)
    importing_country = Column(String(8), nullable=False)
    exporting_country = Column(String(8), nullable=True)
    duty_type = Column(String(48), nullable=False)
    field_changed = Column(String(64), nullable=False)
    old_value = Column(Text, nullable=True)
    new_value = Column(Text, nullable=True)
    effective_date = Column(String(32), nullable=True)
    source_name = Column(String(256), nullable=False)
    source_url = Column(Text, nullable=False)
    detected_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)


class CustomsNotification(Base):
    """16. Official customs notifications, amendments, and trade remedy orders."""

    __tablename__ = "customs_notifications"

    id = Column(Integer, primary_key=True, autoincrement=True)
    country_code = Column(String(8), nullable=False, index=True)
    notification_number = Column(String(128), nullable=False, index=True)
    hs_code = Column(String(16), nullable=True, index=True)
    title = Column(Text, nullable=False)
    original_language_title = Column(Text, nullable=True)
    duty_impact = Column(Text, nullable=True)
    effective_from = Column(String(32), nullable=True)
    effective_to = Column(String(32), nullable=True)
    source_url = Column(Text, nullable=False)
    retrieved_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    verification_status = Column(String(48), nullable=False, default="OFFICIAL_DOCUMENT")


class LegalDocument(Base):
    """17. Official treaties, annexes, schedules, and bulletins with SHA-256 provenance."""

    __tablename__ = "legal_documents"

    doc_id = Column(String(64), primary_key=True, default=new_uuid)
    title = Column(String(512), nullable=False)
    doc_type = Column(String(64), nullable=False)  # FTA_TEXT | ANNEX_PSR | TARIFF_SCHEDULE | BULLETIN | NOTIFICATION
    country_or_agreement = Column(String(64), nullable=False, index=True)
    source_url = Column(Text, nullable=False)
    local_path = Column(Text, nullable=True)
    published_at = Column(String(32), nullable=True)
    retrieved_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    sha256_hash = Column(String(64), nullable=True)
    page_count = Column(Integer, nullable=True)
    verification_status = Column(String(48), nullable=False, default="OFFICIAL_DOCUMENT")


class DataSource(Base):
    """18. Registered government portals, APIs, and official document sources."""

    __tablename__ = "data_sources"

    source_id = Column(String(64), primary_key=True)
    name = Column(String(256), nullable=False)
    country = Column(String(16), nullable=False, index=True)
    collection_method = Column(String(64), nullable=False)
    official_url = Column(Text, nullable=False)
    additional_urls = Column(JSON, nullable=False, default=list)
    duty_scope = Column(String(48), nullable=False, default="IMPORT")
    refresh_frequency_hours = Column(Integer, nullable=False, default=24)
    rate_limit_rpm = Column(Integer, nullable=False, default=10)
    last_attempted_at = Column(DateTime(timezone=True), nullable=True)
    last_successful_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(48), nullable=False, default="AWAITING_VERIFICATION", index=True)
    records_extracted = Column(Integer, nullable=False, default=0)
    changes_detected = Column(Integer, nullable=False, default=0)
    last_document_hash = Column(String(64), nullable=True)
    last_version = Column(String(128), nullable=True)
    error_details = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    enabled = Column(Boolean, nullable=False, default=True)


class SourceRetrievalLog(Base):
    """19. Historical execution log of every collector run and refresh check."""

    __tablename__ = "source_retrieval_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_id = Column(String(64), ForeignKey("data_sources.source_id"), nullable=False, index=True)
    attempted_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    status = Column(String(48), nullable=False)
    extraction_method = Column(String(48), nullable=False)
    records_fetched = Column(Integer, nullable=False, default=0)
    changes_detected = Column(Integer, nullable=False, default=0)
    document_hash = Column(String(64), nullable=True)
    error_message = Column(Text, nullable=True)


class Agreement(Base):
    """9. Free Trade Agreements, Regional Trade Agreements (APTA, etc.), and Preferential Schemes."""

    __tablename__ = "agreements"

    agreement_id = Column(String(64), primary_key=True)
    name = Column(String(256), nullable=False)
    short_name = Column(String(64), nullable=False)
    agreement_type = Column(String(64), nullable=False, default="BILATERAL_FTA")  # BILATERAL_FTA | REGIONAL_PTA | UNILATERAL_PREF | FRAMEWORK
    parties = Column(JSON, nullable=False, default=list)
    status = Column(String(48), nullable=False)  # IN_FORCE | SIGNED_PENDING_RATIFICATION | UNDER_NEGOTIATION | NO_AGREEMENT
    entry_into_force_date = Column(String(32), nullable=True)
    signed_date = Column(String(32), nullable=True)
    coverage = Column(String(128), nullable=True, default="Goods")
    source_url = Column(Text, nullable=False)
    source_document = Column(String(512), nullable=True)
    retrieved_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    verification_status = Column(String(48), nullable=False, default="OFFICIAL_DOCUMENT")
    summary = Column(Text, nullable=True)
    cumulation_notes = Column(Text, nullable=True)
    tolerance_de_minimis_pct = Column(Float, nullable=True)
    default_rvc_formula = Column(String(64), nullable=True, default="BUILD_DOWN")
    default_rvc_threshold = Column(Float, nullable=True)

    rules = relationship("OriginRule", back_populates="agreement", cascade="all, delete-orphan")
    commitments = relationship("TariffCommitment", back_populates="agreement", cascade="all, delete-orphan")
    party_rows = relationship("AgreementParty", back_populates="agreement", cascade="all, delete-orphan")


class AgreementParty(Base):
    """10. Normalized join table for Agreement participating countries."""

    __tablename__ = "agreement_parties"

    id = Column(Integer, primary_key=True, autoincrement=True)
    agreement_id = Column(String(64), ForeignKey("agreements.agreement_id"), nullable=False, index=True)
    country_code = Column(String(8), nullable=False, index=True)
    role = Column(String(32), nullable=False, default="PARTY")  # PARTY | BENEFICIARY | PREFERENCE_GIVER
    joined_date = Column(String(32), nullable=True)

    agreement = relationship("Agreement", back_populates="party_rows")


class OriginRule(Base):
    """11. Product-Specific Rules of Origin (PSR) and general legal provisions."""

    __tablename__ = "origin_rules"

    rule_id = Column(String(64), primary_key=True)
    agreement_id = Column(String(64), ForeignKey("agreements.agreement_id"), nullable=False, index=True)
    hs_code_prefix = Column(String(16), nullable=False, index=True)
    hs_scope_description = Column(Text, nullable=False)

    rule_type = Column(String(48), nullable=False)  # CTH | CTSH | CC | RVC | WO | SPECIFIC_PROCESS | COMBINATION | ALTERNATIVE | UNPARSED
    rule_logic = Column(String(16), nullable=False, default="AND")  # AND | OR | SINGLE
    rvc_threshold = Column(Float, nullable=True)
    rvc_method = Column(String(64), nullable=True)  # BUILD_DOWN | BUILD_UP | NET_COST | MAX_NOM | EX_WORKS | FOB
    tariff_shift_level = Column(String(16), nullable=True)  # CC | CTH | CTSH
    specific_manufacturing_process = Column(Text, nullable=True)
    exceptions_and_tolerances = Column(Text, nullable=True)
    cumulation_provisions = Column(Text, nullable=True)
    certification_requirements = Column(Text, nullable=True)

    legal_text = Column(Text, nullable=False)
    source_document = Column(String(512), nullable=False)
    source_url = Column(Text, nullable=True)
    article_reference = Column(String(128), nullable=True)
    annex_reference = Column(String(128), nullable=True)
    page_number = Column(Integer, nullable=True)
    clause_reference = Column(String(128), nullable=True)

    confidence_score = Column(Float, nullable=True)
    verification_status = Column(String(48), nullable=False, default="EXTRACTED_REQUIRES_REVIEW")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    agreement = relationship("Agreement", back_populates="rules")


class TariffCommitment(Base):
    """12. Preferential tariff staging commitments extracted from FTA tariff schedules."""

    __tablename__ = "tariff_commitments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    agreement_id = Column(String(64), ForeignKey("agreements.agreement_id"), nullable=False, index=True)
    importing_country = Column(String(8), nullable=False, index=True)
    exporting_country = Column(String(8), nullable=False, index=True)
    hs_code = Column(String(16), nullable=False, index=True)
    product_description = Column(Text, nullable=False)
    base_rate = Column(Float, nullable=True)
    base_rate_text = Column(String(64), nullable=True)
    staging_category = Column(String(64), nullable=True)
    margin_of_preference_pct = Column(Float, nullable=True)
    preferential_rate = Column(Float, nullable=True)
    preferential_rate_text = Column(String(128), nullable=True)
    effective_from = Column(String(32), nullable=True)
    source_document = Column(String(512), nullable=False)
    page_number = Column(Integer, nullable=True)
    verification_status = Column(String(48), nullable=False, default="EXTRACTED_REQUIRES_REVIEW")

    agreement = relationship("Agreement", back_populates="commitments")


class BOM(Base):
    """3. Reusable Bill of Materials header linked to Product."""

    __tablename__ = "boms"

    bom_id = Column(String(64), primary_key=True, default=new_uuid)
    product_id = Column(String(64), ForeignKey("products.product_id"), nullable=True, index=True)
    product_name = Column(String(256), nullable=False)
    product_description = Column(Text, nullable=True)
    hs_code = Column(String(16), nullable=False, index=True)
    hs_version = Column(String(32), nullable=False, default="HS_2022")
    final_product_value = Column(Float, nullable=True)
    ex_works_price = Column(Float, nullable=True)
    fob_value = Column(Float, nullable=True)
    customs_value = Column(Float, nullable=True)
    currency = Column(String(8), nullable=False, default="INR")
    source_dataset = Column(String(128), nullable=True)
    verification_status = Column(String(48), nullable=False, default="ILLUSTRATIVE_DEMO")
    data_quality_tag = Column(String(48), nullable=False, default="PUBLIC_RESEARCH_DATA")
    is_sample = Column(Boolean, nullable=False, default=False)
    notes = Column(Text, nullable=True)
    workflow_state = Column(String(32), nullable=False, default="NEEDS_USER_INPUT")
    original_filename = Column(String(256), nullable=True)
    original_headers_json = Column(JSON, nullable=True)
    column_mapping_json = Column(JSON, nullable=True)
    raw_upload_rows_json = Column(JSON, nullable=True)
    extra_columns_json = Column(JSON, nullable=True)
    validation_report_json = Column(JSON, nullable=True)
    user_enrichments_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)

    components = relationship("BOMComponent", back_populates="bom", cascade="all, delete-orphan")


class BOMComponent(Base):
    """4. Individual normalized BOM component line item."""

    __tablename__ = "bom_components"

    id = Column(Integer, primary_key=True, autoincrement=True)
    component_id = Column(String(64), nullable=False, default=new_uuid, index=True)
    bom_id = Column(String(64), ForeignKey("boms.bom_id"), nullable=False, index=True)
    parent_component_id = Column(String(64), nullable=True)

    component_name = Column(String(256), nullable=False)
    hs_code = Column(String(16), nullable=True)
    mpn = Column(String(128), nullable=True)
    manufacturer = Column(String(256), nullable=True)
    supplier_name = Column(String(256), nullable=True)
    supplier_country = Column(String(8), nullable=True)
    country_of_origin = Column(String(64), nullable=True)
    origin_country_code = Column(String(16), nullable=True)
    manufacturing_location = Column(String(128), nullable=True)
    manufacturing_process = Column(Text, nullable=True)

    component_cost = Column(Float, nullable=True)  # Line-item total cost (Nullable when missing)
    unit_price = Column(Float, nullable=True)  # Unit cost before quantity multiplication
    cost_basis = Column(String(32), nullable=False, default="UNKNOWN")  # UNIT_X_QTY | LINE_ITEM_TOTAL | UNKNOWN
    price_source = Column(String(64), nullable=True)  # SUPPLIER_CATALOG | SUPPLIER_QUOTATION | PURCHASE_INVOICE | PUBLIC_PRICE_DATA | USER_ENTERED | ILLUSTRATIVE_DEMO
    price_retrieval_date = Column(String(32), nullable=True)
    price_verification_status = Column(String(48), nullable=False, default="UNVERIFIED")

    currency = Column(String(8), nullable=False, default="INR")
    quantity = Column(Float, nullable=False, default=1.0)
    unit = Column(String(32), nullable=True, default="unit")
    component_mass = Column(Float, nullable=True)
    mass_unit = Column(String(16), nullable=True, default="g")
    material = Column(String(128), nullable=True)

    original_hs_code = Column(String(16), nullable=True)
    original_hs_version = Column(String(32), nullable=True, default="HS_2022")
    suggested_hs_code = Column(String(16), nullable=True)
    hs_confidence = Column(Float, nullable=True)
    hs_classification_source = Column(String(64), nullable=True)
    hs_verification_status = Column(String(48), nullable=False, default="UNCLASSIFIED")  # HUMAN_CONFIRMED | VERIFIED | SUGGESTED_UNVERIFIED | UNCLASSIFIED
    hs_human_confirmed = Column(Boolean, nullable=False, default=False)
    hs_version = Column(String(32), nullable=False, default="HS_2022")

    origin_status = Column(String(32), nullable=False, default="UNKNOWN")  # ORIGINATING | NON_ORIGINATING | DECLARED | DECLARED_TEST | UNKNOWN
    origin_evidence_type = Column(String(48), nullable=True)  # CERTIFICATE_OF_ORIGIN | SUPPLIER_DECLARATION | MANUFACTURING_RECORD | VERIFIED_SUPPLIER_RECORD | ILLUSTRATIVE_DEMO
    origin_verification_status = Column(String(48), nullable=False, default="UNKNOWN")  # VERIFIED | SUPPLIER_DECLARED | ILLUSTRATIVE_UNVERIFIED | UNKNOWN
    evidence_reference = Column(Text, nullable=True)  # evidence_source
    verification_status = Column(String(48), nullable=False, default="UNVERIFIED")
    datasheet_url = Column(Text, nullable=True)
    original_values_json = Column(JSON, nullable=True)
    extra_attributes_json = Column(JSON, nullable=True)
    enrichment_provenance_json = Column(JSON, nullable=True)

    bom = relationship("BOM", back_populates="components")


class ComplianceAnalysis(Base):
    """20. Traceable FTA & Rules of Origin compliance assessment record."""

    __tablename__ = "compliance_analyses"

    analysis_id = Column(String(64), primary_key=True, default=new_uuid)
    bom_id = Column(String(64), ForeignKey("boms.bom_id"), nullable=True, index=True)
    importing_country = Column(String(8), nullable=False, index=True)
    exporting_country = Column(String(8), nullable=False, index=True)
    hs_code = Column(String(16), nullable=False, index=True)
    product_name = Column(String(256), nullable=False)
    agreement_id = Column(String(64), nullable=True, index=True)
    assessment_date = Column(String(32), nullable=True)

    outcome = Column(String(48), nullable=False, index=True)
    # ELIGIBLE | NOT_ELIGIBLE | NO_APPLICABLE_FTA | INSUFFICIENT_DATA | REQUIRES_HUMAN_REVIEW
    rule_applied_id = Column(String(64), nullable=True)
    rule_summary = Column(Text, nullable=True)
    rvc_result = Column(JSON, nullable=True)
    tariff_shift_result = Column(JSON, nullable=True)
    process_check_result = Column(JSON, nullable=True)
    inputs_used = Column(JSON, nullable=False, default=dict)
    missing_information = Column(JSON, nullable=False, default=list)
    tariff_comparison = Column(JSON, nullable=False, default=dict)
    currency_normalization = Column(JSON, nullable=True)
    citations = Column(JSON, nullable=False, default=list)
    explanation = Column(Text, nullable=False)
    legal_disclaimer = Column(
        Text,
        nullable=False,
        default="Informational trade compliance assessment only; does not constitute formal legal or customs broker advice.",
    )
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    evidence_items = relationship("AssessmentEvidence", back_populates="analysis", cascade="all, delete-orphan")


class AssessmentEvidence(Base):
    """21. Individual evidence links backing a ComplianceAssessment."""

    __tablename__ = "assessment_evidence"

    id = Column(Integer, primary_key=True, autoincrement=True)
    analysis_id = Column(String(64), ForeignKey("compliance_analyses.analysis_id"), nullable=False, index=True)
    evidence_type = Column(String(64), nullable=False)  # LEGAL_RULE | TARIFF_SCHEDULE | ORIGIN_CERTIFICATE | BOM_RECORD
    source_table = Column(String(64), nullable=False)
    source_record_id = Column(String(64), nullable=False)
    summary = Column(Text, nullable=False)
    citation_url = Column(Text, nullable=True)
    page_number = Column(Integer, nullable=True)

    analysis = relationship("ComplianceAnalysis", back_populates="evidence_items")


class CurrencyRate(Base):
    """22. Exchange rates for INR, USD, GBP, CNY valuation normalization."""

    __tablename__ = "currency_rates"

    id = Column(Integer, primary_key=True, autoincrement=True)
    base_currency = Column(String(8), nullable=False, index=True)
    quote_currency = Column(String(8), nullable=False, index=True)
    rate = Column(Float, nullable=False)
    rate_date = Column(String(32), nullable=False)
    source_name = Column(String(256), nullable=False)
    source_url = Column(Text, nullable=True)
    retrieved_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class OriginCertificate(Base):
    """23. Origin certificates, supplier/manufacturer declarations, invoices, and process docs."""

    __tablename__ = "origin_certificates"

    cert_id = Column(String(64), primary_key=True, default=new_uuid)
    document_name = Column(String(256), nullable=False)
    certificate_type = Column(String(64), nullable=False)
    # COO | SUPPLIER_DECLARATION | MANUFACTURER_DECLARATION | COMMERCIAL_INVOICE | PRODUCTION_RECORD | PROCESS_DOCUMENT
    issuing_organization = Column(String(256), nullable=False)
    country = Column(String(8), nullable=False)
    issue_date = Column(String(32), nullable=False)
    valid_from = Column(String(32), nullable=True)
    valid_to = Column(String(32), nullable=True)
    bom_id = Column(String(64), ForeignKey("boms.bom_id"), nullable=True, index=True)
    component_id = Column(String(64), nullable=True, index=True)
    component_name = Column(String(256), nullable=True)
    verification_status = Column(String(48), nullable=False, default="USER_ENTERED")
    source_or_file_ref = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class HSCorrelation(Base):
    """24. WCO HS revision correlations (HS 2022 <-> HS 2028) preserving 1:1, 1:many, many:1 mappings."""

    __tablename__ = "hs_correlations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_version = Column(String(32), nullable=False, default="HS_2022")
    target_version = Column(String(32), nullable=False, default="HS_2028")
    source_code = Column(String(16), nullable=False, index=True)
    target_code = Column(String(16), nullable=False, index=True)
    mapping_type = Column(String(24), nullable=False, default="ONE_TO_ONE")  # ONE_TO_ONE | ONE_TO_MANY | MANY_TO_ONE | PARTIAL
    is_partial = Column(Boolean, nullable=False, default=False)
    notes = Column(Text, nullable=True)
    source_url = Column(Text, nullable=False)
    verification_status = Column(String(48), nullable=False, default="OFFICIAL_DOCUMENT")
    retrieved_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class ExportControlItem(Base):
    """25. Export-control classifications (BIS EAR/CCL ECCNs, US Schedule B, India DGFT Export Policy) separate from import duties."""

    __tablename__ = "export_control_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    country_code = Column(String(8), nullable=False, index=True)
    control_type = Column(String(32), nullable=False, index=True)  # CCL_ECCN | SCHEDULE_B | EXPORT_POLICY
    code = Column(String(32), nullable=False, index=True)
    parent_code = Column(String(32), nullable=True)
    title = Column(String(512), nullable=False)
    description = Column(Text, nullable=True)
    control_reasons = Column(Text, nullable=True)
    technical_parameters = Column(Text, nullable=True)
    license_requirements = Column(Text, nullable=True)
    effective_from = Column(String(32), nullable=True)
    source_url = Column(Text, nullable=False)
    source_document = Column(String(512), nullable=True)
    verification_status = Column(String(48), nullable=False, default="OFFICIAL_DOCUMENT")
    retrieved_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class RegulatoryRequirement(Base):
    """26. Four-country structured regulatory, product-safety, certification, and standards records."""

    __tablename__ = "regulatory_requirements"

    req_id = Column(String(64), primary_key=True, default=new_uuid)
    country = Column(String(8), nullable=False, index=True)
    jurisdiction = Column(String(16), nullable=True, index=True)  # GB | XI | national
    authority = Column(String(256), nullable=False)
    regulation_id = Column(String(128), nullable=False, index=True)
    title = Column(String(512), nullable=False)
    product_category = Column(String(128), nullable=True, index=True)
    hs_references = Column(JSON, nullable=False, default=list)
    technical_requirements = Column(Text, nullable=True)
    certification_requirements = Column(Text, nullable=True)
    applicable_standards = Column(JSON, nullable=False, default=list)
    legal_status = Column(String(32), nullable=False, default="IN_FORCE")  # IN_FORCE | PROPOSED | SUPERSEDED | HISTORICAL
    effective_date = Column(String(32), nullable=True)
    expiry_or_supersession_date = Column(String(32), nullable=True)
    source_url = Column(Text, nullable=False)
    local_path = Column(Text, nullable=True)
    content_hash = Column(String(64), nullable=True)
    verification_status = Column(String(48), nullable=False, default="OFFICIAL_DOCUMENT")
    retrieved_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class DatasetRegistry(Base):
    """27. Central Data Acquisition Manager registry tracking every dataset across acquisition, parsing, validation, and refresh."""

    __tablename__ = "dataset_registry"

    dataset_id = Column(String(64), primary_key=True)
    dataset_name = Column(String(256), nullable=False)
    domain = Column(String(48), nullable=False, index=True)  # HS_NOMENCLATURE | TARIFFS | FTA_ROO | BOM | REGULATORY | INTERNATIONAL
    country = Column(String(16), nullable=False, index=True)  # IN | CN | GB | US | GLOBAL
    jurisdiction = Column(String(16), nullable=True)
    official_authority = Column(String(256), nullable=False)
    source_url = Column(Text, nullable=False)
    download_url = Column(Text, nullable=True)
    format = Column(String(32), nullable=False)
    licence = Column(String(256), nullable=True)
    auth_requirement = Column(String(64), nullable=False, default="PUBLIC")
    retrieval_method = Column(String(64), nullable=False)
    version = Column(String(128), nullable=True)
    publication_date = Column(String(32), nullable=True)
    effective_date = Column(String(32), nullable=True)
    retrieved_at = Column(DateTime(timezone=True), nullable=True)
    last_successful_at = Column(DateTime(timezone=True), nullable=True)
    content_hash = Column(String(64), nullable=True)
    etag = Column(String(128), nullable=True)
    last_modified = Column(String(128), nullable=True)
    acquisition_status = Column(String(48), nullable=False, default="NOT_CHECKED", index=True)
    ingestion_status = Column(String(48), nullable=False, default="NOT_CHECKED")
    validation_status = Column(String(48), nullable=False, default="NOT_CHECKED")
    records_extracted = Column(Integer, nullable=False, default=0)
    records_imported = Column(Integer, nullable=False, default=0)
    records_rejected = Column(Integer, nullable=False, default=0)
    duplicates_skipped = Column(Integer, nullable=False, default=0)
    local_path = Column(Text, nullable=True)
    error_details = Column(Text, nullable=True)
    refresh_frequency_hours = Column(Integer, nullable=False, default=24)
    next_refresh_at = Column(DateTime(timezone=True), nullable=True)
    validation_report_json = Column(JSON, nullable=False, default=dict)
