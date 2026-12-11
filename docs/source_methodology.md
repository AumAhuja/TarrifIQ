# Official Source Methodology & Integrity Rules

## Per-Country Acquisition Strategy

| Country | Primary Source | Method | Observed Live Behavior | Fallback |
| --- | --- | --- | --- | --- |
| United Kingdom (`GB`) | HMRC Trade Tariff API v2 | Official REST API | Public JSON:API (`search` -> `subheadings`/`commodities`). Returns MFN `103`, Preferential `142` (incl. `IN` 0% from `2026-07-15`), and Export Controls. | Cached official snapshots |
| United States (`US`) | USITC HTS REST API | Official REST API | Public JSON (`/reststop/search`, `/exportList`). Covers US **import** duties only; export controls are separate. | Cached official snapshots |
| India (`IN`) | ICEGATE Trade Guide on Imports | Playwright Browser | Submits CTH + Country of Origin, waits for `Desc_details` AJAX rows, clicks 8-digit tariff item to load `Structure-of-Duty-for-selected-Tariff` (BCD, AIDC, SWS, IGST, notifications, CCRs). | Official CBIC/DGFT CSV/XLSX import |
| China (`CN`) | GACC/MOF National Service Portal (`jckspslPC`) | Playwright Inspection + Document Import | Interactive search is gated by a 4-char image CAPTCHA (`#code` / `请输入验证码`). TradeLens detects the CAPTCHA, refuses to bypass it, marks source `BLOCKED_OR_RESTRICTED`, and provides official schedule CSV/XLSX upload preserving Chinese text. | Official GACC/MOF schedule CSV/XLSX import |
| UK–India CETA | GOV.UK Official Publications | HTML + PDF (PyMuPDF & pdfplumber) | Chapter 2 & 3 pages confirm Agreement entered into force `15 July 2026`. Annex 3A PDF p.26 gives HS `8507` rule `CTH or QVC 40%`; Chapter 3 Art. 3.9 gives `12.5%` tolerance; Art. 3.7 excludes simple assembly. | Manual rule verification queue |

## Non-Negotiable Integrity Policies
1. Missing values are always stored and displayed as `null` / unavailable, never `0%`.
2. Missing FTAs never imply zero duty (`NO_AGREEMENT` -> MFN applies).
3. Simple assembly alone never qualifies as originating (Chapter 3 Art. 3.7(1)(n)).
4. Legal effective dates are stored separately from system retrieval timestamps.
