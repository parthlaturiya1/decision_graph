# DecisionGraph Progress

## Done (P4)
- Implemented `src/decisiongraph/cli.py` (`dg seed|brief|guard|blast|health|history|search|ui`):
  - Every command supports `--json` and `--db` (defaulting to `data/decisiongraph.rl` or `$DG_DB`).
  - Deterministic exit codes: `0` OK / guard `ALLOW`, `1` runtime/store error, `2` CLI usage error, `3` guard `BLOCK`, `4` decision not found.
- Updated `scripts/build_fixture.py` to generate `data/fixture/tidewater/AGENTS.md` instructing coding agents to run `dg brief` before editing, `dg guard --diff -` before finishing, and stop/cite receipts when blocked.
- Verified `relate serve --database data/decisiongraph.rl --mcp stdio --read-only` live over JSON-RPC stdio (`relate-mcp 1.5.0`, tools `read_cypher` and `get_schema`).
  - Documented exact verified commands and probe output in `docs/MCP.md` and `docs/RELATE_NOTES.md`.
  - Registered `decisiongraph-relate` in `.agents/mcp_config.json`.
- Created `scripts/demo_run.sh` and wired `make demo` in `Makefile`; verified all 5 demo steps (`brief`, `guard BLOCK` on Redis in `auth-sessions`, `guard ALLOW` on Redis in `catalog`, `blast D-009` 4-hop chain, `health`) against `data/decisiongraph.rl`.
- Added `tests/test_cli.py` (CLI `--json`, exit codes, stdin diff, live `relate serve --mcp stdio` round-trip) and updated `tests/test_build_fixture.py`.

## Done (P3)
- Implemented `src/decisiongraph/queries.py` (`brief`, `blast`, `history`, `search_decisions`), `src/decisiongraph/guard.py` (`guard`, `parse_unified_diff`), and `src/decisiongraph/health.py` (`health` + deterministic score) with tests in `tests/test_reasoning.py` passing Acceptance Tests 3, 4, and 8 plus cycle/orphan checks.

## Done (P2)
- Implemented deterministic `src/decisiongraph/ingest.py`, wired `make seed`, verified idempotent `113` nodes / `139` relationships in `data/decisiongraph.rl`, and tested verbatim quote rejection (`tests/test_ingest.py`).

## Done (P1)
- Implemented `src/decisiongraph/relate_client.py`, `src/decisiongraph/schema.py`, and deterministic `scripts/build_fixture.py` with tests (`test_relate_client.py`, `test_schema.py`, `test_build_fixture.py`).

## Done (P0)
- Verified `Relate v1.5.0`, recorded `docs/RELATE_NOTES.md`, proved `.rl` persistence (`scripts/spike.py`), and initialized repo skeleton.

## Next (P5)
- Implement gated write-back (`dg propose`, `dg accept`, `dg reject`) with verbatim quote validation, `PROPOSED` provenance (`Person` or `Agent`), and single-transaction supersession (`valid_until`, `status = superseded`, new `status = active`, `SUPERSEDES`).
- Add concurrency test: two processes proposing/accepting simultaneously with conflict retry and zero corruption.

## Blockers / Unverified
- **Windows Host Policy:** Windows Application Control blocks unsigned `relate/_native.pyd`, so local execution runs through the verified `relate.exe` CLI backend in `relate_client.py`. Native `relate.connect()` execution remains **UNVERIFIED** on this host.
- **GNU `make` & `bash`:** Neither GNU `make` nor `bash` is installed in Windows PowerShell on this machine; `Makefile` and `scripts/demo_run.sh` are aligned for Linux/macOS/CI/Git Bash, while all 5 demo commands were verified directly via `.venv\Scripts\python.exe`.
- **Antigravity MCP Manager UI check:** `.agents/mcp_config.json` follows the documented Antigravity `mcpServers` schema and `relate serve --mcp stdio --read-only` was verified directly via JSON-RPC; visual inspection in the Antigravity UI MCP Manager is done manually by opening the repo as the active workspace.

## Verified Facts
- `relate serve --database data/decisiongraph.rl --mcp stdio --read-only` exposes `read_cypher` and `get_schema` (`relate-mcp 1.5.0`) and executes `MATCH (d:Decision {id: 'D-014'}) ...` via `NodeIndexSeek` in `4.54 ms`.
- Demo CLI outputs verified end-to-end: `guard` exits `3` (`BLOCK`, `D-014`, `PR-142#comment-1`, `Maya`, `D-018`) on `auth-sessions` and `0` (`ALLOW`) on `catalog`; `blast D-009` hits `T-31` -> `T-32` -> `T-35` -> `Alex`; `health` reports `55/100` (`3` issues).
