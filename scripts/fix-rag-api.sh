#!/bin/bash

# RAG API Quick Fix Script
# Fixes the missing /embeddings/store endpoint issue

set -e

echo "=========================================="
echo "  RAG API Fix - Adding /embeddings/store"
echo "=========================================="
echo ""

# Step 1: Check if RAG API container is running
echo "🔍 Checking RAG API container status..."
if ! docker ps --format "{{.Names}}" | grep -q "^rag_api$"; then
  echo "❌ RAG API container is not running!"
  echo "   Start it with: docker start rag_api"
  exit 1
fi
echo "✅ RAG API container is running"
echo ""

# Step 2: Patch the RAG API
echo "🔧 Patching RAG API with /embeddings/store endpoint..."

docker exec rag_api python3 << 'PYTHON_EOF'
import os

ROUTES_FILE = "/app/app/routes/document_routes.py"
BACKUP_FILE = "/app/app/routes/document_routes.py.bak"

# Read current file
with open(ROUTES_FILE, 'r') as f:
    content = f.read()

# Check if endpoint already exists
if '@router.post("/embeddings/store")' in content:
    print("✅ Endpoint /embeddings/store already exists")
    exit(0)

# Create backup
import shutil
shutil.copy2(ROUTES_FILE, BACKUP_FILE)
print(f"📦 Created backup: {BACKUP_FILE}")

# New endpoint code
new_endpoint = '''

@router.post("/embeddings/store")
async def store_embeddings(
    request: Request,
    file_id: str = Body(...),
    collection_id: str = Body(...),
    user_id: str = Body(...),
    chunks: list = Body(...),
):
    """Store pre-computed embeddings in pgvector"""
    try:
        from langchain_core.documents import Document
        
        documents = []
        ids = []
        
        for chunk in chunks:
            content_text = chunk.get("content", "")
            embedding = chunk.get("embedding", [])
            chunk_index = chunk.get("chunk_index", 0)
            
            if not content_text or not embedding:
                continue
            
            doc = Document(
                page_content=content_text,
                metadata={
                    "file_id": file_id,
                    "collection_id": collection_id,
                    "user_id": user_id,
                    "chunk_index": chunk_index,
                }
            )
            documents.append(doc)
            ids.append(f"{file_id}_{chunk_index}")
        
        if not documents:
            raise HTTPException(status_code=400, detail="No valid chunks provided")
        
        # Add to vector store
        if hasattr(vector_store, 'aadd_documents'):
            await vector_store.aadd_documents(documents, ids=ids)
        else:
            vector_store.add_documents(documents, ids=ids)
        
        logger.info(f"Stored {len(documents)} embeddings for file {file_id}")
        
        return {
            "status": True,
            "message": f"Stored {len(documents)} embeddings",
            "file_id": file_id,
            "count": len(documents),
        }
    except Exception as e:
        logger.error(f"Error storing embeddings: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
'''

# Append endpoint
content = content.rstrip() + '\n' + new_endpoint + '\n'

# Write back
with open(ROUTES_FILE, 'w') as f:
    f.write(content)

print("✅ Endpoint added successfully to document_routes.py")
PYTHON_EOF

if [ $? -ne 0 ]; then
  echo "❌ Patching failed!"
  exit 1
fi
echo ""

# Step 3: Restart RAG API
echo "🔄 Restarting RAG API container..."
docker restart rag_api
echo "⏳ Waiting for RAG API to start (10 seconds)..."
sleep 10
echo ""

# Step 4: Verify endpoint exists
echo "🔍 Verifying endpoint was added..."
if docker exec rag_api grep -q 'store_embeddings' /app/app/routes/document_routes.py; then
  echo "✅ Endpoint found in routes file"
else
  echo "❌ Endpoint NOT found in routes file!"
  echo "   Restoring from backup..."
  docker exec rag_api cp /app/app/routes/document_routes.py.bak /app/app/routes/document_routes.py
  docker restart rag_api
  exit 1
fi
echo ""

# Step 5: Test health endpoint
echo "🏥 Testing RAG API health..."
if curl -s http://localhost:8000/health > /dev/null 2>&1; then
  echo "✅ RAG API health endpoint responding"
else
  echo "⚠️  RAG API health endpoint not responding (may need more time)"
fi
echo ""

# Step 6: Update backend controller
echo "📝 Updating backend controller to use /embeddings/store..."

BACKEND_FILE="api/server/controllers/rag/files.js"

if [ ! -f "$BACKEND_FILE" ]; then
  echo "❌ Backend file not found: $BACKEND_FILE"
  exit 1
fi

# Check if already using /embeddings/store
if grep -q '/embeddings/store' "$BACKEND_FILE"; then
  echo "✅ Backend already uses /embeddings/store"
else
  # Replace /embed with /embeddings/store
  sed -i 's|`${ragApiUrl}/embed`|`${ragApiUrl}/embeddings/store`|g' "$BACKEND_FILE"
  
  if grep -q '/embeddings/store' "$BACKEND_FILE"; then
    echo "✅ Updated backend controller to use /embeddings/store"
  else
    echo "⚠️  Could not update backend controller"
  fi
fi
echo ""

# Step 7: Summary
echo "=========================================="
echo "  ✅ RAG API Fix Complete!"
echo "=========================================="
echo ""
echo "Next steps:"
echo "1. Restart the backend (if running):"
echo "   docker restart api"
echo ""
echo "2. Upload files via Knowledgebase UI:"
echo "   http://localhost:3080/knowledge-base"
echo ""
echo "3. Or test via CLI:"
echo "   node upload-hebrew-files.js"
echo ""
echo "4. Verify embeddings completed:"
echo "   Check files show status: completed"
echo ""
echo "=========================================="
