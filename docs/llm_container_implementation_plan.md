# LLM Container Implementation Plan

## Overview

This document outlines the implementation plan for adding vLLM-based LLM container support to Arish-v4, with both Docker configuration and UI for managing containers and models.

## Requirements Summary

1. **Docker Service**: Add new docker service named `arish-v4-vllm` to docker-compose.yml
2. **Model Types**: Support 3 model categories - LLM, Embedding, and Rerank
3. **Configuration Options**: Both `.env` variables and Settings UI
4. **Network**: Internal docker network (`arish-v4`)
5. **Host Folder Mapping**: Access local host folders for existing LLM models

---

## Implementation Tasks

### 1. Docker Configuration (`docker-compose.yml`)

Add the `arish-v4-vllm` service to the existing docker-compose.yml:

```yaml
arish-v4-vllm:
  image: vllm/vllm-openai:latest
  container_name: arish-v4-vllm
  networks:
    - arish-v4
  ports:
    - '8000:8000' # Exposed for external access; internal access via hostname
  volumes:
    - ${VLLM_MODELS_PATH:-/opt/models}:/models:ro
  environment:
    - VLLM_USE_V1=1
    - NVIDIA_VISIBLE_DEVICES=all
    - HUGGING_FACE_HUB_TOKEN=${HF_TOKEN:-}
  deploy:
    resources:
      reservations:
        devices:
          - driver: nvidia
            count: 1
            capabilities: [gpu]
  command: >
    vllm serve /models/${VLLM_MODEL_NAME}
    --task ${VLLM_MODEL_TASK:-generate}
    --gpu-memory-utilization ${VLLM_GPU_MEMORY_UTILIZATION:-0.85}
    --max-model-len ${VLLM_MAX_MODEL_LEN:-4096}
    --port 8000
    --host 0.0.0.0
  restart: unless-stopped
```

**Environment Variables** (to be added to `.env`):

```
# vLLM Container Configuration
VLLM_MODELS_PATH=/opt/models
VLLM_MODEL_NAME=meta-llama/Llama-3-8B-Instruct
VLLM_MODEL_TASK=generate
VLLM_GPU_MEMORY_UTILIZATION=0.85
VLLM_MAX_MODEL_LEN=4096
HF_TOKEN=
```

### 2. Settings UI Component

Create a new Settings tab "LLM Containers" under System Settings in the navigation.

**Component Location**: `client/src/components/Settings/LLMContainers/`

**Files to Create**:

- `LLMContainersPage.tsx` - Main page component
- `ContainerCard.tsx` - Individual container configuration card
- `ContainerDialog.tsx` - Add/Edit container modal
- `ContainerModels.tsx` - Model selector for each container type
- `index.ts` - Export file

**Features**:

1. List all configured vLLM containers
2. Add/Edit/Remove container configurations
3. Select model type (LLM, Embedding, Rerank)
4. Configure model name, task type, GPU settings
5. Start/Stop/Restart containers via API
6. Status monitoring

### 3. Integration with Existing Settings

**Navigation Entry** (add to `Nav.tsx`):

```typescript
{ to: '/d/llm-containers', icon: Container, label: 'LLM Containers', indent: true },
```

**Route** (add to `routes/Dashboard.tsx`):

```typescript
const LLMContainersPage = lazy(() => import('~/components/Settings/LLMContainers'));
// Add route: /d/llm-containers -> LLMContainersPage
```

**Settings Categories** (use existing System Settings backend):

- Category: `llm_containers`
- Store container configurations in database via existing `/api/system-settings` endpoints

### 4. Data Model

**Container Configuration Schema**:

```typescript
interface LLMContainerConfig {
  container_id: string;
  name: string;
  model_type: 'llm' | 'embedding' | 'rerank';
  model_name: string;
  model_task: string;
  gpu_memory_utilization: number;
  max_model_len: number;
  is_active: boolean;
  port: number;
  created_at: string;
  updated_at: string;
}
```

**Environment Override Schema**:

```typescript
interface LLMContainerEnvOverride {
  container_id: string;
  env_vars: Record<string, string>;
}
```

### 5. API Endpoints

Create or update backend endpoints:

- `GET /api/llm-containers` - List all container configurations
- `POST /api/llm-containers` - Create new container config
- `PUT /api/llm-containers/:id` - Update container config
- `DELETE /api/llm-containers/:id` - Remove container config
- `POST /api/llm-containers/:id/start` - Start container (docker API)
- `POST /api/llm-containers/:id/stop` - Stop container
- `POST /api/llm-containers/:id/restart` - Restart container
- `GET /api/llm-containers/status` - Get all container statuses

### 6. Localization Keys

Add to `client/src/locales/en/translation.json`:

```json
{
  "com_llm_containers_title": "LLM Containers",
  "com_llm_containers_desc": "Manage vLLM model containers for embeddings, reranking, and LLMs",
  "com_llm_containers_add": "Add Container",
  "com_llm_containers_edit": "Edit Container",
  "com_llm_containers_delete": "Delete Container",
  "com_llm_containers_start": "Start",
  "com_llm_containers_stop": "Stop",
  "com_llm_containers_restart": "Restart",
  "com_llm_containers_status": "Status",
  "com_llm_containers_running": "Running",
  "com_llm_containers_stopped": "Stopped",
  "com_llm_containers_model_type": "Model Type",
  "com_llm_containers_model_name": "Model Name",
  "com_llm_containers_gpu_memory": "GPU Memory",
  "com_llm_containers_max_tokens": "Max Tokens",
  "com_llm_containers_host_path": "Host Models Path"
}
```

---

## File Structure

### New Files

```
client/src/components/Settings/LLMContainers/
├── LLMContainersPage.tsx
├── ContainerCard.tsx
├── ContainerDialog.tsx
├── ContainerModels.tsx
├── index.ts
```

### Modified Files

1. `docker-compose.yml` - Add arish-v4-vllm service
2. `.env.example` - Add vLLM environment variables
3. `Nav.tsx` - Add LLM Containers nav link
4. `routes/Dashboard.tsx` - Add route
5. `client/src/locales/en/translation.json` - Add localization keys
6. `packages/data-schemas/src/models/` - Add LLMContainerConfig schema (optional)

---

## Implementation Order

1. **Phase 1**: Docker Configuration
   - Add service to docker-compose.yml
   - Add environment variables to .env.example

2. **Phase 2**: Backend API
   - Create container config API endpoints
   - Add Docker management endpoints

3. **Phase 3**: Settings UI
   - Create LLMContainersPage component
   - Create container dialog/card components

4. **Phase 4**: Integration
   - Add navigation entry
   - Add route
   - Add localization keys

---

## Configuration Options

### Option A: Environment Variables

Users can configure containers via `.env` file:

```env
# Container 1 - Embedding
VLLM_MODELS_PATH=/opt/models
VLLM_MODEL_NAME=sentence-transformers/all-MiniLM-L6-v2
VLLM_MODEL_TASK=embedding
VLLM_CONTAINER_NAME=arish-v4-vllm-embedding

# Container 2 - LLM
# (separate compose override or run separate container)
VLLM_MODEL_NAME=meta-llama/Llama-3-8B-Instruct
VLLM_MODEL_TASK=generate
```

### Option B: Settings UI

Users can manage containers via the Settings UI:

1. Navigate to LLM Containers tab
2. Click "Add Container"
3. Configure model type, name, GPU settings
4. Click Save

---

## Network Configuration

The service will use the existing internal network `arish-v4`:

```yaml
networks:
  - arish-v4
```

This allows other services (api, rag_api, etc.) to access vLLM at:

```
http://arish-v4-vllm:8000
```

---

## Host Folder Mapping

The default host path can be configured via environment or UI:

| Environment Variable | Default       | Description                   |
| -------------------- | ------------- | ----------------------------- |
| `VLLM_MODELS_PATH`   | `/opt/models` | Host folder containing models |

Models directory structure:

```
/opt/models/
├── sentence-transformers/all-MiniLM-L6-v2/
├── BAAI/bge-reranker-base/
└── meta-llama/Llama-3-8B-Instruct/
```

---

## References

- Original documentation: `docs/llm_container.md`
- Existing docker-compose.yml: Root `docker-compose.yml`
- Settings UI pattern: `client/src/components/Settings/System/SystemSettingsPage.tsx`
- LLM Models type: `client/src/common/llm-gateway.ts`
