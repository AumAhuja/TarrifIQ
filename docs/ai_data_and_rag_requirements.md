# TradeLens — AI Data Requirements & Hybrid RAG Architecture

> **Core Principle:** Never rely on vector similarity alone for tariff rates, HS codes, or legal Rules of Origin. Structured SQL, Neo4j graph traversal, and hybrid BM25 + semantic search must work together, while live government retrieval runs exclusively through PC 1's connectors.

---

## 1. Five-Category Data Inventory & Storage Routing

| Category | Specific Data Elements | Relational DB (PostgreSQL) | Knowledge Graph (Neo4j) | Vector Store (`pgvector`) | Live Retrieval (via PC 1) |
|---|---|---|---|---|---|
| **1. Legal Documents** | Full text & clauses of UK–India CETA Ch. 2 & Ch. 3, Annex 3A headnotes & PSRs, Annex 2A staging rules, APTA Rules of Origin, CBIC/MOFCOM customs notifications, amendments, legal notes | Metadata (`legal_documents`, `agreements`, `origin_rules`, `customs_notifications`) | `TradeAgreement`, `RulesOfOrigin`, `LegalDocument`, `CustomsNotification` nodes + `SUPPORTS`/`APPLIES_TO` edges | **YES — Primary target.** Chunked by Article / Paragraph / Annex Table Row with rich metadata | On-demand document refresh (`POST /api/sources/uk_india_ceta_docs/refresh`) |
| **2. Tariff Information** | Applied MFN rates, Preferential rates, Annex 2A commitments, AIDC/SWS/IGST/VAT, Section 301 & trade remedies, effective dates, HS 2022 & HS 2028 hierarchies | **YES — Primary target** (`tariff_records`, `tariff_commitments`, `tariff_change_logs`, `hs_classifications`, `hs_versions`) | `HSCode`, `TariffRate`, `CustomsNotification` nodes | **NO** for numeric rates (never embed raw duty tables indiscriminately). Embed only explanatory tariff footnotes/Chapter notes | Live query via `POST /api/tariffs/refresh` (UK HMRC, USITC, India ICEGATE, China fallback) |
| **3. Product & BOM Info** | `products`, `boms`, `bom_components` (MPN, cost, mass, currency, HS code, supplier, origin status), `catalog_components` (`791` parts), `origin_certificates` | **YES — Primary target** | `Product`, `BOM`, `Component`, `Supplier`, `ManufacturingProcess`, `Country` | Optional light index on `product_name` + `description` + `category` for fuzzy NL matching (`search_products`) | N/A (user/repo managed via PC 1 `/api/bom`) |
| **4. Country & Agreement Metadata** | Country ISO codes (`IN`, `CN`, `GB`, `US`), 12 directional corridors, `agreement_parties`, status (`IN_FORCE`, `SIGNED`, `CONSULTATIONS`), EIF dates, cumulation & de minimis rules | **YES** (`countries`, `agreements`, `agreement_parties`) | `Country`, `TradeAgreement`, `EXPORTS_TO`, `PARTY_TO` | Embed agreement summary & cumulation/tolerance narrative articles only | WTO RTA periodic check (`WTO_AllRTAs.xlsx`) |
| **5. Source Metadata** | `source_id`, `source_name`, `source_url`, `source_organization`, `document_hash`, `published_at`, `effective_from`/`to`, `retrieved_at`, `verification_status`, `extraction_method` | **YES** (`data_sources`, `source_retrieval_logs`, `currency_rates`) | Attached as properties on `TariffRate`, `LegalDocument`, `RulesOfOrigin` | Stored in every vector chunk's JSONB metadata column for strict post-filtering & citations | Health & freshness check (`GET /api/sources/status`) |

---

## 2. Hybrid RAG Pipeline Specification

### Stage 1: Document Ingestion & Parsing
- **PDFs** (`uk_india_ceta_chapter_3_rules_of_origin.pdf`, `uk_india_ceta_annex3a_product_specific_rules_of_origin.pdf`, `uk_india_ceta_annex2a_*.pdf`, Chinese MOF/MOFCOM PDFs): Extract text & page numbers via `PyMuPDF` (`fitz`), structured tables via `pdfplumber`, and OCR fallback via `pytesseract` only for scanned pages.
- **HTML** (`chapter2_page.html`, `chapter3_page.html`, CBIC/MOFCOM bulletins): Extract clean sections & publication timestamps via `BeautifulSoup4` + `lxml`.
- **Excel/CSV** (`WTO_AllRTAs.xlsx`, `Disassembly_Detail_June2020.xlsx`): Extract via `pandas` + `openpyxl` into structured PostgreSQL tables (not vector chunks).

### Stage 2: Legal-Aware Chunking & Mandatory Metadata
- **Article/Clause Chunking (Prose Chapters)**: Split legal text along `Article X.Y`, numbered paragraphs `(1)`, `(a)`, max `450–650` tokens with `80`-token overlap; preserve parent Article title in every chunk.
- **Row-Aware Chunking (Annex 3A PSR Tables)**: Never split a PSR row mid-table; prepend Section/Chapter context + Headnote definition (`Standard QVC` = `40% EXW / 45% FOB / 35% Build-Up`).
- **Required JSONB Metadata per Chunk**:
  ```json
  {
    "doc_id": "uk_india_ceta_chapter_3",
    "agreement_id": "UK_INDIA_CETA",
    "country_scope": ["GB", "IN"],
    "hs_chapter": "85",
    "hs_heading": "8507",
    "hs_version": "HS_2022",
    "effective_from": "2026-07-15",
    "effective_to": null,
    "article_reference": "Article 3.7(1)(n)",
    "annex_reference": "Chapter 3",
    "page_number": 8,
    "source_url": "https://www.gov.uk/government/publications/uk-india-ceta-chapter-3-rules-of-origin",
    "verification_status": "OFFICIAL_DOCUMENT",
    "document_hash": "sha256..."
  }
  ```

### Stage 3: Embeddings & Vector Storage (`pgvector`)
- **Embedding Model**: `BAAI/bge-m3` (`1024` dimensions, supports both English legal texts and Chinese `customs.gov.cn` / `mofcom.gov.cn` notices natively!).
- **Storage**: PostgreSQL 16 + `pgvector` (`HNSW` index with `cosine` ops) + PostgreSQL `GIN` index on `tsvector` (English + `simple`/CJK tokenization) inside an isolated `ai_rag_chunks` table.

### Stage 4: Multi-Modal Hybrid Retrieval (No Blind Vector Search)
For any user query:
1. **Intent & Parameter Extraction**: LLM extracts `exporting_country`, `importing_country`, `hs_code`, `hs_version`, `assessment_date`, and `product_name`.
2. **Structured SQL First (PC 1 API)**:
   - Query `discover_fta` (`GET /api/agreements?importing_country=...&exporting_country=...`).
   - Query `get_product_specific_rule` (`GET /api/agreements/{id}/rules?hs_code=...`).
   - Query `lookup_tariff` (`GET /api/tariffs/search?...`).
3. **Freshness & Completeness Gate (`check_data_availability`)**:
   - Check if `tariff_records` exist and `retrieved_at` is within source `refresh_frequency_hours` (default `24h`).
   - If missing or stale, invoke **Live Retrieval** via PC 1 (`POST /api/tariffs/refresh` with `live_fetch=true`).
   - If live portal fails or is CAPTCHA-gated (e.g. China `jckspslPC`), attach the exact error status (`BLOCKED_OR_RESTRICTED`) and do NOT fabricate values.
4. **Graph Context Retrieval (`query_knowledge_graph`)**:
   - Call `GET /api/graph/product/{product_id}` or Cypher multi-hop query to trace `Product -> BOM -> Component -> Origin -> HSCode -> TradeAgreement -> RulesOfOrigin`.
5. **Semantic + Lexical Legal Search (`pgvector` + BM25 + Reranker)**:
   - Filter by `agreement_id`, `hs_heading`/`hs_chapter`, and `effective_from <= assessment_date`.
   - Combine top-20 `pgvector` cosine results + top-20 PostgreSQL `tsvector` results via **Reciprocal Rank Fusion (RRF)**.
   - Rerank top-20 candidates to top-5 using `BAAI/bge-reranker-v2-m3`.
6. **Citation Assembly**:
   - Every factual statement in the final response must cite `(source_document, article/annex, page_number, source_url, effective_from, retrieved_at, verification_status)`.
