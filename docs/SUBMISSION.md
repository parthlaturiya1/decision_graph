# Devpost submission copy

- Repository: <https://github.com/parthlaturiya1/decision_graph>
- Live read-only demo: <https://parthlaturiya1.github.io/decision_graph/>
- Devpost form: <https://relate.devpost.com/>
- Demo video (1:54): <https://github.com/parthlaturiya1/decision_graph/releases/download/demo-video/decisiongraph-demo.mp4>

Paste the sections below into the Devpost form.

## Project name

DecisionGraph

## Tagline

Decisions with receipts: the graph memory that stops a coding agent from repeating a rejected decision.

## Thumbnail idea

The pre-flight panel after a **BLOCKED** verdict, next to the 3D graph. The graph makes the receipt path glow cyan.

## Inspiration

Coding agents are fast and confident. Project history is not. A decision like “no Redis for session storage” starts as an incident, becomes an ADR, then survives as a pull request comment and a commit. Months later an agent greps for “Redis”, finds the word, and proposes it again. Text search cannot answer the questions that matter: *is this rule still active, which component does it protect, what replaced the older rule, and what evidence backs it?* Those are questions about links and direction, so we built the answer as a graph.

## What it does

DecisionGraph stores architectural decisions in a local Relate graph and links each one to the component it constrains, the evidence that supports it, the source document that evidence came from, the person who owns the component, the decisions it superseded, and the commits that implemented it.

Before an agent edits code, it runs one check with a proposed plan:

```
guard --component auth-sessions --plan "Replace session storage with Redis"
BLOCKED · plan conflicts with 1 active decision(s)
  D-014 No Redis for session storage: matched “Redis”
    Owner: Maya
    Receipt: “Do not use Redis for session storage.” [adrs/ADR-014-no-redis-sessions.md]
    Receipt: “Redis caused a 45-minute outage last quarter; …” [PR #42]
```

The viewer shows the same verdict in the browser and lights the receipt path in 3D: decision → evidence → source, plus owner, history and commits. A health panel makes real gaps visible: `D-011` has no evidence, and `D-016`/`D-017` are active but contradict each other, so the graph reports both instead of hiding them.

## How we built it

- **Relate** (embedded graph, single-file `.rl` store, Cypher) holds every node and edge. All access goes through one CLI adapter with bound parameters.
- **Python 3.12**, standard library only for the runtime: deterministic ingestion, the guard, and a loopback HTTP API.
- **Vanilla JavaScript and Three.js** for the 3D viewer: components on a ring, decisions and receipts fanned outward, typed edges coloured by relationship.
- **Synthetic fixture** of 11 decisions, 5 components, 5 owners, 11 ADRs, 5 PR comments and a Git history. Ingestion rejects any evidence quote that is not an exact substring of its source.

## What makes the graph necessary

The interesting questions are two and three hops long:

```cypher
MATCH (d:Decision)-[:CONSTRAINS]->(:Component {id: $component})
WHERE d.status = 'active'
OPTIONAL MATCH (d)-[:SUPPORTED_BY]->(e:Evidence)-[:FROM]->(s:Source)
RETURN d.id, d.title, d.forbid_patterns, collect({quote: e.quote, source: s.ref})
```

```cypher
MATCH (c:Commit)-[:IMPLEMENTS]->(d:Decision {id: $id})
RETURN c.sha, c.message ORDER BY c.authored_at DESC
```

A text index returns a list of documents. The graph returns *why this rule exists, who owns it and what it changed*.

## Challenges

- Keeping the guard honest: it checks explicit stored patterns, so the UI and README say exactly that instead of pretending to understand free-text intent.
- Proving provenance: every evidence quote is validated as a verbatim substring at ingest, and gaps stay visible.
- Windows command-line limits during ingest: writes are batched into groups of 20 Cypher statements per process.
- Making 128 nodes readable in 3D: a deterministic clustered layout instead of a random sphere cloud.

## What we learned

Connected context is a product decision, not a query trick. The moment a blocked plan shows the incident quote, the owner and the two commits that removed Redis, the developer trusts the block. Without those links it is just another warning.

## What's next

- Pull real ADRs and PR threads into the graph, with quote validation.
- Expose `brief`/`guard`/`blast` over MCP so any agent can call them as tools.
- Semantic fallback for plans that avoid the exact forbidden words, still shown with its evidence.

## Built with

`relate`, `neo4j`, `cypher`, `python`, `three.js`, `javascript`, `git`

## Submission checklist

- [x] Public GitHub repository with the **`relate`** topic: <https://github.com/parthlaturiya1/decision_graph>
- [x] `data/decisiongraph-demo.rl` committed so judges can inspect the store.
- [x] Live demo deployed: <https://parthlaturiya1.github.io/decision_graph/>
- [x] Demo video, 1:54, no sign-in required: <https://github.com/parthlaturiya1/decision_graph/releases/download/demo-video/decisiongraph-demo.mp4>
- [ ] Repo URL and video URL entered in the Devpost form.
- [ ] Confirm the README quickstart works from a clean clone.
- [ ] Say plainly that the fixture is synthetic.
