"""Tests for the Tidewater ingest pipeline.

Uses a single session-scoped ingested store so we do not respawn the
``relate`` CLI hundreds of times. All Relate access goes through
RelateClient.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from decisiongraph.ingest import main as ingest_main, _validate_quote
from decisiongraph.relate_client import RelateClient

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = ROOT / "data" / "fixture"


@pytest.fixture(scope="session")
def built_fixture(tmp_path_factory) -> Path:
    subprocess.run([sys.executable, "scripts/build_fixture.py"], cwd=ROOT, check=True)
    return FIXTURE_DIR


@pytest.fixture(scope="session")
def ingested_store(built_fixture: Path, tmp_path_factory) -> Path:
    store = tmp_path_factory.mktemp("store") / "decisiongraph.rl"
    ingest_main(store)
    return store


def _client(store: Path) -> RelateClient:
    return RelateClient(store)


def test_ingest_creates_expected_nodes(ingested_store: Path) -> None:
    client = _client(ingested_store)
    res = client.run_query(
        "MATCH (n) RETURN labels(n) AS ls, count(n) AS c ORDER BY ls",
        read_only=True,
    )
    counts = {r["ls"][0]: r["c"] for r in res.rows if r["ls"]}
    assert counts.get("Decision", 0) >= 11
    assert counts.get("Person", 0) == 5
    assert counts.get("Component", 0) == 5
    assert counts.get("Source", 0) >= 5
    assert counts.get("Evidence", 0) >= 5
    assert counts.get("Task", 0) >= 4


def test_d14_active_with_redis_forbid_pattern(ingested_store: Path) -> None:
    client = _client(ingested_store)
    res = client.run_query(
        "MATCH (d:Decision {id: $id}) RETURN d.status AS status, d.forbid_patterns AS fp",
        params={"id": "D-014"},
        read_only=True,
    )
    assert res.rows[0]["status"] == "active"
    assert "redis" in res.rows[0]["fp"]


def test_d003_superseded_by_d012(ingested_store: Path) -> None:
    client = _client(ingested_store)
    res = client.run_query(
        "MATCH (a:Decision {id: $a})-[r:SUPERSEDES]->(b:Decision {id: $b}) "
        "RETURN type(r) AS t, a.status AS astatus, b.status AS bstatus",
        params={"a": "D-012", "b": "D-003"},
        read_only=True,
    )
    row = res.rows[0]
    assert row["t"] == "SUPERSEDES"
    assert row["astatus"] == "active"
    assert row["bstatus"] == "superseded"


def test_d16_d17_conflict(ingested_store: Path) -> None:
    client = _client(ingested_store)
    res = client.run_query(
        "MATCH (a:Decision {id: $a})-[r:CONFLICTS_WITH]->(b:Decision {id: $b}) "
        "RETURN type(r) AS t",
        params={"a": "D-016", "b": "D-017"},
        read_only=True,
    )
    assert res.rows[0]["t"] == "CONFLICTS_WITH"


def test_evidence_quotes_are_verbatim(ingested_store: Path) -> None:
    client = _client(ingested_store)
    res = client.run_query(
        "MATCH (d:Decision)-[:SUPPORTED_BY]->(e:Evidence)-[:FROM]->(s:Source) "
        "RETURN e.quote AS quote, s.text AS text",
        read_only=True,
    )
    for row in res.rows:
        assert row["quote"] in row["text"], f"quote not verbatim: {row['quote']!r}"


def test_d011_has_no_evidence(ingested_store: Path) -> None:
    client = _client(ingested_store)
    res = client.run_query(
        "MATCH (d:Decision {id: $id})-[:SUPPORTED_BY]->(e:Evidence) RETURN count(e) AS c",
        params={"id": "D-011"},
        read_only=True,
    )
    assert res.rows[0]["c"] == 0


def test_validate_quote_rejects_non_verbatim() -> None:
    with pytest.raises(ValueError):
        _validate_quote("not present in source", "the actual source text", "S-x")


def test_ingest_idempotent(built_fixture: Path, tmp_path: Path) -> None:
    store = tmp_path / "decisiongraph.rl"
    ingest_main(store)
    c1 = _client(store)
    n1 = c1.run_query("MATCH (n) RETURN count(n) AS c", read_only=True).rows[0]["c"]
    ingest_main(store)  # rebuild from scratch
    c2 = _client(store)
    n2 = c2.run_query("MATCH (n) RETURN count(n) AS c", read_only=True).rows[0]["c"]
    assert n1 == n2
