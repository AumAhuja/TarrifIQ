# 03 — Neo4j Knowledge Graph & Fallback Graph Inventory

> **Runtime Finding:** Local PC1 operates with `neo4j_connected: false` (`NEO4J_ENABLED` falls back cleanly to file-backed JSON storage via `backend/app/knowledge_graph/neo4j_client.py`). The `neo4j:5.25-community` container defined in `docker-compose.yml` is offline on host. All active graph reads and writes inspect **`backend/data/graph_fallback.json`**, populated by `backend/app/knowledge_graph/graph_builder.py` (`rebuild_knowledge_graph()`).

## 1. Graph Infrastructure & Constraints Audit

- **Graph Client:** `Neo4jClient` (`backend/app/knowledge_graph/neo4j_client.py`)
- **Total Stored Nodes:** `4,092` (across `13` labels)
- **Total Stored Relationships:** `5,522` (across `13` relationship types)
- **Neo4j Constraints & Indexes in Code:** **ZERO (`0`)**. `neo4j_client.py` executes `MERGE (n:{label} {{node_id: $node_id}}) SET n += $props` without any `CREATE CONSTRAINT FOR (n:...) REQUIRE n.node_id IS UNIQUE` or composite indexes, which risks full label scans when scaled in Neo4j 5.25.
- **Data Truncation & Sync Bugs Observed in `graph_builder.py`:**
  1. `TariffRate` nodes are capped (`617` in graph vs `11,583` in SQLite) because `graph_builder.py` only syncs non-US tariffs plus `120` US tariffs matching active BOM HS prefixes.
  2. `RulesOfOrigin` nodes include only `57` of `287` SQL `origin_rules`.
  3. **9 Dangling `APPLIES_RULE` Edges:** Because `ComplianceAssessment` nodes reference `rule_applied_id` values whose `OriginRule` wasn't synced into the `57`-node subset, `9` `ComplianceAssessment -[APPLIES_RULE]-> ?` edges point to missing targets!
  4. **Entity Inflation on `Country` (`18` nodes vs `4` tracked countries):** `graph_builder.py` emits nodes from heterogeneous ID formats (`country:IN` vs `country:China` vs component partner origin strings) rather than normalizing solely via ISO-2.
  5. **Per-Component `Supplier` Duplication (`164` nodes vs `92` SQL suppliers):** `Supplier` nodes are minted directly from `bom_components` string values without joining `suppliers` table (`92` rows) or deduplicating by legal entity.
  6. **Zero SQL Backing for `ManufacturingProcess`:** `34` graph nodes exist from freetext `bom_components.manufacturing_process`, while SQL `manufacturing_processes` has `0` rows.
  7. **Omitted Domains:** `regulatory_requirements` (`43`), `export_control_items` (`10,384`), `hs_correlations` (`171`), and `tariff_commitments` (`12,205`) have **zero** Neo4j representation.

---

## 2. Node Labels Inventory & Candidate Ontology Mapping

| Existing Neo4j Label | Count | Existing Properties | Semantic Meaning in PC1 | Candidate Ontology Class (`UN/CEFACT` / `WCO` / `IOF-SCO` / `PROV-O` / `TradeLens`) | Mapping Confidence |
|---|---:|---|---|---|---|
| `Country` | `18` | `node_id`, `iso2`, `name`, `authority` | Sovereign country or partner origin string (inconsistently keyed) | `unece:Country` / `wco:Country` / `tl-geo:CustomsTerritory` (to separate `GB` vs `XI`) | Medium (needs ISO deduplication & `GB`/`XI` split) |
| `TradeAgreement` | `2` | `node_id`, `name`, `short_name`, `agreement_type`, `status`, `entry_into_force` | International trade treaty (`UK_INDIA_CETA`, `APTA_PSA`) | `tl-fta:TradeAgreement` (subclass of legal instrument; minimal match `wco:PreferentialAgreement`) | High (custom class required) |
| `LegalDocument` | `35` | `node_id`, `title`, `type`, `url` | Treaty text PDF/HTML or source document (`35` nodes vs `32` SQL rows due to duplicate `doc:{source_document}` IDs) | `prov:Entity` + `tl-prov:LegalDocument` (`wco:AdditionalDocument` partial) | High |
| `RulesOfOrigin` | `57` | `node_id`, `rule_id`, `hs_prefix`, `rule_type`, `rvc_threshold`, `tariff_shift_level`, `legal_text`, `verification_status` | Product-Specific Origin Rule (only 57/287 synced) | `tl-roo:ProductSpecificOriginRule` (flat; should decompose into rule AST) | High |
| `HSCode` | `572` | `node_id`, `code`, `description` | HS code prefix node (unversioned — mixes 4/6/10-digit strings without `hs_version`) | `skos:Concept` (`tl-hs:HSClassificationCode`) aligned to `wco:CommodityClassification` | Medium (missing `HSVersion` separation) |
| `TariffRate` | `617` | `node_id`, `importing_country`, `exporting_country`, `duty_type`, `duty_scope`, `mfn_rate`, `mfn_rate_text`, `preferential_rate`, `verification_status` | MFN, Preferential, or Export measure snapshot (`617 / 11,583`) | `tl-tariff:TariffRateMeasure` mapped to `wco:DutyTaxFee` / `unece:ApplicableDutyTaxFee` | High |
| `CustomsNotification` | `25` | `node_id`, `number`, `title` | Country customs notification amending duty or procedure (unlinked in fallback JSON! 0 incident edges observed!) | `tl-reg:CustomsNotification` (`prov:Entity`) | High (currently orphaned node) |
| `Product` | `282` | `node_id`, `name`, `hs_code`, `category`, `source`, `is_sample` | Finished manufactured item / trade product (`282` vs `275` SQL rows) | `iof-core:MaterialArtifact` / `wco:GoodsItem` / `unece:TradeProduct` | High |
| `BOM` | `275` | `node_id`, `name`, `hs_code`, `value`, `currency` | Product Bill of Materials version + top-level valuation scalar | `iof-core:InformationContentEntity` (`tl-bom:BillOfMaterials`) | High |
| `Component` | `1,970` | `node_id`, `name`, `hs_code`, `cost`, `currency`, `mass_g`, `origin_status` | Constituent BOM part/material (`bom_components`) | `iof-core:MaterialComponent` + `tl-bom:BOMLineItem` (usage role vs material type conflated) | Medium |
| `Supplier` | `164` | `node_id`, `name`, `country` | Supplier string attached per component (duplicates across BOMs) | `iof-sco:SupplierRole` borne by `iof-core:Organization` / `unece:TradeParty` | Medium (needs entity resolution) |
| `ManufacturingProcess` | `34` | `node_id`, `name` | Free-text processing step on component (`winding`, `assembly`, etc.) | `iof-core:ManufacturingProcess` / `unece:ProductionProcess` | Medium |
| `ComplianceAssessment` | `41` | `node_id`, `route`, `hs_code`, `outcome` | Stored execution output of deterministic FTA eligibility analysis | `tl-comp:ComplianceDecision` + `prov:Activity` / `prov:Entity` | High |

---

## 3. Relationship Types Inventory & Mapping

| Relationship Type | Count | Edge Pattern (`Source -> Target`) | Properties | Semantic Audit & Recommended Ontology Property |
|---|---:|---|---|---|
| `EXPORTS_TO` | `12` | `Country -> Country` | `route` | Represents the 12 directional bilateral corridors (`tl-geo:hasTradeCorridorTo`). Should be reified as a `TradeCorridor` node to hang corridor-level FTA/tariff state cleanly. |
| `PARTY_TO` | `4` | `Country -> TradeAgreement` | — | `tl-fta:isPartyToAgreement` (missing `joined_date` and other 5 APTA parties). |
| `CONTAINS` | `2,027` | `TradeAgreement -> RulesOfOrigin` (`57`), `BOM -> Component` (`1,970`) | `qty`, `cost` (on BOM->Component) | **Polymorphic / Overloaded Label!** Conflates treaty-to-rule legal membership (`tl-fta:definesRule`) with physical/BOM composition (`iof-core:hasComponentPart` / `tl-bom:hasLineItem`). Must split! |
| `APPLIES_TO` | `1,291` | `RulesOfOrigin -> HSCode` (`57`), `TariffRate -> HSCode` (`617`), `TariffRate -> Country` (`617`) | — | **Triple Overloaded!** Uses identical label for HS scope (`tl-core:appliesToHSCode`) and importing country jurisdiction (`tl-tariff:imposedByJurisdiction`). Must split! |
| `SUPPORTS` | `57` | `LegalDocument -> RulesOfOrigin` | `article`, `page` | Good legal provenance link (`tl-prov:legallySupports` / `prov:wasQuotedFrom`). Should also attach to `TariffRate`, `CustomsNotification`, and `TradeAgreement`. |
| `GOVERNED_BY` | `46` | `TariffRate -> TradeAgreement` | — | Links preferential tariff rates to treaty (`tl-tariff:governedByAgreement`). |
| `CLASSIFIED_UNDER` | `1,486` | `Product -> HSCode` (`282`), `Component -> HSCode` (`1,204`) | — | Maps goods to HS codes (`tl-hs:classifiedUnder`), **missing** `hs_confidence`, `hs_version`, `hs_verification_status`, and `hs_human_confirmed` properties! |
| `HAS_BOM` | `275` | `Product -> BOM` | — | `tl-bom:hasBillOfMaterials`. |
| `SUPPLIED_BY` | `164` | `Component -> Supplier` | — | `tl-sc:suppliedBy` (should link `BOMLineItem` or `SupplyLot` to `SupplierRole`). |
| `ORIGINATES_IN` | `55` | `Component -> Country` | — | Non-preferential / declared country of origin (`tl-origin:declaredOriginCountry`); must remain distinct from `QUALIFIES_UNDER` FTA preferential origin! |
| `UNDERGOES` | `34` | `Component -> ManufacturingProcess` | — | `iof-core:participatesInProcess` / `tl-bom:undergoesProcess`. |
| `EVALUATES` | `39` | `ComplianceAssessment -> Product` | — | `tl-comp:evaluatesProduct` (2 assessments lack target `Product` in graph!). |
| `APPLIES_RULE` | `32` | `ComplianceAssessment -> RulesOfOrigin` (`23`), `ComplianceAssessment -> ?` (`9`) | — | `tl-comp:appliedOriginRule`. **9 dangling edges** prove graph sync truncation breaks referential integrity. |

---

## 4. Critical Graph Modeling Recommendations

1. **Disambiguate Overloaded Edge Types:** Split `CONTAINS` (`TradeAgreement->RulesOfOrigin` vs `BOM->Component`) and `APPLIES_TO` (`*->HSCode` vs `*->Country`) before any automated reasoning or GraphRAG Cypher queries are run by PC2.
2. **Eliminate Orphan & Dangling Entities:** Link all `25` `CustomsNotification` nodes (`appliesToHS`, `issuedByCountry`), add missing `LegalClause`, `RegulatoryMeasure`, and `ExportControlClassification` labels, and remove `graph_builder` caps that cause `9` dangling `APPLIES_RULE` edges.
3. **Add `CREATE CONSTRAINT` Definitions:** Explicitly define Neo4j 5.25 uniqueness constraints on `(n:Label {node_id})` and indexes on `(h:HSCode {code})`, `(t:TariffRate {importing_country, hs_code})` inside `neo4j_client.py` initialization.
