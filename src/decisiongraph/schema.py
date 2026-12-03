"""Schema, constraints, indexes, and typed models for the DecisionGraph model.

Graph model (from PROJECT_SPEC.md):

Nodes
-----
Person, Agent, Component, File, Commit, Decision, Evidence, Source, Task

Decision props: id, title, rationale, status, decided_at, valid_from,
valid_until, forbid_patterns (list of regex strings, optional)
Evidence props: id, quote, span_start, span_end
Source props: id, type, ref, text

Relationships
-------------
(Person)-[:OWNS]->(Component)
(File)-[:PART_OF]->(Component)
(Decision)-[:CONSTRAINS]->(Component)
(Commit)-[:TOUCHES]->(File)
(Decision)-[:SUPERSEDES]->(Decision)
(Commit)-[:IMPLEMENTS]->(Decision)
(Decision)-[:CONFLICTS_WITH]->(Decision)
(Decision)-[:SUPPORTED_BY]->(Evidence)-[:FROM]->(Source)
(Task)-[:DEPENDS_ON]->(Decision)
(Task)-[:BLOCKS]->(Task)
(Task)-[:ASSIGNED_TO]->(Person)
(Person|Agent)-[:PROPOSED]->(Decision)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

# --------------------------------------------------------------------------- #
# Constraints / indexes DDL
#
# NOTE: plain CREATE CONSTRAINT / CREATE INDEX syntax is UNVERIFIED against
# a running relate binary (see docs/RELATE_NOTES.md). These statements are
# isolated here so a single correction fixes everything.
# --------------------------------------------------------------------------- #

CONSTRAINTS: list[str] = [
    # Unique id per node label
    "CREATE CONSTRAINT decision_id IF NOT EXISTS FOR (d:Decision) REQUIRE d.id IS UNIQUE",
    "CREATE CONSTRAINT evidence_id IF NOT EXISTS FOR (e:Evidence) REQUIRE e.id IS UNIQUE",
    "CREATE CONSTRAINT source_id IF NOT EXISTS FOR (s:Source) REQUIRE s.id IS UNIQUE",
    "CREATE CONSTRAINT task_id IF NOT EXISTS FOR (t:Task) REQUIRE t.id IS UNIQUE",
    "CREATE CONSTRAINT person_id IF NOT EXISTS FOR (p:Person) REQUIRE p.id IS UNIQUE",
    "CREATE CONSTRAINT agent_id IF NOT EXISTS FOR (a:Agent) REQUIRE a.id IS UNIQUE",
    "CREATE CONSTRAINT component_id IF NOT EXISTS FOR (c:Component) REQUIRE c.id IS UNIQUE",
    "CREATE CONSTRAINT file_id IF NOT EXISTS FOR (f:File) REQUIRE f.id IS UNIQUE",
    "CREATE CONSTRAINT commit_id IF NOT EXISTS FOR (c:Commit) REQUIRE c.id IS UNIQUE",
]

INDEXES: list[str] = [
    # Helpful lookups used by brief/guard/blast
    "CREATE INDEX decision_status IF NOT EXISTS FOR (d:Decision) ON (d.status)",
    "CREATE INDEX component_name IF NOT EXISTS FOR (c:Component) ON (c.name)",
    "CREATE INDEX person_name IF NOT EXISTS FOR (p:Person) ON (p.name)",
    "CREATE INDEX source_type IF NOT EXISTS FOR (s:Source) ON (s.type)",
    "CREATE INDEX task_id_idx IF NOT EXISTS FOR (t:Task) ON (t.id)",
]

RELATIONSHIP_TYPES: list[str] = [
    "OWNS",
    "PART_OF",
    "CONSTRAINS",
    "TOUCHES",
    "SUPERSEDES",
    "IMPLEMENTS",
    "CONFLICTS_WITH",
    "SUPPORTED_BY",
    "FROM",
    "DEPENDS_ON",
    "BLOCKS",
    "ASSIGNED_TO",
    "PROPOSED",
]

# --------------------------------------------------------------------------- #
# Typed models
# --------------------------------------------------------------------------- #

DecisionStatus = Literal["proposed", "active", "superseded", "rejected"]
SourceType = Literal["adr", "pr", "issue", "commit"]


@dataclass
class Person:
    id: str
    name: str
    role: str | None = None  # e.g. "owner" of a component


@dataclass
class Agent:
    id: str
    name: str


@dataclass
class Component:
    id: str
    name: str


@dataclass
class File:
    id: str
    path: str


@dataclass
class Commit:
    id: str
    sha: str
    message: str
    authored_at: str  # ISO-8601


@dataclass
class Decision:
    id: str
    title: str
    rationale: str
    status: DecisionStatus = "proposed"
    decided_at: str | None = None
    valid_from: str | None = None
    valid_until: str | None = None
    forbid_patterns: list[str] = field(default_factory=list)


@dataclass
class Evidence:
    id: str
    quote: str
    span_start: int | None = None
    span_end: int | None = None


@dataclass
class Source:
    id: str
    type: SourceType
    ref: str
    text: str


@dataclass
class Task:
    id: str
    title: str
    depends_on_decision: str | None = None
    blocks_task: str | None = None
    assigned_to: str | None = None  # person id


@dataclass
class Proposal:
    """A proposed decision awaiting accept/reject (P5)."""

    id: str
    decision: Decision
    proposed_by: str  # person or agent id
    source_id: str
    quote: str  # verbatim, validated at propose time


# --------------------------------------------------------------------------- #
# Schema helpers
# --------------------------------------------------------------------------- #

NODE_LABELS = [
    "Person",
    "Agent",
    "Component",
    "File",
    "Commit",
    "Decision",
    "Evidence",
    "Source",
    "Task",
]

# relationship: (source_label, rel_type, target_label)
RELATIONSHIP_SPEC: list[tuple[str, str, str]] = [
    ("Person", "OWNS", "Component"),
    ("File", "PART_OF", "Component"),
    ("Decision", "CONSTRAINS", "Component"),
    ("Commit", "TOUCHES", "File"),
    ("Decision", "SUPERSEDES", "Decision"),
    ("Commit", "IMPLEMENTS", "Decision"),
    ("Decision", "CONFLICTS_WITH", "Decision"),
    ("Decision", "SUPPORTED_BY", "Evidence"),
    ("Evidence", "FROM", "Source"),
    ("Task", "DEPENDS_ON", "Decision"),
    ("Task", "BLOCKS", "Task"),
    ("Task", "ASSIGNED_TO", "Person"),
    ("Person", "PROPOSED", "Decision"),
    ("Agent", "PROPOSED", "Decision"),
]

__all__ = [
    "CONSTRAINTS",
    "INDEXES",
    "NODE_LABELS",
    "RELATIONSHIP_SPEC",
    "RELATIONSHIP_TYPES",
    "Agent",
    "Commit",
    "Component",
    "Decision",
    "DecisionStatus",
    "Evidence",
    "File",
    "Person",
    "Proposal",
    "Source",
    "SourceType",
    "Task",
]
