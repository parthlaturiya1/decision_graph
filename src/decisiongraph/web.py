"""Small loopback-only HTTP adapter for the 3D Relate graph viewer."""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from decisiongraph import decisions as decision_logic
from decisiongraph.relate_client import RelateClient, RelateError

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "ui" / "static"
DEFAULT_STORE = ROOT / "data" / "decisiongraph-demo.rl"


def _visual_id(label: str, entity_id: str) -> str:
    return f"{label}:{entity_id}"


def _title(label: str, props: dict) -> str:
    return str(props.get("title") or props.get("name") or props.get("path")
               or props.get("message") or props.get("quote") or props.get("id") or label)


class Api:
    def __init__(self, store: Path):
        self.client = RelateClient(store)

    def graph(self, valid: str, effective: str) -> dict:
        node_rows = self.client.run_query(
            "MATCH (n) RETURN labels(n) AS labels, properties(n) AS properties",
            read_only=True,
        ).rows
        nodes = []
        for row in node_rows:
            labels = row.get("labels") or []
            props = row.get("properties") or {}
            if not labels or not props.get("id"):
                continue
            label = labels[0]
            valid_from = str(props.get("valid_from") or "")
            valid_until = str(props.get("valid_until") or "")
            effective_from = str(props.get("effective_from") or props.get("decided_at") or "")
            effective_until = str(props.get("effective_until") or "")
            if valid and ((valid_from and valid_from > valid) or (valid_until and valid_until <= valid)):
                continue
            if effective and ((effective_from and effective_from > effective)
                              or (effective_until and effective_until <= effective)):
                continue
            nodes.append({
                **props, "entity_id": props["id"], "id": _visual_id(label, str(props["id"])),
                "labels": labels, "title": _title(label, props),
            })
        edge_rows = self.client.run_query(
            "MATCH (a)-[r]->(b) RETURN labels(a) AS source_labels, a.id AS source_id, "
            "labels(b) AS target_labels, b.id AS target_id, type(r) AS type",
            read_only=True,
        ).rows
        edges = []
        for row in edge_rows:
            if not row.get("source_labels") or not row.get("target_labels"):
                continue
            edges.append({
                "source": _visual_id(row["source_labels"][0], str(row["source_id"])),
                "target": _visual_id(row["target_labels"][0], str(row["target_id"])),
                "type": row["type"],
            })
        return {"nodes": nodes, "edges": edges, "valid_as_of": valid, "effective_as_of": effective}

    def gaps(self) -> list[dict]:
        return self.client.run_query(
            "MATCH (d:Decision) WHERE d.status = 'active' "
            "AND NOT (d)-[:SUPPORTED_BY]->(:Evidence) "
            "RETURN d.id AS id, d.title AS title ORDER BY d.id",
            read_only=True,
        ).rows

    def contradictions(self) -> list[dict]:
        return self.client.run_query(
            "MATCH (a:Decision)-[:CONFLICTS_WITH]->(b:Decision) "
            "WHERE a.id < b.id AND a.status = 'active' AND b.status = 'active' "
            "RETURN a.id AS left_id, b.id AS right_id, a.title AS left_title, "
            "b.title AS right_title ORDER BY a.id",
            read_only=True,
        ).rows

    def components(self) -> list[dict]:
        return self.client.run_query(decision_logic.COMPONENTS, read_only=True).rows

    def guard(self, component: str, plan: str) -> dict:
        if not component:
            raise ValueError("component is required")
        return decision_logic.guard_report(self.client, component, plan)

    def health(self) -> dict:
        decisions = self.client.run_query(
            "MATCH (d:Decision) RETURN count(d) AS count", read_only=True,
        ).rows[0]["count"]
        gaps = self.gaps()
        conflicts = self.contradictions()
        score = max(0, 100 - 8 * len(gaps) - 12 * len(conflicts))
        return {
            "health_score": score,
            "status": "Review needed" if gaps or conflicts else "Healthy",
            "decision_count": decisions,
        }

    def blast(self, decision_id: str) -> dict:
        decision_rows = self.client.run_query(
            "MATCH (d:Decision {id: $id}) RETURN properties(d) AS properties",
            params={"id": decision_id}, read_only=True,
        ).rows
        if not decision_rows:
            raise KeyError(decision_id)
        props = decision_rows[0]["properties"]
        decision = {**props, "id": decision_id, "title": _title("Decision", props)}
        related = self.client.run_query(
            "MATCH (d:Decision {id: $id})-[r]-(n) "
            "RETURN labels(n) AS labels, properties(n) AS properties, type(r) AS type",
            params={"id": decision_id}, read_only=True,
        ).rows
        graph_nodes = [{
            **props, "entity_id": decision_id, "id": _visual_id("Decision", decision_id),
            "labels": ["Decision"], "title": decision["title"],
        }]
        paths = []
        for row in related:
            labels, properties = row.get("labels") or [], row.get("properties") or {}
            if not labels or not properties.get("id"):
                continue
            label = labels[0]
            node_id = _visual_id(label, str(properties["id"]))
            graph_nodes.append({
                **properties, "entity_id": properties["id"], "id": node_id,
                "labels": labels, "title": _title(label, properties),
            })
            paths.append([_visual_id("Decision", decision_id), node_id])
        receipt_rows = self.client.run_query(
            "MATCH (d:Decision {id: $id})-[:SUPPORTED_BY]->(e:Evidence)-[:FROM]->(s:Source) "
            "RETURN e.quote AS quote, e.span_start AS span_start, e.span_end AS span_end, "
            "s.id AS source_id, s.ref AS source_ref",
            params={"id": decision_id}, read_only=True,
        ).rows
        owners = self.client.run_query(
            "MATCH (d:Decision {id: $id})-[:CONSTRAINS]->(c:Component)<-[:OWNS]-(p:Person) "
            "RETURN collect(DISTINCT p.name) AS owners",
            params={"id": decision_id}, read_only=True,
        ).rows
        receipt = {
            "rationale": props.get("rationale"),
            "owners": (owners[0].get("owners") or []) if owners else [],
            "evidence": receipt_rows,
        }
        trail = decision_logic.decision_trail(self.client, decision_id)
        return {"decision": decision, "receipt": receipt, "trail": trail,
                "nodes": graph_nodes, "paths": paths}


def make_handler(api: Api):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, value: object, status: int = 200) -> None:
            body = json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")
            self._send(status, body, "application/json; charset=utf-8")

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            try:
                if parsed.path == "/api/graph":
                    query = parse_qs(parsed.query)
                    valid = query.get("valid_as_of", [""])[0]
                    effective = query.get("effective_as_of", [valid])[0]
                    self._json(api.graph(valid, effective))
                elif parsed.path == "/api/health":
                    self._json(api.health())
                elif parsed.path == "/api/components":
                    self._json(api.components())
                elif parsed.path == "/api/guard":
                    query = parse_qs(parsed.query)
                    component = query.get("component", [""])[0]
                    plan = query.get("plan", [""])[0]
                    self._json(api.guard(component, plan))
                elif parsed.path == "/api/evidence-gaps":
                    self._json(api.gaps())
                elif parsed.path == "/api/contradictions":
                    self._json(api.contradictions())
                elif parsed.path.startswith("/api/blast-radius/"):
                    decision_id = unquote(parsed.path.rsplit("/", 1)[-1])
                    self._json(api.blast(decision_id))
                else:
                    relative = "index.html" if parsed.path in ("", "/") else parsed.path.lstrip("/")
                    if relative.startswith("static/"):
                        relative = relative[len("static/"):]
                    target = (STATIC / relative).resolve()
                    if STATIC.resolve() not in target.parents and target != STATIC.resolve():
                        self._json({"error": "not found"}, 404)
                        return
                    if not target.is_file():
                        self._json({"error": "not found"}, 404)
                        return
                    mime = "text/html; charset=utf-8" if target.suffix == ".html" else (
                        "text/javascript; charset=utf-8" if target.suffix == ".js" else "text/plain"
                    )
                    self._send(200, target.read_bytes(), mime)
            except KeyError as exc:
                self._json({"error": f"unknown decision {exc.args[0]}"}, 404)
            except (RelateError, OSError, ValueError) as exc:
                self._json({"error": str(exc)}, 500)
            except Exception as exc:  # keep the demo server alive
                self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

        def log_message(self, fmt: str, *args: object) -> None:
            print(f"[{self.log_date_time_string()}] {fmt % args}")

    return Handler


def main() -> None:
    store = Path(os.environ.get("DECISIONGRAPH_DB", str(DEFAULT_STORE)))
    host = os.environ.get("DECISIONGRAPH_HOST", "127.0.0.1")
    port = int(os.environ.get("DECISIONGRAPH_PORT", "8765"))
    server = ThreadingHTTPServer((host, port), make_handler(Api(store)))
    print(f"DecisionGraph UI: http://{host}:{port}  ·  store: {store}")
    print("Local demo server only; press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping DecisionGraph.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
