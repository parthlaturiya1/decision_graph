"""Tests for decisiongraph.schema constraints, indexes, models, and provenance checks."""

from __future__ import annotations

from pathlib import Path

import pytest

from decisiongraph.relate_client import RelateClient, RelateValidationError
from decisiongraph.schema import (
    Agent,
    CommitNode,
    Component,
    Decision,
    DecisionStatus,
    Evidence,
    FileNode,
    Person,
    ProvenanceError,
    RelType,
    Source,
    SourceType,
    Task,
    TaskStatus,
    apply_schema,
    validate_evidence_quote,
    verify_schema,
)


def test_apply_and_verify_schema_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "schema.rl"
    with RelateClient(db_path) as client:
        apply_schema(client)
        # Running twice must remain cleanly idempotent
        apply_schema(client)
        report = verify_schema(client)

        assert report["ok"] is True
        assert report["missing_constraints"] == []
        assert report["missing_indexes"] == []
        assert report["offline_indexes"] == []

        # Verify uniqueness constraint enforcement
        client.execute("CREATE (:Decision {id: 'D-001', title: 'Postgres'})")
        with pytest.raises(RelateValidationError):
            client.execute("CREATE (:Decision {id: 'D-001', title: 'Duplicate'})")

        # Verify full-text index works offline
        ft_rows = client.execute(
            "CALL db.index.fulltext.queryNodes('decision_ft', 'Postgres') "
            "YIELD node, score RETURN node.id AS id, score"
        ).rows
        assert len(ft_rows) == 1
        assert ft_rows[0]["id"] == "D-001"


def test_domain_models_and_validations() -> None:
    person = Person(name="Maya", email="maya@tidewater.synthetic")
    agent = Agent(id="antigravity", name="Antigravity", model="gemini")
    comp = Component(name="auth-sessions")
    fnode = FileNode(path="src/tidewater/auth/session_store.py", language="python")
    commit = CommitNode(
        sha="abc123",
        message="fix(auth): ban redis",
        author="Maya",
        authored_at="2026-01-28T10:00:00Z",
    )
    decision = Decision(
        id="D-014",
        title="No Redis for session storage",
        rationale="Redis failover caused outage.",
        status=DecisionStatus.ACTIVE,
        decided_at="2026-01-28T10:00:00Z",
        valid_from="2026-01-28T10:00:00Z",
        forbid_patterns=("redis",),
    )
    source = Source(
        id="PR-142",
        type=SourceType.PR,
        ref="PR-142#comment-1",
        text="Review: Do not use Redis for session storage — outage risk.",
    )
    start, end = validate_evidence_quote(
        "Do not use Redis for session storage",
        source.text,
    )
    evidence = Evidence(
        id="EV-014",
        quote="Do not use Redis for session storage",
        span_start=start,
        span_end=end,
    )
    task = Task(id="T-31", title="Tune gateway limits", status=TaskStatus.OPEN)

    assert person.to_props()["name"] == "Maya"
    assert agent.to_props()["id"] == "antigravity"
    assert comp.to_props()["name"] == "auth-sessions"
    assert fnode.to_props()["path"].endswith("session_store.py")
    assert commit.to_props()["sha"] == "abc123"
    assert decision.to_props()["forbid_patterns"] == ["redis"]
    assert evidence.to_props()["span_start"] == 8
    assert task.to_props()["status"] == "open"
    assert RelType.SUPERSEDES == "SUPERSEDES"


def test_decision_rejects_bad_status_and_bad_regex() -> None:
    with pytest.raises(ValueError):
        Decision(
            id="D-X",
            title="Bad status",
            rationale="Nope",
            status="archived",
            decided_at="2026-01-01T00:00:00Z",
            valid_from="2026-01-01T00:00:00Z",
        )

    with pytest.raises(ValueError, match="Invalid regex"):
        Decision(
            id="D-Y",
            title="Bad regex",
            rationale="Nope",
            status="active",
            decided_at="2026-01-01T00:00:00Z",
            valid_from="2026-01-01T00:00:00Z",
            forbid_patterns=("[unclosed",),
        )


def test_validate_evidence_quote_rejects_non_verbatim_and_bad_spans() -> None:
    src = "Do not use Redis for session storage."
    with pytest.raises(ProvenanceError):
        validate_evidence_quote("Never use Redis for sessions", src)

    with pytest.raises(ProvenanceError):
        validate_evidence_quote("   ", src)

    with pytest.raises(ProvenanceError):
        validate_evidence_quote("Do not use Redis", src, span_start=1, span_end=17)
