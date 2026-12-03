"""Tests for deterministic ingestion and strict verbatim provenance enforcement."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from decisiongraph.ingest import ingest_fixture, load_fixture_bundle
from decisiongraph.relate_client import RelateClient
from decisiongraph.schema import ProvenanceError

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_SRC = REPO_ROOT / "data" / "fixture" / "tidewater"


def _copy_fixture(tmp_path: Path) -> Path:
    """Ensure a fresh copy of the Tidewater fixture exists under tmp_path."""
    if not FIXTURE_SRC.exists():
        import subprocess
        import sys

        subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "build_fixture.py"), "--output", str(FIXTURE_SRC)],
            check=True,
        )
    dest = tmp_path / "tidewater"
    shutil.copytree(FIXTURE_SRC, dest)
    return dest


def test_ingest_is_idempotent_and_matches_spec_topology(tmp_path: Path) -> None:
    fixture_dir = _copy_fixture(tmp_path)
    db_path = tmp_path / "decisiongraph.rl"

    first = ingest_fixture(fixture_dir, db_path)
    second = ingest_fixture(fixture_dir, db_path)

    assert first == second
    assert first["nodes"] == 113
    assert first["rels"] == 139
    assert first["labels"] == {
        "Commit": 40,
        "Component": 5,
        "Decision": 11,
        "Evidence": 10,
        "File": 25,
        "Person": 5,
        "Source": 13,
        "Task": 4,
    }

    with RelateClient(db_path, read_only=True) as client:
        # 1. D-014 + PR-142 receipt + Maya owner + D-018 alternative
        d014 = client.execute(
            "MATCH (p:Person)-[:PROPOSED]->(d:Decision {id: 'D-014'})-[:CONSTRAINS]->(c:Component), "
            "(d)-[:SUPPORTED_BY]->(e:Evidence)-[:FROM]->(s:Source) "
            "RETURN p.name AS proposer, c.name AS comp, d.forbid_patterns AS fp, "
            "e.quote AS quote, s.id AS source_id"
        ).single()
        assert d014["proposer"] == "Maya"
        assert d014["comp"] == "auth-sessions"
        assert d014["fp"] == ["redis"]
        assert "22 minutes" in d014["quote"]
        assert d014["source_id"] == "PR-142"

        d018 = client.execute(
            "MATCH (d:Decision {id: 'D-018'}) RETURN d.alternative_to AS alt"
        ).single()
        assert d018["alt"] == "D-014"

        # 2. D-003 superseded by D-012 + stale task T-19
        sup = client.execute(
            "MATCH (t:Task {id: 'T-19'})-[:DEPENDS_ON]->(old:Decision)<-[:SUPERSEDES]-(new:Decision) "
            "RETURN old.id AS old_id, old.status AS old_status, new.id AS new_id"
        ).single()
        assert sup == {"old_id": "D-003", "old_status": "superseded", "new_id": "D-012"}

        # 3. D-016 / D-017 conflict on checkout
        conflict = client.execute(
            "MATCH (d2:Decision)-[:CONFLICTS_WITH]->(d1:Decision)-[:CONSTRAINS]->(c:Component) "
            "RETURN d1.id AS d1, d2.id AS d2, c.name AS comp"
        ).single()
        assert conflict == {"d1": "D-016", "d2": "D-017", "comp": "checkout"}

        # 4. D-011 deliberate evidence gap
        d011_ev = client.execute(
            "MATCH (d:Decision {id: 'D-011'}) "
            "OPTIONAL MATCH (d)-[:SUPPORTED_BY]->(e:Evidence) "
            "RETURN count(e) AS ev_count"
        ).single()["ev_count"]
        assert d011_ev == 0

        # 5. 4-hop blast chain from D-009 -> api-gateway <- T-31 -> T-32 -> T-35 -> Alex
        blast = client.execute(
            "MATCH (d:Decision {id: 'D-009'})-[:CONSTRAINS]->(c:Component)"
            "<-[:DEPENDS_ON]-(t1:Task)-[:BLOCKS]->(t2:Task)-[:BLOCKS]->(t3:Task)"
            "-[:ASSIGNED_TO]->(owner:Person) "
            "RETURN c.name AS comp, t1.id AS t1, t2.id AS t2, t3.id AS t3, owner.name AS owner"
        )
        # Note: Task T-31 depends directly on D-009 (not Component), verify exact spec path:
        assert blast.rows == []
        spec_blast = client.execute(
            "MATCH (d:Decision {id: 'D-009'})-[:CONSTRAINS]->(c:Component), "
            "(t1:Task)-[:DEPENDS_ON]->(d), "
            "(t1)-[:BLOCKS]->(t2:Task)-[:BLOCKS]->(t3:Task)-[:ASSIGNED_TO]->(owner:Person) "
            "RETURN c.name AS comp, t1.id AS t1, t2.id AS t2, t3.id AS t3, owner.name AS owner"
        ).single()
        assert spec_blast == {
            "comp": "api-gateway",
            "t1": "T-31",
            "t2": "T-32",
            "t3": "T-35",
            "owner": "Alex",
        }


def test_ingest_rejects_non_verbatim_adr_quote(tmp_path: Path) -> None:
    fixture_dir = _copy_fixture(tmp_path)
    adr_path = fixture_dir / "docs" / "adr" / "ADR-005-jwt-15m-expiry.md"
    content = adr_path.read_text(encoding="utf-8")
    tampered = content.replace(
        "> Issue signed JWT access tokens with a strict 15-minute expiry and require refresh rotation for active sessions.",
        "> Paraphrased quote that does not exist verbatim in the ADR body.",
    )
    adr_path.write_text(tampered, encoding="utf-8")

    db_path = tmp_path / "should_not_exist.rl"
    with pytest.raises(ProvenanceError, match="verbatim"):
        ingest_fixture(fixture_dir, db_path)
    assert not db_path.exists()


def test_ingest_rejects_non_verbatim_pr_quote(tmp_path: Path) -> None:
    fixture_dir = _copy_fixture(tmp_path)
    pr_path = fixture_dir / "docs" / "pr_comments.json"
    pr_data = json.loads(pr_path.read_text(encoding="utf-8"))
    for pr in pr_data["pull_requests"]:
        if pr.get("decision_id") == "D-014":
            pr["quote"] = "Never put sessions in Redis (paraphrased)."
    pr_path.write_text(json.dumps(pr_data), encoding="utf-8")

    with pytest.raises(ProvenanceError, match="verbatim"):
        load_fixture_bundle(fixture_dir)


def test_ingest_rejects_missing_evidence_without_opt_out(tmp_path: Path) -> None:
    fixture_dir = _copy_fixture(tmp_path)
    adr_path = fixture_dir / "docs" / "adr" / "ADR-009-token-bucket-rate-limit.md"
    content = adr_path.read_text(encoding="utf-8").split("## Evidence Quote")[0]
    adr_path.write_text(content, encoding="utf-8")

    with pytest.raises(ProvenanceError, match="Evidence Quote"):
        load_fixture_bundle(fixture_dir)
