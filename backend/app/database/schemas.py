"""Pydantic v2 API schemas for request validation and serialized responses."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, computed_field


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
    origin_country_code: Optional[str] = None
    manufacturing_location: Optional[str] = None
    manufacturing_process: Optional[str] = None
    component_cost: Optional[float] = Field(None, ge=0)
    unit_price: Optional[float] = Field(None, ge=0)
    cost_basis: str = "UNKNOWN"
    price_source: Optional[str] = None
    price_retrieval_date: Optional[str] = None
    price_verification_status: str = "UNVERIFIED"
    currency: str = "INR"
    quantity: float = Field(1.0, gt=0)
    unit: Optional[str] = "unit"
    component_mass: Optional[float] = Field(None, ge=0)
    mass_unit: Optional[str] = "g"
    material: Optional[str] = None
    original_hs_code: Optional[str] = None
    original_hs_version: Optional[str] = "HS_2022"
    suggested_hs_code: Optional[str] = None
    hs_confidence: Optional[float] = None
    hs_classification_source: Optional[str] = None
    hs_verification_status: str = "UNCLASSIFIED"
    hs_human_confirmed: bool = False
    hs_version: str = "HS_2022"
    origin_status: str = "UNKNOWN"
    origin_evidence_type: Optional[str] = None
    origin_verification_status: str = "UNKNOWN"
    evidence_reference: Optional[str] = None
    verification_status: str = "UNVERIFIED"
    datasheet_url: Optional[str] = None
    original_values_json: Optional[Dict[str, Any]] = None
    extra_attributes_json: Optional[Dict[str, Any]] = None
    enrichment_provenance_json: Optional[Dict[str, Any]] = None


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
    component_cost: Optional[float] = None
    unit_price: Optional[float] = None
    quantity: float = 1.0

    @computed_field
    @property
    def effective_total_cost(self) -> Optional[float]:
        basis = (self.cost_basis or "").upper()
        if basis == "UNIT_X_QTY" and self.unit_price is not None:
            return round(float(self.unit_price) * float(self.quantity or 1.0), 4)
        if self.component_cost is not None:
            return round(float(self.component_cost), 4)
        if self.unit_price is not None:
            return round(float(self.unit_price) * float(self.quantity or 1.0), 4)
        return None

    @computed_field
    @property
    def enrichment_status(self) -> str:
        has_cost = self.effective_total_cost is not None
        has_origin = (self.origin_status or "UNKNOWN").upper() in {"ORIGINATING", "NON_ORIGINATING"} and bool(
            self.country_of_origin
        )
        has_supplier = bool(self.supplier_name or self.supplier_country)
        has_hs = bool(self.hs_code)
        has_process = bool(self.manufacturing_process)
        is_price_verified = (self.price_verification_status or "").upper() in {"VERIFIED_INVOICE", "SUPPLIER_QUOTATION"}
        is_origin_verified = (self.origin_verification_status or "").upper() in {"VERIFIED", "SUPPLIER_DECLARED"}
        is_hs_confirmed = bool(self.hs_human_confirmed) or (self.hs_verification_status or "").upper() in {
            "HUMAN_CONFIRMED",
            "VERIFIED",
        }
        if has_cost and has_origin and has_supplier and has_hs and has_process and is_price_verified and is_origin_verified and is_hs_confirmed:
            return "VERIFIED"
        if has_cost and has_origin and has_supplier and has_hs and has_process:
            return "COMPLETE"
        if has_cost or has_origin or has_supplier or has_hs or has_process:
            return "PARTIALLY_COMPLETE"
        return "INSUFFICIENT_DATA"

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
    workflow_state: str = "NEEDS_USER_INPUT"
    original_filename: Optional[str] = None
    original_headers_json: Optional[List[str]] = None
    column_mapping_json: Optional[Dict[str, Any]] = None
    raw_upload_rows_json: Optional[List[Dict[str, Any]]] = None
    extra_columns_json: Optional[List[str]] = None
    validation_report_json: Optional[Dict[str, Any]] = None
    user_enrichments_json: Optional[List[Dict[str, Any]]] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    components: List[BOMComponentOut] = Field(default_factory=list)

    @computed_field
    @property
    def enrichment_status(self) -> str:
        if not self.components:
            return "INSUFFICIENT_DATA"
        statuses = [c.enrichment_status for c in self.components]
        has_val = bool(self.ex_works_price or self.fob_value or self.final_product_value or self.customs_value)
        if has_val and all(s == "VERIFIED" for s in statuses):
            return "VERIFIED"
        if has_val and all(s in {"COMPLETE", "VERIFIED"} for s in statuses):
            return "COMPLETE"
        if all(s == "INSUFFICIENT_DATA" for s in statuses):
            return "INSUFFICIENT_DATA"
        return "PARTIALLY_COMPLETE"

    @computed_field
    @property
    def validation_summary(self) -> Dict[str, Any]:
        missing_unit_price = sum(1 for c in self.components if c.unit_price is None)
        missing_total_cost = sum(1 for c in self.components if c.effective_total_cost is None)
        missing_origin = sum(
            1
            for c in self.components
            if (c.origin_status or "UNKNOWN").upper() == "UNKNOWN" or not c.country_of_origin
        )
        missing_supplier = sum(1 for c in self.components if not c.supplier_name and not c.supplier_country)
        missing_hs = sum(1 for c in self.components if not c.hs_code)
        unconfirmed_hs = sum(1 for c in self.components if c.hs_code and not c.hs_human_confirmed)
        missing_process = sum(1 for c in self.components if not c.manufacturing_process)
        missing_final_val = not bool(
            self.ex_works_price or self.fob_value or self.final_product_value or self.customs_value
        )
        return {
            "missing_unit_price": missing_unit_price,
            "missing_total_cost": missing_total_cost,
            "missing_origin": missing_origin,
            "missing_supplier": missing_supplier,
            "missing_hs_classification": missing_hs,
            "unconfirmed_hs_classification": unconfirmed_hs,
            "missing_manufacturing_process": missing_process,
            "missing_final_valuation": missing_final_val,
        }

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
