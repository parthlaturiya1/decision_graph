# Devpost form answers

Copy each block into the matching field. The video field is left for you: Devpost accepts only YouTube or Vimeo links there.

## 1. Project name (13 of 60 characters)

```text
DecisionGraph
```

## 2. Elevator pitch (177 of 200 characters)

```text
A local Relate graph memory for coding agents. It links every decision to its evidence, owner and history, then blocks a plan that repeats a decision your team already rejected.
```

## 3. About the project (Markdown)

```markdown
## Inspiration

Coding agents are fast and confident. Project history is not.

A real decision looks like this: an incident happens, the team writes an ADR, someone leaves a comment on the pull request, and a commit removes the old code. Six months later an agent greps for "Redis", finds the word, and proposes Redis for session storage again. The grep is correct. The decision is wrong.

Text search cannot answer the questions that matter. Is this rule still active? Which component does it protect? What replaced the older rule? Which commit proved it? Those are questions about **links and direction**, so we built the answer as a graph.

## What it does

DecisionGraph is a local memory for coding agents, backed by Relate. Each decision is a node, and it connects to:

- the **component** it constrains
- the **evidence** quote that proves it, and the **source** document behind that quote
- the **person** who owns the component
- the **decision it superseded** or **conflicts with**
- the **commits** that implemented it

Before an agent edits code, it asks one question. The graph answers with a verdict and a receipt:

```text
$ python -m decisiongraph.cli guard --component auth-sessions \
    --plan "Replace session storage with Redis"

BLOCKED · plan conflicts with 1 active decision(s)

  D-014 No Redis for session storage: matched “Redis”
    Owner: Maya
    Receipt: “Do not use Redis for session storage.” [adrs/ADR-014-no-redis-sessions.md]
    Receipt: “Redis caused a 45-minute outage last quarter…” [PR #42]
```

Exit code 2, so a tool can stop the edit. The browser viewer runs the same check and lights the receipt path in 3D.

A second question shows why the graph matters. "Retry failed payments" is blocked by D-017, and the answer also reports that D-017 contradicts D-016, which is still active. A flat document store never shows that conflict.

The health panel reports what is **missing**, not only what is known. D-011 has no evidence, so the app says so instead of inventing a citation.

## How we built it

- **Relate** (Neo4j's embedded graph database) holds every node and edge in one `.rl` file. All access goes through one CLI adapter with bound parameters.
- **Cypher** does the two and three hop work: decision to component, decision to evidence to source, decision to supersession, commit to decision.
- **Python 3.12**, standard library only at runtime: deterministic ingestion, the guard, and a loopback HTTP API.
- **Vanilla JavaScript and Three.js** for the 3D viewer: components on a ring, decisions, evidence, files and commits fanned outward, typed edges coloured by relation.
- **A synthetic fixture** of 11 decisions, 5 components, 5 owners, 11 ADRs, 5 pull request comments and a Git history. Ingestion rejects any evidence quote that is not an exact substring of its source.

## Challenges

- **Staying honest.** The guard checks explicit stored patterns. It is deterministic, so the UI and the README say exactly that instead of pretending to read intent.
- **Proving provenance.** Every quote is validated at ingest, and gaps stay visible on purpose.
- **Windows limits.** Writes are batched into groups of 20 Cypher statements per process to stay under the command-line limit.
- **Making 128 nodes readable.** We replaced a random sphere cloud with a deterministic clustered layout, then recorded real screen motion for the demo instead of stills.

## What we learned

Connected context is a product decision, not a query trick. The moment a blocked plan shows the incident quote, the owner and the two commits that removed Redis, the developer trusts the block. Without those links it is just another warning.

Relate's single-file store also changed the demo: judges can copy one file, run one command and see the same graph.

## What's next

- Ingest real ADRs and pull request threads, with the same quote validation.
- Expose brief, guard and blast over MCP so any agent can call them as tools.
- Add a semantic fallback for plans that avoid the exact forbidden words, always shown with its evidence.
```

## 4. Built with

```text
relate
neo4j
cypher
python
javascript
three.js
html5
css3
git
github pages
```

## 5. "Try it out" links

```text
https://parthlaturiya1.github.io/decision_graph/
https://github.com/parthlaturiya1/decision_graph
```

## 6. Video demo link

**Left for you.** Devpost accepts only YouTube or Vimeo here. Upload `decisiongraph-demo.mp4` to YouTube as Unlisted and paste that link.

## 7. Public GitHub repo URL

```text
https://github.com/parthlaturiya1/decision_graph
```

## 8. Which Relate mode does your project use?

```text
Single file (.rl)
```

## 9. Path to the persistent store in your repo

```text
data/decisiongraph-demo.rl
```

## 10. Why did you choose this mode?

```text
A single .rl file holds the whole graph, so a judge can copy it, open it and query it with one command. The same file powers ingestion, the guard, the HTTP API and the 3D viewer, and the README states this mode.
```

## 11. Confirmation checkbox

Tick **"I confirm my repo is public and Relate is running in my code."** The repository is public and `relate --version` reports v1.5.0.

## 12. Where does each team member currently live?

```text
India
```

## 13. Thumbnail and gallery

- Thumbnail: `docs/devpost/thumbnail.png` (1620 × 1080, 3:2, 819 KB, under the 5 MB limit).
- Gallery: `docs/devpost/gallery-1-graph.png`, `gallery-2-blocked.png`, `gallery-3-gap.png` (all 1620 × 1080).
