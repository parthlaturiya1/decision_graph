# DecisionGraph Progress

## Done (P11 — Visual Concept Alignment, 3D Upgrade & Judge Audit Fixes)
- Rebuilt `src/decisiongraph/ui/static/index.html` to match the dark obsidian-gold-indigo visual concept while removing the distracting "Swiss Horology" framing and unsubstantiated static claims (`8/8`, `100% verbatim`), fixing `D-014`'s verbatim PR-142 quote (`22 minutes`), and adding interactive 3D perspective decision graphs with keyboard-accessible node selection and `prefers-reduced-motion` support.
- Added live Relate endpoints in `src/decisiongraph/ui/server.py` (`/api/history`, `POST /api/persistence-check`, `POST /api/writeback-demo`, plus `store` metadata and `query_ms` in `/api/graph`) so Overview, Guard (`D-014` block, `D-018` LRU allow, `D-021` catalog allow), Blast Radius (`D-009 -> api-gateway -> T-31 -> T-32 -> T-35` + Node Inspector), Health (`55/100` with penalty breakdown), and Write-Back/Persistence all run against real Relate queries, with an explicit static-preview banner if opened without `dg ui`.
- Added explicit health penalty calculation to `dg health` (`src/decisiongraph/cli.py`), updated `scripts/demo_run.sh` to include `D-018` LRU allowance and restart persistence verification, and updated `README.md` + `docs/DEMO_SCRIPT.md` + `tests/test_ui.py`.
- Fixed native `RelateClient.run_in_tx` (`src/decisiongraph/relate_client.py`) so domain exceptions (`WritebackStateError`, `DecisionNotFoundError`, `ProvenanceError`) propagate cleanly without being wrapped into `RelateClientError`, and fixed `tests/test_writeback.py` reader/writer lock ordering.

## Done (P10 — Final Hardening & Audit Ready)
- Closed all chief-judge findings cleanly:
  - `src/decisiongraph/queries.py` + `guard.py`: Shared `resolve_file_components()` adds unambiguous parent-directory inheritance (so newly created files inside component folders cannot bypass rules), parses valid Python additions via stdlib `ast` (`_extract_python_ast_surface`) excluding docstrings/comments while catching imports/calls/constants, and applies comment stripping + identifier word-boundary matching to partial/non-Python diffs.
  - `src/decisiongraph/bootstrap.py` + `cli.py`: Added `dg bootstrap-repo` (real Markdown ADR + code repository ingestion with verbatim spans), `dg install-hook` (`.git/hooks/pre-commit`), and `dg guard --staged` (`git diff --cached`).
  - `src/decisiongraph/ui/server.py` + `static/index.html`: Wired live `POST /api/guard` with editable diff testing, added `liveGraph.files` to `01 Overview` + `/api/search` full-text lookup, and dynamically computed `04 Health` audit breakdowns from `liveHealth.counts` / `penalties`.
  - Added tests across `tests/test_reasoning.py`, `tests/test_cli.py`, and `tests/test_ui.py` covering word boundaries, comment stripping, new-file directory inheritance, `bootstrap-repo`, `install-hook`, and `POST /api/guard`.
- Audited all 8 Acceptance Tests from `PROJECT_SPEC.md`, `AGENTS.md` submission rules, `README.md` measured benchmarks/disclosure, MCP integration (`.agents/mcp_config.json`, `docs/MCP.md`), and offline zero-CDN UI (`0 fails, 0 reflex, 0 warns`).

## Done (P9 — Demo Hardening)
- Added `scripts/demo_reset.sh` and wired `demo-reset` in `Makefile` (`dg seed --rebuild-fixture --reset-db`).
- Authored `docs/DEMO_SCRIPT.md` with ~100-second 5-shot script, verbatim CLI/UI outputs, and on-camera failure fallbacks.

## Done (P8 — Feature Freeze)
- Authored complete judge-facing `README.md` (pitch, problem, why graph, why Relate, ASCII architecture, 9/13 schema, 60-second setup targeting `https://github.com/parthlaturiya1/decision_graph.git`, verbatim captured CLI outputs, real `make bench` measured latencies, limitations, Tidewater synthetic-data notice, AI/tool disclosure, MIT license).
- Implemented `scripts/bench.py` and wired `bench:` target in `Makefile` (`94,208` byte `.rl` store, `113` nodes, `139` rels; median `cli` latencies `33.90–104.88 ms`).
- Added `scripts/fresh_clone_test.sh` and `.github/workflows/ci.yml` (`ruff check .`, `pytest -v`, `scripts/bench.py`, `scripts/fresh_clone_test.sh`).

## Done (P6)
- Implemented offline 3D UI server and zero-CDN interactive frontend (`src/decisiongraph/ui/`):
  - `src/decisiongraph/ui/server.py`: Python stdlib `ThreadingHTTPServer` serving `static/index.html` and live Relate-backed JSON endpoints (`/api/graph`, `/api/health`, `/api/blast`, `/api/brief`, `/api/search`, `POST /api/propose-check`).
  - `src/decisiongraph/ui/static/index.html`: Zero-CDN **Stitch 5-Stage Showcase & 3D/4D Studio** (`01 Overview` interactive 3-layer 3D + 4D timeline canvas, `02 Guard` diff blocker & verbatim substring gate, `03 Blast` multi-hop explorer, `04 Health` radial gauge `55/100` + 3 live defect cards, `05 Setup` 60s quickstart & real `make bench` metrics) with Obsidian Gold default + Cosmic Violet + Clean Ivory themes, mechanically verified by Hallmark `sloplint.mjs` (`0 fails, 0 reflex, 0 warns`).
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

## Next (Submission Steps)
- Push `main` to `https://github.com/parthlaturiya1/decision_graph.git`, set repository public + topics, record 100s demo video following `docs/DEMO_SCRIPT.md`, and submit Devpost entry.

## Blockers / Unverified
- **Windows Host Policy:** Windows Application Control blocks unsigned `relate/_native.pyd`, so local execution runs through the verified `relate.exe` CLI backend. Native `relate.connect()` execution remains **UNVERIFIED** on this host (to be verified on Linux CI).
- **GNU `make` & `bash`:** Not installed in Windows PowerShell on this machine; aligned for Linux/macOS/CI.
- **Sandbox TCP loopback:** Inside the terminal sandbox, `WinError 10013` blocks OS TCP loopback sockets, so `test_ui_create_server_live_socket_when_permitted` skips automatically in sandboxed runs while `DecisionGraphHandler` HTTP/JSON tests run in-memory via `_FakeSocket`.

## Verified Facts
- Two real concurrent OS processes racing to propose + accept superseding `D-009` yield exactly 1 accepted winner (`active` + `SUPERSEDES`) and 1 clean `WritebackStateError` loser (`blocked_loser`), zero corruption.
- Both `src/decisiongraph/ui/static/index.html` and the preview artifact pass `hallmark/scripts/sloplint.mjs` with `0 fails, 0 reflex, 0 warns` and contain zero `http://`/`https://` CDN links.
