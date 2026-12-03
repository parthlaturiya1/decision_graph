"""Deterministic policy guard checking diffs and plans against the DecisionGraph.

Flags:
(a) matches against ``forbid_patterns`` of active Decisions constraining touched components,
(b) direct references to superseded Decisions (plus warnings for stale component tasks).

Every block includes receipts (decision, verbatim quote, source, owner) and any
linked sanctioned alternative (e.g. D-018 when D-014 blocks Redis in auth-sessions).
"""

from __future__ import annotations

import ast
import re
from collections.abc import Sequence
from typing import Any

from decisiongraph.queries import normalize_repo_path, resolve_file_components
from decisiongraph.relate_client import RelateClient

_DIFF_GIT_RE = re.compile(r"^diff --git\s+a/(.+?)\s+b/(.+?)\s*$")
_PLUS_FILE_RE = re.compile(r"^\+\+\+\s+(.+?)\s*$")
_DECISION_ID_RE = re.compile(r"\b(D-\d{3,})\b")
_PLAIN_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")
_DOCSTRING_RE = re.compile(r'("""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\')')
_BLOCK_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")


def _strip_comments_and_docstrings(text: str) -> str:
    """Remove comments and triple-quoted docblocks so comments do not trigger forbid blocks."""
    cleaned = _DOCSTRING_RE.sub("", text)
    cleaned = _BLOCK_COMMENT_RE.sub("", cleaned)
    code_lines: list[str] = []
    for line in cleaned.splitlines():
        stripped = line.lstrip()
        if stripped.startswith(("#", "//")):
            continue
        # Strip inline Python comments while preserving URLs like redis:// or http://
        if " #" in line:
            line = line.split(" #", 1)[0]
        if " //" in line and "://" not in line:
            line = line.split(" //", 1)[0]
        if line.strip():
            code_lines.append(line)
    return "\n".join(code_lines)


def _compile_forbid_pattern(pattern: str) -> re.Pattern[str]:
    """Use identifier boundaries for plain tokens; compile full regex when metachars exist."""
    if _PLAIN_TOKEN_RE.match(pattern):
        return re.compile(rf"(?<![A-Za-z0-9_]){re.escape(pattern)}(?![A-Za-z0-9_])", re.IGNORECASE)
    return re.compile(pattern, re.IGNORECASE)


def _extract_python_ast_surface(text: str) -> str | None:
    """Parse Python snippet via AST, returning non-docstring imports/names/attributes/constants."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None

    docstring_ids: set[int] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)
        ):
            docstring_ids.add(id(node.body[0].value))

    tokens: list[str] = []
    for node in ast.walk(tree):
        if id(node) in docstring_ids:
            continue
        if isinstance(node, ast.Import):
            tokens.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                tokens.append(node.module)
            tokens.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.Name):
            tokens.append(node.id)
        elif isinstance(node, ast.Attribute):
            tokens.append(node.attr)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            tokens.append(node.value)
    return "\n".join(tokens)


def parse_unified_diff(text: str) -> tuple[bool, dict[str, str]]:
    """Parse unified diff text into ``(is_diff, {normalized_path: added_lines_text})``.

    If ``text`` is not a unified diff, returns ``(False, {})``.
    """
    lines = text.splitlines()
    is_diff = any(
        ln.startswith(("diff --git ", "+++ ", "@@ "))
        for ln in lines
    )
    if not is_diff:
        return False, {}

    per_file: dict[str, list[str]] = {}
    current_file: str | None = None
    in_hunk = False

    for line in lines:
        m_git = _DIFF_GIT_RE.match(line)
        if m_git:
            current_file = normalize_repo_path(m_git.group(2))
            per_file.setdefault(current_file, [])
            in_hunk = False
            continue

        m_plus = _PLUS_FILE_RE.match(line)
        if m_plus:
            raw_target = m_plus.group(1).strip()
            if raw_target == "/dev/null":
                current_file = None
            else:
                current_file = normalize_repo_path(raw_target)
                per_file.setdefault(current_file, [])
            in_hunk = False
            continue

        if line.startswith("@@ "):
            in_hunk = True
            continue

        if line.startswith("--- "):
            continue

        if in_hunk and current_file is not None and line.startswith("+"):
            per_file[current_file].append(line[1:])

    return True, {path: "\n".join(added) for path, added in per_file.items()}


def guard(
    client: RelateClient,
    text: str,
    *,
    files: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Evaluate a unified diff or plan text against active & superseded graph decisions."""
    is_diff, diff_map = parse_unified_diff(text)
    explicit_files = [normalize_repo_path(f) for f in (files or []) if f and f.strip()]

    if is_diff:
        touched_files = sorted(set(diff_map.keys()) | set(explicit_files))
        text_for_file = {
            path: diff_map.get(path, text)
            for path in touched_files
        }
        full_scan_text = "\n".join(diff_map.values())
    else:
        touched_files = sorted(set(explicit_files))
        text_for_file = {path: text for path in touched_files}
        full_scan_text = text

    file_rows, unmapped_files = resolve_file_components(client, touched_files)

    file_to_component: dict[str, str] = {}
    component_owners: dict[str, list[str]] = {}
    for row in file_rows:
        path = str(row["path"])
        comp = str(row["component"])
        file_to_component[path] = comp
        component_owners[comp] = sorted(str(o) for o in (row.get("owners") or []) if o)

    touched_components = sorted(set(file_to_component.values()))

    violations: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    # (a) Check forbid_patterns of active decisions on touched components
    if touched_components:
        active_rows = client.execute(
            "UNWIND $components AS cname "
            "MATCH (d:Decision {status: 'active'})-[:CONSTRAINS]->(c:Component {name: cname}) "
            "OPTIONAL MATCH (proposer:Person)-[:PROPOSED]->(d) "
            "OPTIONAL MATCH (d)-[:SUPPORTED_BY]->(e:Evidence)-[:FROM]->(s:Source) "
            "OPTIONAL MATCH (alt:Decision {status: 'active', alternative_to: d.id}) "
            "RETURN d.id AS id, d.title AS title, d.rationale AS rationale, "
            "d.forbid_patterns AS forbid_patterns, c.name AS component, "
            "collect(DISTINCT proposer.name) AS proposers, "
            "collect(DISTINCT CASE WHEN e IS NULL THEN NULL ELSE {id: e.id, quote: e.quote, span_start: e.span_start, span_end: e.span_end, source_id: s.id, source_type: s.type, source_ref: s.ref} END) AS receipts, "
            "collect(DISTINCT CASE WHEN alt IS NULL THEN NULL ELSE {id: alt.id, title: alt.title, rationale: alt.rationale} END) AS alternatives "
            "ORDER BY d.id",
            {"components": touched_components},
        ).rows

        for row in active_rows:
            patterns = [str(p) for p in (row.get("forbid_patterns") or []) if p]
            if not patterns:
                continue
            comp = str(row["component"])
            comp_files = [f for f, c in file_to_component.items() if c == comp]
            receipts = sorted(
                [r for r in (row.get("receipts") or []) if r is not None],
                key=lambda x: str(x.get("id", "")),
            )
            alternatives = sorted(
                [a for a in (row.get("alternatives") or []) if a is not None],
                key=lambda x: str(x.get("id", "")),
            )
            owners = sorted(
                set(component_owners.get(comp, []))
                | {str(p) for p in (row.get("proposers") or []) if p}
            )

            for fpath in comp_files:
                raw_text = text_for_file.get(fpath, "")
                ast_surface = _extract_python_ast_surface(raw_text) if fpath.endswith(".py") else None
                candidate_text = ast_surface if ast_surface is not None else _strip_comments_and_docstrings(raw_text)
                for pat in patterns:
                    match = _compile_forbid_pattern(pat).search(candidate_text)
                    if match:
                        violations.append(
                            {
                                "kind": "forbid_pattern",
                                "decision_id": str(row["id"]),
                                "decision_title": str(row["title"]),
                                "rationale": str(row["rationale"]),
                                "component": comp,
                                "file": fpath,
                                "pattern": pat,
                                "matched_text": match.group(0),
                                "owners": owners,
                                "receipts": receipts,
                                "suggested_alternative": alternatives[0] if alternatives else None,
                                "alternatives": alternatives,
                            }
                        )

        # Surface stale task warnings on touched components
        stale_rows = client.execute(
            "UNWIND $components AS cname "
            "MATCH (t:Task)-[:DEPENDS_ON]->(old:Decision {status: 'superseded'})-[:CONSTRAINS]->(c:Component {name: cname}) "
            "OPTIONAL MATCH (newer:Decision)-[:SUPERSEDES]->(old) "
            "RETURN DISTINCT t.id AS task_id, t.title AS task_title, old.id AS decision_id, "
            "c.name AS component, newer.id AS replaced_by",
            {"components": touched_components},
        ).rows
        for sr in stale_rows:
            warnings.append(
                {
                    "kind": "stale_component_dependency",
                    "component": str(sr["component"]),
                    "task_id": str(sr["task_id"]),
                    "task_title": str(sr["task_title"]),
                    "superseded_decision_id": str(sr["decision_id"]),
                    "replaced_by": sr.get("replaced_by"),
                }
            )

    # (b) Check direct dependence on superseded decisions in diff/plan text
    referenced_ids = sorted(set(_DECISION_ID_RE.findall(full_scan_text)))
    if referenced_ids:
        sup_rows = client.execute(
            "UNWIND $ids AS did "
            "MATCH (old:Decision {id: did, status: 'superseded'}) "
            "OPTIONAL MATCH (old)-[:CONSTRAINS]->(c:Component)<-[:OWNS]-(owner:Person) "
            "OPTIONAL MATCH (old)-[:SUPPORTED_BY]->(e:Evidence)-[:FROM]->(s:Source) "
            "OPTIONAL MATCH (newer:Decision)-[:SUPERSEDES]->(old) "
            "RETURN old.id AS id, old.title AS title, old.rationale AS rationale, "
            "old.valid_until AS valid_until, "
            "collect(DISTINCT c.name) AS components, "
            "collect(DISTINCT owner.name) AS owners, "
            "collect(DISTINCT CASE WHEN e IS NULL THEN NULL ELSE {id: e.id, quote: e.quote, span_start: e.span_start, span_end: e.span_end, source_id: s.id, source_type: s.type, source_ref: s.ref} END) AS receipts, "
            "collect(DISTINCT CASE WHEN newer IS NULL THEN NULL ELSE {id: newer.id, title: newer.title, rationale: newer.rationale} END) AS replacements "
            "ORDER BY old.id",
            {"ids": referenced_ids},
        ).rows
        for row in sup_rows:
            replacements = sorted(
                [r for r in (row.get("replacements") or []) if r is not None],
                key=lambda x: str(x.get("id", "")),
            )
            receipts = sorted(
                [r for r in (row.get("receipts") or []) if r is not None],
                key=lambda x: str(x.get("id", "")),
            )
            violations.append(
                {
                    "kind": "superseded_decision",
                    "decision_id": str(row["id"]),
                    "decision_title": str(row["title"]),
                    "rationale": str(row["rationale"]),
                    "valid_until": row["valid_until"],
                    "components": sorted(str(c) for c in (row.get("components") or []) if c),
                    "owners": sorted(str(o) for o in (row.get("owners") or []) if o),
                    "receipts": receipts,
                    "suggested_alternative": replacements[0] if replacements else None,
                    "alternatives": replacements,
                }
            )

    allowed = len(violations) == 0
    return {
        "allowed": allowed,
        "verdict": "ALLOW" if allowed else "BLOCK",
        "is_diff": is_diff,
        "touched_files": touched_files,
        "unmapped_files": unmapped_files,
        "touched_components": touched_components,
        "violations": violations,
        "warnings": warnings,
    }
