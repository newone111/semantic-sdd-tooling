# Form Filling Implementation - Analysis & Fix Plan

**Date:** 2026-04-12
**Status:** In Progress
**Template:** fixed_דו״ח אפס בנקאי - תבנית א_FIXED.docx

---

## 1. Template Analysis

### 1.1 Placeholder Summary

- **Total Placeholders:** 122
- **Categories:** 10 (ממשל, פרויקט, פיננסים, בקרת, שוק, שם, etc.)
- **Special Constructs:** #each loops, indexed arrays

### 1.2 Structural Issues Found

| Issue              | Count | Severity  | Description                                |
| ------------------ | ----- | --------- | ------------------------------------------ | ---------------------- |
| Split Placeholders | 2     | 🔴 High   | `{{` followed by `</w:t>` - text run split |
| Nested Braces      | 2     | 🔴 High   | `{{...{{...}}}}` - breaks parser           |
| Loop Constructs    | 2     | 🟡 Medium | `#each`/`/each` need special handling      |
| Table Syntax       | 1     | 🟡 Medium | `{{                                        | }}` inside placeholder |

### 1.3 Specific Problematic Patterns

```
Pattern 1: {{מזהה חלקה {{| }} }}
- Nested braces with table syntax
- Location: Loop iteration placeholder

Pattern 2: {{נוהג שוק/הנחיותקריטי...{{פיננסים ריבית...}}
- Two placeholders merged due to XML corruption
- Contains nested braces

Pattern 3: {{#each <נתיב מערך>}} and {{#each השוואה שוק עסקאות}}
- Loop constructs without array data binding
- docxtemplater requires proper array syntax
```

---

## 2. Implementation Analysis

### 2.1 Current Pipeline

```
┌─────────────────────────────────────────────────────────────────────┐
│  Stage 0: Template Scan                                             │
│  - Uses mammoth to extract DOCX text                               │
│  - Parses {{placeholder}} patterns                                 │
│  - Issue: Doesn't detect broken placeholders                       │
└─────────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────────┐
│  Stage 1: File Extraction                                          │
│  - UnifiedFileExtractor routes by file type                        │
│  - hebrew-docling-service processes PDFs with Hebrew OCR          │
│  - Status: ✅ Working                                               │
└─────────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────────┐
│  Stage 2: LLM Extraction                                           │
│  - Locate: Find which section contains each placeholder            │
│  - Extract: Get value from section                                 │
│  - Fallback: Keyword extraction when LLM fails                     │
│  - Status: ✅ Working                                               │
└─────────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────────┐
│  Stage 3: Key Normalization                                        │
│  - Converts "ממשל סטטוס מסמך" → "ממשל.סטטוס_מסמך"                │
│  - Status: ✅ Working                                               │
└─────────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────────┐
│  Stage 4: DOCX Filling                                             │
│  - normalizeSplitPlaceholders(): Merges split runs                 │
│  - docxtemplater.render(): Fills placeholders                      │
│  - Issue: ⚠️ Incomplete split handling, no loop support            │
└─────────────────────────────────────────────────────────────────────┘
```

### 2.2 Code Components

| File                         | Purpose              | Status               |
| ---------------------------- | -------------------- | -------------------- |
| `form-filling-controller.ts` | Main orchestrator    | ✅ Working           |
| `llm-extractor.ts`           | LLM-based extraction | ✅ Working           |
| `template-mapper.ts`         | Key normalization    | ✅ Working           |
| `docx-filler.ts`             | DOCX rendering       | ⚠️ Needs enhancement |
| `index-builder.ts`           | Structural indexing  | ✅ Working           |
| `unified-extractor.ts`       | File extraction      | ✅ Working           |
| `fix_template.py`            | Template repair      | ✅ Working           |

---

## 3. Fix Plan

### 3.1 Template Fixes (Completed)

- [x] Run `fix_template.py` to merge split placeholders
- [x] Copy fixed template to `uploads/templates/template-a.docx`
- [x] Verify 331 paragraphs fixed

### 3.2 Code Enhancements Required

#### Task 1: Add Pre-Validation Step

**File:** `packages/api/src/form-filling/docx-filler.ts`

Add validation before filling:

```typescript
function validateTemplate(xml: string): { valid: boolean; issues: string[] } {
  const issues: string[] = [];

  // Check for split placeholders
  if (/\{\{[^}]*<\/w:t>/.test(xml)) {
    issues.push('Template contains split placeholders');
  }

  // Check for nested braces
  if (/\{\{[^}]*\{\{/.test(xml)) {
    issues.push('Template contains nested braces');
  }

  return { valid: issues.length === 0, issues };
}
```

#### Task 2: Timeout Protection

**File:** `packages/api/src/endpoints/form-filling-controller.ts`

Add 10-minute timeout to `processJob`:

```typescript
const TIMEOUT_MS = 10 * 60 * 1000; // 10 minutes

async function processJobWithTimeout(...) {
  return Promise.race([
    processJob(job, templateFile, supportFiles),
    new Promise((_, reject) =>
      setTimeout(() => reject(new Error('Form filling timeout (10 min)')), TIMEOUT_MS)
    )
  ]);
}
```

#### Task 3: Better Error Messages

**File:** `packages/api/src/form-filling/docx-filler.ts`

Enhance error handling to identify which placeholder failed:

```typescript
catch (error) {
  const failedPlaceholder = identifyFailedPlaceholder(error);
  throw new Error(`DOCX filling failed at placeholder "${failedPlaceholder}": ${error.message}`);
}
```

#### Task 4: Remove #each Processing (Not Implemented)

**Status:** Deferred - no array data binding implemented

Current approach: Remove `#each`/`/each` from template, treat as regular text.

---

## 4. Test Plan

### 4.1 Test Setup

- **Template:** `E:\Business\code\Arish-v4\uploads\templates\template-a.docx` (fixed)
- **Support Files:** `E:\Business\code\Arish-v4\samples\project_data\`
- **Timeout:** 10 minutes maximum

### 4.2 Test Files

| File                        | Type | Purpose                  |
| --------------------------- | ---- | ------------------------ |
| שומה.pdf                    | PDF  | Main valuation document  |
| דוח מעקב פרויקט נעמן 7.xlsx | XLSX | Project tracking data    |
| מפרט דירה.docx              | DOCX | Apartment specifications |
| FULL_PLAN.pdf               | PDF  | Full project plan        |

### 4.3 Success Criteria

- [ ] Template loads without errors
- [ ] All support files extracted successfully
- [ ] LLM extraction completes within 5 minutes
- [ ] DOCX filling completes within 3 minutes
- [ ] Output document contains filled data
- [ ] No "נתון חסר" warnings for key fields
- [ ] Total processing time < 10 minutes

### 4.4 Timeout Protection

```typescript
// Maximum time for entire form filling process
const FORM_FILLING_TIMEOUT_MS = 10 * 60 * 1000;

// Per-stage timeouts
const EXTRACTION_TIMEOUT_MS = 5 * 60 * 1000; // 5 min for extraction
const LLM_TIMEOUT_MS = 3 * 60 * 1000; // 3 min for LLM
const FILLING_TIMEOUT_MS = 2 * 60 * 1000; // 2 min for DOCX filling
```

---

## 5. Known Limitations

1. **No Array/Loop Support:** `#each` constructs are removed, not processed
2. **Indexed Placeholders:** `{{ממשל מקורות מידע 0 שם מסמך}}` not dynamically expanded
3. **Manual Validation:** Template structural issues require manual fix script

---

## 6. Test Results (2026-04-12)

### 6.1 Test Runs

| Run | Duration | Status | Error                            |
| --- | -------- | ------ | -------------------------------- |
| 1   | 461.7s   | FAILED | DOCX filling failed: Multi error |
| 2   | 192.8s   | FAILED | DOCX filling failed: Multi error |
| 3   | 197.9s   | FAILED | DOCX filling failed: Multi error |
| 4   | 192.6s   | FAILED | DOCX filling failed: Multi error |

### 6.2 Root Cause Analysis

**Primary Issue:** LLM extraction returns `null` for all fields (110 of 111 fields missing).

**Extraction Quality:**

- Total fields: 110-112
- Extracted fields: 1
- Extraction ratio: 1% (below 30% threshold)

**Extraction Results (Working):**

- 11 files extracted successfully
- Content includes Hebrew text from PDFs, XLSX, DOCX, images
- Methods: pdftotext, openpyxl_xlsx, python_docx, tesseract_heb

**LLM Service (Working):**

- Service running on port 1234
- Model: dictalm-3.0-nemotron-12b-instruct
- Direct extraction test: Successful

**Problem Location:**

- Template placeholders use Hebrew keys with spaces: `{{ממשל סטטוס מסמך}}`
- LLM extraction returns all null values
- DOCX filling fails because mapping has no valid values

### 6.3 Identified Issues

1. **LLM Extraction Logic**: The extraction returns null values despite having content
2. **Prompt Matching**: Keys may not match the content structure
3. **Section Location**: The locate phase may be failing to find correct sections

### 6.4 Recommended Fixes

1. Add debug logging to LLM extraction to see actual prompts and responses
2. Test extraction with simplified prompt matching
3. Consider fallback to keyword-based extraction when LLM returns null
4. Add timeout handling for individual LLM calls (not just overall process)

---

## 7. Changelog

### 2026-04-12

- Fixed template structural issues (331 paragraphs)
- Created fix plan document
- Added timeout protection requirements
- Identified code enhancement tasks

---

## 7. References

- Template: `samples/fixed_v3/fixed_דו״ח אפס בנקאי - תבנית א_FIXED.docx`
- Fixed Template: `uploads/templates/template-a.docx`
- Support Files: `samples/project_data/`
- Fix Script: `fix_template.py`
