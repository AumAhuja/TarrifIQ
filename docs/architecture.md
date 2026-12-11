# TradeLens Architecture

## System Overview
TradeLens is an end-to-end cross-border tariff, Free Trade Agreement (FTA), and Rules of Origin compliance intelligence platform supporting all 12 directional corridors among India (`IN`), China (`CN`), United Kingdom (`GB`), and United States (`US`).

## Core Components

1. **Country Data Acquisition Layer (`backend/app/collectors/`)**
   - `uk_hmrc.py`: Connects to the official UK HMRC Trade Tariff API v2 (`/api/v2/search`, `/subheadings/{id}`, `/commodities/{id}`), extracting Third Country MFN duties (`103`), Preferential tariffs (`142`, including UK-India CETA effective `2026-07-15`), trade remedies, and UK export controls.
   - `us_usitc.py`: Connects to the official USITC HTS REST API (`/reststop/search`, `/reststop/exportList`), separating US import duties from export controls.
   - `india_icegate.py`: Drives Chromium via Playwright on `https://www.icegate.gov.in/Webappl/Trade-Guide-on-Imports`, fills CTH and Country of Origin, awaits `Desc_details` AJAX rows, navigates to `Structure-of-Duty-for-selected-Tariff`, and parses BCD, AIDC, SWS, IGST, Total Duty, notifications, and compulsory compliance requirements. Falls back cleanly to official CBIC/DGFT CSV/XLSX imports if unreachable.
   - `china_customs.py`: Inspects `https://app.gjzwfw.gov.cn/jmopen/webapp/html5/jckspslPC/index.html` with Playwright, detects the `#code` (`请输入验证码`) CAPTCHA gate without bypassing it, reports `BLOCKED_OR_RESTRICTED`, and ingests official PRC schedule CSV/XLSX files while preserving Chinese text (`raw_product_description`).

2. **Normalization & Historical Snapshotting (`backend/app/normalization/` & `backend/app/database/`)**
   - Enforces a unified tariff schema with SHA-256 content hashing.
   - Never coerces missing/unknown duties to `0.0`; stores `null` instead.
   - Archives superseded tariff records (`is_current=False`) and appends diffs to `tariff_change_logs`.

3. **FTA Legal Document Ingestion (`backend/app/documents/`)**
   - Downloads official GOV.UK UK–India CETA HTML/PDF texts (Chapter 2, Chapter 3, Annex 2A, Annex 3A).
   - Extracts Product-Specific Rules of Origin with PyMuPDF and pdfplumber, preserving page numbers, articles, and exact legal text, and flags unparsed rules for human verification.

4. **Deterministic Compliance Engine (`backend/app/compliance/`)**
   - Separates legal rule records (`OriginRule`) from calculation code (`rvc_calculator.py`, `tariff_shift_checker.py`, `origin_rule_engine.py`).
   - Evaluates `CTH` / `CTSH` / `CC`, `RVC` (Build-Down, Build-Up, MaxNOM), `WO`, de minimis tolerance (12.5% per UK-India CETA Chapter 3 Art. 3.9), and non-qualifying operations (Art. 3.7 simple assembly exclusion).
   - Refuses to output `ELIGIBLE` when BOM origin, HS code, currency, or valuation data is missing (`INSUFFICIENT_INFORMATION`).

5. **Knowledge Graph (`backend/app/knowledge_graph/`)**
   - Synchronizes `Country`, `Product`, `HSCode`, `Component`, `Supplier`, `FTA`, `TariffRate`, `OriginRule`, `ManufacturingProcess`, `LegalClause`, and `SourceDocument` nodes to Neo4j (Bolt) with a persistent local graph fallback store when Neo4j is offline.

6. **Web Application (`frontend/`)**
   - React + TypeScript + Tailwind CSS enterprise dashboard communicating with FastAPI `/api/*` endpoints.
