# 06 — Ontology Comparison & Reference Model Suitability Evaluation

> **Purpose:** Evaluate five candidate semantic standards against TradeLens PC1's actual data inventory (`27` SQL tables, `13` Neo4j labels, `287` PSR rules, `11,583` tariff records, `9` user BOMs + `791` catalog components, `26,238` HS records, `10,384` export controls, `43` regulatory requirements) rather than superficial naming alignment.

---

## 1. Nature & Structural Profile of Reference Models

| Reference Model | Technical Nature | Upper / Semantic Foundation | Governance & License | Primary Domain Scope |
|---|---|---|---|---|
| **1. IOF Supply Chain Ontology (IOF-SCO)** | **OWL 2 DL Ontology** (imports `IOF Core`) | **BFO 2020** (Basic Formal Ontology — realist continuant/occurrent dichotomy) | Industrial Ontologies Foundry / OAGi (**MIT License**) | Manufacturing systems, BOM structure, suppliers, buyers, material transformation processes, production lots |
| **2. PMD Logistics Application Ontology (LOG)** | **OWL Ontology** (Platform MaterialDigital) | **BFO / IOF-Core aligned** | Fraunhofer / Platform MaterialDigital (Open / Permissive academic-industrial license) | Physical logistics, consignments, shipments, packaging, transport movements, logistics actors, Incoterms |
| **3. WCO Data Model (WCO DM v3/v4)** | **Conceptual Framework + Operational UML / XML / JSON Message Standard** (*NOT an OWL/RDF ontology*) | Trade/customs regulatory semantics (ISO/WCO/UN Trade) | World Customs Organization (WCO Member / Reference documentation licensing; customs schema adoption permitted per customs specifications) | Customs declarations, GoodsItem, HS 6-digit + national codes, Country of Origin, Customs Valuation, DutyTaxFee, AdditionalDocument, Licences |
| **4. UN/CEFACT Web Vocabulary (`vocabulary-uncefact` / CCL)** | **RDFS / JSON-LD Web Vocabulary + Core Component Library (CCL)** | Conceptual Core Components Technical Specification (CCTS) — **non-BFO**, lightweight property model | United Nations (UN/CEFACT Open License / Public Specification) | Cross-border trade parties, TradeProduct, TradeDeliveryTerms (Incoterms), CurrencyExchange, TradeLocation, ReferencedDocument, SupplyChainConsignment |
| **5. TradeLens Custom Ontology Extensions (`tl-*`)** | **Modular OWL 2 DL + Neo4j Property Graph Schema Extensions** | Hybrid (`PROV-O` + `SKOS` + selective `IOF-SCO` / `UN/CEFACT` / `WCO` bridge mappings) | Project-owned | FTA treaties, multi-clause RoO/PSR expressions (`WO`, `CC`, `CTH`, `CTSH`, `RVC`, `MaxNOM`), TariffSchedules, StagingCategories, ComplianceDecisions, DataAvailability states |

*(Supporting W3C standards evaluated alongside: **W3C PROV-O** [OWL 2 RL/DL, W3C License] for extraction & assessment provenance, and **W3C SKOS** [RDF/OWL] for versioned HS nomenclature hierarchies & `HS 2022 <-> HS 2028` correlations.)*

---

## 2. Detailed Comparison Against PC1 TradeLens Inventory

### 2.1 IOF Supply Chain Ontology (`IOF-SCO`)
- **Reusable Without Major Changes:** `iof-core:MaterialArtifact`, `iof-core:MaterialComponent`, `iof-core:ManufacturingProcess`, `iof-core:Organization`, `iof-sco:SupplierRole`, `iof-sco:SupplyProcess`. Directly cleans up PC1's disconnected `suppliers` (`92` SQL vs `164` Neo4j per-component nodes) and unpopulated `manufacturing_processes` (`0` SQL vs `34` Neo4j nodes).
- **Requires Mapping:** `boms` -> `iof-core:InformationContentEntity` specifying a product's constituent parts (`iof-core:hasComponentPart` with `quantity` and `mass` qualifiers).
- **Requires Extension:** Component-level `unit_price`, `cost_basis` (`UNIT_X_QTY` vs `LINE_ITEM_TOTAL`), `origin_country_code`, and RoO origin qualification (`ORIGINATING` under Agreement $X$).
- **Outside Scope:** Everything in `tariff_records`, `tariff_commitments`, `agreements`, `origin_rules`, `hs_classifications`, `hs_correlations`, `export_control_items`, `regulatory_requirements`, and `compliance_analyses`.
- **Semantic Conflicts:** IOF-SCO mandates **BFO 2020** axioms (strict `IndependentContinuant` vs `GenericallyDependentContinuant` vs `Role` triples). Importing BFO directly into Neo4j triples the edge hop count (`Component -> bears Role -> realized_in Process`) and slows deterministic compliance & GraphRAG traversals unless kept as an optional OWL validation/documentation layer bridged via lightweight SKOS/RDF mappings.

### 2.2 PMD Logistics Application Ontology (`PMD-LOG`)
- **Reusable / Mappable Concepts:** Actor roles (`Carrier`, `Consignor`, `Consignee`), physical transport packaging/handling events, delivery terms/Incoterms conceptual hooks.
- **Outside Scope (~90% of TradeLens):** Does **not** cover customs duty schedules, HS nomenclature revisions, preferential agreements, RVC arithmetic, tariff shifts, or non-tariff regulatory standards.
- **Verdict:** **Out of scope for core Phase 1–3 TradeLens**. Only adopt selectively in Phase 4 if/when shipment tracking, transshipment, or FTA "direct consignment / non-manipulation" transport-leg verification is added to BOM/Compliance.

### 2.3 WCO Data Model (`WCO DM`)
- **Reusable Conceptual Classes (via Semantic Alignment, not OWL Import):** `Declaration` -> `GoodsItem`, `Commodity` (`Classification` 6-digit + national tariff code), `Origin` (non-preferential vs preferential `OriginCriteria`), `CustomsValuation`, `DutyTaxFee` (distinguishing `MFN`, `Preferential`, `VAT/GST`, `TradeRemedy`), `GovernmentAgencyGoodsItem` (import/export controls), `AdditionalDocument` (Certificates of Origin).
- **Requires Extension:** Multi-party FTA treaty metadata (`WTO AllRTAs`), `HS 2022 <-> HS 2028` `ONE_TO_MANY`/`MANY_TO_ONE`/`PARTIAL` correlations, composite RoO boolean logic trees (`(CTSH AND RVC>=40%) OR CTH`), BOM component cost line-item breakdowns (`unit_price * qty`), and deterministic calculation traces (`rvc_result`).
- **Semantic Conflict & Technical Gap:** Because WCO DM is an operational message/UML model (and Customs codes vary across IN ICEGATE, CN GACC, GB/XI HMRC, US HTSUS), it has **no native OWL ontology** and cannot run RDF/DL reasoning directly. Use WCO DM field definitions (`WCO Element IDs`) as **canonical interoperability annotations** on TradeLens's Customs, Tariff, and HS modules.

### 2.4 UN/CEFACT Web Vocabulary (`unece:*` JSON-LD / CCL)
- **Reusable / Mappable Concepts:** `unece:TradeProduct`, `unece:TradeParty`, `unece:Country`, `unece:TradeLocation` (helpful for `GB` vs `XI` customs jurisdiction boundaries), `unece:TradeDeliveryTerms` (formalizing `EXW` vs `FOB` vs `CIF` in `boms`), `unece:CurrencyExchange` (aligning `currency_rates`), `unece:ApplicableDutyTaxFee`, `unece:ReferencedDocument`.
- **Outside Scope:** Detailed BOM engineering sub-assemblies, specific manufacturing process hierarchies, and programmatic RoO rule logic (`BUILD_DOWN`, `MAX_NOM`, `de_minimis` tolerances).
- **Dependency / Conflict Advantage:** Zero BFO ontological baggage! JSON-LD RDFS vocabulary integrates cleanly with REST APIs (FastAPI on PC1) and Neo4j property graphs.

### 2.5 Supporting W3C Standards (`W3C PROV-O` & `W3C SKOS`)
- **`W3C PROV-O`:** Directly solves PC1's provenance requirements across `data_sources`, `dataset_registry`, `legal_documents`, `tariff_records`, `bom_components.enrichment_provenance_json`, and `compliance_analyses` (`prov:Entity`, `prov:Activity`, `prov:Agent`, `prov:wasDerivedFrom`, `prov:wasGeneratedBy`).
- **`W3C SKOS`:** Ideal lightweight standard for `hs_versions` (`skos:ConceptScheme`), `hs_classifications` (`skos:Concept` with `skos:broader` hierarchy Chapter -> Heading -> Subheading -> National Tariff Line), and `hs_correlations` (`skos:exactMatch`, `skos:narrowMatch`, `skos:broadMatch`, `skos:relatedMatch` with partial flags).

---

## 3. Suitability Scorecard Matrix

| Criterion | IOF-SCO | PMD-LOG | WCO Data Model | UN/CEFACT Web Vocab | TradeLens Modular Extensions + W3C (`PROV-O`/`SKOS`) |
|---|---|---|---|---|---|
| **Tariff & Trade Remedies Coverage** | None | None | Strong (Schema) | Moderate | **Full** |
| **HS Nomenclature & Version Crosswalk** | None | None | Strong (Classification) | Weak | **Full** (via `SKOS`) |
| **FTA & Composite Rules of Origin** | None | None | Minimal (Codes only) | None | **Full** (Only candidate capable) |
| **BOM, Component Cost & Mfg Process** | **Strong** | Weak | None | Weak | **Full** (mapped to `IOF-SCO`) |
| **Customs Valuation & Incoterms** | None | Moderate | **Strong** | **Strong** | **Full** (mapped to `UN/CEFACT` / `WCO`) |
| **Audit, Provenance & Unverified State** | Weak | Weak | Weak | Weak | **Full** (via `PROV-O`) |
| **Formalism Type** | OWL 2 DL (BFO) | OWL (BFO) | Operational UML/XML | RDFS / JSON-LD | Modular OWL 2 DL + Neo4j LPG + JSON-LD |
| **Disruption to PC1 if Adopted Raw** | High (BFO rewrite) | High | Moderate | Low | **Minimal** (Incremental bridge) |
