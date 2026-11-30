#!/bin/bash
set -e

cd "$(dirname "$0")/.."

echo "Building client..."
cd client && npm run build && cd ..

echo "Restarting LibreChat (Express) to clear stale index.html cache..."
docker restart LibreChat

echo "Restarting arish-nginx to pick up new nginx.conf if changed..."
docker restart arish-nginx

sleep 3

echo "Verifying..."
HASH=$(curl -s http://localhost:3080/ | grep -oP 'vendor\.[A-Za-z0-9_-]+\.js' | head -1)
if [ -n "$HASH" ]; then
  echo "✅ Frontend served: $HASH"
else
  echo "❌ Failed to verify — check manually: curl -s http://localhost:3080/ | grep vendor"
  exit 1
fi
