# Progress — DecisionGraph

## Done (P0)
- Relate v1.5.0 installed (Windows): `powershell -ExecutionPolicy ByPass -c "irm https://relatedb.ai/install.ps1 | iex"` → `C:\Users\HP\AppData\Local\Programs\relate\relate.exe`; `relate --version` → `Relate v1.5.0`
- `relate agent-context` captured (commands, flags, exit codes 0/1/2/5/6/7)
- `relate serve --help` captured (MCP stdio/HTTP, read-only, flags)
- docs/RELATE_NOTES.md written — verified facts only, each with command/page; UNVERIFIED items marked
- scripts/spike.py written and RUN: created ./data/spike.rl, wrote 3 nodes + 2 relationships, re-opened in a new Relate process, read them back (output verified)
- Repo skeleton: Makefile, pyproject.toml, MIT LICENSE, .gitignore, README stub, docs/PROGRESS.md, docs/IDEAS.md, src/decisiongraph/__init__.py

## Next (P1)
- Implement src/decisiongraph/relate_client.py (connection, run query, transactions, retry on write conflict, clear errors)
- Implement src/decisiongraph/schema.py (constraints/indexes + typed models for every node/relationship in PROJECT_SPEC)
- scripts/build_fixture.py: deterministic Tidewater fixture (git repo ~25 files/~40 commits, ADR markdown, PR-comment JSON, all synthetic)
- Tests for client + schema using temp stores; `make test` must pass
- Update PROGRESS.md, commit

## Blockers
- None

## Verified facts (see docs/RELATE_NOTES.md for full detail)
- Install (Windows), version check, single-file .rl store, read-only Cypher via CLI, --mode envelope JSON output, $parameter binding, exit codes, MCP serve command + 3 tools, Python package name `relate-db`, transaction/write-conflict behaviour (retryable exit 5; locked store exit 5 not retryable), .rl exclusive to one writer

## UNVERIFIED (isolated behind relate_client.py)
- Plain CREATE CONSTRAINT / CREATE INDEX syntax; list-property support; TOON output mode; SEARCH clause/vector syntax; relate-db connect/query/retry API; `relate skill install --agent cline`
