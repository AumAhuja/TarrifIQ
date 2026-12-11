# TarrifIQ — AI-Powered Cross-Border Tariff, FTA & Regulatory Compliance Platform

TarrifIQ collects official tariff schedules and legal Free Trade Agreement (FTA) texts across **India (`IN`)**, **China (`CN`)**, **United Kingdom (`GB` — distinguishing Great Britain `GB` and Northern Ireland `XI`)**, and **United States (`US`)** across all **12 directional corridors**. It combines deterministic trade compliance calculations and Knowledge Graph reasoning on **PC1** with an independent AI intelligence layer (**PC2 — `tradelens-ai`**) powered by Hybrid RAG, LangGraph orchestration, domain fine-tuning, and four-country regulatory intelligence.

---

## Strict Scope & Integrity Principles

1. **Four-Country Scope Only:** `IN`, `CN`, `GB` (`GB`/`XI`), and `US` (12 directional routes). International sources (WTO, ITC, WCO, UNCTAD) serve strictly as supporting inputs for these four countries.
2. **Never Fabricate Missing Data:** Unknown tariff rates, BOM costs, or component origins are stored as `null` / `UNKNOWN` — never coerced to `0%` or `NOT_ELIGIBLE`.
3. **Deterministic Math Only:** Regional Value Content (`RVC` / `MaxNOM`), tariff shifts (`CC` / `CTH` / `CTSH`), and FTA eligibility verdicts (`ELIGIBLE`, `NOT_ELIGIBLE`, `NO_APPLICABLE_FTA`, `INSUFFICIENT_DATA`, `REQUIRES_HUMAN_REVIEW`) are computed exclusively by PC1's compliance engine — never by an LLM.
4. **No Hardcoded Runtime Decisions:** Static/illustrative demonstration blocks remaining from early bootstrapping are queued for replacement with full official document/dataset parsing (see Roadmap below).
5. **No CAPTCHA / Access-Control Bypass:** Blocked official portals (e.g., China GACC CAPTCHA) are flagged `BLOCKED_OR_RESTRICTED` and handled via official document import workflows.

---

## Two-Host Architecture (`PC1` + `PC2`)

TradeLens separates core structured trade systems from experimental AI/LLM workflows:

| Layer | Host | Responsibilities | Technology Stack |
|---|---|---|---|
| **TarrifIQ Core Platform** | **PC1** *(This Repo)* | Government data collectors, tariff normalization & snapshots, FTA/PSR documents, BOM repository, deterministic compliance engine, Knowledge Graph, React UI | FastAPI, SQLAlchemy, SQLite / PostgreSQL 16, Neo4j 5.25 + fallback JSON, Playwright, PyMuPDF, pdfplumber, React 18 + TypeScript + Vite |
| **TarrifIQ AI Platform (`tradelens-ai`)** | **PC2** *(Independent Service)* | Local LLM inference, Hybrid RAG (`pgvector` + `tsvector` + cross-encoder reranking), 13-node LangGraph orchestrator, validated tool calling, QLoRA fine-tuning & 4-way evaluation, 4-country regulatory intelligence | FastAPI, LangGraph, Ollama / vLLM, PostgreSQL 16 + `pgvector`, `BAAI/bge-m3`, `bge-reranker-v2-m3`, Transformers + PEFT + TRL |

**Integration Rule:** PC2 communicates with PC1 strictly through verified HTTP REST endpoints (`/api/*`) and approved document exports — PC2 never directly accesses or mutates PC1's database.

---

## Project Structure

```text
TarrifIQ/
├── frontend/                           # React 18 + TypeScript + Vite + Tailwind UI
├── backend/
│   ├── app/
│   │   ├── api/routes/                 # /api/tariffs, /bom, /compliance, /agreements, /graph, /sources, /evidence, /currency, /hs
│   │   ├── collectors/                 # uk_hmrc, us_usitc, india_icegate, china_customs, wto_agreement_connector, wco_classification_connector, bom_dataset_connector
│   │   ├── compliance/                 # Deterministic origin_rule_engine, eligibility_service, rvc_calculator, tariff_shift_checker
│   │   ├── documents/                  # GOV.UK UK-India CETA downloader, Annex 3A PSR & Annex 2A commitment extractors
│   │   ├── extractors/                 # Browser (Playwright), PDF (PyMuPDF/pdfplumber), Excel, HTML, OCR
│   │   ├── knowledge_graph/            # Neo4j Bolt client + embedded fallback (graph_fallback.json), builder, traversal queries
│   │   ├── normalization/              # Country/route mapping, HS validation, unified tariff normalizer
│   │   ├── database/                   # SQLAlchemy 24-table schema, repositories, Pydantic v2 schemas
│   │   └── services/                   # Refresh orchestration, APScheduler, FX rates, report formatting
│   ├── data/
│   │   ├── agreements/india_uk_ceta/   # Official GOV.UK CETA PDFs (Ch. 3, Annex 2A/2A-a/2A-b, Annex 3A) & manifest
│   │   ├── raw/                        # WTO_AllRTAs.xlsx, Figshare disassembly workbooks, PCB-BOM-LIBRARY (40 files)
│   │   ├── processed/                  # graph_fallback.json (gitignored)
│   │   └── tradelens.db                # Seeded local SQLite DB (gitignored)
│   └── tests/                          # Pytest unit and integration tests
├── scripts/                            # seed_database.py, run_collectors.py, build_knowledge_graph.py, download_official_documents.py, fetch_master_datasets.py
├── docs/                               # Architecture, Data Contracts & PC2 AI Build Specifications
│   ├── architecture.md
│   ├── data_dictionary.md
│   ├── source_methodology.md
│   ├── antigravity_ai_implementation_prompt.md   # [PC2 Order 1] Self-contained PC2 build prompt
│   ├── pc1_pc2_integration_contract.md           # [PC2 Order 2] Verified PC1 endpoints & proposed contracts
│   ├── ai_data_and_rag_requirements.md           # [PC2 Order 3] Verified file inventory, RAG/pgvector & FT/eval design
│   └── ai_architecture_specification.md          # [PC2 Order 4] LangGraph, QLoRA fine-tuning, security & regulatory design
└── docker-compose.yml
```

---

## Documentation & PC2 Handoff

To build the independent AI platform on **PC2**, provide the updated specification documents in `docs/` in this exact order:

1. `docs/antigravity_ai_implementation_prompt.md` — Master mission, guardrails, target layout, and 9-phase roadmap
2. `docs/pc1_pc2_integration_contract.md` — Verified PC1 HTTP contracts, side-effect warnings, and missing/proposed APIs
3. `docs/ai_data_and_rag_requirements.md` — File-by-file asset inventory, RAG vs. API vs. FT/Eval rules, chunking, and `pgvector` schema
4. `docs/ai_architecture_specification.md` — Full 13-node LangGraph, fine-tuning, reranking, security, and 4-country regulatory architecture

---

## Quick Start (PC1)

### Option A: Docker Compose (PostgreSQL + Neo4j + Backend + Frontend)

```bash
cp .env.example .env
docker compose up --build
```
- Frontend UI: `http://localhost:5173`
- Backend API & Swagger Docs: `http://localhost:8000/docs`
- Neo4j Browser: `http://localhost:7474`

### Option B: Local Standalone Setup

#### 1. Backend
```bash
cd backend
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cd ..
python scripts/seed_database.py
uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

#### 2. Frontend
```bash
cd frontend
npm install
npm run dev
```

#### 3. Run Tests
```bash
pytest backend/tests -v
```

---

## Core PC1 API Endpoints

| Group | Endpoints | Purpose |
|---|---|---|
| **System** | `GET /api/health`, `/api/countries`, `/api/dashboard/summary` | Runtime health, 4 countries / 12 corridors, aggregate stats |
| **Tariffs** | `GET /api/tariffs/search`, `POST /api/tariffs/refresh`, `GET /api/tariffs/history` | Normalized MFN/preferential/export duties & change history |
| **Agreements & RoO** | `GET /api/agreements`, `GET /api/agreements/{id}/rules` | FTA discovery & Product-Specific Rules of Origin |
| **BOM & Catalog** | `GET/POST/PUT/DELETE /api/bom`, `POST /api/bom/upload`, `GET /api/bom/catalog/components` | BOM management, CSV/XLSX upload, 791-item electronic catalog |
| **Compliance** | `GET /api/compliance/corridors`, `POST /api/compliance/analyze`, `GET /api/compliance/{id}` | 12-corridor matrix, deterministic RoO engine, audit reports |
| **Knowledge Graph** | `GET /api/graph`, `/api/graph/product/{id}`, `/api/graph/node/{id}`, `POST /api/graph/rebuild` | Multi-hop product/BOM/FTA/rule traversal |
| **Sources, FX, Evidence & HS** | `/api/sources/*`, `/api/currency/*`, `/api/evidence/*`, `/api/hs/*` | Source freshness, live FX normalization, CoO uploads, HS 2022/2028 |

---

## Upcoming PC1 Roadmap (Post-PC2 Handoff)

- **Remove Remaining Hardcoded Seed Blocks:** Replace sample demo BOMs, hardcoded APTA/CETA seed overrides, static 17-node HS seed, and static US SPI country map with full official schedule/PDF extraction and expanded Figshare/PCB dataset coverage.
- **Add Proposed PC2 Integration APIs:** Implement `GET /api/documents`, `GET /api/documents/{doc_id}/content`, `GET /api/agreements/{id}/commitments`, `POST /api/rvc/preview` (stateless dry-run), `GET /api/regulatory/requirements`, and `X-Service-Token` inter-service authentication.
- **Close Country & PSR Gaps:** Add UK Northern Ireland (`/xi/api`) support alongside GB, resolve India DGFT/CBIC document feed & `customs_notifications`, import China GACC/MOF tariff schedules, and add a reviewer workflow for extracted Annex 3A rules.
- **Frontend AI Copilot Integration (Phase 8):** Embed conversational AI chat, legal citations, and 4-country regulatory checks from PC2 (`/ai/v1/*`) into the React dashboard.
