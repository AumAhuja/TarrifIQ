# TradeLens Data Dictionary

## Unified Tariff Record (`tariff_records`)
| Field | Type | Semantics |
| --- | --- | --- |
| `record_id` | UUID string | Unique immutable snapshot identifier |
| `importing_country` | ISO-2 string | Destination customs territory (`IN`, `CN`, `GB`, `US`) |
| `exporting_country` | ISO-2 string / null | Dispatching country |
| `country_of_origin` | ISO-2 string / null | Origin claimed or queried |
| `hs_code` | String (4–10 digits) | Normalized digits preserving leading zeros |
| `hs_nomenclature_version` | String | e.g., `UK Global Tariff (HS 2022)`, `US HTS` |
| `product_description` | Text | English product description |
| `raw_product_description` | Text / null | Original non-English description (e.g., Chinese) |
| `duty_type` | Enum string | `MFN_DUTY`, `PREFERENTIAL_DUTY`, `ANTI_DUMPING_DUTY`, `COUNTERVAILING_DUTY`, `SAFEGUARD_DUTY`, `OTHER_CHARGE` |
| `duty_scope` | Enum string | `IMPORT` or `EXPORT` |
| `tariff_basis` | Enum string | `APPLIED`, `BOUND`, or `COMMITMENT` |
| `mfn_rate` | Float / null | Numeric ad-valorem % (`null` = unknown, NEVER zero-filled) |
| `preferential_rate` | Float / null | Numeric preferential % (`null` = none/unknown) |
| `additional_duties_or_measures` | JSON array | Structured SWS, AIDC, IGST, Section 301, suspensions, notifications |
| `agreement_id` | String / null | Foreign identifier of applicable FTA (e.g. `UK_INDIA_CETA`) |
| `effective_from` / `effective_to` | ISO date string / null | Legal effective period stated by official source |
| `retrieved_at` | UTC Timestamp | Exact retrieval timestamp |
| `source_name`, `source_url`, `source_document`, `source_version` | Strings | Full legal provenance |
| `verification_status` | Enum string | `VERIFIED_LIVE`, `CACHED_OFFICIAL`, `MANUALLY_IMPORTED`, `UNVERIFIED_EXTRACTION` |
| `is_current` | Boolean | `true` for active snapshot; `false` for archived historical snapshots |
