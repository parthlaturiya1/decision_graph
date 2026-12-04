"""Offline HTTP server for ``dg ui`` backed directly by Relate."""

from __future__ import annotations

import json
import shutil
import tempfile
import time
import urllib.parse
import webbrowser
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from decisiongraph.guard import guard
from decisiongraph.health import health
from decisiongraph.queries import DecisionNotFoundError, blast, brief, history, search_decisions
from decisiongraph.relate_client import RelateClient, RelateClientError
from decisiongraph.schema import ProvenanceError, SourceType, validate_evidence_quote
from decisiongraph.writeback import (
    WritebackStateError,
    accept_decision,
    propose_decision,
    reject_decision,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


def load_graph_payload(db_path: Path) -> dict[str, Any]:
    """Read live nodes, edges, receipts, store metadata, and health summary from ``db_path``."""
    t0 = time.perf_counter()
    with RelateClient(db_path, read_only=True) as client:
        people = client.execute(
            "MATCH (p:Person) "
            "OPTIONAL MATCH (p)-[:OWNS]->(c:Component) "
            "RETURN p.name AS id, p.name AS label, p.role AS role, collect(DISTINCT c.name) AS owns "
            "ORDER BY p.name"
        ).rows
        agents = client.execute(
            "MATCH (a:Agent) RETURN a.id AS id, a.name AS label, a.model AS model ORDER BY a.id"
        ).rows
        decisions = client.execute(
            "MATCH (d:Decision) "
            "OPTIONAL MATCH (d)-[:SUPPORTED_BY]->(e:Evidence)-[:FROM]->(s:Source) "
            "OPTIONAL MATCH (d)-[:CONSTRAINS]->(c:Component) "
            "OPTIONAL MATCH (pr)-[:PROPOSED]->(d) "
            "RETURN d.id AS id, d.title AS label, d.rationale AS rationale, d.status AS status, "
            "d.decided_at AS decided_at, d.forbid_patterns AS forbid_patterns, "
            "d.alternative_to AS alternative_to, "
            "collect(DISTINCT c.name) AS components, "
            "collect(DISTINCT COALESCE(pr.name, pr.id)) AS proposers, "
            "collect(DISTINCT CASE WHEN e IS NULL THEN NULL ELSE {id: e.id, quote: e.quote, span_start: e.span_start, span_end: e.span_end, source_id: s.id, source_ref: s.ref, source_text: s.text} END) AS receipts "
            "ORDER BY d.id"
        ).rows
        components = client.execute(
            "MATCH (c:Component) "
            "OPTIONAL MATCH (p:Person)-[:OWNS]->(c) "
            "RETURN c.name AS id, c.name AS label, c.description AS description, "
            "collect(DISTINCT p.name) AS owners ORDER BY c.name"
        ).rows
        files = client.execute(
            "MATCH (f:File)-[:PART_OF]->(c:Component) "
            "RETURN f.path AS id, f.path AS full, c.name AS component ORDER BY f.path"
        ).rows
        tasks = client.execute(
            "MATCH (t:Task) "
            "OPTIONAL MATCH (t)-[:ASSIGNED_TO]->(p:Person) "
            "RETURN t.id AS id, t.title AS label, t.status AS status, p.name AS assignee ORDER BY t.id"
        ).rows
        evidence_nodes = client.execute(
            "MATCH (e:Evidence)-[:FROM]->(s:Source) "
            "RETURN e.id AS id, s.id AS source_id, s.ref AS ref, e.quote AS quote, "
            "e.span_start AS span_start, e.span_end AS span_end ORDER BY e.id"
        ).rows
        edges = client.execute(
            "MATCH (a)-[r]->(b) "
            "WHERE type(r) IN ['OWNS','PROPOSED','CONSTRAINS','SUPERSEDES','CONFLICTS_WITH','DEPENDS_ON','BLOCKS','ASSIGNED_TO','SUPPORTED_BY','PART_OF'] "
            "RETURN COALESCE(a.id, a.name, a.path) AS src, type(r) AS rel, COALESCE(b.id, b.name, b.path) AS dst "
            "ORDER BY src, rel, dst"
        ).rows
        health_report = health(client)
        history_rows = history(client)
        store_info = client.info()
        backend = client.backend
    query_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return {
        "db_path": str(db_path),
        "live": True,
        "query_ms": query_ms,
        "store": {
            "backend": backend,
            "layout": store_info.layout,
            "node_count": store_info.node_count,
            "rel_count": store_info.rel_count,
            "total_bytes": store_info.total_bytes,
            "checkpoint_lsn": store_info.checkpoint_lsn,
            "constraints_count": len(store_info.constraints),
            "indexes_count": len(store_info.indexes),
        },
        "people": people,
        "agents": agents,
        "decisions": decisions,
        "components": components,
        "files": files,
        "tasks": tasks,
        "evidence": evidence_nodes,
        "edges": edges,
        "history": history_rows,
        "health": health_report,
    }


class DecisionGraphHandler(BaseHTTPRequestHandler):
    """HTTP request handler serving static assets and read-only Relate JSON APIs."""

    def __init__(self, *args: Any, db_path: Path, **kwargs: Any) -> None:
        self.db_path = db_path
        super().__init__(*args, **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, path: Path) -> None:
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "UI asset not found")
            return
        body = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if route in {"/", "/index.html"}:
            self._send_html(STATIC_DIR / "index.html")
            return

        try:
            if route == "/api/graph":
                self._send_json(HTTPStatus.OK, load_graph_payload(self.db_path))
                return
            if route == "/api/health":
                with RelateClient(self.db_path, read_only=True) as client:
                    self._send_json(HTTPStatus.OK, health(client))
                return
            if route == "/api/blast":
                decision_id = (qs.get("id") or [""])[0].strip()
                if not decision_id:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing 'id' query parameter."})
                    return
                with RelateClient(self.db_path, read_only=True) as client:
                    self._send_json(HTTPStatus.OK, blast(client, decision_id))
                return
            if route == "/api/brief":
                paths = [p for p in qs.get("path", []) if p.strip()]
                with RelateClient(self.db_path, read_only=True) as client:
                    self._send_json(HTTPStatus.OK, brief(client, paths))
                return
            if route == "/api/search":
                q = (qs.get("q") or [""])[0]
                with RelateClient(self.db_path, read_only=True) as client:
                    self._send_json(HTTPStatus.OK, {"query": q, "results": search_decisions(client, q)})
                return
            if route == "/api/history":
                with RelateClient(self.db_path, read_only=True) as client:
                    self._send_json(HTTPStatus.OK, {"history": history(client)})
                return
        except DecisionNotFoundError as exc:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
            return
        except (RelateClientError, ValueError, OSError) as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path not in {"/api/propose-check", "/api/guard", "/api/writeback-demo", "/api/persistence-check"}:
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(max(0, min(length, 65536)))
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"valid": False, "error": "Invalid JSON body."})
            return

        if parsed.path == "/api/guard":
            diff_text = str(data.get("diff", ""))
            files = [str(f) for f in (data.get("files") or []) if str(f).strip()]
            try:
                with RelateClient(self.db_path, read_only=True) as client:
                    res = guard(client, diff_text, files=files or None)
                self._send_json(HTTPStatus.OK, res)
            except (RelateClientError, ValueError, OSError) as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
            return

        if parsed.path == "/api/persistence-check":
            try:
                with tempfile.TemporaryDirectory(prefix="dg_ui_persist_") as tmpdir:
                    copy_db = Path(tmpdir) / "restart_check.rl"
                    shutil.copy2(self.db_path, copy_db)
                    with RelateClient(copy_db) as writer:
                        before = writer.info()
                        propose_decision(
                            writer,
                            decision_id="D-998",
                            title="Verify store persistence across restart",
                            rationale="Write to disk, close client, and reopen a fresh RelateClient.",
                            components=["api-gateway"],
                            quote="Verify store persistence across restart",
                            source_id="ADR-998",
                            source_type=SourceType.ADR,
                            source_ref="docs/adr/ADR-998-persistence.md",
                            source_text="Check: Verify store persistence across restart on .rl bundle.",
                            proposer="ui-verifier",
                            proposer_type="agent",
                        )
                    # Open a brand-new RelateClient in read-only mode to prove on-disk persistence
                    with RelateClient(copy_db, read_only=True) as reopened:
                        after = reopened.info()
                        persisted = reopened.execute(
                            "MATCH (d:Decision {id: 'D-998'})-[:SUPPORTED_BY]->(e:Evidence) "
                            "RETURN d.id AS id, d.status AS status, e.quote AS quote"
                        ).rows
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": bool(persisted),
                        "before_nodes": before.node_count,
                        "after_nodes": after.node_count,
                        "before_rels": before.rel_count,
                        "after_rels": after.rel_count,
                        "reopened_record": persisted[0] if persisted else None,
                    },
                )
            except (RelateClientError, ProvenanceError, WritebackStateError, ValueError, OSError) as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
            return

        if parsed.path == "/api/writeback-demo":
            action = str(data.get("action", "accept")).strip().lower()
            decision_id = str(data.get("decision_id", "D-022")).strip() or "D-022"
            title = str(data.get("title", "Adaptive token-bucket limits")).strip() or "Adaptive token-bucket limits"
            quote = str(data.get("quote", ""))
            source_text = str(data.get("source_text", ""))
            supersedes = str(data.get("supersedes", "D-009")).strip() or None
            reason = str(data.get("reason", "Rejected during human review.")).strip()
            try:
                with tempfile.TemporaryDirectory(prefix="dg_ui_wb_") as tmpdir:
                    copy_db = Path(tmpdir) / "writeback_sandbox.rl"
                    shutil.copy2(self.db_path, copy_db)
                    with RelateClient(copy_db) as writer:
                        prop = propose_decision(
                            writer,
                            decision_id=decision_id,
                            title=title,
                            rationale="Interactive UI write-back verification.",
                            components=["api-gateway"],
                            quote=quote,
                            source_id=f"ADR-{decision_id}",
                            source_type=SourceType.ADR,
                            source_ref=f"docs/adr/{decision_id}.md",
                            source_text=source_text,
                            proposer="ui-judge",
                            proposer_type="person",
                            supersedes=supersedes if action == "accept" else None,
                        )
                        if action == "accept":
                            outcome = accept_decision(writer, decision_id, supersedes=supersedes)
                        elif action == "reject":
                            outcome = reject_decision(writer, decision_id, reason=reason)
                        else:
                            outcome = {"decision_id": decision_id, "status": prop["status"]}
                    with RelateClient(copy_db, read_only=True) as reader:
                        hist = history(reader)
                        row = reader.execute(
                            "MATCH (d:Decision {id: $id}) RETURN d.id AS id, d.status AS status, d.valid_until AS valid_until",
                            {"id": decision_id},
                        ).first()
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "action": action,
                        "proposed": prop,
                        "outcome": outcome,
                        "persisted": row,
                        "history_count": len(hist),
                    },
                )
            except ProvenanceError as exc:
                self._send_json(HTTPStatus.OK, {"ok": False, "stage": "provenance", "error": str(exc)})
            except (RelateClientError, WritebackStateError, DecisionNotFoundError, ValueError, OSError) as exc:
                self._send_json(HTTPStatus.OK, {"ok": False, "stage": "writeback", "error": str(exc)})
            return

        quote = str(data.get("quote", ""))
        source_text = str(data.get("source_text", ""))
        try:
            start, end = validate_evidence_quote(quote, source_text)
            self._send_json(HTTPStatus.OK, {"valid": True, "span": [start, end]})
        except ProvenanceError as exc:
            self._send_json(HTTPStatus.OK, {"valid": False, "error": str(exc)})


def create_server(
    db_path: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> ThreadingHTTPServer:
    """Create a configured ``ThreadingHTTPServer`` bound to ``host:port``."""
    handler_cls = partial(DecisionGraphHandler, db_path=Path(db_path))
    return ThreadingHTTPServer((host, port), handler_cls)


def serve_ui(
    db_path: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = True,
) -> None:
    """Run the DecisionGraph UI server until interrupted."""
    server = create_server(db_path, host=host, port=port)
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}/"
    print(f"DecisionGraph 3D UI serving {db_path} at {url} (Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping DecisionGraph UI server.")
    finally:
        server.server_close()
