"""Tests for the Relate client using temp stores."""

from __future__ import annotations

import pytest

from decisiongraph.relate_client import (
    RelateClient,
    RelateConflictError,
    RelateValidationError,
)


def test_write_and_read_back(client: RelateClient) -> None:
    """Write 2 nodes + 1 relationship, then read them back (persistence across
    separate relate CLI processes is implied by new process per call)."""
    client.run_query(
        "CREATE (p:Person {id: $id, name: $name}) "
        "CREATE (c:Component {id: $cid, name: $cname})",
        params={"id": "p-1", "name": "Maya", "cid": "c-1", "cname": "auth-sessions"},
    )
    client.run_query(
        "MATCH (p:Person {id: $pid}), (c:Component {id: $cid}) "
        "CREATE (p)-[:OWNS]->(c)",
        params={"pid": "p-1", "cid": "c-1"},
    )

    res = client.run_query(
        "MATCH (n) RETURN n.id AS id, n.name AS name ORDER BY n.id",
        read_only=True,
    )
    ids = {row["id"] for row in res.rows}
    assert ids == {"p-1", "c-1"}

    rels = client.run_query(
        "MATCH (a)-[r:OWNS]->(b) RETURN type(r) AS rel ORDER BY rel",
        read_only=True,
    )
    assert rels.rows[0]["rel"] == "OWNS"


def test_param_binding(client: RelateClient) -> None:
    """Parameters are bound via --param, never pasted into the statement."""
    client.run_query("CREATE (p:Person {id: $id})", params={"id": "p-param"})
    res = client.run_query(
        "MATCH (p:Person {id: $id}) RETURN p.id AS id",
        params={"id": "p-param"},
        read_only=True,
    )
    assert res.rows[0]["id"] == "p-param"


def test_read_only_query(client: RelateClient) -> None:
    """read_only=True opens the store for reading only."""
    client.run_query("CREATE (p:Person {id: $id})", params={"id": "p-ro"})
    res = client.run_query(
        "MATCH (p:Person {id: $id}) RETURN p.id AS id",
        params={"id": "p-ro"},
        read_only=True,
    )
    assert res.rows[0]["id"] == "p-ro"


def test_validation_error_on_bad_cypher(client: RelateClient) -> None:
    """Malformed Cypher raises RelateValidationError (exit 6)."""
    client.run_query("CREATE (p:Person {id: $id})", params={"id": "p-err"})
    with pytest.raises(RelateValidationError):
        client.run_query("MATCH (n RETURN n", read_only=True)


def test_clear_errors(client: RelateClient) -> None:
    """clear_errors resets last_error."""
    client.run_query("CREATE (p:Person {id: $id})", params={"id": "p-clear"})
    try:
        client.run_query("MATCH (n RETURN n", read_only=True)
    except RelateValidationError:
        pass
    assert client.last_error is not None
    client.clear_errors()
    assert client.last_error is None


def test_retry_on_conflict_succeeds_first_try(client: RelateClient) -> None:
    """retry_on_conflict returns the result when no conflict occurs."""
    calls = 0

    def fn() -> str:
        nonlocal calls
        calls += 1
        client.run_query("CREATE (p:Person {id: $id})", params={"id": "p-retry"})
        return "ok"

    result = client.retry_on_conflict(fn, max_attempts=3)
    assert result == "ok"
    assert calls == 1


def test_retry_on_conflict_exhausts_attempts(client: RelateClient) -> None:
    """retry_on_conflict raises after max_attempts if always conflicting."""
    attempts = 0

    def always_conflict() -> str:
        nonlocal attempts
        attempts += 1
        raise RelateConflictError("write-write conflict")

    with pytest.raises(RelateConflictError):
        client.retry_on_conflict(always_conflict, max_attempts=3)
    assert attempts == 3
