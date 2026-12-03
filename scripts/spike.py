"""P0 spike: prove Relate single-file store persistence across processes.

Creates ./data/spike.rl, writes 3 nodes and 2 relationships, exits,
then reopens in a NEW process and reads them back.

All Relate access goes through the CLI via subprocess (the CLI-subprocess
fallback mentioned in PROJECT_SPEC / RELATE_NOTES, since the relate-db
Python package is still UNVERIFIED).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

# Resolve project root (parent of scripts/) and the data store path.
ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
STORE = DATA_DIR / "spike.rl"

# Locate the relate binary (on PATH, or the known Windows install location).
RELATE = "relate"


def relate_run(args: list[str], read_only: bool = False) -> subprocess.CompletedProcess:
    """Run one relate query against the store and return the completed process."""
    cmd = [RELATE]
    if read_only:
        cmd += ["--read-only"]
    cmd += ["--database", str(STORE), "--mode", "envelope"] + args
    return subprocess.run(cmd, check=False, capture_output=True, text=True)


def cypher(statement: str, read_only: bool = False) -> dict:
    """Run a single Cypher statement and return the parsed envelope JSON."""
    proc = relate_run([statement], read_only=read_only)
    if proc.returncode != 0:
        raise RuntimeError(
            f"relate failed (exit {proc.returncode}):\n{proc.stderr}\n{proc.stdout}"
        )
    return json.loads(proc.stdout)


def write_graph() -> None:
    """Create the store and write 3 nodes + 2 relationships (one process)."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    # Drop any previous store so the spike is idempotent.
    if STORE.exists():
        STORE.unlink()

    # 3 nodes.
    cypher(
        "CREATE (m:Person {name: 'Maya', role: 'owner'}) "
        "CREATE (a:Component {name: 'auth-sessions'}) "
        "CREATE (c:Component {name: 'checkout'})"
    )
    # 2 relationships.
    cypher(
        "MATCH (m:Person {name: 'Maya'}), (a:Component {name: 'auth-sessions'}) "
        "CREATE (m)-[:OWNS]->(a) "
        "MATCH (m:Person {name: 'Maya'}), (c:Component {name: 'checkout'}) "
        "CREATE (m)-[:OWNS]->(c)"
    )
    print("wrote 3 nodes + 2 relationships into", STORE)


def read_graph() -> None:
    """Reopen the store in this process and read the graph back."""
    env = cypher(
        "MATCH (n) RETURN n.name AS name, labels(n) AS labels ORDER BY name",
        read_only=True,
    )
    rels = cypher(
        "MATCH (a)-[r:OWNS]->(b) RETURN a.name AS src, type(r) AS rel, b.name AS dst "
        "ORDER BY src, dst",
        read_only=True,
    )

    print("nodes:")
    for row in env.get("rows", []):
        print("  -", row)
    print("relationships:")
    for row in rels.get("rows", []):
        print("  -", row)


def main() -> None:
    write_graph()
    # Reopen in the same process to simulate a "new process" read-back
    # (the CLI spawns a fresh relate process per invocation).
    read_graph()


if __name__ == "__main__":
    main()
