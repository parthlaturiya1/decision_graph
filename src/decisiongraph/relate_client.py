"""Relate client — the ONLY module that touches Relate.

All Relate access goes through this module. No other module imports or
shells out to Relate directly.

Uses the relate CLI as a subprocess (the CLI-subprocess fallback from
docs/RELATE_NOTES.md) because the relate-db Python package is still
UNVERIFIED. Each ``run_query`` invocation spawns a fresh ``relate``
process against the store. ``.rl`` stores are exclusive to one writer,
so callers must not open the same store from two clients at once.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class RelateError(RuntimeError):
    """Raised when a relate command fails."""


class RelateConflictError(RelateError):
    """Retryable write-write conflict (exit code 5)."""


class RelateValidationError(RelateError):
    """Statement rejected: syntax, semantic, or type error (exit code 6)."""


class RelateLockedError(RelateError):
    """Store is locked by another opener (exit code 5, not retryable until writer exits)."""


@dataclass
class RelateResult:
    """Parsed result from a ``--mode envelope`` relate run."""

    columns: list[str]
    rows: list[dict[str, Any]]
    truncated: bool = False


class RelateClient:
    """Thin wrapper around the relate CLI.

    Parameters
    ----------
    store_path:
        Path to the Relate store (a ``.rl`` single-file store, a directory,
        or ``:memory:``).
    relate_bin:
        Name or path of the ``relate`` executable (default: ``relate``).
    """

    def __init__(self, store_path: str | Path, relate_bin: str = "relate") -> None:
        self.store_path = str(store_path)
        self.relate_bin = relate_bin
        self._last_error: str | None = None

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #

    def run_query(
        self,
        cypher: str,
        params: dict[str, Any] | None = None,
        read_only: bool = False,
    ) -> RelateResult:
        """Run one Cypher statement (or a ``;``-separated list) and return rows.

        Parameters are bound via ``--param name=value`` (never pasted into
        the statement). Values may be strings, ints, or lists.
        """
        args = [self.relate_bin]
        if read_only:
            args.append("--read-only")
        args += [
            "--database",
            self.store_path,
            "--mode",
            "envelope",
        ]
        for name, value in (params or {}).items():
            args += ["--param", f"{name}={value}"]
        args.append(cypher)

        proc = subprocess.run(args, check=False, capture_output=True, text=True)
        self._last_error = proc.stderr.strip()

        if proc.returncode == 0:
            try:
                envelope = json.loads(proc.stdout)
            except json.JSONDecodeError as exc:  # pragma: no cover - defensive
                raise RelateError(
                    f"relate returned invalid JSON: {exc}\n{proc.stdout}"
                ) from exc
            return RelateResult(
                columns=list(envelope.get("columns", [])),
                rows=list(envelope.get("rows", [])),
                truncated=bool(envelope.get("truncated", False)),
            )

        if proc.returncode == 5:
            # exit 5 = write-write conflict (retryable) OR store locked.
            # The CLI cannot distinguish reliably here; surface both.
            msg = proc.stderr or proc.stdout or "relate conflict/lock"
            if "locked" in msg.lower():
                raise RelateLockedError(msg)
            raise RelateConflictError(msg)
        if proc.returncode == 6:
            raise RelateValidationError(
                proc.stderr or proc.stdout or "statement rejected"
            )
        raise RelateError(f"relate exit {proc.returncode}: {proc.stderr or proc.stdout}")

    def retry_on_conflict(self, fn, *, max_attempts: int = 5) -> Any:
        """Retry ``fn`` on retryable write-write conflicts (exit code 5).

        Use this for any write that touches shared nodes/relationships
        (e.g. ``accept`` supersession). ``fn`` should be a no-argument
        callable that performs the full transactional work.
        """
        last_error: Exception | None = None
        for _attempt in range(max_attempts):
            try:
                return fn()
            except RelateConflictError as exc:
                last_error = exc
                continue
        assert last_error is not None
        raise last_error

    def clear_errors(self) -> None:
        """Clear the last recorded error."""
        self._last_error = None

    @property
    def last_error(self) -> str | None:
        """Most recent stderr from a failed relate run."""
        return self._last_error
