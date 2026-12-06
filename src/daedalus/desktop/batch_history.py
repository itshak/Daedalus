"""Private, durable parent receipt history for desktop-confirmed batches.

Only opaque account bindings, task names, UUIDs and fixed receipt states are
stored. This is observational metadata, not a task queue or replay mechanism.
The backend remains authoritative for every individual task request.
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from uuid import UUID, uuid4

from daedalus.gui_preferences import backend_scope, default_gui_path

_ID = re.compile(r"[a-z][a-z0-9_-]{0,47}\Z")
_TASK = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,79}\Z")
_STATES = {"not_attempted", "blocked", "dispatching", "started", "queued", "unconfirmed"}
_REASONS = {"prerequisites", "review_unavailable", "unavailable"}


class BatchHistoryError(ValueError):
    """Fixed local-storage error, never a raw database exception."""


def _binding(account):
    if any(not isinstance(account.get(key), str) or not account[key] for key in ("id", "world", "player")):
        raise BatchHistoryError("Batch account identity unavailable")
    return hashlib.sha256("\0".join(account[key].casefold() for key in ("id", "world", "player")).encode()).hexdigest()


class BatchHistory:
    def __init__(self, backend, accounts, path: Path | None = None):
        self.scope = backend_scope(backend)
        self.bindings = {row["id"]: _binding(row) for row in accounts}
        self.path = path if path is not None else default_gui_path().with_name("batch-history.sqlite3")

    def _database(self):
        parent = self.path.parent
        if self.path.is_symlink() or parent.is_symlink():
            raise BatchHistoryError("Unsafe batch history path")
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name != "nt":
            os.chmod(parent, 0o700)
        conn = sqlite3.connect(self.path, timeout=5)
        if os.name != "nt":
            os.chmod(self.path, 0o600)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS batches (
                id TEXT PRIMARY KEY, scope TEXT NOT NULL, created REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS members (
                batch TEXT NOT NULL, position INTEGER NOT NULL, account TEXT NOT NULL,
                binding TEXT NOT NULL, task TEXT NOT NULL, state TEXT NOT NULL,
                request TEXT, reason TEXT, PRIMARY KEY(batch, account)
            );
            CREATE INDEX IF NOT EXISTS batches_scope ON batches(scope, created);
        """)
        return conn

    def begin(self, entries):
        ids = [row["account_id"] for row in entries]
        if (not 1 <= len(ids) <= 32 or len(set(ids)) != len(ids)
                or any(not _ID.fullmatch(aid) or aid not in self.bindings for aid in ids)
                or any(not _TASK.fullmatch(row["task"]) for row in entries)):
            raise BatchHistoryError("Invalid batch history scope")
        batch = str(uuid4())
        try:
            with closing(self._database()) as db, db:
                db.execute("INSERT INTO batches VALUES (?, ?, ?)", (batch, self.scope, time.time()))
                db.executemany("INSERT INTO members VALUES (?, ?, ?, ?, ?, 'not_attempted', NULL, NULL)",
                               [(batch, i, row["account_id"], self.bindings[row["account_id"]], row["task"])
                                for i, row in enumerate(entries)])
                # Keep unresolved dispatches indefinitely. Trim only completed
                # observational summaries; individual server receipts remain.
                stale = db.execute("""SELECT id FROM batches WHERE scope=?
                    AND NOT EXISTS (SELECT 1 FROM members WHERE batch=batches.id
                                    AND state IN ('dispatching','unconfirmed'))
                    ORDER BY created DESC LIMIT -1 OFFSET 20""", (self.scope,)).fetchall()
                for (old,) in stale:
                    db.execute("DELETE FROM members WHERE batch=?", (old,))
                    db.execute("DELETE FROM batches WHERE id=?", (old,))
        except (OSError, sqlite3.Error) as exc:
            raise BatchHistoryError("Unable to save batch history") from exc
        return batch

    def record(self, batch, aid, state, *, request_id=None, reason=None):
        if (state not in _STATES - {"not_attempted"} or aid not in self.bindings
                or (state == "blocked" and (reason not in _REASONS or request_id is not None))
                or (state != "blocked" and (reason is not None or not isinstance(request_id, str)
                                             or str(UUID(request_id)) != request_id))):
            raise BatchHistoryError("Invalid batch history receipt")
        allowed = ("not_attempted",) if state in {"blocked", "dispatching"} else ("dispatching",)
        try:
            with closing(self._database()) as db, db:
                updated = db.execute("""UPDATE members SET state=?, request=?, reason=?
                    WHERE batch=? AND account=? AND binding=? AND state=?
                    AND (request IS NULL OR request=?)
                    AND EXISTS (SELECT 1 FROM batches WHERE id=? AND scope=?)""",
                    (state, request_id, reason, batch, aid, self.bindings[aid], allowed[0], request_id, batch, self.scope))
                if updated.rowcount != 1:
                    raise BatchHistoryError("Invalid batch history transition")
        except (OSError, sqlite3.Error) as exc:
            raise BatchHistoryError("Unable to save batch history") from exc

    def recent(self):
        if not self.path.exists() and not self.path.is_symlink():
            return []
        try:
            with closing(self._database()) as db:
                batches = db.execute("SELECT id, created FROM batches WHERE scope=? ORDER BY created DESC LIMIT 20",
                                     (self.scope,)).fetchall()
                output = []
                for batch, created in batches:
                    members = db.execute("SELECT account,binding,task,state,request,reason FROM members WHERE batch=? ORDER BY position",
                                         (batch,)).fetchall()
                    if not members or any(self.bindings.get(aid) != binding for aid, binding, *_ in members):
                        continue
                    result = {"batch_id": batch, "created_at": created, "account_ids": [],
                              "submitted": [], "blocked": [], "halted": None, "tasks": {}}
                    for aid, _binding_value, task, state, request, reason in members:
                        result["account_ids"].append(aid)
                        result["tasks"][aid] = task
                        if state in {"started", "queued"}:
                            result["submitted"].append({"account_id": aid, "request_id": request, "status": state})
                        elif state == "blocked":
                            result["blocked"].append({"account_id": aid, "reason": reason})
                        elif state in {"dispatching", "unconfirmed"}:
                            result["halted"] = {"account_id": aid, "request_id": request, "status": "unconfirmed"}
                    output.append(result)
                return output
        except (OSError, sqlite3.Error) as exc:
            raise BatchHistoryError("Unable to read batch history") from exc
