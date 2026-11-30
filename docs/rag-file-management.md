# Arish-v4 RAG File Management Specification

**Version:** 2.0 - Production Ready  
**Created:** 2026-03-22  
**Based on:** Arish-v3 file management system  
**Status:** Complete - Ready for Implementation

---

## Overview

This specification replicates the advanced file management system from Arish-v3 with **NO MOCKUPS** - all components wired to real APIs.

**Reference Implementation:** Arish-v3 `services/frontend/src/pages/KnowledgeBase/`

---

## 1. File Upload System

### 1.1 File Upload Component

**Component:** `FileUpload.tsx`

**Features:**
- ✅ Drag-and-drop zone
- ✅ Multiple file selection (max 50 files per batch)
- ✅ File type validation (`.pdf`, `.docx`, `.txt`)
- ✅ Upload progress tracking (percentage)
- ✅ Hidden file input triggered by button

**API Connection:**
```typescript
// POST /api/rag/upload
const uploadFiles = async (collectionId: string, files: File[]) => {
  const formData = new FormData();
  formData.append('collection_id', collectionId);
  
  // Validate batch size (max 50)
  if (files.length > 50) {
    throw new Error('Maximum 50 files per batch');
  }
  
  files.forEach(file => formData.append('files', file));

  const response = await api.post('/api/rag/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (progressEvent) => {
      if (progressEvent.total) {
        const percent = Math.round((progressEvent.loaded * 100) / progressEvent.total);
        onProgress(percent);
      }
    },
  });

  return response.data;
};
```

**File Input:**
```typescript
const fileInputRef = useRef<HTMLInputElement>(null);

<input
  ref={fileInputRef}
  type="file"
  multiple
  accept=".pdf,.docx,.txt"
  onChange={handleFileUpload}
  className="hidden"
/>

<button onClick={() => fileInputRef.current?.click()}>
  Add Files
</button>
```

---

## 2. Files Table Display

### 2.1 FilesTable Component

**Component:** `FilesTable.tsx`

**Table Columns:**

| Column | Content | API Field | Sortable |
|--------|---------|-----------|----------|
| Checkbox | Bulk selection | `file_id` | No |
| # | Row number | Index | No |
| Name | File icon + filename | `filename` | ✅ |
| Chunking Mode | Badge (GENERAL) | N/A | No |
| Words | Word count + processing indicator | `word_count` | ✅ |
| Retrieval Count | Retrieval counter | `retrieval_count` | ✅ |
| Upload Time | Formatted datetime | `created_at` | ✅ |
| Status | Status badge + progress bar | `embedding_status` + `embedding_progress` | No |
| Actions | Toggle + Settings + Menu | N/A | No |

**Data Fetching:**
```typescript
// GET /api/rag/collections/:id/files
const { data: files, isLoading } = useQuery({
  queryKey: ['rag-files', collectionId],
  queryFn: () => api.get(`/api/rag/collections/${collectionId}/files`),
  refetchInterval: 5000, // Auto-refresh every 5 seconds
});
```

**File Interface:**
```typescript
interface RAGFile {
  file_id: string;
  filename: string;
  embedding_status: 'pending' | 'processing' | 'completed' | 'failed';
  chunk_count: number;
  word_count: number;
  retrieval_count: number;
  file_size: number;
  created_at: string;
  enabled_for_retrieval?: boolean;
  extraction_method?: string | null; // 'OCR' | 'Unstructured' | 'pdfplumber' | 'PyMuPDF'
  embedding_progress?: number; // 0-100 percentage
}
```

**Status Configuration:**
```typescript
const STATUS_CONFIG = {
  pending: { 
    icon: Clock, 
    color: 'bg-yellow-100 text-yellow-800', 
    label: 'Pending' 
  },
  processing: { 
    icon: Loader2, 
    color: 'bg-blue-100 text-blue-800', 
    label: 'Processing',
    showProgress: true 
  },
  completed: { 
    icon: CheckCircle, 
    color: 'bg-green-100 text-green-800', 
    label: 'Completed',
    showMethod: true 
  },
  failed: { 
    icon: XCircle, 
    color: 'bg-red-100 text-red-800', 
    label: 'Failed' 
  }
};
```

**Progress Bar Display:**
```typescript
{file.embedding_status === 'processing' && (
  <div className="flex items-center gap-2 min-w-[120px]">
    <div className="flex-1 h-1.5 bg-gray-200 rounded-full overflow-hidden">
      <div 
        className="h-full bg-blue-500 rounded-full transition-all duration-500"
        style={{ width: `${file.embedding_progress || 0}%` }}
      />
    </div>
    <span className="text-xs text-muted-foreground whitespace-nowrap">
      {file.embedding_progress || 0}%
    </span>
  </div>
)}
```

**File Icon by Type:**
```typescript
const getFileIcon = (filename: string) => {
  const ext = filename.split('.').pop()?.toLowerCase();
  switch (ext) {
    case 'pdf': return '📄';
    case 'docx': return '📘';
    case 'txt': return '📃';
    default: return '📄';
  }
};
```

---

## 3. File Actions

### 3.1 All File Actions

| Action | Icon | API Endpoint | Method |
|--------|------|--------------|--------|
| View | Eye | `GET /api/rag/files/:id/preview` | Preview content |
| Download | Download | `GET /api/rag/files/:id/download` | Download file |
| Delete | Trash | `DELETE /api/rag/files/:id` | Remove file |
| Settings | Settings | N/A | Open settings dialog |
| Enable/Disable | Switch | `PUT /api/rag/files/:id/toggle` | Toggle retrieval |

### 3.2 View File (Preview)

```typescript
// GET /api/rag/files/:id/preview
const handleViewFile = async (file: RAGFile) => {
  try {
    const preview = await api.get(`/api/rag/files/${file.file_id}/preview`);
    
    if (preview.data.content) {
      toast.success(`Preview: ${preview.data.filename}`, {
        description: preview.data.content.substring(0, 500) + '...',
      });
    } else {
      toast.info(`File type: ${preview.data.mime_type}`);
    }
  } catch (error) {
    toast.error('Failed to preview file');
  }
};
```

**Backend Preview Support:**
- PDF: Extracts text from first page using pdfplumber
- DOCX: Extracts first 500 words using python-docx
- TXT/JSON/CSV: Returns raw text content (first 10000 chars)
- Images: Generates base64 thumbnail

### 3.3 Download File

```typescript
// GET /api/rag/files/:id/download
const handleDownloadFile = async (file: RAGFile) => {
  try {
    const response = await api.get(`/api/rag/files/${file.file_id}/download`, {
      responseType: 'blob',
    });
    
    const url = window.URL.createObjectURL(new Blob([response.data]));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', file.filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    
    toast.success(`Downloaded ${file.filename}`);
  } catch (error) {
    toast.error('Failed to download file');
  }
};
```

### 3.4 Delete File

```typescript
// DELETE /api/rag/files/:id
const handleDelete = async (fileId: string, filename: string) => {
  if (!confirm(`Delete file "${filename}"? This cannot be undone.`)) return;

  try {
    await api.delete(`/api/rag/files/${fileId}`);
    toast.success('File deleted');
    queryClient.invalidateQueries(['rag-files', collectionId]);
    onFileDeleted?.();
  } catch (error) {
    toast.error('Failed to delete file');
  }
};
```

### 3.5 Toggle File for Retrieval

```typescript
// PUT /api/rag/files/:id/toggle
const handleToggleFile = async (fileId: string, currentValue: boolean) => {
  const newValue = !currentValue;
  
  // Optimistic update
  queryClient.setQueryData(['rag-files', collectionId], (old: any) => ({
    ...old,
    files: old.files.map((f: RAGFile) => 
      f.file_id === fileId ? { ...f, enabled_for_retrieval: newValue } : f
    ),
  }));
  
  try {
    await api.put(`/api/rag/files/${fileId}/toggle`, { enabled: newValue });
    toast.success(
      newValue ? 'File enabled for retrieval' : 'File disabled for retrieval'
    );
  } catch (error) {
    // Revert on error
    queryClient.invalidateQueries(['rag-files', collectionId]);
    toast.error('Failed to update file status');
  }
};
```

### 3.6 Batch Delete

```typescript
const handleBulkDelete = async (selectedFiles: Set<string>) => {
  if (!confirm(`Delete ${selectedFiles.size} files? This cannot be undone.`)) return;

  try {
    await Promise.all(
      Array.from(selectedFiles).map(fileId => 
        api.delete(`/api/rag/files/${fileId}`)
      )
    );
    toast.success(`${selectedFiles.size} files deleted`);
    queryClient.invalidateQueries(['rag-files', collectionId]);
    setSelectedFiles(new Set());
  } catch (error) {
    toast.error('Failed to delete files');
  }
};
```

---

## 4. File Filtering & Sorting

### 4.1 Filter by Status

```typescript
type FilterStatus = 'all' | 'available' | 'processing' | 'failed';

const statusMap: Record<FilterStatus, string[]> = {
  all: ['pending', 'processing', 'completed', 'failed'],
  available: ['completed'],
  processing: ['processing', 'pending'],
  failed: ['failed']
};

const filteredFiles = files.filter(file =>
  statusMap[filterStatus].includes(file.embedding_status)
);
```

**Filter Component:**
```typescript
<Select value={filterStatus} onValueChange={setFilterStatus}>
  <SelectTrigger>
    <SelectValue placeholder="Filter by status" />
  </SelectTrigger>
  <SelectContent>
    <SelectItem value="all">All Files</SelectItem>
    <SelectItem value="available">Available (Completed)</SelectItem>
    <SelectItem value="processing">Processing</SelectItem>
    <SelectItem value="failed">Failed</SelectItem>
  </SelectContent>
</Select>
```

### 4.2 Sort Options

```typescript
type SortField = 'name' | 'words' | 'retrieval_count' | 'upload_time';
type SortOrder = 'asc' | 'desc';

interface SortConfig {
  field: SortField;
  order: SortOrder;
}

const handleSort = (field: SortField) => {
  setSortConfig(prev => ({
    field,
    order: prev.field === field && prev.order === 'asc' ? 'desc' : 'asc'
  }));
};

// Sorting logic
const sortedFiles = [...filteredFiles].sort((a, b) => {
  const multiplier = sortConfig.order === 'asc' ? 1 : -1;
  
  switch (sortConfig.field) {
    case 'name':
      return multiplier * a.filename.localeCompare(b.filename);
    case 'words':
      return multiplier * ((a.word_count || 0) - (b.word_count || 0));
    case 'retrieval_count':
      return multiplier * ((a.retrieval_count || 0) - (b.retrieval_count || 0));
    case 'upload_time':
      return multiplier * (new Date(a.created_at).getTime() - new Date(b.created_at).getTime());
  }
});
```

### 4.3 Search by Filename

```typescript
const searchQuery = ''; // From search input

const filteredFiles = files.filter(file =>
  file.filename.toLowerCase().includes(searchQuery.toLowerCase())
);
```

### 4.4 Pagination

```typescript
const ITEMS_PER_PAGE_OPTIONS = [10, 25, 50];

const [currentPage, setCurrentPage] = useState(1);
const [itemsPerPage, setItemsPerPage] = useState(10);

const totalPages = Math.ceil(filteredFiles.length / itemsPerPage);
const paginatedFiles = filteredFiles.slice(
  (currentPage - 1) * itemsPerPage,
  currentPage * itemsPerPage
);
```

---

## 5. Embedding Progress Tracking

### 5.1 Auto-Refresh

```typescript
useEffect(() => {
  const interval = setInterval(() => {
    queryClient.invalidateQueries(['rag-files', collectionId]);
  }, 5000);
  
  return () => clearInterval(interval);
}, [collectionId]);
```

### 5.2 Progress Panel

```typescript
interface EmbeddingProgress {
  total: number;
  completed: number;
  processing: number;
  failed: number;
  percentage: number;
}

const calculateProgress = (files: RAGFile[]): EmbeddingProgress => {
  const total = files.length;
  const completed = files.filter(f => f.embedding_status === 'completed').length;
  const processing = files.filter(f => 
    f.embedding_status === 'processing' || f.embedding_status === 'pending'
  ).length;
  const failed = files.filter(f => f.embedding_status === 'failed').length;
  const percentage = total > 0 ? Math.round((completed / total) * 100) : 0;
  
  return { total, completed, processing, failed, percentage };
};

// Progress Card
{progress.total > 0 && (
  <Card>
    <CardHeader className="pb-2">
      <CardTitle className="text-sm font-medium">Embedding Progress</CardTitle>
    </CardHeader>
    <CardContent>
      <div className="space-y-2">
        <div className="flex justify-between text-sm">
          <span className="text-muted-foreground">
            {progress.completed}/{progress.total} files embedded
          </span>
          <span className="font-medium">{progress.percentage}%</span>
        </div>
        <Progress value={progress.percentage} className="h-2" />
        {progress.processing > 0 && (
          <p className="text-xs text-blue-600 flex items-center">
            <Loader2 className="w-3 h-3 mr-1 animate-spin" />
            {progress.processing} file(s) being processed...
          </p>
        )}
        {progress.failed > 0 && (
          <p className="text-xs text-red-600">
            ⚠️ {progress.failed} file(s) failed - check logs
          </p>
        )}
      </div>
    </CardContent>
  </Card>
)}
```

---

## 6. Collection Settings

### 6.1 Settings Tabs

```typescript
const tabs = [
  { id: 'chunk', label: 'Chunk Settings' },
  { id: 'index', label: 'Index Method' },
  { id: 'retrieval', label: 'Retrieval Settings' },
];
```

**Data Fetching:**
```typescript
// GET /api/rag/collections/:id/settings
const { data: settings, isLoading } = useQuery({
  queryKey: ['collection-settings', collectionId],
  queryFn: () => api.get(`/api/rag/collections/${collectionId}/settings`),
});
```

---

## 7. Chunk Settings Tab

### 7.1 Settings Interface

```typescript
interface ChunkSettings {
  delimiter: string;              // Default: "\n\n"
  max_chunk_length: number;       // 100-4096 chars (default: 1024)
  chunk_overlap: number;          // 0-500 chars (default: 50)
  replace_consecutive_whitespace: boolean;
  delete_urls_emails: boolean;
  chunk_qa_format: boolean;
  qa_format_language: string;     // ISO code (default: "en")
  embedding_model_id?: string | null;
}
```

### 7.2 API Connection

```typescript
// PUT /api/rag/collections/:id/settings/chunk
const mutation = useMutation({
  mutationFn: (newSettings: ChunkSettings) =>
    api.put(`/api/rag/collections/${collectionId}/settings/chunk`, newSettings),
  onSuccess: () => {
    queryClient.invalidateQueries(['collection-settings', collectionId]);
    toast.success('Chunk settings updated');
  },
});
```

### 7.3 UI Controls

**Embedding Model Selection:**
```typescript
<div className="space-y-2">
  <Label>Embedding Model</Label>
  <Select 
    value={settings.embedding_model_id || ''} 
    onValueChange={(value) => handleChange('embedding_model_id', value)}
  >
    <SelectTrigger>
      <SelectValue placeholder="Select model" />
    </SelectTrigger>
    <SelectContent>
      {embeddingModels.map(model => (
        <SelectItem key={model.model_id} value={model.model_id}>
          {model.model_name} ({model.context_window} tokens)
        </SelectItem>
      ))}
    </SelectContent>
  </Select>
</div>
```

**Delimiter Input:**
```typescript
<div className="space-y-2">
  <Label>Delimiter</Label>
  <Input 
    value={settings.delimiter}
    onChange={(e) => handleChange('delimiter', e.target.value)}
    placeholder="\n\n"
  />
</div>
```

**Max Chunk Length Slider:**
```typescript
<div className="space-y-2">
  <div className="flex justify-between">
    <Label>Max Chunk Length</Label>
    <span className="text-sm text-muted-foreground">
      {settings.max_chunk_length} chars
    </span>
  </div>
  <Slider
    value={[settings.max_chunk_length]}
    onValueChange={(value) => handleChange('max_chunk_length', value[0])}
    min={100}
    max={4096}
    step={10}
  />
</div>
```

**Chunk Overlap Slider:**
```typescript
<div className="space-y-2">
  <div className="flex justify-between">
    <Label>Chunk Overlap</Label>
    <span className="text-sm text-muted-foreground">
      {settings.chunk_overlap} chars
    </span>
  </div>
  <Slider
    value={[settings.chunk_overlap]}
    onValueChange={(value) => handleChange('chunk_overlap', value[0])}
    min={0}
    max={500}
    step={10}
  />
</div>
```

**Switches:**
```typescript
<div className="space-y-4">
  <div className="flex items-center justify-between">
    <div>
      <Label>Replace Consecutive Whitespace</Label>
      <p className="text-sm text-muted-foreground">
        Clean up extra spaces in chunks
      </p>
    </div>
    <Switch
      checked={settings.replace_consecutive_whitespace}
      onCheckedChange={(value) => handleChange('replace_consecutive_whitespace', value)}
    />
  </div>

  <div className="flex items-center justify-between">
    <div>
      <Label>Delete URLs and Emails</Label>
      <p className="text-sm text-muted-foreground">
        Remove URLs and emails from chunks
      </p>
    </div>
    <Switch
      checked={settings.delete_urls_emails}
      onCheckedChange={(value) => handleChange('delete_urls_emails', value)}
    />
  </div>

  <div className="flex items-center justify-between">
    <div>
      <Label>Q&A Format</Label>
      <p className="text-sm text-muted-foreground">
        Format chunks as question-answer pairs
      </p>
    </div>
    <Switch
      checked={settings.chunk_qa_format}
      onCheckedChange={(value) => handleChange('chunk_qa_format', value)}
    />
  </div>

  {settings.chunk_qa_format && (
    <div className="space-y-2">
      <Label>Q&A Language</Label>
      <Select 
        value={settings.qa_format_language}
        onValueChange={(value) => handleChange('qa_format_language', value)}
      >
        <SelectTrigger>
          <SelectValue placeholder="Select language" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="en">English</SelectItem>
          <SelectItem value="he">Hebrew</SelectItem>
          <SelectItem value="ar">Arabic</SelectItem>
        </SelectContent>
      </Select>
    </div>
  )}
</div>
```

### 7.4 Preview Chunking

```typescript
// POST /api/rag/collections/:id/preview-chunk
const previewMutation = useMutation({
  mutationFn: async (sampleText: string) => {
    const response = await api.post(
      `/api/rag/collections/${collectionId}/preview-chunk`,
      { 
        text: sampleText,
        settings: chunkSettings 
      }
    );
    return response.data; // { chunks: string[], total_chunks: number, ... }
  },
});

<button onClick={() => previewMutation.mutate(SAMPLE_TEXT)}>
  Preview Chunking
</button>
```

---

## 8. Index Method Tab

### 8.1 Options

```typescript
type IndexMethod = 'high_quality' | 'fast';
```

### 8.2 UI Display

```typescript
<div className="grid gap-4 md:grid-cols-2">
  <Card 
    className={`cursor-pointer transition-all ${
      settings.index_method === 'high_quality' 
        ? 'border-primary ring-2 ring-primary' 
        : ''
    }`}
    onClick={() => handleChange('index_method', 'high_quality')}
  >
    <CardHeader>
      <CardTitle className="flex items-center gap-2">
        <Brain className="w-5 h-5" />
        High Quality
      </CardTitle>
      <Badge variant="secondary">Recommended</Badge>
    </CardHeader>
    <CardContent>
      <p className="text-sm text-muted-foreground">
        Better embeddings for precise retrieval. Slower but more accurate.
      </p>
    </CardContent>
  </Card>

  <Card 
    className={`cursor-pointer transition-all ${
      settings.index_method === 'fast' 
        ? 'border-primary ring-2 ring-primary' 
        : ''
    }`}
    onClick={() => handleChange('index_method', 'fast')}
  >
    <CardHeader>
      <CardTitle className="flex items-center gap-2">
        <Zap className="w-5 h-5" />
        Fast
      </CardTitle>
      <Badge variant="outline">Coming Soon</Badge>
    </CardHeader>
    <CardContent>
      <p className="text-sm text-muted-foreground">
        Optimized for speed. Faster processing with slightly lower accuracy.
      </p>
    </CardContent>
  </Card>
</div>
```

---

## 9. Retrieval Settings Tab

### 9.1 Settings Interface

```typescript
interface RetrievalSettings {
  search_type: 'vector' | 'bm25' | 'hybrid';
  rerank_strategy: 'weighted_score' | 'rerank_model';
  rerank_model_id: string | null;
  top_k: number;                  // 1-100 (default: 10)
  score_threshold_enabled: boolean;
  score_threshold: number;        // 0.0-1.0
}
```

### 9.2 API Connection

```typescript
// PUT /api/rag/collections/:id/settings/retrieval
const mutation = useMutation({
  mutationFn: (newSettings: RetrievalSettings) =>
    api.put(`/api/rag/collections/${collectionId}/settings/retrieval`, newSettings),
  onSuccess: () => {
    queryClient.invalidateQueries(['collection-settings', collectionId]);
    toast.success('Retrieval settings updated');
  },
});
```

### 9.3 Search Type Selection

```typescript
<div className="grid gap-4 md:grid-cols-3">
  {/* Vector Search */}
  <Card 
    className={`cursor-pointer transition-all ${
      settings.search_type === 'vector' ? 'border-primary ring-2 ring-primary' : ''
    }`}
    onClick={() => handleChange('search_type', 'vector')}
  >
    <CardHeader>
      <CardTitle className="flex items-center gap-2">
        <Search className="w-5 h-5" />
        Vector Search
      </CardTitle>
    </CardHeader>
    <CardContent>
      <p className="text-sm text-muted-foreground">
        Semantic similarity search using embeddings
      </p>
    </CardContent>
  </Card>

  {/* BM25 Search */}
  <Card 
    className={`cursor-pointer transition-all ${
      settings.search_type === 'bm25' ? 'border-primary ring-2 ring-primary' : ''
    }`}
    onClick={() => handleChange('search_type', 'bm25')}
  >
    <CardHeader>
      <CardTitle className="flex items-center gap-2">
        <FileText className="w-5 h-5" />
        Full-Text Search
      </CardTitle>
    </CardHeader>
    <CardContent>
      <p className="text-sm text-muted-foreground">
        BM25 keyword matching for exact terms
      </p>
    </CardContent>
  </Card>

  {/* Hybrid Search */}
  <Card 
    className={`cursor-pointer transition-all ${
      settings.search_type === 'hybrid' ? 'border-primary ring-2 ring-primary' : ''
    }`}
    onClick={() => handleChange('search_type', 'hybrid')}
  >
    <CardHeader>
      <CardTitle className="flex items-center gap-2">
        <Layers className="w-5 h-5" />
        Hybrid Search
      </CardTitle>
      <Badge variant="secondary">Recommended</Badge>
    </CardHeader>
    <CardContent>
      <p className="text-sm text-muted-foreground">
        Combined vector + keyword with reranking
      </p>
    </CardContent>
  </Card>
</div>
```

### 9.4 Rerank Strategy (for Hybrid)

```typescript
{settings.search_type === 'hybrid' && (
  <div className="space-y-4 mt-4">
    <Label>Rerank Strategy</Label>
    
    <div className="grid gap-4 md:grid-cols-2">
      {/* Weighted Score */}
      <Card 
        className={`cursor-pointer transition-all ${
          settings.rerank_strategy === 'weighted_score' 
            ? 'border-primary ring-2 ring-primary' 
            : ''
        }`}
        onClick={() => handleChange('rerank_strategy', 'weighted_score')}
      >
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Sliders className="w-5 h-5" />
            Weighted Score
          </CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">
            Adjustable vector/keyword weights
          </p>
          <div className="mt-2 text-xs">
            Vector: {settings.vector_weight * 100}% | 
            Keyword: {settings.keyword_weight * 100}%
          </div>
        </CardContent>
      </Card>

      {/* Rerank Model */}
      <Card 
        className={`cursor-pointer transition-all ${
          settings.rerank_strategy === 'rerank_model' 
            ? 'border-primary ring-2 ring-primary' 
            : ''
        }`}
        onClick={() => handleChange('rerank_strategy', 'rerank_model')}
      >
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Star className="w-5 h-5" />
            Rerank Model
          </CardTitle>
          <Badge variant="secondary">Recommended</Badge>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">
            Cross-encoder reranking for best results
          </p>
          {settings.rerank_model_id && (
            <div className="mt-2 text-xs">
              Model: {settings.rerank_model_id}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  </div>
)}
```

### 9.5 Weight Sliders

```typescript
{settings.rerank_strategy === 'weighted_score' && (
  <div className="space-y-4 mt-4">
    <div className="space-y-2">
      <div className="flex justify-between">
        <Label>Vector Weight</Label>
        <span className="text-sm text-muted-foreground">
          {Math.round(settings.vector_weight * 100)}%
        </span>
      </div>
      <Slider
        value={[settings.vector_weight * 100]}
        onValueChange={(value) => {
          const vectorWeight = value[0] / 100;
          const keywordWeight = 1 - vectorWeight;
          handleChange('vector_weight', vectorWeight);
          handleChange('keyword_weight', keywordWeight);
        }}
        min={0}
        max={100}
        step={5}
      />
    </div>

    <div className="space-y-2">
      <div className="flex justify-between">
        <Label>Keyword Weight</Label>
        <span className="text-sm text-muted-foreground">
          {Math.round(settings.keyword_weight * 100)}%
        </span>
      </div>
      <Slider
        value={[settings.keyword_weight * 100]}
        onValueChange={(value) => {
          const keywordWeight = value[0] / 100;
          const vectorWeight = 1 - keywordWeight;
          handleChange('keyword_weight', keywordWeight);
          handleChange('vector_weight', vectorWeight);
        }}
        min={0}
        max={100}
        step={5}
      />
    </div>
  </div>
)}
```

### 9.6 Top K Slider

```typescript
<div className="space-y-2">
  <div className="flex justify-between">
    <Label>Top K Results</Label>
    <span className="text-sm text-muted-foreground">
      {settings.top_k} results
    </span>
  </div>
  <Slider
    value={[settings.top_k]}
    onValueChange={(value) => handleChange('top_k', value[0])}
    min={1}
    max={100}
    step={1}
  />
</div>
```

### 9.7 Score Threshold

```typescript
<div className="flex items-center justify-between">
  <div>
    <Label>Score Threshold</Label>
    <p className="text-sm text-muted-foreground">
      Filter results below minimum score
    </p>
  </div>
  <Switch
    checked={settings.score_threshold_enabled}
    onCheckedChange={(value) => handleChange('score_threshold_enabled', value)}
  />
</div>

{settings.score_threshold_enabled && (
  <div className="space-y-2 mt-4">
    <div className="flex justify-between">
      <Label>Minimum Score</Label>
      <span className="text-sm text-muted-foreground">
        {settings.score_threshold.toFixed(2)}
      </span>
    </div>
    <Slider
      value={[settings.score_threshold * 100]}
      onValueChange={(value) => handleChange('score_threshold', value[0] / 100)}
      min={0}
      max={100}
      step={5}
    />
  </div>
)}
```

---

## 10. RTL Support

### 10.1 Hebrew/Arabic Text Detection

```typescript
const containsRTL = (text: string): boolean => {
  const rtlPattern = /[\u0590-\u05FF\u0600-\u06FF\u0750-\u077F\uFB1D-\uFB4F\u08A0-\u08FF]/;
  return rtlPattern.test(text);
};
```

### 10.2 Usage in Chunk Preview

```typescript
<pre
  dir={containsRTL(chunk.content) ? 'rtl' : 'ltr'}
  style={{ textAlign: containsRTL(chunk.content) ? 'right' : 'left' }}
  className="text-sm whitespace-pre-wrap"
>
  {chunk.content}
</pre>
```

---

## 11. File Extraction Methods

### 11.1 Display in File List

```typescript
{file.embedding_status === 'completed' && file.extraction_method && (
  <Badge variant="outline" className="text-xs">
    {file.extraction_method}
  </Badge>
)}
```

### 11.2 Supported Methods

- `OCR` - For scanned documents
- `Unstructured` - Using unstructured.io library
- `pdfplumber` - PDF text extraction
- `PyMuPDF` - Alternative PDF extraction

---

## 12. Control Elements API Wiring Table

| Control Element | Type | API Endpoint | Data Binding | Validation |
|----------------|------|--------------|--------------|------------|
| File Upload | `FormData` | `POST /api/rag/upload` | Manual | Max 50 files, type check |
| File List | `useQuery` | `GET /api/rag/collections/:id/files` | Auto-refresh 5s | N/A |
| Delete File | `useMutation` | `DELETE /api/rag/files/:id` | Invalidate query | Confirm dialog |
| Download File | `useQuery` (blob) | `GET /api/rag/files/:id/download` | Blob download | N/A |
| Preview File | `useQuery` | `GET /api/rag/files/:id/preview` | Toast display | N/A |
| Toggle File | `useMutation` | `PUT /api/rag/files/:id/toggle` | Optimistic update | N/A |
| Filter Status | State | Client-side filter | Filter array | N/A |
| Sort Files | State | Client-side sort | Sort array | N/A |
| Search Files | State | Client-side search | Filter array | N/A |
| Pagination | State | Client-side slice | Slice array | N/A |
| Embedding Model | `Select` | `GET /api/settings/models/embedding` | Form state | Required |
| Delimiter | `Input` | N/A (form state) | Form state | N/A |
| Max Chunk Length | `Slider` | N/A (form state) | Form state | 100-4096 |
| Chunk Overlap | `Slider` | N/A (form state) | Form state | 0-500 |
| Replace Whitespace | `Switch` | N/A (form state) | Form state | Boolean |
| Delete URLs/Emails | `Switch` | N/A (form state) | Form state | Boolean |
| Q&A Format | `Switch` | N/A (form state) | Form state | Boolean |
| Q&A Language | `Select` | N/A (form state) | Form state | ISO code |
| Index Method | `Card Select` | N/A (form state) | Form state | Enum |
| Search Type | `Card Select` | N/A (form state) | Form state | Enum |
| Rerank Strategy | `Card Select` | N/A (form state) | Form state | Enum |
| Vector Weight | `Slider` | N/A (form state) | Form state | 0-1, sum=1 |
| Keyword Weight | `Slider` | N/A (form state) | Form state | 0-1, sum=1 |
| Top K | `Slider` | N/A (form state) | Form state | 1-100 |
| Score Threshold | `Switch` + `Slider` | N/A (form state) | Form state | 0-1 |
| Save Settings | `useMutation` | `PUT /api/rag/collections/:id/settings` | Invalidate | All fields |
| Preview Chunking | `useMutation` | `POST /api/rag/collections/:id/preview-chunk` | Display result | Sample text |

---

## 13. Implementation Tasks

| Task ID | Component | Priority | Est. Hours | API Connection |
|---------|-----------|----------|------------|----------------|
| UI-4.1 | FilesTable container | High | 4 | `GET /api/rag/collections/:id/files` |
| UI-4.2 | File upload component | High | 4 | `POST /api/rag/upload` |
| UI-4.3 | File list with progress | High | 6 | Auto-refresh 5s |
| UI-4.4 | File actions (delete/download/preview) | High | 6 | Multiple endpoints |
| UI-4.5 | File filtering | Medium | 3 | Client-side |
| UI-4.6 | File sorting | Medium | 3 | Client-side |
| UI-4.7 | File search | Medium | 2 | Client-side |
| UI-4.8 | Pagination | Medium | 2 | Client-side |
| UI-4.9 | Progress panel | High | 4 | Auto-refresh |
| UI-4.10 | ChunkSettingsTab | High | 8 | `PUT /api/rag/collections/:id/settings/chunk` |
| UI-4.11 | IndexMethodTab | Medium | 4 | Form state |
| UI-4.12 | RetrievalSettingsTab | High | 8 | `PUT /api/rag/collections/:id/settings/retrieval` |
| UI-4.13 | PreviewChunkDialog | Medium | 6 | `POST /api/rag/collections/:id/preview-chunk` |
| UI-4.14 | RTL support | Medium | 3 | Client-side |
| UI-4.15 | Zustand store | High | 8 | UI state only |
| UI-4.16 | API integration | High | 8 | All endpoints |

**Total:** 77 hours (~10 days)

---

**Document Location:** `E:\Business\code\Arish-v4\docs\rag-file-management.md`  
**Status:** Production Ready  
**Last Updated:** 2026-03-22
