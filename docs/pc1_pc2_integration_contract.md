# TradeLens — PC 1 ↔ PC 2 Integration Contract & Service Inventory

> **Status:** Planning / Architecture Contract (PC 1 codebase untouched).
> **Authoritative Source of Truth:** PC 1 TradeLens Core Backend (`FastAPI`, `SQLAlchemy`, deterministic Compliance Engine, Official Source Collectors, Knowledge Graph).

---

## 1. Existing PC 1 Backend Service & API Inventory

All paths below are verified against the existing PC 1 repository (`backend/app/`).

### 1.1 Deterministic Compliance & Calculation Services (Never Duplicate on PC 2)

| Service / Function | File Path | Input Parameters | Output Structure | Dependencies | Error Handling | Independent Call? | HTTP Endpoint |
|---|---|---|---|---|---|---|---|
| `run_compliance_analysis()` | `backend/app/compliance/eligibility_service.py` | `db: Session`, `importing_country: str`, `exporting_country: str`, `hs_code: str`, `bom_id: Optional[str]`, `bom_payload: Optional[Dict]`, `product_name: Optional[str]`, `agreement_id: Optional[str]`, `rvc_method_override: Optional[str]`, `assessment_date: Optional[str]` | `{"analysis_id": str, "outcome": str}` (persists `ComplianceAnalysis` + `AssessmentEvidence` in DB) | `repositories`, `origin_rule_engine`, `currency_service`, `tariff_service` (for GB/US live MFN recovery) | Raises `ValueError` on invalid countries/HS/missing BOM ID; never returns `ELIGIBLE` when inputs missing | Yes (with DB session) | `POST /api/compliance/analyze` |
| `evaluate_origin_rule()` | `backend/app/compliance/origin_rule_engine.py` | `rule: Dict`, `bom: Dict`, `de_minimis_pct: Optional[float]`, `rvc_method_override: Optional[str]` | `{"outcome", "rvc_result", "tariff_shift_result", "process_check_result", "missing_information", "explanation"}` | `rvc_calculator`, `tariff_shift_checker` | Pure function; emits `REQUIRES_HUMAN_REVIEW` if rule unparsed/unverified; `INSUFFICIENT_DATA` if missing fields | Yes (pure Python) | Indirect via `/api/compliance/analyze` |
| `calculate_rvc()` | `backend/app/compliance/rvc_calculator.py` | `components: List[Dict]`, `threshold_pct: Optional[float]`, `method: Optional[str]` (`BUILD_DOWN`/`BUILD_UP`/`NET_COST`/`MAX_NOM`/`EX_WORKS`), `fob_value`, `ex_works_price`, `final_product_value`, `customs_value`, `product_currency` | `{"applicable", "status", "method", "threshold_pct", "calculated_pct", "vom", "vnm", "denominator", "formula", "missing_information", "explanation"}` | None | Pure function; returns `INSUFFICIENT_DATA` on missing costs, unknown origins, mixed currencies, or missing denominator | Yes (pure Python) | Indirect via `/api/compliance/analyze` |
| `check_tariff_shift()` | `backend/app/compliance/tariff_shift_checker.py` | `final_hs_code: str`, `components: List[Dict]`, `shift_level: Optional[str]` (`CC`/`CTH`/`CTSH`), `de_minimis_pct: Optional[float]`, `final_product_value: Optional[float]` | `{"applicable", "status", "level", "de_minimis_applied", "failing_components", "component_checks", "missing_information", "explanation"}` | `hs_normalizer` | Pure function; returns `INSUFFICIENT_DATA` when non-originating component lacks HS digits or origin | Yes (pure Python) | Indirect via `/api/compliance/analyze` |
| `format_compliance_report()` | `backend/app/services/report_service.py` | `analysis: ComplianceAnalysis` | Structured dict (`report_title`, `trade_route`, `outcome`, `tariff_comparison`, `rvc_result`, `tariff_shift_result`, `citations`, `explanation`, `legal_disclaimer`) | None | Pure serializer | Yes | `GET /api/compliance/{analysis_id}` |

### 1.2 Repository, Collector, Currency & Knowledge Graph Services

| Service / Function | File Path | Inputs | Outputs | HTTP Endpoint |
|---|---|---|---|---|
| `find_applicable_agreements()` | `backend/app/database/repositories.py` | `db`, `country_a: str`, `country_b: str` | `List[Agreement]` | `GET /api/agreements?importing_country=..&exporting_country=..` |
| `find_origin_rules_for_hs()` | `backend/app/database/repositories.py` | `db`, `agreement_id: str`, `hs_code: str` | `List[OriginRule]` (sorted by prefix specificity + `HUMAN_VERIFIED`) | `GET /api/agreements/{agreement_id}/rules?hs_code=..` |
| `search_tariffs()` / `get_tariff_history()` | `backend/app/database/repositories.py` | `importing_country`, `exporting_country`, `hs_code`, `query`, `include_historical` | `List[TariffRecord]` / `(snapshots, changes)` | `GET /api/tariffs/search`, `GET /api/tariffs/history` |
| `refresh_tariff_for_route()` | `backend/app/services/tariff_service.py` | `db`, `importing_country`, `hs_code`, `exporting_country`, `live_fetch: bool` | `{"source_id", "success", "status", "records_saved", "changes_detected", "records"}` | `POST /api/tariffs/refresh` |
| `refresh_single_source()` | `backend/app/services/update_service.py` | `db`, `source_id`, `hs_code` | Source refresh status dict | `POST /api/sources/{source_id}/refresh` |
| `convert_amount()` / `list_current_rates()` | `backend/app/services/currency_service.py` | `db`, `amount`, `from_currency`, `to_currency` | `Optional[float]` / `List[CurrencyRate]` | `GET /api/currency/rates`, `POST /api/currency/refresh` |
| `query_product_graph()` / `get_subgraph_for_node()` | `backend/app/knowledge_graph/graph_queries.py`, `neo4j_client.py` | `product_or_bom_id: str` / `node_id: str`, `depth: int` | `{"backend", "nodes", "edges", "qualification_paths"}` | `GET /api/graph/product/{product_id}`, `GET /api/graph/node/{node_id}`, `GET /api/graph` |

### 1.3 Complete Existing PC 1 HTTP Endpoint Reference

- **System**: `GET /api/health`, `GET /api/countries`, `GET /api/dashboard/summary`
- **Tariffs**: `GET /api/tariffs/search`, `POST /api/tariffs/refresh`, `GET /api/tariffs/history`
- **Agreements & Rules**: `GET /api/agreements`, `GET /api/agreements/{agreement_id}/rules`
- **BOM & Catalog**: `GET /api/bom`, `GET /api/bom/{bom_id}`, `POST /api/bom`, `PUT /api/bom/{bom_id}`, `DELETE /api/bom/{bom_id}`, `POST /api/bom/upload`, `GET /api/bom/catalog/components`
- **Compliance & Corridors**: `GET /api/compliance/corridors`, `GET /api/compliance`, `POST /api/compliance/analyze`, `GET /api/compliance/{analysis_id}`
- **Knowledge Graph**: `GET /api/graph`, `GET /api/graph/product/{product_id}`, `GET /api/graph/node/{node_id}`, `POST /api/graph/rebuild`
- **Data Sources**: `GET /api/sources`, `GET /api/sources/status`, `POST /api/sources/{source_id}/refresh`, `POST /api/sources/import-document`
- **Currency, Evidence & HS**: `GET /api/currency/rates`, `POST /api/currency/refresh`, `GET /api/evidence`, `POST /api/evidence`, `POST /api/evidence/upload`, `DELETE /api/evidence/{cert_id}`, `GET /api/hs/versions`, `GET /api/hs/classifications`

> **Auth Status on PC 1**: Currently **no authentication or authorization middleware** is implemented on PC 1; CORS is configured via `CORS_ORIGINS`.

---

## 2. Architecture Options Comparison: Option A vs. Option B

```text
OPTION A (Recommended): Independent AI Microservice (PC 2 -> HTTP API -> PC 1)
  PC 1 (Core TradeLens :8000 + UI :5173)  <--- HTTP REST (JSON + X-Service-Token) --->  PC 2 (TradeLens AI Service :8100)
                                                                                         |-- Ollama (Qwen3)
                                                                                         |-- LangGraph Agent
                                                                                         |-- Hybrid RAG (pgvector + BM25 + Neo4j)

OPTION B: Separately Developed Module Merged into PC 1 FastAPI Process
  Single FastAPI Process (:8000) containing /api/* + /api/ai/* + Ollama calls + Vector Retrieval
```

| Dimension | Option A: Independent AI Service | Option B: Embedded Backend Module |
|---|---|---|
| **Development Isolation** | Complete isolation; PC 2 experiments freely with LangGraph/Ollama/pgvector without risking PC 1 stability. | High merge-conflict risk on `main.py`, `requirements.txt`, `settings.py`, and DB sessions. |
| **Deployment** | Independent container/GPU host (PC 2 GPU handles LLM + reranker while PC 1 runs Playwright + API). | Forces GPU/PyTorch/sentence-transformers dependencies onto PC 1 container. |
| **API Communication** | Clean HTTP REST/SSE contract (`/ai/v1/*` calling PC 1 `/api/*`). | In-process Python calls; couples lifecycles and event loops. |
| **Authentication** | Mutual service token (`X-Service-Token`) + user bearer forwarding when auth is added. | Shares single app auth middleware. |
| **Database Access** | AI owns vector/checkpoint tables (`pgvector`, `langgraph_checkpoints`); reads TradeLens records via PC 1 API or read-only PostgreSQL/Neo4j replica. | Shares single SQLAlchemy engine; schema migrations tightly coupled. |
| **Latency** | +2–10 ms per local HTTP tool call (negligible compared to 500–4000 ms LLM inference). | Zero network hop for tool calls. |
| **Scalability** | Scale GPU inference workers independently from CPU Playwright scrapers. | Must scale heavyweight LLM + scraper together. |
| **Maintenance & Integration** | Minimal integration effort: PC 1 frontend or API gateway simply proxies `/api/ai/*` to PC 2 URL. | Requires refactoring dependencies and async loops (Playwright sync API vs async LangGraph). |

**Recommendation:** **Adopt Option A (Independent AI Service)** for PC 2 development and production deployment. Expose PC 2 via FastAPI on port `8100`; in final integration, PC 1's Vite proxy / Nginx gateway routes `/api/ai/*` to PC 2 without modifying PC 1 compliance logic.

---

## 3. PC 1 ↔ PC 2 HTTP Communication Contract

### 3.1 PC 2 AI Service Endpoints (Exposed by PC 2 to Frontend / PC 1 Gateway)

1. **`POST /ai/v1/chat`** — Start or continue a compliance conversation.
   - **Request**:
     ```json
     {
       "thread_id": "optional-uuid-for-existing-conversation",
       "message": "Does our Indian EV battery pack qualify for 0% duty when exported to the UK?",
       "context": {
         "exporting_country": "IN",
         "importing_country": "GB",
         "hs_code": "850760",
         "bom_id": "optional-bom-uuid",
         "assessment_date": "2026-12-11"
       },
       "allow_live_refresh": true
     }
     ```
   - **Response (`200 OK`)**:
     ```json
     {
       "run_id": "uuid",
       "thread_id": "uuid",
       "status": "COMPLETED | AWAITING_USER_INPUT | FAILED",
       "answer_markdown": "...",
       "compliance_result": {
         "analysis_id": "uuid",
         "outcome": "ELIGIBLE | NOT_ELIGIBLE | NO_APPLICABLE_FTA | INSUFFICIENT_DATA | REQUIRES_HUMAN_REVIEW",
         "rule_applied_id": "UK_INDIA_CETA_PSR_8507_VERIFIED",
         "rvc_result": {},
         "tariff_shift_result": {},
         "tariff_comparison": {}
       },
       "missing_information": [],
       "follow_up_questions": [],
       "citations": [
         {
           "source_type": "OFFICIAL_LEGAL_DOCUMENT | OFFICIAL_API | KNOWLEDGE_GRAPH | USER_BOM",
           "title": "UK-India CETA Annex 3A",
           "url": "https://assets.publishing.service.gov.uk/...",
           "page_number": 26,
           "clause_reference": "Heading 8507",
           "verification_status": "HUMAN_VERIFIED",
           "retrieved_at": "2026-12-11T16:04:47Z",
           "effective_from": "2026-07-15"
         }
       ],
       "tool_trace": [
         {"tool": "discover_fta", "status": "ok", "duration_ms": 14},
         {"tool": "analyze_compliance", "status": "ok", "duration_ms": 48}
       ]
     }
     ```
2. **`POST /ai/v1/chat/{thread_id}/resume`** — Submit missing user BOM/origin inputs when `status == "AWAITING_USER_INPUT"` (human-in-the-loop continuation).
3. **`GET /ai/v1/runs/{run_id}`** — Retrieve async/long-running agent execution state (useful when PC 1 Playwright `INDIA_ICEGATE` live refresh takes 15–25s).
4. **`GET /ai/v1/threads/{thread_id}`** — Retrieve full conversation history & cited tool artifacts.
5. **`POST /ai/v1/rag/ingest`** — Trigger document ingestion/re-indexing of official PDFs/HTML/JSON from PC 1 `backend/data/agreements/` or uploaded documents.
6. **`GET /ai/v1/health`** — Reports Ollama connectivity, active Qwen3 model, PostgreSQL/`pgvector` status, Neo4j status, and PC 1 `/api/health` reachability.

### 3.2 Authentication & Error Contract
- **Service-to-Service Auth**: Shared header `X-Service-Token: <TRADELENS_AI_SERVICE_TOKEN>` on PC 2 endpoints and optional forwarded header when PC 1 adds auth.
- **Standard Error Payload**:
  ```json
  {
    "error_code": "PC1_UNREACHABLE | SOURCE_BLOCKED | INSUFFICIENT_DATA | VALIDATION_ERROR | LLM_TIMEOUT",
    "detail": "Human-readable explanation",
    "recoverable": true,
    "missing_fields": []
  }
  ```
- **Non-Negotiable Error Propagation**: If PC 1 returns `NO_APPLICABLE_FTA`, `INSUFFICIENT_DATA`, `REQUIRES_HUMAN_REVIEW`, or `BLOCKED_OR_RESTRICTED` (e.g., China CAPTCHA), PC 2 MUST surface that exact status and explanation—never coercing it to `NOT_ELIGIBLE` or inventing a rate.
