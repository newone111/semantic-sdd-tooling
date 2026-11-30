#!/usr/bin/env python3
with open('/app/app/routes/document_routes.py', 'r') as f:
    content = f.read()

# Replace: embedding → str(embedding)
old = 'embedding,'
new = 'str(embedding),'

content = content.replace(old, new)

with open('/app/app/routes/document_routes.py', 'w') as f:
    f.write(content)

print('Fixed - embedding now to string')