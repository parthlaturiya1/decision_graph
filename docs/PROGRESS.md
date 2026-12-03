# Progress — DecisionGraph

## Done (P0)
- Relate v1.5.0 installed (Windows): `powershell -ExecutionPolicy ByPass -c "irm https://relatedb.ai/install.ps1 | iex"` → `C:\Users\HP\AppData\Local\Programs\relate\relate.exe`; `relate --version` → `Relate v1.5.0`
- `relate agent-context` captured (commands, flags, exit codes 0/1/2/5/6/7)
- `relate serve --help` captured (MCP stdio/HTTP, read-only, flags)
- docs/RELATE_NOTES.md written — verified facts only, each with command/page; UNVERIFIED items marked
- scripts/spike.py written and RUN: created ./data/spike.rl, wrote 3 nodes + 2 relationships, re-opened in a new Relate process, read them back (output verified)
- Repo skeleton: Makefile, pyproject.toml, MIT LICENSE, .gitignore, README stub, docs/PROGRESS.md, docs/IDEAS.md, src/decisiongraph/__init__.py

## Done (P1)
- src/decisiongraph/relate_client.py — CLI-subprocess wrapper: run_query, retry_on_conflict, clear_errors, RelateError/ConflictError/ValidationError/LockedError
- src/decisiongraph/schema.py — constraints/indexes DDL, typed models for all 9 node types + Proposal, relationship spec
- scripts/build_fixture.py — deterministic Tidewater fixture: git repo (~25 files, ~40 commits, fixed dates/authors), 11 ADR markdown files, 5 PR-comment JSON files, synthetic.json metadata. All labelled synthetic.
- tests/test_relate_client.py + tests/test_schema.py — 19 tests, all pass using temp stores
- `make test` equivalent (`python -m pytest -q`) passes; ruff clean
- Pushed P0 commit c206132 to https://github.com/parthlaturiya1/decision_graph.git

## Next (P2)
- Implement src/decisiongraph/ingest.py — parse fixture git history, ADRs, PR JSON into graph
- Verbatim-quote enforcement: Evidence quote must be substring of Source text, else fail loudly
- `make seed` produces data/decisiongraph.rl idempotently
- Tests including verbatim-quote rejection
- Update PROGRESS.md, commit

## Blockers
- None

## Verified facts (see docs/RELATE_NOTES.md for full detail)
- Install (Windows), version check, single-file .rl store, read-only Cypher via CLI, --mode envelope JSON output, $parameter binding, exit codes, MCP serve command + 3 tools, Python package name `relate-db`, transaction/write-conflict behaviour (retryable exit 5; locked store exit 5 not retryable), .rl exclusive to one writer

## UNVERIFIED (isolated behind relate_client.py)
- Plain CREATE CONSTRAINT / CREATE INDEX syntax; list-property support; TOON output mode; SEARCH clause/vector syntax; relate-db connect/query/retry API; `relate skill install --agent cline`

## Manual steps needed
- Add GitHub topics `relate` and `relate-neo4j-hackathon` (awaiting user auth via Composio)