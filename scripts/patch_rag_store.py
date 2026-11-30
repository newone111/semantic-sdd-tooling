#!/usr/bin/env python3
"""Simple fix - store pre-computed embeddings directly in pgvector"""

endpoint_code = '''

@router.post("/embeddings/store")
async def store_embeddings(
    request: Request,
    file_id: str = Body(...),
    collection_id: str = Body(...),
    user_id: str = Body(...),
    chunks: list = Body(...),
):
    """Store pre-computed embeddings directly (no re-embedding needed)"""
    from fastapi import HTTPException
    from app.config import logger, DSN
    import asyncpg
    import uuid

    try:
        if not chunks:
            raise HTTPException(status_code=400, detail="No chunks provided")

        conn = await asyncpg.connect(DSN)
        
        # Get or create collection
        collection = await conn.fetchrow(
            "SELECT cuuid FROM langchain_pg_collection WHERE name = $1",
            collection_id
        )
        if collection:
            collection_uuid = collection['cuuid']
        else:
            collection_uuid = str(uuid.uuid4())
            await conn.execute(
                "INSERT INTO langchain_pg_collection (cuuid, name) VALUES ($1, $2)",
                collection_uuid,
                collection_id
            )

        # Insert embeddings directly
        for chunk in chunks:
            content_text = chunk.get("content", "")
            embedding = chunk.get("embedding", [])
            chunk_index = chunk.get("chunk_index", 0)

            if not content_text or not embedding:
                continue

            await conn.execute(
                """INSERT INTO langchain_pg_embedding (uuid, collection, cdata, embedding, custom_id)
                   VALUES ($1, $2, $3, $4, $5)""",
                str(uuid.uuid4()),
                collection_uuid,
                content_text,
                embedding,
                f"{file_id}_{chunk_index}"
            )

        await conn.close()
        
        logger.info(f"Stored {len(chunks)} embeddings for {file_id}")

        return {
            "status": True,
            "message": f"Stored {len(chunks)} embeddings",
            "file_id": file_id,
            "count": len(chunks),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error storing embeddings: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
'''

try:
    with open('/app/app/routes/document_routes.py', 'r') as f:
        content = f.read()
    
    import re
    pattern = r'@router\.post\("/embeddings/store"\).*?(?=\n@router|\n\ndef |\Z)'
    content = re.sub(pattern, endpoint_code.strip(), content, flags=re.DOTALL)
    
    with open('/app/app/routes/document_routes.py', 'w') as f:
        f.write(content)
    print("Fixed - simple direct storage")
except Exception as e:
    print(f"Error: {e}")