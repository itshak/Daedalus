"""Private, observational logical task journal; never an execution authority."""
from __future__ import annotations

import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from uuid import UUID

from daedalus.operation_manifest import ALL_REVIEWED_NAMES, operation_workflow

SCHEMA_VERSION = 1
MAX_EVENTS = 100_000
STATUSES = frozenset({
    "queued", "dispatching", "started", "rejected", "unconfirmed",
    "canceled", "operator_reconciled",
})
_IDENTITY = re.compile(r"[0-9a-f]{64}")
_ACCOUNT = re.compile(r"[a-z][a-z0-9_-]{0,47}")


def _uuid(value: str) -> bool:
    try:
        return isinstance(value, str) and str(UUID(value)) == value and UUID(value).version == 4
    except (ValueError, TypeError, AttributeError):
        return False


def metric_coverage() -> dict[str, object]:
    """Actual available telemetry, not desired domain coverage or game results."""
    return {"version": SCHEMA_VERSION, "operations": {
        name: {
            "coverage": "partial_receipt_observations" if operation_workflow(name)["desktop"] == "native"
            else "unavailable",
            "planned_metrics": ["receipt_status", "last_observed_at"]
            if operation_workflow(name)["desktop"] == "native" else [],
            "domain_metrics": None,
            "unavailable_reason": "domain_and_recovery_not_instrumented"
            if operation_workflow(name)["desktop"] == "native" else "not_managed_automation",
        } for name in sorted(ALL_REVIEWED_NAMES)
    }}


class TelemetryUnavailable(RuntimeError):
    """The observational journal cannot be used; execution is unaffected."""


class TaskTelemetry:
    """Record observed receipt transitions, with no configuration or game payload.

    This initial slice deliberately does not infer execution runs, completion,
    delivery or recovered identity from receipt status. The authoritative ledger
    remains the only owner of dispatch and recovery decisions.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        directory = self.path.parent
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        if directory.is_symlink() or self.path.is_symlink():
            raise TelemetryUnavailable("Unsafe telemetry path")
        if os.name != "nt":
            if directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077:
                raise TelemetryUnavailable("Telemetry directory is not private")
            if self.path.exists() and (self.path.stat().st_uid != os.getuid()
                                       or self.path.stat().st_mode & 0o077):
                raise TelemetryUnavailable("Telemetry file is not private")
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        conn = sqlite3.connect(self.path, timeout=0, isolation_level=None)
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone():
                        raise TelemetryUnavailable("Existing database is not a telemetry journal")
                    conn.execute("""CREATE TABLE IF NOT EXISTS logical_tasks (
                        account_id TEXT NOT NULL, identity TEXT NOT NULL,
                        logical_id TEXT NOT NULL, operation TEXT NOT NULL,
                        status TEXT NOT NULL, last_observed_at REAL NOT NULL,
                        PRIMARY KEY(account_id, identity, logical_id))""")
                    conn.execute("""CREATE TABLE IF NOT EXISTS receipt_events (
                        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        account_id TEXT NOT NULL, identity TEXT NOT NULL,
                        logical_id TEXT NOT NULL, status TEXT NOT NULL,
                        observed_at REAL NOT NULL,
                        UNIQUE(account_id, identity, logical_id, status))""")
                    conn.execute("""CREATE INDEX IF NOT EXISTS receipt_scope
                        ON receipt_events(account_id, identity, logical_id, event_id)""")
                    conn.execute("PRAGMA user_version=1")
            elif version != SCHEMA_VERSION:
                raise TelemetryUnavailable("Unsupported telemetry version")
            return conn
        except BaseException:
            conn.close()
            raise

    @staticmethod
    def _scope(account_id: str, identity: str) -> None:
        if not isinstance(account_id, str) or not _ACCOUNT.fullmatch(account_id):
            raise ValueError("Invalid account scope")
        if not isinstance(identity, str) or not _IDENTITY.fullmatch(identity):
            raise ValueError("Invalid account identity")

    def observe(self, account_id: str, identity: str, logical_id: str,
                operation: str, status: str) -> bool:
        self._scope(account_id, identity)
        if not _uuid(logical_id) or operation not in ALL_REVIEWED_NAMES or status not in STATUSES:
            raise ValueError("Invalid receipt observation")
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            prior = conn.execute(
                "SELECT operation,status FROM logical_tasks WHERE account_id=? AND identity=? AND logical_id=?",
                (account_id, identity, logical_id),
            ).fetchone()
            if prior and prior[0] != operation:
                raise ValueError("Conflicting logical task identity")
            if conn.execute(
                "SELECT 1 FROM receipt_events WHERE account_id=? AND identity=? AND logical_id=? AND status=?",
                (account_id, identity, logical_id, status),
            ).fetchone():
                return False
            if prior and status not in {
                "queued": {"dispatching", "canceled", "rejected"},
                "dispatching": {"started", "rejected", "unconfirmed", "operator_reconciled"},
                "unconfirmed": {"operator_reconciled"},
            }.get(prior[1], set()):
                raise ValueError("Conflicting or out-of-order receipt observation")
            if conn.execute(
                "SELECT count(*) FROM receipt_events WHERE account_id=? AND identity=?",
                (account_id, identity),
            ).fetchone()[0] >= MAX_EVENTS:
                raise TelemetryUnavailable("Telemetry quota reached")
            observed = time.time()
            conn.execute(
                "INSERT INTO receipt_events(account_id,identity,logical_id,status,observed_at) VALUES(?,?,?,?,?)",
                (account_id, identity, logical_id, status, observed),
            )
            conn.execute("""INSERT INTO logical_tasks VALUES(?,?,?,?,?,?)
                ON CONFLICT(account_id,identity,logical_id) DO UPDATE SET
                status=excluded.status,last_observed_at=excluded.last_observed_at""",
                (account_id, identity, logical_id, operation, status, observed),
            )
            return True

    def collection(self, account_id: str, identity: str, *,
                   before: int | None = None, limit: int = 50) -> dict:
        self._scope(account_id, identity)
        if (type(limit) is not int or not 1 <= limit <= 100
                or (before is not None and (type(before) is not int or not 1 <= before < 2**53))):
            raise ValueError("Invalid telemetry query")
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT rowid,logical_id,operation,status,last_observed_at FROM logical_tasks "
                "WHERE account_id=? AND identity=? AND rowid<? ORDER BY rowid DESC LIMIT ?",
                (account_id, identity, before or 2**53-1, limit+1),
            ).fetchall()
        return {"schema_version": SCHEMA_VERSION, "account_id": account_id,
                "completeness": "partial",
                "tasks": [{"logical_task_id": row[1], "operation": row[2],
                           "receipt_status": row[3], "last_observed_at": row[4],
                           "execution_status": None, "domain_metrics": None}
                          for row in rows[:limit]],
                "next_before": rows[limit-1][0] if len(rows) > limit else None}

    def detail(self, account_id: str, identity: str, logical_id: str,
               *, before: int | None = None, limit: int = 50) -> dict:
        self._scope(account_id, identity)
        if (not _uuid(logical_id) or type(limit) is not int or not 1 <= limit <= 100
                or (before is not None and (type(before) is not int or not 1 <= before < 2**53))):
            raise ValueError("Invalid telemetry query")
        with closing(self._connect()) as conn:
            task = conn.execute(
                "SELECT operation,status,last_observed_at FROM logical_tasks "
                "WHERE account_id=? AND identity=? AND logical_id=?",
                (account_id, identity, logical_id),
            ).fetchone()
            if task is None:
                raise KeyError("Logical task not found")
            rows = conn.execute(
                "SELECT event_id,status,observed_at FROM receipt_events "
                "WHERE account_id=? AND identity=? AND logical_id=? AND event_id<? "
                "ORDER BY event_id DESC LIMIT ?",
                (account_id, identity, logical_id, before or 2**53-1, limit+1),
            ).fetchall()
        return {
            "schema_version": SCHEMA_VERSION, "logical_task_id": logical_id,
            "operation": task[0], "receipt_status": task[1], "last_observed_at": task[2],
            "completeness": "partial", "execution_status": None, "domain_metrics": None,
            "events": [{"sequence": row[0], "receipt_status": row[1], "observed_at": row[2]}
                       for row in rows[:limit]],
            "next_before": rows[limit-1][0] if len(rows) > limit else None,
        }


class ReceiptObserver:
    """Bounded, best-effort handoff; never write SQLite on a dispatch thread."""

    def __init__(self, journal: TaskTelemetry, *, capacity: int = 1024):
        from queue import Queue
        from threading import Event, Thread

        self.journal = journal
        self.degraded = Event()
        self._stopping = Event()
        self._pending = Queue(maxsize=capacity)
        self._worker = Thread(target=self._run, name="daedalus-telemetry", daemon=True)
        self._worker.start()

    def record(self, account_id: str, identity: str, logical_id: str,
               operation: str, status: str) -> None:
        from queue import Full

        if self._stopping.is_set():
            self.degraded.set()
            return
        try:
            self._pending.put_nowait((account_id, identity, logical_id, operation, status))
        except Full:
            self.degraded.set()

    def _run(self) -> None:
        from queue import Empty

        while not self._stopping.is_set() or not self._pending.empty():
            try:
                observation = self._pending.get(timeout=0.1)
            except Empty:
                continue
            try:
                self.journal.observe(*observation)
            except (OSError, sqlite3.Error, TelemetryUnavailable, ValueError):
                self.degraded.set()
            finally:
                self._pending.task_done()

    def close(self) -> None:
        self._stopping.set()
        self._worker.join(timeout=0.5)
        if self._worker.is_alive():
            self.degraded.set()
