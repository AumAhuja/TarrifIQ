# TradeLens — AI Data Inventory, RAG Architecture & Fine-Tuning Data Specification (PC2)

> **Verification Guarantee:** Every filename, byte size, page count, SQLite row count, and table name below was directly verified by inspecting PC1's filesystem and `backend/data/tradelens.db`. Unverified or missing items are explicitly marked `MISSING` or `0 rows`.

---

## 1. Complete Inventory of Actual PC1 Database Tables (`backend/data/tradelens.db`)

Verified across all **24** SQLite tables created by `backend/app/database/models.py`:

| # | SQLite Table | Verified Row Count | Primary API Exposure on PC1 | Utilization Category |
|---|---|---|---|---|
| 1 | `countries` | `4` (`IN`, `CN`, `GB`, `US`) | `GET /api/countries` | Structured API Retrieval |
| 2 | `hs_versions` | `2` (`HS_2022` ACTIVE, `HS_2028` SCHEDULED) | `GET /api/hs/versions` | Structured API Retrieval |
| 3 | `hs_classifications` | `17` (subset of Ch. 62, 84, 85) | `GET /api/hs/classifications` | Structured API Retrieval |
| 4 | `products` | `15` | Embedded in `/api/bom` & `/api/graph` | Structured API Retrieval |
| 5 | `boms` | `17` (5 Figshare + 2 PCB + 6 Demo + 4 User) | `GET /api/bom`, `GET /api/bom/{bom_id}` | Structured API + Reviewed FT/Eval |
| 6 | `bom_components` | `89` | Embedded inside `BOMOut.components` | Structured API Retrieval |
| 7 | `catalog_components` | `791` (HuggingFace dataset) | `GET /api/bom/catalog/components` | Structured API Retrieval Only |
| 8 | `suppliers` | `92` (from HuggingFace suppliers) | Graph nodes only (no REST list) | Reference / Graph Only |
| 9 | `manufacturing_processes` | `0` (`MISSING` in relational table; strings exist on `bom_components`) | None | `NOT IMPLEMENTED` in API |
| 10 | `tariff_records` | `29` (`is_current=1`: 29; historical: 0) | `GET /api/tariffs/search`, `/history` | **Structured API Only (NEVER embed)** |
| 11 | `tariff_change_logs` | `0` | `GET /api/tariffs/history` | Structured API Only |
| 12 | `customs_notifications` | `0` | None (`NOT IMPLEMENTED`) | Empty — Missing Regulatory Data |
| 13 | `legal_documents` | `2` (`wto_all_rtas_xlsx`, `ceta_annex3a`) | None (`NOT IMPLEMENTED` API) | Document Discovery Metadata |
| 14 | `data_sources` | `9` | `GET /api/sources`, `/api/sources/status` | Structured API Freshness Monitor |
| 15 | `source_retrieval_logs` | `0` | None | Internal Execution Audit |
| 16 | `agreements` | `2` (`UK_INDIA_CETA`, `APTA_PSA`) | `GET /api/agreements` | Structured API + Citation Provenance |
| 17 | `agreement_parties` | `4` (`GB`, `IN` for CETA; `CN`, `IN` for APTA) | Embedded in `AgreementOut.parties` | Structured API |
| 18 | `origin_rules` | `97` (`UK_INDIA_CETA`: 94, `APTA_PSA`: 3) | `GET /api/agreements/{id}/rules` | Structured API + Reviewed FT/Eval |
| 19 | `tariff_commitments` | `6` (`UK_INDIA_CETA` Annex 2A UK sample lines) | Used internally in compliance engine | Proposed API (`/commitments`) |
| 20 | `compliance_analyses` | `13` (various IN->GB, IN->CN, CN->US, CN->GB) | `GET /api/compliance`, `/{id}` | Structured API + Explanation FT/Eval |
| 21 | `assessment_evidence` | `12` | Embedded in compliance workflow | Structured Provenance |
| 22 | `currency_rates` | `4` (`USD/INR`, `USD/GBP`, `USD/CNY`, `USD/USD`) | `GET /api/currency/rates` | Structured API Only |
| 23 | `origin_certificates` | `0` | `GET /api/evidence` | Structured API (`backend/data/evidence/` absent) |
| 24 | *(alembic/system)* | *(24 total user tables above)* | — | — |

### 1.1 Exact Breakdown of `tariff_records` (`29` Current Rows) and `origin_rules` (`97` Rows)

- **Tariff Records (`29` current):**
  - `GB <- IN`: `6` `MFN_DUTY` (`IMPORT`), `6` `PREFERENTIAL_DUTY` (`IMPORT`), `6` `OTHER_CHARGE` (`EXPORT`) — all `LIVE_RETRIEVED` via HMRC v2.
  - `GB <- CN`: `3` `MFN_DUTY` (`IMPORT`), `3` `OTHER_CHARGE` (`EXPORT`) — `LIVE_RETRIEVED`.
  - `IN <- GB`: `1` `MFN_DUTY` (`IMPORT`) — `LIVE_RETRIEVED` via ICEGATE Playwright.
  - `US <- GB`: `2` `MFN_DUTY` (`IMPORT`); `US <- CN`: `1` `MFN_DUTY` (`IMPORT`); `US <- IN`: `1` `MFN_DUTY` (`IMPORT`) — `LIVE_RETRIEVED` via USITC REST.
  - **`CN` Importing Tariffs:** `0` rows (`china_customs_portal` is `BLOCKED_OR_RESTRICTED` due to CAPTCHA; no PRC schedule uploaded to `backend/data/raw/china/`).
- **Origin Rules (`97` total):**
  - `UK_INDIA_CETA`: `6` `HUMAN_VERIFIED`, `86` `EXTRACTED_REQUIRES_REVIEW`, `2` `CANNOT_PARSE_MANUAL_REVIEW`.
  - `APTA_PSA`: `3` `EXTRACTED_REQUIRES_REVIEW` (Chapter `85`, `84`, `62` Rule 3(b) 55% MaxNOM).

---

## 2. Official FTA & Treaty Document Inventory (`backend/data/agreements/` & `backend/data/raw/wto/`)

| Filename | Actual PC1 Storage Path | Format / Size | Document Title | Agreement / Countries | Chapter / Annex | Authority | Verification Status | RAG Suitability | Extraction Limitations |
|---|---|---|---|---|---|---|---|---|---|
| `uk_india_ceta_chapter_3_rules_of_origin.pdf` | `backend/data/agreements/india_uk_ceta/uk_india_ceta_chapter_3_rules_of_origin.pdf` | PDF (399,342 B, **26 pages**) | UK–India CETA Chapter 3 — Rules of Origin | `UK_INDIA_CETA` (`GB`, `IN`) | Chapter 3 (Art. 3.1–3.30, cumulation, Art. 3.7 simple assembly, Art. 3.9 12.5% tolerance, Annex 3B) | UK DBT / GOV.UK | `OFFICIAL_DOCUMENT` (`VERIFIED`) | **Yes (Primary RAG)** | Cross-references Annex 3A & footnotes must stay attached |
| `uk_india_ceta_annex3a_product_specific_rules_of_origin.pdf` | `backend/data/agreements/india_uk_ceta/uk_india_ceta_annex3a_product_specific_rules_of_origin.pdf` | PDF (420,940 B, **33 pages**) | UK–India CETA Annex 3A — Product-Specific Rules of Origin | `UK_INDIA_CETA` (`GB`, `IN`) | Annex 3A (Headnotes + HS Chapters 01–97 PSR table) | UK DBT / GOV.UK | `OFFICIAL_DOCUMENT` (`86/94` rules unreviewed in DB) | **Yes (Primary RAG)** | Multi-page tables spanning headers (`CTH; or Standard QVC`); never split condition from exceptions |
| `uk_india_ceta_annex2a_schedules_tariff_commitments_for_goods.pdf` | `backend/data/agreements/india_uk_ceta/uk_india_ceta_annex2a_schedules_tariff_commitments_for_goods.pdf` | PDF (387,008 B, **14 pages**) | UK–India CETA Annex 2A — Schedules of Tariff Commitments (Headnotes/Staging) | `UK_INDIA_CETA` (`GB`, `IN`) | Annex 2A General Notes & Staging Categories | UK DBT / GOV.UK | `OFFICIAL_DOCUMENT` | **Yes (Primary RAG)** | Defines staging codes (`EIF`, `A`, `B3`, `B5`, etc.) |
| `uk_india_ceta_annex2a_a_india.pdf` | `backend/data/agreements/india_uk_ceta/uk_india_ceta_annex2a_a_india.pdf` | PDF (17,931,786 B, **1,401 pages**) | Annex 2A-a — Schedule of India Tariff Commitments | `UK_INDIA_CETA` (`GB -> IN`) | Annex 2A Part A (India schedule) | UK DBT / GOV.UK | `OFFICIAL_DOCUMENT` | **Conditional** (Parse structured lines -> PC1 `tariff_commitments`; index headnotes & section notes in RAG) | Huge 1,401-page dense table; pure vector chunking will lose row alignment |
| `uk_india_ceta_annex2a_b_uk.pdf` | `backend/data/agreements/india_uk_ceta/uk_india_ceta_annex2a_b_uk.pdf` | PDF (398,968 B, **26 pages**) | Annex 2A-b — Schedule of the United Kingdom Tariff Commitments | `UK_INDIA_CETA` (`IN -> GB`) | Annex 2A Part B (UK schedule) | UK DBT / GOV.UK | `OFFICIAL_DOCUMENT` (`6` lines seeded) | **Conditional** (Parse table to structured rows; index notes in RAG) | Dense tariff table |
| `chapter2_page.html` | `backend/data/agreements/india_uk_ceta/chapter2_page.html` | HTML (83,825 B) | GOV.UK Chapter 2 Landing Page (Trade in Goods) | `UK_INDIA_CETA` (`GB`, `IN`) | Chapter 2 Publication Metadata (confirms EIF `15 July 2026`) | GOV.UK | `OFFICIAL_DOCUMENT` | **Reference / Metadata** (Extract Chapter 2 PDF URL rather than indexing web nav Chrome) | Web wrapper HTML, not full Chapter 2 treaty PDF |
| `chapter3_page.html` | `backend/data/agreements/india_uk_ceta/chapter3_page.html` | HTML (95,498 B) | GOV.UK Chapter 3 Landing Page | `UK_INDIA_CETA` (`GB`, `IN`) | Chapter 3 Publication Metadata | GOV.UK | `OFFICIAL_DOCUMENT` | **Reference / Metadata** | Web wrapper HTML |
| `manifest.json` | `backend/data/agreements/india_uk_ceta/manifest.json` | JSON (3,271 B) | CETA Bundle Download Manifest | `UK_INDIA_CETA` | Provenance manifest (`collection.html` failed HTTP 404; 4 files downloaded `2026-12-11`) | PC1 `evidence_manager.py` | `VERIFIED` | **Metadata Sync Only** | Contains 1 `FAILED` entry for `collection.html` |
| `WTO_AllRTAs.xlsx` | `backend/data/raw/wto/WTO_AllRTAs.xlsx` | XLSX (205,270 B, `AllRTAs`: **663 rows**, `RTA Changes` sheet) | WTO Regional Trade Agreements Database | Global (`IN`, `CN`, `GB`, `US` filterable) | Sheets `AllRTAs`, `RTA Changes` | WTO RTA-IS | `OFFICIAL_DOCUMENT` | **No (Structured Registry / Reference Only)** | Ad-hoc WTO updates; never authoritative over national customs schedules |
| `itc_capture_0.json`, `itc_capture_2.json`, `itc_capture_3.json` | `backend/data/raw/wto/itc_capture_{0,2,3}.json` | JSON (112,073 B; 51,006 B; 280,283 B) | ITC RoO Facilitator API captures (`getftalist`, `countries`) | Global metadata (`FtaId` index) | Registry discovery capture | ITC `findrulesoforigin.org` | `AVAILABLE` / Metadata Only | **No (Reference Metadata Only)** | Contains agreement list only, NOT full PSR legal texts |
| `itc_capture_1.json`, `itc_capture_4.json` | `backend/data/raw/wto/itc_capture_{1,4}.json` | JSON (226 B; 117 B) | Accidental Playwright background network captures (`jnn-pa.googleapis.com`, `youtube.com`) | None | None | N/A (Noise) | `UNVERIFIED` (**QUARANTINE**) | **No — STRICTLY EXCLUDE** | Browser telemetry noise; never ingest or train |

> **Critical APTA Gap:** `APTA_PSA` (`CN <-> IN`, EIF `1976-06-17`) has `3` Chapter-level Rule 3(b) entries in `origin_rules`, **0** APTA PDF legal texts in `backend/data/agreements/`, and **0** National List of Concessions tariff commitment rows in `tariff_commitments`.

---

## 3. Existing Regulatory Document Inventory (`CRITICAL GAP`)

| Country | Dedicated Regulatory Docs on PC1 | Observed PC1 Coverage & Gap | Suitability for PC2 RAG Currently |
|---|---|---|---|
| **India (`IN`)** | **0 files** (`customs_notifications = 0`) | Only inline ICEGATE text notes inside `tariff_records` (`notes` / CCR string for HS `85076000`). `india_dgft_cbic_docs` data source status = `FAILED`. No BIS, FSSAI, CDSCO, CPCB, BEE, or e-Gazette PDFs stored | **None stored locally** — PC2 Phase 7 must retrieve/ingest verified statutory sources |
| **China (`CN`)** | **0 files** | No SAMR/CCC, GACC quarantine, MOFCOM licensing, or GB standard documents on PC1 | **None stored locally** |
| **United Kingdom (`GB` / `XI`)** | **0 files** | HMRC API returns live import/export control flags inside `tariff_records.additional_duties_or_measures`, but no OPSS/UKCA/EA/Windsor Framework (`XI`) statutory texts are stored | **Partial measure metadata only** via PC1 API; statutory RAG corpus not yet ingested |
| **United States (`US`)** | **0 files** | USITC returns `additionalDuties` & Section 301 placeholder notice inside `tariff_records`, but no eCFR, Federal Register, USTR Ch. 99 lists, FDA, FCC, EPA, or CPSC texts are stored | **None stored locally** |

---

## 4. Bill of Materials (BOM) Dataset Inventory (`Structured Data — Do Not Index Raw Rows in RAG`)

| Dataset Name | Actual Path / Storage | File Size / Record Counts | Schema / Available Columns | Missing Fields | License & Provenance | Primary & Secondary PC2 Use |
|---|---|---|---|---|---|---|
| **Disassembly BOM Workbook** | `backend/data/raw/bom_datasets/Disassembly_Detail_June2020.xlsx` (`Product_Bill_of_Materials_June2020.xlsx`) | 1,534,932 B (**26 sheets**); 1,504,645 B (**25 sheets**); **5** products imported in DB (`Dell Latitude CPi`, `Palm Treo 650`, `Galaxy Tab`, `DJI Phantom`, `XBOX 360`) | `Product name`, `Component`, `Total mass (g)`, material breakdown | **Cost = NULL, Supplier = NULL, Country of Origin = UNKNOWN, HS = heuristic/NULL** | Figshare DOI `10.6084/m9.figshare.12513695` (Babbitt et al., *Scientific Data* 2020) — **CC0 / Research Data** | **Structured API Retrieval** + Missing-Data & Mass-Only **Evaluation / Reviewed FT Cases** |
| **HuggingFace Electronics Supply Chain** | `backend/data/raw/bom_datasets/hf_electronic_components.json` *(in `.gitignore`)* + SQLite `catalog_components` (`791` rows) & `suppliers` (`92` rows) | **791 components**, 12 JSON keys (`mpn`, `manufacturer`, `category`, `description`, `manufacturer_country`, `datasheets`, `suppliers`, `is_chinese`, `confidence_score`, `risk_score`, `risk_factors`, `nexar_data`) | MPN, Manufacturer, Manufacturer Country, Suppliers, Unit Price (USD where present), Stock, Datasheet URL | **Legal Country of Origin != Manufacturer Country**; customs HS code only heuristic (`suggested_hs_code`) | `mdnh/electronic-components-supply-chain` — **CC BY 4.0**; underlying Nexar/Octopart metadata subject to third-party source terms (kept out of Git repo) | **Structured API Retrieval Only** (`GET /api/bom/catalog/components`). Never assert `manufacturer_country` as RoO `country_of_origin` |
| **GitHub PCB BOM Library** | `backend/data/raw/pcb_bom_library/` (**40 files** total; `.csv/.xlsx/.ods`, `LICENSE`, `README.md`) + `2` BOMs in DB (`gateway.csv` **18 rows**, `power.csv` **11 rows**) | 40 open-source hardware files; `2` ingested (`IoT Gateway PCB Assembly`, `Embedded Power Distribution PCB`) | `Value`, `Qty`, `MANUFACTURER_PART_NUMBER`, `Digikey/LCSC Part Number & URL`, `Footprint` | **Cost = NULL, Country of Origin = UNKNOWN, HS = missing/heuristic** | `github.com/Chiragb16/PCB-BOM-LIBRARY` — Educational & Open Hardware (`LICENSE`/`README.md`) | **Structured API Retrieval** + Missing-Origin Validation Tests |
| **Six Illustrative Customs BOMs** | SQLite `boms` (`6` rows `ILLUSTRATIVE_DEMO`) + `backend/data/samples/ev_battery_bom.csv` (4 rows) | EV Battery (`850760`), Laptop (`847130`), AC Motor (`850152`), Cotton Shirt (`620520`), Solar PV (`854143`), 5G Smartphone (`851713`) | Full BOM header (`ex_works_price`, `fob_value`, `currency="INR"`) + component HS, supplier/origin country, cost, process, `origin_status`, evidence note | Synthetic sample values (explicitly flagged `ILLUSTRATIVE_DEMO`, never real factory proof) | Internal TradeLens synthetic demonstration data | **Structured API Retrieval** + **Reviewed Fine-Tuning & Regression Eval Scenarios** (labeled illustrative) |
| **User-Created BOMs** | SQLite `boms` (`4` rows `USER_ENTERED`) | User test/live BOMs (`850760`, `854143`) | Custom component tables | Varies per user upload | User-entered (`USER_ENTERED`) | **Runtime User Context Only** (never train on private/unreviewed user BOMs) |

---

## 5. Knowledge Graph Inventory (`Neo4j` + `backend/data/processed/graph_fallback.json`)

- **Runtime Mode Verified:** `embedded_fallback` (`neo4j_connected: false`).
- **Observed Totals:** **335 Nodes**, **460 Edges**.
  - **Nodes by Label:** `Component` (89), `Supplier` (59), `HSCode` (49), `TariffRate` (29), `ManufacturingProcess` (27), `Product` (17), `BOM` (17), `Country` (15), `RulesOfOrigin` (14), `ComplianceAssessment` (13), `LegalDocument` (4), `TradeAgreement` (2).
  - **Edges by Type:** `CONTAINS` (103), `CLASSIFIED_UNDER` (89), `APPLIES_TO` (72), `SUPPLIED_BY` (59), `ORIGINATES_IN` (30), `UNDERGOES` (27), `HAS_BOM` (17), `SUPPORTS` (14), `EVALUATES` (13), `EXPORTS_TO` (12), `GOVERNED_BY` (12), `APPLIES_RULE` (8), `PARTY_TO` (4).
- **Important Rule:** PC2 queries the Knowledge Graph through `GET /api/graph/product/{id}` and `GET /api/graph/node/{id}`. Do **not** embed Knowledge Graph triples into `pgvector`.

---

## 6. Authoritative Data Utilization Matrix

| PC1 / External Source | Primary Role | Secondary Role | Prohibited Use |
|---|---|---|---|
| `uk_india_ceta_chapter_3_rules_of_origin.pdf`, `annex3a.pdf`, `annex2a_schedules.pdf` | **RAG (Indexed & Cited)** | Reviewed FT example & citation ground truth | Never summarize without exact page/article refs |
| `uk_india_ceta_annex2a_a_india.pdf` (1,401p) & `annex2a_b_uk.pdf` (26p) | **Structured Table Extraction -> PC1 `tariff_commitments`** | RAG for Annex headnotes & category explanations | Never rely solely on raw text embeddings for numeric rate staging |
| `tariff_records`, `currency_rates`, `hs_classifications` | **Structured PC1 API Retrieval** | Context formatting in tool-calling examples (non-static) | **NEVER embed into pgvector; NEVER bake rates into LLM weights** |
| `boms`, `bom_components`, `catalog_components` | **Structured PC1 API Retrieval** | Curated multi-turn tool-call & RVC/shift **FT / Eval** examples | Never index raw BOM rows into RAG; never treat `manufacturer_country` as `country_of_origin` |
| `compliance_analyses` (`13` rows) | **Structured API + Reviewed Explanation FT / Eval** | Ground-truth workflow regression checks | Split strictly so held-out eval cases are never seen in training |
| `WTO_AllRTAs.xlsx`, `itc_capture_{0,2,3}.json` | **Reference Only (FTA Registry)** | Metadata filter hints | Never treat WTO RTA rows as binding customs tariff rates |
| `itc_capture_{1,4}.json`, unverified `EXTRACTED_REQUIRES_REVIEW` PSRs | **Quarantine / Flagged Review** | — | **NEVER index into verified RAG or train as ground truth** |
| Future 4-country Regulatory Corpus (BIS, DGFT, SAMR, OPSS, `legislation.gov.uk`, eCFR, Federal Register) | **RAG + Structured `RegulatoryRequirement` Metadata** | Reviewed regulatory QA fine-tuning | Never claim compliance without product intended-use & spec verification |

---

## 7. RAG Ingestion, Extraction & Chunking Specification

### 7.1 Document Discovery Gap (`NOT IMPLEMENTED` on PC1)
PC1 lacks `GET /api/documents` and `GET /api/documents/{doc_id}/content`. Until PC1 implements those `PROPOSED` endpoints, PC2's `rag/discovery.py` ingests via an **explicitly exported signed/hashed manifest (`docs_export_manifest.json`)** generated from `backend/data/agreements/india_uk_ceta/` and approved official PDFs.

### 7.2 Document-Type-Specific Extraction & Chunking

| Document Category | Extractor Toolchain | Chunking Unit & Size | Mandatory Preserved Structure |
|---|---|---|---|
| **FTA Chapters (`Chapter 3`, `Chapter 2`)** | `PyMuPDF` + `Docling` / `HTML` cleaner | Article / Sub-article semantic blocks (~400–800 tokens, 0–80 overlap) | `agreement_id`, `chapter`, `article`, footnotes, cross-referenced definitions (`Art. 3.7`, `3.8`, `3.9`) |
| **PSR Tables (`Annex 3A` 33p)** | `pdfplumber` / `Docling` table extraction | **Row-atomic HS Heading/Subheading units** (include repeating table headers + relevant chapter/headnote context in each chunk) | Never separate PSR rule condition (`CTH; or QVC 40%`) from `ex`-scope exceptions, tolerances, or section notes |
| **Tariff Commitment Schedules (`Annex 2A-a` 1,401p, `Annex 2A-b` 26p)** | `pdfplumber` streaming batch parser | Headnotes/General Notes -> RAG (~500 tokens). Tariff lines -> structured JSON/CSV tables (queryable via proposed `/commitments` or PC2 structured schedule table, NOT raw prose chunks) | HS code, base rate, staging code (`EIF`, `B3`, etc.), partner schedule (`IN` vs `GB`) |
| **Regulatory Statutes & Rules (`eCFR`, `legislation.gov.uk`, `BIS/SAMR/OPSS`)** | `XML/HTML` parser + `PyMuPDF` + `Tesseract/PaddleOCR` (scans only) | Section / Clause / Technical Requirement blocks (~350–700 tokens) | Regulation ID, issuing agency, `jurisdiction` (`GB` vs `XI` vs `IN`/`CN`/`US`), `effective_date`, `legal_status`, technical thresholds (voltage, mass, scope) |
| **Customs Notifications & Amendments** | `PyMuPDF` / `OCR` (incl. Chinese `zh`) | Full notification or per-HS amendment item (~300–600 tokens) | Notification number, publication date, effective date, bilingual original text + English translation |
| **Excel Schedules (`.xlsx` / `.ods`)** | `openpyxl` / `pandas` | Sheet-header-injected row groups (`10–20 rows` max for descriptive notes; structured lookup for numeric schedules) | `workbook_name`, `sheet_name`, row range, exact column headers |

### 7.3 PC2 `PostgreSQL + pgvector` Schema (`tradelens_ai` DB)

- **`rag_documents`:** `document_id (PK)`, `source_doc_id`, `country`, `jurisdiction`, `document_title`, `document_type`, `authority`, `agreement_id`, `source_url`, `source_file`, `published_at`, `effective_date`, `repeal_date`, `legal_status` (`IN_FORCE | PENDING | SUPERSEDED | REPEALED`), `verification_status` (`VERIFIED | AVAILABLE | QUARANTINED`), `content_hash (sha256)`, `document_version`, `last_synced_at`.
- **`rag_chunks`:** `chunk_id (PK)`, `document_id (FK)`, `chunk_index`, `chapter`, `article`, `annex`, `section_ref`, `hs_references (TEXT[])`, `page_number`, `token_count`, `content_text`, `content_original_lang`, `metadata_json (JSONB)`, `embedding vector(1024)` (for `bge-m3` with HNSW cosine index), `tsv tsvector` (GIN full-text index).

### 7.4 Hybrid Search, Reranking & Citations

1. **Metadata Pre-Filter:** Always filter by `country`, optional `uk_jurisdiction` (`GB`/`XI`), `agreement_id`, `hs_references` prefix overlap, `legal_status != 'REPEALED'`, `verification_status != 'QUARANTINED'`.
2. **Hybrid Fusion:** Top-30 dense `pgvector` cosine + Top-30 `websearch_to_tsquery` BM25/FTS (or exact regex match on `Article \d+\.\d+` / `HS \d{4}`) merged via Reciprocal Rank Fusion (`k=60`).
3. **Rerank:** Cross-encoder (`bge-reranker-v2-m3`) keeps top-6 chunks above relevance floor (`score >= 0.25`). If no chunk clears threshold, return `NOT_FOUND` rather than forcing weak context into the prompt.
4. **Synchronization:** Compute SHA-256 on every discovered file from PC1; re-parse/re-embed **only** modified or newly added `document_id`s, and tombstone `SUPERSEDED`/`REPEALED` versions cleanly.

---

## 8. Fine-Tuning & Evaluation Dataset Architecture (`Strictly Separate`)

```text
training/
├── datasets/
│   ├── trade_understanding/      # Definitions, duty types, Incoterms/valuation vs BOM cost
│   ├── intent_classification/    # 7 intents across single & multi-part queries
│   ├── tariff_queries/           # Tool-call plans to /api/tariffs/search & /refresh (NO hardcoded rates!)
│   ├── fta_queries/              # Corridor discovery & agreement status handling (CETA vs APTA vs None)
│   ├── rules_of_origin/          # Interpreting Annex 3A & APTA Rule 3(b) prose faithfully
│   ├── bom_analysis/             # Multi-currency, missing cost/origin handling (Figshare + Demo BOMs)
│   ├── regulatory_interpretation/# Product intended-use & GB/XI/IN/CN/US scope checks
│   ├── tool_calling/             # Strict Pydantic JSON calls + parameter validation errors
│   ├── missing_information/      # Refusal to guess missing HS, BOM origin, FOB/EXW, or jurisdiction
│   ├── multi_turn_conversations/ # Clarification -> PC1 call -> grounded explanation
│   └── response_generation/      # Structured markdown & citations matching verified PC1 outcomes
├── preprocessing/                # Deduplicators, schema checkers, leakage splitters
├── finetuning/                   # QLoRA SFT configs & merge/GGUF scripts
├── checkpoints/                  # Versioned LoRA adapters
└── evaluation/                   # DISJOINT held-out test suites (never mixed with datasets/)
```

### 8.1 Evaluation Benchmark Isolation & 4-Way Matrix

Held-out evaluation suites (`training/evaluation/v1/`) must cover **14+** core scenario types grounded in verified PC1 corridors (including `IN->GB` CETA Eligible/Insufficient, `IN->CN` APTA, `CN->US` No FTA + Section 301 notice, Figshare mass-only BOM `INSUFFICIENT_DATA`, `EXTRACTED_REQUIRES_REVIEW` PSR -> `REQUIRES_HUMAN_REVIEW`, GB vs XI distinction, and adversarial prompt injection inside documents).

Four system variants are benchmarked on identical held-out splits:
1. Base LLM (No RAG, No FT)
2. Base LLM + Hybrid RAG
3. Fine-Tuned LLM (No RAG)
4. Fine-Tuned LLM + Hybrid RAG + LangGraph (Full PC2 System)
