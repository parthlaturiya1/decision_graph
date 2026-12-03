#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ -x ".venv/Scripts/python.exe" ]; then
  PY=".venv/Scripts/python.exe"
elif [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
else
  PY="python3"
fi

export PYTHONPATH="${ROOT_DIR}/src"
DB_PATH="${DG_DB:-data/decisiongraph.rl}"

echo ">>> Resetting Tidewater fixture and Relate store (${DB_PATH})..."
rm -rf data/fixture/tidewater "${DB_PATH}" "${DB_PATH}.wal" "${DB_PATH}.lock"
"$PY" -m decisiongraph.cli seed --db "$DB_PATH" --rebuild-fixture --reset-db
echo ">>> Clean deterministic demo state restored."
