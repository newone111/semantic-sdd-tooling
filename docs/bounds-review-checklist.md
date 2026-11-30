# SME Bounds Review Checklist

**File:** `template-filling-pipeline/app/v4/validation/bounds_config.yaml`
**Status:** Draft

## Instructions for SME
Review each bound below. For each:
1. Mark ✓ if acceptable, ✗ if needs adjustment
2. Note correct value in "SME Value" column
3. Add edge cases or examples in "Notes"

## Bounds Table

| # | Field Type | Bound | Current Value | SME Value | Notes |
|---|---|---|---|---|---|
| 1 | area | min_sqm | 1 | | |
| 2 | area | max_sqm | 1,000,000 | | Max plot size in Israeli real estate? |
| 3 | amount | min_ils | 1 | | |
| 4 | amount | max_ils | 1,000,000,000,000 | | Realistic max for contracts? |
| 5 | amount (tabu) | max_ils | 500,000,000 | | Tabu (land registry) max? |
| 6 | amount (contract) | max_ils | 100,000,000,000 | | Contract max? |
| 7 | percentage | min | 0 | | |
| 8 | percentage | max | 100 | | |
| 9 | date | min_year | 1900 | | Earliest document year? |
| 10 | date | max_year | 2100 | | Latest document year? |
| 11 | id_tz | pattern | ^\d{9}$ | | Israeli ID — always 9 digits? |
| 12 | id_hp | pattern | ^\d{9}$ | | Company number — always 9 digits? |
| 13 | parcel_gush | pattern | ^\d{1,6}$ | | Gush number range? |
| 14 | parcel_helka | pattern | ^\d{1,6}$ | | Helka number range? |
| 15 | name_hebrew | pattern | ^[\u0590-\u05FF\s']+$ | | Only Hebrew chars + space + apostrophe? |

## Missing Bounds to Consider
- Email pattern
- Phone number pattern (Israeli: 05X-XXXXXXX)
- ILS currency format (₪X,XXX.XX)
- Street address pattern
- File number / תיק pattern

## SMEs to Engage
- [ ] Legal document expert (contracts, Tabu)
- [ ] Real-estate domain expert
- [ ] Hebrew NLP / OCR specialist
