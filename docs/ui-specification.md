# Arish-v4 UI Specification

**Version:** 2.0 - Production Ready
**Created:** 2026-03-22
**Updated:** 2026-03-22
**Companion to:** `initial-enhancement.md`
**Framework:** React + TypeScript + Tailwind CSS
**State Management:** Zustand (LibreChat standard)

---

## CRITICAL UI PRINCIPLES

### 🚫 NO MOCKUPS/STUBS/PLACEHOLDERS

**Every UI component must:**
1. ✅ **Connect to real API** - No hardcoded data
2. ✅ **Handle loading states** - Show progress during async operations
3. ✅ **Handle errors** - Display meaningful error messages
4. ✅ **Validate input** - Client-side validation before API call
5. ✅ **Show real data** - All data from API responses

### 🚫 NO HARDCODED VALUES

**All UI values must be:**
1. ✅ **Fetched from API** - Dynamic data loading
2. ✅ **Bound to state** - Zustand store updates
3. ✅ **Reactive** - UI updates on state changes
4. ✅ **Configurable** - No fixed values in component code

### ✅ API-FIRST UI ARCHITECTURE

```
UI Component Flow:
┌──────────────┐
│  Component   │
│   Mounts     │
└──────┬───────┘
       │
       ▼
┌──────────────┐
│  Zustand     │
│  Store Check │
└──────┬───────┘
       │
       ├───────┐
       │       │
    Has Data   No Data
       │       │
       │       ▼
       │  ┌──────────────┐
       │  │ API Call     │
       │  │ (React Query)│
       │  └──────┬───────┘
       │         │
       │         ▼
       │  ┌──────────────┐
       │  │ Update Store │
       │  └──────┬───────┘
       │         │
       └─────────┘
         │
         ▼
┌──────────────┐
│   Render     │
│   Component  │
└──────────────┘
```

### ✅ COMPONENT STRUCTURE (No Mockups)

```typescript
// Template for ALL components
interface ComponentProps {
  // No hardcoded data - all from API
  data?: DataType;  // Optional - fetched in component
  onDataUpdate?: (data: DataType) => void;  // Callback for changes
}

const Component: React.FC<ComponentProps> = () => {
  // 1. Fetch data from API (via React Query)
  const { data, isLoading, error } = useQuery({
    queryKey: ['key'],
    queryFn: fetchFromAPI,
  });

  // 2. Get state from Zustand
  const store = useStore();

  // 3. Mutations for updates
  const mutation = useMutation({
    mutationFn: updateAPI,
    onSuccess: (newData) => {
      store.updateData(newData);  // Update Zustand
      queryClient.invalidateQueries(['key']);  // Refresh
    },
  });

  // 4. Loading state
  if (isLoading) return <LoadingSpinner />;

  // 5. Error state
  if (error) return <ErrorMessage error={error.message} />;

  // 6. Render with real data
  return (
    <div>
      {data.items.map(item => (
        <Item
          key={item.id}
          value={item.value}  // Real data from API
          onChange={(newValue) => mutation.mutate({ id: item.id, value: newValue })}
        />
      ))}
    </div>
  );
};
```

---

## Architecture Overview

### UI Layer Structure

```
┌─────────────────────────────────────────────────────────────┐
│                    LibreChat Base UI                        │
│  (Existing chat interface, authentication, settings)        │
└─────────────────────────────────────────────────────────────┘
                              │
                              ├──────────────────────────────┐
                              │                              │
                              ▼                              ▼
┌─────────────────────────────────────────┐  ┌─────────────────────────────────────────┐
│         Arish Modules Layer             │  │         Arish Features Layer            │
│  (Side menu, navigation, routing)       │  │  (Chat extensions, RAG, Search)         │
└─────────────────────────────────────────┘  └─────────────────────────────────────────┘
                              │                              │
                              └──────────────┬───────────────┘
                                             │
                                             ▼
┌─────────────────────────────────────────────────────────────┐
│              Arish Shared Components Layer                  │
│  (Common UI elements, design system, utilities)             │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│              State Management Layer (Zustand)               │
│  (Stores: llmProviders, ragCollections, research, etc.)     │
└─────────────────────────────────────────────────────────────┘
```

---

## Component Hierarchy

### Top-Level Structure

```
App
├── Layout
│   ├── Sidebar (Arish Side Menu)
│   ├── TopNav (User profile, notifications)
│   └── MainContent
│       ├── Chat Module (existing LibreChat)
│       ├── Deep Research Module
│       ├── Knowledgebase Module
│       ├── Blueprints Module
│       ├── Dashboard Module
│       └── Settings Module
│
├── Modals (shared)
│   ├── UploadModal
│   ├── SettingsModal
│   └── ConfirmDialog
│
└── Toasts (notifications)
```

---

## Enhancement 1: LLM Gateway UI

### Component Tree

```
client/src/components/Settings/LLMProviders/
├── LLMProvidersPage.tsx           # Main page container
│   ├── ProviderList.tsx           # List of configured providers
│   │   ├── ProviderCard.tsx       # Individual provider card
│   │   │   ├── ProviderStatus.tsx # Active/Inactive indicator
│   │   │   └── ProviderActions.tsx # Edit/Delete/Test buttons
│   │   └── AddProviderButton.tsx
│   │
│   ├── ProviderDialog.tsx         # Create/Edit provider dialog
│   │   ├── ProviderForm.tsx
│   │   │   ├── ProviderSelect.tsx # Dropdown (Google, OpenRouter, etc.)
│   │   │   ├── ApiKeyInput.tsx    # Encrypted API key input
│   │   │   ├── BaseUrlInput.tsx   # Custom base URL
│   │   │   └── TestConnection.tsx # Test button + result
│   │   └── ProviderModels.tsx     # Fetch/import models
│   │
│   └── ModelSettings.tsx          # Default models per task
│       ├── TaskModelSelect.tsx    # LLM, Vision, Embedding, Rerank
│       └── ModelPriority.tsx      # Priority ordering
│
└── hooks/
    ├── useLLMProviders.ts         # Zustand store hook
    ├── useTestConnection.ts       # Connection test hook
    └── useModelImport.ts          # Model fetch hook
```

### State Management (Zustand)

```typescript
// client/src/stores/llmProviders.ts
interface LLMProvider {
  provider_id: string;
  provider_name: string;
  api_base_url: string;
  is_active: boolean;
  has_api_key: boolean;
}

interface LLMModel {
  model_id: string;
  provider_id: string;
  model_name: string;
  model_type: 'llm' | 'embedding' | 'vision' | 'rerank';
  context_window: number;
  is_active: boolean;
}

interface SystemModelSettings {
  task_type: 'llm' | 'embedding' | 'vision' | 'rerank';
  model_id: string;
  priority: number;
}

interface LLMProvidersStore {
  // State
  providers: LLMProvider[];
  models: LLMModel[];
  settings: SystemModelSettings[];
  loading: boolean;
  error: string | null;

  // Actions
  fetchProviders: () => Promise<void>;
  createProvider: (data: CreateProviderDTO) => Promise<void>;
  updateProvider: (id: string, data: UpdateProviderDTO) => Promise<void>;
  deleteProvider: (id: string) => Promise<void>;
  testConnection: (id: string) => Promise<TestResult>;
  importModels: (providerId: string) => Promise<void>;
  updateSettings: (settings: SystemModelSettings[]) => Promise<void>;
  refreshSettings: () => Promise<void>;
}
```

### API Integration

```typescript
// API endpoints
const llmProvidersAPI = {
  list: () => api.get('/api/settings/providers'),
  get: (id: string) => api.get(`/api/settings/providers/${id}`),
  create: (data: CreateProviderDTO) => api.post('/api/settings/providers', data),
  update: (id: string, data: UpdateProviderDTO) => 
    api.put(`/api/settings/providers/${id}`, data),
  delete: (id: string) => api.delete(`/api/settings/providers/${id}`),
  test: (id: string) => api.post(`/api/settings/providers/${id}/test`),
  importModels: (providerId: string) => 
    api.post(`/api/settings/providers/${providerId}/import`),
  
  getModels: (type?: string) => 
    api.get(`/api/settings/models${type ? `/${type}` : ''}`),
  getSettings: () => api.get('/api/settings'),
  refreshSettings: () => api.post('/api/settings/refresh'),
  updateSettings: (settings: SystemModelSettings[]) => 
    api.post('/api/settings/models', settings),
};
```

### 1.3 LLM Providers Page - Functional Wireframe

**Component:** `LLMProvidersPage.tsx`

**Data Flow:**
```
┌─────────────────────────────────────────────────────────────┐
│  LLMProvidersPage                                           │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  Component Tree:                                            │
│  LLMProvidersPage                                           │
│  ├─ useQuery('/api/settings/providers')                    │
│  ├─ ProviderList                                            │
│  │  ├─ useQuery('/api/settings/providers')                 │
│  │  └─ ProviderCard[]                                      │
│  │     ├─ useMutation('test-provider')                     │
│  │     ├─ useMutation('delete-provider')                   │
│  │     └─ ProviderStatus (real-time from DB)               │
│  │                                                          │
│  └─ AddProviderButton                                       │
│     └─ useMutation('create-provider')                       │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

**API Connections:**
```typescript
// Data fetching
const { data: providers, isLoading } = useQuery({
  queryKey: ['llm-providers'],
  queryFn: () => api.get('/api/settings/providers'),
});

// Actions
const testMutation = useMutation({
  mutationFn: (providerId: string) =>
    api.post(`/api/settings/providers/${providerId}/test`),
  onSuccess: (result, providerId) => {
    // Update provider status in DB
    api.put(`/api/settings/providers/${providerId}`, {
      test_status: result.success ? 'success' : 'failed',
      last_tested: new Date().toISOString(),
    });
    queryClient.invalidateQueries(['llm-providers']);
  },
});

const deleteMutation = useMutation({
  mutationFn: (providerId: string) =>
    api.delete(`/api/settings/providers/${providerId}`),
  onSuccess: () => {
    queryClient.invalidateQueries(['llm-providers']);
    queryClient.invalidateQueries(['llm-models']);
  },
});
```

**Control Elements (All Wired to API):**

| Element | Type | API Endpoint | Action |
|---------|------|--------------|--------|
| Provider List | `useQuery` | `GET /api/settings/providers` | Fetch & display |
| Add Provider Button | `useNavigate` | N/A | Open dialog |
| Provider Card | Display | N/A | Show provider info |
| Edit Button | `useNavigate` | N/A | Open edit dialog |
| Test Button | `useMutation` | `POST /api/settings/providers/:id/test` | Test connection |
| Delete Button | `useMutation` | `DELETE /api/settings/providers/:id` | Delete provider |
| Status Indicator | Display | From DB `test_status` | Show last test result |

**Provider Dialog - API Connections:**

```typescript
// Create/Update Provider Dialog
const ProviderDialog: React.FC<{ providerId?: string }> = ({ providerId }) => {
  const isEdit = !!providerId;

  // Fetch existing provider data (if editing)
  const { data: provider } = useQuery({
    queryKey: ['provider', providerId],
    queryFn: () => api.get(`/api/settings/providers/${providerId}`),
    enabled: isEdit,
  });

  // Create/Update mutation
  const mutation = useMutation({
    mutationFn: (data: ProviderFormData) =>
      isEdit
        ? api.put(`/api/settings/providers/${providerId}`, data)
        : api.post('/api/settings/providers', data),
    onSuccess: () => {
      queryClient.invalidateQueries(['llm-providers']);
      onClose();
    },
  });

  // Import models mutation (after provider created)
  const importMutation = useMutation({
    mutationFn: () =>
      api.post(`/api/settings/providers/${providerId}/import`),
    onSuccess: (result) => {
      queryClient.invalidateQueries(['llm-models']);
      toast.success(`Imported ${result.imported} models. Activate them in Models settings.`);
    },
  });

  return (
    <Dialog>
      <ProviderForm
        initialData={provider}
        onSubmit={(data) => mutation.mutate(data)}
        onImport={() => importMutation.mutate()}
      />
    </Dialog>
  );
};
```

**Form Controls (All Validated & API-Connected):**

| Control | Validation | API Field | Required |
|---------|------------|-----------|----------|
| Provider Name | Unique check | `provider_name` | ✅ |
| Provider Type | Dropdown (fixed list) | `provider_id` | ✅ |
| API Base URL | URL format | `api_base_url` | ✅ |
| API Key | Min length check | `api_key_encrypted` | If required |
| Enable Provider | Boolean | `is_active` | ✅ |
| Import Models | Button (post-create) | `POST /import` | Optional |

**State Management (Zustand):**

```typescript
// No data in store - all via React Query
// Store only for UI state
interface LLMProvidersUIStore {
  // UI State (not API data)
  isDialogOpen: boolean;
  editingProviderId: string | null;
  selectedProviderType: string | null;

  // Actions
  openDialog: (providerId?: string) => void;
  closeDialog: () => void;
  setSelectedProviderType: (type: string) => void;
}
```

### Implementation Tasks

| Task ID | Component | Priority | Est. Hours |
|---------|-----------|----------|------------|
| UI-1.1 | LLMProvidersPage container | High | 4 |
| UI-1.2 | ProviderList + ProviderCard | High | 6 |
| UI-1.3 | ProviderDialog + form | High | 8 |
| UI-1.4 | ApiKeyInput (encrypted) | High | 4 |
| UI-1.5 | TestConnection component | High | 3 |
| UI-1.6 | ModelSettings UI | Medium | 4 |
| UI-1.7 | Zustand store + hooks | High | 6 |
| UI-1.8 | API integration | High | 4 |
| UI-1.9 | Loading/Error states | Medium | 2 |
| UI-1.10 | Responsive design | Low | 2 |

**Total:** 43 hours (~5-6 days)

---

## Enhancement 2: SearXNG UI

### Component Tree

```
client/src/components/Settings/Search/
├── SearchSettingsPage.tsx         # Main settings page
│   ├── SearchProviderSelect.tsx   # Provider dropdown
│   ├── SearXNGConfig.tsx          # SearXNG specific settings
│   │   ├── InstanceUrlInput.tsx   # SearXNG URL
│   │   ├── LanguageSelect.tsx     # Language selector
│   │   └── EngineList.tsx         # Enabled engines
│   │
│   └── SearchProvidersStatus.tsx  # Provider health status
│
└── hooks/
    └── useSearchProviders.ts      # Search providers hook
```

### Integration Points

```typescript
// Add to existing chat interface
client/src/components/Chat/
├── WebSearchToggle.tsx            # Enable/disable web search
└── SearchProviderSelector.tsx     # Select provider (SearXNG, Google, etc.)
```

### UI Mockup

```
┌─────────────────────────────────────────────────────────────┐
│  Settings / Search                                          │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  Default Search Provider                                    │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  [SearXNG              ▼]                           │   │
│  │                                                     │   │
│  │  🟢 SearXNG (Self-hosted)                          │   │
│  │  🟡 Google Custom Search                            │   │
│  │  🟡 DuckDuckGo                                      │   │
│  │  🔴 Brave Search (no API key)                      │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  SearXNG Configuration                                      │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Instance URL:  [http://searxng:8080           ]    │   │
│  │  Language:      [Hebrew                     ▼]     │   │
│  │  Autocomplete:  [Google                    ▼]     │   │
│  │                                                     │   │
│  │  Enabled Engines:                                   │   │
│  │  ☑ Google        ☑ Bing       ☑ DuckDuckGo        │   │
│  │  ☑ Wikipedia    ☑ Google Scholar  ☐ Yandex        │   │
│  │                                                     │   │
│  │  [Test Connection]  [Save]                         │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### Implementation Tasks

| Task ID | Component | Priority | Est. Hours |
|---------|-----------|----------|------------|
| UI-2.1 | SearchSettingsPage | Medium | 3 |
| UI-2.2 | SearchProviderSelect | Medium | 2 |
| UI-2.3 | SearXNGConfig form | Medium | 3 |
| UI-2.4 | WebSearchToggle (chat) | Medium | 2 |
| UI-2.5 | Zustand store | Low | 2 |
| UI-2.6 | API integration | Medium | 2 |

**Total:** 14 hours (~2 days)

---

## Enhancement 3: Firecrawl UI

### Component Tree

```
client/src/components/WebScraping/
├── FirecrawlSettings.tsx          # Settings panel
│   ├── InstanceUrlInput.tsx       # Firecrawl API URL
│   ├── ProxyConfig.tsx            # Proxy settings
│   └── StatusIndicator.tsx        # Service health
│
├── WebScraperPanel.tsx            # Manual scraping UI
│   ├── UrlInput.tsx               # URL to scrape
│   ├── ScrapeOptions.tsx          # Scraping options
│   ├── ScrapeResults.tsx          # Results display
│   │   ├── MarkdownView.tsx       # Markdown preview
│   │   └── MetadataView.tsx       # Page metadata
│   │
│   └── CrawlStatus.tsx            # Crawl job status
│       ├── ProgressBar.tsx
│       └── ResultsList.tsx
│
└── hooks/
    └── useFirecrawl.ts            # Firecrawl operations hook
```

### UI Mockup

```
┌─────────────────────────────────────────────────────────────┐
│  Deep Research / Web Scraper                                │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  Scrape Webpage                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  URL: [https://example.co.il/page              ]    │   │
│  │                                                     │   │
│  │  Options:                                           │   │
│  │  ☑ Extract main content only                       │   │
│  │  ☐ Wait for JavaScript (ms): [2000    ]            │   │
│  │  ☐ Timeout (seconds): [30       ]                  │   │
│  │                                                     │   │
│  │  [Scrape]                                           │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  Results                                                    │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  ✅ Success - Scraped in 2.3s                       │   │
│  │                                                     │   │
│  │  Title: Example Page Title                         │   │
│  │  Description: Page description...                  │   │
│  │                                                     │   │
│  │  ┌──────────────────────────────────────────────┐  │   │
│  │  │  Content (Markdown)                          │  │   │
│  │  │  ──────────────────────────────────────────  │  │   │
│  │  │  # Example Page                              │  │   │
│  │  │  This is the content...                      │  │   │
│  │  │  [Copy] [Download]                           │  │   │
│  │  └──────────────────────────────────────────────┘  │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### Implementation Tasks

| Task ID | Component | Priority | Est. Hours |
|---------|-----------|----------|------------|
| UI-3.1 | FirecrawlSettings | Low | 2 |
| UI-3.2 | WebScraperPanel | Medium | 4 |
| UI-3.3 | UrlInput + validation | Medium | 2 |
| UI-3.4 | ScrapeResults display | Medium | 3 |
| UI-3.5 | CrawlStatus monitor | Low | 3 |
| UI-3.6 | Zustand store | Low | 2 |
| UI-3.7 | API integration | Medium | 2 |

**Total:** 18 hours (~2-3 days)

---

## Enhancement 4: RAG Collections UI

### Component Tree (Detailed)

```
client/src/components/RAG/
├── KnowledgebasePage.tsx          # Main page (collections list)
│   ├── CollectionsList.tsx        # Grid/list of collections
│   │   ├── CollectionCard.tsx     # Collection summary
│   │   │   ├── CollectionIcon.tsx # Type-based icon
│   │   │   ├── FileCount.tsx      # File count badge
│   │   │   └── CollectionMenu.tsx # Actions dropdown
│   │   │
│   │   └── CreateCollectionButton.tsx
│   │
│   ├── CollectionCreate.tsx       # Create dialog
│   │   ├── CollectionForm.tsx
│   │   │   ├── NameInput.tsx
│   │   │   ├── TypeSelect.tsx     # project/global/standards
│   │   │   └── DescriptionInput.tsx
│   │   │
│   │   └── InitialSettings.tsx    # Default chunking/retrieval
│   │
│   └── CollectionDetail.tsx       # Collection view
│       ├── CollectionHeader.tsx   # Name, type, actions
│       ├── FilesTable.tsx         # Advanced file management (arish-v3 replication)
│       │   ├── FileList.tsx       # Files with progress tracking
│       │   │   ├── FileItem.tsx   # Individual file row
│       │   │   │   ├── FileIcon.tsx
│       │   │   │   ├── FileStatus.tsx # Embedding status
│       │   │   │   ├── FileActions.tsx # Delete/Download/Settings
│       │   │   │   └── EmbeddingProgress.tsx
│       │   │   │
│       │   │   └── UploadButton.tsx
│       │   │
│       │   ├── FilesFilter.tsx    # Filter by status
│       │   ├── FilesSort.tsx      # Sort controls
│       │   ├── FilesSearch.tsx    # Search files
│       │   ├── FilesPagination.tsx
│       │   └── EmbeddingProgressPanel.tsx  # Overall progress
│       │
│       ├── CollectionSettings.tsx # Settings tabs (arish-v3 replication)
│       │   ├── ChunkSettingsTab.tsx
│       │   │   ├── EmbeddingModelSelect.tsx
│       │   │   ├── DelimiterInput.tsx
│       │   │   ├── ChunkSizeSlider.tsx
│       │   │   ├── OverlapSlider.tsx
│       │   │   ├── WhitespaceSwitch.tsx
│       │   │   ├── DeleteURLsSwitch.tsx
│       │   │   ├── QAFormatSwitch.tsx
│       │   │   ├── QALanguageSelect.tsx
│       │   │   └── PreviewChunkButton.tsx
│       │   │
│       │   ├── IndexMethodTab.tsx
│       │   │   ├── HighQualityCard.tsx
│       │   │   └── FastCard.tsx
│       │   │
│       │   ├── RetrievalSettingsTab.tsx
│       │   │   ├── SearchTypeCards.tsx
│       │   │   ├── RerankStrategyCards.tsx
│       │   │   ├── RerankModelSelect.tsx
│       │   │   ├── TopKSlider.tsx
│       │   │   ├── ScoreThresholdToggle.tsx
│       │   │   └── ScoreThresholdSlider.tsx
│       │   │
│       │   └── WeightsSettings.tsx
│       │       ├── VectorWeightSlider.tsx
│       │       └── KeywordWeightSlider.tsx
│       │
│       └── ChunkPreviewDialog.tsx  # Preview chunking results
│           ├── ChunkList.tsx
│           └── ChunkDetail.tsx     # RTL support
│
├── SearchPanel.tsx                # Search interface
│   ├── SearchInput.tsx
│   ├── SearchFilters.tsx          # Collection, date, type filters
│   ├── SearchResults.tsx
│   │   ├── ResultItem.tsx
│   │   │   ├── ResultScore.tsx
│   │   │   ├── ResultContent.tsx
│   │   │   └── ResultSource.tsx
│   │   │
│   │   └── ResultsPagination.tsx
│   │
│   └── SearchStats.tsx            # Timing, count, etc.
│
└── hooks/
    ├── useRAGCollections.ts       # Collections store
    ├── useRAGFiles.ts             # Files store (arish-v3 replication)
    ├── useRAGSearch.ts            # Search operations
    └── useChunkPreview.ts         # Preview hook
```

### 4.1 Advanced File Management (Arish-v3 Replication)

**See dedicated specification:** `rag-file-management.md`

**Complete file management system replicated from Arish-v3:**
- ✅ File upload (batch up to 50 files)
- ✅ Files table with metadata
- ✅ File actions (view, download, delete, toggle)
- ✅ File filtering & sorting
- ✅ Embedding progress tracking (auto-refresh 5s)
- ✅ Collection settings (chunk, index, retrieval)
- ✅ RTL support for Hebrew/Arabic
- ✅ All components wired to real APIs

**Key Components:**
- `FilesTable.tsx` - Main file list display
- `FileList.tsx` - Files with progress tracking
- `FilesFilter.tsx` - Filter by status
- `FilesSort.tsx` - Sort controls
- `FilesSearch.tsx` - Search files
- `FilesPagination.tsx` - Pagination
- `EmbeddingProgressPanel.tsx` - Overall progress
- `CollectionSettings.tsx` - Settings dialog
- `ChunkSettingsTab.tsx` - Chunking configuration
- `IndexMethodTab.tsx` - Index method selection
- `RetrievalSettingsTab.tsx` - Retrieval configuration
- `PreviewChunkDialog.tsx` - Chunk preview

**API Endpoints:**
- `POST /api/rag/upload` - Upload files
- `GET /api/rag/collections/:id/files` - List files
- `DELETE /api/rag/files/:id` - Delete file
- `GET /api/rag/files/:id/preview` - Preview file
- `GET /api/rag/files/:id/download` - Download file
- `PUT /api/rag/files/:id/toggle` - Toggle retrieval
- `GET /api/rag/collections/:id/settings` - Get settings
- `PUT /api/rag/collections/:id/settings/chunk` - Update chunk settings
- `PUT /api/rag/collections/:id/settings/retrieval` - Update retrieval settings
- `POST /api/rag/collections/:id/preview-chunk` - Preview chunking

### State Management

```typescript
// client/src/stores/ragCollections.ts
interface RAGCollection {
  collection_id: string;
  user_id: string;
  name: string;
  collection_type: 'project' | 'global' | 'standards' | 'chat';
  embedding_model_id: string;
  search_policy: SearchPolicy;
  file_count: number;
  created_at: string;
}

interface SearchPolicy {
  chunk_settings: ChunkSettings;
  retrieval_settings: RetrievalSettings;
  vector_weight: number;
  bm25_weight: number;
}

interface ChunkSettings {
  delimiter: string;
  max_chunk_length: number;
  chunk_overlap: number;
  replace_consecutive_whitespace: boolean;
  delete_urls_emails: boolean;
  chunk_qa_format: boolean;
  qa_format_language: string;
}

interface RetrievalSettings {
  search_type: 'hybrid' | 'vector' | 'bm25';
  rerank_strategy: 'rerank_model' | 'none';
  top_k: number;
  score_threshold_enabled: boolean;
  score_threshold: number;
}

interface RAGFile {
  file_id: string;
  collection_id: string;
  filename: string;
  file_size: number;
  mime_type: string;
  embedding_status: 'pending' | 'processing' | 'completed' | 'failed';
  chunk_count: number;
  embedding_progress: number; // 0-100
  created_at: string;
}

interface RAGSearchResult {
  content: string;
  score: number;
  file_id: string;
  filename: string;
  chunk_index: number;
  metadata: Record<string, any>;
}

interface RAGCollectionsStore {
  // State
  collections: RAGCollection[];
  files: RAGFile[];
  searchResults: RAGSearchResult[];
  loading: boolean;
  error: string | null;
  uploadProgress: Map<string, number>;

  // Actions
  fetchCollections: () => Promise<void>;
  createCollection: (data: CreateCollectionDTO) => Promise<void>;
  updateCollection: (id: string, data: UpdateCollectionDTO) => Promise<void>;
  deleteCollection: (id: string) => Promise<void>;
  fetchFiles: (collectionId: string) => Promise<void>;
  uploadFiles: (collectionId: string, files: File[]) => Promise<void>;
  deleteFile: (fileId: string) => Promise<void>;
  search: (collectionId: string, query: string, options: SearchOptions) => Promise<void>;
  previewChunking: (collectionId: string, text: string) => Promise<ChunkPreviewResult>;
  updateSettings: (collectionId: string, settings: SearchPolicy) => Promise<void>;
  reEmbed: (collectionId: string, modelId: string) => Promise<void>;
  clearCache: (collectionId: string) => Promise<void>;
}
```

### UI Mockup - Collections List

```
┌─────────────────────────────────────────────────────────────┐
│  Knowledgebase                                              │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  + Create Collection                                │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  My Collections                                             │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────┐ │
│  │  📁 Project A   │  │  📚 Standards   │  │  🌍 Global  │ │
│  │                 │  │                 │  │             │ │
│  │  23 files       │  │  156 files      │  │  45 files   │ │
│  │  12,450 chunks  │  │  89,230 chunks  │  │  23,100     │ │
│  │                 │  │                 │  │             │ │
│  │  [Search] [⋮]   │  │  [Search] [⋮]   │  │  [Search]   │ │
│  └─────────────────┘  └─────────────────┘  └─────────────┘ │
│                                                             │
│  ┌─────────────────┐  ┌─────────────────┐                  │
│  │  💬 Chat Context│  │  📋 Form Fill   │                  │
│  │                 │  │                 │                  │
│  │  8 files        │  │  34 files       │                  │
│  │  3,200 chunks   │  │  15,670 chunks  │                  │
│  │                 │  │                 │                  │
│  │  [Search] [⋮]   │  │  [Search] [⋮]   │                  │
│  └─────────────────┘  └─────────────────┘                  │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### UI Mockup - Collection Detail

```
┌─────────────────────────────────────────────────────────────┐
│  ← Back to Collections                                      │
│                                                             │
│  📁 Project A                          [Settings] [⋮]      │
│  Project collection • 23 files • 12,450 chunks             │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  🔍 Search in collection...                         │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  Files                           ┌──────────────────────┐  │
│  ┌─────────────────────────────┐ │ Settings             │  │
│  │ 📄 document1.pdf            │ │ ───────────────────  │  │
│  │    2.3 MB • 234 chunks      │ │ Search Type: Hybrid  │  │
│  │    ✅ Completed             │ │ Top K: 10            │  │
│  │    [View] [Download] [⋮]    │ │ Rerank: Enabled      │  │
│  ├─────────────────────────────┤ │ Vector Weight: 70%   │  │
│  │ 📄 document2.pdf            │ │ BM25 Weight: 30%     │  │
│  │    1.8 MB • 189 chunks      │ │                      │  │
│  │    ⏳ Processing (45%)      │ │ [Preview Chunking]   │  │
│  │    [View] [Download] [⋮]    │ │ [Re-embed]          │  │
│  ├─────────────────────────────┤ │ [Clear Cache]        │  │
│  │ 📄 image1.png               │ │                      │  │
│  │    512 KB • 12 chunks       │ └──────────────────────┘  │
│  │    ✅ Completed             │                            │
│  │    [View] [Download] [⋮]    │                            │
│  ├─────────────────────────────┤                            │
│  │                             │                            │
│  │  + Upload Files             │                            │
│  │                             │                            │
│  └─────────────────────────────┘                            │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### Implementation Tasks

| Task ID | Component | Priority | Est. Hours |
|---------|-----------|----------|------------|
| UI-4.1 | KnowledgebasePage container | High | 4 |
| UI-4.2 | CollectionsList + cards | High | 6 |
| UI-4.3 | CollectionCreate dialog | High | 6 |
| UI-4.4 | CollectionDetail page | High | 8 |
| UI-4.5 | FileList + FileItem | High | 6 |
| UI-4.6 | FileStatus + progress | Medium | 4 |
| UI-4.7 | CollectionSettings tabs | High | 8 |
| UI-4.8 | ChunkSettings form | Medium | 4 |
| UI-4.9 | RetrievalSettings form | Medium | 4 |
| UI-4.10 | WeightsSettings sliders | Medium | 3 |
| UI-4.11 | ChunkPreview component | Medium | 6 |
| UI-4.12 | SearchPanel | High | 8 |
| UI-4.13 | SearchResults display | High | 6 |
| UI-4.14 | UploadPanel | High | 6 |
| UI-4.15 | UploadQueue + progress | Medium | 4 |
| UI-4.16 | Zustand store + hooks | High | 10 |
| UI-4.17 | API integration | High | 6 |
| UI-4.18 | Loading/Error states | Medium | 3 |
| UI-4.19 | Responsive design | Low | 3 |

**Total:** 105 hours (~13-14 days)

---

## Enhancement 5: Chat with RAG/Search UI

### Component Tree

```
client/src/components/Chat/
├── ChatInterface.tsx              # Main chat (extends LibreChat)
│   ├── ChatInput.tsx              # Extended with search options
│   │   ├── SearchModeToggle.tsx   # RAG/Web/Hybrid/None
│   │   ├── RAGCollectionSelect.tsx # Collection dropdown
│   │   └── SearchProviderSelect.tsx # Provider dropdown
│   │
│   ├── ChatMessage.tsx            # Message display
│   │   ├── MessageContent.tsx
│   │   ├── MessageSources.tsx     # Citations display
│   │   │   ├── SourceList.tsx
│   │   │   └── SourceExpand.tsx
│   │   │
│   │   └── MessageActions.tsx
│   │
│   ├── ChatSettings.tsx           # Advanced settings panel
│   │   ├── AuthorityStack.tsx     # Source priority order
│   │   ├── VerificationSettings.tsx
│   │   └── CacheSettings.tsx
│   │
│   └── ContextFilesPanel.tsx      # Context-only files
│       ├── ContextFileList.tsx
│       └── ContextFileUpload.tsx
│
└── hooks/
    ├── useChatSearch.ts           # Search mode operations
    ├── useRAGCollectionSelect.ts  # Collection selection
    └── useContextFiles.ts         # Context file management
```

### UI Mockup - Chat with Search

```
┌─────────────────────────────────────────────────────────────┐
│  Chat: Project A Discussion                                  │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  [Messages area - existing LibreChat]                      │
│                                                             │
├─────────────────────────────────────────────────────────────┤
│  ┌─────────────────────────────────────────────────────┐   │
│  │  🔍 Web Search: [Off  ▼]  Collection: [None  ▼]    │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Type your message...                               │   │
│  │                                                     │   │
│  │  [📎] [📁 Context Files]                    [Send]  │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  ─────────────────────────────────────────────────────────  │
│                                                             │
│  Search Mode Options (when enabled):                       │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  ○ RAG Only (collection search)                     │   │
│  │  ○ Web Only (internet search)                       │   │
│  │  ● Hybrid (RAG + Web)                               │   │
│  │  ○ None (LLM only)                                  │   │
│  │                                                     │   │
│  │  Collection: [Project A                      ▼]     │   │
│  │  Web Provider: [SearXNG                      ▼]     │   │
│  │  Max Results: [10      ]                            │   │
│  │                                                     │   │
│  │  [Save as Default]  [Cancel]                        │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### UI Mockup - Message with Sources

```
┌─────────────────────────────────────────────────────────────┐
│  Assistant                                                  │
│                                                             │
│  According to Israeli building codes, electrical           │
│  installations must comply with the following             │
│  requirements: [1][2][3]                                    │
│                                                             │
│  1. Main distribution board must be accessible...          │
│  2. Circuit breakers must be rated for...                  │
│  3. Grounding resistance must not exceed...                │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  📚 Sources (3)                                     │   │
│  │  ─────────────────────────────────────────────────  │   │
│  │  [1] Israeli Standard 1006 - Electrical Installations│   │
│  │      📄 electrical_standards.pdf • Chunk 23         │   │
│  │      "Main distribution boards shall be readily...  │   │
│  │      [View]                                         │   │
│  │                                                     │   │
│  │  [2] Building Code Section 5.3.2                    │   │
│  │      📄 building_codes.pdf • Chunk 45               │   │
│  │      "Circuit breaker ratings shall match the...    │   │
│  │      [View]                                         │   │
│  │                                                     │   │
│  │  [3] Government Housing Authority Guidelines        │   │
│  │      🌐 gov.il/housing/electrical                   │   │
│  │      "Grounding systems must maintain resistance... │   │
│  │      [Visit]                                        │   │
│  │                                                     │   │
│  │  [Collapse]                                         │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  [👍] [👎] [📋 Copy] [🔄 Regenerate]                       │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### Implementation Tasks

| Task ID | Component | Priority | Est. Hours |
|---------|-----------|----------|------------|
| UI-5.1 | SearchModeToggle | High | 3 |
| UI-5.2 | RAGCollectionSelect | High | 3 |
| UI-5.3 | SearchProviderSelect | Medium | 2 |
| UI-5.4 | ChatSettings panel | Medium | 4 |
| UI-5.5 | AuthorityStack UI | Low | 3 |
| UI-5.6 | MessageSources display | High | 6 |
| UI-5.7 | SourceList + SourceExpand | High | 5 |
| UI-5.8 | ContextFilesPanel | Medium | 4 |
| UI-5.9 | ContextFileUpload | Medium | 3 |
| UI-5.10 | Zustand store | High | 6 |
| UI-5.11 | API integration | High | 5 |
| UI-5.12 | Integration with existing chat | High | 8 |

**Total:** 52 hours (~6-7 days)

---

## Enhancement 6: Blueprints Takeoff UI

### Component Tree

```
client/src/components/Takeoff/
├── BlueprintsPage.tsx             # Main page
│   ├── BlueprintUpload.tsx        # Upload interface
│   │   ├── FileDropZone.tsx       # Drag-drop area
│   │   ├── FilePreview.tsx        # PDF preview
│   │   └── UploadProgress.tsx
│   │
│   ├── AnalysisProgress.tsx       # Processing status
│   │   ├── ProgressSteps.tsx      # Step indicators
│   │   └── EstimatedTime.tsx
│   │
│   ├── QuantityReview.tsx         # Review interface
│   │   ├── CategoryTabs.tsx       # קונסטרוקציה, פתחים, etc.
│   │   ├── ComponentTable.tsx     # Editable table
│   │   │   ├── ComponentRow.tsx
│   │   │   │   ├── CategoryCell.tsx
│   │   │   │   ├── ElementCell.tsx
│   │   │   │   ├── QuantityCell.tsx  # Editable
│   │   │   │   ├── UnitCell.tsx
│   │   │   │   ├── ConfidenceCell.tsx
│   │   │   │   └── ActionsCell.tsx
│   │   │   │
│   │   │   └── AddComponentRow.tsx
│   │   │
│   │   ├── SummaryPanel.tsx       # Totals and stats
│   │   └── ReviewActions.tsx      # Approve/Reject
│   │
│   ├── BOMExport.tsx              # Export interface
│   │   ├── ExportFormatSelect.tsx # CSV, Excel, JSON
│   │   ├── ExportOptions.tsx      # What to include
│   │   └── DownloadButton.tsx
│   │
│   └── TakeoffHistory.tsx         # Past takeoffs
│       ├── TakeoffCard.tsx
│       └── TakeoffActions.tsx
│
└── hooks/
    ├── useBlueprintUpload.ts
    ├── useTakeoffAnalysis.ts
    ├── useQuantityReview.ts
    └── useBOMExport.ts
```

### UI Mockup - Upload

```
┌─────────────────────────────────────────────────────────────┐
│  Blueprints Takeoff                                         │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  Upload Blueprint PDF                                       │
│  ┌─────────────────────────────────────────────────────┐   │
│  │                                                     │   │
│  │         📤 Drag & drop blueprint PDF here          │   │
│  │              or click to browse                     │   │
│  │                                                     │   │
│  │  Supported formats: PDF (max 50 MB)                │   │
│  │  Multiple files: Combine into single takeoff       │   │
│  │                                                     │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  Uploaded Files                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  📄 floor_plan.pdf           12.3 MB    [✕]        │   │
│  │  📄 electrical_plan.pdf      8.7 MB     [✕]        │   │
│  │                                                     │   │
│  │                    [Start Analysis]                 │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### UI Mockup - Quantity Review

```
┌─────────────────────────────────────────────────────────────┐
│  ← Back to Blueprints    Review Quantities                  │
│                                                             │
│  floor_plan.pdf • Analysis Complete                        │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  Categories: [All] [קונסטרוקציה] [פתחים] [אינסטלציה] [חשמל] │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Category        Element        Qty   Unit   Conf   │   │
│  │  ─────────────────────────────────────────────────  │   │
│  │  קונסטרוקציה     קירות חוץ      145   מ"א    92%   │   │
│  │  קונסטרוקציה     קירות פנים     89    מ"א    88%   │   │
│  │  קונסטרוקציה     עמודים         24    יח'    95%   │   │
│  │  פתחים           דלתות          18    יח'    91%   │   │
│  │  פתחים           חלונות         32    יח'    87%   │   │
│  │  אינסטלציה       ברזים          12    יח'    79% ⚠️ │   │
│  │  אינסטלציה       אסלות          8     יח'    94%   │   │
│  │  חשמל            נקודות חשמל    45    יח'    82%   │   │
│  │  חשמל            לוחות חשמל     3     יח'    96%   │   │
│  │                                                     │   │
│  │  [Add Row]                                          │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  Summary:                                                   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Total Elements: 376                                │   │
│  │  Needs Review: 12 (⚠️ confidence < 80%)            │   │
│  │  Estimated Accuracy: 89%                            │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  [Reject & Re-analyze]  [Export BOM]  [✓ Approve]          │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### Implementation Tasks

| Task ID | Component | Priority | Est. Hours |
|---------|-----------|----------|------------|
| UI-6.1 | BlueprintsPage container | High | 3 |
| UI-6.2 | BlueprintUpload + dropzone | High | 5 |
| UI-6.3 | FilePreview (PDF) | Medium | 4 |
| UI-6.4 | AnalysisProgress steps | Medium | 3 |
| UI-6.5 | QuantityReview page | High | 8 |
| UI-6.6 | CategoryTabs | Medium | 3 |
| UI-6.7 | ComponentTable (editable) | High | 8 |
| UI-6.8 | Editable cells (qty, unit) | High | 6 |
| UI-6.9 | Confidence indicators | Medium | 2 |
| UI-6.10 | SummaryPanel | Medium | 3 |
| UI-6.11 | ReviewActions | Medium | 2 |
| UI-6.12 | BOMExport dialog | Medium | 4 |
| UI-6.13 | TakeoffHistory | Low | 3 |
| UI-6.14 | Zustand store + hooks | High | 8 |
| UI-6.15 | API integration | High | 6 |
| UI-6.16 | Responsive design | Low | 3 |

**Total:** 71 hours (~9 days)

---

## Enhancement 7: Deep Research UI

### Component Tree

```
client/src/components/DeepResearch/
├── DeepResearchPage.tsx           # Main page
│   ├── ResearchForm.tsx           # Query form
│   │   ├── QueryInput.tsx         # Research question
│   │   ├── SearchModeSelector.tsx # Web/RAG/Hybrid
│   │   ├── ProviderSelector.tsx   # Search provider
│   │   ├── RAGCollectionSelect.tsx # Collection (if RAG)
│   │   ├── ResearchOptions.tsx    # Advanced options
│   │   │   ├── MaxResultsSlider.tsx
│   │   │   ├── ToneSelect.tsx
│   │   │   ├── UseFirecrawlToggle.tsx
│   │   │   └── MaxPagesSlider.tsx
│   │   │
│   │   └── StartResearchButton.tsx
│   │
│   ├── ResearchProgress.tsx       # Real-time progress
│   │   ├── ProgressSteps.tsx      # Search → Scrape → Synthesize
│   │   ├── CurrentStepIndicator.tsx
│   │   ├── SourcesFound.tsx       # Live counter
│   │   └── EstimatedTime.tsx
│   │
│   ├── ResearchResults.tsx        # Results display
│   │   ├── AnswerSection.tsx      # Synthesized answer
│   │   ├── SourcesList.tsx        # All sources
│   │   │   ├── SourceCard.tsx
│   │   │   │   ├── SourceTitle.tsx
│   │   │   │   ├── SourceUrl.tsx
│   │   │   │   ├── SourceSnippet.tsx
│   │   │   │   └── SourceScore.tsx
│   │   │   │
│   │   │   └── SourcesFilter.tsx  # Filter by type
│   │   │
│   │   ├── ContradictionsPanel.tsx # Detected contradictions
│   │   └── RelatedQueries.tsx     # Follow-up questions
│   │
│   ├── ReportView.tsx             # Full report
│   │   ├── ReportHeader.tsx
│   │   ├── ReportContent.tsx      # Markdown/HTML
│   │   ├── ReportSections.tsx     # Navigation
│   │   └── ReportCitations.tsx
│   │
│   ├── ReportExport.tsx           # Export options
│   │   ├── FormatSelect.tsx       # PDF, DOCX, Markdown
│   │   └── DownloadButton.tsx
│   │
│   └── ResearchChat.tsx           # Chat with results
│       ├── ChatInput.tsx
│       └── ChatMessages.tsx
│
├── ResearchHistory.tsx            # Past research
│   ├── ResearchCard.tsx
│   └── ResearchActions.tsx
│
└── hooks/
    ├── useDeepResearch.ts
    ├── useResearchProgress.ts
    ├── useResearchResults.ts
    └── useResearchChat.ts
```

### UI Mockup - Research Form

```
┌─────────────────────────────────────────────────────────────┐
│  Deep Research                                              │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  Research Question                                          │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  What are the current Israeli building code         │   │
│  │  requirements for electrical installations in        │   │
│  │  residential buildings?                              │   │
│  │                                                     │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  Search Configuration                                       │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Search Mode:                                       │   │
│  │  ○ Web Only         ○ RAG Only                      │   │
│  │  ● Hybrid (RAG + Web)  ○ Local LLM Only             │   │
│  │                                                     │   │
│  │  RAG Collection: [Project A                  ▼]     │   │
│  │  Search Provider: [SearXNG                   ▼]     │   │
│  │                                                     │   │
│  │  Advanced Options:                                  │   │
│  │  Max Results: [10      ]  Tone: [Objective    ▼]   │   │
│  │  ☑ Use Firecrawl for full-page extraction          │   │
│  │  Max Pages to Scrape: [20      ]                   │   │
│  │                                                     │   │
│  │  [Start Research]                                   │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### UI Mockup - Research Progress

```
┌─────────────────────────────────────────────────────────────┐
│  Research in Progress                                       │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  "What are the current Israeli building code requirements  │
│   for electrical installations in residential buildings?"   │
│                                                             │
│  Progress                                                   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  ✓ Step 1: Search RAG Collection                    │   │
│  │    Found 15 relevant chunks                         │   │
│  │                                                     │   │
│  │  ✓ Step 2: Web Search (SearXNG)                     │   │
│  │    Found 23 web results                             │   │
│  │                                                     │   │
│  │  ⏳ Step 3: Firecrawl Scraping (8/20 pages)         │   │
│  │    ████████████░░░░░░░░░░░░ 40%                    │   │
│  │    Scraping: gov.il/housing/electrical...           │   │
│  │                                                     │   │
│  │  ○ Step 4: Answer Synthesis                         │   │
│  │    Waiting for scraping to complete...              │   │
│  │                                                     │   │
│  │  Estimated time remaining: 2-3 minutes              │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  Sources Found: 38                                          │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  📄 Israeli Standard 1006 (RAG)                     │   │
│  │  📄 Building Code Section 5.3 (RAG)                 │   │
│  │  🌐 gov.il/housing/electrical (Web)                 │   │
│  │  🌐 standards.org.il/electrical (Web)               │   │
│  │  ... and 34 more                                    │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### UI Mockup - Research Results

```
┌─────────────────────────────────────────────────────────────┐
│  ← Back to Research    Research Results                     │
│                                                             │
│  Research: Israeli Electrical Installation Requirements    │
│  Completed in 4m 32s • 38 sources analyzed                 │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  Answer                                                     │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  According to Israeli building codes and standards, │   │
│  │  electrical installations in residential buildings  │   │
│  │  must comply with the following requirements: [1][2]│   │
│  │                                                     │   │
│  │  1. Main Distribution Board                         │   │
│  │  The main distribution board must be easily         │   │
│  │  accessible and located in a ventilated area [1].   │   │
│  │                                                     │   │
│  │  2. Circuit Breakers                                │   │
│  │  Circuit breakers must be rated for the maximum     │   │
│  │  expected load, with a minimum of 16A for lighting  │   │
│  │  circuits and 20A for power circuits [2][3].        │   │
│  │                                                     │   │
│  │  3. Grounding System                                │   │
│  │  Grounding resistance must not exceed 10 ohms,      │   │
│  │  and all metallic parts must be bonded [1][4].      │   │
│  │                                                     │   │
│  │  [Show More]                                        │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  Sources (38)                                               │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  Filter: [All ▼] [RAG ▼] [Web ▼] [Firecrawl ▼]     │   │
│  │  ─────────────────────────────────────────────────  │   │
│  │  [1] 📄 Israeli Standard 1006 - Electrical Install. │   │
│  │      RAG Collection • Score: 95%                    │   │
│  │      "Main distribution boards shall be readily...  │   │
│  │      [View Source]                                  │   │
│  │                                                     │   │
│  │  [2] 📄 Building Code Section 5.3.2                 │   │
│  │      RAG Collection • Score: 92%                    │   │
│  │      "Circuit breaker ratings shall match the...    │   │
│  │      [View Source]                                  │   │
│  │                                                     │   │
│  │  [3] 🌐 gov.il/housing/electrical-guidelines        │   │
│  │      Web (SearXNG) • Score: 88%                     │   │
│  │      Government Housing Authority official guide..  │   │
│  │      [Visit Source]                                 │   │
│  │                                                     │   │
│  │  [4] 🌐 standards.org.il/electrical-requirements    │   │
│  │      Web (SearXNG) • Score: 85%                     │   │
│  │      Standards Institution of Israel official...    │   │
│  │      [Visit Source]                                 │   │
│  │                                                     │   │
│  │  [Show All 34 Sources]                              │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  [💬 Chat with Results]  [📄 View Full Report]  [📥 Export] │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### Implementation Tasks

| Task ID | Component | Priority | Est. Hours |
|---------|-----------|----------|------------|
| UI-7.1 | DeepResearchPage container | High | 4 |
| UI-7.2 | ResearchForm | High | 6 |
| UI-7.3 | QueryInput (large text) | Medium | 2 |
| UI-7.4 | SearchModeSelector | High | 4 |
| UI-7.5 | ProviderSelector | Medium | 2 |
| UI-7.6 | ResearchOptions form | Medium | 4 |
| UI-7.7 | ResearchProgress display | High | 8 |
| UI-7.8 | ProgressSteps indicators | High | 4 |
| UI-7.9 | SourcesFound counter | Low | 2 |
| UI-7.10 | ResearchResults page | High | 8 |
| UI-7.11 | AnswerSection | High | 6 |
| UI-7.12 | SourcesList + cards | High | 8 |
| UI-7.13 | ContradictionsPanel | Low | 4 |
| UI-7.14 | ReportView | High | 8 |
| UI-7.15 | ReportContent (markdown) | High | 6 |
| UI-7.16 | ReportCitations | Medium | 4 |
| UI-7.17 | ReportExport dialog | Medium | 4 |
| UI-7.18 | ResearchChat interface | Medium | 8 |
| UI-7.19 | ResearchHistory | Low | 4 |
| UI-7.20 | Zustand store + hooks | High | 10 |
| UI-7.21 | API integration | High | 8 |
| UI-7.22 | Real-time updates (SSE) | High | 6 |
| UI-7.23 | Responsive design | Low | 4 |

**Total:** 136 hours (~17 days)

---

## Enhancement 8: Side Menu UI

### Component Tree

```
client/src/components/Layout/
├── ArishLayout.tsx                # Main layout wrapper
│   ├── Sidebar.tsx                # Side navigation menu
│   │   ├── LogoSection.tsx        # Arish logo
│   │   ├── MainMenu.tsx           # Main navigation items
│   │   │   ├── MenuItem.tsx       # Individual menu item
│   │   │   │   ├── MenuIcon.tsx
│   │   │   │   ├── MenuLabel.tsx
│   │   │   │   └── MenuBadge.tsx  # Status badge
│   │   │   │
│   │   │   └── SubMenu.tsx        # Expandable submenu
│   │   │       └── SubMenuItem.tsx
│   │   │
│   │   ├── SystemStatus.tsx       # Health indicators
│   │   │   ├── StatusItem.tsx
│   │   │   └── StatusIndicator.tsx # Green/yellow/red
│   │   │
│   │   └── UserSection.tsx        # User profile at bottom
│   │       └── UserMenu.tsx
│   │
│   ├── TopNav.tsx                 # Top navigation bar
│   │   ├── Breadcrumbs.tsx
│   │   ├── NotificationsButton.tsx
│   │   └── UserMenu.tsx
│   │
│   └── MainContent.tsx            # Page content area
│       └── RouteRenderer.tsx      # Renders current route
│
├── Dashboard/
│   ├── DashboardPage.tsx
│   │   ├── MetricsOverview.tsx
│   │   ├── RecentActivity.tsx
│   │   ├── SystemHealth.tsx
│   │   └── QuickActions.tsx
│   │
│   └── SystemStatus.tsx           # Detailed status
│       ├── ServiceCard.tsx
│       └── HealthChart.tsx
│
└── hooks/
    ├── useNavigation.ts
    ├── useSystemStatus.ts
    └── useNotifications.ts
```

### UI Mockup - Side Menu

```
┌─────────────────────────────────────────────────────────────┐
│  🏗️ Arish                                      [🔔] [👤]   │
├──────┬──────────────────────────────────────────────────────┤
│      │                                                      │
│ 💬   │ Chat                                                 │
│      │                                                      │
│ 🔍   │ Deep Research                                        │
│      │                                                      │
│ 📚   │ Knowledgebase                                        │
│   ├─ │   Collections                                        │
│   ├─ │   Upload                                             │
│   └─ │   Search                                             │
│      │                                                      │
│ 📐   │ Blueprints Takeoff                                   │
│   ├─ │   Upload                                             │
│   ├─ │   Review                                             │
│   └─ │   Export                                             │
│      │                                                      │
│ 📊   │ Dashboard                                            │
│      │                                                      │
│ ⚙️   │ Settings                                             │
│   ├─ │   LLM Providers                                      │
│   ├─ │   Search                                             │
│   └─ │   General                                            │
│      │                                                      │
├──────┴──────────────────────────────────────────────────────┤
│  System Status                                              │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  API        🟢 Healthy                              │   │
│  │  Database   🟢 Healthy                              │   │
│  │  SearXNG    🟢 Healthy                              │   │
│  │  Firecrawl  🟡 Degraded                             │   │
│  │  RAG API    🟢 Healthy                              │   │
│  └─────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

### Implementation Tasks

| Task ID | Component | Priority | Est. Hours |
|---------|-----------|----------|------------|
| UI-8.1 | ArishLayout container | High | 4 |
| UI-8.2 | Sidebar navigation | High | 6 |
| UI-8.3 | MainMenu + MenuItem | High | 4 |
| UI-8.4 | SubMenu (expandable) | High | 4 |
| UI-8.5 | SystemStatus panel | Medium | 4 |
| UI-8.6 | StatusIndicator component | Medium | 2 |
| UI-8.7 | TopNav bar | Medium | 3 |
| UI-8.8 | DashboardPage | Medium | 6 |
| UI-8.9 | MetricsOverview | Medium | 4 |
| UI-8.10 | RecentActivity | Low | 3 |
| UI-8.11 | QuickActions | Low | 2 |
| UI-8.12 | Routing integration | High | 6 |
| UI-8.13 | Zustand store | Medium | 4 |
| UI-8.14 | Responsive (mobile menu) | Medium | 4 |
| UI-8.15 | Keyboard shortcuts | Low | 3 |

**Total:** 59 hours (~7-8 days)

---

## Schematic UI Diagram

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         ARISH-V4 APPLICATION                             │
└─────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                           LAYOUT LAYER                                  │
│  ┌─────────────┬─────────────────────────────────────────────────────┐  │
│  │             │                                                     │  │
│  │   SIDEBAR   │                  MAIN CONTENT AREA                  │  │
│  │             │                                                     │  │
│  │  [Logo]     │  ┌───────────────────────────────────────────────┐  │  │
│  │             │  │                                               │  │  │
│  │  💬 Chat    │  │           CURRENT MODULE VIEW                 │  │  │
│  │             │  │                                               │  │  │
│  │  🔍 Deep    │  │  • Chat Module (existing LibreChat)           │  │  │
│  │     Research│  │  • Deep Research Module                       │  │  │
│  │             │  │  • Knowledgebase Module                       │  │  │
│  │  📚 Knowl-  │  │  • Blueprints Takeoff Module                  │  │  │
│  │     edgebase│  │  • Dashboard Module                           │  │  │
│  │             │  │  • Settings Module                            │  │  │
│  │  📐 Blue-   │  │                                               │  │  │
│  │     prints  │  │                                               │  │  │
│  │             │  └───────────────────────────────────────────────┘  │  │
│  │  📊 Dash-   │                                                     │  │
│  │     board   │                                                     │  │
│  │             │                                                     │  │
│  │  ⚙️ Set-   │                                                     │  │
│  │     tings   │                                                     │  │
│  │             │                                                     │  │
│  ├─────────────┤                                                     │  │
│  │             │                                                     │  │
│  │  SYSTEM     │                                                     │  │
│  │  STATUS     │                                                     │  │
│  │             │                                                     │  │
│  │  API   🟢   │                                                     │  │
│  │  DB    🟢   │                                                     │  │
│  │  SRCH  🟢   │                                                     │  │
│  │  FIRE 🟡    │                                                     │  │
│  │  RAG   🟢   │                                                     │  │
│  │             │                                                     │  │
│  └─────────────┘                                                     │  │
└───────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         MODULE BREAKDOWN                                │
└─────────────────────────────────────────────────────────────────────────┘

┌────────────────────────────────────────────────────────────────────────┐
│  CHAT MODULE (extends LibreChat)                                       │
├────────────────────────────────────────────────────────────────────────┤
│                                                                        │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  Chat Header: Model select, settings, clear chat                 │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │                                                                  │  │
│  │  [User Message]                                                  │  │
│  │  [Assistant Response with Citations]                             │  │
│  │  [User Message]                                                  │  │
│  │  [Assistant Response]                                            │  │
│  │                                                                  │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  Search: [Off ▼]  Collection: [None ▼]                           │  │
│  │  ┌────────────────────────────────────────────────────────────┐  │  │
│  │  │  Type message...                            [📎] [Send]    │  │  │
│  │  └────────────────────────────────────────────────────────────┘  │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
└────────────────────────────────────────────────────────────────────────┘

┌────────────────────────────────────────────────────────────────────────┐
│  DEEP RESEARCH MODULE                                                  │
├────────────────────────────────────────────────────────────────────────┤
│                                                                        │
│  STEP 1: RESEARCH FORM                                                 │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  Research Question:                                              │  │
│  │  ┌────────────────────────────────────────────────────────────┐  │  │
│  │  │                                                            │  │  │
│  │  └────────────────────────────────────────────────────────────┘  │  │
│  │                                                                  │  │
│  │  Search Mode: ○ Web  ○ RAG  ● Hybrid  ○ LLM Only               │  │
│  │  Collection: [Project A ▼]  Provider: [SearXNG ▼]               │  │
│  │  [⚙️ Advanced Options]                                          │  │
│  │                                                                  │  │
│  │                        [Start Research]                          │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
│  STEP 2: PROGRESS                                                      │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  ✓ Search RAG (15 results)                                       │  │
│  │  ✓ Web Search (23 results)                                       │  │
│  │  ⏳ Firecrawl (8/20 pages) - 40%                                 │  │
│  │  ○ Synthesize Answer                                             │  │
│  │                                                                  │  │
│  │  ████████████░░░░░░░░░░░░ 40% • ~2 min remaining                │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
│  STEP 3: RESULTS                                                       │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  Synthesized Answer with Citations [1][2][3]                     │  │
│  │                                                                  │  │
│  │  Sources (38):                                                   │  │
│  │  ┌──────────────────────────────────────────────────────────┐   │  │
│  │  │ [1] 📄 Israeli Standard 1006 (RAG) - 95%                 │   │  │
│  │  │ [2] 📄 Building Code 5.3.2 (RAG) - 92%                   │   │  │
│  │  │ [3] 🌐 gov.il/housing (Web) - 88%                        │   │  │
│  │  └──────────────────────────────────────────────────────────┘   │  │
│  │                                                                  │  │
│  │  [💬 Chat] [📄 Full Report] [📥 Export]                         │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
└────────────────────────────────────────────────────────────────────────┘

┌────────────────────────────────────────────────────────────────────────┐
│  KNOWLEDGEBASE MODULE (RAG Collections)                                │
├────────────────────────────────────────────────────────────────────────┤
│                                                                        │
│  VIEW 1: COLLECTIONS LIST                                              │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  [+ Create Collection]                                           │  │
│  │                                                                  │  │
│  │  ┌─────────────┐ ┌─────────────┐ ┌─────────────┐                │  │
│  │  │ 📁 Project A│ │ 📚 Standards│ │ 🌍 Global   │                │  │
│  │  │ 23 files    │ │ 156 files   │ │ 45 files    │                │  │
│  │  │ 12K chunks  │ │ 89K chunks  │ │ 23K chunks  │                │  │
│  │  │ [Search][⋮] │ │ [Search][⋮] │ │ [Search][⋮] │                │  │
│  │  └─────────────┘ └─────────────┘ └─────────────┘                │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
│  VIEW 2: COLLECTION DETAIL                                             │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  📁 Project A                              [Settings] [⋮]        │  │
│  │                                                                  │  │
│  │  ┌────────────────────┐ ┌────────────────────────────────────┐   │  │
│  │  │ Files:             │ │ Settings                           │   │  │
│  │  │ 📄 doc1.pdf ✓      │ │ Search: Hybrid                     │   │  │
│  │  │ 📄 doc2.pdf ⏳ 45%  │ │ Top K: 10                          │   │  │
│  │  │ 📄 img1.png ✓      │ │ Rerank: On                         │   │  │
│  │  │                    │ │ Vector: 70% | BM25: 30%            │   │  │
│  │  │ [+ Upload]         │ │                                    │   │  │
│  │  └────────────────────┘ │ [Preview] [Re-embed] [Clear Cache] │   │  │
│  │                         └────────────────────────────────────┘   │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
└────────────────────────────────────────────────────────────────────────┘

┌────────────────────────────────────────────────────────────────────────┐
│  BLUEPRINTS TAKEOFF MODULE                                             │
├────────────────────────────────────────────────────────────────────────┤
│                                                                        │
│  STEP 1: UPLOAD                                                        │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │         📤 Drag & drop blueprint PDF here                        │  │
│  │              or click to browse                                  │  │
│  │                                                                  │  │
│  │  Uploaded: floor_plan.pdf (12.3 MB)                     [✕]     │  │
│  │                                                                  │  │
│  │                    [Start Analysis]                              │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
│  STEP 2: PROCESSING                                                    │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  ⏳ Analyzing Blueprint...                                       │  │
│  │                                                                  │  │
│  │  ✓ Upload Complete                                               │  │
│  │  ⏳ Vision LLM Analysis (65%)                                    │  │
│  │  ○ Extract Quantities                                            │  │
│  │  ○ Categorize Elements                                           │  │
│  │                                                                  │  │
│  │  ████████████████░░░░░░░░ 65% • ~1 min remaining                │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
│  STEP 3: REVIEW                                                        │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  [All] [קונסטרוקציה] [פתחים] [אינסטלציה] [חשמל]                  │  │
│  │                                                                  │  │
│  │  Category      Element        Qty    Unit    Conf                │  │
│  │  ────────────────────────────────────────────────────────────    │  │
│  │  קונסטרוקציה   קירות חוץ     145    מ"א     92%  ✓              │  │
│  │  קונסטרוקציה   עמודים       24     יח'     95%  ✓              │  │
│  │  פתחים         דלתות        18     יח'     91%  ✓              │  │
│  │  אינסטלציה     ברזים        12     יח'     79%  ⚠️ [Edit]      │  │
│  │                                                                  │  │
│  │  Total: 376 elements • Needs Review: 12                         │  │
│  │                                                                  │  │
│  │  [Reject] [Export BOM] [✓ Approve]                              │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
└────────────────────────────────────────────────────────────────────────┘

┌────────────────────────────────────────────────────────────────────────┐
│  SETTINGS MODULE                                                       │
├────────────────────────────────────────────────────────────────────────┤
│                                                                        │
│  TABS: [LLM Providers] [Search] [General]                             │
│                                                                        │
│  LLM PROVIDERS TAB                                                     │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │  [+ Add Provider]                                                │  │
│  │                                                                  │  │
│  │  ┌────────────────────────────────────────────────────────────┐  │  │
│  │  │  🟢 OpenAI                                                 │  │  │
│  │  │  https://api.openai.com/v1                                │  │  │
│  │  │  API Key: •••••••••••••••••  Models: 12                   │  │  │
│  │  │  [Edit] [Test] [Delete]                                    │  │  │
│  │  └────────────────────────────────────────────────────────────┘  │  │
│  │                                                                  │  │
│  │  ┌────────────────────────────────────────────────────────────┐  │  │
│  │  │  🟢 Google                                                 │  │  │
│  │  │  https://generativelanguage.googleapis.com                │  │  │
│  │  │  API Key: •••••••••••••••••  Models: 8                    │  │  │
│  │  │  [Edit] [Test] [Delete]                                    │  │  │
│  │  └────────────────────────────────────────────────────────────┘  │  │
│  │                                                                  │  │
│  │  Default Models:                                                 │  │
│  │  Chat: [gpt-4o-mini ▼]  Vision: [gemini-2.5-flash ▼]           │  │
│  │  Embedding: [text-embedding-3-small ▼]  Rerank: [bge-large ▼]  │  │
│  │                                                                  │  │
│  └──────────────────────────────────────────────────────────────────┘  │
│                                                                        │
└────────────────────────────────────────────────────────────────────────┘
```

---

## State Management Architecture

```typescript
// client/src/stores/arishStore.ts

// Combined store for all Arish features
interface ArishStore {
  // LLM Providers
  llm: LLMProvidersStore;
  
  // RAG Collections
  rag: RAGCollectionsStore;
  
  // Deep Research
  research: DeepResearchStore;
  
  // Blueprints Takeoff
  takeoff: TakeoffStore;
  
  // System Status
  system: SystemStatusStore;
  
  // UI State
  ui: UIStateStore;
}

// Example: Deep Research Store
interface DeepResearchStore {
  // State
  currentResearch: ResearchSession | null;
  history: ResearchSession[];
  progress: ResearchProgress | null;
  results: ResearchResults | null;
  loading: boolean;
  error: string | null;

  // Actions
  startResearch: (request: ResearchRequest) => Promise<string>; // Returns session ID
  cancelResearch: (sessionId: string) => Promise<void>;
  getProgress: (sessionId: string) => Promise<ResearchProgress>;
  getResults: (sessionId: string) => Promise<ResearchResults>;
  chatWithResults: (sessionId: string, message: string) => Promise<ChatResponse>;
  exportReport: (sessionId: string, format: ExportFormat) => Promise<Blob>;
  deleteResearch: (sessionId: string) => Promise<void>;
}
```

---

## Integration with LibreChat

### Existing Components to Extend

```typescript
// Extend LibreChat's existing components
import { ChatMessage } from '~/components/chat';
import { useChatContext } from '~/Providers';

// Arish-enhanced version
const ArishChatMessage = (props) => {
  const { message } = useChatContext();
  
  // Add RAG sources
  if (message.rag_sources) {
    return (
      <ChatMessage {...props}>
        <RagSources sources={message.rag_sources} />
      </ChatMessage>
    );
  }
  
  // Add web search results
  if (message.web_results) {
    return (
      <ChatMessage {...props}>
        <WebSearchResults results={message.web_results} />
      </ChatMessage>
    );
  }
  
  return <ChatMessage {...props} />;
};
```

### Routing Integration

```typescript
// client/src/routes/arishRoutes.tsx
const arishRoutes = [
  {
    path: '/chat',
    element: <ChatPage />, // Existing LibreChat
  },
  {
    path: '/deep-research',
    element: <DeepResearchPage />,
  },
  {
    path: '/deep-research/:id',
    element: <ResearchResultsPage />,
  },
  {
    path: '/knowledgebase',
    element: <KnowledgebasePage />,
  },
  {
    path: '/knowledgebase/collections/:id',
    element: <CollectionDetailPage />,
  },
  {
    path: '/blueprints',
    element: <BlueprintsPage />,
  },
  {
    path: '/blueprints/review/:id',
    element: <QuantityReviewPage />,
  },
  {
    path: '/dashboard',
    element: <DashboardPage />,
  },
  {
    path: '/settings/llm-providers',
    element: <LLMProvidersPage />,
  },
  {
    path: '/settings/search',
    element: <SearchSettingsPage />,
  },
];
```

---

## Implementation Summary

### Total UI Implementation Effort

| Enhancement | Hours | Days (8hr) | Priority |
|-------------|-------|------------|----------|
| 1. LLM Gateway | 43 | 5-6 | High |
| 2. SearXNG | 14 | 2 | Medium |
| 3. Firecrawl | 18 | 2-3 | Medium |
| 4. RAG Collections | 105 | 13-14 | High |
| 5. Chat Extensions | 52 | 6-7 | High |
| 6. Blueprints Takeoff | 71 | 9 | High |
| 7. Deep Research | 136 | 17 | High |
| 8. Side Menu | 59 | 7-8 | High |
| **Total** | **498** | **~63** | |

### Phased Implementation

**Phase 1 (Week 1-2):** Foundation
- Enhancement 1: LLM Gateway UI (5-6 days)
- Enhancement 8: Side Menu UI (7-8 days, parallel)

**Phase 2 (Week 3-4):** RAG & Search
- Enhancement 2: SearXNG UI (2 days)
- Enhancement 4: RAG Collections UI (13-14 days)
- Enhancement 5: Chat Extensions UI (6-7 days, parallel)

**Phase 3 (Week 5-6):** Advanced Features
- Enhancement 3: Firecrawl UI (2-3 days)
- Enhancement 6: Blueprints Takeoff UI (9 days)
- Enhancement 7: Deep Research UI (17 days)

**Total UI Timeline:** 6-7 weeks

---

## Next Steps

1. **Review and approve UI specifications**
2. **Set up component structure** (create directories, base files)
3. **Implement Zustand stores** (state management foundation)
4. **Build shared components** (buttons, inputs, modals)
5. **Start Phase 1 implementation**
6. **Daily UI reviews and iterations**

---

**Document Location:** `E:\Business\code\Arish-v4\docs\ui-specification.md`  
**Status:** Ready for Implementation  
**Last Updated:** 2026-03-22
