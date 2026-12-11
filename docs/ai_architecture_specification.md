# TradeLens — AI Architecture, LLM Stack & Agent Specification (PC 2)

> **Architectural Boundary:** PC 2 develops an independent AI orchestration & Hybrid RAG microservice (`tradelens-ai` on port `8100`) that delegates all deterministic tariff normalization, official government retrieval, RVC/tariff-shift math, and compliance rulings to PC 1 (`TradeLens Core` on port `8000`).

---

## 1. Recommended Technology Stack & Rationale

| Layer | Recommended Technology | Version / Variant | Why Required (Grounded in TradeLens Constraints) |
|---|---|---|---|
| **Runtime & Web API** | Python + FastAPI + Uvicorn + HTTPX | Python `3.12+` / `3.13`, FastAPI `>=0.115`, HTTPX `>=0.27` | Matches PC 1 stack cleanly; async HTTPX enables non-blocking tool calls to PC 1 (`/api/*`) and Ollama. |
| **Local LLM Runtime** | Ollama | `>=0.5` (`OLLAMA_NUM_CTX=16384`–`32768`) | Zero-egress local inference for confidential commercial BOMs/invoices; OpenAI-compatible & native `/api/chat` tool-calling + JSON schema `format` enforcement. |
| **LLM Model** | **Qwen3** (`qwen3:14b-q4_K_M` recommended; `qwen3:8b-q4_K_M` min; `qwen3:32b-q4_K_M` high-VRAM) | Qwen3 `8B` / `14B` / `32B` | Strong native Hermes-style function/tool calling, structured JSON output, bilingual **English + Chinese (`customs.gov.cn` / `mofcom.gov.cn`)** comprehension, and controllable `/no_think` vs reasoning modes. |
| **Agent Orchestration** | **LangGraph** + `langgraph-checkpoint-postgres` | `langgraph >=0.2.50` | Explicit stateful graph (`StateGraph`) with conditional routing, persistent multi-turn memory in PostgreSQL, retry policies, and native `interrupt()` for Human-in-the-Loop missing-BOM follow-ups. |
| **Vector & Relational Storage** | **PostgreSQL 16 + `pgvector`** | Postgres `16`, `pgvector >=0.3` | Reuses PC 1's existing PostgreSQL engine—no separate Chroma/Qdrant/Milvus server needed. Stores `ai_rag_chunks`, `tsvector` BM25 index, and LangGraph checkpoints. |
| **Knowledge Graph Access** | Neo4j Python Driver (read-only Cypher) + PC 1 `/api/graph/*` | `neo4j >=5.25` | Queries PC 1's existing Neo4j graph (`Product -> BOM -> Component -> Origin -> HS -> FTA -> Rule`) or falls back to PC 1 HTTP endpoints when `graph_fallback.json` is active. |
| **Embeddings & Reranker** | `BAAI/bge-m3` (`1024d`) + `BAAI/bge-reranker-v2-m3` | SentenceTransformers / FlagEmbedding | Multilingual EN+ZH dense+lexical support for CETA English PDFs and Chinese customs notices; cross-encoder reranking boosts legal clause precision. |
| **Document Parsers** | PyMuPDF (`fitz`), `pdfplumber`, `beautifulsoup4`, `pandas`, `openpyxl`, `pytesseract` | Same versions as PC 1 | Handles Annex 3A tables, Chapter 3 prose, HTML bulletins, and scanned Chinese PDFs without introducing incompatible pipelines. |
| **Testing & Eval** | `pytest`, `pytest-asyncio`, `respx` (HTTPX mock), `ragas` | `pytest >=8.3` | Unit tests for tool schemas, mocked PC 1 contract tests, RAG citation precision, and anti-hallucination adversarial tests. |
| **Observability** | `structlog` + OpenTelemetry / LangSmith-compatible local trace table | `structlog >=24.4` | Logs every prompt, tool invocation, retrieved chunk ID, latency, and outcome in PostgreSQL `ai_agent_runs` for customs auditability. |

---

## 2. PC 2 Hardware Requirements

| Tier | CPU | System RAM | GPU & VRAM | Storage | Supported Qwen3 + RAG Config |
|---|---|---|---|---|---|
| **Minimum (Dev / CPU-assisted)** | 8-core x86_64 (AVX2) / Apple Silicon M1+ | 16 GB | 8 GB VRAM (e.g. RTX 3060/4060 8GB) or 16 GB Unified | 40 GB SSD | `qwen3:8b-q4_K_M` (~5.2 GB VRAM + 16K context KV cache) + `bge-m3` on CPU |
| **Recommended (Standard Workstation)** | 12–16 cores (Ryzen 7/9 or Core i7/i9) | 32 GB | **16 GB VRAM** (e.g. RTX 4070 Ti Super / RTX 4080 / A4000) | 80 GB NVMe SSD | `qwen3:14b-q4_K_M` (~9.5 GB VRAM + 32K context) + `bge-m3` & `bge-reranker-v2-m3` on GPU/CPU |
| **High-Performance (Production / Multi-user)** | 16–32 cores | 64 GB | **24–48 GB VRAM** (RTX 4090 / A6000 / L40S) | 150 GB NVMe SSD | `qwen3:32b-q4_K_M` (~20 GB VRAM + 32K context) + full GPU-accelerated reranking |

**Context Window Budget (`num_ctx = 16384` minimum, `32768` recommended)**:
- System instructions + 13 tool JSON schemas: ~2,200 tokens
- Multi-turn conversation + BOM component summary: ~2,500 tokens
- Top-5 reranked legal RAG chunks + Graph paths + PC 1 JSON result: ~5,500 tokens
- Headroom for Qwen3 reasoning + structured cited answer: ~6,000+ tokens.

---

## 3. LangGraph Agent Architecture

```mermaid
flowchart TD
    Start(["User Query / Resume"]) --> Parse["1. parse_intent_and_context\n(Extract route, HS, BOM ref, date)"]
    Parse --> Avail["2. check_data_and_retrieve\n(Call PC 1: discover_fta, lookup_tariff,\nget_psr, get_bom, query_graph)"]
    Avail -->|"Missing/Stale Tariff & allow_live_refresh"| Live["3. trigger_pc1_live_refresh\n(POST /api/tariffs/refresh)"]
    Live --> Rag
    Avail -->|"Data Ready or Blocked"| Rag["4. hybrid_rag_legal_search\n(pgvector + BM25 + bge-reranker\nwith metadata filters)"]
    Rag --> Gate{"5. evidence_sufficiency_gate"}
    Gate -->|"Missing BOM / Origins / Costs"| HITL["6a. ask_user_for_missing_info\n(LangGraph interrupt -> AWAITING_USER_INPUT)"]
    Gate -->|"Sufficient to Evaluate or NO_APPLICABLE_FTA"| Calc["6b. run_deterministic_engine\n(Call PC 1: analyze_compliance / rvc / shift)"]
    Calc --> Synth["7. synthesize_cited_explanation\n(Qwen3 structured JSON + markdown + citations)"]
    HITL --> End(["Return Follow-up Questions"])
    Synth --> End(["Return Audited Compliance Response"])
```

### Guardrails Enforced by Graph Routing
1. **Deterministic Calculation Lock**: Node `6b` is the ONLY path that emits compliance rulings (`ELIGIBLE`, `NOT_ELIGIBLE`, `NO_APPLICABLE_FTA`, `INSUFFICIENT_DATA`, `REQUIRES_HUMAN_REVIEW`) by calling PC 1 `POST /api/compliance/analyze`. The LLM is strictly forbidden from computing RVC percentages or asserting eligibility on its own.
2. **Evidence Sufficiency Gate**: If `check_data_availability` detects `origin_status == "UNKNOWN"`, missing `component_cost`, or missing `hs_code` needed by the retrieved PSR, the agent pauses via LangGraph `interrupt()` (`AWAITING_USER_INPUT`) to ask the user—or passes the incomplete BOM to PC 1 which returns `INSUFFICIENT_DATA` (never `NOT_ELIGIBLE`).
3. **Citation Grounding Check**: Node `7` verifies that every legal article, page number, URL, and tariff figure in `answer_markdown` matches an artifact returned by tools or RAG in `state["tool_artifacts"]`.

---

## 4. Agent Tool Catalog (13 Tools Backed by PC 1)

| # | Tool Name | Input Schema | Output Schema | PC 1 Backend Endpoint / Service | Validation & Error Handling |
|---|---|---|---|---|---|
| 1 | `search_products` | `{query?: str, hs_code?: str}` | `List[{bom_id, product_id, product_name, hs_code, verification_status, components_count}]` | `GET /api/bom?search=...` (`bom.py`) | Empty list returns helpful prompt to upload/create BOM. |
| 2 | `get_bom_details` | `{bom_id: str}` | Full `BOMOut` (`components`, `ex_works_price`, `fob_value`, `currency`, missing-field flags) | `GET /api/bom/{bom_id}` (`bom.py`) | `404` -> report unknown `bom_id`. |
| 3 | `lookup_hs_code` | `{hs_code_or_query: str}` | `{versions: List, classifications: List, normalized: {digits, chapter, heading, subheading}}` | `GET /api/hs/versions` & `GET /api/hs/classifications?q=...` (`evidence.py`) | Rejects <4 or >10 digit HS codes; flags `HS_2022` vs `HS_2028`. |
| 4 | `discover_fta` | `{exporting_country: str, importing_country: str}` | `List[AgreementOut]` (`agreement_id`, `status`, `entry_into_force_date`, `source_url`) | `GET /api/agreements?importing_country=..&exporting_country=..` (`agreements.py`) | Empty list -> `NO_APPLICABLE_FTA` (never invent FTA). |
| 5 | `get_product_specific_rule` | `{agreement_id: str, hs_code: str}` | `List[OriginRuleOut]` (`rule_type`, `rvc_threshold`, `rvc_method`, `tariff_shift_level`, `legal_text`, `page_number`, `verification_status`) | `GET /api/agreements/{agreement_id}/rules?hs_code=..` (`agreements.py`) | `[]` -> flag `RULE_NOT_FOUND` / `REQUIRES_HUMAN_REVIEW`. |
| 6 | `lookup_tariff` | `{importing_country: str, exporting_country?: str, hs_code: str, refresh_if_missing?: bool}` | `{records: List[TariffRecordOut], source_status: str, stale: bool}` | `GET /api/tariffs/search` + optional `POST /api/tariffs/refresh` (`tariffs.py`) | Handles `BLOCKED_OR_RESTRICTED` (China CAPTCHA) & preserves `null` rates. |
| 7 | `search_legal_documents` | `{query: str, agreement_id?: str, hs_prefix?: str, effective_date?: str, top_k?: int}` | `List[{chunk_id, text, doc_id, article_reference, page_number, source_url, score}]` | PC 2 Hybrid RAG (`pgvector` + BM25 + `bge-reranker-v2-m3`) | Filters strictly by `agreement_id` + `effective_date`; never searches tariff numbers via vector only. |
| 8 | `query_knowledge_graph` | `{product_or_bom_id?: str, node_id?: str, depth?: int}` | `{backend, nodes, edges, qualification_paths}` | `GET /api/graph/product/{id}` or `GET /api/graph/node/{id}` (`graph.py`) | Falls back gracefully if Neo4j offline (`embedded_fallback`). |
| 9 | `calculate_rvc` | `{components: List, threshold_pct: float, method: str, ex_works_price?: float, fob_value?: float, currency: str}` | `rvc_calculator.calculate_rvc()` output dict | Pure PC 1 logic (or exposed thin wrapper / `POST /api/compliance/analyze`) | Note: PC 1 currently does not expose standalone `/api/compliance/rvc`; either invoke via `/api/compliance/analyze` or mount a lightweight read-only PC 1 endpoint during final integration. |
| 10 | `evaluate_tariff_shift` | `{final_hs_code: str, components: List, shift_level: str, de_minimis_pct?: float, final_product_value?: float}` | `tariff_shift_checker.check_tariff_shift()` output dict | Same as above (via `POST /api/compliance/analyze` until standalone wrapper added) | Missing HS digits -> `INSUFFICIENT_DATA`. |
| 11 | `analyze_compliance` | `{importing_country, exporting_country, hs_code, bom_id?, bom?, agreement_id?, rvc_method_override?, assessment_date?}` | Full `ComplianceAnalysisOut` | `POST /api/compliance/analyze` (`compliance.py`) | Primary authoritative decision tool. |
| 12 | `check_data_availability` | `{importing_country, exporting_country, hs_code, bom_id?}` | `{tariff_available, tariff_stale, source_statuses, fta_found, psr_verified, bom_missing_fields}` | Composite read across `/api/sources/status`, `/api/tariffs/search`, `/api/bom/{id}`, `/api/agreements` | Identifies exact gaps before running compliance or triggering refresh. |
| 13 | `generate_compliance_report` | `{analysis_id: str}` | `{...ComplianceAnalysisOut, report: {...}}` | `GET /api/compliance/{analysis_id}` (`compliance.py`) | Returns structured legal-citation report with mandatory disclaimer. |

---

## 5. Security & Testing Requirements

### Security
- **API Auth**: Require `X-Service-Token` between PC 1 and PC 2; rotate secrets via `.env` (never commit keys).
- **Prompt Injection Protection**: Treat all scraped HTML/PDF text (`customs.gov.cn`, `icegate.gov.in`, uploaded BOM CSV descriptions, certificate notes) as **untrusted data** wrapped in explicit XML delimiters (`<untrusted_document>...</untrusted_document>`) before passing to Qwen3; enforce strict Pydantic schema validation on all tool inputs.
- **Tool Execution Restrictions**: Agent has **zero** shell, filesystem-write, or SQL-write tools; it may only call read/analyze endpoints + strictly bounded `POST /api/tariffs/refresh` when `allow_live_refresh=True`.
- **Database Credentials**: Grant PC 2 a **read-only** PostgreSQL role (`tradelens_ai_ro`) for TradeLens core tables and read-write access **only** to `ai_*` schema tables (`ai_rag_chunks`, `ai_checkpoints`, `ai_agent_runs`).

### Testing & Evaluation
1. **Tool Contract Tests (`respx`)**: Mock PC 1 `/api/*` responses (including `404`, `500`, `NO_APPLICABLE_FTA`, `BLOCKED_OR_RESTRICTED`, `INSUFFICIENT_DATA`).
2. **RAG Retrieval Evaluation (`ragas` / custom golden set)**: Recall@5 & MRR on `50+` Annex 3A / Chapter 3 / APTA queries; verify strict metadata filtering prevents cross-agreement bleed.
3. **Citation & Anti-Hallucination Tests**: Adversarial queries for non-existent FTAs (`US-CN`, `UK-US`), CAPTCHA-blocked China rates, and incomplete Figshare BOMs—assert zero invented rates, zero invented `0%` duties, and 100% tool-grounded numbers.
4. **LangGraph Workflow Tests**: Test HITL `interrupt()` pause/resume on missing `country_of_origin`, live-refresh escalation when tariff cache is stale, and timeout recovery if Ollama/PC 1 lags.
