# AGENTS.md: DecisionGraph rules for the coding agent (always-on project rules)

## Mission
Build "DecisionGraph" for the Relate by Neo4j Hackathon 2026.
Hard deadline: Dec 11, 6PM Pacific. Our internal feature freeze is Dec 8. We submit Dec 10.
Read PROJECT_SPEC.md and docs/PROGRESS.md before every task. Start every session by reading them, because you have no memory between sessions. Priority order:
1. Works from a fresh clone with one command, offline.
2. The demo scenario works end to end.
3. Deep, honest use of the graph (multi-hop, supersession, provenance).
4. Docs. 5. Polish.

## Non-negotiable rules
1. NEVER guess Relate syntax or APIs. Before writing any Relate code, run `relate agent-context` and read the docs at relatedb.ai. Record every verified fact (CLI flags, Python package name, vector/full-text syntax, error codes, MCP command, skill install) in docs/RELATE_NOTES.md along with the command that verified it. Anything unverified is marked UNVERIFIED and isolated behind relate_client.py.
2. All Relate access goes through src/decisiongraph/relate_client.py. No other module imports or shells out to Relate directly.
3. Deterministic core. Guard verdicts, blast radius and health scores come from Cypher and Python rules, never from an LLM. LLM use is optional, behind a flag, and only for extraction.
4. Provenance. Every Decision needs at least one Evidence node with a verbatim quote and a Source. Code must reject any quote that is not an exact substring of the source text.
5. Never overwrite history. Supersede, do not edit or delete decisions.
6. Offline by default. `make setup && make seed && make demo` works with no API keys and no network after install.
7. No invented numbers. Any speed or accuracy claim must come from a script in the repo (`make bench`) and be reported with the command that reproduces it.
8. Synthetic data only, labelled as synthetic. No real names, emails or secrets anywhere.
9. Scope discipline. Do only the current task. No new node types, features or frameworks (no Next.js or React). If you think something is needed, append it to docs/IDEAS.md and carry on.
10. Small steps. Run tests after each change and commit with a clear message. At the end of every task update docs/PROGRESS.md (Done / Next / Blockers / Verified facts) so a fresh session can resume from it.
11. If blocked more than 15 minutes on one issue, stop, write the blocker in PROGRESS.md, and ask me.

## Code standards
- Python 3.12, type hints, pytest, ruff. Small modules, no silent `except`.
- Every CLI command supports `--json` and uses clear exit codes and next-step error messages.
- Fixtures and seed data are deterministic (fixed dates, ids and ordering).

## Definition of done for every task
Tests pass, `make demo` still works, PROGRESS.md is updated, a commit is made. Then report: what changed, how it was verified, what is next, and anything UNVERIFIED.

## Submission reminders (tell me when relevant, I do these by hand)
- GitHub topics `relate` and `relate-neo4j-hackathon`; repo public through judging.
- MIT or Apache-2.0 license; README with "Why a graph?", "Try it in 60 seconds", and an AI/tool disclosure listing which AI tools and models were used.
- 60 to 120 second public demo video.
