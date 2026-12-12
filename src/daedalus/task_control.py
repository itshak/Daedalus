"""Opt-in, session-scoped task controller with durable retry suppression.

No login is possible here. The worker must already hold an authenticated
engine session, verified over protected IPC. Every start requires explicit
confirmation and a caller-generated idempotency key.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path
from typing import Any
from uuid import UUID

from daedalus.account_sessions import (
    AccountSessionCoordinator,
    OwnedAccountSession,
    SessionPhase,
)
from daedalus.accounts import Account
from daedalus.engine_ipc import ControlledIPCClient, EngineIPCUnavailable, EngineTaskRejected
from daedalus.engine_registry import inspect_engine
from daedalus.task_telemetry import ReceiptObserver, TaskTelemetry

_REQUEST_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
_SECRET_WORDS = frozenset({
    "password", "token", "cookie", "authkey", "secret", "gf_token",
    "gameforge_token", "email", "session",
})


TRANSPORT_TASKS = {"sendResources", "fillCityWarehouse", "consolidateResources",
                   "resourceTransportManager", "distributeResources", "constructionList",
                   "buyResources", "sellResources", "alertLowWine"}
PRODUCTION_TASKS = {"modifyProduction", "modifyAcademyWorkers", "modifyTempleWorkers"}
# Only server-reviewed tasks with a known deferred preparation path are queued.
QUEUE_TASKS = frozenset({"sendResources", "fillCityWarehouse", "distributeResources",
                         "consolidateResources", "resourceTransportManager"} | PRODUCTION_TASKS)


def queue_lane(task: str) -> str | None:
    if task in TRANSPORT_TASKS:
        return "transport"
    if task in PRODUCTION_TASKS:
        return "production"
    return None


def queue_identity(account: Account) -> str:
    return hashlib.sha256(
        f"{account.id}\0{account.world.casefold()}\0{account.player.casefold()}".encode()
    ).hexdigest()


class TaskUnavailable(RuntimeError):
    """The task cannot run safely through the currently attached engine."""


class TaskRejected(TaskUnavailable):
    """Game task was provably not launched; retry only with new user approval."""

    def __init__(self, reason: str) -> None:
        if reason != "invalid_configuration":
            raise ValueError("Unknown deterministic rejection")
        self.reason = reason
        super().__init__("Invalid automation parameters. Review the fields and try again.")


class TaskPrerequisiteMissing(TaskUnavailable):
    """A known, deterministic nonsecret prerequisite failed before dispatch."""

    def __init__(self, reason: str) -> None:
        if reason not in {"notifications_required", "protected_transport_unavailable", "transport_conflict"}:
            raise ValueError("Unknown task prerequisite")
        self.reason = reason
        super().__init__({
            "notifications_required": "Configure Telegram or Discord notifications before starting this alert",
            "protected_transport_unavailable": "This operation is not supported by the protected cookie worker",
            "transport_conflict": "Another transport task is running on this account. Finish or stop it before starting this operation.",
        }[reason])


class TaskConflict(RuntimeError):
    """A duplicate request ID was reused with different task contents."""


def default_task_ledger_path() -> Path:
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        base = Path(os.environ["LOCALAPPDATA"])
    elif os.environ.get("XDG_STATE_HOME"):
        base = Path(os.environ["XDG_STATE_HOME"])
    else:
        base = Path.home() / ".local" / "state"
    return base / "daedalus" / "task-requests.sqlite3"


def validated_configuration(config: object) -> tuple[dict[str, Any], str]:
    """Validate a small, structured, secret-free engine task configuration."""
    if not isinstance(config, dict):
        raise TypeError("Task configuration must be a JSON object")

    def walk(item: Any, depth: int) -> None:
        if depth > 8:
            raise ValueError("Task configuration is nested too deeply")
        if isinstance(item, dict):
            for key, value in item.items():
                if not isinstance(key, str) or not key or len(key) > 100:
                    raise ValueError("Task config keys must be short strings")
                normalized = re.sub(r"[^a-z0-9]", "", key.casefold())
                if any(word in normalized for word in _SECRET_WORDS):
                    raise ValueError("Authentication data is not permitted in task configuration")
                walk(value, depth + 1)
        elif isinstance(item, list):
            if len(item) > 200:
                raise ValueError("Task configuration contains too many list entries")
            for value in item:
                walk(value, depth + 1)
        elif item is None or type(item) in (str, bool, int, float):
            if isinstance(item, str) and len(item) > 2000:
                raise ValueError("Task configuration string is too long")
        else:
            raise ValueError("Unsupported value type in task configuration")

    walk(config, 0)
    try:
        canonical = json.dumps(config, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (ValueError, TypeError) as exc:
        raise ValueError("Task configuration must contain finite JSON values") from exc
    if len(canonical.encode("utf-8")) > 16 * 1024:
        raise ValueError("Task configuration exceeds 16 KB")
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return config, digest


class TaskLedger:
    """Receipts retain metadata only; queued payloads hold validated reviewed intent."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path).expanduser() if path is not None else default_task_ledger_path()
        self._mutex = threading.RLock()

    def _database(self) -> sqlite3.Connection:
        base = self.path.parent
        base.mkdir(parents=True, exist_ok=True, mode=0o700)
        if base.is_symlink() or self.path.is_symlink():
            raise TaskUnavailable("Task state must not be a symlink")
        if os.name != "nt":
            os.chmod(base, 0o700)
        conn = sqlite3.connect(self.path, timeout=8, isolation_level=None)
        if os.name != "nt":
            os.chmod(self.path, 0o600)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                account_id TEXT NOT NULL,
                request_id TEXT NOT NULL,
                task TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                status TEXT NOT NULL,
                engine_task_id TEXT,
                pid INTEGER,
                created_at REAL,
                updated_at REAL,
                PRIMARY KEY(account_id, request_id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS queued_requests (
                account_id TEXT NOT NULL, request_id TEXT NOT NULL,
                identity TEXT NOT NULL, config_json TEXT NOT NULL,
                lane TEXT NOT NULL, priority INTEGER NOT NULL, PRIMARY KEY(account_id, request_id)
            )
        """)
        # Upgrade existing ledgers without discarding their receipt history.
        # Old timestamps are unknown and must not be fabricated.
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in conn.execute("PRAGMA table_info(requests)")}
            for name in ("created_at", "updated_at"):
                if name not in columns:
                    conn.execute(f"ALTER TABLE requests ADD COLUMN {name} REAL")
        return conn

    def reserve(self, account_id: str, request_id: str, task: str, digest: str, *,
                queued: bool = False) -> tuple[bool, dict[str, object]]:
        with self._mutex, closing(self._database()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            prior = conn.execute(
                "SELECT task, payload_hash, status, engine_task_id, pid FROM requests "
                "WHERE account_id = ? AND request_id = ?",
                (account_id, request_id),
            ).fetchone()
            if prior is not None:
                if prior[0] != task or prior[1] != digest:
                    raise TaskConflict("Request ID already refers to a different task")
                if queued and prior[2] == "queued":
                    deleted = conn.execute(
                        "DELETE FROM queued_requests WHERE account_id=? AND request_id=?",
                        (account_id, request_id),
                    ).rowcount
                    if deleted != 1:
                        raise TaskUnavailable("Queued intent unavailable")
                    conn.execute("UPDATE requests SET status='dispatching',updated_at=? "
                                 "WHERE account_id=? AND request_id=?",
                                 (time.time(), account_id, request_id))
                    return True, {"account_id": account_id, "request_id": request_id,
                                  "task": task, "status": "dispatching", "task_id": None, "pid": None}
                return False, {"account_id": account_id, "request_id": request_id,
                               "task": prior[0], "status": prior[2],
                               "task_id": prior[3], "pid": prior[4]}
            if queued:
                raise TaskUnavailable("Queued receipt unavailable")
            conn.execute(
                "INSERT INTO requests (account_id, request_id, task, payload_hash, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, 'dispatching', ?, ?)",
                (account_id, request_id, task, digest, time.time(), time.time()),
            )
            return True, {"account_id": account_id, "request_id": request_id,
                          "task": task, "status": "dispatching", "task_id": None, "pid": None}

    def enqueue(self, account: Account, request_id: str, task: str, digest: str,
                config: dict, lane: str) -> dict[str, object]:
        with self._mutex, closing(self._database()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if (conn.execute("SELECT count(*) FROM queued_requests WHERE account_id=?",
                             (account.id,)).fetchone()[0] >= 32
                    or conn.execute("SELECT count(*) FROM queued_requests").fetchone()[0] >= 256):
                raise TaskUnavailable("Reviewed queue capacity reached")
            now = time.time()
            conn.execute("INSERT INTO requests(account_id,request_id,task,payload_hash,status,"
                         "created_at,updated_at) VALUES(?,?,?,?,'queued',?,?)",
                         (account.id, request_id, task, digest, now, now))
            priority = conn.execute("SELECT coalesce(max(priority),0)+1 FROM queued_requests "
                                    "WHERE account_id=? AND lane=?", (account.id, lane)).fetchone()[0]
            conn.execute("INSERT INTO queued_requests VALUES(?,?,?,?,?,?)",
                         (account.id, request_id, queue_identity(account),
                          json.dumps(config, sort_keys=True, separators=(",", ":")), lane, priority))
        return {"account_id": account.id, "request_id": request_id, "task": task,
                "status": "queued", "task_id": None, "pid": None}

    def queued(self) -> list[dict[str, object]]:
        with self._mutex, closing(self._database()) as conn:
            rows = conn.execute(
                "SELECT q.account_id,q.request_id,q.identity,q.config_json,q.lane,r.task "
                "FROM queued_requests q JOIN requests r USING(account_id,request_id) "
                "WHERE r.status='queued' ORDER BY q.account_id,q.lane,q.priority LIMIT 256"
            ).fetchall()
        return [dict(zip(("account_id","request_id","identity","config_json","lane","task"), row))
                for row in rows]

    def move_queued(self, account: Account, request_id: str, direction: str) -> None:
        if direction not in {"up", "down"}:
            raise ValueError("Invalid queue direction")
        with self._mutex, closing(self._database()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT lane,priority FROM queued_requests "
                               "WHERE account_id=? AND request_id=? AND identity=?",
                               (account.id, request_id, queue_identity(account))).fetchone()
            if row is None:
                raise ValueError("No waiting request matches this ID")
            lane, priority = row
            comparison, order = ("<", "DESC") if direction == "up" else (">", "ASC")
            neighbor = conn.execute(
                f"SELECT request_id,priority FROM queued_requests WHERE account_id=? "
                f"AND identity=? AND lane=? AND priority {comparison} ? ORDER BY priority {order} LIMIT 1",
                (account.id, queue_identity(account), lane, priority),
            ).fetchone()
            if neighbor is None:
                return
            conn.execute("UPDATE queued_requests SET priority=? WHERE account_id=? AND request_id=?",
                         (neighbor[1], account.id, request_id))
            conn.execute("UPDATE queued_requests SET priority=? WHERE account_id=? AND request_id=?",
                         (priority, account.id, neighbor[0]))

    def cancel_queued(self, account_id: str, request_id: str, *, status: str = "canceled") -> None:
        if status not in {"canceled", "rejected"}:
            raise ValueError("Invalid queue terminal status")
        with self._mutex, closing(self._database()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("UPDATE requests SET status=?,updated_at=? WHERE account_id=? "
                            "AND request_id=? AND status='queued'",
                            (status,time.time(),account_id,request_id)).rowcount != 1:
                raise ValueError("No waiting request matches this ID")
            if conn.execute("DELETE FROM queued_requests WHERE account_id=? AND request_id=?",
                            (account_id, request_id)).rowcount != 1:
                raise TaskUnavailable("Queued intent unavailable")

    def existing(self, account_id: str, request_id: str, task: str,
                 digest: str) -> dict[str, object] | None:
        """Return the original result before new preflight; never replay it."""
        with self._mutex, closing(self._database()) as conn:
            prior = conn.execute(
                "SELECT task, payload_hash, status, engine_task_id, pid FROM requests "
                "WHERE account_id = ? AND request_id = ?", (account_id, request_id),
            ).fetchone()
        if prior is None:
            return None
        if prior[0] != task or prior[1] != digest:
            raise TaskConflict("Request ID already refers to a different task")
        return {"account_id": account_id, "request_id": request_id,
                "task": task, "status": prior[2], "task_id": prior[3], "pid": prior[4]}

    def has_unresolved(self, account_id: str) -> bool:
        """Nonsecret read-only check that never reserves a dispatch."""
        with self._mutex, closing(self._database()) as conn:
            row = conn.execute(
                "SELECT 1 FROM requests WHERE account_id = ? "
                "AND status IN ('dispatching', 'unconfirmed') LIMIT 1", (account_id,),
            ).fetchone()
        return row is not None

    def unresolved_except(self, account_id: str, request_id: str) -> bool:
        with self._mutex, closing(self._database()) as conn:
            row = conn.execute(
                "SELECT 1 FROM requests WHERE account_id = ? AND request_id != ? "
                "AND status IN ('dispatching', 'unconfirmed') LIMIT 1",
                (account_id, request_id),
            ).fetchone()
        return row is not None

    def acknowledge(self, account_id: str, request_id: str) -> None:
        with self._mutex, closing(self._database()) as conn, conn:
            updated = conn.execute(
                "UPDATE requests SET status = 'operator_reconciled', updated_at = ? "
                "WHERE account_id = ? AND request_id = ? "
                "AND status IN ('dispatching', 'unconfirmed')",
                (time.time(), account_id, request_id),
            ).rowcount
            if updated != 1:
                raise ValueError("No unresolved task request matches this ID")

    def finish(
        self, account_id: str, request_id: str, *, status: str,
        task_id: str | None = None, pid: int | None = None,
    ) -> None:
        with self._mutex, closing(self._database()) as conn, conn:
            conn.execute(
                "UPDATE requests SET status = ?, engine_task_id = ?, pid = ?, updated_at = ? "
                "WHERE account_id = ? AND request_id = ?",
                (status, task_id, pid, time.time(), account_id, request_id),
            )

    def entries(self, account_id: str) -> list[dict[str, object]]:
        with self._mutex, closing(self._database()) as conn, conn:
            rows = conn.execute(
                "SELECT request_id, task, status, engine_task_id, pid FROM requests "
                "WHERE account_id = ? ORDER BY rowid DESC LIMIT 100",
                (account_id,),
            ).fetchall()
        return [
            {"account_id": account_id, "request_id": row[0], "task": row[1],
             "status": row[2], "task_id": row[3], "pid": row[4]}
            for row in rows
        ]


    def telemetry_receipts(self, account_id: str, request_ids: list[str]) -> list[dict]:
        if not request_ids or len(request_ids)>256:
            return []
        placeholders = ",".join("?" for _ in request_ids)
        with self._mutex, closing(self._database()) as conn:
            rows = conn.execute("SELECT request_id,task,status,engine_task_id FROM requests "
                                "WHERE account_id=? AND request_id IN ("+placeholders+")",
                                [account_id,*request_ids]).fetchall()
        return [dict(zip(("request_id","task","status","engine_id"),row)) for row in rows]

    def activity(self, account_id: str, *, before: int | None = None,
                 limit: int = 50, status: str = "all") -> dict[str, object]:
        from daedalus.activity_history import ACTIVITY_STATUSES, validate_activity_query

        validate_activity_query(before, limit, status)
        query = ("SELECT rowid, request_id, task, status, created_at, updated_at "
                 "FROM requests WHERE account_id = ?")
        args: list[object] = [account_id]
        if before is not None:
            query += " AND rowid < ?"
            args.append(before)
        if status != "all":
            query += " AND status = ?"
            args.append(status)
        query += " ORDER BY rowid DESC LIMIT ?"
        args.append(limit + 1)
        with self._mutex, closing(self._database()) as conn:
            rows = conn.execute(query, args).fetchall()
        # Only reviewed metadata is projected; never a config, payload hash,
        # process environment, arbitrary message or raw log text.
        events = [{"request_id": row[1], "task": row[2], "status": row[3],
                   "created_at": row[4], "updated_at": row[5]}
                  for row in rows[:limit] if row[3] in ACTIVITY_STATUSES]
        return {"account_id": account_id, "events": events,
                "next_before": rows[limit-1][0] if len(rows) > limit else None}


class TaskController:
    """One local owner per account with conservative, nonreplaying task dispatch."""

    def __init__(
        self,
        accounts: Sequence[Account],
        coordinator: AccountSessionCoordinator,
        ipc_client: ControlledIPCClient,
        *,
        ledger_path: str | Path | None = None,
        active_validation: bool = False,
        recovery_store: Any | None = None,
        telemetry_path: str | Path | None = None,
        telemetry_detail_days: int = 90,
        telemetry_rollup_days: int = 365,
        telemetry_event_limit: int = 100_000,
    ) -> None:
        self._active_validation = active_validation
        self._recovery_store = recovery_store
        self._accounts = {a.id: a for a in accounts}
        if not coordinator.matches_accounts(accounts):
            raise ValueError("Account coordinator and task controller must use identical accounts")
        self._coordinator = coordinator
        self._ipc = ipc_client
        self._ledger = TaskLedger(ledger_path)
        self._owned: dict[str, OwnedAccountSession] = {}
        self._adopted: set[OwnedAccountSession] = set()
        self._queue_stop = threading.Event()
        self._queue_thread: threading.Thread | None = None
        self._mutex = threading.RLock()
        self._supported = {
            capability.name for capability in inspect_engine()
            if capability.kind == "background_task"
        }

        if telemetry_path is not None and Path(telemetry_path).resolve() == self._ledger.path.resolve():
            raise ValueError("Telemetry must use a separate database")
        if (telemetry_path is not None and recovery_store is not None
                and hasattr(recovery_store, "path")
                and Path(telemetry_path).resolve() == Path(recovery_store.path).resolve()):
            raise ValueError("Telemetry must not use the recovery database")
        self._telemetry = (ReceiptObserver(TaskTelemetry(telemetry_path,detail_days=telemetry_detail_days,
                rollup_days=telemetry_rollup_days,event_limit=telemetry_event_limit))
                           if telemetry_path is not None else None)
        self._telemetry_stop = threading.Event()
        self._telemetry_thread = None

    @property
    def telemetry_enabled(self) -> bool:
        return self._telemetry is not None

    def _observe_receipt(self, account: Account, request_id: str, task: str,
                         status: str, *, manual: bool = True) -> None:
        # Recovery requests need an authoritative desired-job binding before
        # they can be attached. Never invent a fresh logical task for a resume.
        if self._telemetry is not None and manual:
            self._telemetry.record(account.id, queue_identity(account), request_id, task, status)

    def _telemetry_submit(self, method, account, *args):
        if self._telemetry is not None:
            self._telemetry.submit(method, account.id, queue_identity(account), *args)

    def observe_recovery_receipt(self, account, job_id, epoch, request_id, state, task_id=None):
        if self._telemetry is None or self._recovery_store is None:
            return
        # Queue the authority check itself; a locked recovery database cannot
        # delay the recovery supervisor's next gameplay dispatch.
        self._telemetry.submit("verify_recovery", self._recovery_store, account,
                               queue_identity(account), job_id, epoch, request_id, state, task_id)

    def _reconcile_telemetry_receipts(self, account, journal):
        scope = (account.id,queue_identity(account))
        for row in self._ledger.queued():
            if row["account_id"] != account.id or row["identity"] != scope[1]:
                continue
            journal.observe(*scope,row["request_id"],row["task"],"queued")
            journal.configure(*scope,row["request_id"],row["task"],json.loads(row["config_json"]))
        known = journal.pending_receipts(*scope)
        for row in self._ledger.telemetry_receipts(account.id, known):
            journal.reconcile_receipt(*scope,row["request_id"],row["task"],row["status"],row["engine_id"])

    def _scan_telemetry(self):
        """Only managed IPC registry/ring reads; never poll the game or launch work."""
        observer = self._telemetry
        if observer is None:
            return
        journal = observer.journal
        if observer._pending.unfinished_tasks:
            return
        for account in self._accounts.values():
            registrations = []
            if self._telemetry_stop.is_set():
                break
            if not account.enabled:
                continue
            scope = (account.id, queue_identity(account))
            try:
                self._reconcile_telemetry_receipts(account,journal)
                registrations = journal.registrations(*scope)
                if not registrations:
                    journal.prune(*scope)
                    continue
                rows = {r["task_id"]: r["status"] for r in self._ipc.list_managed_tasks(account)}
                for engine_id, run_id, after in registrations:
                    if self._telemetry_stop.is_set():
                        break
                    state = rows.get(engine_id)
                    if state is None:
                        journal.observe_engine(*scope, engine_id, "unavailable")
                        journal.mark_run_gap(*scope, run_id)
                        continue
                    read = getattr(self._ipc, "task_telemetry", None)
                    if callable(read):
                        try:
                            page = read(account, engine_id, after)
                            for event in page["events"]:
                                journal.record_domain(*scope, run_id, event)
                            if page["gap"] or not page["available"]:
                                journal.mark_run_gap(*scope, run_id)
                            if page["next_after"] > after:
                                journal.advance_cursor(*scope, run_id, page["next_after"])
                            if page["next_after"] < page["latest_seq"]:
                                # Drain the final page before retiring terminal registrations.
                                continue
                        except (EngineIPCUnavailable, OSError, ValueError, sqlite3.Error):
                            journal.mark_run_gap(*scope, run_id)
                            # A transient IPC error must not discard unread final
                            # observations. Retry observation only, never gameplay.
                            journal.observe_engine(*scope, engine_id, "unavailable")
                            continue
                    else:
                        journal.mark_run_gap(*scope, run_id)
                    journal.observe_engine(*scope, engine_id, state)
                journal.prune(*scope)
            except (EngineIPCUnavailable, OSError, ValueError, sqlite3.Error, RuntimeError):
                observer.degraded.set()
                try:
                    journal.record_loss()
                    for engine_id, run_id, _after in registrations:
                        journal.observe_engine(*scope, engine_id, "unavailable")
                        journal.mark_run_gap(*scope, run_id)
                except (OSError, ValueError, sqlite3.Error, RuntimeError):
                    pass

    def _start_telemetry_scan(self):
        if self._telemetry is None or self._telemetry_thread is not None:
            return
        self._telemetry_stop.clear()

        def scan():
            while not self._telemetry_stop.wait(5):
                self._scan_telemetry()

        self._telemetry_thread = threading.Thread(target=scan, name="daedalus-telemetry-scan", daemon=True)
        self._telemetry_thread.start()

    def logical_tasks(self, account_id: str, *, logical_id: str | None = None,
                      before: int | None = None, limit: int = 50,
                      status: str = "all", operation: str = "all", cursor=None,
                      since=None, until=None, events=False) -> dict:
        account = self._accounts[account_id]
        if self._telemetry is None:
            raise TaskUnavailable("Task telemetry is disabled")
        observer = self._telemetry
        if events:
            return observer.journal.event_page(account.id,queue_identity(account),logical_id,
                                               cursor=cursor,limit=limit)
        if logical_id is None:
            page = observer.journal.collection(account.id, queue_identity(account),
                                               before=before, limit=limit, status=status, operation=operation,
                                               cursor=cursor,since=since,until=until)
        else:
            page = observer.journal.detail(account.id, queue_identity(account), logical_id,
                                           before=before, limit=limit)
        # Ordering remains a projection of the current scheduler, never a
        # second queue. A receipt alone cannot prove execution is running.
        queued = self.queue_status(account_id)["entries"]
        positions = {}
        lane_counts = {}
        for entry in queued:
            lane = entry["lane"]
            lane_counts[lane] = lane_counts.get(lane, 0)+1
            positions[entry["request_id"]] = {"lane": lane, "position": lane_counts[lane]}
        if logical_id is None:
            for row in page["tasks"]:
                row["queue"] = positions.get(row["logical_task_id"])
        else:
            page["queue"] = positions.get(logical_id)
            if (self._recovery_store is not None
                    and page["operation"] in {"sendResources", "fillCityWarehouse"}):
                try:
                    fixed = self._recovery_store.fixed_transfer_telemetry(account, logical_id)
                    if fixed is not None:
                        page["domain_metrics"] = {**(page["domain_metrics"] or {}),
                                                  "fixed_transport": fixed}
                except (ValueError, OSError, sqlite3.Error):
                    page["observation_gap"] = True
        return {**page, "account_id": account_id, "generated_at": time.time(),
                "observation_degraded": observer.degraded.is_set() or observer.journal.has_loss()}

    def _account(self, account_id: str) -> Account:
        account = self._accounts.get(account_id)
        if account is None:
            raise KeyError("Account not found")
        if not account.enabled:
            raise TaskUnavailable("Account is disabled")
        return account

    def _is_validated(self, account: Account) -> bool:
        if self._coordinator.upstream.status(account.world)["suspended"]:
            raise TaskUnavailable("Upstream activity suspended")
        if self._active_validation:
            # Requires the extended Daedalus IPC action: an actual read-only
            # game world GET with no loginLink or session restoration.
            return self._ipc.validate_account(account)
        return self._ipc.has_account(account)

    def _lease(self, account: Account) -> tuple[OwnedAccountSession, bool]:
        if self._coordinator.upstream.status(account.world)["suspended"]:
            raise TaskUnavailable("Upstream activity suspended")
        owned = self._owned.get(account.id)
        if owned is not None and owned.phase is SessionPhase.CLOSED:
            self._owned.pop(account.id, None)
            self._adopted.discard(owned)
            owned = None
        if owned is not None:
            if owned.phase is not SessionPhase.AUTHENTICATED:
                raise TaskUnavailable("Account needs explicit session recovery")
            if self._active_validation and not self._is_validated(account):
                owned.transition(SessionPhase.NEEDS_ASSISTANCE)
                raise TaskUnavailable("Existing game session requires assistance")
            return owned, False
        # Browser-cookie workers already hold the authoritative local lease.
        # Do not acquire a competing lock or trust a remote identity alone.
        existing = self._coordinator.active_lease(account.id)
        if existing is not None:
            self.adopt_verified_saved_worker(account.id, existing)
            return existing, False
        owned = self._coordinator.acquire(account.id)
        try:
            if not self._is_validated(account):
                raise TaskUnavailable("No verified already-authenticated IkaBot session")
            owned.transition(SessionPhase.AUTHENTICATED)
            self._owned[account.id] = owned
            return owned, True
        except BaseException:
            owned.close()
            raise

    def adopt_verified_saved_worker(
        self, account_id: str, lease: OwnedAccountSession,
    ) -> None:
        """Share the same lease held by an explicitly restored local worker.

        Never treat an arbitrary lease or an IPC identity claim as evidence
        of ownership. The same in-process coordinator must own the exact
        authenticated account and the protected IPC must confirm the worker.
        """
        with self._mutex:
            account = self._account(account_id)
            previous = self._owned.get(account_id)
            if previous is not None and previous.phase is SessionPhase.CLOSED:
                self._owned.pop(account_id, None)
                self._adopted.discard(previous)
            if (
                lease.account != account
                or lease._coordinator is not self._coordinator
                or self._coordinator.active_lease(account_id) is not lease
                or lease.phase is not SessionPhase.AUTHENTICATED
                or account_id in self._owned
            ):
                raise TaskUnavailable("Worker lease is not a verified local account owner")
            if not self._is_validated(account):
                raise TaskUnavailable("Restored session does not match protected engine IPC")
            if (self._coordinator.active_lease(account_id) is not lease
                    or lease.phase is not SessionPhase.AUTHENTICATED):
                raise TaskUnavailable("Worker lease changed during verification")
            self._owned[account_id] = lease
            self._adopted.add(lease)

    def observe_existing(self, account_id: str, *, confirmed: bool) -> dict[str, str]:
        """Explicitly attach to a verified existing worker; never create a login."""
        if confirmed is not True:
            raise ValueError("Explicit monitoring confirmation is required")
        account = self._account(account_id)
        with self._mutex:
            owned = self._owned.get(account.id)
            if owned is not None and owned.phase is SessionPhase.PAUSED:
                if not self._is_validated(account):
                    raise TaskUnavailable("Existing session has not been revalidated")
                owned.transition(SessionPhase.VALIDATING_SESSION)
                owned.transition(SessionPhase.AUTHENTICATED)
            else:
                self._lease(account)
            return {"account_id": account.id, "status": "monitoring_existing_session"}

    def owned_sessions(self) -> tuple[OwnedAccountSession, ...]:
        """Immutable snapshot for the opt-in trusted monitor; no IPC request."""
        with self._mutex:
            return tuple(lease for lease in self._owned.values()
                         if lease.phase is not SessionPhase.CLOSED)

    def _execution_conflict(self, account: Account, task: str) -> bool:
        lane = queue_lane(task)
        if lane is None:
            return False
        active = {row.get("task") for row in self._ipc.list_managed_tasks(account)
                  if row.get("status") in {"running", "stopping"}}
        if "vacationMode" in active:
            return True
        if lane == "transport":
            # Preserve the upstream worker's existing warehouse exclusion.
            # Ordinary compatible transport and monitoring tasks need not wait.
            return "fillCityWarehouse" in active or (
                task == "fillCityWarehouse" and bool(active & TRANSPORT_TASKS))
        return bool(active & PRODUCTION_TASKS)

    def preflight(self, account_id: str, task: str) -> dict[str, object]:
        """Never reserve a dispatch; conflict is queueable for reviewed tasks."""
        if task not in self._supported:
            raise ValueError("Unsupported engine task")
        account = self._account(account_id)
        if self._coordinator.upstream.status(account.world)["suspended"]:
            return {"account_id": account_id, "ready": False, "reason": "upstream_suspended",
                    "unresolved_request": self._ledger.has_unresolved(account_id)}
        result = self._ipc.preflight_task(account, task)
        if result["ready"] and queue_lane(task) and (
                self._execution_conflict(account, task)
                or any(row["account_id"] == account_id and row["lane"] == queue_lane(task)
                       for row in self._ledger.queued())):
            result = {**result, "ready": task in QUEUE_TASKS,
                      "reason": "queued_conflict" if task in QUEUE_TASKS else "transport_conflict"}
        return {"account_id": account_id, **result,
                "unresolved_request": self._ledger.has_unresolved(account_id) or (
                    self._recovery_store is not None and self._recovery_store.production_blocked(account))}

    def queue_status(self, account_id: str) -> dict:
        account = self._accounts.get(account_id)
        if account is None:
            raise KeyError("Account not found")
        with self._mutex:
            rows = [row for row in self._ledger.queued()
                    if row["account_id"] == account_id and row["identity"] == queue_identity(account)]
            return {"account_id": account_id, "entries": [
                {"request_id": row["request_id"], "task": row["task"], "lane": row["lane"]}
                for row in rows
            ]}

    def move_queued(self, account_id: str, request_id: str, *, direction: str, confirmed: bool) -> dict:
        if confirmed is not True or not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id):
            raise ValueError("Explicit queue ordering required")
        account = self._account(account_id)
        with self._mutex:
            self._ledger.move_queued(account, request_id, direction)
        return self.queue_status(account_id)

    def cancel_queued(self, account_id: str, request_id: str, *, confirmed: bool) -> dict:
        if confirmed is not True or account_id not in self._accounts:
            raise ValueError("Explicit queued request cancellation required")
        if not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id):
            raise ValueError("Invalid queued request ID")
        with self._mutex:
            account = self._accounts[account_id]
            queued = next((row for row in self._ledger.queued()
                           if row["account_id"] == account_id and row["request_id"] == request_id
                           and row["identity"] == queue_identity(account)), None)
            if queued is None:
                raise ValueError("Queued request unavailable")
            self._ledger.cancel_queued(account_id, request_id)
            self._observe_receipt(account, request_id, queued["task"], "canceled")
        return {"account_id": account_id, "request_id": request_id, "status": "canceled"}

    def queue_tick(self) -> None:
        """Bounded scheduler pass; never retries a dispatching/uncertain receipt."""
        handled = set()
        for row in self._ledger.queued():
            if self._queue_stop.is_set():
                break
            aid, rid, task = row["account_id"], row["request_id"], row["task"]
            key = (aid, row["lane"])
            if key in handled:
                continue
            handled.add(key)
            with self._mutex:
                # Re-read under the same lock as cancellation and dispatch.
                head = next((q for q in self._ledger.queued()
                             if q["account_id"] == aid and q["lane"] == row["lane"]), None)
                if head is None or head["request_id"] != rid:
                    continue
                account = self._accounts.get(aid)
                if (account is None or queue_identity(account) != row["identity"]
                        or task not in QUEUE_TASKS or queue_lane(task) != row["lane"]):
                    self._ledger.cancel_queued(aid, rid, status="rejected")
                    if self._telemetry is not None:
                        # Use the originally bound identity, not the reconfigured account.
                        self._telemetry.submit("observe", aid, row["identity"], rid, task, "rejected")
                    continue
                if self._coordinator.upstream.status(account.world)["suspended"]:
                    self._ledger.cancel_queued(aid, rid, status="canceled")
                    self._observe_receipt(account, rid, task, "canceled")
                    continue
                if not account.enabled or self._ledger.has_unresolved(aid):
                    continue
                try:
                    if self._recovery_store is not None:
                        policy = self._recovery_store.policy(account)
                        if policy["pause_indefinite"] or (policy["pause_until"] is not None
                                                         and policy["pause_until"] > time.time()):
                            continue
                        if (self._recovery_store.production_blocked(account)
                                or (row["lane"] == "transport" and
                                    self._recovery_store.warehouse_transport_uncertain(account))):
                            continue
                    if not self._ipc.has_account(account) or self._execution_conflict(account, task):
                        continue
                    config = json.loads(row["config_json"])
                    self.start(aid, task, config, rid, confirmed=True, _queued=True)
                except (TaskRejected, ValueError, TypeError, TaskConflict):
                    # Reject only if the request is still queued (no mutation
                    # could have been submitted). Dispatch failures keep their
                    # original durable receipt and uncertainty fence.
                    try:
                        self._ledger.cancel_queued(aid, rid, status="rejected")
                        self._observe_receipt(account, rid, task, "rejected")
                    except ValueError:
                        pass
                except Exception:  # noqa: BLE001, S112 - one disconnected account must not block other lanes
                    continue

    def start_queue(self) -> None:
        if self._queue_thread is not None:
            return
        self._queue_stop.clear()

        def run():
            while not self._queue_stop.wait(5):
                try:
                    self.queue_tick()
                except (OSError, sqlite3.Error, TaskUnavailable):
                    continue
        self._queue_thread = threading.Thread(target=run, name="daedalus-queue", daemon=True)
        self._queue_thread.start()
        self._start_telemetry_scan()

    def stop_queue(self) -> None:
        self._telemetry_stop.set()
        if self._telemetry_thread is not None:
            self._telemetry_thread.join(timeout=1)
            if not self._telemetry_thread.is_alive():
                self._telemetry_thread = None
        self._queue_stop.set()
        if self._queue_thread is not None:
            self._queue_thread.join()
            self._queue_thread = None

    def start(
        self, account_id: str, task: str, config: object,
        request_id: str, *, confirmed: bool, track_desired: bool = True,
        queue_reviewed: bool = False, _queued: bool = False,
    ) -> dict[str, object]:
        if not confirmed:
            raise ValueError("Explicit game task confirmation is required")
        if (
            not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id)
            or UUID(request_id).version != 4
        ):
            raise ValueError("A valid UUID request_id is required for idempotency")
        if task not in self._supported:
            raise ValueError("Unsupported engine task")
        clean, _ = validated_configuration(config)
        clean = dict(clean)
        approved = json.loads(json.dumps(clean, allow_nan=False))
        if task == "research" and "study_choice" in clean:
            from daedalus.research_choices import validate_study_choice

            if set(clean) != {"study_choice"}:
                raise ValueError("Study and experiments must be reviewed separately")
            clean["study_choice"] = validate_study_choice(clean["study_choice"])
        if task == "tavernManager" and "fixed_servings" in clean:
            from daedalus.tavern_choices import validate_fixed_tavern

            if set(clean) != {"run_hours", "fixed_servings"} or type(clean["run_hours"]) is not int or clean["run_hours"] != 0:
                raise ValueError("Fixed tavern servings must be a separate one-time operation")
            validate_fixed_tavern(clean["fixed_servings"])
        if task == "searchForIslandSpaces":
            # Managed clients select reviewed coordinates, never arbitrary island IDs.
            islands = clean.get("islandList", [])
            if (not isinstance(islands, list) or len(islands) > 100
                    or any(not isinstance(x, str) or not re.fullmatch(
                        r"(?:[1-9][0-9]?|100):(?:[1-9][0-9]?|100)", x) for x in islands)
                    or len(set(islands)) != len(islands)):
                raise ValueError("Choose verified island coordinates")
        if task == "dumpWorld" and "managed_report_id" in clean:
            raise ValueError("Map report identity is server-owned")
        is_production = task == "modifyProduction" and "production_plans" in clean
        if is_production:
            if (set(clean) != {"production_plans"} or not track_desired
                    or self._recovery_store is None):
                raise ValueError("Production requires a protected, reviewed journal")
            clean["production_run_id"] = request_id
        is_fixed = False
        if task in ("sendResources", "fillCityWarehouse") and self._recovery_store is not None:
            from daedalus.recovery_reconcile import checkpoint_intent
            if track_desired:
                if "transfer_id" in clean:
                    raise ValueError("Fixed transfer journal key is server-owned")
                if checkpoint_intent(task, clean) is not None:
                    clean["transfer_id"] = request_id
                    is_fixed = True
            else:
                is_fixed = "transfer_id" in clean
        clean, digest = validated_configuration(clean)
        account = self._account(account_id)
        with self._mutex:
            if self._ledger.unresolved_except(account.id, request_id):
                raise TaskUnavailable("An earlier task dispatch is unresolved; reconcile before restarting")
            existing = self._ledger.existing(account.id, request_id, task, digest)
            if existing is not None and not (_queued and existing["status"] == "queued"):
                return existing
            if _queued and existing is None:
                raise TaskUnavailable("Queued receipt unavailable")
            if self._coordinator.upstream.status(account.world)["suspended"]:
                raise TaskUnavailable("Upstream activity suspended")
            if self._recovery_store is not None and self._recovery_store.production_blocked(account):
                raise TaskUnavailable("Earlier production requires reconciliation")
            lane = queue_lane(task)
            conflict = lane is not None and self._execution_conflict(account, task)
            waiting = lane is not None and any(
                r["account_id"] == account.id and r["lane"] == lane
                for r in self._ledger.queued())
            if conflict or (waiting and not _queued and track_desired):
                if queue_reviewed and task in QUEUE_TASKS and track_desired and not _queued:
                    prereq = self._ipc.preflight_task(account, task)
                    if not prereq["ready"]:
                        raise TaskPrerequisiteMissing(prereq["reason"])
                    self._lease(account)
                    receipt = self._ledger.enqueue(account, request_id, task, digest, approved, lane)
                    self._observe_receipt(account, request_id, task, "queued")
                    self._telemetry_submit("configure", account, request_id, task, approved)
                    return receipt
                raise TaskPrerequisiteMissing("transport_conflict")
            if task in TRANSPORT_TASKS and self._recovery_store is not None:
                self._recovery_store.settle_warehouse_jobs(account)
                if (_queued or not track_desired) and self._recovery_store.warehouse_transport_uncertain(account):
                    raise TaskUnavailable("Uncertain warehouse cargo requires reconciliation")
                if _queued and any(
                        job["restart_class"] == "warehouse_fill"
                        and job["desired_state"] in {"running", "dispatching", "review"}
                        for job in self._recovery_store.desired(account)):
                    raise TaskUnavailable("Earlier warehouse cargo awaits recovery or reconciliation")
            if task == "vacationMode":
                if self._recovery_store is not None and self._recovery_store.policy(account)["enabled"]:
                    raise TaskUnavailable("Disable automatic recovery before activating vacation mode")
                if any(row.get("status") in {"running", "stopping"}
                       for row in self._ipc.list_managed_tasks(account)):
                    raise TaskUnavailable("Stop all account jobs before activating vacation mode")
            # Preflight happens BEFORE durable dispatch reservation. A known
            # prerequisite failure is not an uncertain in-game launch.
            # Unknown/unavailable preflight also refuses dispatch, fail closed.
            prereq = self._ipc.preflight_task(account, task)
            if not prereq["ready"]:
                raise TaskPrerequisiteMissing(prereq["reason"])
            # Lease validation cannot submit a game task. Reject before reserving
            # a dispatch so a local ownership failure cannot become unconfirmed.
            self._lease(account)
            if _queued:
                fresh, receipt = self._ledger.reserve(account.id, request_id, task, digest, queued=True)
                if not fresh:
                    return receipt
                self._observe_receipt(account, request_id, task, "dispatching")
                self._telemetry_submit("configure", account, request_id, task, approved)
                self._telemetry_submit("bind_run", account, request_id, request_id, "dispatching")
            if is_production:
                try:
                    self._recovery_store.prepare_production(account, request_id, clean["production_plans"])
                except (ValueError, OSError, sqlite3.Error) as exc:
                    if _queued:
                        self._ledger.finish(account.id, request_id, status="rejected")
                        self._observe_receipt(account, request_id, task, "rejected")
                        self._telemetry_submit("bind_run", account, request_id, request_id, "rejected")
                    raise TaskUnavailable("Unable to persist production review") from exc
            if is_fixed and track_desired:
                # Record the immutable original intent before engine dispatch.
                try:
                    self._recovery_store.prepare_fixed_transfer(account, clean, task=task)
                except (ValueError, OSError, sqlite3.Error) as exc:
                    if _queued:
                        self._ledger.finish(account.id, request_id, status="rejected")
                        self._observe_receipt(account, request_id, task, "rejected")
                        self._telemetry_submit("bind_run", account, request_id, request_id, "rejected")
                    raise TaskUnavailable("Unable to persist fixed transfer intent") from exc
            if not _queued:
                fresh, receipt = self._ledger.reserve(account.id, request_id, task, digest)
            if not fresh:
                # Never dispatch again after an ambiguous failure or controller restart.
                return receipt
            if not _queued:
                self._observe_receipt(account, request_id, task, "dispatching", manual=track_desired)
                if track_desired:
                    self._telemetry_submit("configure", account, request_id, task, approved)
                    self._telemetry_submit("bind_run", account, request_id, request_id, "dispatching")
            try:
                started = self._ipc.start_managed_task(account, task, clean, request_id,
                    **({"telemetry": True} if self._telemetry is not None else {}))
            except EngineTaskRejected as exc:
                # This specific typed IPC reply proves there was no process
                # start. Do not block a corrected future request.
                self._ledger.finish(account.id, request_id, status="rejected")
                self._observe_receipt(account, request_id, task, "rejected", manual=track_desired)
                if track_desired:
                    self._telemetry_submit("bind_run", account, request_id, request_id, "rejected")
                if is_fixed and track_desired:
                    self._recovery_store.finish_fixed_transfer(
                        account, request_id, status="rejected",
                    )
                if is_production:
                    self._recovery_store.reject_production(account, request_id)
                if exc.reason in {"notifications_required", "protected_transport_unavailable"}:
                    raise TaskPrerequisiteMissing(exc.reason) from exc
                raise TaskRejected(exc.reason) from exc
            except BaseException:
                # Unknown IPC results could have started a real game operation.
                self._ledger.finish(account.id, request_id, status="unconfirmed")
                self._observe_receipt(account, request_id, task, "unconfirmed", manual=track_desired)
                if track_desired:
                    self._telemetry_submit("bind_run", account, request_id, request_id, "unconfirmed")
                if is_fixed and track_desired:
                    self._recovery_store.finish_fixed_transfer(
                        account, request_id, status="unconfirmed",
                    )
                raise
            self._ledger.finish(
                account.id, request_id, status="started",
                task_id=str(started["task_id"]), pid=int(started["pid"]),
            )
            self._observe_receipt(account, request_id, task, "started", manual=track_desired)
            receipt = {"account_id": account.id, "request_id": request_id,
                       "task": task, "status": "started",
                       "task_id": started["task_id"], "pid": started["pid"]}
            if track_desired and self._recovery_store is not None and task != "vacationMode" and not is_production:
                try:
                    if is_fixed:
                        self._recovery_store.finish_fixed_transfer(
                            account, request_id, status="started",
                            task_id=str(started["task_id"]),
                        )
                        receipt["desired_job_id"] = request_id
                    else:
                        receipt["desired_job_id"] = self._recovery_store.capture_started(
                            account, task, clean, str(started["task_id"]),
                        )
                except (OSError, ValueError, sqlite3.Error):
                    # The task did start; losing its optional recovery journal
                    # must never misreport the engine dispatch as unconfirmed.
                    receipt["recovery_tracking"] = "unavailable"
            if track_desired:
                self._telemetry_submit("bind_run", account, request_id, request_id, "started",
                                       str(started["task_id"]), receipt.get("desired_job_id"))
            return receipt

    def activity(self, account_id: str, *, before: int | None = None,
                 limit: int = 50, status: str = "all") -> dict[str, object]:
        # Durable history is available even when the configured account is
        # disabled or its session worker has gone offline.
        if account_id not in self._accounts:
            raise KeyError("Account not found")
        return self._ledger.activity(account_id, before=before, limit=limit, status=status)

    def list_tasks(self, account_id: str) -> dict[str, object]:
        account = self._account(account_id)
        with self._mutex:
            suspended = self._coordinator.upstream.status(account.world)["suspended"]
            # Do not infer completion from an unavailable worker or contact it
            # while suspended. Durable receipts remain readable locally.
            active = [] if suspended else self._ipc.list_managed_tasks(account)
            if not suspended and self._recovery_store is not None and not any(
                    row.get("task") == "fillCityWarehouse" and row.get("status") in ("running", "stopping")
                    for row in active):
                self._recovery_store.settle_warehouse_jobs(account)
            return {"account_id": account.id,
                    "engine_tasks": active,
                    "engine_tasks_status": "unavailable" if suspended else "observed",
                    "requests": self._ledger.entries(account.id),
                    "queue_entries": self.queue_status(account.id)["entries"],
                    **({"production_runs": self._recovery_store.production_progress(account)}
                       if self._recovery_store is not None else {})}

    def stop(self, account_id: str, task_id: str) -> dict[str, object]:
        account = self._account(account_id)
        with self._mutex:
            # User's stop intention wins even during a rotation grace period:
            # never restart this task later if the IPC stop was interrupted.
            if self._recovery_store is not None:
                try:
                    self._recovery_store.stop_task(account, task_id)
                except (OSError, ValueError, sqlite3.Error) as exc:
                    raise TaskUnavailable("Unable to persist desired task stop") from exc
            self._lease(account)
            result = self._ipc.stop_managed_task(account, task_id)
            # The scanner drains final observations before recording a terminal state.
            return {"account_id": account.id, **result}

    def _production_observations(self, account, run_id):
        if self._recovery_store is None:
            raise TaskUnavailable("Production journal unavailable")
        if self._ledger.has_unresolved(account.id):
            raise TaskUnavailable("Reconcile the uncertain task launch before reviewing its allocations")
        self._lease(account)
        if any(row.get("task") == "modifyProduction" and row.get("status") in {"running", "stopping"}
               for row in self._ipc.list_managed_tasks(account)):
            raise TaskUnavailable("Stop the production worker before reconciliation")
        plans = self._recovery_store.production_intent(account, run_id)
        observations = []
        for plan in plans:
            inv = self._ipc.production_inventory(account, plan["city_id"])
            if (inv["city_id"] != plan["city_id"] or inv["island_id"] != plan["island_id"]
                    or inv["luxury"] != plan["luxury"]):
                raise TaskUnavailable("Production city identity changed")
            counts = {}
            for kind in ("resource", "tradegood"):
                site = inv["sites"][kind]
                if site["available"] is not True or type(site["current"]) is not int:
                    raise TaskUnavailable("Current allocations cannot be verified")
                counts[kind] = site["current"]
            observations.append({"city_id": inv["city_id"], "city_name": inv["city_name"],
                                 "island_id": inv["island_id"], "luxury": inv["luxury"], **counts})
        return observations

    def production_reconciliation(self, account_id: str, run_id: str, *, reviewed=None):
        if not isinstance(run_id, str) or not _REQUEST_ID.fullmatch(run_id) or UUID(run_id).version != 4:
            raise ValueError("Invalid production run ID")
        account = self._account(account_id)
        with self._mutex:
            observations = self._production_observations(account, run_id)
            if reviewed is not None:
                if reviewed != observations:
                    raise ValueError("Production reconciliation review is stale")
                self._recovery_store.reconcile_production(account, run_id, observations)
            return {"account_id": account.id, "run_id": run_id, "observations": observations,
                    "status": "reconciled" if reviewed is not None else "review"}

    def acknowledge_uncertain_request(
        self, account_id: str, request_id: str, *, confirmed: bool,
    ) -> dict[str, str]:
        """User asserts they inspected engine/game state; no automatic redispatch."""
        if not confirmed:
            raise ValueError("Explicit manual reconciliation confirmation required")
        if (
            not isinstance(request_id, str) or not _REQUEST_ID.fullmatch(request_id)
            or UUID(request_id).version != 4
        ):
            raise ValueError("A valid request ID is required")
        account = self._account(account_id)
        self._ledger.acknowledge(account.id, request_id)
        self._telemetry_submit("acknowledge", account, request_id)
        return {"account_id": account.id, "request_id": request_id,
                "status": "operator_reconciled"}

    def close(self) -> None:
        """Release controller leases on shutdown (engine task state persists separately)."""
        self.stop_queue()
        self._telemetry_stop.set()
        if self._telemetry_thread is not None:
            self._telemetry_thread.join(timeout=1)
        if self._telemetry is not None:
            self._telemetry.close()
        with self._mutex:
            for owned in self._owned.values():
                if owned not in self._adopted:
                    owned.close()
            self._owned.clear()
            self._adopted.clear()
