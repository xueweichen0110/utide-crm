#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
mkdir -p logs
exec "${PYTHON_EXECUTABLE:-python3}" run_sync.py >> logs/sync.log 2>&1
