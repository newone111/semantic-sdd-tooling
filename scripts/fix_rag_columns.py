#!/usr/bin/env python3
"""Fix RAG API /embeddings/store with correct column names"""

# Correct schema based on actual table:
# collection_id, embedding, document, cmetadata, custom_id, uuid

new_code = '''        # Insert embeddings
        for chunk in chunks:
            content_text = chunk.get("content", "")
            embedding = chunk.get("embedding", [])
            chunk_index = chunk.get("chunk_index", 0)

            if not content_text or not embedding:
                continue

            # Store text in 'document' column, metadata in 'cmetadata'
            metadata = {
                "file_id": file_id,
                "collection_id": collection_id,
                "user_id": user_id,
                "chunk_index": chunk_index,
            }

            await conn.execute(
                """INSERT INTO langchain_pg_embedding (uuid, collection_id, document, embedding, custom_id, cmetadata)
                   VALUES ($1, $2, $3, $4, $5, $6)""",
                str(uuid.uuid4()),
                collection_uuid,
                content_text,
                embedding,
                f"{file_id}_{chunk_index}",
                json.dumps(metadata)
            )'''

try:
    with open('/app/app/routes/document_routes.py', 'r') as f:
        content = f.read()
    
    import re
    # Find and replace the insert section
    pattern = r'# Insert embeddings.*?await conn\.execute\(\s*""".*?""".*?\) '
    replacement = new_code
    
    content = re.sub(pattern, replacement, content, flags=re.DOTALL)
    
    with open('/app/app/routes/document_routes.py', 'w') as f:
        f.write(content)
    print("Fixed - using correct column names (document, cmetadata)")
except Exception as e:
    print(f"Error: {e}")