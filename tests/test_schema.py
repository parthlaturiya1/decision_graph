"""Tests for schema models, constraints, and indexes."""

from __future__ import annotations

from decisiongraph.schema import (
    CONSTRAINTS,
    INDEXES,
    NODE_LABELS,
    RELATIONSHIP_SPEC,
    RELATIONSHIP_TYPES,
    Agent,
    Component,
    Decision,
    Evidence,
    Person,
    Source,
    Task,
)


def test_decision_model_defaults() -> None:
    d = Decision(id="D-001", title="Postgres primary", rationale="ACID")
    assert d.id == "D-001"
    assert d.status == "proposed"
    assert d.forbid_patterns == []


def test_decision_model_all_statuses() -> None:
    for status in ("proposed", "active", "superseded", "rejected"):
        d = Decision(id="D-x", title="t", rationale="r", status=status)  # type: ignore[arg-type]
        assert d.status == status


def test_evidence_model() -> None:
    e = Evidence(id="E-1", quote="verbatim quote here", span_start=0, span_end=20)
    assert e.quote == "verbatim quote here"
    assert e.span_start == 0
    assert e.span_end == 20


def test_source_model() -> None:
    s = Source(id="S-1", type="adr", ref="ADR-001", text="some source text")
    assert s.type == "adr"
    assert s.ref == "ADR-001"


def test_task_model() -> None:
    t = Task(id="T-31", title="Tune gateway limits", depends_on_decision="D-009")
    assert t.depends_on_decision == "D-009"


def test_person_and_component() -> None:
    p = Person(id="p-1", name="Maya", role="owner")
    c = Component(id="c-1", name="auth-sessions")
    assert p.role == "owner"
    assert c.name == "auth-sessions"


def test_agent_model() -> None:
    a = Agent(id="a-1", name="Cline")
    assert a.name == "Cline"


def test_constraints_non_empty() -> None:
    assert len(CONSTRAINTS) >= 9  # one per node label
    assert all("CREATE CONSTRAINT" in c for c in CONSTRAINTS)
    assert all("IS UNIQUE" in c for c in CONSTRAINTS)


def test_indexes_non_empty() -> None:
    assert len(INDEXES) >= 3
    assert all("CREATE INDEX" in i for i in INDEXES)


def test_relationship_types() -> None:
    expected = {
        "OWNS", "PART_OF", "CONSTRAINS", "TOUCHES", "SUPERSEDES",
        "IMPLEMENTS", "CONFLICTS_WITH", "SUPPORTED_BY", "FROM",
        "DEPENDS_ON", "BLOCKS", "ASSIGNED_TO", "PROPOSED",
    }
    assert set(RELATIONSHIP_TYPES) == expected


def test_relationship_spec() -> None:
    assert len(RELATIONSHIP_SPEC) == 14
    # Check a few known edges
    assert ("Person", "OWNS", "Component") in RELATIONSHIP_SPEC
    assert ("Decision", "SUPERSEDES", "Decision") in RELATIONSHIP_SPEC
    assert ("Decision", "CONFLICTS_WITH", "Decision") in RELATIONSHIP_SPEC
    assert ("Task", "DEPENDS_ON", "Decision") in RELATIONSHIP_SPEC


def test_node_labels() -> None:
    expected = {
        "Person", "Agent", "Component", "File", "Commit",
        "Decision", "Evidence", "Source", "Task",
    }
    assert set(NODE_LABELS) == expected
