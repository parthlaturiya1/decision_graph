# DecisionGraph Progress

## Done (P0)
- Verified `Relate v1.5.0` CLI (`relate --version`, `relate agent-context`, `relate serve --help`, `relate skill list`).
- Installed `relate-db 1.5.0`, `pytest 9.2.0`, and `ruff 0.17.6` inside `.venv`.
- Created `docs/RELATE_NOTES.md` with verified facts (`.rl` single-file bundle, Cypher constraints/indexes/full-text/vector, list properties, single-statement atomicity, `--fetch-params`, exit code `5` write-lock conflict, `relate serve --mcp`).
- Discovered Windows Application Control blocks `relate._native` (`_native.pyd`), confirming `relate_client.py` must support native `relate-db` when allowed plus automatic `relate` CLI subprocess fallback.
- Wrote and ran `scripts/spike.py` proving 3-node / 2-relationship `.rl` persistence across separate OS processes.
- Created project skeleton (`Makefile`, `pyproject.toml`, `LICENSE`, `.gitignore`, `README.md`, `docs/`, `src/decisiongraph/`, `tests/`).

## Next (P1)
- Implement `src/decisiongraph/relate_client.py` (dual-mode: native `relate-db` + `relate` CLI subprocess fallback with conflict retry) and `src/decisiongraph/schema.py`.
- Implement `scripts/build_fixture.py` for the deterministic "Tidewater" synthetic repo, ADRs, and PR JSON.
- Add tests for client and schema using temp `.rl` stores.

## Blockers
- Windows Application Control blocks unsigned `relate/_native.pyd` on this host (`ImportError: DLL load failed while importing _native`). Mitigated via `relate.exe` CLI subprocess backend in `relate_client.py` (while retaining native `relate-db` path for Linux/CI or unlocked hosts).

## Verified Facts
- See `docs/RELATE_NOTES.md`.
