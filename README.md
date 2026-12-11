# DecisionGraph

**Decisions with receipts.** A local decision memory for coding agents. It stores architectural decisions in a Relate graph, links each one to its component, source quote, owner, tasks and commits, and blocks a proposed change that an active decision forbids — before any code is written.

Built for the **Relate by Neo4j Hackathon** (theme: *Context, Connected*). The demo uses the synthetic Tidewater project: every person, decision, commit and source in it is made up.

**[Live graph demo](https://parthlaturiya1.github.io/decision_graph/)** (read-only snapshot, no login) · **[Run the full app locally](#run-it-in-one-command)** in one command.

## Run it in one command

Requirements: Python 3.12+, Git, and the [Relate CLI](https://relatedb.ai) (built and tested with v1.5.0).

```bash
py -3 -m pip install -e ".[dev]"          # or: python -m pip install -e ".[dev]"
py -3 scripts/demo.py
```

`scripts/demo.py` builds the synthetic fixture, ingests it into `data/decisiongraph-demo.rl`, and serves the UI at <http://127.0.0.1:8765>. Use `--reseed` to rebuild from scratch, `--port N` to change the port, `--no-open` to skip the browser.

## What to try first

1. In the **Pre-flight check** panel, choose `auth-sessions` and type *Replace session storage with Redis*.
2. Press **Check against the graph**. The verdict is **BLOCKED** by `D-014`, with the exact source quote, the owning person, and the commits that implemented the rule.
3. Click a decision in the 3D view. Its receipt path lights up: decision → evidence → source, component → owner, and its history.
4. Try *Add a metrics counter*. The verdict is **CLEAR** — no stored rule matches. The check is deterministic; it does not claim to read intent.

The same check runs from the terminal, so an agent can call it before editing:

```bash
PYTHONPATH=src python -m decisiongraph.cli guard \
  --component auth-sessions --plan "Replace session storage with Redis"
# BLOCKED · plan conflicts with 1 active decision(s)
#   D-014 No Redis for session storage: matched “Redis”
#     Rationale: Redis outage; must not use for sessions.
#     Owner: Maya
#     Receipt: “Do not use Redis for session storage.” [adrs/ADR-014-no-redis-sessions.md]
# exit code 2
```

Other commands: `health`, `brief --component checkout`, `blast --component checkout`.

## The problem

Architectural decisions live in ADRs, pull request threads and commit messages. An agent that greps for “Redis” finds the words but misses which decision is still active, which component it protects, which decision replaced it, and what evidence supports it. It then repeats a rejected approach with full confidence.

A flat text index cannot answer those questions. They are about **links and direction**: this decision constrains that component; this evidence comes from that source; this decision supersedes an older one; this commit implemented it.

## What the graph answers

| Question | Graph path |
| --- | --- |
| Is this plan allowed here? | `Decision -CONSTRAINS-> Component`, then stored `forbid_patterns` |
| Why? | `Decision -SUPPORTED_BY-> Evidence -FROM-> Source` (quote checked verbatim at ingest) |
| Who owns the rule? | `Person -OWNS-> Component <-CONSTRAINS- Decision` |
| Is it still current? | `Decision -SUPERSEDES-> Decision`, plus `status` and valid time |
| What did it change? | `Commit -IMPLEMENTS-> Decision` and `Commit -TOUCHES-> File -PART_OF-> Component` |
| Where is the graph incomplete? | active decisions with no `SUPPORTED_BY` evidence |

`D-011` deliberately has no evidence, so the health panel shows a real gap instead of inventing a citation. `D-016` and `D-017` are active but contradict each other, so the graph reports the conflict too.

## Why Relate

Relate gives the project a local, embedded graph with Cypher and a single-file `.rl` store. Ingestion, the CLI checks, the HTTP API and the 3D viewer all read the same file; judges can open the store and re-run any query. No hosted graph account is needed.

Every query is parameterized and goes through one adapter, `src/decisiongraph/relate_client.py`, which calls the Relate CLI and parses `--mode envelope` JSON. The UI exposes the Cypher behind each verdict under *See the Cypher that produced this verdict*.

## Architecture

```mermaid
flowchart LR
  A["ADRs · PR comments · Git history<br/>synthetic fixture"] --> B["Deterministic ingest<br/>verbatim quote checks"]
  B --> C[("Relate .rl store")]
  C --> D["Relate CLI adapter<br/>parameterized Cypher"]
  D --> E["guard · brief · health · blast"]
  D --> F["Loopback HTTP API"]
  F --> G["3D viewer<br/>pre-flight check + receipts"]
```

Layout:

| Path | Purpose |
| --- | --- |
| `src/decisiongraph/relate_client.py` | the only module that talks to Relate |
| `src/decisiongraph/decisions.py` | guard logic and receipt queries, shared by CLI and web |
| `src/decisiongraph/ingest.py` | fixture → Relate store, with quote validation |
| `src/decisiongraph/cli.py` | `health`, `brief`, `guard`, `blast` |
| `src/decisiongraph/web.py` | loopback-only JSON API (`/api/guard`, `/api/graph`, …) |
| `ui/static/` | 3D viewer (Three.js, vendored) |
| `data/decisiongraph-demo.rl` | the shipped store judges can inspect |

## Graph model

Nodes: `Person`, `Agent`, `Component`, `File`, `Commit`, `Decision`, `Evidence`, `Source`, `Task`.
Relationships: `OWNS`, `PART_OF`, `CONSTRAINS`, `TOUCHES`, `SUPERSEDES`, `IMPLEMENTS`, `CONFLICTS_WITH`, `SUPPORTED_BY`, `FROM`, `DEPENDS_ON`, `BLOCKS`, `ASSIGNED_TO`, `PROPOSED`.

The viewer places components on a ring and fans each decision, its evidence, its source, its files and its commits outward, so the receipt chain reads as a path in space.

## Development

```bash
PYTHONPATH=src python -m pytest -q     # 27 tests: schema, client, ingest, evidence
PYTHONPATH=src python scripts/export_pages_demo.py   # static snapshot for GitHub Pages
```

`make seed`, `make demo`, `make test` and `make ui` wrap the same commands.

## Demo video

**[Watch the 90-second demo](https://github.com/parthlaturiya1/decision_graph/releases/download/demo-video/decisiongraph-demo.mp4)** (1:28, 1080p, no login, AI voiceover over real screen capture).

Script: [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md). Submission text: [`docs/SUBMISSION.md`](docs/SUBMISSION.md).

## Limits

- Hackathon prototype over a small, fixed synthetic graph. No authentication, hosted service, or production ingestion.
- The guard checks explicit stored patterns only. It is not a language model and does not detect free-text contradictions.
- `blast` summarises graph-linked fixture data; it is not a source-control analyzer for an arbitrary repository.
- A `.rl` store allows one writer at a time. Stop a running server before you re-ingest.

## AI and third-party disclosure

AI assistance was used while building this project (OpenAI Codex, Antigravity). The runtime does not call a language model: ingestion, the guard and the API are deterministic Python over Relate. Three.js and its orbit controls are vendored under `ui/static/vendor/` with their license notice.

## License

MIT. Relate is a separate dependency; see [relatedb.ai](https://relatedb.ai/) for its license and install steps.
