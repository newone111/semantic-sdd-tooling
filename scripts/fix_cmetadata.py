#!/usr/bin/env python3
import re

with open('/app/app/routes/document_routes.py', 'r') as f:
    content = f.read()

# Replace the incorrect pattern
old = '''                f"{file_id}_{chunk_index}"
            )'''

new = '''                f"{file_id}_{chunk_index}",
                {}
            )'''

content = content.replace(old, new)

with open('/app/app/routes/document_routes.py', 'w') as f:
    f.write(content)

print('Fixed')