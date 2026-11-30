#!/usr/bin/env python3
"""Fix RAG API /embeddings/store to use correct column name"""

old_code = '''        collection = await conn.fetchrow(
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
            )'''

new_code = '''        collection = await conn.fetchrow(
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
            )'''

# Also fix embedding insert
old_insert = '''"""INSERT INTO langchain_pg_embedding (uuid, collection, cdata, embedding, custom_id)
                   VALUES ($1, $2, $3, $4, $5)"""'''

new_insert = '''"""INSERT INTO langchain_pg_embedding (uuid, collection_id, cdata, embedding, custom_id)
                   VALUES ($1, $2, $3, $4, $5)"""'''

try:
    with open('/app/app/routes/document_routes.py', 'r') as f:
        content = f.read()
    
    content = content.replace(old_code, new_code)
    content = content.replace(old_insert, new_insert)
    
    with open('/app/app/routes/document_routes.py', 'w') as f:
        f.write(content)
    print("Fixed - using correct column names")
except Exception as e:
    print(f"Error: {e}")