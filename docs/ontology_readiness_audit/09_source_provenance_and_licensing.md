# 09 — Source Provenance, Licensing & Legal Governance Audit

> **Scope:** Verification of copyright, data licensing, official authority terms, and provenance metadata across PC1's `20` registered datasets, `9` source collectors, `32` tracked legal documents, and candidate external ontologies.

---

## 1. Dataset & Portal Licensing / Usage Constraints

| Dataset / Source | Authority / Publisher | Observed Licence / Legal Terms in PC1 | Redistribution / Commercial & Scraping Restrictions | Provenance Tracked in DB (`tradelens.db`) |
|---|---|---|---|---|
| **UK-India CETA Collection & PDFs** (`uk_india_ceta_*`) | UK Department for Business & Trade (GOV.UK) | **Open Government Licence v3.0 (OGL v3.0)** (GOV.UK default unless noted) | Crown copyright attribution required; original legal text must remain authoritative | `source_url`, `local_path`, `sha256_hash`, `retrieved_at` (`published_at` `NULL` on 16/17 rows!) |
| **UK HMRC Trade Tariff API v2 (`GB` & `XI`)** | UK HMRC | **Open Government Licence v3.0** (`hub.trade-tariff.service.gov.uk`) | Public JSON:API (`30 rpm` limit configured); distinguish `GB` vs `XI` jurisdictions | `source_url`, `last_document_hash`, `retrieved_at`, `jurisdiction` (`GB`/`XI`) |
| **USITC HTSUS & eCFR / Federal Register / Census Schedule B** | USITC, OFR/BIS, US Census Bureau | **U.S. Government Public Domain (`17 U.S.C. § 105`)** | No copyright restriction; `USITC HTS` is **Import-only** (must not conflate with BIS CCL / Schedule B exports) | `source_url`, `source_version`, `retrieved_at`, `data_quality_tag` |
| **WCO HS 2022 Nomenclature & 2022–2028 Correlations** | World Customs Organization (WCO) | **WCO Copyright / Subscription-Restricted (`AUTHENTICATION_REQUIRED`)** | TradeTools & full HS books require subscription; PC1 did **not** scrape restricted pages (`0` scraped rows; `171` public correlation mappings loaded) | `dataset_registry.acquisition_status = AUTHENTICATION_REQUIRED` |
| **WTO AllRTAs & ePing / ITC Rules of Origin Facilitator** | WTO / ITC | **WTO / ITC Public Information Terms** (Attribution required; non-commercial/informational reference) | ITC Facilitator has no bulk public API; `WTO_AllRTAs.xlsx` updated ad hoc and explicitly requires national customs cross-check | `source_url`, `WTO_AllRTAs.xlsx`, `retrieved_at` |
| **UNESCAP APTA Treaty Bundle** | UNESCAP / APTA | **United Nations Public Documents** | Attribution to UNESCAP / APTA Participating States; `13/34` PSR rules flagged `CANNOT_PARSE_MANUAL_REVIEW` | `local_path`, `source_document`, `verification_status` |
| **India ICEGATE / CBIC / DGFT** | CBIC / DGFT (Gov. of India) | **Government of India Public Portal Terms** | Strictly respect CAPTCHA/WAF limits (`6 rpm` configured); `www.cbic.gov.in` failed on TLS local issuer error (`FAILED`) | `data_sources.error_details` truthfully logs SSL failure |
| **China GACC / MOF / MOFCOM** | PRC GACC / MOF / MOFCOM | **PRC Government Public Portal Terms** | Portal timeouts (`25s`), HTTP `502`, geo/WAF blocks (`BLOCKED_OR_RESTRICTED`); `0` CN tariff rows fabricated | `data_sources.status = BLOCKED_OR_RESTRICTED` |
| **Figshare Disassembly BOMs (95 Products)** (`doi:10.6084/m9.figshare.12513695`) | Research authors (Scientific Data / Nature) | **CC0 / CC BY 4.0** (Open Research Dataset) | Attribution stored; contains physical mass/hierarchy only — no supplier origin or customs price | `source_dataset`, `verification_status = OFFICIAL_RESEARCH_DATASET` |
| **HuggingFace Electronics Supply Chain (791 Components)** (`mdnh/electronic-components-supply-chain`) | `mdnh` (via Octopart / Nexar source data) | **CC BY 4.0** (`attribution` column stored) + **Underlying Nexar/Octopart Terms** | Upstream Octopart/Nexar API terms restrict certain commercial redistribution; manufacturer country != legal CoO | `catalog_components.attribution`, `source_dataset` |
| **GitHub PCB BOM Library** (`Chiragb16/PCB-BOM-LIBRARY`) | Open-source hardware contributors | **Open-Source Repository Terms** | Illustrative schematic BOMs; unit price & legal CoO absent | `verification_status = OPEN_SOURCE_HARDWARE_BOM` |
| **ECB / Frankfurter FX Reference API** | European Central Bank / Frankfurter | **Public ECB Reference Rates** | Attribution to ECB; currently missing registration in `data_sources` | `currency_rates.source_name`, `source_url`, `rate_date`, `retrieved_at` |

---

## 2. Reference Ontology Licenses

| Standard | License | Commercial & Academic Compatibility | Attribution Requirement |
|---|---|---|---|
| **IOF Supply Chain Ontology (`IOF-SCO`)** | **MIT License** | Fully permissive | Retain MIT copyright notice (`OAGi / IOF`) |
| **PMD Logistics Ontology (`PMD-LOG`)** | **Permissive Open Ontology License (Apache/MIT/CC-BY family per PMD)** | Compatible for mapping/extension | Verify exact repo tag version & cite PMD if imported |
| **UN/CEFACT Web Vocabulary (`vocabulary-uncefact`)** | **UN Open Publication / CCL Terms** | Free implementation & mapping | Attribute UN/CEFACT Core Component Library |
| **WCO Data Model** | **WCO Reference Standard** | Free structural alignment for customs compliance software | Distinguish TradeLens extensions from official WCO element IDs |
| **W3C `PROV-O` & `SKOS`** | **W3C Software and Document License** | Fully permissive royalty-free standard | Standard W3C namespace attribution (`http://www.w3.org/ns/prov#`) |

---

## 3. Observed Provenance Gaps in PC1 (Must Fix Under `tradelens-provenance`)

1. **Unrecorded Historical Acquisitions:** `source_retrieval_logs` has **`0` rows**, meaning historical crawl runs (`timestamps`, `HTTP errors`, `changed hashes`) are lost whenever `data_sources` overwrites `last_attempted_at`.
2. **Unrecorded Tariff Mutations:** `tariff_change_logs` has **`0` rows**, even though historical versioning was a primary design goal.
3. **Missing Document Metadata:** `legal_documents` lacks `published_at` on `31/32` rows and misses `sha256_hash` and `page_count` on manually/earlier-seeded rows (like `wto_all_rtas_xlsx` and `ceta_annex3a`).
4. **Enrichment Provenance Stored as Unindexed Strings:** User-edited BOM cells store audit metadata inside `bom_components.enrichment_provenance_json` (`TEXT` string) rather than typed `PROV-O` activity nodes.
5. **Dual-Engine Sync Gap:** `dataset_registry` marks `india_icegate_cbic` as `AVAILABLE` while `data_sources` marks `india_dgft_cbic_docs` as `FAILED`, lacking unified provenance lineage reconciliation.
