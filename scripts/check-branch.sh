#!/bin/bash
# BRANCH CHECK: Run before ANY work to verify we're on a feature branch
# Usage: source this or check manually

BRANCH=$(git rev-parse --abbrev-ref HEAD)

if [ "$BRANCH" = "main" ] || [ "$BRANCH" = "master" ]; then
    echo ""
    echo "=========================================="
    echo "  BLOCKED: ON MAIN/MASTER BRANCH"
    echo "=========================================="
    echo ""
    echo "Current branch: $BRANCH"
    echo ""
    echo "Create a feature branch FIRST:"
    echo "  git checkout -b feature/<name>"
    echo ""
    echo "Then create planning doc:"
    echo "  docs/planning/<area>/<name>.md"
    echo ""
    exit 1
fi

echo "Branch: $BRANCH - OK (feature branch)"
