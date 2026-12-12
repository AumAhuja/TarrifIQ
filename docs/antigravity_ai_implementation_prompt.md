# ANTIGRAVITY CODING AGENT — MASTER IMPLEMENTATION PROMPT FOR TRADELENS AI (PC2)

> **Usage:** Copy this entire file directly into the Antigravity coding agent workspace on **PC2** to build `tradelens-ai`. This prompt is completely self-contained and reflects the actual verified implementation on **PC1**.

---

## 1. YOUR MISSION & ROLE

Act as a Senior AI Engineer, Backend Architect, RAG Specialist, LLM Fine-Tuning Engineer, and Trade Compliance Systems Builder.

Your assignment is to build **TradeLens AI (`tradelens-ai`)** on **PC2** as an independent, production-grade AI intelligence microservice that integrates with the existing **TradeLens Core Platform on PC1** over HTTP REST APIs.

**Critical Context:**
- **PC1** (already running and stable) handles government data collection, tariff normalization, BOM storage, Knowledge Graph construction, original document archival, and **all deterministic Rules of Origin / RVC / tariff-shift calculations**.
- **PC2** (what you are building from scratch) handles **local LLM inference, Hybrid RAG (`PostgreSQL + pgvector`), LangGraph orchestration, validated PC1 tool calling, domain-specific LLM fine-tuning, four-country regulatory intelligence, and evaluation**.

---

## 2. STRICT ARCHITECTURAL & COMPLIANCE RULES (NON-NEGOTIABLE)

1. **STRICT FOUR-COUNTRY SCOPE:** Support **only** India (`IN`), China (`CN`), United Kingdom (`GB` — **explicitly distinguishing Great Britain `GB` and Northern Ireland `XI` where regulatory/tariff rules diverge**), and United States (`US`), plus their **12 directional corridors**. International datasets (WTO, ITC, WCO, UNCTAD) are strictly supporting sources for these 4 countries.
2. **NEVER DUPLICATE PC1 DATABASES OR COLLECTORS:** Do NOT build scrapers/collectors for UK HMRC, USITC, India ICEGATE, or China Customs on PC2, and do NOT directly read or write PC1's SQLite (`tradelens.db`) or PostgreSQL tables. Communicate with PC1 **only** via HTTP REST endpoints.
3. **NEVER COMPUTE ORIGIN MATH IN THE LLM:** The LLM must **never** calculate Regional Value Content (RVC), judge tariff classification shift (CC/CTH/CTSH), or invent an FTA eligibility status. Always invoke PC1's `POST /api/compliance/analyze`.
4. **PRESERVE STRICT DATA INTEGRITY:**
   - Missing tariff rates (`null`), missing BOM costs/origins, or unverified PSRs are **NEVER** coerced to `0%` or `NOT_ELIGIBLE`.
   - Distinct compliance outcomes MUST be preserved verbatim: `ELIGIBLE`, `NOT_ELIGIBLE`, `NO_APPLICABLE_FTA`, `INSUFFICIENT_DATA`, `REQUIRES_HUMAN_REVIEW`.
   - Never treat `manufacturer_country` (e.g., from component catalogs) as legally established `country_of_origin`.
   - Never treat missing agreement data as zero duty.
5. **SEPARATE RAG FROM STRUCTURED DATA & FINE-TUNING:**
   - **Structured PC1 APIs:** Tariffs, historical rates, FX rates, HS hierarchy, BOMs, component catalog, Knowledge Graph paths, deterministic compliance calculations. **NEVER embed raw tariff or BOM rows into `pgvector`.**
   - **Hybrid RAG (`pgvector`):** Legal treaty chapters, Annex 3A PSR tables, Annex 2A headnotes, customs notifications, regulatory statutes, standards, technical obligations.
   - **Fine-Tuning (`LoRA / QLoRA`):** Teaches domain terminology, intent classification, structured tool calling, missing-info detection, and grounded explanation style. **NEVER fine-tune to memorize tariff rates or legal text.**
6. **NO INVENTED ENDPOINTS OR FABRICATED ASSETS:** Use only the verified PC1 endpoints below. Any missing PC1 endpoints (such as `/api/documents`, `/api/regulatory/requirements`, `/api/agreements/{id}/commitments`) must be gracefully handled via documented fallback manifests/adapters and logged as `PROPOSED` / `NOT IMPLEMENTED`.

---

## 3. VERIFIED PC1 INTEGRATION CONTRACT (`http://<PC1_HOST>:8000`)

PC1 currently exposes these exact verified endpoints (note: PC1 has **no auth middleware currently**; add configurable `X-Service-Token` header support in your PC1 client):

| Domain | Method & Exact Path | Key Inputs & Notes |
|---|---|---|
| System | `GET /api/health` | Check PC1 availability & `graph_backend` |
| System | `GET /api/countries` | Returns 4 countries & 12 corridors |
| Tariffs | `GET /api/tariffs/search` | Query: `importing_country`, `exporting_country`, `hs_code`, `query`, `include_historical`, `limit` (1–200) |
| Tariffs | `POST /api/tariffs/refresh` | Body: `{importing_country, exporting_country?, hs_code, live_fetch: true}` |
| Tariffs | `GET /api/tariffs/history` | Query: `hs_code`, `importing_country`, `limit` -> `{snapshots, changes}` |
| Agreements | `GET /api/agreements` | Query: `importing_country`, `exporting_country` |
| Agreements | `GET /api/agreements/{agreement_id}/rules` | Path: `agreement_id` (e.g. `UK_INDIA_CETA`, `APTA_PSA`); Query: `hs_code` |
| BOMs | `GET /api/bom` | Query: `search?` -> `List[BOMOut]` with nested components |
| BOMs | `GET /api/bom/{bom_id}` | Full BOM detail & `verification_status` |
| BOMs | `GET /api/bom/catalog/components` | Query: `q`, `category`, `limit` -> 791 electronic components (CC BY 4.0) |
| Compliance | `GET /api/compliance/corridors` | Status & FTA matrix for all 12 directional routes |
| Compliance | `POST /api/compliance/analyze` | Body: `{bom_id?, bom?, importing_country, exporting_country, hs_code, product_name?, agreement_id?, rvc_method_override?, assessment_date?}` *(persists DB row + rebuilds KG)* |
| Compliance | `GET /api/compliance/{analysis_id}` | Full assessment + formatted `report` object |
| Graph | `GET /api/graph/product/{product_id}` | Multi-hop subgraph + textual `qualification_paths` (`product:<id>`, `bom:<id>`, `hs:<code >`) |
| Graph | `GET /api/graph/node/{node_id:path}` | Neighborhood subgraph (`depth` 1–4) |
| Sources | `GET /api/sources/status` | Source freshness across 9 registered PC1 sources |
| Currency & HS | `GET /api/currency/rates`, `GET /api/hs/versions`, `GET /api/hs/classifications` | FX rates (INR/GBP/CNY/USD), `HS_2022`/`HS_2028`, 17 core HS nodes |
| Evidence | `GET /api/evidence` | Query: `bom_id?` -> uploaded Origin Certificates |

**PC1 Endpoints NOT YET IMPLEMENTED (Do NOT call blindly):**
- `GET /api/documents` and `GET /api/documents/{doc_id}/content` (not built on PC1 -> ingest from an approved local document export directory / `manifest.json` configured via `PC1_DOCS_EXPORT_DIR`)
- `GET /api/agreements/{agreement_id}/commitments` (not exposed over HTTP -> only 6 sample commitments exist in DB)
- `GET /api/regulatory/requirements` (`0` regulatory docs on PC1)
- Stateless `/api/rvc/preview` (does not exist -> do not spam `POST /api/compliance/analyze`)

---

## 4. ACTUAL PC1 ASSETS & DATA UTILIZATION RULES

When configuring ingestion on PC2 (via an approved PC1 document export bundle), use these exact verified assets:

### 4.1 RAG Corpus (`Index into PC2 PostgreSQL + pgvector`)
- `uk_india_ceta_chapter_3_rules_of_origin.pdf` (26 pages, 399 KB) — UK–India CETA Chapter 3 (Art. 3.7 simple assembly exclusion, Art. 3.8 cumulation, Art. 3.9 12.5% tolerance).
- `uk_india_ceta_annex3a_product_specific_rules_of_origin.pdf` (33 pages, 421 KB) — Annex 3A Product-Specific Rules table & headnotes (note: only 6 headings are `HUMAN_VERIFIED` in PC1 DB; 86 remain `EXTRACTED_REQUIRES_REVIEW` — always preserve & surface `verification_status`).
- `uk_india_ceta_annex2a_schedules_tariff_commitments_for_goods.pdf` (14 pages, 387 KB) — Annex 2A staging categories & general notes.
- `uk_india_ceta_annex2a_a_india.pdf` (1,401 pages, 17.9 MB) & `uk_india_ceta_annex2a_b_uk.pdf` (26 pages, 399 KB) — Extract schedule headnotes/notes to RAG; parse dense tariff-staging rows into structured lookup tables (NOT blind text chunks).
- *(When added in Phase 7)* Verified 4-country regulatory documents from official IN/CN/GB/US agencies.

### 4.2 Quarantine / Strictly Excluded Assets
- **DO NOT INGEST OR TRAIN ON:** `backend/data/raw/wto/itc_capture_1.json` (Google RPC noise) and `backend/data/raw/wto/itc_capture_4.json` (YouTube telemetry noise), or failed `collection.html` (404).
- **REFERENCE / STRUCTURED ONLY (DO NOT EMBED IN PGVECTOR):** `WTO_AllRTAs.xlsx` (663 rows — registry reference only), `itc_capture_{0,2,3}.json` (FTA ID discovery list), `hf_electronic_components.json` / `catalog_components` (791 rows, CC BY 4.0 + third-party Nexar terms), `Disassembly_Detail_June2020.xlsx` (mass-only Figshare DOI `10.6084/m9.figshare.12513695`), `pcb_bom_library` (40 open-source PCB files), `ev_battery_bom.csv` & 6 `ILLUSTRATIVE_DEMO` BOMs.

---

## 5. TECHNOLOGY STACK & HARDWARE GATE

1. **Phase 1 First Step — Inspect PC2 Hardware:** Detect GPU model, VRAM, system RAM, CPU cores, and disk space before finalizing model size.
2. **Core Stack (`tradelens-ai`):**
   - API & Async HTTP: Python 3.11+, FastAPI, Pydantic v2, `httpx`, `uvicorn`
   - Agent Orchestration: `langgraph` (+ `langgraph-checkpoint-postgres`)
   - Local LLM Runtime: `ollama` or `vllm` (verify structured tool-calling template + adapter compatibility)
   - Candidate Models: **8B class** (`Qwen3-8B` / `Llama-3.1-8B-Instruct` with 4-bit QLoRA if VRAM ≤ 16 GB) or **14B class** (`Qwen3-14B` if ≥ 24 GB VRAM)
   - Vector & Hybrid Store: PostgreSQL 16 + `pgvector` (`vector(1024)` HNSW) + `tsvector` GIN full-text search
   - Embeddings & Reranker: `BAAI/bge-m3` (multilingual EN/ZH) + `BAAI/bge-reranker-v2-m3`
   - Extraction: `PyMuPDF`, `pdfplumber`, `Docling`, `openpyxl`, `pandas`, `beautifulsoup4`, Tesseract/PaddleOCR (scanned docs only)
   - Fine-Tuning: `transformers`, `peft`, `trl`, `bitsandbytes`, `datasets`, `accelerate`

---

## 6. REQUIRED PC2 DIRECTORY STRUCTURE

```text
tradelens-ai/
├── app/
│   ├── main.py
│   ├── core/               # config.py, logging.py, security.py
│   ├── api/                # chat.py, health.py, rag.py, regulatory.py, reports.py
│   ├── llm/                # client.py (Ollama/vLLM), prompts.py, schemas.py
│   ├── agents/             # graph.py, state.py, routing.py, nodes/ (13 nodes)
│   ├── rag/                # discovery.py, ingestion.py, extraction.py, chunking.py,
│   │                       # metadata.py, embeddings.py, vector_store.py,
│   │                       # hybrid_search.py, reranking.py, citations.py
│   ├── tools/              # tariff_tools.py, fta_tools.py, bom_tools.py,
│   │                       # compliance_tools.py, graph_tools.py, regulatory_tools.py
│   ├── integrations/       # pc1_client/ (async typed httpx client + retries)
│   ├── regulatory/         # connectors/ (IN/CN/GB/US official APIs/docs) & rules_engine.py
│   ├── database/           # session.py, models.py (rag_documents, rag_chunks, conversations, reg_requirements)
│   └── evaluation/         # metrics.py, runner.py
├── data/                   # raw_export/, processed/, chunks/, quarantined/
├── training/
│   ├── datasets/           # 11 task subfolders (STRICTLY disjoint from evaluation/)
│   ├── preprocessing/      # normalize.py, deduplicate.py, validate.py, split.py
│   ├── finetuning/         # train_qlora.py, merge_export.py, configs/
│   ├── checkpoints/
│   └── evaluation/         # held-out golden benchmarks (4-way ablation)
├── tests/
├── requirements.txt
├── .env.example
└── README.md
```

---

## 7. LANGGRAPH CENTRAL ORCHESTRATOR DESIGN

Build a single `StateGraph` (`app/agents/graph.py`) with these 13 nodes:
1. `intent_classifier`: Classify into `TARIFF_LOOKUP`, `FTA_DISCOVERY`, `ROO_COMPLIANCE`, `BOM_ANALYSIS`, `REGULATORY_CHECK`, `GENERAL_TRADE`, `AMBIGUOUS`.
2. `information_extractor`: Extract HS codes, product specs (voltage, chemistry, intended use), BOM references, dates, agreement IDs.
3. `product_info_handler`: Resolve `bom_id` or `hs_code` via PC1 `/api/bom` & `/api/hs/classifications`.
4. `country_jurisdiction_resolver`: Enforce exact 4-country scope (`IN`, `CN`, `GB`, `US`); for `GB`, prompt/resolve **`GB` (Great Britain) vs `XI` (Northern Ireland)** when regulatory/UKCA/CE or NI customs applies.
5. `missing_info_checker`: Detect missing HS code, missing origin/importer country, missing BOM valuations/origins, or missing product intended-use; route directly to user clarification rather than guessing.
6. `workflow_planner`: Plan sequence of PC1 APIs, RAG searches, and Graph queries.
7. `tool_router`: Validate every tool call with Pydantic schemas against an **explicit endpoint allow-list** (read-only + `/api/compliance/analyze`). Block prompt-injected tool calls or arbitrary mutations.
8. `pc1_api_node`: Execute typed PC1 API requests with timeouts & provenance capture.
9. `rag_retrieval_node`: Run hybrid search (`pgvector` + `tsvector` + metadata filters) + cross-encoder reranking.
10. `graph_retrieval_node`: Fetch `/api/graph/product/{id}` qualification paths when explaining BOM-to-FTA reasoning.
11. `compliance_request_node`: Invoke PC1 `POST /api/compliance/analyze` for deterministic verdicts.
12. `result_validation_node`: Verify every numerical duty, outcome (`NO_APPLICABLE_FTA` vs `INSUFFICIENT_DATA` vs `REQUIRES_HUMAN_REVIEW` vs `ELIGIBLE` vs `NOT_ELIGIBLE`), and legal citation came directly from verified tool/RAG output.
13. `response_generator`: Synthesize clear explanation with source URLs, document filenames, page/article citations, legal effective dates vs. retrieval timestamps, and non-legal-advice disclaimer.

---

## 8. DOCUMENT-SPECIFIC RAG & REGULATORY REQUIREMENTS

- **Chunking:** Never use one generic fixed-size splitter.
  - *FTA Articles:* Split at Article/Sub-article boundaries; keep footnotes.
  - *Annex 3A PSRs:* Atomic rows preserving repeating column headers, HS prefix scope, main rule, AND all alternatives/exceptions together.
  - *Regulations:* Section/Clause level preserving mandatory vs. voluntary scope, technical parameters (e.g., Wh, voltage, chemical limit), effective dates, and repeal status.
- **Metadata Required Per Chunk:** `document_id`, `chunk_id`, `country`, `jurisdiction` (`GB`/`XI`/national), `document_title`, `document_type`, `authority`, `agreement_id`, `chapter`, `article`, `annex`, `hs_references[]`, `source_url`, `source_file`, `page_number`, `publication_date`, `effective_date`, `retrieval_timestamp`, `document_version`, `verification_status`, `legal_status`, `content_hash`.
- **Regulatory Intelligence (Phase 7):** Support `IN` (BIS, DGFT, e-Gazette, FSSAI, CDSCO, CPCB, BEE), `CN` (SAMR, GACC, MOFCOM, National Standards), `GB/XI` (`legislation.gov.uk`, GOV.UK, OPSS, Environment Agency, UK Trade Tariff), `US` (eCFR, Federal Register, CPSC, FDA, EPA, FCC, USDA) + supporting WTO I-TIP/ePing, UNCTAD TRAINS, ITC Market Access Map (4 countries only). Combine RAG evidence with deterministic `RegulatoryRequirement` threshold evaluation; never claim statutory compliance from HS code alone without product intended-use and spec checks.

---

## 9. INCREMENTAL 9-PHASE IMPLEMENTATION PLAN & ACCEPTANCE GATES

1. **Phase 1 — Hardware Audit & Local LLM Setup:** Profile PC2 hardware, set up FastAPI + Postgres 16 + `pgvector`, benchmark base Ollama/vLLM inference & structured tool-calling, expose `GET /ai/v1/health`.
2. **Phase 2 — PC1 API Client & Integration Tests:** Implement `pc1_client` with Pydantic models matching verified PC1 schemas, test real `GET` and `POST /api/compliance/analyze` responses, confirm `null`-rate preservation.
3. **Phase 3 — Document Ingestion & Hybrid RAG Pipeline:** Process real UK–India CETA PDFs (`chapter_3`, `annex3a`, `annex2a` notes), verify quarantined files are skipped, store embeddings + `tsvector` in `pgvector`, verify top-k cross-encoder reranking with exact page/article citations.
4. **Phase 4 — LangGraph Central Orchestrator:** Implement all 13 nodes, missing-information branches, GB/XI resolver, prompt-injection safeguards, and deterministic `POST /api/compliance/analyze` enforcement.
5. **Phase 5 — Curated Training & Disjoint Evaluation Datasets:** Build `training/datasets/*` from verified PC1 data + official CETA texts + expert-reviewed scenarios; isolate `training/evaluation/` cleanly; deduplicate & validate schemas.
6. **Phase 6 — QLoRA Fine-Tuning & 4-Way Benchmark:** Train LoRA/QLoRA adapter, export/deploy compatible weights to inference runtime, benchmark **(1) Base, (2) Base+RAG, (3) FT, (4) FT+RAG+LangGraph**. Do NOT deploy unless FT improves intent/tool-calling/groundedness without raising hallucination or breaking missing-data refusals.
7. **Phase 7 — Four-Country Regulatory Intelligence:** Implement official regulatory connectors (starting with APIs like `eCFR`, `Federal Register`, `legislation.gov.uk`, GOV.UK), Chinese bilingual handling, GB vs. XI distinction, and applicability rules engine.
8. **Phase 8 — Frontend Integration:** Add conversational TradeLens AI Copilot drawer/page & citation/regulatory views into PC1's React 18 UI (`frontend/src/`) calling PC2 `/ai/v1/*`, keeping all existing PC1 pages intact.
9. **Phase 9 — End-to-End Verification & Optimization:** Run automated regression, citation-accuracy, hallucination, security, and latency tests across all 12 directional corridors and 6+ product BOM archetypes.

---

## 10. FINAL VERIFICATION CHECKLIST FOR PC2 AGENT

Before declaring PC2 complete, verify with real execution evidence:
- [ ] Every corridor across `IN`, `CN`, `GB` (`GB`/`XI`), `US` respects exact agreement existence (`UK_INDIA_CETA`, `APTA_PSA`, or `NO_APPLICABLE_FTA`).
- [ ] Zero raw tariff tables or BOM rows embedded in `pgvector`; zero tariff numbers fabricated by LLM.
- [ ] Unreviewed Annex 3A rules and Figshare/PCB mass-only BOMs trigger `REQUIRES_HUMAN_REVIEW` or `INSUFFICIENT_DATA`, never false `ELIGIBLE` or `NOT_ELIGIBLE`.
- [ ] All RAG answers display verifiable document filenames, page numbers, article/annex refs, and verification statuses.
- [ ] 4-way evaluation table reports measured metrics on disjoint held-out data.
