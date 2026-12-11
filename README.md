# DecisionGraph

**Decisions with receipts.** DecisionGraph is a local decision memory for coding agents. It stores architectural decisions, links each one to its owning component and source evidence, and checks a proposed change against explicit guard patterns before work begins.

This submission uses the synthetic Tidewater project. It contains no real team data. Relate stores the graph locally; the Python client talks to the supported Relate CLI so the demo does not depend on an unverified Python binding.

## The problem

Architectural decisions often live in ADRs, pull request discussions, and commit messages. A coding agent can find a related keyword yet miss that a newer decision superseded an old one, that a decision applies to a different component, or that a source quote supports the rule. DecisionGraph keeps those links explicit and makes the evidence visible before an implementation starts.

## Why a graph?

The useful context is a path: a decision constrains a component; a source supports the decision; a file belongs to the component; and commits touch that file. Typed relationships make those connections inspectable and let the UI show provenance and impact in one view. A bag of text matches does not express those links or their direction as clearly.

## Why Relate?

Relate gives the prototype a local graph store with Cypher queries and a single-file `.rl` database. The same store powers ingestion, the CLI checks, and the 3D viewer. The demo can be seeded and queried on one machine without a hosted graph account. The project uses the Relate CLI through one small adapter, keeping the dependency boundary easy to inspect.

## Architecture

```mermaid
flowchart LR
  A[ADRs, PR comments, Git history<br/>synthetic fixture] --> B[Deterministic ingestion<br/>verbatim quote checks]
  B --> C[(Local Relate .rl graph)]
  C --> D[Relate CLI adapter]
  D --> E[Brief · Guard · Health · Blast]
  D --> F[Loopback HTTP API]
  F --> G[3D graph viewer]
```

## What the demo shows

- A graph seeded from synthetic ADRs, pull request comments, and Git history.
- Evidence quotes checked as exact substrings of their source text during ingestion.
- `brief` prints active decisions and their receipts for a component.
- `guard` blocks a plan that matches a decision's explicit forbidden-pattern list and prints the decision ID.
- `health` reports decision count and evidence gaps. D-011 intentionally has no evidence, so the gap is visible rather than hidden.
- `blast` lists graph-linked decisions, fixture files, and commits for a component.

The current guard is deterministic and checks stored patterns only; it is not a language model and does not claim to understand arbitrary natural-language contradictions. The fixture and its names are synthetic.

## Run locally

Requirements: Python 3.12 or newer, Git, and the Relate CLI (v1.5.0 was used for development).

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
relate --version
python scripts/build_fixture.py
$env:PYTHONPATH = "src"
python -m decisiongraph.ingest
python -m decisiongraph.cli health
python -m decisiongraph.cli brief --component auth-sessions
python -m decisiongraph.cli guard --component auth-sessions --plan "Replace session storage with Redis"
python -m decisiongraph.web
```

The guard example is expected to exit with code 2 and show a blocking receipt. For a clear result, try `--plan "Add a metrics counter"`. Add `--store PATH` before the subcommand to use a different Relate store. The web viewer opens at `http://127.0.0.1:8765`; it uses the local Relate store and ships its 3D libraries in `ui/static/vendor/`. Stop it with Ctrl+C. Set `DECISIONGRAPH_DB` to choose a different store.

The default generated store is `data/decisiongraph-demo.rl`, so `make seed` does not touch any other `.rl` file in `data/`.

Example guard output:

```text
BLOCKED · plan conflicts with 1 active decision(s)
  D-014 No Redis for session storage: matched “Redis”
Review the linked decision receipts before implementation.
```

Run checks with:

```powershell
$env:PYTHONPATH = "src"
python -m pytest -q
```

## Graph model

`Person`, `Agent`, `Component`, `File`, `Commit`, `Decision`, `Evidence`, `Source`, and `Task` nodes are linked by typed relationships such as `CONSTRAINS`, `SUPPORTED_BY`, `FROM`, `TOUCHES`, `SUPERSEDES`, and `CONFLICTS_WITH`. The schema and fixture are in `src/decisiongraph/` and `data/fixture/`.

## Demo recording

Use the two-minute voiceover in [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md). Show the terminal against the locally seeded store. Do not present the static concept preview as the running application.

## Limitations

This is a hackathon prototype over a small, fixed synthetic graph. It has no authentication, hosted service, production data ingestion, or semantic contradiction detection. The `blast` view is a graph-linked fixture summary, not a source-control analyzer for an arbitrary repository.

## AI and third-party tool disclosure

AI assistance was used during development (OpenAI Codex and Antigravity). The runtime demo itself uses deterministic Python logic and Relate; it does not call an LLM. Three.js and its orbit controls are included under `ui/static/vendor/`; see `THREE-LICENSE.txt` for the bundled license notice.

## License

MIT. Relate is a separate dependency; see its own license and installation instructions at [relatedb.ai](https://relatedb.ai/).
