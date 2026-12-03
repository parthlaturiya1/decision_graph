# Relate Read-Only MCP Server Integration

DecisionGraph exposes `data/decisiongraph.rl` to Antigravity and other MCP hosts using **Relate's built-in read-only MCP server** (`relate-mcp 1.5.0`).

## Exact Verified Command

### Stdio Transport (used by Antigravity)
```bash
relate serve --database data/decisiongraph.rl --mcp stdio --read-only
```

### Streamable HTTP Transport (optional local server)
```bash
relate serve --database data/decisiongraph.rl --host 127.0.0.1 --mcp 8000 --read-only
```

> **Note:** `--read-only` ensures the MCP server never writes or mutates `data/decisiongraph.rl`. All write-backs go through the gated DecisionGraph CLI (`dg propose` / `dg accept` / `dg reject`).

## Verified MCP Tools (`relate-mcp 1.5.0`)

Verified via live JSON-RPC stdio round-trip against `data/decisiongraph.rl`:

1. **`read_cypher`**
   - Arguments: `{"statement": "<CYPHER>", "parameters": {...}, "timeout_seconds": ...}`
   - Executes a single read-only Cypher statement and returns columns, rows, counters, timings, and query plan. Write and DDL statements are rejected.
2. **`get_schema`**
   - Arguments: `{"sample_size": 50}`
   - Returns node labels, node counts, property types, and outgoing relationship types across the store.

### Verified Probe Example
```json
{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "dg-probe", "version": "0.1"}}}
{"jsonrpc": "2.0", "method": "notifications/initialized"}
{"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "read_cypher", "arguments": {"statement": "MATCH (d:Decision {id: 'D-014'}) RETURN d.id AS id, d.title AS title"}}}
```
Observed response: `{"id": "D-014", "title": "No Redis for session storage"}` (`NodeIndexSeek` on `d:Decision(id)` in `4.54 ms`).

## Antigravity Registration

Registered in `.agents/mcp_config.json`:

```json
{
  "mcpServers": {
    "decisiongraph-relate": {
      "command": "relate",
      "args": [
        "serve",
        "--database",
        "data/decisiongraph.rl",
        "--mcp",
        "stdio",
        "--read-only"
      ]
    }
  }
}
```

In Antigravity, open **Additional Options (...) -> MCP Servers** to confirm `decisiongraph-relate` lists `read_cypher` and `get_schema`.
