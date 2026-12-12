"""Pydantic v2 API schemas for request validation and serialized responses."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class CountryInfo(BaseModel):
    iso2: str
    iso3: str
    name: str
    customs_authority: str
    primary_source_url: str
    default_currency: str = "USD"
    supported_routes: List[str] = Field(default_factory=list)


class TariffRecordOut(BaseModel):
    record_id: str
    importing_country: str
    jurisdiction: Optional[str] = None
    exporting_country: Optional[str] = None
    country_of_origin: Optional[str] = None
    hs_code: str
    hs_nomenclature_version: str
    product_description: str
    raw_product_description: Optional[str] = None
    duty_type: str
    duty_scope: str
    tariff_basis: str
    mfn_rate: Optional[float] = None
    mfn_rate_text: Optional[str] = None
    preferential_rate: Optional[float] = None
    preferential_rate_text: Optional[str] = None
    other_preferential_rate: Optional[float] = None
    other_preferential_text: Optional[str] = None
    vat_or_gst_rate: Optional[float] = None
    vat_or_gst_text: Optional[str] = None
    currency_or_unit_if_applicable: Optional[str] = None
    additional_duties_or_measures: List[Dict[str, Any]] = Field(default_factory=list)
    agreement_id: Optional[str] = None
    trade_program: Optional[str] = None
    exemption_code: Optional[str] = None
    additional_code: Optional[str] = None
    published_at: Optional[str] = None
    effective_from: Optional[str] = None
    effective_to: Optional[str] = None
    retrieved_at: datetime
    source_id: Optional[str] = None
    source_organization: Optional[str] = None
    source_name: str
    source_url: str
    source_document: Optional[str] = None
    source_version: Optional[str] = None
    retrieval_method: str
    verification_status: str
    is_current: bool
    data_quality_tag: str = "VERIFIED_REAL_DATA"
    notes: Optional[str] = None

    model_config = {"from_attributes": True}


class TariffChangeLogOut(BaseModel):
    id: int
    record_id: str
    hs_code: str
    importing_country: str
    exporting_country: Optional[str] = None
    duty_type: str
    field_changed: str
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    effective_date: Optional[str] = None
    source_name: str
    source_url: str
    detected_at: datetime

    model_config = {"from_attributes": True}


class TariffRefreshRequest(BaseModel):
    importing_country: str = Field(..., min_length=2, max_length=3)
    exporting_country: Optional[str] = Field(None, min_length=2, max_length=3)
    hs_code: str = Field(..., min_length=4, max_length=12)
    live_fetch: bool = True


class DataSourceOut(BaseModel):
    source_id: str
    name: str
    country: str
    collection_method: str
    official_url: str
    additional_urls: List[str] = Field(default_factory=list)
    duty_scope: str
    refresh_frequency_hours: int
    rate_limit_rpm: int
    last_attempted_at: Optional[datetime] = None
    last_successful_at: Optional[datetime] = None
    status: str
    records_extracted: int
    changes_detected: int
    last_document_hash: Optional[str] = None
    last_version: Optional[str] = None
    error_details: Optional[str] = None
    notes: Optional[str] = None
    enabled: bool

    model_config = {"from_attributes": True}


class OriginRuleOut(BaseModel):
    rule_id: str
    agreement_id: str
    hs_code_prefix: str
    hs_scope_description: str
    rule_type: str
    rule_logic: str
    rvc_threshold: Optional[float] = None
    rvc_method: Optional[str] = None
    tariff_shift_level: Optional[str] = None
    specific_manufacturing_process: Optional[str] = None
    exceptions_and_tolerances: Optional[str] = None
    cumulation_provisions: Optional[str] = None
    certification_requirements: Optional[str] = None
    legal_text: str
    source_document: str
    source_url: Optional[str] = None
    article_reference: Optional[str] = None
    annex_reference: Optional[str] = None
    page_number: Optional[int] = None
    clause_reference: Optional[str] = None
    confidence_score: Optional[float] = None
    verification_status: str

    model_config = {"from_attributes": True}


class AgreementOut(BaseModel):
    agreement_id: str
    name: str
    short_name: str
    agreement_type: str = "BILATERAL_FTA"
    parties: List[str]
    status: str
    entry_into_force_date: Optional[str] = None
    signed_date: Optional[str] = None
    coverage: Optional[str] = None
    source_url: str
    source_document: Optional[str] = None
    retrieved_at: datetime
    verification_status: str
    summary: Optional[str] = None
    cumulation_notes: Optional[str] = None
    tolerance_de_minimis_pct: Optional[float] = None
    default_rvc_formula: Optional[str] = None
    default_rvc_threshold: Optional[float] = None

    model_config = {"from_attributes": True}


class BOMComponentIn(BaseModel):
    component_id: Optional[str] = None
    parent_component_id: Optional[str] = None
    component_name: str
    hs_code: Optional[str] = None
    mpn: Optional[str] = None
    manufacturer: Optional[str] = None
    supplier_name: Optional[str] = None
    supplier_country: Optional[str] = None
    country_of_origin: Optional[str] = None
    manufacturing_location: Optional[str] = None
    manufacturing_process: Optional[str] = None
    component_cost: Optional[float] = Field(None, ge=0)
    currency: str = "INR"
    quantity: float = Field(1.0, gt=0)
    unit: Optional[str] = "unit"
    component_mass: Optional[float] = Field(None, ge=0)
    mass_unit: Optional[str] = "g"
    material: Optional[str] = None
    origin_status: str = "UNKNOWN"
    evidence_reference: Optional[str] = None
    verification_status: str = "UNVERIFIED"
    datasheet_url: Optional[str] = None


class BOMCreateIn(BaseModel):
    product_id: Optional[str] = None
    product_name: str
    product_description: Optional[str] = None
    hs_code: str
    hs_version: str = "HS_2022"
    final_product_value: Optional[float] = Field(None, gt=0)
    ex_works_price: Optional[float] = Field(None, gt=0)
    fob_value: Optional[float] = Field(None, gt=0)
    customs_value: Optional[float] = Field(None, gt=0)
    currency: str = "INR"
    source_dataset: Optional[str] = None
    verification_status: str = "USER_ENTERED"
    is_sample: bool = False
    notes: Optional[str] = None
    components: List[BOMComponentIn] = Field(default_factory=list)


class BOMUpdateIn(BaseModel):
    product_name: Optional[str] = None
    product_description: Optional[str] = None
    hs_code: Optional[str] = None
    hs_version: Optional[str] = None
    final_product_value: Optional[float] = Field(None, gt=0)
    ex_works_price: Optional[float] = Field(None, gt=0)
    fob_value: Optional[float] = Field(None, gt=0)
    customs_value: Optional[float] = Field(None, gt=0)
    currency: Optional[str] = None
    notes: Optional[str] = None
    components: Optional[List[BOMComponentIn]] = None


class BOMComponentOut(BOMComponentIn):
    id: int
    component_id: str
    bom_id: str

    model_config = {"from_attributes": True}


class BOMOut(BaseModel):
    bom_id: str
    product_id: Optional[str] = None
    product_name: str
    product_description: Optional[str] = None
    hs_code: str
    hs_version: str = "HS_2022"
    final_product_value: Optional[float] = None
    ex_works_price: Optional[float] = None
    fob_value: Optional[float] = None
    customs_value: Optional[float] = None
    currency: str
    source_dataset: Optional[str] = None
    verification_status: str = "ILLUSTRATIVE_DEMO"
    data_quality_tag: str = "PUBLIC_RESEARCH_DATA"
    is_sample: bool
    notes: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    components: List[BOMComponentOut] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class CatalogComponentOut(BaseModel):
    id: int
    mpn: Optional[str] = None
    component_name: str
    manufacturer: Optional[str] = None
    manufacturer_country: Optional[str] = None
    category: Optional[str] = None
    description: Optional[str] = None
    suppliers_json: List[Dict[str, Any]] = Field(default_factory=list)
    unit_price: Optional[float] = None
    currency: Optional[str] = None
    stock: Optional[int] = None
    datasheet_url: Optional[str] = None
    confidence_score: Optional[float] = None
    risk_score: Optional[float] = None
    source_dataset: str
    attribution: Optional[str] = None
    suggested_hs_code: Optional[str] = None

    model_config = {"from_attributes": True}


class ComplianceAnalyzeRequest(BaseModel):
    bom_id: Optional[str] = None
    bom: Optional[BOMCreateIn] = None
    importing_country: str = Field(..., min_length=2, max_length=3)
    exporting_country: str = Field(..., min_length=2, max_length=3)
    hs_code: str = Field(..., min_length=4, max_length=12)
    product_name: Optional[str] = None
    agreement_id: Optional[str] = None
    rvc_method_override: Optional[str] = None
    assessment_date: Optional[str] = None


class ComplianceAnalysisOut(BaseModel):
    analysis_id: str
    bom_id: Optional[str] = None
    importing_country: str
    exporting_country: str
    hs_code: str
    product_name: str
    agreement_id: Optional[str] = None
    assessment_date: Optional[str] = None
    outcome: str
    rule_applied_id: Optional[str] = None
    rule_summary: Optional[str] = None
    rvc_result: Optional[Dict[str, Any]] = None
    tariff_shift_result: Optional[Dict[str, Any]] = None
    process_check_result: Optional[Dict[str, Any]] = None
    inputs_used: Dict[str, Any] = Field(default_factory=dict)
    missing_information: List[str] = Field(default_factory=list)
    tariff_comparison: Dict[str, Any] = Field(default_factory=dict)
    currency_normalization: Optional[Dict[str, Any]] = None
    citations: List[Dict[str, Any]] = Field(default_factory=list)
    explanation: str
    legal_disclaimer: str
    created_at: datetime

    model_config = {"from_attributes": True}


class CurrencyRateOut(BaseModel):
    id: int
    base_currency: str
    quote_currency: str
    rate: float
    rate_date: str
    source_name: str
    source_url: Optional[str] = None
    retrieved_at: datetime

    model_config = {"from_attributes": True}


class OriginCertificateIn(BaseModel):
    document_name: str
    certificate_type: str
    issuing_organization: str
    country: str
    issue_date: str
    valid_from: Optional[str] = None
    valid_to: Optional[str] = None
    bom_id: Optional[str] = None
    component_id: Optional[str] = None
    component_name: Optional[str] = None
    verification_status: str = "USER_ENTERED"
    source_or_file_ref: Optional[str] = None
    notes: Optional[str] = None


class OriginCertificateOut(OriginCertificateIn):
    cert_id: str
    created_at: datetime

    model_config = {"from_attributes": True}


class HSCorrelationOut(BaseModel):
    id: int
    source_version: str
    target_version: str
    source_code: str
    target_code: str
    mapping_type: str
    is_partial: bool
    notes: Optional[str] = None
    source_url: str
    verification_status: str

    model_config = {"from_attributes": True}


class ExportControlItemOut(BaseModel):
    id: int
    country_code: str
    control_type: str
    code: str
    parent_code: Optional[str] = None
    title: str
    description: Optional[str] = None
    control_reasons: Optional[str] = None
    technical_parameters: Optional[str] = None
    license_requirements: Optional[str] = None
    effective_from: Optional[str] = None
    source_url: str
    source_document: Optional[str] = None
    verification_status: str

    model_config = {"from_attributes": True}


class RegulatoryRequirementOut(BaseModel):
    req_id: str
    country: str
    jurisdiction: Optional[str] = None
    authority: str
    regulation_id: str
    title: str
    product_category: Optional[str] = None
    hs_references: List[str] = Field(default_factory=list)
    technical_requirements: Optional[str] = None
    certification_requirements: Optional[str] = None
    applicable_standards: List[str] = Field(default_factory=list)
    legal_status: str
    effective_date: Optional[str] = None
    expiry_or_supersession_date: Optional[str] = None
    source_url: str
    local_path: Optional[str] = None
    verification_status: str
    retrieved_at: datetime

    model_config = {"from_attributes": True}


class DatasetRegistryOut(BaseModel):
    dataset_id: str
    dataset_name: str
    domain: str
    country: str
    jurisdiction: Optional[str] = None
    official_authority: str
    source_url: str
    download_url: Optional[str] = None
    format: str
    licence: Optional[str] = None
    auth_requirement: str
    retrieval_method: str
    version: Optional[str] = None
    publication_date: Optional[str] = None
    effective_date: Optional[str] = None
    retrieved_at: Optional[datetime] = None
    last_successful_at: Optional[datetime] = None
    content_hash: Optional[str] = None
    acquisition_status: str
    ingestion_status: str
    validation_status: str
    records_extracted: int
    records_imported: int
    records_rejected: int
    duplicates_skipped: int
    local_path: Optional[str] = None
    error_details: Optional[str] = None
    refresh_frequency_hours: int
    next_refresh_at: Optional[datetime] = None
    validation_report_json: Dict[str, Any] = Field(default_factory=dict)

    model_config = {"from_attributes": True}
