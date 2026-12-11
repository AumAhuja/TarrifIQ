# TradeLens — Cross-Border Tariff & FTA Compliance Intelligence System

TradeLens collects official tariff schedules and legal FTA texts across **India (`IN`)**, **China (`CN`)**, **United Kingdom (`GB`)**, and **United States (`US`)** (12 directional routes), normalizes them into a unified historical schema, links products, BOMs, tariffs, and legal clauses in a **Knowledge Graph (Neo4j + local fallback)**, and runs deterministic **Rules of Origin compliance checks**.

## Project Structure

```
tradelens/
├── frontend/                  # React + TypeScript + Vite + Tailwind enterprise dashboard
├── backend/
│   ├── app/
│   │   ├── api/routes/        # FastAPI REST endpoints (/api/tariffs, /bom, /compliance, /graph, /sources)
│   │   ├── collectors/        # Country connectors (uk_hmrc, us_usitc, india_icegate, china_customs)
│   │   ├── extractors/        # HTML, Playwright, PDF (PyMuPDF/pdfplumber), Excel, OCR
│   │   ├── normalization/     # HS code, country, and unified tariff schema normalization
│   │   ├── compliance/        # Deterministic RVC/QVC, tariff shift, and origin rule engine
│   │   ├── knowledge_graph/   # Neo4j Bolt client + embedded graph fallback, builder, queries
│   │   ├── documents/         # Official GOV.UK UK-India CETA downloader & Annex 3A PSR extractor
│   │   ├── database/          # SQLAlchemy models, Pydantic schemas, repository helpers
│   │   ├── services/          # Refresh orchestration, APScheduler, report generation
│   │   └── config/            # Settings & source_registry.yaml
│   ├── data/                  # Official CETA PDFs, raw imports, sample EV battery BOM CSV
│   └── tests/                 # Pytest unit and mocked integration tests
├── scripts/                   # download_official_documents.py, seed_database.py, run_collectors.py, build_knowledge_graph.py
├── docs/                      # Architecture, Data Dictionary, Source Methodology
└── docker-compose.yml
```

## Quick Start (Docker Compose — PostgreSQL + Neo4j + Backend + Frontend)

```bash
cp .env.example .env
docker compose up --build
```
- Frontend: `http://localhost:5173`
- Backend API & Swagger Docs: `http://localhost:8000/docs`
- Neo4j Browser: `http://localhost:7474`

## Local Standalone Setup (Without Docker)

### 1. Backend
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cd ..
python scripts/seed_database.py
uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000
```

### 2. Frontend
```bash
cd frontend
npm install
npm run dev
```

### 3. Run Tests
```bash
pytest backend/tests -v
```
