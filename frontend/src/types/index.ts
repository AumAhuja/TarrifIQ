export interface CountryInfo {
  iso2: string
  iso3: string
  name: string
  customs_authority: string
  primary_source_url: string
  default_currency?: string
  supported_routes: string[]
}

export interface TariffMeasure {
  measure_type: string
  rate?: number | null
  rate_text?: string | null
  geographical_area?: string | null
  effective_from?: string | null
  notes?: string | null
}

export interface TariffRecord {
  record_id: string
  importing_country: string
  exporting_country?: string | null
  country_of_origin?: string | null
  hs_code: string
  hs_nomenclature_version: string
  product_description: string
  raw_product_description?: string | null
  duty_type: string
  duty_scope: string
  tariff_basis: string
  mfn_rate?: number | null
  mfn_rate_text?: string | null
  preferential_rate?: number | null
  preferential_rate_text?: string | null
  vat_or_gst_text?: string | null
  currency_or_unit_if_applicable?: string | null
  additional_duties_or_measures: TariffMeasure[]
  agreement_id?: string | null
  effective_from?: string | null
  effective_to?: string | null
  retrieved_at: string
  source_id?: string | null
  source_organization?: string | null
  source_name: string
  source_url: string
  source_document?: string | null
  source_version?: string | null
  retrieval_method: string
  verification_status: string
  is_current: boolean
  notes?: string | null
}

export interface TariffChangeLog {
  id: number
  record_id: string
  hs_code: string
  importing_country: string
  exporting_country?: string | null
  duty_type: string
  field_changed: string
  old_value?: string | null
  new_value?: string | null
  effective_date?: string | null
  source_name: string
  source_url: string
  detected_at: string
}

export interface DataSource {
  source_id: string
  name: string
  country: string
  collection_method: string
  official_url: string
  additional_urls: string[]
  duty_scope: string
  refresh_frequency_hours: number
  rate_limit_rpm: number
  last_attempted_at?: string | null
  last_successful_at?: string | null
  status: string
  records_extracted: number
  changes_detected: number
  last_document_hash?: string | null
  last_version?: string | null
  error_details?: string | null
  notes?: string | null
  enabled: boolean
}

export interface Agreement {
  agreement_id: string
  name: string
  short_name: string
  agreement_type?: string
  parties: string[]
  status: string
  entry_into_force_date?: string | null
  signed_date?: string | null
  coverage?: string | null
  source_url: string
  source_document?: string | null
  retrieved_at: string
  verification_status: string
  summary?: string | null
  cumulation_notes?: string | null
  tolerance_de_minimis_pct?: number | null
  default_rvc_formula?: string | null
  default_rvc_threshold?: number | null
}

export interface OriginRule {
  rule_id: string
  agreement_id: string
  hs_code_prefix: string
  hs_scope_description: string
  rule_type: string
  rule_logic: string
  rvc_threshold?: number | null
  rvc_method?: string | null
  tariff_shift_level?: string | null
  specific_manufacturing_process?: string | null
  exceptions_and_tolerances?: string | null
  cumulation_provisions?: string | null
  certification_requirements?: string | null
  legal_text: string
  source_document: string
  source_url?: string | null
  article_reference?: string | null
  annex_reference?: string | null
  page_number?: number | null
  clause_reference?: string | null
  confidence_score?: number | null
  verification_status: string
}

export interface BOMComponent {
  id?: number
  component_id?: string
  bom_id?: string
  component_name: string
  hs_code?: string | null
  original_hs_code?: string | null
  original_hs_version?: string | null
  suggested_hs_code?: string | null
  hs_confidence?: number | null
  hs_classification_source?: string | null
  hs_verification_status?: string
  hs_human_confirmed?: boolean
  hs_version?: string
  mpn?: string | null
  manufacturer?: string | null
  supplier_name?: string | null
  supplier_country?: string | null
  country_of_origin?: string | null
  origin_country_code?: string | null
  manufacturing_location?: string | null
  manufacturing_process?: string | null
  component_cost?: number | null
  unit_price?: number | null
  cost_basis?: 'UNIT_X_QTY' | 'LINE_ITEM_TOTAL' | 'UNKNOWN' | string
  price_source?: string | null
  price_retrieval_date?: string | null
  price_verification_status?: string
  effective_total_cost?: number | null
  currency: string
  quantity: number
  unit?: string | null
  component_mass?: number | null
  mass_unit?: string | null
  material?: string | null
  origin_status: 'ORIGINATING' | 'NON_ORIGINATING' | 'UNKNOWN' | string
  origin_evidence_type?: string | null
  origin_verification_status?: string
  evidence_reference?: string | null
  verification_status?: string
  enrichment_status?: 'VERIFIED' | 'COMPLETE' | 'PARTIALLY_COMPLETE' | 'INSUFFICIENT_DATA' | string
  datasheet_url?: string | null
  original_values_json?: Record<string, any> | null
  extra_attributes_json?: Record<string, any> | null
  enrichment_provenance_json?: Record<string, any> | null
}

export type BOMWorkflowState =
  | 'PENDING_UPLOAD'
  | 'ANALYZING'
  | 'NEEDS_USER_INPUT'
  | 'VALIDATION_FAILED'
  | 'READY_FOR_COMPLIANCE'
  | 'EVALUATED'
  | string

export interface ColumnMappingEntry {
  target_field: string
  suggested_field?: string
  confidence: number
  needs_confirmation: boolean
  confirmed: boolean
  method: string
}

export interface BOMValidationCell {
  field: string
  requirement: 'REQUIRED' | 'CONDITIONAL' | 'OPTIONAL' | string
  color: 'GREEN' | 'RED' | 'YELLOW' | string
  status: 'VALID' | 'MISSING_REQUIRED' | 'INVALID' | 'OPTIONAL_MISSING' | string
  original_value?: string | null
  normalized_value?: any
  explanation: string
}

export interface BOMRequirementProfile {
  exporting_country: string
  importing_country: string
  hs_code: string
  has_applicable_fta: boolean
  agreement_id?: string | null
  agreement_name?: string | null
  agreement_status?: string | null
  rule_id?: string | null
  rule_type?: string | null
  rule_logic?: string | null
  rule_summary?: string | null
  rvc_threshold?: number | null
  rvc_method?: string | null
  tariff_shift_level?: string | null
  specific_manufacturing_process?: string | null
  valuation_field: string
  needs_rvc: boolean
  needs_shift: boolean
  needs_process: boolean
  fields: Record<string, { requirement: 'REQUIRED' | 'CONDITIONAL' | 'OPTIONAL' | string; reason: string }>
}

export interface BOMValidationReport {
  workflow_state: BOMWorkflowState
  requirement_profile: BOMRequirementProfile
  header_hs_code?: BOMValidationCell & { value?: any }
  header_valuation: BOMValidationCell & { value?: any }
  uncertain_mappings: Array<{ header: string } & ColumnMappingEntry>
  duplicate_warnings: Array<{ signature: string; rows: number[] }>
  summary: {
    total_components: number
    valid_required_fields: number
    missing_required_fields: number
    invalid_fields: number
    optional_missing_fields: number
    completion_pct: number
  }
  components: Array<{
    component_id: string
    row_index: number
    component_name: string
    row_status: 'GREEN' | 'RED' | 'YELLOW' | string
    extra_attributes: Record<string, any>
    provenance: Record<string, any>
    cells: Record<string, BOMValidationCell>
  }>
}

export interface BOMValidationSummary {
  missing_unit_price: number
  missing_total_cost: number
  missing_origin: number
  missing_supplier: number
  missing_hs_classification: number
  unconfirmed_hs_classification: number
  missing_manufacturing_process: number
  missing_final_valuation: boolean
}

export interface BOM {
  bom_id: string
  product_id?: string | null
  product_name: string
  product_description?: string | null
  hs_code: string
  hs_version?: string
  final_product_value?: number | null
  ex_works_price?: number | null
  fob_value?: number | null
  customs_value?: number | null
  currency: string
  source_dataset?: string | null
  verification_status?: string
  data_quality_tag?: string
  is_sample: boolean
  notes?: string | null
  workflow_state?: BOMWorkflowState
  original_filename?: string | null
  original_headers_json?: string[] | null
  column_mapping_json?: Record<string, ColumnMappingEntry> | null
  raw_upload_rows_json?: Array<Record<string, any>> | null
  extra_columns_json?: string[] | null
  validation_report_json?: BOMValidationReport | null
  user_enrichments_json?: Array<Record<string, any>> | null
  created_at: string
  updated_at?: string | null
  enrichment_status?: 'VERIFIED' | 'COMPLETE' | 'PARTIALLY_COMPLETE' | 'INSUFFICIENT_DATA' | string
  validation_summary?: BOMValidationSummary
  components: BOMComponent[]
}

export interface CatalogComponent {
  id: number
  mpn?: string | null
  component_name: string
  manufacturer?: string | null
  manufacturer_country?: string | null
  category?: string | null
  description?: string | null
  suppliers_json: Array<Record<string, any>>
  unit_price?: number | null
  currency?: string | null
  stock?: number | null
  datasheet_url?: string | null
  confidence_score?: number | null
  risk_score?: number | null
  source_dataset: string
  attribution?: string | null
  suggested_hs_code?: string | null
}

export interface ComplianceAnalysis {
  analysis_id: string
  bom_id?: string | null
  importing_country: string
  exporting_country: string
  hs_code: string
  product_name: string
  agreement_id?: string | null
  assessment_date?: string | null
  outcome:
    | 'ELIGIBLE'
    | 'NOT_ELIGIBLE'
    | 'NO_APPLICABLE_FTA'
    | 'INSUFFICIENT_DATA'
    | 'REQUIRES_HUMAN_REVIEW'
    | string
  rule_applied_id?: string | null
  rule_summary?: string | null
  rvc_result?: Record<string, any> | null
  tariff_shift_result?: Record<string, any> | null
  process_check_result?: Record<string, any> | null
  inputs_used: Record<string, any>
  missing_information: string[]
  tariff_comparison: Record<string, any>
  currency_normalization?: Record<string, any> | null
  citations: Array<Record<string, any>>
  explanation: string
  legal_disclaimer: string
  created_at: string
}

export interface CorridorStatus {
  route: string
  exporting_country: string
  exporting_name: string
  importing_country: string
  importing_name: string
  has_fta: boolean
  agreement_id?: string | null
  agreement_name?: string | null
  agreement_status: string
  entry_into_force_date?: string | null
  origin_rules_count: number
  sample_mfn_rate?: string | null
  expected_baseline_status: string
}

export interface CurrencyRate {
  id: number
  base_currency: string
  quote_currency: string
  rate: number
  rate_date: string
  source_name: string
  source_url?: string | null
  retrieved_at: string
}

export interface OriginCertificate {
  cert_id: string
  document_name: string
  certificate_type: string
  issuing_organization: string
  country: string
  issue_date: string
  valid_from?: string | null
  valid_to?: string | null
  bom_id?: string | null
  component_id?: string | null
  component_name?: string | null
  verification_status: string
  source_or_file_ref?: string | null
  notes?: string | null
  created_at: string
}

export interface GraphNode {
  id: string
  label: string
  properties: Record<string, any>
}

export interface GraphEdge {
  key: string
  source: string
  target: string
  type: string
  properties: Record<string, any>
}

export interface GraphResponse {
  backend: string
  neo4j_error?: string | null
  root_id?: string
  node_count?: number
  edge_count?: number
  nodes: GraphNode[]
  edges: GraphEdge[]
  qualification_paths?: string[]
}

export interface DashboardSummary {
  countries_supported: number
  directional_routes_supported: number
  tariff_records_collected: number
  historical_snapshots_total: number
  data_sources_total: number
  data_sources_connected: number
  pending_source_updates: number
  last_successful_refresh?: string | null
  compliance_analyses_performed: number
  agreements_count: number
  origin_rules_count: number
  products_count?: number
  boms_count?: number
  catalog_components_count?: number
  origin_certificates_count?: number
  fx_rates?: Array<{ pair: string; rate: number; rate_date: string }>
  graph_backend: string
  recent_changes: TariffChangeLog[]
  recent_compliance_results: ComplianceAnalysis[]
}

export interface DatasetRegistryEntry {
  dataset_id: string
  dataset_name: string
  domain: string
  country: string
  jurisdiction?: string | null
  official_authority: string
  source_url: string
  download_url?: string | null
  format: string
  licence?: string | null
  auth_requirement: string
  retrieval_method: string
  version?: string | null
  publication_date?: string | null
  effective_date?: string | null
  retrieved_at?: string | null
  last_successful_at?: string | null
  content_hash?: string | null
  acquisition_status: string
  ingestion_status: string
  validation_status: string
  records_extracted: number
  records_imported: number
  records_rejected: number
  duplicates_skipped: number
  local_path?: string | null
  error_details?: string | null
  refresh_frequency_hours: number
  next_refresh_at?: string | null
  validation_report_json: Record<string, any>
}
