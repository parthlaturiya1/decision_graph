"""Gated write-back operations for DecisionGraph (propose, accept, reject).

Enforces:
- Verbatim Evidence quote validation before any write.
- Proposed decisions never enter as ``active`` directly.
- Provenance tracking via ``(Person|Agent)-[:PROPOSED]->(Decision)``.
- Single-statement atomic ``accept`` (closes old Decision, activates new one,
  adds ``SUPERSEDES``) with conflict retry via ``RelateClient``.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal

from decisiongraph.queries import DecisionNotFoundError
from decisiongraph.relate_client import RelateClient
from decisiongraph.schema import (
    Decision,
    DecisionStatus,
    Evidence,
    Source,
    SourceType,
    validate_evidence_quote,
)


class WritebackStateError(ValueError):
    """Raised when a Decision cannot transition cleanly (e.g. already active/superseded)."""


def _utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def propose_decision(
    client: RelateClient,
    *,
    decision_id: str,
    title: str,
    rationale: str,
    components: Sequence[str],
    quote: str,
    source_id: str,
    source_type: SourceType | str,
    source_ref: str,
    source_text: str,
    proposer: str,
    proposer_type: Literal["person", "agent"] = "person",
    proposer_name: str | None = None,
    proposer_model: str = "",
    forbid_patterns: Sequence[str] = (),
    supersedes: str | None = None,
    alternative_to: str | None = None,
    decided_at: str | None = None,
) -> dict[str, Any]:
    """Validate provenance and create a new ``proposed`` Decision atomically."""
    comp_list = sorted({c.strip() for c in components if c and c.strip()})
    if not comp_list:
        raise ValueError("At least one target Component is required when proposing a Decision.")
    if proposer_type not in {"person", "agent"}:
        raise ValueError(f"proposer_type must be 'person' or 'agent', got {proposer_type!r}.")
    if not proposer or not proposer.strip():
        raise ValueError("proposer must be a non-empty name or agent ID.")

    # Strict provenance check BEFORE touching Relate
    span_start, span_end = validate_evidence_quote(quote, source_text)
    ts = decided_at or _utc_now_iso()

    decision = Decision(
        id=decision_id,
        title=title,
        rationale=rationale,
        status=DecisionStatus.PROPOSED,
        decided_at=ts,
        valid_from=ts,
        valid_until=None,
        forbid_patterns=tuple(forbid_patterns),
        alternative_to=alternative_to,
    )
    source = Source(id=source_id, type=SourceType(source_type), ref=source_ref, text=source_text)
    evidence = Evidence(
        id=f"EV-{decision.id}",
        quote=quote,
        span_start=span_start,
        span_end=span_end,
    )

    def _tx(tx: Any) -> dict[str, Any]:
        # Verify preconditions cleanly inside transaction
        existing = tx.execute(
            "MATCH (d:Decision {id: $id}) RETURN d.id AS id, d.status AS status",
            {"id": decision.id},
        ).rows
        if existing:
            raise WritebackStateError(
                f"Decision '{decision.id}' already exists (status={existing[0]['status']})."
            )

        found_comps = {
            str(r["name"])
            for r in tx.execute(
                "MATCH (c:Component) WHERE c.name IN $comps RETURN c.name AS name",
                {"comps": comp_list},
            ).rows
        }
        missing_comps = sorted(set(comp_list) - found_comps)
        if missing_comps:
            raise ValueError(f"Unknown component(s): {', '.join(missing_comps)}")

        if supersedes:
            old_rows = tx.execute(
                "MATCH (old:Decision {id: $old_id}) RETURN old.id AS id, old.status AS status",
                {"old_id": supersedes},
            ).rows
            if not old_rows:
                raise DecisionNotFoundError(
                    f"Target Decision to supersede '{supersedes}' does not exist."
                )

        props = decision.to_props()
        props["supersedes_target"] = supersedes
        params = {
            "d": props,
            "e": evidence.to_props(),
            "s": source.to_props(),
            "comps": comp_list,
            "proposer_id": proposer.strip(),
            "proposer_name": (proposer_name or proposer).strip(),
            "proposer_model": proposer_model,
        }

        if proposer_type == "person":
            proposer_clause = "MERGE (pr:Person {name: $proposer_id}) "
        else:
            proposer_clause = (
                "MERGE (pr:Agent {id: $proposer_id}) "
                "SET pr.name = COALESCE(pr.name, $proposer_name), "
                "    pr.model = CASE WHEN $proposer_model <> '' THEN $proposer_model ELSE COALESCE(pr.model, '') END "
            )

        cypher = (
            proposer_clause
            + "MERGE (s:Source {id: $s.id}) "
            "ON CREATE SET s.type = $s.type, s.ref = $s.ref, s.text = $s.text "
            "CREATE (d:Decision {"
            "  id: $d.id, title: $d.title, rationale: $d.rationale, status: $d.status, "
            "  decided_at: $d.decided_at, valid_from: $d.valid_from, valid_until: $d.valid_until, "
            "  forbid_patterns: $d.forbid_patterns, alternative_to: $d.alternative_to, "
            "  supersedes_target: $d.supersedes_target"
            "}) "
            "CREATE (e:Evidence {id: $e.id, quote: $e.quote, span_start: $e.span_start, span_end: $e.span_end}) "
            "CREATE (pr)-[:PROPOSED]->(d) "
            "CREATE (d)-[:SUPPORTED_BY]->(e) "
            "CREATE (e)-[:FROM]->(s) "
            "WITH d "
            "UNWIND $comps AS cname "
            "MATCH (c:Component {name: cname}) "
            "CREATE (d)-[:CONSTRAINS]->(c) "
            "RETURN d.id AS id, d.status AS status, collect(c.name) AS components"
        )
        res = tx.execute(cypher, params).rows
        if not res:
            raise WritebackStateError(f"Failed to create proposed Decision '{decision.id}'.")
        return {
            "decision_id": decision.id,
            "status": str(decision.status),
            "title": decision.title,
            "components": comp_list,
            "proposer": proposer.strip(),
            "proposer_type": proposer_type,
            "evidence_id": evidence.id,
            "quote": evidence.quote,
            "span": [evidence.span_start, evidence.span_end],
            "source_id": source.id,
            "supersedes_target": supersedes,
        }

    return client.run_in_tx(_tx)


def accept_decision(
    client: RelateClient,
    decision_id: str,
    *,
    supersedes: str | None = None,
    accepted_at: str | None = None,
) -> dict[str, Any]:
    """Activate a ``proposed`` Decision (and optionally supersede an old Decision) in ONE transaction."""
    ts = accepted_at or _utc_now_iso()

    def _tx(tx: Any) -> dict[str, Any]:
        meta_rows = tx.execute(
            "MATCH (d:Decision {id: $id}) "
            "RETURN d.id AS id, d.status AS status, d.supersedes_target AS target",
            {"id": decision_id},
        ).rows
        if not meta_rows:
            raise DecisionNotFoundError(f"Decision '{decision_id}' not found.")

        cur_status = str(meta_rows[0]["status"])
        if cur_status != "proposed":
            raise WritebackStateError(
                f"Decision '{decision_id}' cannot be accepted from status '{cur_status}'."
            )

        target_old = supersedes or meta_rows[0].get("target")
        if target_old:
            if target_old == decision_id:
                raise WritebackStateError("A Decision cannot supersede itself.")
            rows = tx.execute(
                "MATCH (d:Decision {id: $id, status: 'proposed'}) "
                "MATCH (old:Decision {id: $old_id, status: 'active'}) "
                "SET old.status = 'superseded', "
                "    old.valid_until = $ts, "
                "    d.status = 'active', "
                "    d.valid_from = $ts "
                "MERGE (d)-[:SUPERSEDES]->(old) "
                "RETURN d.id AS id, d.status AS status, d.valid_from AS valid_from, "
                "       old.id AS old_id, old.status AS old_status, old.valid_until AS old_valid_until",
                {"id": decision_id, "old_id": target_old, "ts": ts},
            ).rows
            if not rows:
                old_check = tx.execute(
                    "MATCH (old:Decision {id: $old_id}) RETURN old.status AS status",
                    {"old_id": target_old},
                ).rows
                if not old_check:
                    raise DecisionNotFoundError(f"Target Decision '{target_old}' not found.")
                raise WritebackStateError(
                    f"Cannot supersede '{target_old}' (current status={old_check[0]['status']}) "
                    f"while accepting '{decision_id}'."
                )
            row = rows[0]
            return {
                "decision_id": str(row["id"]),
                "status": str(row["status"]),
                "valid_from": str(row["valid_from"]),
                "superseded_id": str(row["old_id"]),
                "superseded_status": str(row["old_status"]),
                "superseded_valid_until": str(row["old_valid_until"]),
            }

        rows = tx.execute(
            "MATCH (d:Decision {id: $id, status: 'proposed'}) "
            "SET d.status = 'active', d.valid_from = $ts "
            "RETURN d.id AS id, d.status AS status, d.valid_from AS valid_from",
            {"id": decision_id, "ts": ts},
        ).rows
        if not rows:
            raise WritebackStateError(
                f"Decision '{decision_id}' could not be accepted (concurrent state change)."
            )
        row = rows[0]
        return {
            "decision_id": str(row["id"]),
            "status": str(row["status"]),
            "valid_from": str(row["valid_from"]),
            "superseded_id": None,
        }

    return client.run_in_tx(_tx)


def reject_decision(
    client: RelateClient,
    decision_id: str,
    *,
    reason: str = "",
    rejected_at: str | None = None,
) -> dict[str, Any]:
    """Reject a ``proposed`` Decision without deleting history."""
    ts = rejected_at or _utc_now_iso()

    def _tx(tx: Any) -> dict[str, Any]:
        meta_rows = tx.execute(
            "MATCH (d:Decision {id: $id}) RETURN d.id AS id, d.status AS status",
            {"id": decision_id},
        ).rows
        if not meta_rows:
            raise DecisionNotFoundError(f"Decision '{decision_id}' not found.")
        if str(meta_rows[0]["status"]) != "proposed":
            raise WritebackStateError(
                f"Decision '{decision_id}' cannot be rejected from status '{meta_rows[0]['status']}'."
            )

        row = tx.execute(
            "MATCH (d:Decision {id: $id, status: 'proposed'}) "
            "SET d.status = 'rejected', d.valid_until = $ts, d.rejected_reason = $reason "
            "RETURN d.id AS id, d.status AS status, d.valid_until AS valid_until, d.rejected_reason AS reason",
            {"id": decision_id, "ts": ts, "reason": reason},
        ).single()
        return {
            "decision_id": str(row["id"]),
            "status": str(row["status"]),
            "valid_until": str(row["valid_until"]),
            "reason": str(row["reason"] or ""),
        }

    return client.run_in_tx(_tx)
