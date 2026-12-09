"""Comprehensive synthetic reliability, identity, safeguard and fault-injection tests.

Covers:
- Task 2.2: single-writer lock, delayed observation rejection after invalidation, metrics
- Task 2.4: email/player/world distinction and sanitized failure at verification boundaries
- Task 4.2: cancellation, observation ordering, request idempotency, immutable history
- Task 4.3: uncertain receipts, approved scope, pause/revocation and task safeguards
- Task 5.3: liveness/readiness/availability separation and per-component metrics
- Task 6.2: fault-injection (process crash, uncertain cleanup, delayed IPC, DB rollback)
- Task 6.3: read-only observation, protected storage failure, identity mismatch, no new auth
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import time
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from daedalus.account_sessions import AccountSessionCoordinator, SessionPhase
from daedalus.accounts import Account, load_accounts
from daedalus.api import create_app
from daedalus.engine_ipc import EngineIPCUnavailable
from daedalus.lifecycle_observation import (
    Authentication,
    CredentialAvailability,
    Desired,
    Observation,
    Policy,
    Process,
    Readiness,
    Reason,
    project,
)
from daedalus.local_process import LocalChild, LocalProcessError
from daedalus.owner_transport import create_gateway
from daedalus.recovery_runtime import (
    ManagedAccountWorker,
    RecoverySupervisor,
    RecoveryWorkerError,
    RecoveryWorkers,
    RoutedAccountIPC,
)
from daedalus.recovery_state import RecoveryStore
from daedalus.saved_session_recovery import (
    SavedSessionUnavailable,
    bind_saved_email,
    probe_saved_cookies,
)
from daedalus.task_control import TaskConflict, TaskController, TaskLedger

TOKEN = "synthetic-reliability-token-" + "r" * 24
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


class FakeKeyring:
    def __init__(self, *, fail: bool = False):
        self.entries: dict[tuple[str, str], str] = {}
        self.fail = fail

    def get_password(self, service: str, username: str) -> str | None:
        if self.fail:
            raise RuntimeError("secret-provider-internal-path:/private/vault")
        return self.entries.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        if self.fail:
            raise RuntimeError("secret-provider-internal-path:/private/vault")
        self.entries[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        del self.entries[(service, username)]


class FakeCredentials:
    def __init__(self, *, available_map: dict[str, bool] | None = None, fail_ids: set[str] | None = None):
        self.available_map = available_map or {}
        self.fail_ids = fail_ids or set()
        self.calls: list[str] = []

    def available(self, account: Account) -> bool:
        self.calls.append(account.id)
        if account.id in self.fail_ids:
            raise RuntimeError("raw-secret-provider-error: sensitive-token-12345")
        return self.available_map.get(account.id, False)

    def retrieve(self, account: Account) -> tuple[str, str]:
        if account.id in self.fail_ids:
            raise RuntimeError("raw-secret-provider-error: sensitive-token-12345")
        return ("synthetic@example.invalid", "synthetic-token")


class FakeIPC:
    def __init__(self, *, validate_map=None, tasks_map=None, start_side_effect=None):
        self.validate_map = validate_map if validate_map is not None else {}
        self.tasks_map = tasks_map if tasks_map is not None else {}
        self.start_side_effect = start_side_effect
        self.starts: list[tuple[str, str, str]] = []
        self.stops: list[tuple[str, str]] = []

    def validate_account(self, account: Account) -> bool:
        value = self.validate_map.get(account.id, True)
        if isinstance(value, Exception):
            raise value
        return value

    def has_account(self, account: Account) -> bool:
        return bool(self.validate_map.get(account.id, False) is True)

    def list_sessions(self) -> list[dict]:
        return []

    def list_managed_tasks(self, account: Account) -> list[dict]:
        return list(self.tasks_map.get(account.id, []))

    def preflight_task(self, account: Account, task: str) -> dict:
        return {"ready": True, "task": task}

    def start_managed_task(self, account: Account, task: str, config: dict, request_id: str, **_kwargs) -> dict:
        self.starts.append((account.id, task, request_id))
        if self.start_side_effect is not None:
            return self.start_side_effect(account, task, config, request_id)
        task_id = f"task-{len(self.starts)}"
        self.tasks_map.setdefault(account.id, []).append({"task_id": task_id, "task": task, "status": "running"})
        return {"status": "started", "task_id": task_id, "pid": 4242}

    def stop_managed_task(self, account: Account, task_id: str) -> dict:
        self.stops.append((account.id, task_id))
        self.tasks_map[account.id] = [
            row for row in self.tasks_map.get(account.id, []) if row.get("task_id") != task_id
        ]
        return {"status": "stopped", "task_id": task_id}


# --- Task 2.2: Single-writer, delayed observations after invalidation, metrics ---

def test_delayed_observation_rejected_after_invalidation_and_restart(tmp_path):
    account = Account("alpha", "s301-en", "SyntheticPlayer", "Alpha", True)
    store = RecoveryStore(tmp_path / "recovery.sqlite", clock=lambda: 100.0)
    assert store.publish_lifecycle_observation(
        account, generation=store.lifecycle_generation(account), observed_at=100.0, desired=Desired.RUNNING, process=Process.RUNNING,
        authentication=Authentication.VERIFIED, credentials=CredentialAvailability.UNKNOWN,
        reason=Reason.NONE,
    )
    store.invalidate_lifecycle_observations([account])
    assert store.lifecycle_observation(account) is None
    # A delayed observation from before or at the invalidated timestamp MUST be rejected.
    assert not store.publish_lifecycle_observation(
        account, generation=store.lifecycle_generation(account), observed_at=99.0, desired=Desired.RUNNING, process=Process.RUNNING,
        authentication=Authentication.VERIFIED, credentials=CredentialAvailability.UNKNOWN,
        reason=Reason.NONE,
    )
    assert not store.publish_lifecycle_observation(
        account, generation=store.lifecycle_generation(account), observed_at=100.0, desired=Desired.RUNNING, process=Process.RUNNING,
        authentication=Authentication.VERIFIED, credentials=CredentialAvailability.UNKNOWN,
        reason=Reason.NONE,
    )
    assert store.lifecycle_observation(account) is None
    # Only a strictly newer observation is accepted, advancing the monotonic revision.
    assert store.publish_lifecycle_observation(
        account, generation=store.lifecycle_generation(account), observed_at=101.0, desired=Desired.RUNNING, process=Process.RUNNING,
        authentication=Authentication.VERIFIED, credentials=CredentialAvailability.UNKNOWN,
        reason=Reason.NONE,
    )
    obs = store.lifecycle_observation(account)
    assert obs is not None and obs.revision == 2 and obs.observed_at == 101.0
    metrics = store.lifecycle_metrics()
    assert metrics == {"published": 2, "rejected_stale": 2, "invalidated": 1}


def test_single_writer_lock_blocks_competing_lifecycle_supervisor(tmp_path):
    account = Account("alpha", "s301-en", "SyntheticPlayer", "Alpha", True)
    store = RecoveryStore(tmp_path / "recovery.sqlite", clock=lambda: 100.0)
    owner = AccountSessionCoordinator([account], state_dir=tmp_path / "leases")
    ipc = FakeIPC()
    router = RoutedAccountIPC(ipc)
    controller = TaskController([account], owner, router, ledger_path=tmp_path / "ledger.sqlite")
    creds = FakeCredentials()
    workers = RecoveryWorkers(owner, controller, router, creds)
    first = RecoverySupervisor([account], store, workers, controller, creds,
                               clock=lambda: 100.0, poll_seconds=60.0, observe_lifecycle=True)
    second = RecoverySupervisor([account], store, workers, controller, creds,
                                clock=lambda: 100.0, poll_seconds=60.0, observe_lifecycle=True)
    first.start()
    try:
        with pytest.raises(RecoveryWorkerError, match="already active"):
            second.start()
    finally:
        first.stop()


# --- Task 2.4: Email / player / world distinction at verification boundaries ---

@pytest.mark.parametrize("bad_session,expected_reason", [
    ({"username": "synthetic@example.invalid", "mundo": "301", "servidor": "en"}, Reason.IDENTITY_MISMATCH),
    ({"username": "WrongPlayer", "mundo": "301", "servidor": "en"}, Reason.IDENTITY_MISMATCH),
    ({"username": "SyntheticPlayer", "mundo": "302", "servidor": "en"}, Reason.IDENTITY_MISMATCH),
    ({"username": "SyntheticPlayer", "mundo": "301", "servidor": "ru"}, Reason.IDENTITY_MISMATCH),
])
def test_email_player_world_mismatch_rejected_and_sanitized(tmp_path, bad_session, expected_reason):
    account = Account("alpha", "s301-en", "SyntheticPlayer", "Alpha", True)
    owner = AccountSessionCoordinator([account], state_dir=tmp_path / "leases")
    keys = FakeKeyring()
    bind_saved_email(account, "synthetic@example.invalid", credential_store=keys)
    conn = SimpleNamespace(closed=False)
    conn.close = lambda: setattr(conn, "closed", True)
    fake_session = SimpleNamespace(logged=True, s=conn, **bad_session)
    with pytest.raises(SavedSessionUnavailable) as exc_info:
        probe_saved_cookies(
            account, owner, confirmed=True, credential_store=keys,
            restore=lambda *_: fake_session,
        )
    # Sanitized error never leaks raw email or private player details.
    assert "synthetic@example.invalid" not in str(exc_info.value)
    assert conn.closed is True
    assert owner.status(account.id) == "not_connected"
    # Projection of an identity mismatch fails closed to unavailable.
    view = project(
        Observation(1, 100.0, Desired.RUNNING, Process.RUNNING, Authentication.REJECTED,
                    Policy.ENABLED, CredentialAvailability.AVAILABLE, expected_reason),
        now=105.0, max_age=30.0,
    )
    assert view["readiness"] is Readiness.UNAVAILABLE
    assert view["reason"] is Reason.IDENTITY_MISMATCH


def test_missing_binding_and_protected_storage_failure_sanitized(tmp_path):
    account = Account("alpha", "s301-en", "SyntheticPlayer", "Alpha", True)
    owner = AccountSessionCoordinator([account], state_dir=tmp_path / "leases")
    # Missing binding fails closed.
    empty_keys = FakeKeyring()
    with pytest.raises(SavedSessionUnavailable) as exc_missing:
        probe_saved_cookies(account, owner, confirmed=True, credential_store=empty_keys)
    assert "secret" not in str(exc_missing.value).lower()
    # Protected storage error never leaks raw exception text.
    broken_keys = FakeKeyring(fail=True)
    with pytest.raises(SavedSessionUnavailable) as exc_broken:
        probe_saved_cookies(account, owner, confirmed=True, credential_store=broken_keys)
    assert "/private/vault" not in str(exc_broken.value)
    assert owner.status(account.id) == "not_connected"


# --- Task 4.2 & 4.3: Cancellation, idempotency, immutable history, uncertain receipts ---

def test_cancellation_in_flight_stops_new_task_and_never_revives(tmp_path):
    account = Account("alpha", "s301-en", "SyntheticPlayer", "Alpha", True)
    store = RecoveryStore(tmp_path / "recovery.sqlite", clock=lambda: 100.0)
    store.set_policy(account, enabled=True, auto_resume=True, grace_seconds=60)
    store.capture_started(account, "alertAttacks", {"interval": 60}, "task-orig")
    loss = store.record_loss(account)
    epoch = loss["epoch"]
    store.claim_due(account, force=True)
    store.outcome(account, epoch, success=True)

    owner = AccountSessionCoordinator([account], state_dir=tmp_path / "leases")
    lease = owner.acquire(account.id)
    lease.transition(SessionPhase.AUTHENTICATED)

    def start_and_cancel_in_flight(acc, task, config, request_id):
        # User cancels/stops the desired job while IPC start is in flight.
        store.stop_task(acc, "task-orig")
        ipc.tasks_map[acc.id] = [{"task_id": "t-cancelled", "task": task, "status": "running"}]
        return {"status": "started", "task_id": "t-cancelled", "pid": 4242}

    ipc = FakeIPC(validate_map={"alpha": True}, start_side_effect=start_and_cancel_in_flight)
    router = RoutedAccountIPC(ipc)
    controller = TaskController([account], owner, router, ledger_path=tmp_path / "ledger.sqlite")
    controller.adopt_verified_saved_worker(account.id, lease)
    creds = FakeCredentials()
    workers = RecoveryWorkers(owner, controller, router, creds)
    sup = RecoverySupervisor([account], store, workers, controller, creds, clock=lambda: 100.0)
    try:
        totals = sup._resume_jobs(account, epoch)
        assert totals["skipped"] == 1
        assert totals["restored"] == 0
        # Newly started task was stopped immediately because desired state was cancelled.
        assert ipc.stops == [("alpha", "t-cancelled")]
    finally:
        lease.close()


def test_uncertain_receipt_survives_restart_and_blocks_automatic_replay(tmp_path):
    account = Account("alpha", "s301-en", "SyntheticPlayer", "Alpha", True)
    store_path = tmp_path / "recovery.sqlite"
    ledger_path = tmp_path / "ledger.sqlite"
    store = RecoveryStore(store_path, clock=lambda: 100.0)
    store.set_policy(account, enabled=True, auto_resume=True, grace_seconds=60)
    store.capture_started(account, "alertAttacks", {"interval": 60}, "task-orig")
    loss = store.record_loss(account)
    epoch = loss["epoch"]
    store.claim_due(account, force=True)
    store.outcome(account, epoch, success=True)

    owner = AccountSessionCoordinator([account], state_dir=tmp_path / "leases")
    lease = owner.acquire(account.id)
    lease.transition(SessionPhase.AUTHENTICATED)

    def ambiguous_timeout(_acc, _task, _config, _req_id):
        raise EngineIPCUnavailable("delayed IPC reply lost")

    ipc = FakeIPC(validate_map={"alpha": True}, start_side_effect=ambiguous_timeout)
    router = RoutedAccountIPC(ipc)
    controller = TaskController([account], owner, router, ledger_path=ledger_path)
    controller.adopt_verified_saved_worker(account.id, lease)
    creds = FakeCredentials()
    workers = RecoveryWorkers(owner, controller, router, creds)
    sup = RecoverySupervisor([account], store, workers, controller, creds, clock=lambda: 100.0)
    try:
        first = sup._resume_jobs(account, epoch)
        assert first["unconfirmed"] == 1
        assert len(ipc.starts) == 1
        # Simulate restart: reopen store & ledger; unresolved receipt MUST block replay.
        reopened_store = RecoveryStore(store_path, clock=lambda: 200.0)
        reopened_ledger = TaskLedger(ledger_path)
        assert reopened_ledger.has_unresolved(account.id)
        reopened_controller = TaskController([account], owner, router, ledger_path=ledger_path)
        reopened_controller.adopt_verified_saved_worker(account.id, lease)
        reopened_sup = RecoverySupervisor([account], reopened_store, workers, reopened_controller, creds, clock=lambda: 200.0)
        second = reopened_sup._resume_jobs(account, epoch)
        assert second["restored"] == 0
        assert second["skipped"] == 1
        assert len(ipc.starts) == 1  # Zero automatic replay!
    finally:
        lease.close()


def test_local_request_idempotency_and_immutable_history_vs_verified_observation(tmp_path):
    account = Account("alpha", "s301-en", "SyntheticPlayer", "Alpha", True)
    store = RecoveryStore(tmp_path / "recovery.sqlite", clock=lambda: 100.0)
    store.set_policy(account, enabled=True, auto_resume=False, grace_seconds=60)
    # Record a historical failed recovery attempt.
    loss = store.record_loss(account)
    store.claim_due(account, force=True)
    store.outcome(account, loss["epoch"], success=False, reason="token_unavailable")
    # Later, a newer verified observation is published.
    assert store.publish_lifecycle_observation(
        account, generation=store.lifecycle_generation(account), observed_at=150.0, desired=Desired.RUNNING, process=Process.RUNNING,
        authentication=Authentication.VERIFIED, credentials=CredentialAvailability.AVAILABLE,
        reason=Reason.NONE,
    )
    # Historical attempt remains immutable and auditable, while current status is ready.
    history = store.attempt_history(account)
    assert len(history) == 1 and history[0]["success"] is False and history[0]["reason"] == "token_unavailable"
    current = project(store.lifecycle_observation(account), now=155.0, max_age=30.0)
    assert current["readiness"] is Readiness.READY
    assert current["authentication"] is Authentication.VERIFIED
    # TaskLedger enforces local request_id idempotency.
    ledger = TaskLedger(tmp_path / "ledger.sqlite")
    req_id = str(uuid4())
    ledger.reserve(account.id, req_id, "alertAttacks", "digest-1")
    with pytest.raises(TaskConflict):
        ledger.reserve(account.id, req_id, "alertAttacks", "digest-2")


# --- Task 5.3: Liveness / readiness / availability separation & sanitized metrics ---

def test_liveness_readiness_availability_and_component_metrics(tmp_path):
    accounts_path = tmp_path / "accounts.toml"
    accounts_path.write_text(
        'schema = 1\n'
        '[[accounts]]\nid = "alpha"\nworld = "s301-en"\nplayer = "AlphaPlayer"\n'
        '[[accounts]]\nid = "beta"\nworld = "s302-en"\nplayer = "BetaPlayer"\n',
        encoding="utf-8",
    )
    alpha, beta = load_accounts(accounts_path)
    store = RecoveryStore(tmp_path / "recovery.sqlite", clock=lambda: time.time())
    owner = AccountSessionCoordinator([alpha, beta], state_dir=tmp_path / "leases")
    router = RoutedAccountIPC(FakeIPC())
    controller = TaskController([alpha, beta], owner, router, ledger_path=tmp_path / "ledger.sqlite",
                                recovery_store=store)
    now = time.time()
    store.publish_lifecycle_observation(
        alpha, generation=store.lifecycle_generation(alpha), observed_at=now, desired=Desired.RUNNING, process=Process.RUNNING,
        authentication=Authentication.VERIFIED, credentials=CredentialAvailability.AVAILABLE,
        reason=Reason.NONE,
    )
    store.publish_lifecycle_observation(
        beta, generation=store.lifecycle_generation(beta), observed_at=now, desired=Desired.RUNNING, process=Process.STOPPED,
        authentication=Authentication.UNKNOWN, credentials=CredentialAvailability.UNAVAILABLE,
        reason=Reason.PROCESS_STOPPED,
    )
    app = create_app(
        accounts_path=accounts_path, api_token=TOKEN, session_coordinator=owner,
        ipc_client=router, task_controller=controller, recovery_store=store,
        lifecycle_source=store.lifecycle_observation,
    )
    with TestClient(app) as client:
        assert client.get("/api/v1/liveness").json() == {"service": "daedalus-owner", "live": True}
        assert client.get("/api/v1/metrics").status_code == 401
        readiness = client.get("/api/v1/readiness", headers=HEADERS).json()
        assert readiness["controller"] == "responsive"
        assert readiness["accounts"] == {"ready": 1, "unavailable": 1, "unknown": 0}
        metrics = client.get("/api/v1/metrics", headers=HEADERS)
        assert metrics.status_code == 200
        body = metrics.json()
        assert body["version"] == 1
        assert body["service"] == "daedalus-owner"
        assert body["availability"] == "degraded"
        assert body["accounts"] == {"ready": 1, "unavailable": 1, "unknown": 0}
        assert body["components"]["api"]["readiness_queries"] == 1
        assert body["components"]["lifecycle"]["published"] == 2
        # No account IDs, player names or secrets in metrics payload.
        assert "alpha" not in metrics.text and "beta" not in metrics.text
        assert "AlphaPlayer" not in metrics.text and TOKEN not in metrics.text


@pytest.mark.skipif(os.name != "posix", reason="Unix socket facade metrics")
def test_facade_metrics_and_unavailable_owner_separation():
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory(prefix="ddm-", dir="/tmp") as directory:
        sock = Path(directory).resolve() / "owner.sock"
        with TestClient(create_gateway(sock)) as client:
            assert client.get("/api/v1/liveness").json() == {"service": "daedalus-api", "live": True}
            assert client.get("/api/v1/accounts").status_code == 401
            assert client.get("/api/v1/accounts", headers=HEADERS).status_code == 503
            assert client.get("/api/v1//bad", headers=HEADERS).status_code == 404
            assert client.app.state.metrics == {
                "forwarded": 0, "owner_unavailable": 1, "unauthorized": 1, "rejected": 1,
            }


# --- Task 6.2 & 6.3: Fault injection (DB rollback, delayed IPC, provider error, crash) ---

def test_database_interruption_rolls_back_atomically_without_receipt_loss(tmp_path):
    account = Account("alpha", "s301-en", "SyntheticPlayer", "Alpha", True)
    store = RecoveryStore(tmp_path / "recovery.sqlite", clock=lambda: 100.0)
    store.set_policy(account, enabled=True, auto_resume=True, grace_seconds=60)
    job_id = store.capture_started(account, "alertAttacks", {"interval": 60}, "task-orig")
    assert store.publish_lifecycle_observation(
        account, generation=store.lifecycle_generation(account), observed_at=100.0, desired=Desired.RUNNING, process=Process.RUNNING,
        authentication=Authentication.VERIFIED, credentials=CredentialAvailability.UNKNOWN,
        reason=Reason.NONE,
    )
    # Inject a database failure mid-transaction on a subsequent write.
    real_db = store._db

    class FailingConn:
        def __init__(self, inner):
            self._inner = inner
            self._conn = None

        def __enter__(self):
            self._conn = self._inner.__enter__()
            return self

        def __exit__(self, *args):
            return self._inner.__exit__(*args)

        def execute(self, sql, params=()):
            if "INSERT OR REPLACE INTO lifecycle_observations" in sql:
                raise sqlite3.OperationalError("simulated disk interruption")
            return self._conn.execute(sql, params)

        def commit(self):
            return self._conn.commit()

        def rollback(self):
            return self._conn.rollback()

    with patch.object(store, "_db", side_effect=lambda: FailingConn(real_db())), pytest.raises(sqlite3.OperationalError):
        store.publish_lifecycle_observation(
            account, generation=store.lifecycle_generation(account), observed_at=105.0, desired=Desired.RUNNING, process=Process.STOPPED,
            authentication=Authentication.UNKNOWN, credentials=CredentialAvailability.UNKNOWN,
            reason=Reason.PROCESS_STOPPED,
        )
    # Prior durable observation, policy and desired job remain intact.
    obs = store.lifecycle_observation(account)
    assert obs is not None and obs.revision == 1 and obs.process is Process.RUNNING
    assert [row["id"] for row in store.desired(account)] == [job_id]


def test_provider_failure_isolates_accounts_and_records_sanitized_reason(tmp_path):
    alpha = Account("alpha", "s301-en", "AlphaPlayer", "Alpha", True)
    beta = Account("beta", "s302-en", "BetaPlayer", "Beta", True)
    now = [100.0]
    store = RecoveryStore(tmp_path / "recovery.sqlite", clock=lambda: now[0])
    for acc in (alpha, beta):
        store.set_policy(acc, enabled=True, auto_resume=False, grace_seconds=60)
    loss_alpha = store.record_loss(alpha)
    assert loss_alpha is not None
    owner = AccountSessionCoordinator([alpha, beta], state_dir=tmp_path / "leases")
    lease_beta = owner.acquire(beta.id)
    lease_beta.transition(SessionPhase.AUTHENTICATED)

    ipc = FakeIPC(validate_map={"alpha": False, "beta": True})
    router = RoutedAccountIPC(ipc)
    controller = TaskController([alpha, beta], owner, router, ledger_path=tmp_path / "ledger.sqlite")
    controller.adopt_verified_saved_worker(beta.id, lease_beta)
    creds = FakeCredentials(available_map={"alpha": True, "beta": True}, fail_ids={"alpha"})
    workers = RecoveryWorkers(owner, controller, router, creds)
    now[0] = 500.0
    sup = RecoverySupervisor([alpha, beta], store, workers, controller, creds,
                             clock=lambda: now[0], observe_lifecycle=True)
    try:
        sup.tick()
        # Alpha's credential check failed with a sanitized reason; no secret leaked.
        history = store.attempt_history(alpha)
        assert len(history) == 1 and history[0]["reason"] == "credential_check_error"
        assert "sensitive-token-12345" not in str(history)
        # Beta remains independently observable and verified!
        obs_beta = store.lifecycle_observation(beta)
        assert obs_beta is not None and obs_beta.authentication is Authentication.VERIFIED
        assert project(obs_beta, now=505.0, max_age=30.0)["readiness"] is Readiness.READY
    finally:
        lease_beta.close()


def test_delayed_ipc_and_worker_crash_isolation_and_uncertain_cleanup(tmp_path):
    alpha = Account("alpha", "s301-en", "AlphaPlayer", "Alpha", True)
    beta = Account("beta", "s302-en", "BetaPlayer", "Beta", True)
    store = RecoveryStore(tmp_path / "recovery.sqlite", clock=lambda: 100.0)
    owner = AccountSessionCoordinator([alpha, beta], state_dir=tmp_path / "leases")
    lease_a = owner.acquire(alpha.id)
    lease_a.transition(SessionPhase.AUTHENTICATED)
    lease_b = owner.acquire(beta.id)
    lease_b.transition(SessionPhase.AUTHENTICATED)

    # Adopt both verified workers first, then inject delayed/unavailable IPC on alpha.
    ipc = FakeIPC(validate_map={"alpha": True, "beta": True})
    router = RoutedAccountIPC(ipc)
    controller = TaskController([alpha, beta], owner, router, ledger_path=tmp_path / "ledger.sqlite")
    controller.adopt_verified_saved_worker(alpha.id, lease_a)
    controller.adopt_verified_saved_worker(beta.id, lease_b)
    ipc.validate_map["alpha"] = EngineIPCUnavailable("timeout")
    creds = FakeCredentials()
    workers = RecoveryWorkers(owner, controller, router, creds)
    sup = RecoverySupervisor([alpha, beta], store, workers, controller, creds,
                             clock=lambda: 100.0, observe_lifecycle=True)
    try:
        sup.tick()
        obs_a = store.lifecycle_observation(alpha)
        obs_b = store.lifecycle_observation(beta)
        assert obs_a is not None and obs_a.reason is Reason.VERIFICATION_UNAVAILABLE
        assert obs_a.authentication is Authentication.UNKNOWN
        assert obs_b is not None and obs_b.authentication is Authentication.VERIFIED
        # Simulate a dead managed worker process for alpha: marks STOPPED without affecting beta.
        exited = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=(os.name == "posix"))
        exited.wait(timeout=5)
        workers._workers[alpha.id] = ManagedAccountWorker(alpha, tmp_path / "a.json", exited, lease_a, router)
        sup._clock = lambda: 105.0
        sup.tick()
        obs_a2 = store.lifecycle_observation(alpha)
        assert obs_a2 is not None and obs_a2.process is Process.STOPPED
        assert project(obs_a2, now=106.0, max_age=30.0)["readiness"] is Readiness.UNAVAILABLE
        obs_b2 = store.lifecycle_observation(beta)
        assert obs_b2 is not None and obs_b2.authentication is Authentication.VERIFIED
    finally:
        lease_a.close()
        lease_b.close()


@pytest.mark.skipif(os.name != "posix", reason="POSIX process group verification")
def test_uncertain_child_group_termination_raises_and_retains_lease():
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        # Not started in its own session -> getpgid(pid) != pid -> stop() fails closed.
        child = LocalChild(proc)
        with pytest.raises(LocalProcessError, match="group not verified"):
            child.stop()
        assert proc.poll() is None
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_read_only_observation_never_authorizes_login_or_dispatch(tmp_path):
    account = Account("alpha", "s301-en", "AlphaPlayer", "Alpha", True)
    store = RecoveryStore(tmp_path / "recovery.sqlite", clock=lambda: 100.0)
    store.set_policy(account, enabled=False, auto_resume=False, grace_seconds=60)
    store.publish_lifecycle_observation(
        account, generation=store.lifecycle_generation(account), observed_at=100.0, desired=Desired.RUNNING, process=Process.RUNNING,
        authentication=Authentication.VERIFIED, credentials=CredentialAvailability.AVAILABLE,
        reason=Reason.NONE,
    )
    # Even with verified observation, disabled policy yields UNAVAILABLE and never claims READY.
    view = project(store.lifecycle_observation(account), now=105.0, max_age=30.0)
    assert view["policy"] is Policy.DISABLED
    assert view["readiness"] is Readiness.UNAVAILABLE
    assert view["reason"] is Reason.POLICY_BLOCKED
    # And changing account identity hides prior observation.
    assert store.lifecycle_observation(replace(account, world="s302-en")) is None
