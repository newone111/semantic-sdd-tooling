#!/bin/bash
set -euo pipefail

THRESHOLD_PCT="${BIFROST_ERROR_THRESHOLD_PCT:-5}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

METRICS=$(docker exec arish-bifrost wget -qO- http://localhost:8080/metrics 2>/dev/null || echo "")
if [ -z "$METRICS" ]; then exit 0; fi

ERROR_TOTAL=$(echo "$METRICS" | grep "^bifrost_error_requests_total " | awk '{print $2}' | tail -1 || echo 0)
REQUEST_TOTAL=$(echo "$METRICS" | grep "^bifrost_requests_total " | awk '{print $2}' | tail -1 || echo 0)

if [ "$REQUEST_TOTAL" -eq 0 ]; then
    exit 0
fi

ERROR_PCT=$(echo "scale=2; $ERROR_TOTAL * 100 / $REQUEST_TOTAL" | bc 2>/dev/null || echo 0)

if (( $(echo "$ERROR_PCT > $THRESHOLD_PCT" | bc -l) )); then
    "$SCRIPT_DIR/dispatcher.sh" warning "Bifrost Error Rate" \
        "Error rate ${ERROR_PCT}% exceeds threshold ${THRESHOLD_PCT}% (${ERROR_TOTAL}/${REQUEST_TOTAL} requests)"
fi
