# Arish-v4 Initial Enhancement Plan

**Version:** 2.0 - Production Ready
**Created:** 2026-03-22
**Updated:** 2026-03-22
**Based on:** Arish-v3 reference implementation
**Target:** LibreChat v0.8.4 (Arish-v4 base)

---

## CRITICAL IMPLEMENTATION PRINCIPLES

### 🚫 ABSOLUTELY NO MOCKUPS/STUBS/PLACEHOLDERS

**Every component must be:**
1. ✅ **Fully functional** - No UI element without working backend
2. ✅ **API-connected** - All controls wired to real endpoints
3. ✅ **Data-driven** - No hardcoded values, all from database/configuration
4. ✅ **Production-ready** - Error handling, validation, loading states
5. ✅ **Tested** - Unit tests, integration tests, E2E tests

### 🚫 NO HARDCODED MODELS OR PROVIDERS

**All models and providers must be:**
1. ✅ **Database-managed** - Stored in `llm_providers` and `llm_models` tables
2. ✅ **User-configurable** - Admin UI for adding/editing/removing
3. ✅ **Dynamically loaded** - Fetched from API, not hardcoded
4. ✅ **Validated** - Connection testing before saving

### 🚫 NO DEFAULT VALUES WITHOUT CONFIGURATION

**All parameters must be:**
1. ✅ **System settings** - Stored in database `system_settings` table
2. ✅ **Module-specific** - Each module has its own settings page
3. ✅ **User-accessible** - Settings UI for every configurable parameter
4. ✅ **Validated** - Input validation on both client and server

### ✅ SETTINGS ARCHITECTURE

```
Settings Hierarchy:
├── System Settings (global)
│   ├── LLM Providers & Models
│   ├── Search Providers
│   ├── RAG Configuration
│   └── Feature Flags
│
└── Module Settings (per-module)
    ├── Chat Settings (per-conversation or global)
    ├── Deep Research Settings
    ├── RAG Collection Settings (per-collection)
    └── Blueprint Settings (per-project)
```

---

## Executive Summary

This document outlines the detailed implementation plan for enhancing Arish-v4 (based on LibreChat) with Arish-specific features from Arish-v3. The plan covers 8 major enhancement areas to transform LibreChat into the Arish AI Construction Platform.

### Current State (Arish-v4 / LibreChat)

- ✅ **Base Platform:** LibreChat v0.8.4 with full chat functionality
- ✅ **Embedding Support:** OpenAI `text-embedding-3-small` via RAG API
- ✅ **Vector Database:** PostgreSQL + PGVector
- ✅ **RAG API:** Separate service for document embeddings
- ✅ **Web Search Reranking:** Jina AI, Cohere support (for web search only)
- ✅ **Multi-endpoint:** Custom LLM endpoints supported
- ✅ **File Upload:** Document uploads with embedding capability
- ✅ **Agents:** MCP servers, tools, file search capabilities

### Gaps vs Arish-v3

- ❌ No unified LLM Gateway with multi-provider management
- ❌ No SearXNG integration (only individual search providers)
- ❌ No Firecrawl integration
- ❌ No RAG collections management UI
- ❌ No dedicated Deep Research module
- ❌ No Blueprint Takeoff functionality
- ❌ No Knowledgebase management interface
- ❌ Limited side menu navigation

---

## Enhancement 1: LLM Gateway with Multi-Provider Support

**Reference:** Arish-v3 `services/llm_gateway/`, `services/backend/api/settings.py`

### 1.1 Requirements

Build a unified LLM gateway that manages:
- **LLM Models** - Chat completion models
- **Vision Models** - Image understanding models
- **Embedding Models** - Text embedding generation
- **Rerank Models** - Search result reranking

**Supported Providers:**
1. Google (Gemini)
2. OpenRouter
3. Grok AI (xAI)
4. Xinference
5. LM Studio
6. Ollama

### 1.2 Database Schema (PostgreSQL)

```sql
-- LLM Providers Table
CREATE TABLE llm_providers (
    provider_id VARCHAR(64) PRIMARY KEY,
    provider_name VARCHAR(100) UNIQUE NOT NULL,
    api_key_encrypted TEXT,
    api_base_url VARCHAR(255),
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW()
);

-- LLM Models Table
CREATE TABLE llm_models (
    model_id VARCHAR(64) PRIMARY KEY,
    provider_id VARCHAR(64) REFERENCES llm_providers(provider_id),
    model_name VARCHAR(255) NOT NULL,
    model_type VARCHAR(50) NOT NULL,  -- 'llm', 'embedding', 'vision', 'rerank'
    context_window INTEGER,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW()
);

-- System Model Settings Table
CREATE TABLE system_model_settings (
    setting_id VARCHAR(64) PRIMARY KEY,
    task_type VARCHAR(50) UNIQUE NOT NULL,  -- 'llm', 'embedding', 'vision', 'rerank'
    model_id VARCHAR(64) REFERENCES llm_models(model_id),
    priority INTEGER DEFAULT 1,
    created_at TIMESTAMP DEFAULT NOW()
);
```

### 1.3 Backend Implementation

**File:** `api/server/services/LLMGateway/`

```
api/server/services/LLMGateway/
├── main.js           # Main gateway router
├── providers/        # Provider-specific implementations
│   ├── openai.js
│   ├── anthropic.js
│   ├── google.js
│   ├── openrouter.js
│   ├── grok.js
│   ├── xinference.js
│   ├── ollama.js
│   └── lmstudio.js
├── utils.js          # Encryption, validation utilities
├── validator.js      # Connection testing & validation
└── index.js          # Export
```

**Key API Endpoints:**
```javascript
// Provider Management
GET  /api/settings/providers              // List all providers (from DB)
GET  /api/settings/providers/:id          // Get provider by ID
POST /api/settings/providers              // Create provider (validated)
PUT  /api/settings/providers/:id          // Update provider (validated)
POST /api/settings/providers/:id/test     // Test connection (live)
DELETE /api/settings/providers/:id        // Delete provider

// Model Management
GET  /api/settings/models                 // List all models (from DB)
GET  /api/settings/models/:type           // Get models by type
POST /api/settings/models/import          // Import models from provider
PUT  /api/settings/models/:id             // Update model settings
DELETE /api/settings/models/:id           // Deactivate model

// System Settings
GET  /api/settings/system                 // Get all system settings
PUT  /api/settings/system                 // Update system settings
GET  /api/settings/system/:category       // Get settings by category
PUT  /api/settings/system/:category       // Update category settings

// Task-Specific Model Selection
GET  /api/settings/task-models            // Get models for each task type
PUT  /api/settings/task-models            // Set task-model mappings
```

**Database Schema Extensions:**
```sql
-- System Settings Table
CREATE TABLE system_settings (
    setting_id VARCHAR(64) PRIMARY KEY,
    category VARCHAR(50) NOT NULL,  -- 'llm', 'search', 'rag', 'feature_flags'
    setting_key VARCHAR(100) NOT NULL,
    setting_value JSONB NOT NULL,
    description TEXT,
    updated_at TIMESTAMP DEFAULT NOW(),
    updated_by VARCHAR(64) REFERENCES users(user_id),
    UNIQUE(category, setting_key)
);

-- Provider Configuration Table (extends llm_providers)
ALTER TABLE llm_providers ADD COLUMN IF NOT EXISTS config JSONB;
ALTER TABLE llm_providers ADD COLUMN IF NOT EXISTS last_tested TIMESTAMP;
ALTER TABLE llm_providers ADD COLUMN IF NOT EXISTS test_status VARCHAR(20);

-- Model Usage Statistics
CREATE TABLE model_usage_stats (
    stat_id VARCHAR(64) PRIMARY KEY,
    model_id VARCHAR(64) REFERENCES llm_models(model_id),
    task_type VARCHAR(50),  -- 'llm', 'embedding', 'vision', 'rerank'
    usage_count INTEGER DEFAULT 0,
    last_used TIMESTAMP,
    UNIQUE(model_id, task_type)
);
```

### 1.4 Provider Configuration

**NO HARDCODED PROVIDERS** - All providers must be added via Settings UI

**Initial Setup Script** (one-time, via API):
```javascript
// POST /api/settings/providers/import-defaults
// This is a ONE-TIME setup script, not hardcoded configuration

const DEFAULT_PROVIDERS_TEMPLATE = [
  {
    provider_id: "openai",
    provider_name: "OpenAI",
    api_base_url: "https://api.openai.com/v1",
    config: {
      supports_streaming: true,
      supports_vision: true,
      supports_embeddings: true,
    }
  },
  {
    provider_id: "google",
    provider_name: "Google",
    api_base_url: "https://generativelanguage.googleapis.com/v1beta",
    config: {
      supports_streaming: true,
      supports_vision: true,
      supports_embeddings: false,
    }
  },
  {
    provider_id: "openrouter",
    provider_name: "OpenRouter",
    api_base_url: "https://openrouter.ai/api/v1",
    config: {
      supports_streaming: true,
      supports_vision: true,
      supports_embeddings: false,
    }
  },
  {
    provider_id: "grok",
    provider_name: "Grok (xAI)",
    api_base_url: "https://api.x.ai/v1",
    config: {
      supports_streaming: true,
      supports_vision: false,
      supports_embeddings: false,
    }
  },
  {
    provider_id: "xinference",
    provider_name: "Xinference",
    api_base_url: "http://host.docker.internal:9997/v1",
    config: {
      supports_streaming: true,
      supports_vision: true,
      supports_embeddings: true,
    }
  },
  {
    provider_id: "ollama",
    provider_name: "Ollama",
    api_base_url: "http://host.docker.internal:11434",
    config: {
      supports_streaming: true,
      supports_vision: true,
      supports_embeddings: true,
    }
  },
  {
    provider_id: "lmstudio",
    provider_name: "LM Studio",
    api_base_url: "http://host.docker.internal:1234/v1",
    config: {
      supports_streaming: true,
      supports_vision: false,
      supports_embeddings: true,
    }
  }
];

// User must call this API to initialize providers
// Each provider requires API key (if needed) and activation
```

**Provider Model Import** (dynamic, via API):
```javascript
// POST /api/settings/providers/:id/import
// Fetches models directly from provider API

async function importModels(providerId) {
  const provider = await getProvider(providerId);

  if (!provider.api_key && provider.requires_api_key) {
    throw new Error('API key required before importing models');
  }

  // Call provider's models endpoint
  const models = await fetchProviderModels(provider);

  // Save to database
  for (const model of models) {
    await db.query(
      `INSERT INTO llm_models (model_id, provider_id, model_name, model_type, context_window, is_active)
       VALUES ($1, $2, $3, $4, $5, false)  // Note: is_active = false by default
       ON CONFLICT (model_id) DO UPDATE SET
         context_window = EXCLUDED.context_window,
         model_type = EXCLUDED.model_type`,
      [generateId(), providerId, model.name, model.type, model.context_window]
    );
  }

  return { imported: models.length, message: 'Models imported but not activated' };
}
```

**Model Activation** (manual, via UI):
- User must manually activate each model after import
- User must assign models to task types (llm, embedding, vision, rerank)
- User must set priority for models within each task type

### 1.6 Environment Variables

```bash
# LLM Gateway
LLM_GATEWAY_URL=http://api:3080/api/settings
API_KEY_ENCRYPTION_KEY=your-32-char-secret-key-here
DATABASE_URL=postgresql://myuser:mypassword@vectordb:5432/mydatabase

# Provider API Keys (optional - can be set via UI)
GOOGLE_API_KEY=
OPENROUTER_API_KEY=
GROK_API_KEY=
XINFERENCE_API_KEY=
LMSTUDIO_API_KEY=
OLLAMA_BASE_URL=http://host.docker.internal:11434

# Default provider
DEFAULT_PROVIDER=openai
```

### 1.7 Implementation Tasks

- [ ] **1.7.1** Create database migration scripts for LLM provider/model tables
- [ ] **1.7.2** Implement API key encryption utility (Fernet/Fernet-like)
- [ ] **1.7.3** Build settings API router with CRUD operations
- [ ] **1.7.4** Implement provider-specific call functions
- [ ] **1.7.5** Add model import/fetch from provider APIs
- [ ] **1.7.6** Create settings management UI component
- [ ] **1.7.7** Add provider connection testing endpoint
- [ ] **1.7.8** Implement token usage logging to database
- [ ] **1.7.9** Add health check endpoints

**Estimated Effort:** 5-7 days

---

## Enhancement 2: SearXNG Docker Integration

**Reference:** Arish-v3 `docker/dr-searxng/`

### 2.1 Requirements

Deploy SearXNG as a self-hosted meta-search engine for:
- Web search in chat
- Deep research queries
- Hebrew language optimization
- Privacy-preserving search

### 2.2 Docker Compose Configuration

**File:** `docker-compose.searxng.yml`

```yaml
services:
  searxng:
    container_name: arish-searxng
    image: searxng/searxng:latest
    networks:
      - arish-v4
    ports:
      - "8006:8080"
    environment:
      - SEARXNG_SECRET=${SEARXNG_SECRET:-change-this-secret-in-production}
      - BASE_URL=http://localhost:8006
      - LIMITER_ENABLED=true
      - AUTOCOMPLETE=google
      - SEARCH_LANGUAGE=he
      - SEARXNG_URL=http://localhost:8006
    volumes:
      - ./docker/searxng/settings.yml:/etc/searxng/settings.yml:ro
      - searxng_data:/var/lib/searxng
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8080/healthz"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 40s
    deploy:
      resources:
        limits:
          cpus: '1'
          memory: 1G

volumes:
  searxng_data:

networks:
  arish-v4:
    external: true
```

### 2.3 SearXNG Settings

**File:** `docker/searxng/settings.yml`

```yaml
use_default_settings: true

general:
  debug: false
  instance_name: "Arish Search"
  enable_metrics: true
  private_instance: true

search:
  safe_search: 1
  autocomplete: "google"
  default_lang: "he"
  formats:
    - html
    - json

engines:
  - name: google
    engine: google
    api_key: ${GOOGLE_API_KEY:-}
    language: he
    disabled: false
    timeout: 5.0

  - name: bing
    engine: bing
    api_key: ${BING_API_KEY:-}
    language: he
    disabled: false
    timeout: 5.0

  - name: duckduckgo
    engine: duckduckgo
    language: he
    disabled: false
    timeout: 5.0

  - name: wikipedia
    engine: wikipedia
    language: he
    disabled: false
    timeout: 5.0

  - name: google_scholar
    engine: google_scholar
    language: he
    disabled: false
    timeout: 5.0

server:
  secret_key: ${SEARXNG_SECRET}
  limiter: true
  image_proxy: true

limiter:
  enabled: true
  botdetection:
    link_token: true
```

### 2.4 Integration with LibreChat Search

**File:** `api/server/services/Search/SearXNGProvider.js`

```javascript
class SearXNGProvider {
  constructor() {
    this.baseUrl = process.env.SEARXNG_URL || 'http://searxng:8080';
    this.language = process.env.SEARCH_LANGUAGE || 'he';
  }

  async search(query, options = {}) {
    const params = new URLSearchParams({
      q: query,
      format: 'json',
      language: this.language,
      pageno: options.page || 1,
    });

    const response = await fetch(`${this.baseUrl}/search?${params}`);
    const data = await response.json();

    return {
      results: data.results.map(result => ({
        title: result.title,
        url: result.url,
        snippet: result.content,
        source: result.engine,
      })),
      total: data.number_of_results,
    };
  }
}
```

### 2.5 Environment Variables

```bash
# SearXNG
SEARXNG_SECRET=changeme_replace_in_production
SEARXNG_BASE_URL=http://localhost:8080
SEARXNG_PORT=8080
SEARCH_LANGUAGE=he
SEARXNG_URL=http://searxng:8080

# Optional: Search engine API keys
GOOGLE_API_KEY=
BING_API_KEY=
```

### 2.6 Implementation Tasks

- [ ] **2.6.1** Create SearXNG Docker compose file
- [ ] **2.6.2** Create SearXNG settings configuration
- [ ] **2.6.3** Implement SearXNG search provider class
- [ ] **2.6.4** Add SearXNG to search provider selection UI
- [ ] **2.6.5** Configure Hebrew language optimization
- [ ] **2.6.6** Add rate limiting with Redis (optional)
- [ ] **2.6.7** Test integration with chat web search
- [ ] **2.6.8** Add health check monitoring

**Estimated Effort:** 2-3 days

---

## Enhancement 3: Firecrawl Docker Integration

**Reference:** Not in Arish-v3 (new feature)

### 3.1 Requirements

Integrate Firecrawl for advanced web scraping and crawling:
- Deep research content extraction
- Full-page content scraping
- Sitemap-based crawling
- Markdown conversion

### 3.2 Docker Compose Configuration

**File:** `docker-compose.firecrawl.yml`

```yaml
services:
  firecrawl-api:
    container_name: arish-firecrawl-api
    image: ghcr.io/mendableai/firecrawl:latest
    networks:
      - arish-v4
    ports:
      - "3002:3002"
    environment:
      - PORT=3002
      - REDIS_URL=redis://redis:6379
      - USE_DB_AUTHENTICATION=false
      - PLAYWRIGHT_MICROSERVICE_URL=http://firecrawl-playwright:3000
    depends_on:
      - redis
      - firecrawl-playwright
    restart: unless-stopped

  firecrawl-playwright:
    container_name: arish-firecrawl-playwright
    image: ghcr.io/mendableai/firecrawl-playwright:latest
    networks:
      - arish-v4
    ports:
      - "3000:3000"
    environment:
      - PORT=3000
      - PROXY_SERVER=${PROXY_SERVER:-}
      - PROXY_USERNAME=${PROXY_USERNAME:-}
      - PROXY_PASSWORD=${PROXY_PASSWORD:-}
    restart: unless-stopped

  redis:
    container_name: arish-firecrawl-redis
    image: redis:7-alpine
    networks:
      - arish-v4
    ports:
      - "6380:6379"
    volumes:
      - firecrawl_redis_data:/data
    restart: unless-stopped

volumes:
  firecrawl_redis_data:

networks:
  arish-v4:
    external: true
```

### 3.3 Firecrawl Integration Service

**File:** `api/server/services/WebScraping/FirecrawlService.js`

```javascript
class FirecrawlService {
  constructor() {
    this.baseUrl = process.env.FIRECRAWL_URL || 'http://firecrawl-api:3002';
  }

  async scrapeUrl(url, options = {}) {
    const response = await fetch(`${this.baseUrl}/v1/scrape`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        url,
        formats: ['markdown', 'html'],
        onlyMainContent: options.onlyMainContent ?? true,
        waitFor: options.waitFor ?? 0,
        timeout: options.timeout ?? 30000,
      }),
    });

    const data = await response.json();
    return {
      success: data.success,
      markdown: data.data?.markdown,
      html: data.data?.html,
      metadata: data.data?.metadata,
    };
  }

  async crawlUrl(url, options = {}) {
    const response = await fetch(`${this.baseUrl}/v1/crawl`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        url,
        limit: options.limit ?? 20,
        maxDepth: options.maxDepth ?? 2,
        scrapeOptions: {
          formats: ['markdown'],
          onlyMainContent: true,
        },
      }),
    });

    const data = await response.json();
    return {
      id: data.id,
      status: data.status,
      total: data.total,
    };
  }

  async getCrawlStatus(crawlId) {
    const response = await fetch(`${this.baseUrl}/v1/crawl/${crawlId}`);
    return await response.json();
  }
}
```

### 3.4 Environment Variables

```bash
# Firecrawl
FIRECRAWL_URL=http://firecrawl-api:3002
FIRECRAWL_API_KEY=  # Optional if authentication disabled
PROXY_SERVER=
PROXY_USERNAME=
PROXY_PASSWORD=
```

### 3.5 Implementation Tasks

- [ ] **3.5.1** Create Firecrawl Docker compose file
- [ ] **3.5.2** Implement Firecrawl scraping service
- [ ] **3.5.3** Add Firecrawl to deep research pipeline
- [ ] **3.5.4** Create web scraping UI component
- [ ] **3.5.5** Add crawl status monitoring
- [ ] **3.5.6** Test with Hebrew websites
- [ ] **3.5.7** Add rate limiting and error handling

**Estimated Effort:** 2-3 days

---

## Enhancement 4: RAG Collections Management

**Reference:** Arish-v3 `services/backend/api/rag.py`, `services/backend/models/db_models.py`

### 4.1 Requirements

Build a comprehensive RAG collections management system:
- Create/delete collections
- Upload files to collections
- Configure chunking settings
- Configure retrieval settings
- Hybrid search (BM25 + Vector + Rerank)
- Collection settings management

### 4.2 Database Schema Extensions

The current LibreChat RAG uses PGVector. We need to extend it:

```sql
-- RAG Collections Table (extends existing files table)
CREATE TABLE rag_collections (
    collection_id VARCHAR(64) PRIMARY KEY,
    user_id VARCHAR(64) REFERENCES users(user_id),
    project_id VARCHAR(64) REFERENCES projects(project_id),
    name VARCHAR(255) NOT NULL,
    collection_type VARCHAR(50) NOT NULL,  -- 'project', 'global', 'standards', 'chat'
    embedding_model_id VARCHAR(100),
    search_policy JSON,
    created_at TIMESTAMP DEFAULT NOW()
);

-- RAG Files Extended Metadata
ALTER TABLE files ADD COLUMN IF NOT EXISTS collection_id VARCHAR(64);
ALTER TABLE files ADD COLUMN IF NOT EXISTS embedding_status VARCHAR(50) DEFAULT 'pending';
ALTER TABLE files ADD COLUMN IF NOT EXISTS chunk_count INTEGER DEFAULT 0;
ALTER TABLE files ADD COLUMN IF NOT EXISTS retrieval_count INTEGER DEFAULT 0;
ALTER TABLE files ADD COLUMN IF NOT EXISTS enabled_for_retrieval BOOLEAN DEFAULT TRUE;
```

### 4.3 Search Policy Structure

```json
{
  "chunk_settings": {
    "delimiter": "\n\n",
    "max_chunk_length": 1024,
    "chunk_overlap": 50,
    "replace_consecutive_whitespace": true,
    "delete_urls_emails": false,
    "chunk_qa_format": false,
    "qa_format_language": "en"
  },
  "index_method": "high_quality",
  "embedding_model_id": "text-embedding-3-small",
  "retrieval_settings": {
    "search_type": "hybrid",
    "rerank_strategy": "rerank_model",
    "rerank_model_id": null,
    "top_k": 10,
    "score_threshold_enabled": false,
    "score_threshold": 0.0
  },
  "vector_weight": 0.7,
  "bm25_weight": 0.3,
  "rerank_enabled": true
}
```

### 4.4 API Endpoints

**File:** `api/server/routes/rag.js`

```javascript
// Collections
GET    /api/rag/collections                    // List all collections
POST   /api/rag/collections                    // Create new collection
GET    /api/rag/collections/:id                // Get collection details
PUT    /api/rag/collections/:id                // Update collection
DELETE /api/rag/collections/:id                // Delete collection

// Files
POST   /api/rag/upload                         // Upload files to collection
GET    /api/rag/files                          // List files in collection
GET    /api/rag/files/:id                      // Get file status
DELETE /api/rag/files/:id                      // Delete file

// Search
POST   /api/rag/search                         // Hybrid search
POST   /api/rag/chat                           // RAG chat endpoint

// Settings
GET    /api/rag/collections/:id/settings       // Get collection settings
PUT    /api/rag/collections/:id/settings       // Update all settings
PUT    /api/rag/collections/:id/settings/chunk       // Update chunk settings
PUT    /api/rag/collections/:id/settings/retrieval   // Update retrieval settings
POST   /api/rag/collections/:id/preview-chunk        // Preview chunking
POST   /api/rag/collections/:id/re-embed             // Re-embed with new model
POST   /api/rag/collections/:id/clear-cache          // Clear cache
```

### 4.5 Backend Services

**File:** `api/server/services/RAG/CollectionService.js`

```javascript
class CollectionService {
  async createCollection(userId, name, type, settings = {}) {
    const collectionId = generateId();
    const searchPolicy = {
      chunk_settings: {
        delimiter: '\n\n',
        max_chunk_length: 1024,
        chunk_overlap: 50,
        ...settings.chunk_settings,
      },
      retrieval_settings: {
        search_type: 'hybrid',
        top_k: 10,
        ...settings.retrieval_settings,
      },
      vector_weight: 0.7,
      bm25_weight: 0.3,
    };

    await db.query(
      `INSERT INTO rag_collections 
       (collection_id, user_id, name, collection_type, search_policy, created_at)
       VALUES ($1, $2, $3, $4, $5, NOW())`,
      [collectionId, userId, name, type, JSON.stringify(searchPolicy)]
    );

    return { collection_id: collectionId, name, type };
  }

  async search(collectionId, query, options = {}) {
    const collection = await this.getCollection(collectionId);
    const policy = collection.search_policy;

    const searchType = options.search_type || policy.retrieval_settings.search_type;
    const topK = options.top_k || policy.retrieval_settings.top_k;

    // Call RAG API
    const response = await fetch(`${process.env.RAG_API_URL}/search`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': `Bearer ${generateToken()}`,
      },
      body: JSON.stringify({
        collection_id: collectionId,
        query,
        top_k: topK,
        search_type: searchType,
        vector_weight: policy.vector_weight,
        bm25_weight: policy.bm25_weight,
      }),
    });

    return await response.json();
  }
}
```

### 4.6 Frontend UI Components

**File:** `client/src/components/RAG/`

```
client/src/components/RAG/
├── CollectionsList.jsx       # List all collections
├── CollectionCreate.jsx      # Create new collection
├── CollectionDetail.jsx      # Collection details and files
├── CollectionSettings.jsx    # Chunking and retrieval settings
├── FileUpload.jsx            # Upload files to collection
├── FileList.jsx              # List files with status
├── SearchPanel.jsx           # Search interface
└── ChunkPreview.jsx          # Preview chunking results
```

### 4.7 Implementation Tasks

- [ ] **4.7.1** Create database migration for collections tables
- [ ] **4.7.2** Implement collection CRUD API endpoints
- [ ] **4.7.3** Implement file upload and management
- [ ] **4.7.4** Build hybrid search service
- [ ] **4.7.5** Create chunking service with preview
- [ ] **4.7.6** Build collection management UI
- [ ] **4.7.7** Add settings management UI
- [ ] **4.7.8** Implement file status tracking
- [ ] **4.7.9** Add re-embedding functionality
- [ ] **4.7.10** Test with various document types

**Estimated Effort:** 7-10 days

---

## Enhancement 5: Chat with RAG Collections and Internet Search

**Reference:** Arish-v3 `services/backend/api/chat.py`, `api/advanced_chat.py`

### 5.1 Requirements

Enhance chat functionality to support:
- Search using RAG collections
- Internet-only search (no RAG)
- Hybrid mode (RAG + Internet)
- File upload for context only (not embedding)

### 5.2 Chat API Extensions

**File:** `api/server/routes/chat.js`

```javascript
// Enhanced chat endpoints
POST   /api/chat/send                          // Send message with RAG/search options
GET    /api/chat/stream                        // SSE streaming with sources
POST   /api/chat/search                        // Search within conversation

// RAG integration
POST   /api/chat/rag/search                    // Search RAG collection
GET    /api/chat/rag/collections               // List available collections

// Web search integration
POST   /api/chat/web/search                    // Web search
GET    /api/chat/web/providers                 // List search providers

// File context (not embedded)
POST   /api/chat/files/context                 // Upload context-only files
DELETE /api/chat/files/context/:id             // Remove context file
```

### 5.3 Chat Request Model

```javascript
{
  "conversationId": "conv_123",
  "message": "What are the requirements for electrical installations?",
  "options": {
    "search_mode": "hybrid",  // 'rag', 'web', 'hybrid', 'none'
    "rag_collection_id": "coll_456",  // Optional
    "search_provider": "searxng",  // Optional
    "top_k": 10,
    "include_citations": true,
    "max_web_results": 5,
  },
  "context_files": ["file_1", "file_2"],  // Context-only files
}
```

### 5.4 Search Mode Implementation

**File:** `api/server/services/Chat/SearchService.js`

```javascript
class ChatSearchService {
  async search(query, options = {}) {
    const { search_mode, rag_collection_id, search_provider } = options;
    const results = {
      rag_results: [],
      web_results: [],
      context: '',
      sources: [],
    };

    // RAG Search
    if (search_mode === 'rag' || search_mode === 'hybrid') {
      if (rag_collection_id) {
        results.rag_results = await this.ragSearch(rag_collection_id, query, options);
      }
    }

    // Web Search
    if (search_mode === 'web' || search_mode === 'hybrid') {
      results.web_results = await this.webSearch(query, search_provider, options);
    }

    // Format context
    results.context = this.formatContext(results);
    results.sources = this.formatSources(results);

    return results;
  }

  async ragSearch(collectionId, query, options) {
    const response = await fetch(`${process.env.RAG_API_URL}/search`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        collection_id: collectionId,
        query,
        top_k: options.top_k || 10,
        search_type: 'hybrid',
      }),
    });
    return await response.json();
  }

  async webSearch(query, provider, options) {
    const ProviderClass = this.getProvider(provider);
    const instance = new ProviderClass();
    return await instance.search(query, {
      max_results: options.max_web_results || 5,
    });
  }
}
```

### 5.5 Context-Only File Upload

Files uploaded for context only (not embedded into RAG):

```javascript
// File upload for context
POST /api/chat/files/context

{
  "conversationId": "conv_123",
  "files": [
    {
      "file_id": "file_1",
      "purpose": "context",  // Not 'embedding'
      "filename": "document.pdf",
    }
  ]
}
```

**Characteristics:**
- Stored in MinIO/local storage
- Not sent to RAG API for embedding
- Used as conversation context only
- Max 25 files per conversation
- Max 10MB per file
- Supported formats: PDF, DOCX, PNG, JPG

### 5.6 Advanced Chat Settings

```json
{
  "authority_stack": [
    "חוק התכנון והבנייה",
    "תקן ישראלי מחייב",
    "הנחיית רשות מאשרת",
    "מפרט חוזי",
    "תכניות אדריכליות",
    "נוהג תעשייתי"
  ],
  "verification": {
    "require_citations": true,
    "temporal_validity": true,
    "contradiction_detection": true,
    "numeric_verification": true
  },
  "cache": {
    "search_results_ttl_hours": 24,
    "rag_results_ttl_hours": 168,
    "chat_responses_ttl_hours": 12
  },
  "hebrew_optimization": {
    "query_expansion": true,
    "domain_boosting": true,
    "trusted_domains": ["gov.il", "standards.org.il", "court.gov.il"]
  },
  "triggers": {
    "web_search_on_empty_rag": true,
    "web_search_on_user_request": true,
    "web_search_on_outdated": true
  }
}
```

### 5.7 Implementation Tasks

- [ ] **5.7.1** Extend chat API with search mode options
- [ ] **5.7.2** Implement RAG search integration in chat
- [ ] **5.7.3** Implement web search integration in chat
- [ ] **5.7.4** Build hybrid search orchestration
- [ ] **5.7.5** Create context-only file upload endpoint
- [ ] **5.7.6** Add search mode selector to chat UI
- [ ] **5.7.7** Add RAG collection selector to chat UI
- [ ] **5.7.8** Display search sources and citations
- [ ] **5.7.9** Implement advanced chat settings UI
- [ ] **5.7.10** Add Hebrew query optimization

**Estimated Effort:** 5-7 days

---

## Enhancement 6: Blueprints Takeoff

**Reference:** Arish-v3 `api/blueprint_takeoff.py`, `services/backend/api/takeoff.py`

### 6.1 Requirements

Implement blueprint takeoff functionality:
- Upload blueprint PDFs
- Extract quantities using Vision LLM
- Categorize construction elements
- Export to BOM/BOQ format
- Review and edit extracted quantities

### 6.2 Database Schema

```sql
CREATE TABLE blueprint_takeoffs (
    takeoff_id VARCHAR(64) PRIMARY KEY,
    project_id VARCHAR(64) REFERENCES projects(project_id),
    user_id VARCHAR(64) REFERENCES users(user_id),
    blueprint_file_path VARCHAR(512) NOT NULL,
    status VARCHAR(50) DEFAULT 'pending',  -- pending, processing, completed, failed
    bom_file_path VARCHAR(512),
    boq_file_path VARCHAR(512),
    qto_file_path VARCHAR(512),
    total_area FLOAT,
    processing_time FLOAT,
    components JSON DEFAULT [],
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE takeoff_components (
    component_id VARCHAR(64) PRIMARY KEY,
    takeoff_id VARCHAR(64) REFERENCES blueprint_takeoffs(takeoff_id),
    category VARCHAR(100),  -- קונסטרוקציה, פתחים, אינסטלציה, חשמל
    element_type VARCHAR(255) NOT NULL,
    quantity FLOAT,
    unit VARCHAR(50),  -- מ"ר, מ"א, יח', ק"ג
    confidence FLOAT,
    source_pages INT[],
    needs_review BOOLEAN DEFAULT FALSE,
    unit_price FLOAT,
    total_cost FLOAT,
    created_at TIMESTAMP DEFAULT NOW()
);
```

### 6.3 API Endpoints

**File:** `api/server/routes/takeoff.js`

```javascript
// Blueprint upload and analysis
POST   /api/takeoff/upload                     // Upload blueprint PDFs
POST   /api/takeoff/analyze                    // Analyze with Vision LLM
GET    /api/takeoff/results/:id                // Get takeoff results
POST   /api/takeoff/export                     // Export to BOM/BOQ

// Component management
GET    /api/takeoff/:id/components             // List components
PUT    /api/takeoff/components/:id             // Update component
DELETE /api/takeoff/components/:id             // Delete component

// BOM/BOQ
GET    /api/takeoff/:id/bom                    // Get BOM
GET    /api/takeoff/:id/boq                    // Get BOQ
POST   /api/takeoff/:id/map-bom                // Map to BOM items
```

### 6.4 Vision LLM Integration

**File:** `api/server/services/Takeoff/VisionAnalysis.js`

```javascript
class VisionAnalysis {
  constructor() {
    this.visionModel = process.env.VISION_MODEL || 'gemini-2.5-flash';
  }

  async analyzeBlueprint(imageBuffer) {
    const base64Image = imageBuffer.toString('base64');

    const prompt = `
## ROLE
You are an expert Architectural Quantity Surveyor specializing in Israeli construction.

## Categories to find:
1. קונסטרוקציה: קירות חוץ (מ' אורך), קירות פנים (מ' אורך), עמודים (יח'), תקרות (מ"ר)
2. פתחים: דלתות (יח'), חלונות (יח'), ממ"ד (יח')
3. אינסטלציה: ברזים (יח'), אסלות (יח'), כיורים (יח')
4. חשמל: נקודות חשמל (יח'), לוחות חשמל (יח')

## Output Format: CSV
קטגוריה,פריט,כמות,יחידה,הערות

Analyze this blueprint and extract all quantities:
`;

    const response = await this.callVisionLLM(base64Image, prompt);
    return this.parseCSVResponse(response);
  }

  async callVisionLLM(base64Image, prompt) {
    // Use configured vision model from LLM Gateway
    const modelSettings = await this.getVisionModelSettings();

    const response = await fetch(`${process.env.LLM_GATEWAY_URL}/v1/chat/completions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        model: modelSettings.model_name,
        messages: [
          {
            role: 'user',
            content: [
              { type: 'text', text: prompt },
              { type: 'image_url', image_url: { url: `data:image/png;base64,${base64Image}` } }
            ]
          }
        ],
        max_tokens: 4096,
      }),
    });

    const data = await response.json();
    return data.choices[0].message.content;
  }

  parseCSVResponse(csvText) {
    const lines = csvText.trim().split('\n');
    const headers = lines[0].split(',');
    const components = [];

    for (let i = 1; i < lines.length; i++) {
      const values = lines[i].split(',');
      components.push({
        category: values[0],
        element_type: values[1],
        quantity: parseFloat(values[2]),
        unit: values[3],
        notes: values[4] || '',
      });
    }

    return components;
  }
}
```

### 6.5 Frontend UI Components

**File:** `client/src/components/Takeoff/`

```
client/src/components/Takeoff/
├── BlueprintUpload.jsx       # File upload with drag-and-drop
├── AnalysisProgress.jsx      # Processing status
├── QuantityReview.jsx        # Review and edit quantities
├── ComponentTable.jsx        # Editable component list
├── BOMExport.jsx             # BOM/BOQ export options
└── TakeoffResults.jsx        # Results summary
```

### 6.6 Environment Variables

```bash
# Vision Model
VISION_MODEL=gemini-2.5-flash
LLM_GATEWAY_URL=http://api:3080/api/settings
OCR_LANGUAGE=heb+eng
QUANTITY_ACCURACY_THRESHOLD=0.85
```

### 6.7 Implementation Tasks

- [ ] **6.7.1** Create takeoff database tables
- [ ] **6.7.2** Implement blueprint upload endpoint
- [ ] **6.7.3** Build Vision LLM analysis service
- [ ] **6.7.4** Create CSV parsing and validation
- [ ] **6.7.5** Implement component management API
- [ ] **6.7.6** Build BOM/BOQ export functionality
- [ ] **6.7.7** Create blueprint upload UI
- [ ] **6.7.8** Build quantity review interface
- [ ] **6.7.9** Add component editing UI
- [ ] **6.7.10** Implement export functionality

**Estimated Effort:** 5-7 days

---

## Enhancement 7: Deep Research

**Reference:** Arish-v3 `services/backend/api/deep_research.py`, `DeepResearch/`

### 7.1 Requirements

Implement deep research module:
- Multi-step research process
- SearXNG integration
- RAG collection support
- Firecrawl for content extraction
- Research reports generation
- Chat with research results

### 7.2 Database Schema

```sql
CREATE TABLE research_sessions (
    session_id VARCHAR(64) PRIMARY KEY,
    user_id VARCHAR(64) REFERENCES users(user_id),
    intent VARCHAR(50) NOT NULL,  -- 'research', 'formfill', 'takeoff'
    status VARCHAR(50) DEFAULT 'active',
    context JSONB,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    completed_at TIMESTAMP
);

CREATE TABLE research_queries (
    query_id VARCHAR(64) PRIMARY KEY,
    session_id VARCHAR(64) REFERENCES research_sessions(session_id),
    query TEXT NOT NULL,
    answer TEXT,
    sources JSONB,
    confidence FLOAT,
    created_at TIMESTAMP DEFAULT NOW()
);
```

### 7.3 API Endpoints

**File:** `api/server/routes/deep-research.js`

```javascript
// Search providers and RAG
GET    /api/deep-research/search-providers     // Get enabled providers
GET    /api/deep-research/rag-collections      // Get available collections
POST   /api/deep-research/rag-search           // Search RAG collection

// Research execution
POST   /api/deep-research/research             // Conduct research
GET    /api/deep-research/history              // Get research history
GET    /api/deep-research/:id                  // Get research result
GET    /api/deep-research/:id/report           // Get report
GET    /api/deep-research/:id/download/:format // Download report

// Chat with research
POST   /api/deep-research/:id/chat             // Chat with results

// File management
GET    /api/deep-research/files                // List uploaded files
POST   /api/deep-research/files/upload         // Upload file
```

### 7.4 Research Request Model

```javascript
{
  "task": "Research the latest Israeli building codes for electrical installations",
  "report_type": "research_report",
  "report_source": "web",  // 'web', 'rag', 'hybrid'
  "tone": "Objective",
  "max_search_results": 5,
  "search_provider": "searxng",
  "use_rag": true,
  "rag_collection_id": "coll_123",
  "search_mode": "hybrid",  // 'web', 'rag', 'hybrid'
  "use_firecrawl": true,
  "max_pages": 20,
}
```

### 7.5 Deep Research Service

**File:** `api/server/services/DeepResearch/ResearchService.js`

```javascript
class DeepResearchService {
  async conductResearch(request) {
    const {
      task,
      search_mode,
      rag_collection_id,
      search_provider,
      use_firecrawl,
    } = request;

    const results = {
      rag_results: [],
      web_results: [],
      firecrawl_results: [],
      synthesized_answer: '',
      sources: [],
    };

    // Step 1: RAG Search (if enabled)
    if (search_mode === 'rag' || search_mode === 'hybrid') {
      if (rag_collection_id) {
        results.rag_results = await this.searchRAG(rag_collection_id, task);
      }
    }

    // Step 2: Web Search (if enabled)
    if (search_mode === 'web' || search_mode === 'hybrid') {
      results.web_results = await this.searchWeb(task, search_provider);
    }

    // Step 3: Firecrawl (if enabled and URLs found)
    if (use_firecrawl && results.web_results.length > 0) {
      const urls = results.web_results.slice(0, 5).map(r => r.url);
      results.firecrawl_results = await this.scrapeUrls(urls);
    }

    // Step 4: Synthesize answer
    results.synthesized_answer = await this.synthesizeAnswer(task, results);
    results.sources = this.formatSources(results);

    return results;
  }

  async searchRAG(collectionId, query) {
    const response = await fetch(`${process.env.RAG_API_URL}/search`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        collection_id: collectionId,
        query,
        top_k: 10,
        search_type: 'hybrid',
      }),
    });
    return await response.json();
  }

  async searchWeb(query, provider) {
    const ProviderClass = this.getProvider(provider);
    const instance = new ProviderClass();
    return await instance.search(query, { max_results: 10 });
  }

  async scrapeUrls(urls) {
    const firecrawl = new FirecrawlService();
    const results = [];

    for (const url of urls) {
      try {
        const result = await firecrawl.scrapeUrl(url, {
          onlyMainContent: true,
          timeout: 30000,
        });
        if (result.success) {
          results.push({ url, content: result.markdown });
        }
      } catch (error) {
        console.error(`Failed to scrape ${url}:`, error);
      }
    }

    return results;
  }

  async synthesizeAnswer(query, results) {
    // Use LLM to synthesize answer from all sources
    const context = this.buildContext(results);
    const prompt = `
Based on the following research results, provide a comprehensive answer to: "${query}"

Include citations to sources.
If there are contradictions, mention them.
Prioritize authoritative sources (gov.il, standards.org.il).

Research Results:
${context}
`;

    const response = await this.callLLM(prompt);
    return response;
  }
}
```

### 7.6 Firecrawl Integration for Deep Research

**Use Cases:**
1. **Full-page content extraction** - Get complete article text from search results
2. **Sitemap crawling** - Crawl entire websites for comprehensive research
3. **Hebrew content optimization** - Better handling of Hebrew websites

**Implementation:**
```javascript
// In research pipeline
if (request.use_firecrawl) {
  // Scrape top search results for full content
  const topUrls = results.web_results
    .slice(0, request.max_pages || 20)
    .map(r => r.url);

  const scrapePromises = topUrls.map(url =>
    firecrawl.scrapeUrl(url, {
      formats: ['markdown'],
      onlyMainContent: true,
      waitFor: 2000,  // Wait for JS to load
    })
  );

  const scrapeResults = await Promise.all(scrapePromises);
  results.firecrawl_results = scrapeResults
    .filter(r => r.success)
    .map((r, i) => ({
      url: topUrls[i],
      content: r.markdown,
      metadata: r.metadata,
    }));
}
```

### 7.7 Frontend UI Components

**File:** `client/src/components/DeepResearch/`

```
client/src/components/DeepResearch/
├── ResearchForm.jsx          # Research query form
├── SearchModeSelector.jsx    // RAG/Web/Hybrid selector
├── ProviderSelector.jsx      // Search provider selector
├── ResearchProgress.jsx      // Real-time progress
├── ResearchResults.jsx       // Results display
├── SourceList.jsx            // Sources with citations
├── ReportView.jsx            // Full report view
├── ReportExport.jsx          // Export options
└── ResearchChat.jsx          // Chat with results
```

### 7.8 Environment Variables

```bash
# Deep Research
GPT_RESEARCHER_URL=http://gpt_researcher:8004  # Optional
SEARXNG_URL=http://searxng:8080
FIRECRAWL_URL=http://firecrawl-api:3002
RETRIEVER=searxng  # or tavily, duckduckgo
TAVILY_API_KEY=
SEARCH_LANGUAGE=he
```

### 7.9 Implementation Tasks

- [ ] **7.9.1** Create research session database tables
- [ ] **7.9.2** Implement research service orchestration
- [ ] **7.9.3** Integrate SearXNG search
- [ ] **7.9.4** Integrate RAG collection search
- [ ] **7.9.5** Integrate Firecrawl scraping
- [ ] **7.9.6** Build answer synthesis with LLM
- [ ] **7.9.7** Create research query UI
- [ ] **7.9.8** Build progress tracking UI
- [ ] **7.9.9** Create results and report UI
- [ ] **7.9.10** Add chat with research results
- [ ] **7.9.11** Implement export functionality (PDF, DOCX, Markdown)

**Estimated Effort:** 7-10 days

---

## Enhancement 8: Side Menu Navigation

**Reference:** Arish-v3 `frontend/src/components/dr-modules/DRModulesMenu.tsx`

### 8.1 Requirements

Implement comprehensive side menu navigation:
- Chat
- Deep Research
- Settings
- Knowledgebase (RAG Collections)
- Blueprints Takeoff
- Dashboard

### 8.2 Menu Structure

**File:** `client/src/components/SideMenu/ArishMenu.jsx`

```javascript
const modules = [
  {
    id: 'chat',
    name: 'Chat',
    icon: '💬',
    path: '/chat',
    status: 'active',
  },
  {
    id: 'deep-research',
    name: 'Deep Research',
    icon: '🔍',
    path: '/deep-research',
    status: 'active',
  },
  {
    id: 'knowledgebase',
    name: 'Knowledgebase',
    icon: '📚',
    path: '/knowledgebase',
    status: 'active',
    subItems: [
      { id: 'collections', name: 'Collections', icon: '📁', path: '/knowledgebase/collections' },
      { id: 'upload', name: 'Upload', icon: '📤', path: '/knowledgebase/upload' },
      { id: 'search', name: 'Search', icon: '🔎', path: '/knowledgebase/search' },
    ],
  },
  {
    id: 'blueprints',
    name: 'Blueprints Takeoff',
    icon: '📐',
    path: '/blueprints',
    status: 'active',
    subItems: [
      { id: 'upload', name: 'Upload', icon: '📤', path: '/blueprints/upload' },
      { id: 'review', name: 'Review', icon: '👁️', path: '/blueprints/review' },
      { id: 'export', name: 'Export', icon: '📥', path: '/blueprints/export' },
    ],
  },
  {
    id: 'dashboard',
    name: 'Dashboard',
    icon: '📊',
    path: '/dashboard',
    status: 'active',
  },
  {
    id: 'settings',
    name: 'Settings',
    icon: '⚙️',
    path: '/settings',
    status: 'active',
    subItems: [
      { id: 'llm-providers', name: 'LLM Providers', icon: '🤖', path: '/settings/llm-providers' },
      { id: 'search', name: 'Search', icon: '🌐', path: '/settings/search' },
      { id: 'general', name: 'General', icon: '⚙️', path: '/settings/general' },
    ],
  },
];
```

### 8.3 Route Configuration

**File:** `client/src/routes.jsx`

```javascript
const routes = [
  // Chat
  {
    path: '/chat',
    element: <ChatPage />,
  },
  {
    path: '/chat/:conversationId',
    element: <ChatPage />,
  },

  // Deep Research
  {
    path: '/deep-research',
    element: <DeepResearchPage />,
  },
  {
    path: '/deep-research/:id',
    element: <ResearchResultsPage />,
  },

  // Knowledgebase
  {
    path: '/knowledgebase',
    element: <KnowledgebasePage />,
  },
  {
    path: '/knowledgebase/collections',
    element: <CollectionsListPage />,
  },
  {
    path: '/knowledgebase/collections/:id',
    element: <CollectionDetailPage />,
  },
  {
    path: '/knowledgebase/upload',
    element: <UploadPage />,
  },

  // Blueprints Takeoff
  {
    path: '/blueprints',
    element: <BlueprintsPage />,
  },
  {
    path: '/blueprints/upload',
    element: <BlueprintUploadPage />,
  },
  {
    path: '/blueprints/review/:id',
    element: <QuantityReviewPage />,
  },

  // Settings
  {
    path: '/settings',
    element: <SettingsPage />,
  },
  {
    path: '/settings/llm-providers',
    element: <LLMProvidersPage />,
  },
  {
    path: '/settings/search',
    element: <SearchSettingsPage />,
  },

  // Dashboard
  {
    path: '/dashboard',
    element: <DashboardPage />,
  },
];
```

### 8.4 System Status Monitoring

**File:** `client/src/components/Dashboard/SystemStatus.jsx`

```javascript
const SystemStatus = () => {
  const [status, setStatus] = useState({
    api: 'healthy',
    database: 'healthy',
    searxng: 'healthy',
    firecrawl: 'healthy',
    rag_api: 'healthy',
  });

  return (
    <div className="system-status">
      <StatusCard
        name="API"
        status={status.api}
        icon="🔌"
      />
      <StatusCard
        name="Database"
        status={status.database}
        icon="🗄️"
      />
      <StatusCard
        name="SearXNG"
        status={status.searxng}
        icon="🔍"
      />
      <StatusCard
        name="Firecrawl"
        status={status.firecrawl}
        icon="🕷️"
      />
      <StatusCard
        name="RAG API"
        status={status.rag_api}
        icon="📊"
      />
    </div>
  );
};
```

### 8.5 Implementation Tasks

- [ ] **8.5.1** Create side menu component structure
- [ ] **8.5.2** Implement navigation routing
- [ ] **8.5.3** Build module menu items
- [ ] **8.5.4** Add submenu support
- [ ] **8.5.5** Create dashboard page
- [ ] **8.5.6** Implement system status monitoring
- [ ] **8.5.7** Add responsive design for mobile
- [ ] **8.5.8** Test navigation flow
- [ ] **8.5.9** Add keyboard shortcuts
- [ ] **8.5.10** Implement menu customization

**Estimated Effort:** 3-4 days

---

## Implementation Timeline (Backend + UI)

### Phase 1: Foundation (Week 1-3)
**Backend:**
- Enhancement 1: LLM Gateway (5-7 days)
- Enhancement 2: SearXNG Integration (2-3 days)
- Enhancement 8: Side Menu Navigation Backend (2 days)

**UI:**
- Enhancement 1 UI: LLM Gateway (5-6 days) - parallel
- Enhancement 8 UI: Side Menu (7-8 days) - parallel

**Total Phase 1:** 3 weeks

### Phase 2: RAG & Search (Week 4-7)
**Backend:**
- Enhancement 4: RAG Collections (7-10 days)
- Enhancement 5: Chat with RAG/Search (5-7 days)
- Enhancement 3: Firecrawl Integration (2-3 days)

**UI:**
- Enhancement 2 UI: SearXNG (2 days)
- Enhancement 4 UI: RAG Collections (13-14 days) - parallel
- Enhancement 5 UI: Chat Extensions (6-7 days) - parallel

**Total Phase 2:** 4 weeks

### Phase 3: Advanced Features (Week 8-13)
**Backend:**
- Enhancement 6: Blueprints Takeoff (5-7 days)
- Enhancement 7: Deep Research (7-10 days)

**UI:**
- Enhancement 3 UI: Firecrawl (2-3 days)
- Enhancement 6 UI: Blueprints Takeoff (9 days) - parallel
- Enhancement 7 UI: Deep Research (17 days) - parallel

**Total Phase 3:** 6 weeks

### Overall Timeline

| Phase | Duration | Backend Days | UI Days | Total |
|-------|----------|--------------|---------|-------|
| Phase 1: Foundation | Week 1-3 | 9-12 | 12-14 | 3 weeks |
| Phase 2: RAG & Search | Week 4-7 | 14-20 | 21-23 | 4 weeks |
| Phase 3: Advanced | Week 8-13 | 12-17 | 28-29 | 6 weeks |
| **Total** | **Week 1-13** | **35-49** | **61-66** | **13 weeks (~3 months)** |

**Total Estimated Effort:**
- Backend: 35-49 days
- UI: 61-66 days (498 hours)
- **Combined: 96-115 days (~3 months with parallel development)**

---

## Dependencies and Prerequisites

### Infrastructure
- Docker and Docker Compose
- PostgreSQL with PGVector (already in docker-compose.yml)
- Redis (for Firecrawl and rate limiting)
- MinIO or local storage for files

### External Services
- Search engine API keys (optional): Google, Bing
- LLM provider API keys (optional): OpenAI, Anthropic, Google, etc.

### Environment Variables Summary

```bash
# LLM Gateway
LLM_GATEWAY_URL=http://api:3080/api/settings
API_KEY_ENCRYPTION_KEY=your-encryption-key

# SearXNG
SEARXNG_SECRET=changeme
SEARXNG_URL=http://searxng:8080
SEARCH_LANGUAGE=he

# Firecrawl
FIRECRAWL_URL=http://firecrawl-api:3002

# RAG
RAG_API_URL=http://rag_api:8000
RAG_PORT=8000

# Vision
VISION_MODEL=gemini-2.5-flash
OCR_LANGUAGE=heb+eng
```

---

## Testing Strategy

### Unit Tests
- API endpoint tests
- Service layer tests
- Utility function tests

### Integration Tests
- Database integration tests
- Docker service integration tests
- External API integration tests

### End-to-End Tests
- User workflow tests
- Multi-step process tests
- Cross-browser tests

### Performance Tests
- Load testing for search
- RAG query performance
- File upload performance

---

## Risk Assessment

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| LibreChat upgrade breaks compatibility | High | Medium | Pin LibreChat version, test upgrades |
| SearXNG rate limiting by search engines | Medium | High | Use API keys, implement caching |
| Firecrawl resource intensive | Medium | Medium | Implement rate limiting, resource quotas |
| Vision LLM accuracy for Hebrew | High | Medium | Fine-tune prompts, add manual review |
| RAG performance with large collections | Medium | Medium | Implement pagination, caching |

---

## Success Metrics

- [ ] All 8 enhancements implemented and tested
- [ ] 100% of API endpoints documented
- [ ] 90%+ test coverage for new code
- [ ] Hebrew language support throughout
- [ ] Performance benchmarks met:
  - RAG search < 2 seconds
  - Web search < 3 seconds
  - Blueprint analysis < 30 seconds
- [ ] User acceptance testing passed

---

## Next Steps

1. **Review and approve this plan**
2. **Set up development environment**
3. **Create Git branches for each enhancement**
4. **Begin Phase 1 implementation**
5. **Weekly progress reviews**
6. **User testing after each phase**

---

**Document Location:** `E:\Business\code\Arish-v4\docs\initial-enhancement.md`  
**Status:** Ready for Review  
**Last Updated:** 2026-03-22
