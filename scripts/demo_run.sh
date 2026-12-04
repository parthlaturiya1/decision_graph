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

if [ ! -f "$DB_PATH" ]; then
  echo ">>> Seeding DecisionGraph store at ${DB_PATH}..."
  "$PY" scripts/build_fixture.py --output data/fixture/tidewater >/dev/null
  "$PY" -m decisiongraph.cli seed --db "$DB_PATH"
fi

echo ""
echo "=== 1. Agent Brief Before Editing auth-sessions ==="
"$PY" -m decisiongraph.cli brief src/tidewater/auth/session_store.py --db "$DB_PATH"

echo ""
echo "=== 2. Guard Blocks Redis in auth-sessions (with D-014 receipts + D-018 alternative) ==="
set +e
"$PY" -m decisiongraph.cli guard --db "$DB_PATH" --diff - <<'EOF'
diff --git a/src/tidewater/auth/session_store.py b/src/tidewater/auth/session_store.py
--- a/src/tidewater/auth/session_store.py
+++ b/src/tidewater/auth/session_store.py
@@ -1,3 +1,5 @@
+import redis
+client = redis.Redis(host="localhost")
 def lookup_session(session_id: str):
EOF
GUARD_RC=$?
set -e
echo "(dg guard exit code: ${GUARD_RC})"

echo ""
echo "=== 3. Guard Allows Sanctioned D-018 In-Process LRU Alternative in auth-sessions ==="
"$PY" -m decisiongraph.cli guard --db "$DB_PATH" --diff - <<'EOF'
diff --git a/src/tidewater/auth/session_store.py b/src/tidewater/auth/session_store.py
--- a/src/tidewater/auth/session_store.py
+++ b/src/tidewater/auth/session_store.py
@@ -1,3 +1,5 @@
+from tidewater.auth.lru_cache import AuthLruCache
+session_cache = AuthLruCache(max_entries=4096, ttl_seconds=30)
 def lookup_session(session_id: str):
EOF

echo ""
echo "=== 4. Guard Allows Redis in catalog (component-scoped D-021) ==="
"$PY" -m decisiongraph.cli guard --db "$DB_PATH" --diff - <<'EOF'
diff --git a/src/tidewater/catalog/read_through_cache.py b/src/tidewater/catalog/read_through_cache.py
--- a/src/tidewater/catalog/read_through_cache.py
+++ b/src/tidewater/catalog/read_through_cache.py
@@ -1,2 +1,3 @@
+import redis
EOF

echo ""
echo "=== 5. 4-Hop Blast Radius of Superseding D-009 ==="
"$PY" -m decisiongraph.cli blast D-009 --db "$DB_PATH"

echo ""
echo "=== 6. Deterministic Graph Health Audit ==="
"$PY" -m decisiongraph.cli health --db "$DB_PATH"

echo ""
echo "=== 7. Persistence Check Across Fresh Process Restart ==="
"$PY" -m decisiongraph.cli history --db "$DB_PATH"
"$PY" -c "from pathlib import Path; import sys; sys.path.insert(0, 'src'); from decisiongraph.relate_client import RelateClient; c=RelateClient(Path('${DB_PATH}'), read_only=True); info=c.info(); print(f'Persisted store: {info.node_count} nodes, {info.rel_count} rels, {info.total_bytes} bytes')"
