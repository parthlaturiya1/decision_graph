"""Tests for P6 offline 3D UI server and live Relate-backed JSON endpoints."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

from decisiongraph.ingest import ingest_fixture
from decisiongraph.ui.server import DecisionGraphHandler, create_server

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = REPO_ROOT / "data" / "fixture" / "tidewater"


class _FakeSocket:
    """In-memory socket double for exercising BaseHTTPRequestHandler without OS TCP sockets."""

    def __init__(self, raw_request: bytes) -> None:
        self._rfile = io.BytesIO(raw_request)
        self._wfile = io.BytesIO()

    def makefile(self, mode: str, *_args: object, **_kwargs: object) -> io.BytesIO:
        return self._rfile if "r" in mode else self._wfile

    def sendall(self, data: bytes) -> None:
        self._wfile.write(data)

    def raw_response(self) -> bytes:
        return self._wfile.getvalue()


def _dispatch_http(db_path: Path, method: str, target: str, body: dict | None = None) -> tuple[int, dict[str, str], bytes]:
    raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
    headers = f"Host: 127.0.0.1\r\nContent-Length: {len(raw_body)}\r\n"
    if body is not None:
        headers += "Content-Type: application/json\r\n"
    raw_req = f"{method} {target} HTTP/1.1\r\n{headers}\r\n".encode() + raw_body

    sock = _FakeSocket(raw_req)
    DecisionGraphHandler(sock, ("127.0.0.1", 0), None, db_path=db_path)  # type: ignore[arg-type]
    resp_bytes = sock.raw_response()
    head, payload = resp_bytes.split(b"\r\n\r\n", 1)
    head_lines = head.decode("utf-8").splitlines()
    status_code = int(head_lines[0].split()[1])
    resp_headers = {
        k.strip().lower(): v.strip()
        for line in head_lines[1:]
        if ":" in line
        for k, v in [line.split(":", 1)]
    }
    return status_code, resp_headers, payload


@pytest.fixture(scope="module")
def ui_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not (FIXTURE_DIR / "AGENTS.md").exists():
        subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "build_fixture.py"), "--output", str(FIXTURE_DIR)],
            check=True,
        )
    db_path = tmp_path_factory.mktemp("p6_ui") / "decisiongraph.rl"
    ingest_fixture(FIXTURE_DIR, db_path)
    return db_path


def test_ui_serves_offline_html_with_zero_cdns(ui_db: Path) -> None:
    status, headers, body = _dispatch_http(ui_db, "GET", "/")
    assert status == 200
    assert "text/html" in headers["content-type"]
    html = body.decode("utf-8")
    assert "DecisionGraph" in html
    assert "https://" not in html
    assert "http://" not in html


def test_ui_api_endpoints_return_live_relate_graph(ui_db: Path) -> None:
    status, _hdrs, body = _dispatch_http(ui_db, "GET", "/api/graph")
    assert status == 200
    graph = json.loads(body.decode("utf-8"))
    assert len(graph["decisions"]) == 11
    assert len(graph["components"]) == 5
    assert graph["health"]["score"] == 55
    assert graph["health"]["total_issues"] == 3

    st_blast, _, blast_body = _dispatch_http(ui_db, "GET", "/api/blast?id=D-009")
    assert st_blast == 200
    blast_res = json.loads(blast_body.decode("utf-8"))
    assert blast_res["affected_owners"] == ["Alex", "Sam"]
    assert [t["id"] for t in blast_res["impacted_tasks"]] == ["T-31", "T-32", "T-35"]

    st_search, _, search_body = _dispatch_http(ui_db, "GET", "/api/search?q=Redis")
    assert st_search == 200
    search_res = json.loads(search_body.decode("utf-8"))
    assert {"D-014", "D-021"}.issubset({r["id"] for r in search_res["results"]})

    st_ok, _, ok_body = _dispatch_http(
        ui_db,
        "POST",
        "/api/propose-check",
        {"quote": "adaptive limits", "source_text": "Use adaptive limits now."},
    )
    assert st_ok == 200
    assert json.loads(ok_body.decode("utf-8")) == {"valid": True, "span": [4, 19]}

    st_bad, _, bad_body = _dispatch_http(
        ui_db,
        "POST",
        "/api/propose-check",
        {"quote": "non verbatim", "source_text": "Use adaptive limits now."},
    )
    assert st_bad == 200
    assert json.loads(bad_body.decode("utf-8"))["valid"] is False

    st_guard_blk, _, blk_body = _dispatch_http(
        ui_db,
        "POST",
        "/api/guard",
        {
            "diff": (
                "diff --git a/src/tidewater/auth/new_helper.py b/src/tidewater/auth/new_helper.py\n"
                "+++ b/src/tidewater/auth/new_helper.py\n@@ -0,0 +1,1 @@\n+import redis\n"
            )
        },
    )
    assert st_guard_blk == 200
    blk_res = json.loads(blk_body.decode("utf-8"))
    assert blk_res["allowed"] is False
    assert blk_res["violations"][0]["decision_id"] == "D-014"

    st_guard_ok, _, ok_guard_body = _dispatch_http(
        ui_db,
        "POST",
        "/api/guard",
        {
            "diff": (
                "diff --git a/src/tidewater/auth/session_store.py b/src/tidewater/auth/session_store.py\n"
                "+++ b/src/tidewater/auth/session_store.py\n@@ -1,1 +1,2 @@\n+# avoid redis\n+def redistribute(): pass\n"
            )
        },
    )
    assert st_guard_ok == 200
    assert json.loads(ok_guard_body.decode("utf-8"))["allowed"] is True

    st_hist, _, hist_body = _dispatch_http(ui_db, "GET", "/api/history")
    assert st_hist == 200
    assert json.loads(hist_body.decode("utf-8"))["history"][0]["new_id"] == "D-012"

    st_persist, _, persist_body = _dispatch_http(ui_db, "POST", "/api/persistence-check", {})
    assert st_persist == 200
    persist_res = json.loads(persist_body.decode("utf-8"))
    assert persist_res["ok"] is True
    assert persist_res["reopened_record"]["id"] == "D-998"

    st_wb, _, wb_body = _dispatch_http(
        ui_db,
        "POST",
        "/api/writeback-demo",
        {
            "action": "accept",
            "decision_id": "D-022",
            "title": "Adaptive token-bucket limits",
            "quote": "adaptive token-bucket limits",
            "source_text": "ADR-022: Switch edge rate limiting to adaptive token-bucket limits.",
            "supersedes": "D-009",
        },
    )
    assert st_wb == 200
    wb_res = json.loads(wb_body.decode("utf-8"))
    assert wb_res["ok"] is True
    assert wb_res["outcome"]["superseded_id"] == "D-009"
    assert wb_res["persisted"]["status"] == "active"


def test_ui_create_server_live_socket_when_permitted(ui_db: Path) -> None:
    try:
        server = create_server(ui_db, host="127.0.0.1", port=0)
    except PermissionError:
        pytest.skip("TCP socket binding disabled in sandboxed environment")
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
            assert resp.status == 200
    except OSError as exc:
        if "10013" in str(exc) or isinstance(exc, PermissionError):
            pytest.skip("TCP loopback connect disabled in sandboxed environment")
        raise
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
