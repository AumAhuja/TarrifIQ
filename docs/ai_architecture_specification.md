# TradeLens — AI Intelligence Layer Architecture Specification (PC2)

> **Document Status:** Grounded Reassessment (Created from live PC1 codebase, SQLite DB, and file inventory audit)  
> **Scope Boundary:** This document specifies the **PC2 AI Intelligence Platform** (`tradelens-ai`). **No AI, RAG, LangGraph, or fine-tuning modules are implemented on PC1.** PC1 remains the authoritative system of record for structured trade data, government acquisition, and deterministic origin math.

---

## 1. Implementation Status Legend

All capabilities across the TradeLens documentation set use these canonical status labels:

| Status Label | Definition |
|---|---|
| `IMPLEMENTED AND VERIFIED` | Exists in PC1 codebase and confirmed via DB/file/runtime inspection |
| `IMPLEMENTED BUT NOT FULLY VERIFIED` | Code exists on PC1, but coverage is partial, unreviewed, or lacks full verification |
| `PARTIALLY IMPLEMENTED` | Core scaffolding exists on PC1, but critical coverage or sub-features are missing |
| `PROPOSED` | Specified for PC2 implementation or future PC1 integration API; not yet built |
| `NOT IMPLEMENTED` | Currently absent from both PC1 and PC2 |
| `UNVERIFIED` | Claim or external source whose behavior/completeness has not been verified |

---

## 2. TradeLens Project Overview & Country Scope

TradeLens is an AI-powered cross-border trade intelligence, tariff analysis, Free Trade Agreement (FTA) discovery, Rules of Origin (RoO) evaluation, Bill of Materials (BOM) analysis, and regulatory compliance platform.

### 2.1 Strict Four-Country Scope

The initial implementation MUST support **exactly four countries** and all **12 directional trade corridors** between them:

| Country | ISO-2 | ISO-3 | Primary Authority & Jurisdictional Note | Status (`PC1`) |
|---|---|---|---|---|
| **India** | `IN` | `IND` | CBIC / ICEGATE / DGFT | `PARTIALLY IMPLEMENTED` (ICEGATE live collector works; DGFT/CBIC source failed/empty) |
| **China** | `CN` | `CHN` | GACC / MOF / MOFCOM | `PARTIALLY IMPLEMENTED` (Portal CAPTCHA-gated `BLOCKED_OR_RESTRICTED`; 0 CN tariffs currently seeded) |
| **United Kingdom** | `GB` | `GBR` | HMRC Trade Tariff (`uk/api`) — **must distinguish Great Britain (`GB`) vs. Northern Ireland (`XI`)** | `IMPLEMENTED BUT NOT FULLY VERIFIED` (HMRC `/api/v2` GB implemented; `/xi/api` Northern Ireland distinction `NOT IMPLEMENTED`) |
| **United States** | `US` | `USA` | USITC HTS (`reststop`) + USTR/CBP/Federal agencies | `IMPLEMENTED BUT NOT FULLY VERIFIED` (USITC import HTS API works; automated Ch. 99/Sec. 301 & export controls `NOT IMPLEMENTED`) |

International datasets (WTO RTA, ITC Rules of Origin Facilitator, WCO HS Nomenclature, UNCTAD TRAINS, WTO I-TIP/ePing) may be used **strictly as supporting sources for these four countries**, never to silently expand platform scope to third countries.

---

## 3. Reassessed PC1 ↔ PC2 Architecture

### 3.1 Architectural Separation Rationale

PC1 (`c:\Users\ahuja\Downloads\TarrifIQ`) already runs a working FastAPI + SQLAlchemy + SQLite/PostgreSQL + Knowledge Graph + React 18 platform. Developing the AI intelligence layer as an **independent FastAPI microservice (`tradelens-ai`) on PC2** provides:
1. **Zero risk to deterministic trade compliance:** PC1 tariff normalization, historical snapshots, and RoO arithmetic stay untouched and stable.
2. **Independent GPU/RAM lifecycle:** PC2 hosts local LLM inference, embedding models, cross-encoder rerankers, QLoRA fine-tuning, and PostgreSQL + `pgvector` without burdening PC1.
3. **Controlled API boundary:** PC2 communicates with PC1 strictly over authenticated HTTP REST APIs (and an approved document export/sync mechanism until PC1 exposes `/api/documents`), with **no direct read/write access to PC1's database (`tradelens.db` or PostgreSQL)**.

### 3.2 High-Level System Architecture

```mermaid
flowchart TB
    subgraph UserLayer["Presentation Layer (PC1 Frontend - React 18 / Vite / Tailwind)"]
        UI["Existing TradeLens Dashboard & New AI Copilot Panel"]
    end

    subgraph PC1["PC1 — Authoritative Trade Data & Deterministic Core (FastAPI :8000)"]
        API1["FastAPI REST API (/api/tariffs, /bom, /compliance, /agreements, /graph, /sources, /evidence, /hs, /currency)"]
        COLL["Collectors: UK HMRC API, USITC API, ICEGATE Playwright, China CAPTCHA-Aware + Doc Import"]
        COMP["Deterministic Compliance Engine (origin_rule_engine, rvc_calculator, tariff_shift_checker)"]
        DB1[("SQLite tradelens.db / PostgreSQL 16 (24 tables)")]
        KG1[("Neo4j / graph_fallback.json (335 nodes, 460 edges)")]
        DOCS1[("Original Documents (backend/data/agreements, raw)")]
    end

    subgraph PC2["PC2 — AI Intelligence Platform (tradelens-ai FastAPI :8100)"]
        API2["AI Service API (/ai/v1/chat, /analyze, /rag/sync, /regulatory/check, /health)"]
        LG["LangGraph Central Orchestrator (13 Nodes, Conditional Routing, HITL)"]
        TOOLS["Validated Tool Layer (Strict Schema Validation + Allowed Endpoints Only)"]
        subgraph Retrieval["Hybrid Retrieval & Provenance"]
            RAG["Hybrid Search (pgvector Dense + PostgreSQL tsvector BM25 + Metadata Filters)"]
            RERANK["Cross-Encoder Reranker + Citation Builder"]
            DB2[("PC2 PostgreSQL 16 + pgvector (rag_documents, rag_chunks, reg_metadata, eval_runs, conversations)")]
        end
        subgraph LLMStack["Local Inference & Fine-Tuning"]
            INF["Local LLM Inference Server (Ollama / vLLM)"]
            FT["Offline Training Pipeline (Transformers + PEFT + TRL + QLoRA + Eval Suite)"]
        end
    end

    UI -->|"Structured pages"| API1
    UI -->|"Conversational AI & Copilot"| API2
    LG --> TOOLS
    TOOLS -->|"HTTP REST (Read/Analyze only)"| API1
    TOOLS -->|"Hybrid Evidence Lookup"| RAG
    RAG --> RERANK --> LG
    LG <-->|"Structured Tool Calls & Grounded Explanations"| INF
    DOCS1 -->|"Approved Export / Proposed /api/documents"| RAG
    API1 --> COMP
    API1 --> DB1
    API1 --> KG1
    COLL --> DB1
    DB2 <--> RAG
    FT -.->|"Evaluated & Gated Model Weights"| INF
```

### 3.3 Strict Responsibility Split

| Capability | PC1 Status | PC2 Role (`PROPOSED`) | Rule |
|---|---|---|---|
| Government Tariff & Portal Collectors | `IMPLEMENTED BUT NOT FULLY VERIFIED` | **No** (triggers/reads via PC1 APIs only) | Never duplicate collectors on PC2 |
| Structured Tariff, BOM, FX, HS DBs | `IMPLEMENTED AND VERIFIED` | **No authoritative copy** | Query PC1 HTTP APIs live at runtime |
| Deterministic RoO / RVC / Tariff-Shift Engine | `IMPLEMENTED AND VERIFIED` | **No duplicate math** (calls `POST /api/compliance/analyze`) | LLM must never compute/override origin pass/fail |
| Knowledge Graph (`Neo4j` + fallback) | `IMPLEMENTED AND VERIFIED` | **Graph query consumer** (`GET /api/graph/*`) | Do not copy full KG into `pgvector` |
| Official Document Storage | `PARTIALLY IMPLEMENTED` | Stores approved copies/manifests + parsed chunks | Source files stay authoritative on PC1 |
| Document Parsing, Chunking, Embeddings, `pgvector` | `NOT IMPLEMENTED` | **Yes** | PC2 owns ingestion, tables, metadata, sync |
| Hybrid Retrieval & Cross-Encoder Reranking | `NOT IMPLEMENTED` | **Yes** | Combines semantic, lexical, HS/country/article filters |
| LangGraph Workflow & Tool Validation | `NOT IMPLEMENTED` | **Yes** | Enforces missing-info & citation checks |
| Local LLM Inference & Domain Fine-Tuning | `NOT IMPLEMENTED` (only unused `OPENAI_API_KEY` config in PC1) | **Yes** | Fine-tune behavior/tool-use, never memorize changing tariffs |
| 4-Country Regulatory Intelligence & Engine | `NOT IMPLEMENTED` | **Yes** (or shared regulatory microservice contract) | Evaluates intended use/specs, flags uncertainty |

---

## 4. Recommended PC2 Technology Stack

All selections below are `PROPOSED` starting defaults for PC2, subject to confirmation of PC2's exact GPU/VRAM hardware before model weights and quantization targets are locked.

| Layer | Candidate Technology | Rationale | Verification / Tradeoff Note |
|---|---|---|---|
| **Web API** | Python 3.11+ + FastAPI + Pydantic v2 + `httpx` | Matches PC1 stack; async HTTP calls to PC1 & Ollama; typed schemas | `PROPOSED` |
| **Orchestration** | LangGraph (`langgraph`) + PostgreSQL Checkpointer | Explicit state machine, deterministic tool validation, conditional routing, human-in-the-loop pause/resume | `PROPOSED` — avoid multi-agent swarms in initial release |
| **Local Inference** | Ollama (dev/single-GPU) or vLLM (high-throughput/LoRA serving) | Native OpenAI-compatible tool-calling APIs and clean local deployment | Must verify Qwen3/Llama tool-call template + adapter format compatibility |
| **Embeddings** | `BAAI/bge-m3` or `BAAI/bge-large-en-v1.5` (multilingual check for CN) | `bge-m3` supports dense + sparse + multilingual (English + Chinese legal/customs texts) in one model | Evaluate latency & VRAM footprint during Phase 1 hardware audit |
| **Reranker** | `BAAI/bge-reranker-v2-m3` (cross-encoder) | High precision reranking across English & Chinese customs/regulatory chunks | Applied to top-25/30 hybrid candidates -> top-5/8 evidence chunks |
| **Vector & Metadata Store** | PostgreSQL 16 + `pgvector` + native `tsvector` GIN | Single ACID engine supporting vector similarity, BM25/FTS, exact HS/article filters, and LangGraph checkpoints | Separate AI database (`tradelens_ai`) on PC2; never touches PC1 DB |
| **Document Extraction** | `PyMuPDF` (`fitz`) + `pdfplumber` + `Docling` + `openpyxl`/`pandas` + `BeautifulSoup4` + Tesseract/PaddleOCR | Complex FTA/Annex 2A multi-page PDFs (up to 1,401 pages) need layout-aware table extraction (`pdfplumber`/`Docling`) plus OCR fallback | Mandatory table preservation for Annex 3A PSRs & Annex 2A schedules |
| **Fine-Tuning** | Hugging Face `transformers`, `peft`, `trl`, `bitsandbytes`, `datasets` | Industry-standard SFT + QLoRA pipeline with reproducible configs and adapter versioning | Requires GGUF merge/export check if deploying to Ollama |

---

## 5. LLM Architecture & Fine-Tuning Strategy

### 5.1 Model Selection & Hardware Assessment Gate

> **Strict Rule:** Do not lock model parameter size or quantization until PC2 hardware (GPU model, VRAM, system RAM, NVMe free space) is profiled in Phase 1.

| Model Class | Candidate Families | Indicative Inference VRAM (4-bit) | Indicative QLoRA Train VRAM | Suitability & Role |
|---|---|---|---|---|
| **8B–9B Class** *(Initial Candidate)* | `Qwen3-8B` / `Qwen2.5-7B-Instruct` / `Llama-3.1-8B-Instruct` | ~6–8 GB | ~12–16 GB (4-bit QLoRA, seq len 4k) | Fast tool calling, structured JSON, intent routing, consumer GPU friendly |
| **14B Class** *(Recommended Upgrade)* | `Qwen3-14B` / `Qwen2.5-14B-Instruct` | ~10–12 GB | ~20–24 GB | Stronger multi-condition RoO/regulatory legal reasoning and Chinese-English comprehension |
| **32B+ Class** | `Qwen3-32B` / `Qwen2.5-32B-Instruct` | ~20–24 GB | 40+ GB (multi-GPU/A6000+) | Best zero-shot legal nuance; overkill if PC2 has ≤16 GB VRAM |

**Selection Criteria:** Apache-2.0 or permissive commercial license, verified native function/tool-calling accuracy, >= 32k context window for multi-chunk legal citations, and bilingual English/Chinese support for CN customs notices.

### 5.2 Fine-Tuning Objectives & Strict Boundary

Fine-tuning builds a specialized trade-intelligence assistant **only** for behavioral skills:
1. **Trade Domain Semantics:** HS structure, BCD/AIDC/SWS/IGST vs. UK Measure `103`/`142` vs. US HTS General/Special/Ch.99, CTH/CTSH/CC, Build-Down/Build-Up/MaxNOM, cumulation, de minimis.
2. **Intent Classification:** Separating Tariff Lookup, FTA Discovery, Preferential Tariff, Rules of Origin, BOM Analysis, Compliance Evaluation, Regulatory/Certification/Labelling, and General Trade Explanation.
3. **Structured Tool Calling:** Generating valid typed arguments (`importing_country`, `exporting_country`, `hs_code`, `bom_id`, etc.), avoiding spurious calls, and **refusing to invent missing inputs**.
4. **Grounded Regulatory & Compliance Explanation:** Explaining PC1 deterministic results accurately, surfacing `missing_information`, citing exact articles/pages, and respecting `NO_APPLICABLE_FTA` vs. `INSUFFICIENT_DATA` vs. `NOT_ELIGIBLE` vs. `REQUIRES_HUMAN_REVIEW`.

**Hard Rule — Fine-Tuning Never Replaces RAG or PC1 APIs:**
- **NEVER** fine-tune on raw tariff rate tables or memorize changing duty numbers/effective dates.
- **NEVER** let the fine-tuned LLM decide origin eligibility arithmetically.
- **ALWAYS** keep evaluation datasets 100% disjoint from `training/datasets/`.

### 5.3 End-to-End Fine-Tuning Pipeline

```text
1. Audited PC1 Data + Verified Legal Provisions + Curated Human Scenarios
2. Task-Specific Generators (Tool-Calling, Missing-Info, Explanation, Regulatory)
3. Cleaning, Schema Validation & Deduplication (hash + near-dup filter)
4. Stratified Split: Train / Val / Held-Out Eval (zero leakage by HS/rule/BOM)
5. Supervised Fine-Tuning (SFT with LoRA / QLoRA via TRL SFTTrainer)
6. Checkpoint Selection on Val Loss + Tool-Call Schema Accuracy
7. Adapter Merge (FP16/BF16) -> Convert/Quantize (GGUF Q4_K_M / Q8_0 for Ollama or direct vLLM LoRA)
8. 4-Way Benchmark Gate (Base vs Base+RAG vs FT vs FT+RAG+LangGraph)
9. Promoted to Inference Registry ONLY if measurable gains + zero regression on refusal/missing-data safety
```

---

## 6. RAG & Hybrid Retrieval Architecture

PC2 implements a strict **two-tier information boundary**:
- **Structured Trade Data -> PC1 REST APIs & Knowledge Graph** (Tariffs, HS codes, BOMs, Suppliers, FX rates, deterministic RoO calculations).
- **Legal, Treaty, Schedule Text & Regulatory Prose -> PC2 RAG (`PostgreSQL + pgvector`)**.

### 6.1 Ingestion & Legal-Structure Preservation Pipeline

```text
PC1 Document Discovery (Proposed GET /api/documents or Approved Export Manifest)
   -> Metadata Validation & Quarantine Check (reject/isolate unverified noise)
   -> Approved Content Retrieval & SHA-256 Change Detection (skip unchanged files)
   -> Format Router (PDF | DOCX | XLSX | CSV | HTML | TXT)
   -> Structure-Aware Extraction:
        * PDF: PyMuPDF / pdfplumber / Docling (tables intact, page_number preserved) + OCR fallback
        * XLSX: openpyxl/pandas (sheet_name, row range, headers preserved)
        * HTML: BeautifulSoup4 (GOV.UK chapters/articles cleaned)
   -> Document-Type-Specific Chunking (NEVER split PSR conditions from exceptions)
   -> Rich Metadata Enrichment (country, jurisdiction GB/XI, agreement_id, hs_references, legal_status, verification_status)
   -> Dual Indexing: pgvector Dense Embedding + PostgreSQL tsvector Lexical Index
```

### 6.2 Hybrid Retrieval & Reranking Flow

1. **Pre-Filter (Hard Metadata Gate):** Filter chunks by `country`/`jurisdiction` (`IN`, `CN`, `GB`, `XI`, `US`), `agreement_id`, `hs_references`, `document_type`, and exclude `REPEALED` or `QUARANTINED` records unless historical query.
2. **Parallel Candidate Generation:**
   - Dense vector similarity (`pgvector` HNSW cosine top-30).
   - Sparse/lexical `tsvector` + exact identifier lookup (`Article 3.7`, `HS 8507`, `Annex 3A`, notification number).
3. **Reciprocal Rank Fusion (RRF):** Merge candidates cleanly.
4. **Cross-Encoder Reranking:** Rescore top-25 candidates down to top-5–8 high-signal evidence chunks.
5. **Citation Assembly:** Attach mandatory provenance (`document_title`, `source_file`, `page_number`, `article`/`annex`, `effective_date`, `verification_status`, `content_hash`).

---

## 7. LangGraph Orchestration Architecture

PC2 uses a **single central LangGraph state machine** (`StateGraph`) rather than brittle multi-agent chatter.

### 7.1 Canonical Agent State (`TradeLensState`)

- `session_id`, `user_query`, `messages` (conversation history)
- `intent` (`TARIFF_LOOKUP | FTA_DISCOVERY | ROO_COMPLIANCE | BOM_ANALYSIS | REGULATORY_CHECK | GENERAL_TRADE | AMBIGUOUS`)
- `extracted_entities`: `importing_country`, `exporting_country`, `uk_jurisdiction` (`GB | XI | UNSPECIFIED`), `hs_code`, `product_name`, `product_specs` (voltage, capacity, materials, intended_use), `bom_id`, `agreement_id`, `assessment_date`
- `missing_fields`: list of required inputs absent from query & session context
- `tool_calls_log`: structured audit trace of every PC1 API, RAG, and Graph call
- `pc1_tariff_data`, `pc1_fta_data`, `pc1_bom_data`, `pc1_compliance_result`, `graph_context`
- `rag_evidence`: reranked chunks with page/article citations
- `regulatory_findings`: applicable rules + uncertainty/HITL flags
- `validation_errors`, `requires_human_review`
- `final_response`, `citations`

### 7.2 Thirteen Workflow Nodes

```mermaid
flowchart TD
    START([User Query]) --> N1[1. Intent Classifier]
    N1 --> N2[2. Information Extractor]
    N2 --> N3[3. Product Info Handler]
    N3 --> N4[4. Country & Jurisdiction Resolver - IN/CN/GB/XI/US]
    N4 --> N5[5. Missing-Info Checker]
    N5 -->|Critical fields absent| ASK[Ask User Clarification / Missing Info]
    N5 -->|Sufficient inputs| N6[6. Workflow Planner]
    N6 --> N7[7. Tool Router & Argument Validator]
    N7 -->|Structured data| N8[8. PC1 API Retrieval Node]
    N7 -->|Legal/Reg text| N9[9. Hybrid RAG Retrieval Node]
    N7 -->|Multi-hop trace| N10[10. Knowledge Graph Retrieval Node]
    N8 --> N11[11. Deterministic Compliance Request Node -> PC1]
    N9 --> N12[12. Result Validation & Grounding Node]
    N10 --> N12
    N11 --> N12
    N12 -->|Fail grounding / tool retry| N7
    N12 -->|Pass| N13[13. Grounded Response & Citation Generator]
    ASK --> END([Response])
    N13 --> END
```

### 7.3 Core Safeguards in Graph Routing

- **Deterministic Enforcement:** If the user asks *"Does my product qualify for 0% duty under UK–India CETA?"*, Node 11 **must** call PC1 `POST /api/compliance/analyze`. The LLM is strictly blocked from computing RVC or tariff shifts inside prose.
- **Distinct Outcome Semantics:** Node 12 & 13 preserve PC1's exact statuses (`ELIGIBLE`, `NOT_ELIGIBLE`, `NO_APPLICABLE_FTA`, `INSUFFICIENT_DATA`, `REQUIRES_HUMAN_REVIEW`) and never translate missing evidence or missing FTA into `NOT_ELIGIBLE` or `0%`.
- **Prompt Injection Defense:** Retrieved HTML/PDF chunks are wrapped as untrusted data blocks with stripped instruction directives; Tool Router enforces an explicit allow-list of read/analyze PC1 endpoints and validates every Pydantic parameter before HTTP dispatch.

---

## 8. Four-Country Regulatory Intelligence (`PROPOSED` / `NOT IMPLEMENTED` on PC1)

Beyond customs tariffs and FTAs, PC2 introduces non-tariff **Regulatory Intelligence** strictly scoped to `IN`, `CN`, `GB` (with `GB` vs `XI` Northern Ireland Windsor Framework/UKCA/CE distinction), and `US`.

### 8.1 Authoritative Regulatory Sources per Country

| Country | Target Authorities (Investigate Real Access First) | Expected Acquisition Strategy | PC1 Current Status |
|---|---|---|---|
| **India (`IN`)** | BIS (CRS/ISI), DGFT (ITC-HS Import/Export Policy), e-Gazette, FSSAI, CDSCO, CPCB (E-Waste/Battery Waste), BEE | Mix of HTML/PDF gazettes & DGFT policy PDFs; **no unified open REST API assumed** | `NOT IMPLEMENTED` (`india_dgft_cbic_docs` source currently `FAILED` with `0` records) |
| **China (`CN`)** | SAMR (CCC certification), GACC (CIQ/quarantine), MOFCOM (export/import licensing), National Standards Public Service Platform | Chinese HTML/PDF bulletins + GB standard catalogs; OCR/translation preserving original Chinese text | `NOT IMPLEMENTED` |
| **United Kingdom (`GB` / `XI`)** | `legislation.gov.uk` (Atom/XML/HTML API), GOV.UK Content API, OPSS (UKCA/product safety), Environment Agency, UK Trade Tariff (`/uk/api` vs `/xi/api`) | Official `legislation.gov.uk` & GOV.UK APIs + HMRC Commodity Measures | `PARTIALLY IMPLEMENTED` (HMRC import/export measures exist; statutory/OPSS/NI `/xi/api` `NOT IMPLEMENTED`) |
| **United States (`US`)** | eCFR (`ecfr.gov/api/versioner/v1`), Federal Register (`federalregister.gov/api/v1`), CPSC, FDA, EPA, FCC, USDA | Official REST JSON/XML APIs (eCFR & Federal Register) + agency PDF/HTML rules | `NOT IMPLEMENTED` |
| **Supporting Global (`IN/CN/GB/US` filter only)** | WTO I-TIP, WTO ePing (SPS/TBT), UNCTAD TRAINS, ITC Market Access Map | Bulk download / web lookup filtered strictly to the 4 target countries | `NOT IMPLEMENTED` (only WTO RTA & partial ITC RoO metadata exist) |

### 8.2 Hybrid Regulatory Decision Model

1. **Product-Specific Applicability (Not HS-Only):** Regulatory rules depend on intended use (e.g., EV traction vs. consumer laptop battery), chemistry (LFP vs. NMC), voltage/Wh capacity, RF transmission (FCC/WPC/UKCA), food-contact (FSSAI/FDA), and consumer vs. industrial classification.
2. **RAG + Deterministic Applicability Rules:** Where deterministic criteria exist (e.g., threshold capacity or mandatory HS-linked QCOs), evaluate structured `RegulatoryRequirement` records; otherwise, present candidate regulations via RAG with explicit `REQUIRES_HUMAN_REVIEW` / legal-uncertainty notices.

---

## 9. Deployment & Security Model

- **Network Topology:** PC2 exposes `POST /ai/v1/chat`, `POST /ai/v1/chat/stream`, `GET /ai/v1/conversations/{id}`, `POST /ai/v1/rag/sync`, `GET /ai/v1/health`.
- **Inter-Service Auth (`PROPOSED`):** PC1 currently has **no authentication** on any `/api/*` endpoint (`CORS` allows `localhost:5173`/`3000`). Before network deployment across separate hosts, PC1 and PC2 must add an `X-Service-Token` (HMAC/API key or internal mTLS/JWT) dependency and keep PC2 write access to PC1 limited to read-only GETs + `POST /api/compliance/analyze` (explicitly audited).
- **Data Privacy & Secrets:** Local LLM inference guarantees BOM costs, supplier names, and commercial invoices do not leave local hardware. Credentials live exclusively in `.env` (excluded from Git).
