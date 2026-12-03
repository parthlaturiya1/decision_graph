"""Tests for decisiongraph.relate_client using temp .rl stores."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from decisiongraph.relate_client import (
    RelateClient,
    RelateConflictError,
    RelateUnavailableError,
    RelateValidationError,
)


def test_memory_and_parameter_roundtrip() -> None:
    with RelateClient(":memory:") as client:
        res = client.execute(
            "CREATE (d:Decision {"
            "id: $id, "
            "title: $title, "
            "forbid_patterns: $patterns, "
            "valid_until: $valid_until"
            "}) RETURN d.id AS id, d.title AS title, d.forbid_patterns AS fp, d.valid_until AS vu",
            {
                "id": "D-014",
                "title": "Line 1 with 'single' & \"double\" quotes\nLine 2",
                "patterns": ["redis", "elasticache"],
                "valid_until": None,
            },
        )
        row = res.single()
        assert row["id"] == "D-014"
        assert "Line 2" in row["title"]
        assert row["fp"] == ["redis", "elasticache"]
        assert row["vu"] is None


def test_temp_rl_persistence_and_info(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "store.rl"

    with RelateClient(db_path) as writer:
        writer.execute(
            "CREATE (p:Person {name: $name})-[:OWNS]->(c:Component {name: $comp})",
            {"name": "Maya", "comp": "auth-sessions"},
        )

    with RelateClient(db_path, read_only=True) as reader:
        row = reader.execute(
            "MATCH (p:Person)-[:OWNS]->(c:Component) RETURN p.name AS person, c.name AS comp"
        ).single()
        assert row == {"person": "Maya", "comp": "auth-sessions"}
        info = reader.info()
        assert info.layout == "bundle"
        assert info.node_count == 2
        assert info.rel_count == 1


def test_read_only_missing_store_raises_clear_error(tmp_path: Path) -> None:
    missing = tmp_path / "missing.rl"
    with RelateClient(missing, read_only=True) as client:
        with pytest.raises(RelateUnavailableError) as exc_info:
            client.execute("RETURN 1 AS ok")
        assert "dg seed" in str(exc_info.value)


def test_read_only_tx_rejected(tmp_path: Path) -> None:
    db_path = tmp_path / "ro.rl"
    with RelateClient(db_path) as writer:
        writer.execute("CREATE (:Person {name: 'Sam'})")

    with RelateClient(db_path, read_only=True) as reader, pytest.raises(RelateValidationError):
        reader.run_in_tx(lambda tx: tx.execute("CREATE (:Person {name: 'X'})"))


def test_single_statement_atomicity_rolls_back_on_constraint_error(tmp_path: Path) -> None:
    db_path = tmp_path / "atomic.rl"
    with RelateClient(db_path) as client:
        client.execute("CREATE CONSTRAINT p_name IF NOT EXISTS FOR (p:Person) REQUIRE p.name IS UNIQUE")
        client.execute("CREATE (:Person {name: 'Maya'})")

        with pytest.raises(RelateValidationError):
            client.execute(
                "CREATE (:Component {name: 'orphan-check'}) "
                "WITH 1 AS _ "
                "CREATE (:Person {name: 'Maya'})"
            )

        count = client.execute("MATCH (c:Component {name: 'orphan-check'}) RETURN count(c) AS n").single()["n"]
        assert count == 0


def test_conflict_retry_recovers(monkeypatch: pytest.MonkeyPatch) -> None:
    client = RelateClient(":memory:", max_retries=3, base_backoff_s=0.001)
    attempts = 0

    if client.backend == "cli":
        orig = client._execute_cli_once

        def flaky_exec(cypher: str, params=None, *, read_only: bool = False):
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise RelateConflictError("storage locked", exit_code=5, retryable=True)
            return orig(cypher, params, read_only=read_only)

        monkeypatch.setattr(client, "_execute_cli_once", flaky_exec)
    else:
        orig_native = client._execute_native_on_conn

        def flaky_native(conn, cypher: str, params=None):
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise RelateConflictError("storage locked", exit_code=5, retryable=True)
            return orig_native(conn, cypher, params)

        monkeypatch.setattr(client, "_execute_native_on_conn", flaky_native)

    row = client.execute("RETURN 42 AS answer").single()
    assert row["answer"] == 42
    assert attempts == 3


def test_concurrent_writers_succeed_with_retry(tmp_path: Path) -> None:
    db_path = tmp_path / "concurrent.rl"
    with RelateClient(db_path) as init:
        init.execute("CREATE (:Counter {id: 'c', val: 0})")

    def write_worker(idx: int) -> str:
        with RelateClient(db_path, max_retries=12, base_backoff_s=0.02) as c:
            res = c.execute("CREATE (w:Worker {id: $id}) RETURN w.id AS id", {"id": f"W-{idx}"})
            return str(res.single()["id"])

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(write_worker, range(4)))

    assert sorted(results) == ["W-0", "W-1", "W-2", "W-3"]
    with RelateClient(db_path, read_only=True) as reader:
        n = reader.execute("MATCH (w:Worker) RETURN count(w) AS n").single()["n"]
        assert n == 4
