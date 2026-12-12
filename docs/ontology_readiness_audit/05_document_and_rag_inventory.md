# 05 — Document Corpus & RAG Readiness Inventory

> **Critical Architectural Finding:** PC1 currently contains **zero (`0`) active RAG infrastructure** (no vector database, no `pgvector` tables, no chunk store, no embedding generator, no reranker, and no runtime LLM invocation). Even though `settings.py` defines `OPENAI_API_KEY` and `LLM_EXTRACTION_MODEL` for optional extraction hooks, runtime ingestion and rule parsing (`agreement_parser.py`, `clause_extractor.py`) rely purely on `PyMuPDF` (`fitz`) + regex heuristics. All AI/RAG specifications currently exist solely as PC2 design documents in `docs/`.

---

## 1. Local File & Document Corpus Inventory (`202` Files in `backend/data/`)

| Directory | File Count | Content & Formats | Associated DB Table | Verification & Quality Status |
|---|---:|---|---|---|
| `backend/data/agreements/india_uk_ceta/` | `18` | UK-India CETA Collection HTML, Preamble JSON, Ch. 2 & 3 HTML + PDFs, Annex 2A/2A-a/2A-b/3A/3B/3C/3D/3E PDFs, extracted clause JSON | `legal_documents`, `origin_rules`, `tariff_commitments` | High authority (`OFFICIAL_DOCUMENT` on GOV.UK); `published_at` is `NULL` on 16/17 rows |
| `backend/data/agreements/apta/` | `13` | UNESCAP APTA consolidated text, annexes, RoO handbook, Schedule PDFs | `legal_documents`, `origin_rules` | Official UNESCAP docs; PDF extraction yielded `13/34` `UNPARSED` rules (`0` tariff commitments loaded) |
| `backend/data/raw/wto/` | `6` | `WTO_AllRTAs.xlsx` (`663` global RTAs) & WTO treaty indices | `legal_documents`, `agreements` | `OFFICIAL_DOCUMENT` (WTO) |
| `backend/data/raw/tariffs/us/` | `96` | Full USITC HTSUS Chapters 01–99 (`htsdata.json` / per-chapter JSONs) | `tariff_records`, `hs_classifications` | `VERIFIED_REAL_DATA` (`11,414` tariff records + HS rows) |
| `backend/data/raw/nomenclature/` | `4` | WCO HS 2022–2028 correlation tables & nomenclature extracts | `hs_versions`, `hs_correlations`, `hs_classifications` | `HS 2022-2028` (`171` correlation rows) verified; raw WCO 2022 full book blocked by WCO paywall (`0` loaded directly) |
| `backend/data/raw/regulations/us/` | `5` | eCFR 15 CFR Part 774 (BIS CCL XML), Federal Register API pulls, USTR Sec. 301 & Schedule B files | `regulatory_requirements`, `export_control_items` | `LIVE_RETRIEVED` / `OFFICIAL_DOCUMENT` (`637 ECCN + 9,747 Schedule B + 28 regs`) |
| `backend/data/raw/regulations/uk/` | `4` | UK OPSS Product Safety, Environment Agency, Northern Ireland Windsor Framework HTML/JSON | `regulatory_requirements` | `LIVE_RETRIEVED` (`3` rows) |
| `backend/data/raw/regulations/india/` | `3` | DGFT & BIS regulatory pages/notices (local cached extracts) | `regulatory_requirements` | `LIVE_RETRIEVED` (`7` rows) |
| `backend/data/raw/regulations/china/` | `2` | SAMR / CCC regulatory metadata extracts | `regulatory_requirements` | Minimal (`1` row in SQL) |
| `backend/data/raw/international/` | `1` | WTO ePing / iTIP RoO metadata JSON | `regulatory_requirements` / registry | Metadata only (`4` rows) |
| `backend/data/raw/bom_datasets/` | `4` | Figshare 95-product disassembly workbooks (`10.6084/m9.figshare.12513695`), Zenodo electronics BOM, HF Electronics parquet | `products`, `boms`, `bom_components`, `catalog_components` | Empirical mass/BOM structure verified; costs/origins missing |
| `backend/data/raw/pcb_bom_library/` | `40` | Open-source KiCad/PCB BOM CSV/XLSX/ODS files from `Chiragb16/PCB-BOM-LIBRARY` | `boms`, `bom_components` | `OPEN_SOURCE_HARDWARE_BOM`; lacks commercial unit prices and origin declarations |
| `backend/data/manifests/` | `2` | `dataset_registry.json`, `acquisition_run_report.json` | `dataset_registry` | Audit-ready machine-readable acquisition state |
| `backend/data/processed/` | `1` | Normalized intermediate BOM / dataset cache | — | Auxiliary cache |
| `backend/data/samples/` | `1` | Sample user upload CSV/XLSX test fixture | — | Test fixture |
| `backend/data/` (root) | `2` | `tradelens.db` (SQLite active DB), `graph_fallback.json` | Core runtime stores | Live data |

---

## 2. Document Processing & Extraction Pipelines in PC1

1. **PDF Text & Table Extraction (`backend/app/extractors/pdf_extractor.py`):**
   - Uses `PyMuPDF` (`fitz`) page-by-page extraction to preserve `page_number`.
   - Complex multi-column treaty PDFs (`Annex 2A`, `Annex 3A`, `APTA Schedule`) suffer regex segmentation errors (such as Annex 3A Chapter 71 numeric tolerances parsed into `BUILD_DOWN` `rvc_threshold`, and `16` `UNPARSED` PSR rows).
   - `Camelot` is referenced in project proposals but **not used** in active `pdf_extractor.py` runtime (`fitz` only).
2. **OCR Fallback (`backend/app/extractors/ocr_extractor.py`):**
   - Minimal 21-line helper wrapper around `pytesseract`; unused by normal HTML/JSON/text PDFs (`fitz` extracts native text directly on GOV.UK and UNESCAP PDFs).
3. **Clause & Agreement Parsing (`clause_extractor.py`, `agreement_parser.py`):**
   - Regex rules classify `WO`, `CC`, `CTH`, `CTSH`, `RVC`, `COMBINATION`, `ALTERNATIVE`.
   - **Critical Missing Granularity:** Output populates flat columns on `origin_rules`, discarding hierarchical clause structure (`Article -> Paragraph -> Sub-paragraph -> Exception Proviso -> Footnote`). No `LegalClause` table or Neo4j `LegalClause` label exists.

---

## 3. Existing `docs/` Artifacts vs. Active Runtime AI State

| Component | PC1 Runtime Status | Location / Notes |
|---|---|---|
| Vector Database (`pgvector` / Qdrant / Chroma) | **NOT IMPLEMENTED on PC1** | Deferred to PC2 (`docs/ai_architecture_specification.md`) |
| Document Chunking & Metadata Tagging | **NOT IMPLEMENTED on PC1** | PDFs stored whole on disk (`local_path`), indexed at document level only in `legal_documents` (`32` rows) |
| Embeddings & Hybrid Retrieval / Reranking | **NOT IMPLEMENTED on PC1** | Only SQL `LIKE` prefix search (`search_tariffs`, `find_origin_rules_for_hs`) exists in PC1 |
| LLM Inference / LangGraph / Agent Tooling | **NOT IMPLEMENTED on PC1** | `settings.OPENAI_API_KEY` unused; zero chat or agent endpoints mounted in `backend/app/main.py` |
| Static PC2 Design Docs in `docs/` | **Documentation Only** | `ai_architecture_specification.md`, `ai_data_and_rag_requirements.md`, `pc1_pc2_integration_contract.md`, `antigravity_ai_implementation_prompt.md` |

---

## 4. Ontology Implications for Document & RAG Readiness

Before PC2 ingests these `202` documents into hybrid RAG (`pgvector` + Neo4j GraphRAG):
1. **Promote `LegalClause` & `DocumentChunk`:** Connect chunk IDs directly to `LegalDocument.doc_id`, `OriginRule.rule_id`, `HSCode.code`, and `TariffCommitment.id` so vector hits map cleanly to deterministic ontology URIs.
2. **Preserve Citation Granularity:** Retain `doc_id`, `sha256_hash`, `article_reference`, `annex_reference`, `page_number`, and `verification_status` so the LLM never cites unverified `EXTRACTED_REQUIRES_REVIEW` rules as conclusive law.
3. **Separate Textual vs. Logical Rules:** Keep original treaty verbatim clauses (`prov:value` / `legal_text`) immutable while linking them to structured semantic rules in the `tradelens-roo` module.
