# DecisionGraph

**Decisions with receipts.** DecisionGraph is a local decision memory for coding agents. It stores architectural decisions, links each one to its owning component and source evidence, and checks a proposed change against explicit guard patterns before work begins.

This submission uses the synthetic Tidewater project. It contains no real team data. Relate stores the graph locally; the Python client talks to the supported Relate CLI so the demo does not depend on an unverified Python binding.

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

## License

MIT. Relate is a separate dependency; see its own license and installation instructions at [relatedb.ai](https://relatedb.ai/).
