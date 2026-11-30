# Form-Filling Pandoc Integration

## Overview

This implementation adds Pandoc-based DOCX extraction with structured table parsing for improved form-filling accuracy.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                     Form-Filling Pipeline                        │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐       │
│  │   DOCX       │    │   Pandoc     │    │  TableParser │       │
│  │   Upload     │───▶│   Extractor  │───▶│  (Structured)│       │
│  └──────────────┘    └──────────────┘    └──────────────┘       │
│         │                   │                    │              │
│         │                   ▼                    ▼              │
│         │           ┌──────────────┐    ┌──────────────┐        │
│         │           │   GitHub     │    │  Key-Value   │        │
│         │           │   Flavored   │    │  Map Extract │        │
│         │           │   Markdown   │    │  (0.85 conf) │        │
│         │           └──────────────┘    └──────────────┘        │
│         │                                        │              │
│         │                                        ▼              │
│         │                                ┌──────────────┐       │
│         │                                │     LLM      │       │
│         │                                │   Extractor  │       │
│         │                                │  (Fallback)  │       │
│         │                                └──────────────┘       │
│         │                                        │              │
│         │                                        ▼              │
│         │                                ┌──────────────┐       │
│         │                                │   DOCX       │       │
│         │                                │   Filler     │       │
│         │                                └──────────────┘       │
│         │                                        │              │
│         │                                        ▼              │
│         │                                ┌──────────────┐       │
│         │                                │   Filled     │       │
│         └───────────────────────────────▶│   Document   │       │
│                                          └──────────────┘       │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

## Components

### 1. PandocExtractor (`pandoc-extractor.ts`)

- Uses Pandoc CLI for DOCX → Markdown conversion
- Supports GitHub-Flavored Markdown (GFM) with `--wrap=none`
- Auto-detects Pandoc availability
- Falls back to basic markdown if GFM fails

### 2. TableParser (`table-parser.ts`)

- Parses markdown tables into structured data
- Detects table types: `key-value`, `data`, `matrix`
- Extracts key-value maps from key-value tables
- Provides fuzzy matching for placeholder keys

### 3. UnifiedFileExtractor (`unified-extractor.ts`)

- Routes DOCX files to Pandoc (if available)
- Falls back to Hebrew Docling Service if Pandoc unavailable
- Automatically parses tables for structured extraction

### 4. LLMExtractor (`llm-extractor.ts`)

- New extraction priority: Tables → Keywords → LLM
- Table-extracted values get 0.85 confidence
- Falls back to keyword extraction (0.5-0.6 confidence)
- Falls back to LLM batch extraction (0.7 confidence)

## Extraction Flow

```typescript
// 1. DOCX file uploaded
const result = await unifiedExtractor.extract(filePath, filename);

// 2. Tables are automatically parsed
const tableData = result.tableData; // TableExtractionResult

// 3. LLM extracts values using table data
const mapping = await llmExtractor.extractValues(
  template,
  indexes,
  markdown,
  tableData, // Structured table data
);

// 4. Values are filled into template
const filledDoc = await docxFiller.fillTemplate(templatePath, mapping, outputPath);
```

## Table Detection

Tables are detected as "key-value" when:

1. Headers contain key/value column names (e.g., "שדה", "ערך", "Field", "Value")
2. Table has 2-4 columns
3. First column contains unique values

### Example Hebrew Key-Value Table:

```markdown
| שדה     | ערך          |
| ------- | ------------ |
| שם לקוח | ישראל ישראלי |
| תאריך   | 15/03/2024   |
| סכום    | ₪15,000      |
```

### Example English Key-Value Table:

```markdown
| Field         | Value      |
| ------------- | ---------- |
| Customer Name | John Doe   |
| Project Date  | 2024-03-15 |
| Amount        | $15,000    |
```

## Key Column Detection

| Hebrew | English     |
| ------ | ----------- |
| שדה    | field       |
| שם     | name        |
| פרטים  | parameter   |
| תיאור  | description |

## Value Column Detection

| Hebrew | English |
| ------ | ------- |
| ערך    | value   |
| תוכן   | content |
| נתון   | data    |
| כמות   | amount  |
| סכום   | sum     |

## Confidence Levels

| Source           | Confidence | Description                     |
| ---------------- | ---------- | ------------------------------- |
| Table Extraction | 0.85       | Direct match from parsed table  |
| Keyword Table    | 0.6        | Found in markdown table pattern |
| Keyword Colon    | 0.5        | Found via `key: value` pattern  |
| LLM Batch        | 0.7        | Extracted via LLM batch call    |

## Requirements

### Pandoc Installation

Pandoc must be installed on the Docker container or host system:

```bash
# Ubuntu/Debian
sudo apt-get install pandoc

# macOS
brew install pandoc

# Windows
winget install pandoc
```

### Docker Configuration

Add Pandoc to your Dockerfile if using containerized extraction:

```dockerfile
RUN apt-get update && apt-get install -y pandoc
```

## Testing

Run table parser tests:

```bash
cd packages/api
npx jest src/files/documents/__tests__/table-parser.spec.ts
```

## API Endpoints

### Health Check

```
GET /api/form-filling/health
```

Response:

```json
{
  "status": "healthy",
  "service": "form-filling",
  "doclingUrl": "http://hebrew-docling:8001",
  "llmUrl": "http://host.docker.internal:1234/v1/chat/completions",
  "strategy": "direct"
}
```

### Submit Job

```
POST /api/form-filling/submit
Content-Type: multipart/form-data

files[]: template.docx
files[]: support1.docx
files[]: support2.pdf
```

### Get Job Status

```
GET /api/form-filling/jobs/:id
```

### Download Result

```
GET /api/form-filling/download/:id
```

## Error Handling

1. **Pandoc not available**: Falls back to Hebrew Docling Service
2. **Table parsing fails**: Falls back to keyword extraction
3. **LLM extraction fails**: Uses keyword extraction results

## Performance

- Pandoc extraction: ~2-5 seconds for typical DOCX
- Table parsing: ~50ms for 10 tables
- Total overhead: <6 seconds for most documents

## Future Improvements

1. Add support for grid tables (`+---+---+` format)
2. Handle merged cells (`rowspan`/`colspan`)
3. Add HTML output for complex tables
4. Cache table structure for repeated extractions
5. Add table-aware chunking for large documents
