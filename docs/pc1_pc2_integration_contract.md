# TradeLens — PC1 ↔ PC2 Integration Contract

> **Scope:** Authoritative API, data access, synchronization, and security contract between **PC1** (existing TradeLens FastAPI backend) and **PC2** (`tradelens-ai` microservice).  
> **Grounding:** Every existing endpoint, HTTP method, query/path parameter, and Pydantic schema below is verified directly against `backend/app/main.py`, `backend/app/api/routes/*.py`, and `backend/app/database/schemas.py`. Unimplemented capabilities are explicitly labeled `NOT IMPLEMENTED` or `PROPOSED`.

---

## 1. Integration Architecture & Rules

1. **Topology:** Option A — Independent Service (`PC2` calls `PC1` over HTTP REST JSON via a typed async `httpx` client).
2. **Authoritative Source of Truth:** PC1 owns structured trade records (`backend/data/tradelens.db` / PostgreSQL) and the Knowledge Graph (`Neo4j` / `backend/data/processed/graph_fallback.json`). **PC2 must NEVER connect directly to PC1's SQLite file or PostgreSQL database for writes or reads.**
3. **Read/Compute Separation:** PC2 retrieves tariffs, agreements, rules, BOMs, FX rates, HS nomenclature, and Knowledge Graph paths from PC1, and delegates all origin math (`RVC`, `CTH/CTSH/CC`, compliance verdict) to PC1 `POST /api/compliance/analyze`.
4. **Authentication Current State (`NOT IMPLEMENTED`):** PC1 currently has **zero authentication or authorization middleware** (`CORSMiddleware` allows `http://localhost:5173`, `http://127.0.0.1:5173`, `http://localhost:3000`). Production or LAN deployment across PC1–PC2 requires adding `X-Service-Token` header verification (`PROPOSED`).

---

## 2. Complete Inventory of Existing PC1 Endpoints (`IMPLEMENTED AND VERIFIED`)

Base URL (PC1 default): `http://localhost:8000` (API prefix `/api`, Swagger at `/docs`).

### 2.1 System & Health (`backend/app/main.py`)

| Method | Path | Purpose | Response Highlights | Status |
|---|---|---|---|---|
| `GET` | `/api/health` | Service health & entity counts | `{status, database_dialect, neo4j_connected, graph_backend, current_tariff_records, registered_sources, boms_count, catalog_components_count}` | `IMPLEMENTED AND VERIFIED` |
| `GET` | `/api/countries` | Supported 4 countries + 12 routes | `List[CountryInfo]` (`iso2`, `iso3`, `name`, `customs_authority`, `primary_source_url`, `default_currency`, `supported_routes`) | `IMPLEMENTED AND VERIFIED` |
| `GET` | `/api/dashboard/summary` | Aggregate counts, FX summary, recent changes & analyses | `{countries_supported, directional_routes_supported, tariff_records_collected, historical_snapshots_total, data_sources_total, data_sources_connected, pending_source_updates, last_successful_refresh, compliance_analyses_performed, agreements_count, origin_rules_count, products_count, boms_count, catalog_components_count, origin_certificates_count, fx_rates, graph_backend, recent_changes, recent_compliance_results}` | `IMPLEMENTED AND VERIFIED` |

### 2.2 Tariffs (`backend/app/api/routes/tariffs.py`)

| Method | Path | Parameters / Body | Response Schema | Freshness / Provenance |
|---|---|---|---|---|
| `GET` | `/api/tariffs/search` | Query: `importing_country`, `exporting_country`, `hs_code`, `query`, `include_historical` (bool=false), `limit` (1–200, default 50) | `List[TariffRecordOut]` | Returns `retrieved_at`, `effective_from`, `effective_to`, `source_name`, `source_url`, `source_document`, `source_version`, `retrieval_method`, `verification_status`, `is_current` |
| `POST` | `/api/tariffs/refresh` | Body `TariffRefreshRequest`: `{importing_country (2-3 chars), exporting_country?, hs_code (4-12 chars), live_fetch: bool=true}` | `{source_id, live_fetch, success, status, error_message, records_saved, changes_detected, records: List[TariffRecordOut]}` | Triggers live HMRC/USITC/ICEGATE/China lookup + appends `TariffChangeLog` + rebuilds KG. Errors: `400`, `500` |
| `GET` | `/api/tariffs/history` | Query: `hs_code`, `importing_country`, `limit` (1–300, default 100) | `{snapshots: List[TariffRecordOut], changes: List[TariffChangeLogOut]}` | Preserves non-current historical snapshots and field diffs |

> **Critical Provenance Note:** `mfn_rate` and `preferential_rate` are `float | null`. PC2 must treat `null` as unavailable/unknown, never `0%`.

### 2.3 Agreements & Rules of Origin (`backend/app/api/routes/agreements.py`)

| Method | Path | Parameters | Response Schema | Integration Note |
|---|---|---|---|---|
| `GET` | `/api/agreements` | Query: `importing_country?`, `exporting_country?` (if both supplied, filters active/pending bilateral & regional agreements containing both parties) | `List[AgreementOut]` | Includes `agreement_type`, `parties`, `status` (`IN_FORCE`, etc.), `entry_into_force_date`, `signed_date`, `tolerance_de_minimis_pct`, `default_rvc_formula`, `default_rvc_threshold`, `cumulation_notes`, `source_url`, `source_document` |
| `GET` | `/api/agreements/{agreement_id}/rules` | Path: `agreement_id`; Query: `hs_code?` (longest HS prefix first, `HUMAN_VERIFIED` prioritized) | `List[OriginRuleOut]` | Includes `rule_type`, `rule_logic`, `rvc_threshold`, `rvc_method`, `tariff_shift_level`, `specific_manufacturing_process`, `exceptions_and_tolerances`, `legal_text`, `source_document`, `source_url`, `article_reference`, `annex_reference`, `page_number`, `clause_reference`, `confidence_score`, `verification_status`. `404` if agreement missing |

### 2.4 Bill of Materials & Component Catalog (`backend/app/api/routes/bom.py`)

| Method | Path | Parameters / Body | Response Schema | Notes |
|---|---|---|---|---|
| `GET` | `/api/bom` | Query: `search?` | `List[BOMOut]` (max 100 ordered by `created_at` desc) | Returns nested `components: List[BOMComponentOut]` |
| `GET` | `/api/bom/catalog/components` | Query: `q?`, `category?`, `limit` (1–200, default 30) | `List[CatalogComponentOut]` | Queries 791 HuggingFace electronics components (CC BY 4.0) |
| `GET` | `/api/bom/{bom_id}` | Path: `bom_id` | `BOMOut` (`404` if missing) | Includes `verification_status` (`ILLUSTRATIVE_DEMO`, `OFFICIAL_RESEARCH_DATASET`, `OPEN_SOURCE_HARDWARE_BOM`, `USER_ENTERED`) |
| `POST` | `/api/bom` | Body: `BOMCreateIn` | `BOMOut` | Side effect: creates `Product` if `product_id` omitted & triggers `rebuild_knowledge_graph(db)` |
| `PUT` | `/api/bom/{bom_id}` | Path: `bom_id`; Body: `BOMUpdateIn` | `BOMOut` | Side effect: replaces `components` if supplied & rebuilds KG |
| `DELETE` | `/api/bom/{bom_id}` | Path: `bom_id` | `{status: "deleted", bom_id}` | Mutating endpoint — **PC2 agent must NOT call automatically without explicit user action** |
| `POST` | `/api/bom/upload` | Multipart form: `file` (`.csv/.xlsx/.xls`), `product_name`, `hs_code`, `final_product_value?`, `ex_works_price?`, `fob_value?`, `currency="INR"` | `BOMOut` | Side effect: creates Product + BOM + rebuilds KG |

### 2.5 Compliance Analysis (`backend/app/api/routes/compliance.py`)

| Method | Path | Parameters / Body | Response Schema | Notes |
|---|---|---|---|---|
| `GET` | `/api/compliance/corridors` | None | `List[CorridorStatus]` (all 12 directional corridors) | Reports `route`, `has_fta`, `agreement_id`, `agreement_name`, `agreement_status`, `entry_into_force_date`, `origin_rules_count`, `sample_mfn_rate`, `expected_baseline_status` |
| `GET` | `/api/compliance` | None | `List[ComplianceAnalysisOut]` (max 50) | Past assessments |
| `POST` | `/api/compliance/analyze` | Body `ComplianceAnalyzeRequest`: `{bom_id?, bom?, importing_country, exporting_country, hs_code, product_name?, agreement_id?, rvc_method_override?, assessment_date?}` | `ComplianceAnalysisOut` | **Primary deterministic compliance endpoint for PC2.** Outcomes: `ELIGIBLE`, `NOT_ELIGIBLE`, `NO_APPLICABLE_FTA`, `INSUFFICIENT_DATA`, `REQUIRES_HUMAN_REVIEW`. Auto-attempts live GB/US tariff recovery if cached tariff missing; creates persisted analysis + `AssessmentEvidence` + rebuilds KG |
| `GET` | `/api/compliance/{analysis_id}` | Path: `analysis_id` | `ComplianceAnalysisOut` merged with `report` object | Returns full formatted report (`format_compliance_report`) |

### 2.6 Knowledge Graph (`backend/app/api/routes/graph.py`)

| Method | Path | Parameters | Response | Notes |
|---|---|---|---|---|
| `GET` | `/api/graph` | Query: `limit_nodes` (10–500, default 180) | `{backend, neo4j_error, node_count, edge_count, nodes, edges}` | Reads from local `graph_fallback.json` (syncs from Neo4j on build) |
| `GET` | `/api/graph/product/{product_id}` | Path: `product_id` (accepts raw ID, `product:<id>`, `bom:<id>`, `hs:<code >`) | `{backend, root_id, nodes, edges, qualification_paths}` | **Primary multi-hop KG explanation endpoint for PC2** (depth=4 traversal + textual `qualification_paths`) |
| `GET` | `/api/graph/node/{node_id:path}` | Path: `node_id` (e.g. `fta:UK_INDIA_CETA`); Query: `depth` (1–4, default 2) | `{backend, root_id, nodes, edges}` | Subgraph around any node |
| `POST` | `/api/graph/rebuild` | None | `{status: "rebuilt", backend, nodes, edges}` | Administrative rebuild |

### 2.7 Data Sources (`backend/app/api/routes/sources.py`)

| Method | Path | Parameters | Response | Notes |
|---|---|---|---|---|
| `GET` | `/api/sources` | None | `List[DataSourceOut]` | All 9 registered sources |
| `GET` | `/api/sources/status` | None | `{total_sources, status_breakdown, sources}` | Freshness monitor |
| `POST` | `/api/sources/{source_id}/refresh` | Path: `source_id`; Query: `hs_code="850760"` | `{source_id, status, ...}` | Triggers collector / CETA download + rebuilds KG |
| `POST` | `/api/sources/import-document` | Multipart: `file`, `country`, `source_name`, `source_url` | `{status: "imported", country, file_saved, records_imported}` | Manual CBIC/GACC schedule CSV/XLSX ingestion |

### 2.8 Currency, Evidence & HS Nomenclature (`backend/app/api/routes/evidence.py`)

| Method | Path | Parameters / Body | Response Schema | Notes |
|---|---|---|---|---|
| `GET` | `/api/currency/rates` | None | `List[CurrencyRateOut]` | Latest USD-based INR, GBP, CNY, USD rates |
| `POST` | `/api/currency/refresh` | None | `{success, source, rate_date, rates}` | Refreshes via ECB/Frankfurter or Open ER API |
| `GET` | `/api/evidence` | Query: `bom_id?` | `List[OriginCertificateOut]` | Lists origin certificates/declarations |
| `POST` | `/api/evidence` | Body: `OriginCertificateIn` | `OriginCertificateOut` | Metadata registration |
| `POST` | `/api/evidence/upload` | Multipart: `file`, `document_name`, `certificate_type`, `issuing_organization`, `country`, `issue_date`, `valid_to?`, `bom_id?`, `component_name?`, `notes?` | `OriginCertificateOut` | Writes to `backend/data/evidence/` |
| `DELETE` | `/api/evidence/{cert_id}` | Path: `cert_id` | `{status: "deleted", cert_id}` | Mutating endpoint — user-initiated only |
| `GET` | `/api/hs/versions` | None | `List[HSVersion]` | Returns `HS_2022` (`ACTIVE`) & `HS_2028` (`SCHEDULED`) |
| `GET` | `/api/hs/classifications` | Query: `q?` | `List[HSClassification]` (max 100) | WCO 2/4/6-digit hierarchy |

---

## 3. Existing PC1 Limitations Affecting PC2 Integration

PC2's tool wrappers and LangGraph validation logic MUST account for these verified PC1 behaviors:
1. **No standalone RVC or Tariff-Shift HTTP endpoints:** `rvc_calculator.py` and `tariff_shift_checker.py` exist as internal Python modules only; they are exposed exclusively via `POST /api/compliance/analyze`.
2. **Persistence side effect on `/api/compliance/analyze`:** Every `POST /api/compliance/analyze` inserts a row into `compliance_analyses` and calls `rebuild_knowledge_graph(db)`. Do not spam this endpoint in tight retry loops or exploratory "what-if" loops without user intent.
3. **Unreviewed Annex 3A Rules (`86/94`):** Calling `POST /api/compliance/analyze` on any HS heading other than the 6 `HUMAN_VERIFIED` CETA headings (`62`, `8471`, `8501`, `8507`, `8517`, `854143`) will return `REQUIRES_HUMAN_REVIEW` if the matched extracted rule has `verification_status = "EXTRACTED_REQUIRES_REVIEW"`.
4. **UK GB vs. XI Gap:** `uk_hmrc.py` queries `/api/v2` (`UK_HMRC_API_BASE`), which returns Great Britain measures, and hardcodes `"importing_country": "GB"`. Northern Ireland (`/xi/api` EU Windsor Framework measures) is `NOT IMPLEMENTED` on PC1.
5. **No Regulatory or Legal Document APIs:** `legal_documents` (`2` rows), `customs_notifications` (`0` rows), and `tariff_commitments` (`6` rows) have **no HTTP GET endpoints** on PC1.
6. **Limited HS Classification Coverage:** `hs_classifications` currently has only **17** seeded rows. Any other HS lookup must fall back to UK HMRC / USITC tariff descriptions or RAG legal texts.
7. **No Auth / Rate Limiting:** PC1 relies on local network trust. Do not pass untrusted end-user HTTP payloads directly through without schema validation on PC2.

---

## 4. Missing Capabilities & Proposed Future PC1 APIs (`PROPOSED`)

To support clean production document discovery, regulatory queries, and cross-service security without breaking PC1, the following minimal additions to PC1 are `PROPOSED` (not implemented yet):

| Endpoint (`PROPOSED`) | Method | Purpose | Needed By |
|---|---|---|---|
| `/api/documents` | `GET` | List registered `LegalDocument` records + approved filesystem manifest (`doc_id`, `title`, `doc_type`, `country_or_agreement`, `source_url`, `sha256_hash`, `page_count`, `verification_status`, `effective_date`, `updated_at`) | PC2 RAG Discovery (`rag/discovery.py`) |
| `/api/documents/{doc_id}/content` | `GET` | Stream approved raw PDF/HTML/XLSX bytes or pre-verified manifest for SHA-256 hash verification & extraction | PC2 RAG Ingestion (`rag/ingestion.py`) |
| `/api/agreements/{agreement_id}/commitments` | `GET` | Query `tariff_commitments` table (Annex 2A staging schedules, MOP %, base rates) by `hs_code`, `importing_country`, `exporting_country` | PC2 FTA Discovery & Preferential Comparison |
| `/api/products` & `/api/products/{product_id}` | `GET` | Dedicated Product Master listing distinct from BOMs | PC2 Product Search |
| `/api/regulatory/requirements` | `GET` | Query future `regulatory_requirements` / `customs_notifications` tables by `country`, `jurisdiction`, `hs_code`, `category` | PC2 Regulatory Workflow |
| `/api/rvc/preview` | `POST` | Stateless RVC/tariff-shift dry-run without writing `compliance_analyses` or triggering `rebuild_knowledge_graph` | PC2 Interactive BOM Simulation |
| `X-Service-Token` dependency | Header | Shared secret / service token validation on internal PC1↔PC2 requests | Security Boundary |

**Bootstrap Interim Contract (While `/api/documents` is `NOT IMPLEMENTED`):**  
Until PC1 exposes `GET /api/documents`, PC2 must ingest from an **explicitly approved read-only document export bundle / manifest JSON** generated from PC1's verified repositories (`backend/data/agreements/india_uk_ceta/` + `backend/data/raw/wto/WTO_AllRTAs.xlsx`), never by assuming live arbitrary filesystem access across machines and never by reading unverified/excluded files.

---

## 5. PC2 AI Service Outbound API Contract (`PROPOSED` for Frontend Integration)

PC1's React frontend (`frontend/src/`) will call PC2 (`http://localhost:8100/ai/v1`) in Phase 8:

| Method & Path (`PROPOSED`) | Request Schema | Response Schema | Purpose |
|---|---|---|---|
| `GET /ai/v1/health` | — | `{status, llm_backend, model_id, pc1_reachable, pgvector_ready, indexed_documents}` | Service & dependency health |
| `POST /ai/v1/chat` | `{session_id?, message, context?: {importing_country?, exporting_country?, uk_jurisdiction?, hs_code?, bom_id?, agreement_id?}}` | `{session_id, intent, answer, compliance_outcome?, tool_calls_summary, missing_information[], citations[], requires_human_review, latency_ms}` | Grounded conversational trade intelligence |
| `POST /ai/v1/chat/stream` | Same as `/chat` | Server-Sent Events (SSE): status events (`node_started`), final JSON payload | Streaming UX for React copilot |
| `GET /ai/v1/conversations/{session_id}` | Path: `session_id` | `{session_id, messages[], context}` | Conversation history retrieval |
| `POST /ai/v1/rag/sync` | `{manifest_path?, force_reindex?: bool}` | `{documents_scanned, new_indexed, updated, skipped_unchanged, quarantined}` | Controlled RAG document sync |
| `POST /ai/v1/regulatory/assess` | `{country, jurisdiction?, hs_code?, product_name, intended_use?, specifications?}` | `{status, requirements[], rag_citations[], missing_specifications[], requires_human_review}` | 4-country product regulatory check |
