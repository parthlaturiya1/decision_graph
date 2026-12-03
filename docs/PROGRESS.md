# DecisionGraph Progress

## Done (P8 — Feature Freeze)
- Authored complete judge-facing `README.md` (pitch, problem, why graph, why Relate, ASCII architecture, 9/13 schema, 60-second setup targeting `https://github.com/parthlaturiya1/decision_graph.git`, verbatim captured CLI outputs, real `make bench` measured latencies, limitations, Tidewater synthetic-data notice, AI/tool disclosure, MIT license).
- Implemented `scripts/bench.py` and wired `bench:` target in `Makefile` (`94,208` byte `.rl` store, `113` nodes, `139` rels; median `cli` latencies `33.90–104.88 ms`).
- Added `scripts/fresh_clone_test.sh` and `.github/workflows/ci.yml` (`ruff check .`, `pytest -v`, `scripts/bench.py`, `scripts/fresh_clone_test.sh`).

## Done (P6)
- Implemented offline 3D UI server and zero-CDN interactive frontend (`src/decisiongraph/ui/`):
  - `src/decisiongraph/ui/server.py`: Python stdlib `ThreadingHTTPServer` serving `static/index.html` and live Relate-backed JSON endpoints (`/api/graph`, `/api/health`, `/api/blast`, `/api/brief`, `/api/search`, `POST /api/propose-check`).
  - `src/decisiongraph/ui/static/index.html`: Zero-CDN **Cosmic Eclipse 4D Observatory** combining clarity with true interactive 3D + 4D visualization: 3 perspective-projected translucent glass layers (`Layer 1: Code, Systems & Tasks`, `Layer 2: Engineering Rules`, `Layer 3: Owners & Proof`) with 360-degree drag orbit & wheel zoom, an interactive **4D Timeline Scrubber & Timelapse** (`Jan 25 -> Aug 25 -> Sep 25 -> Live Now`) with expanding crystal-birth shockwaves and live Health updates (`100 -> 85 -> 70 -> 55`), curved vertical/horizontal signal beams, hover tooltips, screen-space collision-free focus labels, 4 switchable themes, docked plain-English receipt inspector, Health Audit modal, and Write-Back Provenance Gate tester.
  - Mechanically linted both `src/decisiongraph/ui/static/index.html` and standalone preview artifact `decisiongraph_studio_3d.html` with `Nutlope/hallmark` `sloplint.mjs` (`--genre atmospheric --scope app --json`): **0 fails, 0 reflex, 0 warns**.
  - Wired `dg ui [--host 127.0.0.1] [--port 8765] [--no-open]` in `src/decisiongraph/cli.py`, added `package-data` in `pyproject.toml`, and added `tests/test_ui.py`.

## Done (P5)
- Implemented `src/decisiongraph/writeback.py` (`propose_decision`, `accept_decision`, `reject_decision`):
  - Enforces strict verbatim substring validation via `validate_evidence_quote()` before any writes.
  - Tracks `PROPOSED` provenance for both `Person` and `Agent` nodes.
  - `accept_decision()` atomically closes the old Decision (`status = 'superseded'`, `valid_until`), activates the new Decision (`status = 'active'`, `valid_from`), and creates `SUPERSEDES` in a single Cypher transaction with automatic retry on write-lock conflict.
  - `reject_decision()` marks `rejected` without deleting history.
- Wired `dg propose`, `dg accept`, and `dg reject` into `src/decisiongraph/cli.py` with exit codes `5` (`EXIT_PROVENANCE`) and `6` (`EXIT_CONFLICT_STATE`).
- Added `tests/test_writeback.py` verifying Acceptance Tests 5, 6, and 7 (including two concurrent OS processes racing to propose + accept superseding `D-009` simultaneously with deterministic single winner and zero graph corruption).

## Done (P4)
- Implemented `src/decisiongraph/cli.py`, Tidewater `AGENTS.md`, verified `relate serve --mcp stdio --read-only` (`docs/MCP.md`, `.agents/mcp_config.json`), and `scripts/demo_run.sh`.

## Done (P3)
- Implemented `src/decisiongraph/queries.py`, `src/decisiongraph/guard.py`, and `src/decisiongraph/health.py` (`tests/test_reasoning.py`).

## Done (P2)
- Implemented deterministic `src/decisiongraph/ingest.py` (`113` nodes, `139` relationships) and `tests/test_ingest.py`.

## Done (P1 & P0)
- Implemented `relate_client.py`, `schema.py`, `build_fixture.py`, `docs/RELATE_NOTES.md`, and `scripts/spike.py`.

## Next (P7 / P8)
- P7 (optional stretch, ask user before starting): full-text/vector hybrid query, thin custom MCP server, or optional `--llm` extraction flag.
- P8 (feature freeze): `README.md` for judges, `scripts/bench.py` (`make bench`), `scripts/fresh_clone_test.sh`, and GitHub Actions CI workflow.

## Blockers / Unverified
- **Windows Host Policy:** Windows Application Control blocks unsigned `relate/_native.pyd`, so local execution runs through the verified `relate.exe` CLI backend. Native `relate.connect()` execution remains **UNVERIFIED** on this host (to be verified on Linux CI).
- **GNU `make` & `bash`:** Not installed in Windows PowerShell on this machine; aligned for Linux/macOS/CI.
- **Sandbox TCP loopback:** Inside the terminal sandbox, `WinError 10013` blocks OS TCP loopback sockets, so `test_ui_create_server_live_socket_when_permitted` skips automatically in sandboxed runs while `DecisionGraphHandler` HTTP/JSON tests run in-memory via `_FakeSocket`.

## Verified Facts
- Two real concurrent OS processes racing to propose + accept superseding `D-009` yield exactly 1 accepted winner (`active` + `SUPERSEDES`) and 1 clean `WritebackStateError` loser (`blocked_loser`), zero corruption.
- Both `src/decisiongraph/ui/static/index.html` and the preview artifact pass `hallmark/scripts/sloplint.mjs` with `0 fails, 0 reflex, 0 warns` and contain zero `http://`/`https://` CDN links.
