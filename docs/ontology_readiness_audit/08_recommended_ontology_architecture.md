# 08 — Recommended Modular Ontology Architecture

> **Guiding Architectural Principle:** Do **not** replace TradeLens's working PostgreSQL/SQLite persistence or deterministic Python compliance engine (`rvc_calculator.py`, `tariff_shift_checker.py`, `origin_rule_engine.py`) with slow BFO-based OWL Description Logic reasoners at request time. Instead, adopt a **Modular Hybrid Ontology & Property Graph Architecture** backed by lightweight **W3C (`SKOS`, `PROV-O`)**, **UN/CEFACT**, **WCO Data Model**, and selective **IOF-SCO** bridge mappings, paired with **TradeLens-owned customs/FTA/RoO modules** serialized simultaneously as:
> 1. **Formal OWL 2 DL / Turtle (`*.ttl`) + SHACL validation shapes** (governance, AI/RAG schema grounding on PC2, semantic alignment), and
> 2. **Clean Neo4j 5.25 Labeled Property Graph (`node_id` / URI-keyed)** (fast multi-hop GraphRAG and explainable audit queries).

---

## 1. Standards Adoption Strategy (Import vs. Map vs. Custom-Owned)

| External Standard | Decision | Rationale |
|---|---|---|
| **W3C `PROV-O` + `DCTERMS`** | **Direct Lightweight Import / Core Backbone** | Zero semantic conflicts; natively models document checksums, retrieval timestamps (`retrieved_at`), legal `published_at`, extraction activities (`PyMuPDF` vs `LLM` vs `Human`), and `ComplianceDecision` lineage. |
| **W3C `SKOS`** | **Direct Import for Nomenclature** | Ideal for hierarchical 2/4/6-digit HS `ConceptScheme` (`HS_2022`, `HS_2028`) and `exactMatch`/`narrowMatch`/`broadMatch`/`relatedMatch` correlation tables (`171` rows). |
| **IOF Supply Chain Ontology (`IOF-SCO`)** | **Selective Concept Alignment (`rdfs:subClassOf` / `owl:equivalentClass` in external mapping file)** | Reuse `MaterialArtifact`, `MaterialComponent`, `ManufacturingProcess`, `SupplierRole`, `Organization` semantics to fix `suppliers` & `manufacturing_processes` schema gaps, **without** importing heavyweight BFO axiomatics into Neo4j runtime. |
| **UN/CEFACT Web Vocabulary (`unece:*`)** | **Selective Property/Class Reuse & JSON-LD Bridge** | Directly aligns `TradeDeliveryTerms` (Incoterms `EXW`/`FOB`), `CurrencyExchange`, `Country`, `TradeLocation` (`GB` vs `XI`), and `ReferencedDocument`. |
| **WCO Data Model (`WCO DM`)** | **Schema & Identifier Mapping (`skos:closeMatch` / WCO ID annotations)** | Conceptual/UML customs standard (not OWL). Provides authoritative customs terminology for `CommodityClassification`, `DutyTaxFee`, `OriginCriteria`, and `CustomsValuation`. |
| **PMD Logistics Ontology (`PMD-LOG`)** | **Deferred to Future Phase 4 (Shipments/Transport)** | Out of scope for PC1–PC3 tariff/BOM compliance; only map `Consignment` / `TransportMovement` later if FTA direct-transport rules require logistics tracking. |
| **TradeLens Domain Extensions (`tl-*`)** | **Project-Owned Custom Modules (Core Competitive IP)** | Only TradeLens models FTA Treaty Structures, Tariff Commitment Staging, Composite Origin Rule ASTs (`AND`/`OR`/`Exception`), Data Availability States (`MISSING`, `BLOCKED`, `RULE_NOT_FOUND`), and Compliance Decisions. |

---

## 2. Modular Architecture Diagram (11 Ontology Modules)

```mermaid
flowchart TB
    subgraph Foundation["Foundational & Provenance Layer"]
        CORE["tradelens-core<br/>(Identifiers, TemporalValidity, VerificationStatus)"]
        PROV["tradelens-provenance<br/>(W3C PROV-O: SourceDocument, LegalClause,<br/>AcquisitionAttempt, ExtractedAssertion)"]
    end

    subgraph TradeIdentity["Classification, Geography & Supply Chain"]
        GEO["tradelens-geo<br/>(Country ISO-2, CustomsTerritory GB vs XI,<br/>TradeCorridor 12 Routes)"]
        HS["tradelens-hs<br/>(W3C SKOS ConceptScheme: HS_2022 / HS_2028,<br/>NationalTariffLine, HSCorrelation 1:1 / 1:N / Partial)"]
        BOM["tradelens-bom & SupplyChain<br/>(IOF-SCO aligned: Product, BOM, BOMLineItem,<br/>CatalogComponent, Organization, SupplierRole, MfgProcess)"]
        VAL["tradelens-valuation<br/>(UN/CEFACT TradeDeliveryTerms: EXW/FOB,<br/>CurrencyExchange ECB/Frankfurter)"]
    end

    subgraph NormativeLaw["Customs, Treaties & Regulatory Law"]
        TAR["tradelens-tariff<br/>(WCO DutyTaxFee: MFN, Preferential, ADD/CVD,<br/>ExportDuty, TariffCommitment Staging)"]
        FTA["tradelens-fta<br/>(TradeAgreement, TreatyParticipation,<br/>Coverage, Effective/Signed Status)"]
        ROO["tradelens-roo<br/>(PSR AST: AllOf/AnyOf, WO, CTC [CC/CTH/CTSH],<br/>RVC [BD/BU/NC/MaxNOM/EXW], DeMinimis, Cumulation, Exception)"]
        REG["tradelens-regulatory<br/>(RegulatoryMeasure, ExportControlItem ECCN/SchedB,<br/>CustomsNotification, CertificationReq)"]
    end

    subgraph Decision["Deterministic & AI Compliance Engine"]
        COMP["tradelens-compliance<br/>(ComplianceDecision, CriterionResult,<br/>DataAvailabilityGate, EvidenceLink)"]
    end

    PROV --> FTA & TAR & ROO & REG & BOM
    GEO --> FTA & TAR & REG & COMP
    HS --> TAR & ROO & REG & BOM & COMP
    BOM --> VAL --> COMP
    FTA --> ROO --> COMP
    TAR --> COMP
    REG --> COMP
```

---

## 3. Module Specification Summary

1. **`tradelens-core`:** Shared enums (`DataAvailabilityStatus`: `AVAILABLE`, `NOT_FOUND`, `SOURCE_UNAVAILABLE`, `BLOCKED_OR_RESTRICTED`, `UNVERIFIED`), `TemporalInterval` (`effective_from`, `effective_to` distinct from `published_at` and `retrieved_at`).
2. **`tradelens-provenance` (`W3C PROV-O`):** `SourceDocument` -> `DocumentChunk` (for PC2 RAG!) -> `LegalClause` (`article`, `annex`, `page`, `sha256_hash`); `AcquisitionActivity` (logs fetch attempts currently missing from empty `source_retrieval_logs`); `OriginCertificate`.
3. **`tradelens-geo`:** `SovereignCountry` (`IN`, `CN`, `GB`, `US` + treaty partners `BD`, `KR`, `LA`, `MN`, `LK`) separate from `CustomsTerritory` (`GB`, `XI`, `IN`, `CN`, `US`) and reified `TradeCorridor` (the 12 directional edges).
4. **`tradelens-hs` (`W3C SKOS`):** `HSVersion` (`HS_2022`, `HS_2028`), `InternationalHSCode` (`2/4/6-digit`), `NationalTariffLine` (`8/10-digit` IN/CN/GB/XI/US), `HSCorrelation` (`ONE_TO_ONE`, `ONE_TO_MANY`, `MANY_TO_ONE`, `PARTIAL`), and `HSClassificationAssignment` (confidence, source, human confirmation).
5. **`tradelens-bom` (`IOF-SCO` aligned):** `Product`, `BillOfMaterials`, `BOMLineItem` (usage qty, line cost, `cost_basis`), `CatalogComponent` (MPN, `hf_electronics`), `LegalOrganization` (`SupplierRole` & `ManufacturerRole` deduplicated), `ManufacturingProcess` (`is_simple_assembly` flag).
6. **`tradelens-valuation` (`UN/CEFACT`):** `CustomsValuationBasis` (`EXW`, `FOB`, `CIF`, `CUSTOMS_VALUE`), `CurrencyExchangeSnapshot` (`ECB/Frankfurter`).
7. **`tradelens-tariff` (`WCO DM` aligned):** `CustomsDutyMeasure` (`MFN`, `PREFERENTIAL`, `ADD`, `CVD`, `SAFEGUARD`, `EXPORT_DUTY`), `PreferentialTariffCommitment` (staging category, base rate, annual phase-down rate).
8. **`tradelens-fta`:** `TradeAgreement` (`BILATERAL_FTA`, `REGIONAL_PTA`), `TreatyParticipation` (country + joined date + ratification status — fixes APTA's missing 5 members).
9. **`tradelens-roo`:** Composite Rule AST (`CompositeRule [AND | OR]` -> `TariffShiftCriterion` / `RVCCriterion [method, threshold]` / `WhollyObtainedCriterion` / `ProcessCriterion`), `ExceptionClause`, `DeMinimisRule` (value or weight, HS exclusions), `CumulationRule` (bilateral vs diagonal/regional).
10. **`tradelens-regulatory`:** `RegulatoryRequirement` (`jurisdiction`), `ExportControlClassification` (`ECCN`, `ScheduleB`), `CustomsNotification`, linked via `appliesToHSCode` and `imposedByTerritory`.
11. **`tradelens-compliance`:** `ComplianceDecision` outputting all 6 canonical outcomes (`ELIGIBLE`, `NOT_ELIGIBLE`, `INSUFFICIENT_DATA`, `RULE_NOT_FOUND`, `HUMAN_REVIEW_REQUIRED`, `NO_APPLICABLE_FTA`), `ComponentOriginQualification` (scoped strictly per `agreement_id`), and `MissingDataFinding`.

---

## 4. Phased Implementation Plan (Zero Disruption to PC1)

| Phase | Target Deliverable | Key Engineering Actions | Impact on Existing PC1 Runtime |
|---|---|---|---|
| **Phase 1: Graph Integrity & Ontology Authoring (Low Risk)** | Canonical `ontology/*.ttl` (Modular OWL/SKOS/PROV-O specs) + Neo4j `CREATE CONSTRAINT` + `graph_builder.py` cleanup | Fix overloaded `CONTAINS`/`APPLIES_TO` edges in `graph_builder.py`; fix the `9` dangling `APPLIES_RULE` edges; merge duplicate `Country` (`18 -> 4+partners`) and `LegalDocument` (`35 -> 32`) nodes; sync all `287` `OriginRules` and `25` `CustomsNotification` edges. | **Zero breaking changes** to FastAPI JSON APIs or SQLite/PostgreSQL calculation logic. |
| **Phase 2: Relational & Compliance Precision** | Schema upgrades (Alembic) + Rule AST & HS Correlation wiring | Add FK between `bom_components` -> `suppliers` & `manufacturing_processes`; complete `APTA_PSA` `agreement_parties` (`7` states); add `RULE_NOT_FOUND` distinct compliance outcome; wire `hs_correlations` (`HS_2022 <-> HS_2028`) into `find_origin_rules_for_hs`; fix Annex 3A Chapter 71 regex rules and re-parse unparsed PSRs. | Deterministic RVC & Tariff-Shift calculators keep identical core signatures; backward-compatible API responses. |
| **Phase 3: Regulatory Graph + PC2 Hybrid RAG Bridge** | Neo4j Regulatory/Export Control Subgraph + `LegalClause` Chunk URIs | Sync `regulatory_requirements` (`43`), `export_control_items` (`10,384`), and `tariff_commitments` (`12,205`) into Neo4j; expose stable ontology IRIs (`/ontology/nodes/{uri}`) so PC2 `pgvector` chunks anchor directly to verified Neo4j nodes & PostgreSQL primary keys. | Enables PC2 LangGraph agents to traverse GraphRAG + SQL + deterministic tools safely without duplicating compliance math. |
| **Phase 4: Logistics & Consignment (Optional)** | `tradelens-logistics` mapped to `PMD-LOG` / `UN/CEFACT` | Add `Shipment` / `TransportRoute` entities to verify FTA direct-consignment and third-country non-manipulation rules. | Additive module only. |
