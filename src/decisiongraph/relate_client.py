"""Relate database client — the ONLY module allowed to touch Relate.

Supports dual backends:
1. Native ``relate-db`` Python bindings (``import relate``) when the native
   extension loads cleanly (Linux/macOS/unlocked Windows).
2. Automatic fallback to the ``relate`` CLI subprocess (``relate query``)
   when native ``relate._native`` is unavailable or blocked (e.g., by Windows
   Application Control).

Every write conflict (CLI exit code ``5`` or native ``retryable=True``) is
automatically retried with exponential backoff and jitter.
"""

from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from datetime import time as dt_time
from pathlib import Path
from types import TracebackType
from typing import Any, Literal, Self, TypeVar

T = TypeVar("T")
BackendName = Literal["auto", "native", "cli"]

_CONFLICT_EXIT_CODE = 5
_VALIDATION_EXIT_CODE = 6
_TIMEOUT_EXIT_CODE = 7


class RelateClientError(RuntimeError):
    """Base error raised by :class:`RelateClient` with actionable context."""

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        exit_code: int | None = None,
        kind: str | None = None,
        retryable: bool = False,
        hint: str | None = None,
    ) -> None:
        full_msg = f"{message} Hint: {hint}" if hint else message
        super().__init__(full_msg)
        self.message = message
        self.code = code
        self.exit_code = exit_code
        self.kind = kind
        self.retryable = retryable
        self.hint = hint


class RelateConflictError(RelateClientError):
    """Write-write conflict or database lock conflict (exit code 5 / retryable)."""


class RelateValidationError(RelateClientError):
    """Cypher syntax, semantic, type, or constraint violation (exit code 6)."""


class RelateTimeoutError(RelateClientError):
    """Statement exceeded configured timeout (exit code 7)."""


class RelateUnavailableError(RelateClientError):
    """Relate runtime or target database is unavailable."""


@dataclass(frozen=True)
class QueryResult:
    """Normalized result of executing a single Cypher statement."""

    rows: list[dict[str, Any]]
    timings: dict[str, Any] = field(default_factory=dict)
    stats: dict[str, int] = field(default_factory=dict)
    bookmark: str | None = None
    backend: str = "cli"

    def first(self) -> dict[str, Any] | None:
        """Return the first row or ``None`` if empty."""
        return self.rows[0] if self.rows else None

    def single(self) -> dict[str, Any]:
        """Return the single row, or raise :class:`RelateValidationError`."""
        if len(self.rows) != 1:
            raise RelateValidationError(
                f"Expected exactly 1 row, got {len(self.rows)}.",
                code="result_not_single",
                hint="Check query filters or uniqueness constraints.",
            )
        return self.rows[0]


@dataclass(frozen=True)
class StoreInfo:
    """Metadata reported by ``relate info`` (or Cypher fallback)."""

    layout: str
    node_count: int
    rel_count: int
    indexes: list[str]
    constraints: list[str]
    total_bytes: int
    checkpoint_lsn: int
    raw: dict[str, Any] = field(default_factory=dict)


def _probe_native() -> tuple[Any | None, str | None]:
    """Try importing the native ``relate`` module without failing hard."""
    try:
        import relate  # type: ignore[import-not-found]

        return relate, None
    except (ImportError, OSError) as exc:
        return None, str(exc)


def _find_relate_binary(explicit_bin: str | None = None) -> str | None:
    """Locate the ``relate`` CLI executable across PATH and standard user paths."""
    if explicit_bin:
        return explicit_bin if Path(explicit_bin).exists() else shutil.which(explicit_bin)

    on_path = shutil.which("relate")
    if on_path:
        return on_path

    candidates = [
        Path.home() / "AppData" / "Local" / "Programs" / "relate" / "relate.exe",
        Path.home() / ".local" / "bin" / "relate",
        Path("/usr/local/bin/relate"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _normalize_value(value: Any) -> Any:
    """Convert native Relate objects into plain JSON-compatible Python types."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (datetime, date, dt_time)):
        return value.isoformat()
    if isinstance(value, list):
        return [_normalize_value(item) for item in value]
    if isinstance(value, tuple):
        return [_normalize_value(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _normalize_value(v) for k, v in value.items()}

    # Native Node / Relationship / Path / Temporal / Duration / Vector objects
    if hasattr(value, "properties") and hasattr(value, "labels"):
        return {
            "labels": list(value.labels),
            "properties": _normalize_value(dict(value.properties)),
        }
    if hasattr(value, "properties") and hasattr(value, "type"):
        return {
            "type": str(value.type),
            "properties": _normalize_value(dict(value.properties)),
        }
    if hasattr(value, "to_list"):
        return _normalize_value(value.to_list())
    return str(value)


def _parse_cli_json_lines(stdout: str, stderr: str) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Parse newline-delimited JSON objects from ``relate query --json`` output."""
    objects: list[dict[str, Any]] = []
    error_obj: dict[str, Any] | None = None
    for stream_text in (stdout, stderr):
        for raw_line in stream_text.splitlines():
            line = raw_line.strip()
            if not line.startswith("{"):
                continue
            try:
                parsed = json.loads(line)
            except json.JSONDecodeError:
                continue
            if "error" in parsed and isinstance(parsed["error"], dict):
                error_obj = parsed["error"]
            elif "data" in parsed:
                objects.append(parsed)
    return objects, error_obj


def _map_cli_error(
    returncode: int,
    stdout: str,
    stderr: str,
    error_obj: dict[str, Any] | None,
) -> RelateClientError:
    """Map CLI failure exit codes and JSON error payloads to typed exceptions."""
    if error_obj is not None:
        code = str(error_obj.get("code") or "")
        kind = str(error_obj.get("kind") or "")
        msg = str(error_obj.get("message") or stderr or stdout or "Relate query failed")
        retryable = bool(error_obj.get("retryable", False))
        exit_code = int(error_obj.get("exit_code", returncode))
    else:
        code = ""
        kind = ""
        msg = (stderr or stdout or f"relate exited with code {returncode}").strip()
        retryable = returncode == _CONFLICT_EXIT_CODE
        exit_code = returncode

    if exit_code == _CONFLICT_EXIT_CODE or retryable or "storage locked" in msg.lower():
        return RelateConflictError(
            msg,
            code=code or "conflict",
            exit_code=exit_code,
            kind=kind or "conflict",
            retryable=True,
            hint="Another writer holds the store; retry or reduce concurrent write contention.",
        )
    if exit_code == _VALIDATION_EXIT_CODE:
        return RelateValidationError(
            msg,
            code=code or "validation_error",
            exit_code=exit_code,
            kind=kind or "validation",
            retryable=False,
            hint="Inspect Cypher syntax, constraints, and parameter types.",
        )
    if exit_code == _TIMEOUT_EXIT_CODE:
        return RelateTimeoutError(
            msg,
            code=code or "timeout",
            exit_code=exit_code,
            kind=kind or "timeout",
            retryable=False,
            hint="Increase timeout_s or simplify the query.",
        )
    return RelateClientError(
        msg,
        code=code or "fatal_error",
        exit_code=exit_code,
        kind=kind or "fatal",
        retryable=False,
    )


def _map_native_exception(exc: Exception) -> RelateClientError:
    """Map native ``relate.Error`` / ``RelateNativeError`` to client exceptions."""
    kind = getattr(exc, "kind", None)
    tck_class = getattr(exc, "tck_class", None)
    retryable = bool(getattr(exc, "retryable", False))
    msg = str(exc)

    if retryable or (isinstance(kind, str) and "transient" in kind.lower()) or "locked" in msg.lower():
        return RelateConflictError(
            msg,
            code=tck_class or "conflict",
            kind=kind,
            retryable=True,
            hint="Retry transaction after backoff.",
        )
    if isinstance(kind, str) and "timeout" in kind.lower():
        return RelateTimeoutError(msg, code=tck_class or "timeout", kind=kind, retryable=False)
    if tck_class or (isinstance(kind, str) and kind in {"Syntax", "Semantic", "Constraint", "Data"}):
        return RelateValidationError(
            msg,
            code=tck_class or "validation_error",
            kind=kind,
            retryable=False,
        )
    return RelateClientError(msg, code=tck_class, kind=kind, retryable=retryable)


class TxSession:
    """Execution handle passed into :meth:`RelateClient.run_in_tx` callbacks."""

    def __init__(self, client: RelateClient, *, backend: str, native_conn: Any | None = None) -> None:
        self._client = client
        self._backend = backend
        self._native_conn = native_conn
        self._cli_writes = 0

    def execute(self, cypher: str, params: dict[str, Any] | None = None) -> QueryResult:
        """Execute a Cypher statement within the transaction boundary."""
        if self._backend == "native":
            assert self._native_conn is not None
            return self._client._execute_native_on_conn(self._native_conn, cypher, params)

        # On CLI backend, a single Cypher statement is atomic, whereas multiple separate
        # subprocess invocations cannot roll back earlier writes together.
        upper = cypher.upper()
        is_mutating = any(
            kw in upper for kw in ("CREATE ", "MERGE ", "SET ", "DELETE ", "REMOVE ", "DROP ")
        )
        if is_mutating:
            self._cli_writes += 1
            if self._cli_writes > 1:
                raise RelateClientError(
                    "CLI backend cannot combine multiple separate write statements into one rollbackable transaction.",
                    code="cli_tx_multi_write",
                    hint="Combine related mutations into a single atomic Cypher statement.",
                )
        return self._client._execute_cli_once(cypher, params, read_only=self._client.read_only)


class RelateClient:
    """Thread-safe-by-retry client for a Relate ``.rl`` bundle, directory, or ``:memory:``."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        *,
        read_only: bool = False,
        backend: BackendName | None = None,
        max_retries: int = 8,
        base_backoff_s: float = 0.025,
        timeout_s: float | None = None,
        relate_bin: str | None = None,
    ) -> None:
        self.db_path_raw = str(db_path)
        self.is_memory = self.db_path_raw == ":memory:"
        self.db_path = Path(db_path) if not self.is_memory else None
        self.read_only = read_only
        self.max_retries = max(0, max_retries)
        self.base_backoff_s = max(0.001, base_backoff_s)
        self.timeout_s = timeout_s

        requested_backend = (backend or os.environ.get("DG_RELATE_BACKEND", "auto")).lower()
        if requested_backend not in {"auto", "native", "cli"}:
            raise ValueError(
                f"Invalid Relate backend {requested_backend!r}; expected 'auto', 'native', or 'cli'."
            )

        native_mod, native_err = _probe_native()
        cli_bin = _find_relate_binary(relate_bin)

        if requested_backend == "native":
            if native_mod is None:
                raise RelateUnavailableError(
                    f"Native relate-db backend requested but failed to load: {native_err}",
                    code="native_unavailable",
                    hint="Use backend='auto' or backend='cli' when native extension is blocked.",
                )
            self._backend: Literal["native", "cli"] = "native"
        elif requested_backend == "cli":
            if cli_bin is None:
                raise RelateUnavailableError(
                    "Relate CLI backend requested but 'relate' executable was not found.",
                    code="cli_unavailable",
                    hint="Install Relate CLI and ensure 'relate' is on PATH.",
                )
            self._backend = "cli"
        else:
            if native_mod is not None:
                self._backend = "native"
            elif cli_bin is not None:
                self._backend = "cli"
            else:
                raise RelateUnavailableError(
                    f"Neither native relate-db ({native_err}) nor 'relate' CLI binary is available.",
                    code="relate_unavailable",
                    hint="Install Relate CLI from relatedb.ai or unblock native relate-db.",
                )

        self._native_mod = native_mod
        self._native_err = native_err
        self._cli_bin = cli_bin
        self._native_conn: Any | None = None

    @property
    def backend(self) -> Literal["native", "cli"]:
        """Return the active backend ('native' or 'cli')."""
        return self._backend

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close any open native connection."""
        if self._native_conn is not None:
            try:
                self._native_conn.close()
            finally:
                self._native_conn = None

    def _validate_target(self, read_only: bool) -> None:
        if self.db_path is None:
            return
        if read_only and not self.db_path.exists():
            raise RelateUnavailableError(
                f"Relate store does not exist at '{self.db_path}'.",
                code="store_not_found",
                hint="Run 'dg seed' (or build the database) before opening in read-only mode.",
            )
        if not read_only:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def _get_native_conn(self, *, read_only: bool) -> Any:
        assert self._native_mod is not None
        if self._native_conn is not None and not getattr(self._native_conn, "closed", False):
            return self._native_conn
        self._validate_target(read_only)
        try:
            self._native_conn = self._native_mod.connect(self.db_path_raw, read_only=read_only)
            return self._native_conn
        except Exception as exc:
            raise _map_native_exception(exc) from exc

    def _execute_native_on_conn(
        self,
        conn: Any,
        cypher: str,
        params: dict[str, Any] | None,
    ) -> QueryResult:
        try:
            if self.timeout_s is not None:
                conn.statement_timeout = self.timeout_s
            cursor = conn.execute(cypher, params or None)
            rows = [{k: _normalize_value(v) for k, v in dict(row).items()} for row in cursor]
            summary = cursor.consume()
            return QueryResult(
                rows=rows,
                timings={
                    "elapsed_ms": summary.elapsed_ms,
                    "parse_ms": summary.parse_ms,
                    "plan_ms": summary.plan_ms,
                    "execute_ms": summary.execute_ms,
                },
                stats=dict(summary.counters),
                bookmark=summary.bookmark,
                backend="native",
            )
        except Exception as exc:
            raise _map_native_exception(exc) from exc

    def _execute_cli_once(
        self,
        cypher: str,
        params: dict[str, Any] | None = None,
        *,
        read_only: bool = False,
    ) -> QueryResult:
        assert self._cli_bin is not None
        self._validate_target(read_only)

        cmd = [self._cli_bin, "query", "--database", self.db_path_raw, "--json"]
        if read_only:
            cmd.append("--read-only")
        if self.timeout_s is not None and self.timeout_s > 0:
            cmd.extend(["--timeout", f"{max(1, int(self.timeout_s * 1000))}ms"])

        with tempfile.TemporaryDirectory(prefix="dg_params_") as tmpdir:
            if params:
                for key, value in params.items():
                    param_file = Path(tmpdir) / f"{key}.json"
                    param_file.write_text(json.dumps(value), encoding="utf-8")
                    cmd.extend(["--fetch-params", f"{key}={param_file}"])
            cmd.extend(["-c", cypher])
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False, encoding="utf-8")

        objects, error_obj = _parse_cli_json_lines(proc.stdout, proc.stderr)
        if proc.returncode != 0 or error_obj is not None:
            raise _map_cli_error(proc.returncode, proc.stdout, proc.stderr, error_obj)

        last_obj = objects[-1] if objects else {}
        return QueryResult(
            rows=last_obj.get("data", []),
            timings=last_obj.get("timings", {}),
            backend="cli",
        )

    def _retry_delay(self, attempt: int) -> float:
        exp = self.base_backoff_s * (2**attempt)
        jitter = random.uniform(0.0, self.base_backoff_s)
        return min(1.5, exp + jitter)

    def execute(
        self,
        cypher: str,
        params: dict[str, Any] | None = None,
        *,
        read_only: bool | None = None,
    ) -> QueryResult:
        """Execute a single Cypher statement with automatic retry on write conflict."""
        effective_ro = self.read_only if read_only is None else read_only
        last_exc: RelateConflictError | None = None

        for attempt in range(self.max_retries + 1):
            try:
                if self._backend == "native":
                    conn = self._get_native_conn(read_only=effective_ro)
                    return self._execute_native_on_conn(conn, cypher, params)
                return self._execute_cli_once(cypher, params, read_only=effective_ro)
            except RelateConflictError as exc:
                last_exc = exc
                if attempt >= self.max_retries:
                    break
                time.sleep(self._retry_delay(attempt))

        assert last_exc is not None
        raise last_exc

    def execute_script(
        self,
        statements: Sequence[str],
        *,
        read_only: bool | None = None,
    ) -> list[QueryResult]:
        """Execute multiple parameterless statements (such as schema DDL) in sequence."""
        cleaned = [stmt.strip().rstrip(";") for stmt in statements if stmt and stmt.strip()]
        if not cleaned:
            return []

        effective_ro = self.read_only if read_only is None else read_only
        if self._backend == "native":
            return [self.execute(stmt, read_only=effective_ro) for stmt in cleaned]

        assert self._cli_bin is not None
        self._validate_target(effective_ro)
        script = ";\n".join(cleaned) + ";\n"

        last_exc: RelateConflictError | None = None
        for attempt in range(self.max_retries + 1):
            cmd = [self._cli_bin, "query", "--database", self.db_path_raw, "--json"]
            if effective_ro:
                cmd.append("--read-only")
            if self.timeout_s is not None and self.timeout_s > 0:
                cmd.extend(["--timeout", f"{max(1, int(self.timeout_s * 1000))}ms"])

            proc = subprocess.run(
                cmd,
                input=script,
                capture_output=True,
                text=True,
                check=False,
                encoding="utf-8",
            )
            objects, error_obj = _parse_cli_json_lines(proc.stdout, proc.stderr)
            if proc.returncode != 0 or error_obj is not None:
                mapped = _map_cli_error(proc.returncode, proc.stdout, proc.stderr, error_obj)
                if isinstance(mapped, RelateConflictError) and attempt < self.max_retries:
                    last_exc = mapped
                    time.sleep(self._retry_delay(attempt))
                    continue
                raise mapped

            return [
                QueryResult(
                    rows=obj.get("data", []),
                    timings=obj.get("timings", {}),
                    backend="cli",
                )
                for obj in objects
            ]

        assert last_exc is not None
        raise last_exc

    def run_in_tx(self, fn: Callable[[TxSession], T]) -> T:
        """Run ``fn(tx)`` inside a transaction with automatic retry on conflict."""
        if self.read_only:
            raise RelateValidationError(
                "Cannot open a write transaction on a read-only RelateClient.",
                code="read_only_client",
                hint="Open RelateClient with read_only=False.",
            )

        last_exc: RelateConflictError | None = None
        for attempt in range(self.max_retries + 1):
            try:
                if self._backend == "native":
                    conn = self._get_native_conn(read_only=False)
                    conn.autocommit = False
                    try:
                        session = TxSession(self, backend="native", native_conn=conn)
                        outcome = fn(session)
                        conn.commit()
                        return outcome
                    except Exception as exc:
                        conn.rollback()
                        if isinstance(exc, RelateClientError):
                            raise
                        if not any(hasattr(exc, attr) for attr in ("kind", "tck_class", "neo4j_code", "gql_status")):
                            raise
                        raise _map_native_exception(exc) from exc
                    finally:
                        conn.autocommit = True
                else:
                    session = TxSession(self, backend="cli")
                    return fn(session)
            except RelateConflictError as exc:
                last_exc = exc
                if attempt >= self.max_retries:
                    break
                time.sleep(self._retry_delay(attempt))

        assert last_exc is not None
        raise last_exc

    def info(self) -> StoreInfo:
        """Return store metadata (node/relationship counts, indexes, constraints)."""
        if not self.is_memory and self._cli_bin is not None:
            assert self.db_path is not None
            if not self.db_path.exists():
                raise RelateUnavailableError(
                    f"Relate store does not exist at '{self.db_path}'.",
                    code="store_not_found",
                    hint="Run 'dg seed' first.",
                )
            proc = subprocess.run(
                [self._cli_bin, "info", "--database", self.db_path_raw, "--json"],
                capture_output=True,
                text=True,
                check=False,
                encoding="utf-8",
            )
            if proc.returncode != 0:
                raise _map_cli_error(proc.returncode, proc.stdout, proc.stderr, None)
            data = json.loads(proc.stdout.strip())
            return StoreInfo(
                layout=str(data.get("layout", "unknown")),
                node_count=int(data.get("node_count", 0)),
                rel_count=int(data.get("rel_count", 0)),
                indexes=list(data.get("indexes", [])),
                constraints=list(data.get("constraints", [])),
                total_bytes=int(data.get("total_bytes", 0)),
                checkpoint_lsn=int(data.get("checkpoint_lsn", 0)),
                raw=data,
            )

        # Fallback for :memory: or pure-native environments
        counts = self.execute(
            "MATCH (n) WITH count(n) AS nodes "
            "OPTIONAL MATCH ()-[r]->() RETURN nodes, count(r) AS rels"
        ).single()
        constraints = [
            str(r["name"])
            for r in self.execute("SHOW CONSTRAINTS").rows
            if r.get("name")
        ]
        indexes = [
            str(r["name"])
            for r in self.execute("SHOW INDEXES").rows
            if r.get("name")
        ]
        return StoreInfo(
            layout="memory" if self.is_memory else "native",
            node_count=int(counts["nodes"]),
            rel_count=int(counts["rels"]),
            indexes=indexes,
            constraints=constraints,
            total_bytes=0,
            checkpoint_lsn=0,
            raw=counts,
        )
