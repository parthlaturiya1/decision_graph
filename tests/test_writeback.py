"""Tests for P5 gated write-back (propose, accept, reject) and multi-process concurrency."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from decisiongraph.cli import EXIT_OK, EXIT_PROVENANCE, main
from decisiongraph.ingest import ingest_fixture
from decisiongraph.relate_client import RelateClient
from decisiongraph.schema import ProvenanceError
from decisiongraph.writeback import (
    WritebackStateError,
    accept_decision,
    propose_decision,
    reject_decision,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = REPO_ROOT / "data" / "fixture" / "tidewater"


@pytest.fixture()
def writable_db(tmp_path: Path) -> Path:
    if not (FIXTURE_DIR / "AGENTS.md").exists():
        subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "build_fixture.py"), "--output", str(FIXTURE_DIR)],
            check=True,
        )
    db_path = tmp_path / "decisiongraph.rl"
    ingest_fixture(FIXTURE_DIR, db_path)
    return db_path


def test_propose_non_verbatim_quote_rejected_acceptance_5(
    writable_db: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source_text = "ADR-022: After load testing at 40k RPS, we replace static limits with adaptive rate limiting."
    with RelateClient(writable_db) as client:
        with pytest.raises(ProvenanceError, match="verbatim"):
            propose_decision(
                client,
                decision_id="D-022",
                title="Adaptive gateway limits",
                rationale="Handle 40k RPS smoothly.",
                components=["api-gateway"],
                quote="This paraphrased quote is not in the ADR.",
                source_id="ADR-022",
                source_type="adr",
                source_ref="docs/adr/ADR-022.md",
                source_text=source_text,
                proposer="antigravity",
                proposer_type="agent",
            )
        # Ensure nothing was written
        rows = client.execute("MATCH (d:Decision {id: 'D-022'}) RETURN d.id AS id").rows
        assert rows == []

    # Also verify CLI returns EXIT_PROVENANCE
    rc = main(
        [
            "propose",
            "--db",
            str(writable_db),
            "--id",
            "D-022",
            "--title",
            "Adaptive limits",
            "--rationale",
            "Handle bursts.",
            "--component",
            "api-gateway",
            "--quote",
            "Non-verbatim sentence",
            "--source-id",
            "ADR-022",
            "--source-text",
            source_text,
            "--proposer",
            "antigravity",
            "--proposer-type",
            "agent",
            "--json",
        ]
    )
    assert rc == EXIT_PROVENANCE
    assert "verbatim" in json.loads(capsys.readouterr().out)["error"].lower()


def test_propose_accept_supersedes_atomically_acceptance_6_and_reject(
    writable_db: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    src_text = "ADR-022: After load testing, we adopt adaptive token buckets at the gateway."
    quote = "we adopt adaptive token buckets at the gateway"

    # Propose via Agent provenance
    rc = main(
        [
            "propose",
            "--db",
            str(writable_db),
            "--id",
            "D-022",
            "--title",
            "Adaptive token buckets at gateway",
            "--rationale",
            "Adjust refill rates dynamically during promo bursts.",
            "--component",
            "api-gateway",
            "--quote",
            quote,
            "--source-id",
            "ADR-022",
            "--source-type",
            "adr",
            "--source-ref",
            "docs/adr/ADR-022.md",
            "--source-text",
            src_text,
            "--proposer",
            "coding-agent",
            "--proposer-type",
            "agent",
            "--proposer-model",
            "gemini",
            "--supersedes",
            "D-009",
            "--json",
        ]
    )
    assert rc == EXIT_OK
    prop_out = json.loads(capsys.readouterr().out)
    assert prop_out["status"] == "proposed"
    assert prop_out["proposer_type"] == "agent"

    # Accept in one transaction: flips D-009 -> superseded (with valid_until) and D-022 -> active + SUPERSEDES
    rc_acc = main(["accept", "D-022", "--db", str(writable_db), "--json"])
    assert rc_acc == EXIT_OK
    acc_out = json.loads(capsys.readouterr().out)
    assert acc_out["status"] == "active"
    assert acc_out["superseded_id"] == "D-009"
    assert acc_out["superseded_status"] == "superseded"
    assert acc_out["superseded_valid_until"]

    with RelateClient(writable_db, read_only=True) as client:
        row = client.execute(
            "MATCH (a:Agent {id: 'coding-agent'})-[:PROPOSED]->(dnew:Decision {id: 'D-022'})"
            "-[:SUPERSEDES]->(dold:Decision {id: 'D-009'}) "
            "RETURN dnew.status AS new_st, dold.status AS old_st, dold.valid_until AS old_vu"
        ).single()
        assert row["new_st"] == "active"
        assert row["old_st"] == "superseded"
        assert row["old_vu"]

        # Propose D-023 and reject it without deleting history
        propose_decision(
            client=RelateClient(writable_db),
            decision_id="D-023",
            title="Use global mutex for sessions",
            rationale="Simple lock.",
            components=["auth-sessions"],
            quote="Use global mutex for sessions",
            source_id="PR-180",
            source_type="pr",
            source_ref="PR-180#1",
            source_text="Idea: Use global mutex for sessions on single worker.",
            proposer="Maya",
            proposer_type="person",
        )
        with RelateClient(writable_db) as writer:
            rej = reject_decision(writer, "D-023", reason="Kills multi-worker throughput.")
            assert rej["status"] == "rejected"
            with pytest.raises(WritebackStateError):
                accept_decision(writer, "D-023")


def test_two_concurrent_proposers_and_acceptors_no_corruption_acceptance_7(writable_db: Path) -> None:
    """Spawn two real OS processes racing to propose + accept superseding D-009 simultaneously."""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT / "src")

    worker_code = (
        "import json, sys\n"
        "from decisiongraph.relate_client import RelateClient\n"
        "from decisiongraph.writeback import propose_decision, accept_decision, WritebackStateError\n"
        "db_path, did, title = sys.argv[1], sys.argv[2], sys.argv[3]\n"
        "with RelateClient(db_path, max_retries=16, base_backoff_s=0.02) as c:\n"
        "    propose_decision(\n"
        "        c, decision_id=did, title=title, rationale=title,\n"
        "        components=['api-gateway'], quote=title,\n"
        "        source_id=f'ADR-{did}', source_type='adr', source_ref=f'docs/{did}.md',\n"
        "        source_text=f'Spec: {title}', proposer='Sam', proposer_type='person',\n"
        "        supersedes='D-009',\n"
        "    )\n"
        "    try:\n"
        "        res = accept_decision(c, did)\n"
        "        print(json.dumps({'did': did, 'outcome': 'accepted', 'res': res}))\n"
        "    except WritebackStateError as exc:\n"
        "        print(json.dumps({'did': did, 'outcome': 'blocked_loser', 'err': str(exc)}))\n"
    )

    p1 = subprocess.Popen(
        [sys.executable, "-c", worker_code, str(writable_db), "D-101", "Adaptive gateway v1"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    p2 = subprocess.Popen(
        [sys.executable, "-c", worker_code, str(writable_db), "D-102", "Adaptive gateway v2"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )

    out1, err1 = p1.communicate(timeout=45)
    out2, err2 = p2.communicate(timeout=45)
    assert p1.returncode == 0, err1
    assert p2.returncode == 0, err2

    r1 = json.loads(out1.strip().splitlines()[-1])
    r2 = json.loads(out2.strip().splitlines()[-1])
    outcomes = sorted([r1["outcome"], r2["outcome"]])
    # Exactly ONE process wins superseding active D-009; the second sees D-009 is no longer active
    assert outcomes == ["accepted", "blocked_loser"]

    with RelateClient(writable_db, read_only=True) as reader:
        sup_count = reader.execute(
            "MATCH (d:Decision)-[:SUPERSEDES]->(old:Decision {id: 'D-009'}) "
            "RETURN count(d) AS cnt, old.status AS old_status"
        ).single()
        assert sup_count["cnt"] == 1
        assert sup_count["old_status"] == "superseded"

        active_winners = reader.execute(
            "MATCH (d:Decision {status: 'active'}) WHERE d.id IN ['D-101', 'D-102'] RETURN d.id AS id"
        ).rows
        assert len(active_winners) == 1
