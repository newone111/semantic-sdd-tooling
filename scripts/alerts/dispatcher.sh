#!/bin/bash
set -euo pipefail

WEBHOOK_URL="${ALERT_SLACK_WEBHOOK:-}"
if [ -z "$WEBHOOK_URL" ]; then
    echo "ALERT_SLACK_WEBHOOK not set. Skipping alert."
    exit 0
fi

SEVERITY="${1:-info}"
TITLE="${2:-LLM Gateway Alert}"
MESSAGE="${3:-}"
COLOR="${4:-#36a64f}"

case "$SEVERITY" in
    critical) COLOR="#FF0000" ;;
    warning)  COLOR="#FFA500" ;;
    info)     COLOR="#36a64f" ;;
esac

PAYLOAD=$(cat <<EOF
{
    "attachments": [{
        "color": "${COLOR}",
        "title": "${TITLE}",
        "text": "${MESSAGE}",
        "footer": "LLM Gateway • $(hostname)",
        "ts": $(date +%s)
    }]
}
EOF
)

curl -sS -X POST -H "Content-Type: application/json" -d "$PAYLOAD" "$WEBHOOK_URL" > /dev/null
