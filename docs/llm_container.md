For serving **embeddings, reranking, and optionally LLMs** with GPU acceleration, the most production-ready approach today is using **vLLM** (official GPU-optimized image) with host-mounted models. vLLM supports all three tasks via a unified OpenAI-compatible API.

Below is a complete, production-ready setup that guarantees fresh code/models, proper GPU passthrough, and flexible model mounting.

---

### 📦 1. Recommended Architecture
```
Host: /opt/models/
  ├── sentence-transformers/all-MiniLM-L6-v2/   (embedding)
  ├── BAAI/bge-reranker-base/                    (reranking)
  └── meta-llama/Llama-3-8B-Instruct/            (LLM, optional)

Docker: mounts /opt/models → /models
        runs vLLM with GPU
        exposes OpenAI-compatible API on :8000
```

> ⚠️ **Note**: vLLM serves **one model per container instance**. If you need multiple models simultaneously, run separate containers or use [`michaelfeil/infinity`](https://github.com/michaelfeil/infinity) (supports multi-model in one process).

---

### 🐳 2. Dockerfile (Custom Build)
Only needed if you want to add custom scripts, dependencies, or lock versions. Otherwise, skip to `docker-compose.yml` and use the official image directly.

```dockerfile
# Use official vLLM GPU image as base (CUDA 12.1, Python 3.10, precompiled wheels)
FROM vllm/vllm-openai:latest

# Install any extra dependencies if needed
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl jq \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Copy custom scripts (if any) LAST to leverage Docker cache
COPY scripts/ ./scripts/
RUN chmod +x scripts/*.sh

EXPOSE 8000
# Default command (overridden in docker-compose)
CMD ["vllm", "serve", "--help"]
```

#### 📝 `.dockerignore` (Critical for Cache & Build Context)
```
.git
.gitignore
*.md
*.log
.env
docker-compose*.yml
Dockerfile*
__pycache__
.vscode
.idea
node_modules
```

---

### 🧩 3. `docker-compose.yml` (Production Ready)
```yaml
version: "3.8"

services:
  model-server:
    build: .
    # OR use official image directly (recommended for production):
    # image: vllm/vllm-openai:latest
    container_name: model-server
    ports:
      - "8000:8000"
    volumes:
      # Mount host models directory into container
      - /opt/models:/models:ro
      # Optional: mount config/scripts
      - ./scripts:/app/scripts:ro
    environment:
      - VLLM_USE_V1=1              # Enable latest vLLM optimizations
      - NVIDIA_VISIBLE_DEVICES=all # GPU passthrough
      - HUGGING_FACE_HUB_TOKEN=${HF_TOKEN:-} # If using gated models
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: 1             # or "all", or specific GPU IDs
              capabilities: [gpu]
    command: >
      vllm serve /models/${MODEL_NAME}
      --task ${MODEL_TASK}
      --gpu-memory-utilization 0.85
      --max-model-len 4096
      --port 8000
      --host 0.0.0.0
      ${EXTRA_ARGS:-}
    restart: unless-stopped
```

---

### 🚀 4. How to Serve Different Model Types

Create a `.env` file in the same directory:
```env
# Choose ONE per run
MODEL_NAME=sentence-transformers/all-MiniLM-L6-v2
MODEL_TASK=embedding

# MODEL_NAME=BAAI/bge-reranker-base
# MODEL_TASK=ranking

# MODEL_NAME=meta-llama/Llama-3-8B-Instruct
# MODEL_TASK=generate
# EXTRA_ARGS=--max-model-len 8192 --tensor-parallel-size 1
```

Run:
```bash
docker compose up -d --build
```

#### ✅ Test Endpoints
- **Embedding**:
  ```bash
  curl -X POST http://localhost:8000/v1/embeddings \
    -H "Content-Type: application/json" \
    -d '{"model": "/models/all-MiniLM-L6-v2", "input": "Hello world"}'
  ```
- **Reranking**:
  ```bash
  curl -X POST http://localhost:8000/v1/ranking \
    -H "Content-Type: application/json" \
    -d '{"model": "/models/bge-reranker-base", "query": "AI models", "documents": ["LLMs are great", "Docker is useful"]}'
  ```
- **LLM Generation**:
  ```bash
  curl -X POST http://localhost:8000/v1/chat/completions \
    -H "Content-Type: application/json" \
    -d '{"model": "/models/Llama-3-8B-Instruct", "messages": [{"role":"user","content":"Hi"}]}'
  ```

---

### 🔌 5. Host Prerequisites
1. **Install NVIDIA Container Toolkit** (required for `--gpus all`):
   ```bash
   distribution=$(. /etc/os-release;echo $ID$VERSION_ID)
   curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
   curl -s -L https://nvidia.github.io/libnvidia-container/$distribution/libnvidia-container.list | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
   sudo apt-get update && sudo apt-get install -y nvidia-container-toolkit
   sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker
   ```
2. **Download models to host** (avoid pulling inside container):
   ```bash
   pip install huggingface-hub
   huggingface-cli download sentence-transformers/all-MiniLM-L6-v2 --local-dir /opt/models/all-MiniLM-L6-v2
   ```

---

### 🔍 6. Verify GPU is Working Inside Container
```bash
docker exec model-server nvidia-smi
docker exec model-server python -c "import torch; print('CUDA:', torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

---

### 🛡️ 7. Prevent "Old Code/Model" Issues (Tying to Your Original Question)
| Problem | Fix |
|--------|-----|
| Docker caches `COPY` layers | Always place `COPY . .` **after** dependency installs. Use `.dockerignore`. |
| Host models not updating | Mount with `:ro` but ensure host files are actually replaced. Use `docker compose up -d --force-recreate` if needed. |
| vLLM still using old weights | vLLM caches models in `/root/.cache/huggingface` by default. Add `--disable-auto-tool-creation` or clear cache: `docker exec model-server rm -rf /root/.cache/huggingface` |
| Build context includes stale files | Run `docker system prune -f` + `docker compose build --no-cache` only for debugging. Prefer `--progress=plain` to verify cache hits. |

---

### 💡 Alternative: Multi-Model in One Container
If you need **embeddings + reranking + LLMs simultaneously** in one process, use:
```yaml
image: michaelfeil/infinity:latest-cuda
command: ["infinity", "serve", "--config", "/app/config.yaml"]
```
`infinity` natively supports multiple models, GPU/CPU fallback, and OpenAI-compatible routing.

---

Let me know:
1. Your host OS & GPU model
2. Whether you need **one container per model** or **multiple models in one container**
3. If you're using gated models (Meta, Mistral, etc.)

I'll tailor the compose config, memory flags, and quantization settings accordingly.