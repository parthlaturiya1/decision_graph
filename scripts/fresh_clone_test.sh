#!/usr/bin/env bash
set -euo pipefail

SRC_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/dg_fresh_XXXXXX")"
trap 'rm -rf "$TMP_DIR"' EXIT

echo ">>> Cloning repository to clean directory: ${TMP_DIR}/repo"
git clone --quiet "$SRC_REPO" "${TMP_DIR}/repo"
cd "${TMP_DIR}/repo"

echo ">>> Installing package & dev dependencies into isolated .venv"
if command -v python3 >/dev/null 2>&1; then
  PY_SYS="python3"
else
  PY_SYS="python"
fi
"$PY_SYS" -m venv .venv
if [ -x ".venv/Scripts/python.exe" ]; then
  VENV_PY=".venv/Scripts/python.exe"
else
  VENV_PY=".venv/bin/python"
fi

"$VENV_PY" -m pip install --quiet -e ".[dev]"

echo ">>> Running synthetic fixture build & Relate seed"
"$VENV_PY" scripts/build_fixture.py --output data/fixture/tidewater
"$VENV_PY" -m decisiongraph.cli seed --db data/decisiongraph.rl

echo ">>> Verifying core CLI acceptance flows (brief, guard block/allow, blast, health)"
"$VENV_PY" -m decisiongraph.cli brief src/tidewater/auth/session_store.py --db data/decisiongraph.rl --json | "$VENV_PY" -c "import json,sys; d=json.load(sys.stdin); assert 'D-014' in [x['id'] for x in d['active_decisions']]"

set +e
"$VENV_PY" -m decisiongraph.cli guard --db data/decisiongraph.rl --diff - <<'EOF'
diff --git a/src/tidewater/auth/session_store.py b/src/tidewater/auth/session_store.py
--- a/src/tidewater/auth/session_store.py
+++ b/src/tidewater/auth/session_store.py
@@ -1,2 +1,3 @@
+import redis
EOF
BLOCK_RC=$?
set -e
test "$BLOCK_RC" -eq 3

"$VENV_PY" -m decisiongraph.cli guard --db data/decisiongraph.rl --diff - <<'EOF'
diff --git a/src/tidewater/catalog/read_through_cache.py b/src/tidewater/catalog/read_through_cache.py
--- a/src/tidewater/catalog/read_through_cache.py
+++ b/src/tidewater/catalog/read_through_cache.py
@@ -1,2 +1,3 @@
+import redis
EOF

"$VENV_PY" -m decisiongraph.cli blast D-009 --db data/decisiongraph.rl --json | "$VENV_PY" -c "import json,sys; d=json.load(sys.stdin); assert d['affected_owners']==['Alex','Sam'] and [t['id'] for t in d['impacted_tasks']]==['T-31','T-32','T-35']"
"$VENV_PY" -m decisiongraph.cli health --db data/decisiongraph.rl --json | "$VENV_PY" -c "import json,sys; d=json.load(sys.stdin); assert d['score']==55 and d['total_issues']==3"

echo ">>> Running full pytest suite inside fresh clone"
"$VENV_PY" -m pytest -v

echo ">>> Fresh-clone verification PASSED."
