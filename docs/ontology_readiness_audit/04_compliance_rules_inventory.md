# 04 — Compliance Rules, Logic & Outcome Audit

> **Scope:** Audit of `backend/app/compliance/eligibility_service.py`, `origin_rule_engine.py`, `rvc_calculator.py`, `tariff_shift_checker.py`, `bom_validation_engine.py`, stored `origin_rules` (`287` rows), `agreements` (`2` rows), `compliance_analyses` (`41` rows), and backend tests in `backend/tests/`.

## 1. Deterministic Calculation Mechanisms Implemented vs. Legal Data Coverage

| Rule / Mechanism | Code Implementation Status | Authoritative Legal Dataset Status | Verified Legal Source Status | Unit / Integration Test Coverage | Known Limitations & Semantic Gaps |
|---|---|---|---|---|---|
| **`BUILD_DOWN` RVC** | **Implemented** (`rvc_calculator.py`, `(V - VNM) / V * 100`) | Loaded (`9` rules explicit `BUILD_DOWN`, `+` CETA default `40%`, **plus `10` suspicious `<25%` Ch.71 rules**) | Derived from `uk_india_ceta_annex3a` PDF (`4` verified, others require review) | Covered (`test_compliance_engine.py`, `test_bom_enrichment_and_rvc.py`) | Extracts such as `3.5%`, `6.0%`, `7.0%`, `1.5%` in HS Ch. `7113/7114/7118` appear misparsed as `BUILD_DOWN` RVC thresholds during Annex 3A regex parsing. |
| **`BUILD_UP` RVC** | **Implemented** (`rvc_calculator.py`, `VOM / V * 100`) | `0` DB rows specify `BUILD_UP` | Ready in code if future FTA uses `BUILD_UP` | Covered (`test_bom_enrichment_and_rvc.py`) | None directly in SQL rules yet. |
| **`NET_COST` RVC** | **Implemented** (`rvc_calculator.py`, `(NC - VNM) / NC * 100`) | `0` DB rows specify `NET_COST` | Used in USMCA/NAFTA-style rules (out of current 2-FTA set) | Tested parametrically | Expects `final_product_value` / `ex_works_price` scalar; lacks separate overhead/excluded-cost breakdown table. |
| **`MAX_NOM`** | **Implemented** (`rvc_calculator.py`, `VNM / V * 100 <= threshold`) | Loaded (`1` `APTA_PSA` rule at `55%`, plus agreement default `55.0%`) | `APTA_Rule_4` / UNESCAP APTA PDF (`OFFICIAL_DOCUMENT`) | Covered | Properly distinguishes `<= threshold` (max non-originating) from `>= threshold` (min regional content). |
| **`EX_WORKS` / `EXW` RVC** | **Implemented** (`rvc_calculator.py`, maps to Build-Down over `ex_works_price` with `VNM` from `customs_value` or line cost) | Loaded (`184` CETA rules: `40.0% EX_WORKS` or alternatives) | `uk_india_ceta_annex3a` (`5 HUMAN_VERIFIED`, `179 EXTRACTED_REQUIRES_REVIEW`) | Covered (`test_compliance_engine.py`, `test_user_bom_validation.py`) | Uses normalized line costs converted via `currency_rates`; blocks when `ex_works_price` is missing (`INSUFFICIENT_DATA`). |
| **`CC` (Chapter Shift)** | **Implemented** (`tariff_shift_checker.py`, 2-digit HS diff) | Loaded (`35` `CC` single rules in CETA) | `uk_india_ceta_annex3a` (`EXTRACTED_REQUIRES_REVIEW`) | Covered (`test_compliance_engine.py`) | Does not verify HS 2022 vs HS 2028 correlation if component uses a different HS version. |
| **`CTH` (Heading Shift)** | **Implemented** (`tariff_shift_checker.py`, 4-digit HS diff) | Loaded (`20` APTA + `103` CETA single/alt/combo rules) | APTA & CETA PDFs (`3 HUMAN_VERIFIED`, rest `EXTRACTED_REQUIRES_REVIEW`) | Covered | Ignores "except from heading X" legal exclusions captured only as unparsed prose in `exceptions_and_tolerances`. |
| **`CTSH` (Subheading Shift)** | **Implemented** (`tariff_shift_checker.py`, 6-digit HS diff) | Loaded (`92` CETA single/alt/combo rules) | `uk_india_ceta_annex3a` (`3 HUMAN_VERIFIED`, `89 EXTRACTED_REQUIRES_REVIEW`) | Covered | Same missing exception-clause AST limitation as `CTH`. |
| **`WO` (Wholly Obtained)** | **Implemented** (`origin_rule_engine.py` lines 48–85) | Loaded (`8` `UK_INDIA_CETA` rules) | `uk_india_ceta_annex3a` (`EXTRACTED_REQUIRES_REVIEW`) | Covered | Strictly blocks on any `UNKNOWN` component (`INSUFFICIENT_DATA`) and fails on any `NON_ORIGINATING` (`NOT_ELIGIBLE`). |
| **`SPECIFIC_PROCESS`** | **Partial** (`origin_rule_engine.py` lines 110–130) | Stored in `specific_manufacturing_process` prose where present | Text only | Minimal | Checks string presence (`observed_processes`); **cannot deterministically validate semantic chemical/industrial transformations**, so flags `REQUIRES_REVIEW`. |
| **`De Minimis` Tolerance** | **Implemented** (`tariff_shift_checker.py` lines 142–160) | `12.5%` on `UK_INDIA_CETA` (`NULL` on `APTA_PSA`) | CETA Chapter 3 | Covered | Value-based only (`non_shifting_value / final_product_value * 100 <= de_minimis_pct`); ignores HS-chapter exclusions and weight-based textile rules. |
| **Cumulation** | **Partial** (`eligibility_service.py` lines 368–376) | Summary prose (`cumulation_notes`); **no structured cumulation rules** | CETA Art. 3.8 & APTA Rule 4 | Tested (`DECLARED` bilateral) | Resolves `DECLARED` / `DECLARED_TEST` components against `selected_agreement.parties`. **Critical Bug:** `APTA_PSA.parties` in DB only stores `["CN", "IN"]`, missing `BD, KR, LA, MN, LK`, preventing full APTA regional cumulation. |
| **Agreement Selection** | **Implemented** (`find_applicable_agreements`, lines 196–208) | `2` agreements (`UK_INDIA_CETA`, `APTA_PSA`) verified across 12 corridors | WTO AllRTAs + GOV.UK | Covered | Correctly returns `NO_APPLICABLE_FTA` for the 8 non-FTA corridors (`US<->*`, `CN<->GB`, etc.). |
| **HS Version Handling** | **Not Wired** (`hs_versions` & `hs_correlations` ignored at runtime) | `2` versions + `171` correlation rows stored | WCO Correlation Table 2022-2028 | Tested at connector level only | `find_origin_rules_for_hs` and `check_tariff_shift` assume all codes are HS 2022 without version resolution. |
| **Missing-Rule Handling** | **Implemented** (`eligibility_service.py` lines 269–309) | Handles absent or `UNPARSED` (`16` rows) PSRs | N/A | Covered | Returns `REQUIRES_HUMAN_REVIEW` rather than fabricating pass/fail, though prompt's distinct `RULE_NOT_FOUND` enum is collapsed into `REQUIRES_HUMAN_REVIEW`. |
| **Evidence Traceability** | **Implemented** (`assessment_evidence`, `citations` JSON) | `60` `assessment_evidence` rows linked to `41` assessments | CETA / APTA PDF citations | Covered | Polymorphic (`source_table` + `source_record_id`); `origin_certificates` currently empty (`0` rows). |

---

## 2. Database Breakdown of `origin_rules` (`287` Total)

| Agreement | Rule Type | Logic | Tariff Shift | RVC Method | RVC % | Verification Status | Count |
|---|---|---|---:|---|---:|---|---:|
| `APTA_PSA` | `CTH` | `SINGLE` | `CTH` | — | — | `EXTRACTED_REQUIRES_REVIEW` | `20` |
| `APTA_PSA` | `UNPARSED` | `SINGLE` | — | — | — | `CANNOT_PARSE_MANUAL_REVIEW` | `13` |
| `APTA_PSA` | `RVC` | `SINGLE` | — | `MAX_NOM` | `55.0` | `OFFICIAL_DOCUMENT` | `1` |
| `UK_INDIA_CETA` | `ALTERNATIVE` | `OR` | `CTH` | `EX_WORKS` | `40.0` | `EXTRACTED_REQUIRES_REVIEW` (`41`) / `HUMAN_VERIFIED` (`1`) | `42` |
| `UK_INDIA_CETA` | `ALTERNATIVE` | `OR` | `CTSH` | `EX_WORKS` | `40.0` | `EXTRACTED_REQUIRES_REVIEW` (`30`) / `HUMAN_VERIFIED` (`1`) | `31` |
| `UK_INDIA_CETA` | `ALTERNATIVE` | `OR` | `CTH` | `BUILD_DOWN` | `40.0` | `EXTRACTED_REQUIRES_REVIEW` (`1`) / `HUMAN_VERIFIED` (`1`) | `2` |
| `UK_INDIA_CETA` | `COMBINATION` | `AND` | `CTSH` | `EX_WORKS` | `40.0` | `EXTRACTED_REQUIRES_REVIEW` (`37`) / `HUMAN_VERIFIED` (`2`) | `39` |
| `UK_INDIA_CETA` | `COMBINATION` | `AND` | `CTH` | `EX_WORKS` | `40.0` | `EXTRACTED_REQUIRES_REVIEW` (`29`) / `HUMAN_VERIFIED` (`1`) | `30` |
| `UK_INDIA_CETA` | `COMBINATION` | `AND` | `CTSH` / `CTH` | `BUILD_DOWN` | `1.5–25.0` *(1) | `EXTRACTED_REQUIRES_REVIEW` | `12` |
| `UK_INDIA_CETA` | `CC` | `SINGLE` | `CC` | — | — | `EXTRACTED_REQUIRES_REVIEW` | `35` |
| `UK_INDIA_CETA` | `CTH` | `SINGLE` | `CTH` | — | — | `EXTRACTED_REQUIRES_REVIEW` | `31` |
| `UK_INDIA_CETA` | `CTSH` | `SINGLE` | `CTSH` | — | — | `EXTRACTED_REQUIRES_REVIEW` | `18` |
| `UK_INDIA_CETA` | `WO` | `SINGLE` | — | — | — | `EXTRACTED_REQUIRES_REVIEW` | `8` |
| `UK_INDIA_CETA` | `RVC` | `SINGLE` | — | `BUILD_DOWN` / `EX_WORKS` | `35.0` / `40.0` | `EXTRACTED_REQUIRES_REVIEW` | `2` |
| `UK_INDIA_CETA` | `UNPARSED` | `SINGLE` | — | — | — | `CANNOT_PARSE_MANUAL_REVIEW` | `3` |

*(1) Anomalous Ch. 71 (`7102`, `7103`, `7113`, `7114`, `7118`) rules with extracted thresholds `1.5`, `3.5`, `6.0`, `7.0`, `20.0`, `25.0` stored as `BUILD_DOWN`.*

---

## 3. Stored `compliance_analyses` Outcomes (`41` Evaluations) & Gate Behavior

- **`ELIGIBLE`:** `13`
- **`INSUFFICIENT_DATA`:** `13` (Triggered cleanly by missing costs/origin or `bom_validation_engine.py` strict RED gate in `eligibility_service.py` lines 389–421)
- **`NO_APPLICABLE_FTA`:** `8`
- **`REQUIRES_HUMAN_REVIEW`:** `4` (Triggered when agreement != `IN_FORCE`, rule is `UNPARSED`, rule awaits verification `EXTRACTED_REQUIRES_REVIEW`, or rule not found)
- **`NOT_ELIGIBLE`:** `3`

**Key Outcome Enum Gap:** Code distinguishes `NO_APPLICABLE_FTA`, `INSUFFICIENT_DATA`, `NOT_ELIGIBLE`, `ELIGIBLE`, and `REQUIRES_HUMAN_REVIEW`, **but lacks a separate `RULE_NOT_FOUND` outcome** (currently collapsed into `REQUIRES_HUMAN_REVIEW`).
