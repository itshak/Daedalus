"""Durable protective stops in the private owner state directory.

Transport evidence is never authentication or provider authorization. There is
deliberately no expiry, retry, or reset operation in this initial implementation.
"""
from __future__ import annotations

import math
import os
import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from filelock import FileLock, Timeout

_REASONS = frozenset({"transport_unavailable", "inconclusive", "provider_restricted"})
UPSTREAM_SUSPENDED_MESSAGE = "Upstream activity is suspended pending operator resolution"
LEGACY_UNREACHABLE_MESSAGE = (
    "Game world is unreachable from the Daedalus server; saved sessions will retry when connectivity recovers"
)
UPSTREAM_STOP_MESSAGES = frozenset({UPSTREAM_SUSPENDED_MESSAGE, LEGACY_UNREACHABLE_MESSAGE})

_UNKNOWN = {"version": 1, "scope": "world", "availability": "unknown",
            "suspended": False, "reason": None,
            "revision": 0, "observed_at": None}
_UNTRUSTED = {**_UNKNOWN, "scope": "owner", "suspended": True, "reason": "state_unavailable"}


class UpstreamAvailability:
    """One owner-wide stop register; serializes existing preflight observations."""

    def __init__(self, directory: Path, *, clock: Callable[[], float] = time.time):
        self.path = directory / "upstream-availability.sqlite3"
        self._marker = directory / "upstream-availability.initialized"
        self._init_lock = directory / "upstream-availability.init.lock"
        self._failure_marker = directory / "upstream-availability.state-unavailable"
        self.clock = clock
        self._lock = threading.RLock()
        self._failed = False

    def _check_failure_marker(self) -> None:
        # Any existing entry, including an invalid or incomplete marker, is a stop.
        try:
            self._failure_marker.lstat()
        except FileNotFoundError:
            return
        raise OSError("Upstream state unavailable")

    def _fail_closed(self) -> None:
        """Persist owner-wide uncertainty if the primary register cannot be trusted."""
        self._failed = True
        directory = self.path.parent
        try:
            if directory.is_symlink() or not directory.is_dir():
                return
            fd = os.open(self._failure_marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as marker:
                marker.write(b"1\n")
                marker.flush()
                os.fsync(marker.fileno())
            if os.name == "posix":
                fd = os.open(directory, os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
        except OSError:
            # Even if storage is completely unavailable, this process stays stopped.
            # Do not claim a durable write succeeded.
            pass

    def _db(self):
        directory = self.path.parent
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if any(path.is_symlink() for path in (directory, self.path, self._marker, self._init_lock)):
            raise OSError("Untrusted upstream state path")
        if os.name == "posix":
            os.chmod(directory, 0o700)
        # Serialize first initialization across processes. Once initialized,
        # a missing database is not a first-run state and must not be recreated.
        with FileLock(str(self._init_lock), timeout=8):
            self._check_failure_marker()
            initialized = self._marker.exists()
            if initialized and (
                not self._marker.is_file() or self._marker.stat().st_size != 2
                or self._marker.read_bytes() != b"1\n" or not self.path.is_file()
            ):
                raise OSError("Upstream state initialization is untrusted")
            existing = self.path.exists()
            if existing and not self.path.is_file():
                raise OSError("Upstream state is not a file")
            conn = sqlite3.connect(self.path, timeout=8, isolation_level=None)
            try:
                if os.name == "posix":
                    os.chmod(self.path, 0o600)
                conn.row_factory = sqlite3.Row
                if not existing:
                    conn.execute("""CREATE TABLE upstream_status(
                        scope TEXT PRIMARY KEY, reason TEXT, revision INTEGER NOT NULL,
                        observed_at REAL NOT NULL)""")
                # Never silently recreate a missing table in an existing database.
                conn.execute("SELECT scope,reason,revision,observed_at FROM upstream_status LIMIT 0")
                if not initialized:
                    # Adopt an existing valid database without changing its stop rows.
                    fd = os.open(self._marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(fd, "wb") as marker:
                        marker.write(b"1\n")
                        marker.flush()
                        os.fsync(marker.fileno())
            except BaseException:
                conn.close()
                raise
        return closing(conn)

    def _status(self, conn, world: str) -> dict:
        self._check_failure_marker()
        row = conn.execute(
            "SELECT scope,reason,revision,observed_at FROM upstream_status "
            "WHERE scope IN (?, '*') ORDER BY (scope='*') DESC LIMIT 1",
            (world.casefold(),),
        ).fetchone()
        if row is None:
            return dict(_UNKNOWN)
        reason = row["reason"]
        if (reason is not None and reason not in _REASONS
                or type(row["revision"]) is not int or row["revision"] < 1
                or not isinstance(row["observed_at"], (int, float))
                or not math.isfinite(row["observed_at"])
                or row["scope"] == "*" and reason != "provider_restricted"):
            raise ValueError("Invalid upstream reason")
        fresh = 0 <= self.clock() - row["observed_at"] < 30
        availability = ("restricted" if reason == "provider_restricted" else
                        "unavailable" if reason == "transport_unavailable" else
                        "unknown" if reason or not fresh
                        else "observed_available")
        return {"version": 1, "scope": "owner" if row["scope"] == "*" else "world",
                "availability": availability, "suspended": reason is not None,
                "reason": reason, "revision": row["revision"],
                "observed_at": row["observed_at"]}

    def status(self, world: str) -> dict:
        # Status performs only private local I/O; never calls the transport.
        with self._lock:
            if self._failed:
                return dict(_UNTRUSTED)
            try:
                with self._db() as conn:
                    return self._status(conn, world)
            except (OSError, sqlite3.Error, ValueError, Timeout):
                self._fail_closed()
                return dict(_UNTRUSTED)

    def _record(self, conn, scope: str, reason: str | None) -> None:
        conn.execute("""INSERT INTO upstream_status VALUES (?, ?, 1, ?)
            ON CONFLICT(scope) DO UPDATE SET reason=excluded.reason,
            revision=upstream_status.revision+1, observed_at=excluded.observed_at
            WHERE upstream_status.reason IS NULL""",
            (scope, reason, self.clock()))

    def suspend(self, world: str, reason: str) -> None:
        if reason not in _REASONS:
            raise ValueError("Invalid upstream stop reason")
        # Unknown restriction scope is conservatively owner-wide.
        scope = "*" if reason == "provider_restricted" else world.casefold()
        with self._lock:
            try:
                with self._db() as conn:
                    self._record(conn, scope, reason)
            except (OSError, sqlite3.Error, ValueError, Timeout):
                self._fail_closed()

    def preflight(self, world: str, check: Callable[[], bool], *, refresh=False) -> bool:
        """Run the existing check at most once after a shared failure."""
        with self._lock:
            if self._failed:
                return False
            try:
                with self._db() as conn:
                    conn.execute("BEGIN IMMEDIATE")
                    status = self._status(conn, world)
                    if status["suspended"]:
                        return False
                    if not refresh and status["availability"] == "observed_available":
                        return True
                    try:
                        result = check()
                        reason = (None if result is True else
                                  "transport_unavailable" if result is False else "inconclusive")
                    except Exception:  # noqa: BLE001 - sanitized observation boundary
                        reason = "inconclusive"
                    self._record(conn, world.casefold(), reason)
                    conn.commit()
                    self._check_failure_marker()
                    return reason is None
            except (OSError, sqlite3.Error, ValueError, Timeout):
                self._fail_closed()
                return False
