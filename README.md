# DecisionGraph

**Institutional memory for AI coding agents.** Before an agent edits code it consults a local Relate graph of past decisions, gets blocked when its plan contradicts an active decision (with receipts), and writes new decisions back for a human to approve.

*Tagline: Decisions with receipts.*

> Stub README for P0 skeleton. The full README (one-line pitch, problem, "Why a graph?", "Why Relate?", architecture diagram, graph model, 60-second try-it, example queries/outputs, `make bench` numbers, limitations, synthetic-data note, AI/tool disclosure) is written in P8.

## Try it in 60 seconds (stub)

```sh
make setup   # install deps (relate + pytest + ruff)
make seed    # build the Tidewater fixture and data/decisiongraph.rl
make demo    # health check + scripted CLI walkthrough
```

Requires [Relate](https://relatedb.ai) (see `docs/RELATE_NOTES.md`).
