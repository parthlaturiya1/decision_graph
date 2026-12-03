"""Tests for P3 deterministic reasoning core: brief, guard, blast, history, search, and health."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from decisiongraph.guard import guard
from decisiongraph.health import health
from decisiongraph.ingest import ingest_fixture
from decisiongraph.queries import (
    DecisionNotFoundError,
    blast,
    brief,
    history,
    search_decisions,
)
from decisiongraph.relate_client import RelateClient
from decisiongraph.schema import apply_schema

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = REPO_ROOT / "data" / "fixture" / "tidewater"


@pytest.fixture(scope="module")
def seeded_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Seed one read-only Tidewater .rl database for deterministic P3 query tests."""
    if not (FIXTURE_DIR / ".git").exists():
        subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "build_fixture.py"), "--output", str(FIXTURE_DIR)],
            check=True,
        )
    db_path = tmp_path_factory.mktemp("p3_store") / "tidewater.rl"
    ingest_fixture(FIXTURE_DIR, db_path)
    return db_path


def test_brief_auth_and_checkout_with_history(seeded_db: Path) -> None:
    with RelateClient(seeded_db, read_only=True) as client:
        auth = brief(client, ["src/tidewater/auth/session_store.py", "missing/file.py"])
        assert auth["unmapped_files"] == ["missing/file.py"]
        assert [c["name"] for c in auth["components"]] == ["auth-sessions"]
        assert auth["owners"] == ["Maya"]
        active_ids = [d["id"] for d in auth["active_decisions"]]
        assert active_ids == ["D-005", "D-014", "D-018"]
        d014 = next(d for d in auth["active_decisions"] if d["id"] == "D-014")
        assert d014["evidence"][0]["source_id"] == "PR-142"
        assert "22 minutes" in d014["evidence"][0]["quote"]

        checkout = brief(client, ["src\\tidewater\\checkout\\order_status.py"])
        assert [c["name"] for c in checkout["components"]] == ["checkout"]
        assert checkout["owners"] == ["Alex"]
        assert len(checkout["superseded_history"]) == 1
        hist = checkout["superseded_history"][0]
        assert hist["id"] == "D-003"
        assert hist["superseded_by"]["id"] == "D-012"
        assert "D-003" in hist["summary"] and "D-012" in hist["summary"]
        assert [t["task_id"] for t in checkout["stale_tasks"]] == ["T-19"]


def test_guard_blocks_redis_in_auth_with_receipts_and_alternative_acceptance_3(seeded_db: Path) -> None:
    redis_auth_diff = (
        "diff --git a/src/tidewater/auth/session_store.py b/src/tidewater/auth/session_store.py\n"
        "--- a/src/tidewater/auth/session_store.py\n"
        "+++ b/src/tidewater/auth/session_store.py\n"
        "@@ -1,3 +1,5 @@\n"
        "+import redis\n"
        "+client = redis.Redis(host='localhost')\n"
        " def lookup_session(session_id: str):\n"
    )
    redis_catalog_diff = (
        "diff --git a/src/tidewater/catalog/read_through_cache.py b/src/tidewater/catalog/read_through_cache.py\n"
        "--- a/src/tidewater/catalog/read_through_cache.py\n"
        "+++ b/src/tidewater/catalog/read_through_cache.py\n"
        "@@ -1,2 +1,3 @@\n"
        "+import redis\n"
    )
    remove_redis_diff = (
        "diff --git a/src/tidewater/auth/session_store.py b/src/tidewater/auth/session_store.py\n"
        "--- a/src/tidewater/auth/session_store.py\n"
        "+++ b/src/tidewater/auth/session_store.py\n"
        "@@ -1,3 +1,3 @@\n"
        "-import redis\n"
        "+from tidewater.auth.lru_cache import AuthLruCache\n"
    )

    with RelateClient(seeded_db, read_only=True) as client:
        blocked = guard(client, redis_auth_diff)
        assert blocked["allowed"] is False
        assert blocked["verdict"] == "BLOCK"
        assert blocked["touched_components"] == ["auth-sessions"]
        assert len(blocked["violations"]) == 1
        v = blocked["violations"][0]
        assert v["kind"] == "forbid_pattern"
        assert v["decision_id"] == "D-014"
        assert v["owners"] == ["Maya"]
        assert v["receipts"][0]["source_id"] == "PR-142"
        assert "22 minutes" in v["receipts"][0]["quote"]
        assert v["suggested_alternative"]["id"] == "D-018"

        # Same keyword on catalog must pass (component-scoped graph check!)
        catalog_ok = guard(client, redis_catalog_diff)
        assert catalog_ok["allowed"] is True
        assert catalog_ok["verdict"] == "ALLOW"
        assert catalog_ok["touched_components"] == ["catalog"]

        # Removing forbidden import in '-' lines must NOT block
        cleanup_ok = guard(client, remove_redis_diff)
        assert cleanup_ok["allowed"] is True

        # Referencing superseded D-003 in a plan blocks and suggests D-012
        sup_block = guard(
            client,
            "Wire up D-003 polling loop for order status",
            files=["src/tidewater/checkout/order_status.py"],
        )
        assert sup_block["allowed"] is False
        assert sup_block["violations"][0]["kind"] == "superseded_decision"
        assert sup_block["violations"][0]["decision_id"] == "D-003"
        assert sup_block["violations"][0]["suggested_alternative"]["id"] == "D-012"
        assert any(w["task_id"] == "T-19" for w in sup_block["warnings"])


def test_blast_d009_4_hop_chain_acceptance_4(seeded_db: Path) -> None:
    with RelateClient(seeded_db, read_only=True) as client:
        res = blast(client, "D-009")
        assert res["decision"]["id"] == "D-009"
        assert [c["name"] for c in res["components"]] == ["api-gateway"]
        assert [(t["id"], t["depth"], t["owner"]) for t in res["impacted_tasks"]] == [
            ("T-31", 2, "Sam"),
            ("T-32", 3, "Alex"),
            ("T-35", 4, "Alex"),
        ]
        assert res["affected_owners"] == ["Alex", "Sam"]
        assert res["max_depth"] == 4
        assert res["chains"] == [["T-31"], ["T-31", "T-32"], ["T-31", "T-32", "T-35"]]

        d003_blast = blast(client, "D-003")
        assert len(d003_blast["stale_dependencies"]) == 1
        assert d003_blast["stale_dependencies"][0]["task_id"] == "T-19"
        assert d003_blast["stale_dependencies"][0]["superseded_by"] == ["D-012"]

        with pytest.raises(DecisionNotFoundError):
            blast(client, "D-999")


def test_history_and_fulltext_search(seeded_db: Path) -> None:
    with RelateClient(seeded_db, read_only=True) as client:
        hist = history(client, component="checkout")
        assert len(hist) == 1
        assert hist[0]["new_id"] == "D-012"
        assert hist[0]["old_id"] == "D-003"

        hits = search_decisions(client, "Redis")
        hit_ids = {h["id"] for h in hits}
        assert {"D-014", "D-021"}.issubset(hit_ids)


def test_health_reports_seeded_gaps_acceptance_8(seeded_db: Path) -> None:
    with RelateClient(seeded_db, read_only=True) as client:
        report = health(client)
        assert report["total_issues"] == 3
        assert report["score"] == 55
        assert report["status"] == "critical"
        assert [g["id"] for g in report["evidence_gaps"]] == ["D-011"]
        assert report["unowned_decisions"] == []
        assert report["circular_blocks"] == []
        assert [(s["task_id"], s["decision_id"], s["replaced_by"]) for s in report["stale_dependencies"]] == [
            ("T-19", "D-003", "D-012")
        ]
        assert [(c["left_id"], c["right_id"]) for c in report["unresolved_conflicts"]] == [
            ("D-016", "D-017")
        ]


def test_health_catches_broken_graph_cycle_and_orphans(tmp_path: Path) -> None:
    broken_db = tmp_path / "broken.rl"
    with RelateClient(broken_db) as client:
        apply_schema(client)
        # Build a 3-node BLOCKS cycle, an orphan Decision (no component, no evidence),
        # and a Decision constraining an unowned Component (with evidence).
        client.execute(
            "CREATE (ta:Task {id: 'T-A', title: 'Task A', status: 'blocked'})"
            "-[:BLOCKS]->(tb:Task {id: 'T-B', title: 'Task B', status: 'blocked'})"
            "-[:BLOCKS]->(tc:Task {id: 'T-C', title: 'Task C', status: 'blocked'})"
            "-[:BLOCKS]->(ta) "
            "CREATE (:Decision {id: 'D-ORPHAN', title: 'Orphan', rationale: 'No comp/ev', "
            "status: 'active', decided_at: '2026-02-01T00:00:00Z', valid_from: '2026-02-01T00:00:00Z', "
            "forbid_patterns: []}) "
            "CREATE (du:Decision {id: 'D-UNOWNED', title: 'Unowned comp', rationale: 'Has ev, no owner', "
            "status: 'active', decided_at: '2026-02-01T00:00:00Z', valid_from: '2026-02-01T00:00:00Z', "
            "forbid_patterns: []})-[:CONSTRAINS]->(:Component {name: 'orphan-comp'}) "
            "CREATE (du)-[:SUPPORTED_BY]->(:Evidence {id: 'EV-U', quote: 'x', span_start: 0, span_end: 1})"
            "-[:FROM]->(:Source {id: 'S-U', type: 'adr', ref: 'ADR-U', text: 'x'})"
        )

        report = health(client)
        assert [c["cycle"] for c in report["circular_blocks"]] == [["T-A", "T-B", "T-C", "T-A"]]
        assert [g["id"] for g in report["evidence_gaps"]] == ["D-ORPHAN"]
        assert [(u["id"], u["reason"]) for u in report["unowned_decisions"]] == [
            ("D-ORPHAN", "orphan_no_component"),
            ("D-UNOWNED", "unowned_component"),
        ]
        assert report["score"] < 100


def test_guard_ignores_comments_word_boundaries_and_inherits_parent_dir(seeded_db: Path) -> None:
    new_file_diff = """diff --git a/src/tidewater/auth/new_session_helper.py b/src/tidewater/auth/new_session_helper.py
--- /dev/null
+++ b/src/tidewater/auth/new_session_helper.py
@@ -0,0 +1,2 @@
+import redis
+client = redis.Redis()
"""
    safe_word_diff = """diff --git a/src/tidewater/auth/session_store.py b/src/tidewater/auth/session_store.py
--- a/src/tidewater/auth/session_store.py
+++ b/src/tidewater/auth/session_store.py
@@ -1,2 +1,5 @@
+# Note: avoid redis here per D-014
+\"\"\"Never connect to redis for session storage.\"\"\"
+def redistribute_tokens(items):
+    return items
"""
    with RelateClient(seeded_db, read_only=True) as client:
        inherited_res = guard(client, new_file_diff)
        assert inherited_res["allowed"] is False
        assert inherited_res["touched_components"] == ["auth-sessions"]
        assert inherited_res["violations"][0]["decision_id"] == "D-014"

        safe_res = guard(client, safe_word_diff)
        assert safe_res["allowed"] is True
        assert safe_res["violations"] == []

        ast_docstring_safe = """diff --git a/src/tidewater/auth/session_store.py b/src/tidewater/auth/session_store.py
--- a/src/tidewater/auth/session_store.py
+++ b/src/tidewater/auth/session_store.py
@@ -1,2 +1,4 @@
+def safe_cache():
+    \"\"\"Do not store tokens in redis.\"\"\"
+    return True
"""
        assert guard(client, ast_docstring_safe)["allowed"] is True

        br = brief(client, ["src/tidewater/auth/new_session_helper.py"])
        assert br["files"][0]["component"] == "auth-sessions"
        assert br["files"][0]["inherited_from"] == "src/tidewater/auth"
