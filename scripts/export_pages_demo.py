"""Build a self-contained, read-only GitHub Pages demo from the synthetic Relate fixture."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from decisiongraph.web import Api, DEFAULT_STORE

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs" / "site"
ASSETS = ROOT / "ui" / "static"


def main() -> None:
    api = Api(DEFAULT_STORE)
    stamp = datetime.now(timezone.utc).isoformat()
    graph = api.graph("2026-12-11", "2026-12-11")
    decision_ids = sorted(
        node["entity_id"] for node in graph["nodes"] if "Decision" in node.get("labels", [])
    )
    payload = {
        "generated_at": stamp,
        "data_notice": "Synthetic demo fixture; static read-only snapshot, not a live Relate connection.",
        "graph": graph,
        "health": api.health(),
        "gaps": api.gaps(),
        "contradictions": api.contradictions(),
        "blasts": {decision_id: api.blast(decision_id) for decision_id in decision_ids},
    }
    SITE.mkdir(parents=True, exist_ok=True)
    (SITE / "demo-data.json").write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    static_out = SITE / "static"
    if static_out.exists():
        shutil.rmtree(static_out)
    shutil.copytree(ASSETS, static_out)
    html = (ASSETS / "index.html").read_text(encoding="utf-8")
    html = html.replace(
        '<span id="mode-badge">LIVE</span>',
        f'<span id="mode-badge">SNAPSHOT {stamp[:10]}</span>',
    )
    html = html.replace(
        "Institutional memory for coding agents · decisions with receipts",
        "Synthetic Relate snapshot · read only · generated " + stamp[:10],
    )
    html = html.replace("/static/", "./static/")
    html = html.replace(
        '<script src="./static/3d_graph.js"></script>',
        '<script>window.DG_STATIC_DATA_URL = "./demo-data.json";</script>\n'
        '<script src="./static/3d_graph.js"></script>',
    )
    (SITE / "index.html").write_text(html, encoding="utf-8")
    (SITE / ".nojekyll").write_text("", encoding="utf-8")
    print(f"Built {SITE} with {len(graph['nodes'])} nodes and {len(graph['edges'])} links")


if __name__ == "__main__":
    main()
