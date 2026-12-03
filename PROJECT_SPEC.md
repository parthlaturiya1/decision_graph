# PROJECT_SPEC: DecisionGraph

**One line:** institutional memory for AI coding agents. Before an agent edits code it consults a local Relate graph of past decisions, gets blocked when its plan contradicts an active decision (with receipts), and writes new decisions back for a human to approve. Tagline: *Decisions with receipts.*

**Persona:** an engineer or small team using AI coding agents daily. **Pain:** agents forget why things were decided, so they re-introduce rejected approaches.

## What judges must see (hackathon theme: "Context, Connected")
- Multi-hop traversals that vector search cannot do.
- A persistent single-file Relate store (`data/decisiongraph.rl`) that survives restarts.
- An agent actually using the graph (read, get blocked, change course, write back).
- Provenance: every claim traces to a verbatim quote.
- One-command offline setup.

## Graph model (keep it this small)
Nodes: Person, Agent, Component, File, Commit, Decision, Evidence, Source, Task.
- Decision props: id, title, rationale, status (proposed|active|superseded|rejected), decided_at, valid_from, valid_until, forbid_patterns (list of regex strings, optional).
- Evidence props: id, quote, span_start, span_end.
- Source props: id, type (adr|pr|issue|commit), ref, text.

Relationships:
```
(Person)-[:OWNS]->(Component)          (File)-[:PART_OF]->(Component)
(Decision)-[:CONSTRAINS]->(Component)  (Commit)-[:TOUCHES]->(File)
(Decision)-[:SUPERSEDES]->(Decision)   (Commit)-[:IMPLEMENTS]->(Decision)
(Decision)-[:CONFLICTS_WITH]->(Decision)
(Decision)-[:SUPPORTED_BY]->(Evidence)-[:FROM]->(Source)
(Task)-[:DEPENDS_ON]->(Decision)       (Task)-[:BLOCKS]->(Task)
(Task)-[:ASSIGNED_TO]->(Person)        (Person|Agent)-[:PROPOSED]->(Decision)
```
Verify how Relate wants constraints, indexes and list properties declared. Do not copy Neo4j syntax blindly.

## Synthetic fixture: "Tidewater" (a fictional checkout API)
People: Maya (owns auth-sessions), Alex (checkout), Priya (inventory), Sam (api-gateway), Jo (catalog).
Components: auth-sessions, checkout, inventory, api-gateway, catalog.
A deterministic script builds a small git repo (about 25 files, about 40 commits, fixed dates) plus ADR markdown files and PR-comment JSON.

Decisions (about 10):
- D-001 Postgres is the primary store (constrains inventory, checkout).
- D-005 JWT with 15-minute expiry (auth-sessions).
- D-009 Token-bucket rate limiting at the gateway (api-gateway).
- **D-014 No Redis for session storage** (auth-sessions, `forbid_patterns: ["redis"]`). Evidence: a PR comment quote about an outage; owner Maya.
- **D-018 In-process LRU cache allowed for auth lookups** (the sanctioned alternative to D-014).
- D-021 Redis allowed for the read-through catalog cache only (catalog).
- D-003 Poll for order status, **superseded by** D-012 Webhooks for order status. A task still depends on D-003, so it is flagged stale.
- D-016 Retry failed payments 3 times and D-017 Never auto-retry payments: a deliberate contradiction on checkout (CONFLICTS_WITH).
- D-011 Adopt feature flags: deliberately has no evidence (evidence-gap demo).

Tasks: T-31 Tune gateway limits (depends on D-009), T-32 Load test checkout (blocked by T-31), T-35 Launch promo traffic (blocked by T-32, assigned to Alex).
Blast radius of superseding D-009 must show: D-009, api-gateway, T-31, T-32, T-35, owner Alex.

## Core capabilities (all deterministic, all tested)
1. **brief**: given file paths, return the components, active constraining decisions, rationale, evidence quotes, owners, and superseded history ("we used to do X until D-xxx because...").
2. **guard**: given a diff or plan text, flag (a) matches against `forbid_patterns` of active decisions on touched components, (b) dependence on superseded decisions. Output includes receipts (decision, quote, source, owner) and a suggested allowed alternative when one is linked.
3. **blast**: for a decision id, traverse decision to components to tasks to blocked tasks to owners with depth; mark stale dependencies.
4. **propose / accept / reject**: write-back gate. `propose` requires a verbatim quote that is a substring of the given source text, and creates a `proposed` decision. `accept` runs in one transaction: close the old decision (valid_until, status superseded), activate the new one, add SUPERSEDES. Two concurrent writers must not corrupt the graph (retry on conflict).
5. **health**: score from unsupported decisions, unowned decisions, circular BLOCKS, stale dependencies, unresolved conflicts. Also reports contradictions.

## Interfaces
- CLI `dg`: `seed`, `brief <paths..>`, `guard --diff <file|->`, `blast <id>`, `propose ...`, `accept <id>`, `reject <id>`, `health`, `ui`. Every command supports `--json`.
- Agent integration (primary, low risk): an `AGENTS.md` in the fixture repo telling agents to run `dg brief` before editing and `dg guard` before finishing, plus Relate's own MCP server for read-only graph inspection (`relate serve`; confirm flags first).
- Optional stretch: a thin MCP server exposing brief, guard, blast, propose as tools.
- Web UI (minimal): one static page, vendored graph library (no CDN), showing the graph, highlighting a path, and a side panel with the evidence quote. No React or Next.js.

## Repo layout
```
AGENTS.md  PROJECT_SPEC.md  PROMPTS_ANTIGRAVITY.md  README.md  LICENSE  Makefile  pyproject.toml
docs/{RELATE_NOTES.md, PROGRESS.md, IDEAS.md}
data/{decisiongraph.rl, fixture/...}
scripts/{build_fixture.py, spike.py, demo_run.sh, fresh_clone_test.sh, bench.py}
src/decisiongraph/{relate_client.py, schema.py, ingest.py, queries.py, guard.py, health.py, cli.py, ui/}
tests/
```

## Make targets
`setup` (install deps), `seed` (build fixture and the .rl store), `demo` (health check, then open UI, print the scripted CLI walkthrough), `test`, `bench`, `clean`.

## Acceptance tests (must pass before freeze)
1. Fresh clone, then `make setup && make seed && make demo` works offline.
2. Restart persistence: data survives a process restart.
3. Guard blocks a Redis-for-sessions diff with D-014 receipts and suggests D-018.
4. Blast radius of D-009 returns the 4-hop chain above with owner Alex.
5. Proposing with a non-verbatim quote is rejected.
6. Accept flips old to superseded, new to active, in one transaction.
7. Two concurrent proposers: no corruption, deterministic outcome.
8. Health reports the seeded gaps (D-011 evidence gap, D-016/D-017 conflict, stale task on D-003).

## Cut list (in this order, if behind)
UI polish, then LLM extraction, then vector/full-text search, then the custom MCP server, then the concurrency demo. NEVER cut: guard with receipts, persistence, evidence quotes, one-command setup.

## Demo scenario (about 100 seconds)
Agent task: "Speed up login by caching session lookups." Without memory the agent reaches for Redis. With DecisionGraph it runs `dg brief`, gets blocked by D-014 with the PR quote and owner, switches to the LRU cache (D-018). Then show the graph path, the blast radius of superseding D-009, a gated write-back, and the health score. End on restart persistence and one-command setup.
