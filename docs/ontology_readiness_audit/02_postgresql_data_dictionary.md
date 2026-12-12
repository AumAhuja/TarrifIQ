# 02 — PostgreSQL / SQLite Data Dictionary & Relational Audit

> **Database Runtime Finding:** Although `docker-compose.yml` defines a `postgres:16-alpine` service (`tradelens` database) and `backend/.env.example` documents `DATABASE_URL` for PostgreSQL, **PC1's active local runtime uses SQLite (`backend/data/tradelens.db`)**, configured via the default fallback in `backend/app/config/settings.py`. Zero Alembic migrations exist; schema lifecycle is managed via `Base.metadata.create_all()` and an additive `ALTER TABLE` list in `backend/app/database/session.py`.

## 1. Schema Summary Metrics

- **ORM Source:** `backend/app/database/models.py` (27 SQLAlchemy models)
- **Active Engine:** SQLite (`27` tables verified in `tradelens.db`)
- **Total Records Stored:** `64,536` rows across all tables
- **Foreign Keys Defined:** Only `6` explicit foreign keys across `27` tables (`agreement_parties -> agreements`, `assessment_evidence -> compliance_analyses`, `bom_components -> boms`, `boms -> products`, `compliance_analyses -> boms`, `hs_classifications -> hs_versions`, `origin_certificates -> boms`, `origin_rules -> agreements`, `source_retrieval_logs -> data_sources`, `tariff_commitments -> agreements` — 10 total FK edges across 9 tables; **18 tables have zero foreign keys**).
- **Empty Tables (`0` rows):** `manufacturing_processes`, `origin_certificates`, `source_retrieval_logs`, `tariff_change_logs`.

---

## 2. Complete Table-by-Table Data Dictionary

### Group A — Core Geography, Agreements & Legal Rules

#### 1. `countries` (`4` rows)
| Column | Type | Key / Null | Description & Semantics |
|---|---|---|---|
| `iso2` | `VARCHAR(8)` | PK | Country ISO-2 code (`IN`, `CN`, `GB`, `US`) |
| `iso3` | `VARCHAR(8)` | NOT NULL | ISO-3 code (`IND`, `CHN`, `GBR`, `USA`) |
| `name` | `VARCHAR(128)` | NOT NULL | Display name |
| `customs_authority` | `VARCHAR(256)` | NOT NULL | National customs agency name |
| `primary_source_url` | `TEXT` | NULL | Official portal base URL |
| `default_currency` | `VARCHAR(8)` | NOT NULL | `INR`, `CNY`, `GBP`, `USD` |

#### 2. `agreements` (`2` rows: `APTA_PSA`, `UK_INDIA_CETA`)
| Column | Type | Key / Null | Description |
|---|---|---|---|
| `agreement_id` | `VARCHAR(64)` | PK | Canonical agreement ID |
| `name` | `VARCHAR(256)` | NOT NULL | Full treaty title |
| `short_name` | `VARCHAR(64)` | NOT NULL | Short display name |
| `agreement_type` | `VARCHAR(64)` | NOT NULL | e.g., `BILATERAL_FTA`, `REGIONAL_PTA` |
| `parties` | `JSON` | NOT NULL | Array of ISO2 country codes (e.g., `["GB","IN"]`, `["CN","IN"]` — **Note:** `APTA_PSA` omits the other 5 APTA signatories!) |
| `status` | `VARCHAR(48)` | NOT NULL | `IN_FORCE`, `SIGNED_NOT_IN_FORCE`, etc. |
| `entry_into_force_date`, `signed_date` | `VARCHAR(32)` | NULL | ISO date strings |
| `coverage`, `source_url`, `source_document` | `VARCHAR` / `TEXT` | NULL | Treaty scope and official citation |
| `retrieved_at` | `DATETIME` | NULL | Acquisition timestamp |
| `verification_status` | `VARCHAR(48)` | NULL | e.g., `OFFICIAL_DOCUMENT` |
| `summary`, `cumulation_notes` | `TEXT` | NULL | Free-text summary & cumulation clause summary |
| `tolerance_de_minimis_pct` | `FLOAT` | NULL | Default value-based de minimis (`12.5` for UK-India CETA, `NULL` for APTA) |
| `default_rvc_formula`, `default_rvc_threshold` | `VARCHAR(64)` / `FLOAT` | NULL | Fallback defaults (`BUILD_DOWN`/`40.0` CETA; `MAX_NOM`/`55.0` APTA) |

#### 3. `agreement_parties` (`4` rows)
| Column | Type | Key | Notes |
|---|---|---|---|
| `id` | `INTEGER` | PK | Auto-increment |
| `agreement_id` | `VARCHAR(64)` | FK -> `agreements.agreement_id` | Links party to agreement |
| `country_code` | `VARCHAR(8)` | Indexed | ISO2 code (`CN`, `IN`, `GB`) |
| `role`, `joined_date` | `VARCHAR(32)` | — | Treaty role (`PARTICIPATING_STATE`, etc.) and accession date |

#### 4. `origin_rules` (`287` rows)
| Column | Type | Key | Notes |
|---|---|---|---|
| `rule_id` | `VARCHAR(64)` | PK | Unique rule key |
| `agreement_id` | `VARCHAR(64)` | FK -> `agreements.agreement_id` | Parent treaty |
| `hs_code_prefix` | `VARCHAR(16)` | Indexed | 2-, 4-, or 6-digit HS prefix |
| `hs_scope_description` | `TEXT` | — | Scope description from annex |
| `rule_type` | `VARCHAR(48)` | — | `CTH`, `CTSH`, `CC`, `RVC`, `WO`, `COMBINATION`, `ALTERNATIVE`, `UNPARSED` |
| `rule_logic` | `VARCHAR(16)` | — | `SINGLE`, `AND`, `OR` |
| `rvc_threshold`, `rvc_method` | `FLOAT`, `VARCHAR(64)` | — | Percentage + `BUILD_DOWN`, `EX_WORKS`, `MAX_NOM` |
| `tariff_shift_level` | `VARCHAR(16)` | — | `CC`, `CTH`, `CTSH`, or NULL |
| `specific_manufacturing_process`, `exceptions_and_tolerances`, `cumulation_provisions`, `certification_requirements` | `TEXT` | — | Unstructured legal text (not parsed into sub-clauses) |
| `legal_text` | `TEXT` | — | Exact source rule clause |
| `source_document`, `source_url`, `article_reference`, `annex_reference`, `page_number`, `clause_reference` | `VARCHAR` / `INT` | — | Document provenance (`page_number` populated) |
| `confidence_score`, `verification_status`, `created_at` | `FLOAT` / `VARCHAR` / `DATETIME` | — | `HUMAN_VERIFIED` (`6`), `OFFICIAL_DOCUMENT` (`1`), `EXTRACTED_REQUIRES_REVIEW` (`264`), `CANNOT_PARSE_MANUAL_REVIEW` (`16`) |

#### 5. `tariff_commitments` (`12,205` rows — all `UK_INDIA_CETA`)
- **Columns:** `id` (PK), `agreement_id` (FK -> `agreements`), `importing_country`, `exporting_country`, `hs_code`, `product_description`, `base_rate` (`FLOAT`), `base_rate_text`, `staging_category`, `margin_of_preference_pct`, `preferential_rate` (`FLOAT`), `preferential_rate_text`, `effective_from`, `source_document`, `page_number`, `verification_status`.
- **Distribution:** `12,089 IN<-GB` (`OFFICIAL_DOCUMENT`), `116 GB<-IN` (`5 HUMAN_VERIFIED`, `111 OFFICIAL_DOCUMENT`). Zero `APTA_PSA` rows.

---

### Group B — HS Nomenclature & Tariff Schedules

#### 6. `hs_versions` (`2` rows: `HS_2022`, `HS_2028`)
- **Columns:** `version_code` (PK), `label`, `effective_from`, `effective_to`, `status` (`ACTIVE`, `SCHEDULED`), `source_url`, `notes`.

#### 7. `hs_classifications` (`26,238` rows)
- **Columns:** `id` (PK), `hs_code` (Indexed), `hs_version` (FK -> `hs_versions.version_code`), `level` (`HEADING`: `955`, `SUBHEADING`: `2,090`, `NATIONAL`: `23,193`), `parent_code`, `country_code`, `description`, `chapter_notes`, `source_url`, `section`, `data_quality_tag` (`VERIFIED_REAL_DATA`).
- **Issue:** All `26,238` rows use `HS_2022`; mixed international headings/subheadings and national extensions (`US`/`GB`) in one flat table.

#### 8. `hs_correlations` (`171` rows)
- **Columns:** `id` (PK), `source_version`, `target_version`, `source_code`, `target_code`, `mapping_type` (`ONE_TO_ONE`, `ONE_TO_MANY`, `MANY_TO_ONE`, `PARTIAL`), `is_partial` (`BOOLEAN`), `notes`, `source_url`, `verification_status`, `retrieved_at`.
- **Note:** Currently **unwired** from `eligibility_service` and `graph_builder`.

#### 9. `tariff_records` (`11,583` rows)
- **Columns (43):** `id` (PK), `record_id` (UNIQUE), `importing_country`, `exporting_country`, `country_of_origin`, `hs_code`, `hs_nomenclature_version`, `product_description`, `raw_product_description`, `duty_type` (`MFN_DUTY`, `PREFERENTIAL_DUTY`, `OTHER_CHARGE`), `duty_scope` (`IMPORT`, `EXPORT`), `tariff_basis`, `mfn_rate`, `mfn_rate_text`, `preferential_rate`, `preferential_rate_text`, `other_preferential_rate`, `other_preferential_text`, `vat_or_gst_rate`, `vat_or_gst_text`, `currency_or_unit_if_applicable`, `additional_duties_or_measures` (`JSON`), `agreement_id`, `published_at`, `effective_from`, `effective_to`, `retrieved_at`, `source_id`, `source_organization`, `source_name`, `source_url`, `source_document`, `source_version`, `retrieval_method`, `verification_status`, `content_hash`, `is_current` (`BOOLEAN`), `notes`, `jurisdiction` (`GB`, `XI`, `US`, `NULL`), `trade_program`, `exemption_code`, `additional_code`, `data_quality_tag`.
- **Gap:** `agreement_id` and `source_id` lack foreign-key constraints to `agreements` and `data_sources`.

#### 10. `tariff_change_logs` (`0` rows)
- **Columns:** `id` (PK), `record_id`, `hs_code`, `importing_country`, `exporting_country`, `duty_type`, `field_changed`, `old_value`, `new_value`, `effective_date`, `source_name`, `source_url`, `detected_at`.

#### 11. `customs_notifications` (`25` rows)
- **Columns:** `id` (PK), `country_code`, `notification_number`, `hs_code`, `title`, `original_language_title`, `duty_impact`, `effective_from`, `effective_to`, `source_url`, `retrieved_at`, `verification_status`.

---

### Group C — Regulatory Measures & Export Controls

#### 12. `regulatory_requirements` (`43` rows)
- **Columns:** `req_id` (PK), `country`, `jurisdiction`, `authority`, `regulation_id`, `title`, `product_category`, `hs_references` (`JSON`), `technical_requirements`, `certification_requirements`, `applicable_standards` (`JSON`), `legal_status`, `effective_date`, `expiry_or_supersession_date`, `source_url`, `local_path`, `content_hash`, `verification_status`, `retrieved_at`.
- **Semantic Note:** Isolated from `products`, `boms`, `hs_classifications` (uses untyped `JSON` array `hs_references`), and absent from Neo4j.

#### 13. `export_control_items` (`10,384` rows: `637 CCL_ECCN`, `9,747 SCHEDULE_B`)
- **Columns:** `id` (PK), `country_code`, `control_type`, `code`, `parent_code`, `title`, `description`, `control_reasons`, `technical_parameters`, `license_requirements`, `effective_from`, `source_url`, `source_document`, `verification_status`, `retrieved_at`.
- **Semantic Note:** Completely disconnected from `tariff_records`, `hs_classifications`, and Neo4j.

---

### Group D — Products, BOMs, Components & Supply Chain

#### 14. `products` (`275` rows)
- **Columns:** `product_id` (PK), `product_name`, `product_description`, `hs_code`, `hs_version`, `category`, `source_dataset`, `verification_status`, `created_at`.

#### 15. `boms` (`275` rows)
- **Columns (26):** `bom_id` (PK), `product_id` (FK -> `products.product_id`), `product_name`, `product_description`, `hs_code`, `hs_version`, `final_product_value`, `ex_works_price`, `fob_value`, `customs_value`, `currency`, `source_dataset`, `verification_status`, `is_sample`, `notes`, `created_at`, `updated_at`, `data_quality_tag`, `workflow_state`, `original_filename`, `original_headers_json`, `column_mapping_json`, `raw_upload_rows_json`, `extra_columns_json`, `validation_report_json`, `user_enrichments_json`.
- **Note:** Heavy serialization of uploaded user workbooks and validation reports into `TEXT`-encoded JSON columns (`raw_upload_rows_json`, `user_enrichments_json`, etc.) for dynamic user-uploaded BOM workflows.

#### 16. `bom_components` (`1,970` rows)
- **Columns (43):** `id` (PK), `component_id`, `bom_id` (FK -> `boms.bom_id`), `parent_component_id`, `component_name`, `hs_code`, `mpn`, `manufacturer`, `supplier_name`, `supplier_country`, `country_of_origin`, `manufacturing_location`, `manufacturing_process`, `component_cost`, `currency`, `quantity`, `unit`, `component_mass`, `mass_unit`, `origin_status`, `evidence_reference`, `verification_status`, `datasheet_url`, `material`, `unit_price`, `cost_basis`, `price_source`, `price_retrieval_date`, `price_verification_status`, `original_hs_code`, `original_hs_version`, `suggested_hs_code`, `hs_confidence`, `hs_classification_source`, `hs_verification_status`, `hs_human_confirmed`, `hs_version`, `origin_evidence_type`, `origin_verification_status`, `original_values_json`, `extra_attributes_json`, `enrichment_provenance_json`, `origin_country_code`.
- **Critical Data Quality & Schema Issues:**
  - `1,916 / 1,982` component rows analyzed (including catalog/BOM union query or `1,970` live rows; check showed `missing_cost: 1913`, `origin UNKNOWN: 1916`) lack unit price and origin because academic Figshare/Zenodo disassembly BOMs do not report supplier or commercial cost.
  - No FK to `suppliers` (`suppliers` has `92` normalized rows, while `bom_components.supplier_name` is plain free text).
  - No FK to `manufacturing_processes` (`0` rows).
  - Conflates `country_of_origin` (`VARCHAR(8)` text/code), `origin_country_code`, and `origin_status` (`UNKNOWN`, `ORIGINATING`, `NON_ORIGINATING`, `DECLARED_TEST`) without scoping origin qualification to a specific agreement (`UK_INDIA_CETA` vs `APTA_PSA`).

#### 17. `catalog_components` (`791` rows)
- **Columns:** `id` (PK), `mpn`, `component_name`, `manufacturer`, `manufacturer_country`, `category`, `description`, `suppliers_json` (`JSON`), `unit_price`, `currency`, `stock`, `datasheet_url`, `confidence_score`, `risk_score`, `source_dataset`, `attribution`, `suggested_hs_code`.

#### 18. `suppliers` (`92` rows)
- **Columns:** `supplier_id` (PK), `supplier_name`, `supplier_country`, `source_dataset`, `verification_status`, `metadata_json` (`JSON`). **Orphaned from `bom_components`**.

#### 19. `manufacturing_processes` (`0` rows)
- **Columns:** `process_id` (PK), `process_name`, `description`, `location_country`, `is_simple_assembly`. Unpopulated in SQL, even though `graph_builder` generates 34 `ManufacturingProcess` nodes directly from text in `bom_components.manufacturing_process`!

---

### Group E — Compliance Decisions, Evidence, Provenance & Sources

#### 20. `compliance_analyses` (`41` rows)
- **Columns (22):** `analysis_id` (PK), `bom_id` (FK -> `boms.bom_id`), `importing_country`, `exporting_country`, `hs_code`, `product_name`, `agreement_id`, `assessment_date`, `outcome`, `rule_applied_id`, `rule_summary`, `rvc_result` (`JSON`), `tariff_shift_result` (`JSON`), `process_check_result` (`JSON`), `inputs_used` (`JSON`), `missing_information` (`JSON`), `tariff_comparison` (`JSON`), `currency_normalization` (`JSON`), `citations` (`JSON`), `explanation`, `legal_disclaimer`, `created_at`.
- **Issue:** `agreement_id` and `rule_applied_id` have no SQL FKs; outcomes observed: `ELIGIBLE` (`13`), `INSUFFICIENT_DATA` (`13`), `NO_APPLICABLE_FTA` (`8`), `REQUIRES_HUMAN_REVIEW` (`4`), `NOT_ELIGIBLE` (`3`).

#### 21. `assessment_evidence` (`60` rows)
- **Columns:** `id` (PK), `analysis_id` (FK -> `compliance_analyses.analysis_id`), `evidence_type`, `source_table`, `source_record_id`, `summary`, `citation_url`, `page_number`. Polymorphic (`source_table` + `source_record_id`), lacking formal relational integrity.

#### 22. `origin_certificates` (`0` rows)
- **Columns:** `cert_id` (PK), `document_name`, `certificate_type`, `issuing_organization`, `country`, `issue_date`, `valid_from`, `valid_to`, `bom_id` (FK -> `boms`), `component_id`, `component_name`, `verification_status`, `source_or_file_ref`, `notes`, `created_at`.

#### 23. `legal_documents` (`32` rows)
- **Columns:** `doc_id` (PK), `title`, `doc_type`, `country_or_agreement`, `source_url`, `local_path`, `published_at`, `retrieved_at`, `sha256_hash`, `page_count`, `verification_status`.
- **Gap:** `published_at` is `NULL` on 31 of 32 seeded rows, and `sha256_hash` / `page_count` are inconsistently populated (`page_count` missing on Chapter 2/3 PDFs in DB even when `uk_india_ceta_chapter_3_rules_of_origin.pdf` is present locally).

#### 24. `currency_rates` (`4` rows)
- **Columns:** `id` (PK), `base_currency`, `quote_currency`, `rate`, `rate_date`, `source_name`, `source_url`, `retrieved_at`.

#### 25. `data_sources` (`9` rows)
- **Columns:** `source_id` (PK), `name`, `country`, `collection_method`, `official_url`, `additional_urls` (`JSON`), `duty_scope`, `refresh_frequency_hours`, `rate_limit_rpm`, `last_attempted_at`, `last_successful_at`, `status`, `records_extracted`, `changes_detected`, `last_document_hash`, `last_version`, `error_details`, `notes`, `enabled`.

#### 26. `source_retrieval_logs` (`0` rows)
- **Columns:** `id` (PK), `source_id` (FK -> `data_sources`), `attempted_at`, `completed_at`, `status`, `extraction_method`, `records_fetched`, `changes_detected`, `document_hash`, `error_message`. **Never written by active acquisition scripts.**

#### 27. `dataset_registry` (`20` rows)
- **Columns (32):** Full provenance/manifest table mirroring `backend/data/manifests/dataset_registry.json` (`dataset_id` PK, `acquisition_status`, `ingestion_status`, `validation_status`, `content_hash`, `licence`, `records_extracted`, `records_imported`, `local_path`, `validation_report_json`, etc.).

---

## 3. PostgreSQL Migration & Ontology Synchronization Findings

1. **PostgreSQL vs. SQLite Portability:** `models.py` uses portable SQLAlchemy types (`JSON`, `Text`, `Float`, `DateTime`), except `session.py` executes SQLite-specific `PRAGMA table_info` / `ALTER TABLE` guards. No `JSONB` indexes or `pgvector` extensions exist yet on PC1.
2. **Duplication Between SQL and Neo4j:** All `13` Neo4j labels mirror SQL tables/text fields without a unified external URI or IRI scheme (`node_id` strings like `country:IN`, `hs:850760`, `bom:...`, `rule:...`).
3. **JSON-Blob Anti-Patterns:** Critical semantic concepts — component supplier alternatives (`suppliers_json`), regulatory HS mappings (`hs_references`), rule exceptions (`exceptions_and_tolerances` text), and validation results (`validation_report_json`) — are trapped inside JSON/text columns instead of typed relational or graph structures.
