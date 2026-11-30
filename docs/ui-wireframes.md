# Arish-v4 UI Wireframes - Functional Diagrams

**Version:** 2.0 - Production Ready  
**Created:** 2026-03-22  
**Type:** Functional Wireframes (No Mockups)

---

## Wireframe Legend

```
┌─────────────┐
│  Component  │  = UI Component (React)
└─────────────┘

┌─────────────┐
│  useQuery   │  = React Query hook (data fetching)
└─────────────┘

┌─────────────┐
│  useMutation│  = React Query hook (updates)
└─────────────┘

───────>       = Data flow / API call

[Button]       = Interactive element
[Input]        = Form input
[Select]       = Dropdown
[Toggle]       = Boolean toggle
```

---

## 1. LLM Gateway Settings

### 1.1 LLM Providers Page

```
┌─────────────────────────────────────────────────────────────────┐
│  LLMProvidersPage                                               │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  useQuery('/api/settings/providers')                      │ │
│  └───────────────────────────────────────────────────────────┘ │
│                             │                                   │
│                             ▼                                   │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  ProviderList                                             │ │
│  │  ┌─────────────────────────────────────────────────────┐  │ │
│  │  │  ProviderCard (per provider from API)               │  │ │
│  │  │  ┌───────────────────────────────────────────────┐  │  │ │
│  │  │  │  Provider Name (from DB)                      │  │  │ │
│  │  │  │  API Base URL (from DB)                       │  │  │ │
│  │  │  │  Status: 🟢/🔴 (from test_status in DB)       │  │  │ │
│  │  │  │                                               │  │  │ │
│  │  │  │  [Edit] [Test Connection] [Delete]            │  │  │ │
│  │  │  │    │           │                │             │  │  │ │
│  │  │  │    │           └───────────────┐│             │  │  │ │
│  │  │  │    │                           ▼│             │  │  │ │
│  │  │  │    │                    useMutation         │  │  │ │
│  │  │  │    │                    POST /test           │  │  │ │
│  │  │  │    │                           │             │  │  │ │
│  │  │  │    ▼                           ▼             │  │  │ │
│  │  │  │  navigate              invalidateQueries      │  │  │ │
│  │  │  │  /edit/:id                                    │  │  │ │
│  │  │  └───────────────────────────────────────────────┘  │  │ │
│  │  └─────────────────────────────────────────────────────┘  │ │
│  │                                                            │ │
│  │  [+ Add Provider]                                          │ │
│  │       │                                                    │ │
│  │       └─> navigate /create                                 │ │
│  └───────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  Task-Model Assignments                                   │ │
│  │  useQuery('/api/settings/task-models')                    │ │
│  │                                                            │ │
│  │  Chat Completion:  [Select ▼] (models from DB)            │ │
│  │  Vision:           [Select ▼] (models from DB)            │ │
│  │  Embedding:        [Select ▼] (models from DB)            │ │
│  │  Rerank:           [Select ▼] (models from DB)            │ │
│  │                                                            │ │
│  │  [Save Changes]                                            │ │
│  │       │                                                    │ │
│  │       └─> useMutation PUT /api/settings/task-models        │ │
│  └───────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

### 1.2 Provider Create/Edit Dialog

```
┌─────────────────────────────────────────────────────────────────┐
│  ProviderDialog                                                 │
│                                                                 │
│  if (editMode):                                                 │
│    useQuery('/api/settings/providers/:id')                      │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  ProviderForm                                             │ │
│  │                                                            │ │
│  │  Provider Type:                                            │ │
│  │  [Select ▼] (fixed list: Google, OpenRouter, Grok, etc.)  │ │
│  │       │                                                    │ │
│  │       └─> Sets api_base_url automatically                 │ │
│  │                                                            │ │
│  │  Provider Name:                                            │ │
│  │  [Input] (validated: unique, required)                     │ │
│  │       │                                                    │ │
│  │       └─> POST/PUT validation                             │ │
│  │                                                            │ │
│  │  API Base URL:                                             │ │
│  │  [Input] (validated: URL format, required)                 │ │
│  │       │                                                    │ │
│  │       └─> POST/PUT validation                             │ │
│  │                                                            │ │
│  │  API Key:                                                  │ │
│  │  [Input type="password"] (encrypted before send)           │ │
│  │       │                                                    │ │
│  │       └─> Encrypted with API_KEY_ENCRYPTION_KEY           │ │
│  │                                                            │ │
│  │  [Cancel]  [Save Provider]                                 │ │
│  │     │           │                                          │ │
│  │     │           └─> useMutation                            │ │
│  │     │               POST/PUT /api/settings/providers       │ │
│  │     │               │                                      │ │
│  │     │               └─> onSuccess:                         │ │
│  │     │                   - invalidateQueries                │ │
│  │     │                   - Show import models button        │ │
│  │     │                                                      │ │
│  │     └─> onClose()                                          │ │
│  │                                                            │ │
│  │  After Save:                                               │ │
│  │  ┌─────────────────────────────────────────────────────┐  │ │
│  │  │  Provider saved! Import models?                     │  │ │
│  │  │  [Import Models]                                     │  │ │
│  │  │       │                                              │  │ │
│  │  │       └─> useMutation                                │  │ │
│  │  │           POST /api/settings/providers/:id/import    │  │ │
│  │  │           │                                          │  │ │
│  │  │           └─> Fetches models from provider API       │  │ │
│  │  │               Saves to llm_models table              │  │ │
│  │  └─────────────────────────────────────────────────────┘  │ │
│  └───────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

---

## 2. RAG Collections Management

### 2.1 Collections List Page

```
┌─────────────────────────────────────────────────────────────────┐
│  KnowledgebasePage                                              │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  useQuery('/api/rag/collections')                         │ │
│  │       │                                                   │ │
│  │       └─> Fetches from rag_collections table (DB)         │ │
│  └───────────────────────────────────────────────────────────┘ │
│                             │                                   │
│                             ▼                                   │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  CollectionsList                                          │ │
│  │  ┌─────────────────────────────────────────────────────┐  │ │
│  │  │  CollectionCard (per collection from API)           │  │ │
│  │  │  ┌───────────────────────────────────────────────┐  │  │ │
│  │  │  │  📁 Collection Name (from DB)                 │  │  │ │
│  │  │  │  Type: project/global/standards (from DB)     │  │  │ │
│  │  │  │  Files: 23 (from files count)                 │  │  │ │
│  │  │  │  Chunks: 12,450 (from embedding_stats)        │  │  │ │
│  │  │  │                                               │  │  │ │
│  │  │  │  [Search] [⋮ Menu]                            │  │  │ │
│  │  │  │    │         │                                │  │  │ │
│  │  │  │    │         └─> [Edit] [Delete] [Settings]   │  │  │ │
│  │  │  │    │                                           │  │  │ │
│  │  │  │    └─> navigate                                │  │  │ │
│  │  │  │        /collections/:id/search                 │  │  │ │
│  │  │  └───────────────────────────────────────────────┘  │  │ │
│  │  └─────────────────────────────────────────────────────┘  │ │
│  │                                                            │ │
│  │  [+ Create Collection]                                     │ │
│  │       │                                                    │ │
│  │       └─> useNavigate /collections/create                  │ │
│  └───────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

### 2.2 Collection Detail Page

```
┌─────────────────────────────────────────────────────────────────┐
│  CollectionDetailPage (:id)                                     │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  useQuery('/api/rag/collections/:id')                     │ │
│  │       │                                                   │ │
│  │       └─> Collection data + files                         │ │
│  └───────────────────────────────────────────────────────────┘ │
│           │                                                     │
│           ▼                                                     │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  CollectionHeader                                         │ │
│  │  📁 Collection Name (from DB)                             │ │
│  │  Type: project (from DB)                                  │ │
│  │  [Settings] [⋮]                                           │ │
│  │     │                                                      │ │
│  │     └─> navigate /collections/:id/settings                 │ │
│  └───────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌───────────────────────────┐ ┌─────────────────────────────┐ │
│  │  Files Panel              │ │  Settings Panel             │ │
│  │                           │ │                             │ │
│  │  useQuery('/api/rag/      │ │  useQuery('/api/rag/        │ │
│  │    collections/:id/files')│ │    collections/:id/         │ │
│  │       │                   │ │    settings')               │ │
│  │       ▼                   │ │       │                     │ │
│  │  ┌─────────────────────┐  │ │       ▼                     │ │
│  │  │  FileList           │  │ │  ┌───────────────────────┐  │ │
│  │  │  ┌───────────────┐  │  │ │  │ Search Type:          │  │ │
│  │  │  │ 📄 file1.pdf  │  │  │ │  │ [Hybrid       ▼]      │  │ │
│  │  │  │    2.3 MB     │  │  │ │  │ (from settings)       │  │ │
│  │  │  │    ✓ Complete │  │  │ │  │                       │  │ │
│  │  │  │    [View] [⋮] │  │  │ │  │ Top K: [10    ]       │  │ │
│  │  │  └───────────────┘  │  │ │  │ (from settings)       │  │ │
│  │  │  ┌───────────────┐  │  │ │  │                       │  │ │
│  │  │  │ 📄 file2.pdf  │  │  │ │  │ Rerank: [✓] Enabled   │  │ │
│  │  │  │    1.8 MB     │  │  │ │  │ (from settings)       │  │ │
│  │  │  │    ⏳ 45%     │  │  │ │  │                       │  │ │
│  │  │  │    [View] [⋮] │  │  │ │  │ Vector Weight: 70%    │  │ │
│  │  │  └───────────────┘  │  │ │  │ BM25 Weight: 30%      │  │ │
│  │  │  ┌───────────────┐  │  │ │  │ (from settings)       │  │ │
│  │  │  │ + Upload      │  │  │ │  │                       │  │ │
│  │  │  │    │          │  │  │ │  │ [Preview Chunking]    │  │ │
│  │  │  │    └─>        │  │  │ │  │    │                  │  │ │
│  │  │  │    useNavigate│  │  │ │  │    └─> POST           │  │ │
│  │  │  │    /upload    │  │  │ │  │    /preview-chunk     │  │ │
│  │  │  └───────────────┘  │  │ │  │                       │  │ │
│  │  └─────────────────────┘  │ │  │ [Re-embed] [Clear]    │  │ │
│  │                           │ │  │    │         │         │  │ │
│  │                           │ │  │    └─> POST  └─> POST  │  │ │
│  │                           │ │  └───────────────────────┘  │ │
│  └───────────────────────────┘ └─────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

### 2.3 Collection Settings - Chunking

```
┌─────────────────────────────────────────────────────────────────┐
│  ChunkSettingsPanel (:id)                                       │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  useQuery('/api/rag/collections/:id/settings')            │ │
│  │       │                                                   │ │
│  │       └─> Returns search_policy.chunk_settings            │ │
│  └───────────────────────────────────────────────────────────┘ │
│           │                                                     │
│           ▼                                                     │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  ChunkingSettingsForm                                     │ │
│  │                                                            │ │
│  │  Delimiter:                                                │ │
│  │  [Select ▼] (options: \n\n, \n, ., custom)                 │ │
│  │       │                                                    │ │
│  │       └─> Bound to form state                             │ │
│  │                                                            │ │
│  │  Max Chunk Length:                                         │ │
│  │  [Slider ●────────] [1024]                                 │ │
│  │       │              │                                      │ │
│  │       │              └─> Synced with slider                │ │
│  │       │                                                    │ │
│  │       └─> Range: 100-4096                                  │ │
│  │                                                            │ │
│  │  Chunk Overlap:                                            │ │
│  │  [Slider ●──────] [50]                                     │ │
│  │       │            │                                        │ │
│  │       │            └─> Synced with slider                  │ │
│  │       │                                                    │ │
│  │       └─> Range: 0-500                                     │ │
│  │                                                            │ │
│  │  Replace Consecutive Whitespace: [✓]                       │ │
│  │  Delete URLs and Emails: [ ]                               │ │
│  │  Chunk in QA Format: [ ]                                   │ │
│  │                                                            │ │
│  │  ┌─────────────────────────────────────────────────────┐  │ │
│  │  │  Preview Results                                    │  │ │
│  │  │  [Preview Chunking]                                  │  │ │
│  │  │       │                                              │  │ │
│  │  │       └─> useMutation                                │  │ │
│  │  │           POST /api/rag/collections/:id/preview-chunk│  │ │
│  │  │           Request: { text: string, settings: obj }   │  │ │
│  │  │           Response: { chunks: string[] }             │  │ │
│  │  └─────────────────────────────────────────────────────┘  │ │
│  │                                                            │ │
│  │  [Cancel]  [Save Changes]                                  │ │
│  │     │           │                                          │ │
│  │     │           └─> useMutation                            │ │
│  │     │               PUT /api/rag/collections/:id/settings  │ │
│  │     │               Request: { chunk_settings: obj }       │ │
│  │     │               │                                      │ │
│  │     │               └─> onSuccess:                         │ │
│  │     │                   - invalidateQueries                │ │
│  │     │                   - toast.success()                  │ │
│  │     │                                                      │ │
│  │     └─> navigate back                                      │ │
│  └───────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

---

## 3. Chat with RAG/Search

### 3.1 Chat Interface with Search Controls

```
┌─────────────────────────────────────────────────────────────────┐
│  ChatInterface (:conversationId)                                │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  ChatMessages (existing LibreChat)                        │ │
│  │  ┌─────────────────────────────────────────────────────┐  │ │
│  │  │  Message (user)                                     │  │ │
│  │  │  Message (assistant)                                │  │ │
│  │  │    ├─> content (from DB)                            │  │ │
│  │  │    └─> If has rag_sources:                          │  │ │
│  │  │        ┌─────────────────────────────────────────┐   │  │ │
│  │  │        │  MessageSources Component               │   │  │ │
│  │  │        │  useQuery('/api/chat/sources/:msgId')   │   │  │ │
│  │  │        │                                         │   │  │ │
│  │  │        │  Sources (3):                           │   │  │ │
│  │  │        │  ┌───────────────────────────────────┐  │   │  │ │
│  │  │        │  │ [1] 📄 document.pdf (RAG)        │  │   │  │ │
│  │  │        │  │     Chunk 23 • Score: 95%        │  │   │  │ │
│  │  │        │  │     "Content snippet..."         │  │   │  │ │
│  │  │        │  │     [View]                       │  │   │  │ │
│  │  │        │  └───────────────────────────────────┘  │   │  │ │
│  │  │        │  ┌───────────────────────────────────┐  │   │  │ │
│  │  │        │  │ [2] 🌐 example.com (Web)         │  │   │  │ │
│  │  │        │  │     Score: 88%                   │  │   │  │ │
│  │  │        │  │     "Content snippet..."         │  │   │  │ │
│  │  │        │  │     [Visit]                      │  │   │  │ │
│  │  │        │  └───────────────────────────────────┘  │   │  │ │
│  │  │        └─────────────────────────────────────────┘   │  │ │
│  │  └─────────────────────────────────────────────────────┘  │ │
│  └───────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  ChatInput                                                │ │
│  │                                                            │ │
│  │  ┌─────────────────────────────────────────────────────┐  │ │
│  │  │  Search Controls                                    │  │ │
│  │  │  ┌───────────────────────────────────────────────┐  │  │ │
│  │  │  │  Search Mode:                                 │  │  │ │
│  │  │  │  [Select ▼]                                   │  │  │ │
│  │  │  │    Options:                                   │  │  │ │
│  │  │  │    - None (LLM only)                          │  │  │ │
│  │  │  │    - RAG (collection search)                  │  │  │ │
│  │  │  │    - Web (internet search)                    │  │  │ │
│  │  │  │    - Hybrid (RAG + Web)                       │  │  │ │
│  │  │  │    │                                          │  │  │ │
│  │  │  │    └─> Bound to form state                    │  │  │ │
│  │  │  │        Triggers API call on change:           │  │  │ │
│  │  │  │        PUT /api/chat/conversations/:id/search │  │  │ │
│  │  │  └───────────────────────────────────────────────┘  │  │ │
│  │  │                                                      │  │ │
│  │  │  ┌───────────────────────────────────────────────┐  │  │ │
│  │  │  │  RAG Collection: (if RAG/Hybrid selected)     │  │  │ │
│  │  │  │  [Select ▼]                                   │  │  │ │
│  │  │  │    useQuery('/api/rag/collections')           │  │  │ │
│  │  │  │    Options from API response                  │  │  │ │
│  │  │  │    │                                          │  │  │ │
│  │  │  │    └─> Bound to form state                    │  │  │ │
│  │  │  └───────────────────────────────────────────────┘  │  │ │
│  │  │                                                      │  │ │
│  │  │  ┌───────────────────────────────────────────────┐  │  │ │
│  │  │  │  Web Provider: (if Web/Hybrid selected)       │  │  │ │
│  │  │  │  [Select ▼]                                   │  │  │ │
│  │  │  │    useQuery('/api/chat/search/providers')     │  │  │ │
│  │  │  │    Options: SearXNG, Google, DuckDuckGo       │  │  │ │
│  │  │  │    │                                          │  │  │ │
│  │  │  │    └─> Bound to form state                    │  │  │ │
│  │  │  └───────────────────────────────────────────────┘  │  │ │
│  │  └─────────────────────────────────────────────────────┘  │ │
│  │                                                            │ │
│  │  ┌─────────────────────────────────────────────────────┐  │ │
│  │  │  [📎] [📁 Context Files]  Type message...  [Send]   │  │ │
│  │  │    │     │                                          │  │ │
│  │  │    │     └─> useQuery('/api/chat/conversations/     │  │ │
│  │  │    │                    :id/context-files')         │  │ │
│  │  │    │                                                 │  │ │
│  │  │    └─> File upload (existing LibreChat)              │  │ │
│  │  └─────────────────────────────────────────────────────┘  │ │
│  └───────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

---

## 4. Deep Research

### 4.1 Research Form with Real-time Progress

```
┌─────────────────────────────────────────────────────────────────┐
│  DeepResearchPage                                               │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  ResearchForm (initial state)                             │ │
│  │                                                            │ │
│  │  Research Question:                                        │ │
│  │  ┌─────────────────────────────────────────────────────┐  │ │
│  │  │  [Textarea]                                          │  │ │
│  │  │  Required, min 20 chars                              │  │ │
│  │  └─────────────────────────────────────────────────────┘  │ │
│  │                                                            │ │
│  │  Search Mode:                                              │ │
│  │  ○ Web Only   ○ RAG Only   ● Hybrid   ○ LLM Only          │ │
│  │    │                                                         │ │
│  │    └─> useMutation PUT /api/deep-research/settings          │ │
│  │                                                            │ │
│  │  RAG Collection: (if RAG/Hybrid)                           │ │
│  │  [Select ▼]                                                │ │
│  │    useQuery('/api/rag/collections')                        │ │
│  │                                                            │ │
│  │  Search Provider:                                          │ │
│  │  [Select ▼]                                                │ │
│  │    useQuery('/api/deep-research/search-providers')         │ │
│  │                                                            │ │
│  │  Advanced Options:                                         │ │
│  │  ┌─────────────────────────────────────────────────────┐  │ │
│  │  │  Max Results: [10    ] (range: 1-50)                │  │ │
│  │  │  Tone: [Objective      ▼]                           │  │ │
│  │  │  ☑ Use Firecrawl for full-page extraction           │  │ │
│  │  │  Max Pages to Scrape: [20    ] (range: 1-100)       │  │ │
│  │  └─────────────────────────────────────────────────────┘  │ │
│  │                                                            │ │
│  │  [Start Research]                                          │ │
│  │       │                                                    │ │
│  │       └─> useMutation                                      │ │
│  │           POST /api/deep-research/research                 │ │
│  │           Request: { task, search_mode, collection_id,     │ │
│  │                      provider, options }                   │ │
│  │           Response: { session_id }                         │ │
│  │           │                                                │ │
│  │           └─> navigate /deep-research/:session_id          │ │
│  └───────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  ResearchProgress (after starting)                        │ │
│  │                                                            │ │
│  │  useQuery('/api/deep-research/:session_id/progress')      │ │
│  │    Poll every 2 seconds                                    │ │
│  │                                                            │ │
│  │  ┌─────────────────────────────────────────────────────┐  │ │
│  │  │  Step 1: ✓ Search RAG Collection                    │  │ │
│  │  │  │  Found 15 relevant chunks                        │  │ │
│  │  │  │                                                  │  │ │
│  │  │  │  useQuery('/api/rag/search')                     │  │ │
│  │  │  │  POST { collection_id, query, top_k: 10 }        │  │ │
│  │  │  │  Response: { results: [...] }                    │  │ │
│  │  │                                                      │  │ │
│  │  │  Step 2: ✓ Web Search                               │  │ │
│  │  │  │  Found 23 web results                            │  │ │
│  │  │  │                                                  │  │ │
│  │  │  │  useQuery('/api/web/search')                     │  │ │
│  │  │  │  POST { query, provider: 'searxng' }             │  │ │
│  │  │  │  Response: { results: [...] }                    │  │ │
│  │  │                                                      │  │ │
│  │  │  Step 3: ⏳ Firecrawl Scraping (8/20 pages)         │  │ │
│  │  │  │  ████████████░░░░░░░░░░░░ 40%                   │  │ │
│  │  │  │                                                  │  │ │
│  │  │  │  useQuery('/api/firecrawl/status/:job_id')       │  │ │
│  │  │  │  Response: { status, progress, results }         │  │ │
│  │  │                                                      │  │ │
│  │  │  Step 4: ○ Synthesize Answer                        │  │ │
│  │  │     Waiting for scraping to complete...              │  │ │
│  │  └─────────────────────────────────────────────────────┘  │ │
│  │                                                            │ │
│  │  Sources Found: 38                                         │ │
│  │    │                                                       │ │
│  │    └─> From progress API response                          │ │
│  │                                                            │ │
│  │  Estimated time remaining: 2-3 minutes                     │ │
│  │    │                                                       │ │
│  │    └─> Calculated on server, sent in progress API          │ │
│  └───────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
```

---

## 5. Blueprints Takeoff

### 5.1 Quantity Review with Editable Table

```
┌─────────────────────────────────────────────────────────────────┐
│  QuantityReviewPage (:takeoffId)                                │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  useQuery('/api/takeoff/:id')                             │ │
│  │       │                                                   │ │
│  │       └─> Returns takeoff data + components               │ │
│  └───────────────────────────────────────────────────────────┘ │
│           │                                                     │
│           ▼                                                     │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  CategoryTabs                                             │ │
│  │  [All] [קונסטרוקציה] [פתחים] [אינסטלציה] [חשמל]           │ │
│  │    │                                                       │ │
│  │    └─> Filter parameter for components query               │ │
│  └───────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  ComponentTable                                           │ │
│  │  useQuery('/api/takeoff/:id/components?category=...')     │ │
│  │                                                            │ │
│  │  ┌─────────────────────────────────────────────────────┐  │ │
│  │  │  ComponentRow (per component from API)              │  │ │
│  │  │  ┌───────────────────────────────────────────────┐  │  │ │
│  │  │  │  Category    (from DB)                        │  │  │ │
│  │  │  │  Element     (from DB)                        │  │  │ │
│  │  │  │  Quantity    [Input] (editable)               │  │  │ │
│  │  │  │               │                               │  │  │ │
│  │  │  │               └─> useMutation                 │  │  │ │
│  │  │  │                   PUT /api/takeoff/components │  │  │ │
│  │  │  │                   Request: { quantity }       │  │  │ │
│  │  │  │                                               │  │  │ │
│  │  │  │  Unit          (from DB)                      │  │  │ │
│  │  │  │  Confidence    92% ✓ (from DB)                │  │  │ │
│  │  │  │                < 80%: 79% ⚠️ [Edit]           │  │  │ │
│  │  │  │                       │                       │  │  │ │
│  │  │  │                       └─> Opens edit dialog    │  │  │ │
│  │  │  │                                               │  │  │ │
│  │  │  │  Actions: [Save] [Delete]                     │  │  │ │
│  │  │  └───────────────────────────────────────────────┘  │  │ │
│  │  └─────────────────────────────────────────────────────┘  │ │
│  │                                                            │ │
│  │  [Add Component]                                           │ │
│  │       │                                                    │ │
│  │       └─> Opens dialog                                     │ │
│  │           useMutation POST /api/takeoff/components         │ │
│  └───────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐ │
│  │  SummaryPanel                                             │ │
│  │  Total Elements: 376 (calculated from components)         │ │
│  │  Needs Review: 12 (count where confidence < 80%)          │ │
│  │  Estimated Accuracy: 89% (calculated)                     │ │
│  └───────────────────────────────────────────────────────────┘ │
│                                                                 │
│  [Reject & Re-analyze]  [Export BOM]  [✓ Approve]              │
│    │                      │               │                    │
│    │                      │               └─> useMutation      │
│    │                      │                   PUT /approve     │
│    │                      │                                     │
│    │                      └─> useMutation                      │
│    │                          POST /export                     │
│    │                          Response: Blob (file)            │
│    │                                                             │
│    └─> useMutation                                              │
│        POST /re-analyze                                         │
└─────────────────────────────────────────────────────────────────┘
```

---

## 6. System Settings Architecture

### 6.1 Settings Hierarchy

```
┌─────────────────────────────────────────────────────────────────┐
│  System Settings (Database-Driven)                              │
│                                                                 │
│  system_settings table:                                         │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  setting_id  | category  | setting_key  | setting_value  │  │
│  │  ─────────────────────────────────────────────────────── │  │
│  │  set_001     | llm       | default_model| {"llm": "..."} │  │
│  │  set_002     | search    | provider     | "searxng"      │  │
│  │  set_003     | rag       | chunk_size   | 1024           │  │
│  │  set_004     | feature   | deep_research| true           │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                 │
│  All settings accessed via:                                    │
│  GET  /api/settings/system                                     │
│  GET  /api/settings/system/:category                           │
│  PUT  /api/settings/system/:category                           │
│                                                                 │
│  No hardcoded defaults - all values from database               │
└─────────────────────────────────────────────────────────────────┘
```

### 6.2 Module Settings Pages

```
┌─────────────────────────────────────────────────────────────────┐
│  Module Settings Architecture                                   │
│                                                                 │
│  Each module has dedicated settings page:                       │
│                                                                 │
│  Chat Settings:                                                 │
│  /settings/chat                                                 │
│  ├─ useQuery('/api/settings/system/chat')                      │
│  ├─ Search mode defaults                                        │
│  ├─ Citation preferences                                        │
│  └─ Authority stack configuration                               │
│                                                                 │
│  Deep Research Settings:                                        │
│  /settings/deep-research                                        │
│  ├─ useQuery('/api/settings/system/deep-research')             │
│  ├─ Default search mode                                         │
│  ├─ Max results default                                         │
│  ├─ Firecrawl enabled/disabled                                  │
│  └─ Report format default                                       │
│                                                                 │
│  RAG Settings:                                                  │
│  /settings/rag                                                  │
│  ├─ useQuery('/api/settings/system/rag')                       │
│  ├─ Default chunk settings                                      │
│  ├─ Default retrieval settings                                  │
│  └─ Embedding model selection                                   │
│                                                                 │
│  Blueprint Settings:                                            │
│  /settings/blueprint                                            │
│  ├─ useQuery('/api/settings/system/blueprint')                 │
│  ├─ Vision model selection                                      │
│  ├─ OCR language settings                                       │
│  └─ Accuracy threshold                                          │
│                                                                 │
│  ALL settings stored in system_settings table                   │
│  NO hardcoded defaults                                          │
└─────────────────────────────────────────────────────────────────┘
```

---

## Wireframe Implementation Rules

### All Components Must:

1. **Fetch data from API** - No hardcoded values
2. **Handle loading states** - Show progress indicators
3. **Handle error states** - Display error messages
4. **Validate input** - Client and server-side validation
5. **Invalidate queries** - Refresh data after mutations
6. **Use Zustand for UI state only** - No API data in store

### No Mockups Means:

- ❌ No fake data in components
- ❌ No hardcoded provider lists
- ❌ No hardcoded model names
- ❌ No static settings values
- ❌ No placeholder buttons without API calls
- ❌ No stub functions

### Every Control Element Must:

1. **Have a data source** - API endpoint or database
2. **Have validation** - Input validation rules
3. **Have error handling** - Error state display
4. **Have loading state** - Progress indication
5. **Have success feedback** - Toast/notification
6. **Invalidate cache** - Refresh related queries

---

**Document Location:** `E:\Business\code\Arish-v4\docs\ui-wireframes.md`  
**Status:** Production Ready  
**Last Updated:** 2026-03-22
