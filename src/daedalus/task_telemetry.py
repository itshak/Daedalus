"""Private, observational logical task journal; never an execution authority."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import stat
import threading
import time
from contextlib import closing
from pathlib import Path
from uuid import UUID

from daedalus.operation_manifest import ALL_REVIEWED_NAMES, operation_workflow
from daedalus.telemetry_runs import SCHEMA_VERSION, RunJournal, _bounded_metrics, migrate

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


TRANSPORT_OPERATIONS = frozenset({"fillCityWarehouse", "sendResources", "distributeResources",
    "consolidateResources", "resourceTransportManager", "constructionList", "alertLowWine"})
CONSTRUCTION_OPERATIONS = frozenset({"constructionList"})
RECRUITMENT_OPERATIONS = frozenset({"trainArmy"})


def metric_coverage() -> dict[str, object]:
    """Actual registry coverage and explicit evidence limits for each operation."""
    operations = {}
    for name in sorted(ALL_REVIEWED_NAMES):
        managed = operation_workflow(name)["desktop"] == "native"
        metrics = {"receipt_status": {"unit": "state", "evidence": "controller_receipt",
                                     "aggregation": "latest"},
                   "execution_status": {"unit": "state", "evidence": "engine_registration",
                                        "aggregation": "latest"},
                   "run_count": {"unit": "runs", "evidence": "receipt_binding",
                                 "aggregation": "distinct"}} if managed else {}
        boundaries = ["TaskController.start", "ControlledIPCClient.list_managed_tasks"] if managed else []
        if managed:
            metrics.update({
                "observed_run_ms": {"unit": "milliseconds", "evidence": "paired_monotonic_run", "aggregation": "sum"},
                "elapsed_seconds": {"unit": "seconds", "evidence": "complete_consistent_run_boundaries", "aggregation": "span"},
                "observed_active_ms": {"unit": "milliseconds", "evidence": "paired_run_minus_observed_waits", "aggregation": "sum"},
                "inter_run_gap_ms": {"unit": "milliseconds", "evidence": "complete_consistent_run_boundaries", "aggregation": "sum"},
                "observed_disconnected_ms": {"unit": "milliseconds", "evidence": "unavailable_without_verified_disconnect_interval", "aggregation": "none"},
            })
        if name in TRANSPORT_OPERATIONS:
            metrics.update({
                "transport": {"unit": "five_resource_vector_and_shipments",
                    "evidence": "submitted_or_accepted_feedback", "aggregation": "distinct_correlations"},
                "observed_wait_ms": {"unit": "milliseconds", "evidence": "monotonic_paired_wait",
                                     "aggregation": "nonoverlapping_intervals"}})
            boundaries += ["planRoutes.sendGoods", "planRoutes.waitForArrival"]
        if name in {"fillCityWarehouse", "sendResources"}:
            metrics["fixed_transport"] = {"unit": "five_resource_vector_and_shipments",
                "evidence": "authoritative_fixed_transfer_checkpoint", "aggregation": "distinct_chunks"}
            boundaries += ["RecoveryStore.fixed_transfer_telemetry"]
        if name in CONSTRUCTION_OPERATIONS:
            metrics["construction"] = {"unit": "building_levels",
                "evidence": "reviewed_busy_or_observed_level", "aggregation": "distinct_correlations"}
            boundaries += ["constructionList.expandBuilding", "constructionList.waitForConstruction"]
        if name in RECRUITMENT_OPERATIONS:
            metrics["recruitment"] = {"unit": "units_by_id",
                "evidence": "submitted_or_queue_observed", "aggregation": "distinct_correlations"}
            boundaries += ["trainArmy._run_reviewed_training", "trainArmy.waitForTraining"]
        for key, metric in metrics.items():
            metric["denominator"] = None  # No inferred throughput or completion percentage.
            metric["events"] = {
                "receipt_status": ["controller_receipt"],
                "execution_status": ["engine_registration"],
                "run_count": ["receipt_binding"],
                "observed_run_ms": ["run_begin", "run_end"],
                "elapsed_seconds": ["run_begin", "run_end"],
                "observed_active_ms": ["run_begin", "run_end", "wait_enter", "wait_exit"],
                "inter_run_gap_ms": ["run_begin", "run_end"],
                "observed_disconnected_ms": [],
                "transport": ["shipment_submitted", "shipment_accepted", "shipment_rejected"],
                "observed_wait_ms": ["wait_enter", "wait_exit"],
                "fixed_transport": ["authoritative_fixed_transfer_checkpoint"],
                "construction": ["construction_accepted", "construction_observed"],
                "recruitment": ["recruitment_submitted", "recruitment_accepted"],
            }[key]
        operations[name] = {
            "coverage": ("partial_domain" if name in TRANSPORT_OPERATIONS|CONSTRUCTION_OPERATIONS|RECRUITMENT_OPERATIONS else "lifecycle_only") if managed else "unavailable",
            "metrics": metrics, "boundaries": boundaries,
            "domain_metrics": None,  # Availability metadata, not measured values.
            "unavailable_reason": ("unobserved_effects_costs_or_completion" if name in TRANSPORT_OPERATIONS|CONSTRUCTION_OPERATIONS|RECRUITMENT_OPERATIONS
                                   else "no_audited_typed_domain_boundary") if managed else "not_managed_automation",
            "clients": ["web", "desktop"] if managed else [],
        }
    return {"version": SCHEMA_VERSION, "operations": operations}


class TelemetryUnavailable(RuntimeError):
    """The observational journal cannot be used; execution is unaffected."""


class TaskTelemetry(RunJournal):
    """Record reviewed receipts and typed, redacted observations only.

    Execution, delivery and recovery identity are never inferred from receipt
    status. The authoritative ledger remains the only owner of dispatch and
    recovery decisions.
    """

    def __init__(self, path: str | Path, *, detail_days=90, rollup_days=365, event_limit=None):
        if (type(detail_days) is not int or type(rollup_days) is not int
                or not 1 <= detail_days <= rollup_days <= 3650
                or (event_limit is not None and (type(event_limit) is not int or not 1 <= event_limit <= MAX_EVENTS))):
            raise ValueError("Invalid telemetry retention policy")
        self.detail_days = detail_days
        self.rollup_days = rollup_days
        self.event_limit = event_limit
        self.path = Path(path).expanduser()
        self._schema_lock = threading.RLock()

    def _connect(self) -> sqlite3.Connection:
        with self._schema_lock:
            return self._connect_locked()

    def _connect_locked(self) -> sqlite3.Connection:
        directory = self.path.parent
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        if directory.is_symlink() or self.path.is_symlink():
            raise TelemetryUnavailable("Unsafe telemetry path")
        if self.path.exists():
            metadata = self.path.stat()
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                raise TelemetryUnavailable("Unsafe telemetry file")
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
        conn = sqlite3.connect(self.path, timeout=0.2, isolation_level=None)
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
                    migrate(conn)
                    conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            elif version == 1:
                expected = {"logical_tasks", "receipt_events", "sqlite_sequence"}
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if tables != expected:
                    raise TelemetryUnavailable("Existing database is not a v1 telemetry journal")
                self._backup_v1(conn)
                with conn:
                    conn.execute("BEGIN IMMEDIATE")
                    migrate(conn)
                    conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            elif version != SCHEMA_VERSION:
                raise TelemetryUnavailable("Unsupported telemetry version")
            return conn
        except BaseException:
            conn.close()
            raise

    def _backup_v1(self, source):
        backup = self.path.with_name(self.path.name+".v1.bak")
        if backup.is_symlink() or (backup.exists() and (
                not stat.S_ISREG(backup.stat().st_mode) or backup.stat().st_nlink != 1)):
            raise TelemetryUnavailable("Unsafe telemetry backup")
        try:
            fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            if os.name != "nt" and (backup.stat().st_uid != os.getuid() or backup.stat().st_mode & 0o077):
                raise TelemetryUnavailable("Telemetry backup is not private")
            with closing(sqlite3.connect(backup)) as saved:
                if saved.execute("PRAGMA user_version").fetchone()[0] != 1:
                    raise TelemetryUnavailable("Incomplete telemetry migration backup")
            return
        os.close(fd)
        try:
            with closing(sqlite3.connect(backup)) as saved:
                deadline = time.monotonic()+2
                def check_progress(status, remaining, total):
                    if time.monotonic()>deadline:
                        raise TelemetryUnavailable("Telemetry backup timed out")
                source.backup(saved, pages=128, progress=check_progress, sleep=0.01)
        except BaseException:
            backup.unlink(missing_ok=True)
            raise

    @staticmethod
    def _scope(account_id: str, identity: str) -> None:
        if not isinstance(account_id, str) or not _ACCOUNT.fullmatch(account_id):
            raise ValueError("Invalid account scope")
        if not isinstance(identity, str) or not _IDENTITY.fullmatch(identity):
            raise ValueError("Invalid account identity")

    def observe(self, account_id: str, identity: str, logical_id: str,
                operation: str, status: str, *, allow_gap: bool = False) -> bool:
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
            if prior and prior[1] == status:
                return False
            if conn.execute(
                "SELECT 1 FROM receipt_events WHERE account_id=? AND identity=? AND logical_id=? AND status=?",
                (account_id, identity, logical_id, status),
            ).fetchone():
                return False
            if prior and status not in {
                "queued": {"dispatching", "canceled", "rejected"},
                "dispatching": {"started", "rejected", "unconfirmed", "operator_reconciled"},
                "unconfirmed": {"operator_reconciled"},
            }.get(prior[1], set()) and not (allow_gap and prior[1]=="queued"
                    and status in {"started","unconfirmed","operator_reconciled"}):
                raise ValueError("Conflicting or out-of-order receipt observation")
            if conn.execute(
                """SELECT (SELECT count(*) FROM receipt_events WHERE account_id=?)
                    +(SELECT count(*) FROM domain_events WHERE account_id=?)""",
                (account_id, account_id),
            ).fetchone()[0] >= (self.event_limit or MAX_EVENTS):
                raise TelemetryUnavailable("Telemetry quota reached")
            observed = time.time()
            conn.execute(
                "INSERT INTO receipt_events(account_id,identity,logical_id,status,observed_at) VALUES(?,?,?,?,?)",
                (account_id, identity, logical_id, status, observed),
            )
            conn.execute("""INSERT INTO logical_tasks(account_id,identity,logical_id,operation,status,last_observed_at,created_at)
                VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(account_id,identity,logical_id) DO UPDATE SET
                status=excluded.status,last_observed_at=excluded.last_observed_at""",
                (account_id, identity, logical_id, operation, status, observed, observed),
            )
            return True

    def collection(self, account_id: str, identity: str, *,
                   before: int | None = None, limit: int = 50,
                   status: str = "all", operation: str = "all", cursor=None,
                   since=None, until=None) -> dict:
        from daedalus.telemetry_contract import utc_seconds
        from daedalus.telemetry_cursor import decode_cursor, encode_cursor, scope_key

        self._scope(account_id, identity)
        if (type(limit) is not int or not 1 <= limit <= 100
                or (before is not None and (type(before) is not int or not 1 <= before < 2**53))
                or status not in {"all", "active", "waiting", "attention", "history", *STATUSES}
                or operation not in {"all", *ALL_REVIEWED_NAMES}
                or (before is not None and cursor is not None)
                or (since is not None and not utc_seconds(since))
                or (until is not None and not utc_seconds(until))
                or (since is not None and until is not None and since>until)):
            raise ValueError("Invalid telemetry query")
        scope = scope_key(account_id,identity,status,operation,str(since),str(until))
        boundary = decode_cursor(cursor,scope) if cursor is not None else None
        # Scope and pagination are applied in the database, not a client fanout.
        state_sql = """CASE WHEN r.state='running' AND r.gap=0 AND r.updated_at>=?
                AND json_extract(r.projection_json,'$.stage')='waiting' THEN 'waiting'
            WHEN r.state IN ('running','stopping')
                AND r.updated_at>=? THEN 'active'
            WHEN t.status='queued' THEN 'waiting'
            WHEN t.status IN ('unconfirmed','dispatching') OR r.state IN ('unconfirmed','unavailable')
                OR (r.state IN ('running','stopping') AND r.updated_at<?) THEN 'attention'
            WHEN t.status='started' AND (r.state IS NULL OR r.state='started') THEN 'attention'
            ELSE 'history' END"""
        base = """SELECT t.rowid AS cursor,t.logical_id,t.operation,t.status,t.last_observed_at,
            r.state,r.updated_at,r.projection_json,r.gap,"""+state_sql+""" AS category,
            t.created_at AS created_at
            FROM logical_tasks t LEFT JOIN execution_runs r ON r.rowid=(
                SELECT x.rowid FROM execution_runs x WHERE x.account_id=t.account_id AND x.identity=t.identity
                AND x.logical_id=t.logical_id ORDER BY x.created_at DESC,x.run_id DESC LIMIT 1)
            WHERE t.account_id=? AND t.identity=?"""
        args = [time.time()-30, time.time()-30, time.time()-30, account_id, identity]
        filters = ""
        if operation != "all":
            filters += " AND operation=?"
            args.append(operation)
        if since is not None:
            filters += " AND created_at>=?"
            args.append(since)
        if until is not None:
            filters += " AND created_at<=?"
            args.append(until)
        summary_filters, summary_args = filters, list(args)
        if status != "all":
            filters += " AND "+("category" if status in {"active","waiting","attention","history"} else "status")+"=?"
            args.append(status)
        pagination = "cursor<?"
        page_args = [before or 2**53-1]
        if boundary is not None:
            pagination = "(created_at,cursor)<(?,?)"
            page_args = list(boundary[:2])
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM ("+base+") WHERE "+pagination+filters+
                                " ORDER BY created_at DESC,cursor DESC LIMIT ?",
                                [*args[:5], *page_args, *args[5:], limit+1]).fetchall()
            summary = dict(conn.execute("SELECT category,count(*) FROM ("+base+
                                ") WHERE 1=1"+summary_filters+" GROUP BY category", summary_args).fetchall())
        return {"schema_version": SCHEMA_VERSION, "account_id": account_id,
                "completeness": "partial",
                "summary": {k: summary.get(k,0) for k in ("active","waiting","attention","history")},
                "tasks": [{"logical_task_id": row[1], "operation": row[2],
                           "receipt_status": row[3], "last_observed_at": max(row[4],row[6] or 0),
                           "execution_status": (row[5] if row[5] in {"finished","stopped","unavailable"}
                                or (row[5] in {"running","stopping"} and row[9] in {"active","waiting"} and row[6]>=time.time()-30) else None),
                           "category": row[9], "created_at": row[10], "observation_gap": bool(row[8]),
                           "domain_metrics": None, "latest_run_metrics": _safe_metrics(row[7], current=bool(row[6] and row[6]>=time.time()-30 and not row[8]))}
                          for row in rows[:limit]],
                "next_before": rows[limit-1][0] if len(rows) > limit else None,
                "next_cursor": encode_cursor(scope,rows[limit-1][10],rows[limit-1][0])
                    if len(rows)>limit else None}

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
            **self.run_detail(account_id, identity, logical_id),
        }


def _safe_metrics(encoded, *, current=False):
    if not encoded:
        return None
    return _bounded_metrics({k: v for k,v in json.loads(encoded).items() if not k.startswith("_") and (current or k not in {"stage","wait_reason"})}) or None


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
        self.submit("observe", account_id, identity, logical_id, operation, status)

    def submit(self, method, *args):
        from queue import Full

        if self._stopping.is_set():
            self.degraded.set()
            return
        try:
            self._pending.put_nowait((method, args))
        except Full:
            self.degraded.set()

    def _run(self) -> None:
        from queue import Empty

        try:
            self.journal.open_session()
        except (OSError, sqlite3.Error, TelemetryUnavailable, ValueError, TypeError, KeyError):
            self.degraded.set()
        loss_persisted = False
        while not self._stopping.is_set() or not self._pending.empty():
            try:
                method, args = self._pending.get(timeout=0.1)
            except Empty:
                if self.degraded.is_set() and not loss_persisted:
                    try:
                        self.journal.record_loss()
                        loss_persisted = True
                    except (OSError, sqlite3.Error, TelemetryUnavailable, ValueError, TypeError, KeyError):
                        pass
                continue
            try:
                getattr(self.journal, method)(*args)
                if self.degraded.is_set() and not loss_persisted:
                    self.journal.record_loss()
                    loss_persisted = True
            except (OSError, sqlite3.Error, TelemetryUnavailable, ValueError, TypeError, KeyError):
                self.degraded.set()
                try:
                    self.journal.record_loss()
                    loss_persisted = True
                except (OSError, sqlite3.Error, TelemetryUnavailable, ValueError, TypeError, KeyError):
                    pass
            finally:
                self._pending.task_done()
        try:
            self.journal.close_session()
        except (OSError, sqlite3.Error, TelemetryUnavailable, ValueError, TypeError, KeyError):
            self.degraded.set()

    def close(self) -> None:
        self._stopping.set()
        self._worker.join(timeout=0.5)
        if self._worker.is_alive():
            self.degraded.set()
