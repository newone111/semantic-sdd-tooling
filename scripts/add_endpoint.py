#!/usr/bin/env python3
"""Add /embeddings/store endpoint to RAG API"""

endpoint_code = '''

@router.post("/embeddings/store")
async def store_embeddings(
    request: Request,
    file_id: str = Body(...),
    collection_id: str = Body(...),
    user_id: str = Body(...),
    chunks: list = Body(...),
):
    """Store pre-computed embeddings from LibreChat backend"""
    from fastapi import HTTPException
    from app.config import logger, DSN
    import asyncpg
    import json
    import uuid

    try:
        if not chunks:
            raise HTTPException(status_code=400, detail="No chunks provided")

        conn = await asyncpg.connect(DSN)
        
        # Get collection UUID
        collection = await conn.fetchrow(
            "SELECT uuid FROM langchain_pg_collection WHERE name = $1",
            collection_id
        )
        
        if collection:
            collection_uuid = str(collection['uuid'])
        else:
            collection_uuid = str(uuid.uuid4())
            await conn.execute(
                "INSERT INTO langchain_pg_collection (uuid, name) VALUES ($1, $2)",
                collection_uuid,
                collection_id
            )

        # Store each chunk with embedding
        stored_count = 0
        for chunk in chunks:
            content = chunk.get("content", "")
            embedding = chunk.get("embedding", [])
            chunk_index = chunk.get("chunk_index", 0)

            if not content or not embedding:
                continue

            embed_str = str(embedding)
            
            metadata = {
                "file_id": file_id,
                "collection_id": collection_id,
                "user_id": user_id,
                "chunk_index": chunk_index,
            }

            await conn.execute(
                """INSERT INTO langchain_pg_embedding 
                   (uuid, collection_id, document, embedding, custom_id, cmetadata)
                   VALUES ($1, $2, $3, $4, $5, $6)""",
                str(uuid.uuid4()),
                collection_uuid,
                content,
                embed_str,
                f"{file_id}_{chunk_index}",
                json.dumps(metadata)
            )
            stored_count += 1

        await conn.close()
        
        logger.info(f"Stored {stored_count} embeddings for file {file_id}")

        return {
            "status": True,
            "message": f"Stored {stored_count} embeddings",
            "file_id": file_id,
            "count": stored_count,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error storing embeddings: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
'''

with open('/app/app/routes/document_routes.py', 'r') as f:
    content = f.read()

# Check if endpoint exists
if '@router.post("/embeddings/store")' in content:
    print("Endpoint already exists")
else:
    content = content.rstrip() + '\n' + endpoint_code + '\n'
    with open('/app/app/routes/document_routes.py', 'w') as f:
        f.write(content)
    print("Endpoint added successfully")