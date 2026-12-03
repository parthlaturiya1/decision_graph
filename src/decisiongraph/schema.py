"""Graph schema, constraints/indexes, and typed domain models for DecisionGraph.

Every node label, relationship type, and property matches ``PROJECT_SPEC.md``.
No module outside ``relate_client.py`` touches Relate directly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from decisiongraph.relate_client import RelateClient


class ProvenanceError(ValueError):
    """Raised when an Evidence quote fails verbatim substring or span checks."""


class NodeLabel(StrEnum):
    """Exact node labels in the DecisionGraph data model."""

    PERSON = "Person"
    AGENT = "Agent"
    COMPONENT = "Component"
    FILE = "File"
    COMMIT = "Commit"
    DECISION = "Decision"
    EVIDENCE = "Evidence"
    SOURCE = "Source"
    TASK = "Task"


class RelType(StrEnum):
    """Exact relationship types in the DecisionGraph data model."""

    OWNS = "OWNS"
    PART_OF = "PART_OF"
    CONSTRAINS = "CONSTRAINS"
    TOUCHES = "TOUCHES"
    SUPERSEDES = "SUPERSEDES"
    IMPLEMENTS = "IMPLEMENTS"
    CONFLICTS_WITH = "CONFLICTS_WITH"
    SUPPORTED_BY = "SUPPORTED_BY"
    FROM = "FROM"
    DEPENDS_ON = "DEPENDS_ON"
    BLOCKS = "BLOCKS"
    ASSIGNED_TO = "ASSIGNED_TO"
    PROPOSED = "PROPOSED"


class DecisionStatus(StrEnum):
    """Lifecycle states for a Decision node (history is never overwritten)."""

    PROPOSED = "proposed"
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    REJECTED = "rejected"


class SourceType(StrEnum):
    """Supported provenance source types."""

    ADR = "adr"
    PR = "pr"
    ISSUE = "issue"
    COMMIT = "commit"


class TaskStatus(StrEnum):
    """Task lifecycle states."""

    OPEN = "open"
    BLOCKED = "blocked"
    DONE = "done"


def _require_non_empty(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string.")
    return value


def validate_evidence_quote(
    quote: str,
    source_text: str,
    span_start: int | None = None,
    span_end: int | None = None,
) -> tuple[int, int]:
    """Validate that ``quote`` is a verbatim substring of ``source_text``.

    Returns the exact ``(span_start, span_end)`` character offsets.
    Raises :class:`ProvenanceError` if the quote is blank, missing from
    ``source_text``, or inconsistent with explicit span bounds.
    """
    if not isinstance(quote, str) or not quote.strip():
        raise ProvenanceError("Evidence quote must be a non-empty string.")
    if not isinstance(source_text, str) or not source_text:
        raise ProvenanceError("Source text must be non-empty when validating evidence.")

    if span_start is not None or span_end is not None:
        if span_start is None or span_end is None:
            raise ProvenanceError("Both span_start and span_end must be provided together.")
        if span_start < 0 or span_end <= span_start or span_end > len(source_text):
            raise ProvenanceError(
                f"Invalid span [{span_start}:{span_end}] for source text of length {len(source_text)}."
            )
        actual = source_text[span_start:span_end]
        if actual != quote:
            raise ProvenanceError(
                f"Span [{span_start}:{span_end}] contains {actual!r}, expected verbatim {quote!r}."
            )
        return span_start, span_end

    idx = source_text.find(quote)
    if idx < 0:
        raise ProvenanceError(
            "Evidence quote is not an exact verbatim substring of the source text."
        )
    return idx, idx + len(quote)


@dataclass(frozen=True)
class Person:
    """Human engineer owning components, tasks, or decisions."""

    name: str
    email: str = ""
    role: str = "engineer"

    def __post_init__(self) -> None:
        _require_non_empty(self.name, "Person.name")

    def to_props(self) -> dict[str, Any]:
        return {"name": self.name, "email": self.email, "role": self.role}


@dataclass(frozen=True)
class Agent:
    """AI coding agent that reads context or proposes decisions."""

    id: str
    name: str
    model: str = ""

    def __post_init__(self) -> None:
        _require_non_empty(self.id, "Agent.id")
        _require_non_empty(self.name, "Agent.name")

    def to_props(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "model": self.model}


@dataclass(frozen=True)
class Component:
    """Logical subsystem of the repository (e.g. ``auth-sessions``)."""

    name: str
    description: str = ""

    def __post_init__(self) -> None:
        _require_non_empty(self.name, "Component.name")

    def to_props(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description}


@dataclass(frozen=True)
class FileNode:
    """Repository file belonging to a Component."""

    path: str
    language: str = ""

    def __post_init__(self) -> None:
        _require_non_empty(self.path, "FileNode.path")

    def to_props(self) -> dict[str, Any]:
        return {"path": self.path, "language": self.language}


@dataclass(frozen=True)
class CommitNode:
    """Git commit touching files and optionally implementing decisions."""

    sha: str
    message: str
    author: str
    authored_at: str

    def __post_init__(self) -> None:
        _require_non_empty(self.sha, "CommitNode.sha")
        _require_non_empty(self.message, "CommitNode.message")
        _require_non_empty(self.author, "CommitNode.author")
        _require_non_empty(self.authored_at, "CommitNode.authored_at")

    def to_props(self) -> dict[str, Any]:
        return {
            "sha": self.sha,
            "message": self.message,
            "author": self.author,
            "authored_at": self.authored_at,
        }


@dataclass(frozen=True)
class Decision:
    """Architectural or engineering decision with temporal validity."""

    id: str
    title: str
    rationale: str
    status: DecisionStatus | str
    decided_at: str
    valid_from: str
    valid_until: str | None = None
    forbid_patterns: tuple[str, ...] = field(default_factory=tuple)
    alternative_to: str | None = None

    def __post_init__(self) -> None:
        _require_non_empty(self.id, "Decision.id")
        _require_non_empty(self.title, "Decision.title")
        _require_non_empty(self.rationale, "Decision.rationale")
        _require_non_empty(self.decided_at, "Decision.decided_at")
        _require_non_empty(self.valid_from, "Decision.valid_from")

        status = DecisionStatus(self.status)
        object.__setattr__(self, "status", status)

        patterns = tuple(self.forbid_patterns)
        for pattern in patterns:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(
                    f"Invalid regex in Decision.forbid_patterns ({pattern!r}): {exc}"
                ) from exc
        object.__setattr__(self, "forbid_patterns", patterns)

    def to_props(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "rationale": self.rationale,
            "status": str(self.status),
            "decided_at": self.decided_at,
            "valid_from": self.valid_from,
            "valid_until": self.valid_until,
            "forbid_patterns": list(self.forbid_patterns),
            "alternative_to": self.alternative_to,
        }


@dataclass(frozen=True)
class Evidence:
    """Verbatim quote backed by character offsets into a Source."""

    id: str
    quote: str
    span_start: int
    span_end: int

    def __post_init__(self) -> None:
        _require_non_empty(self.id, "Evidence.id")
        _require_non_empty(self.quote, "Evidence.quote")
        if self.span_start < 0 or self.span_end <= self.span_start:
            raise ProvenanceError(
                f"Evidence {self.id!r} has invalid span [{self.span_start}:{self.span_end}]."
            )
        if (self.span_end - self.span_start) != len(self.quote):
            raise ProvenanceError(
                f"Evidence {self.id!r} span length ({self.span_end - self.span_start}) "
                f"does not match quote length ({len(self.quote)})."
            )

    def to_props(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "quote": self.quote,
            "span_start": self.span_start,
            "span_end": self.span_end,
        }


@dataclass(frozen=True)
class Source:
    """Primary artifact (ADR, PR comment, issue, or commit) containing evidence."""

    id: str
    type: SourceType | str
    ref: str
    text: str

    def __post_init__(self) -> None:
        _require_non_empty(self.id, "Source.id")
        _require_non_empty(self.ref, "Source.ref")
        _require_non_empty(self.text, "Source.text")
        object.__setattr__(self, "type", SourceType(self.type))

    def to_props(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": str(self.type),
            "ref": self.ref,
            "text": self.text,
        }


@dataclass(frozen=True)
class Task:
    """Tracked engineering task depending on Decisions or blocking other Tasks."""

    id: str
    title: str
    status: TaskStatus | str = TaskStatus.OPEN
    description: str = ""

    def __post_init__(self) -> None:
        _require_non_empty(self.id, "Task.id")
        _require_non_empty(self.title, "Task.title")
        object.__setattr__(self, "status", TaskStatus(self.status))

    def to_props(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "status": str(self.status),
            "description": self.description,
        }


CONSTRAINT_STATEMENTS: tuple[str, ...] = (
    "CREATE CONSTRAINT person_name IF NOT EXISTS FOR (p:Person) REQUIRE p.name IS UNIQUE",
    "CREATE CONSTRAINT agent_id IF NOT EXISTS FOR (a:Agent) REQUIRE a.id IS UNIQUE",
    "CREATE CONSTRAINT component_name IF NOT EXISTS FOR (c:Component) REQUIRE c.name IS UNIQUE",
    "CREATE CONSTRAINT file_path IF NOT EXISTS FOR (f:File) REQUIRE f.path IS UNIQUE",
    "CREATE CONSTRAINT commit_sha IF NOT EXISTS FOR (cm:Commit) REQUIRE cm.sha IS UNIQUE",
    "CREATE CONSTRAINT decision_id IF NOT EXISTS FOR (d:Decision) REQUIRE d.id IS UNIQUE",
    "CREATE CONSTRAINT evidence_id IF NOT EXISTS FOR (e:Evidence) REQUIRE e.id IS UNIQUE",
    "CREATE CONSTRAINT source_id IF NOT EXISTS FOR (s:Source) REQUIRE s.id IS UNIQUE",
    "CREATE CONSTRAINT task_id IF NOT EXISTS FOR (t:Task) REQUIRE t.id IS UNIQUE",
)

INDEX_STATEMENTS: tuple[str, ...] = (
    "CREATE INDEX decision_status IF NOT EXISTS FOR (d:Decision) ON (d.status)",
    "CREATE INDEX source_type IF NOT EXISTS FOR (s:Source) ON (s.type)",
    "CREATE INDEX task_status IF NOT EXISTS FOR (t:Task) ON (t.status)",
    "CREATE FULLTEXT INDEX decision_ft IF NOT EXISTS FOR (d:Decision) ON EACH [d.title, d.rationale]",
)

SCHEMA_STATEMENTS: tuple[str, ...] = CONSTRAINT_STATEMENTS + INDEX_STATEMENTS

EXPECTED_CONSTRAINTS: frozenset[str] = frozenset(
    {
        "person_name",
        "agent_id",
        "component_name",
        "file_path",
        "commit_sha",
        "decision_id",
        "evidence_id",
        "source_id",
        "task_id",
    }
)

EXPECTED_INDEXES: frozenset[str] = frozenset(
    EXPECTED_CONSTRAINTS | {"decision_status", "source_type", "task_status", "decision_ft"}
)


def apply_schema(client: RelateClient) -> None:
    """Idempotently create all uniqueness constraints and indexes in Relate."""
    client.execute_script(SCHEMA_STATEMENTS)


def verify_schema(client: RelateClient) -> dict[str, Any]:
    """Verify all expected constraints and indexes exist and are ONLINE."""
    constraint_rows = client.execute("SHOW CONSTRAINTS").rows
    index_rows = client.execute("SHOW INDEXES").rows

    present_constraints = {str(row["name"]) for row in constraint_rows if row.get("name")}
    present_indexes = {
        str(row["name"]): str(row.get("state", "UNKNOWN"))
        for row in index_rows
        if row.get("name")
    }

    missing_constraints = sorted(EXPECTED_CONSTRAINTS - present_constraints)
    missing_indexes = sorted(EXPECTED_INDEXES - set(present_indexes))
    offline_indexes = sorted(
        name
        for name in EXPECTED_INDEXES
        if name in present_indexes and present_indexes[name].upper() != "ONLINE"
    )

    return {
        "ok": not (missing_constraints or missing_indexes or offline_indexes),
        "constraints": sorted(present_constraints),
        "indexes": present_indexes,
        "missing_constraints": missing_constraints,
        "missing_indexes": missing_indexes,
        "offline_indexes": offline_indexes,
    }
