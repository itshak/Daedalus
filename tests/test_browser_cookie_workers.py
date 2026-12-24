"""Cookie-only worker starts only after a verified handoff; no real game traffic."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from daedalus.account_sessions import AccountSessionCoordinator
from daedalus.accounts import Account
from daedalus.browser_cookie_workers import BrowserCookieWorkers
from daedalus.recovery_runtime import RecoveryWorkerError


@pytest.fixture
def account_owner(tmp_path):
    account = Account("alpha", "s301-en", "ExamplePlayer", "Example", True)
    owner = AccountSessionCoordinator([account], state_dir=tmp_path / "locks")
    return account, owner


@pytest.mark.parametrize("managed", [False, True])
def test_verified_cookie_worker_attaches_only_after_private_ipc_player_probe(
    monkeypatch, tmp_path, account_owner, managed,
):
    import daedalus.browser_cookie_workers as module

    account, owner = account_owner
    descriptor = tmp_path / "private.json"
    calls = []
    monkeypatch.setattr(module.RecoveryWorkers, "_descriptor",
                        staticmethod(lambda _account: descriptor))

    class Child:
        def __init__(self, command, *, stdin, stdout, stderr, env, start_new_session):
            assert command[-1] == "daedalus.browser_cookie_child"
            assert env["DAEDALUS_ACCOUNT_IPC_FILE"] == str(descriptor)
            assert "cookie" not in env and "lobby_token" not in env
            self.stdin = __import__("io").BytesIO()
            self.pid = 1000
            self.alive = True
            descriptor.write_text("isolated")
            calls.append("spawn")

        def poll(self):
            return None if self.alive else 0

    class PrivateIPC:
        def __init__(self, path):
            assert path == descriptor

        def validate_account(self, selected):
            assert selected == account
            calls.append("verified-world-player")
            return True

    monkeypatch.setattr(module.subprocess, "Popen", Child)
    monkeypatch.setattr(module, "ControlledIPCClient", PrivateIPC)
    monkeypatch.setattr(
        module.ManagedAccountWorker, "stop",
        lambda worker: (calls.append("stopped"), worker.router.drop(worker.account.id)),
    )
    router = SimpleNamespace(
        fallback=SimpleNamespace(has_account=lambda _a: False),
        use=lambda aid, path: calls.append(("routed", aid, path)),
        drop=lambda aid: calls.append(("dropped", aid)),
    )
    manager = None
    if managed:
        from daedalus.recovery_runtime import RecoveryWorkers
        ctl = SimpleNamespace(adopt_verified_saved_worker=lambda aid, lease: (
            calls.append(("adopted", aid, lease))
        ))
        manager = RecoveryWorkers(owner, ctl, router, SimpleNamespace())
    workers = BrowserCookieWorkers(owner, router, launch_timeout=1,
                                   recovery_workers=manager)
    assert owner.status("alpha") == "not_connected"
    workers.start(account)
    assert owner.status("alpha") == "authenticated"
    assert calls.index("verified-world-player") < calls.index(
        ("routed", "alpha", descriptor)
    )
    with pytest.raises(RecoveryWorkerError, match="Another worker owns"):
        workers.start(account)
    if managed:
        assert manager.get(account).lease is owner.active_lease(account.id)
        assert not workers._workers
        assert any(isinstance(call, tuple) and call[0] == "adopted" for call in calls)
        workers.close()
        assert owner.status("alpha") == "authenticated"
        manager.close()
    else:
        workers.close()
    assert owner.status("alpha") == "not_connected"
    assert ("dropped", "alpha") in calls


def test_failed_worker_bootstrap_does_not_falsely_authenticate(
    monkeypatch, tmp_path, account_owner,
):
    import daedalus.browser_cookie_workers as module

    account, owner = account_owner
    monkeypatch.setattr(module.RecoveryWorkers, "_descriptor",
                        staticmethod(lambda _account: tmp_path / "unused.json"))

    class CrashedChild:
        def __init__(self, command, *, stdin, stdout, stderr, env, start_new_session):
            self.stdin = __import__("io").BytesIO()
            self.pid = 1001

        def poll(self):
            return 1

    monkeypatch.setattr(module.subprocess, "Popen", CrashedChild)
    monkeypatch.setattr(module.ManagedAccountWorker, "stop", lambda worker: None)
    router = SimpleNamespace(fallback=SimpleNamespace(has_account=lambda _a: False))
    workers = BrowserCookieWorkers(owner, router, launch_timeout=0.1)
    with pytest.raises(RecoveryWorkerError, match="startup failed"):
        workers.start(account)
    assert owner.status("alpha") == "not_connected"


def test_real_cookie_child_reads_both_protected_bindings_and_starts_ipc(
    monkeypatch,
):
    """Exercise the actual child.main, not a fake Popen (regression: TypeError).

    Mocked bindings retain the production two-argument signature. Old code
    accidentally passed only the account and silently exited with code 1.
    """
    import io
    import json
    import sys
    from types import ModuleType

    import daedalus.browser_cookie_child as child
    import daedalus.saved_session_recovery as saved

    account = Account("alpha", "s301-en", "ExamplePlayer", "Example", True)
    calls = []
    class HTTP:
        def close(self):
            calls.append("http_closed")

    session = SimpleNamespace(logged=True, s=HTTP())
    def fake_email(row, store):
        assert (row.id, row.world, row.player) == (account.id, account.world, account.player) and store is None
        calls.append("email")
        return "synthetic@example.invalid"

    def fake_cookie(row, store):
        assert (row.id, row.world, row.player) == (account.id, account.world, account.player) and store is None
        calls.append("cookie")
        return "X" * 48

    def fake_restore(row, email, cookie):
        assert (row.id, row.world, row.player) == (account.id, account.world, account.player)
        assert email == "synthetic@example.invalid"
        assert cookie == "X" * 48
        calls.append("restore")
        return session

    def fake_verify(session_value, row):
        assert session_value is session and (row.id, row.world, row.player) == (account.id, account.world, account.player)
        calls.append("attested")

    monkeypatch.setattr(saved, "_email_binding", fake_email)
    monkeypatch.setattr(saved, "_world_cookie_binding", fake_cookie)
    monkeypatch.setattr(saved, "_real_restore", fake_restore)
    monkeypatch.setattr(saved, "verify_restored_identity", fake_verify)
    ipc = ModuleType("ikabot.helpers.ipc")
    ipc.start_dedicated_ipc_server = lambda restored: (
        calls.append("ipc_started") or object()
    )
    ipc.stop_ipc_server = lambda: calls.append("ipc_stopped")
    for name in ("ikabot", "ikabot.helpers"):
        if name not in sys.modules:
            monkeypatch.setitem(sys.modules, name, ModuleType(name))
    monkeypatch.setitem(sys.modules, "ikabot.helpers.ipc", ipc)
    request = json.dumps({
        "id": account.id, "world": account.world, "player": account.player,
    }).encode() + b"\n"
    monkeypatch.setattr(child.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(request)))
    def stop_loop(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(child.time, "sleep", stop_loop)
    assert child.main() == 0
    assert calls == [
        "email", "cookie", "restore", "attested", "ipc_started",
        "ipc_stopped", "http_closed",
    ]


def test_saved_native_worker_startup_restores_each_account_only_when_bound(
    monkeypatch, tmp_path,
):
    import daedalus.saved_session_recovery as saved
    from daedalus import browser_cookie_workers as workers_module

    accounts = [
        Account("alpha", "s301-en", "Alice", "Alice", True),
        Account("beta", "s301-en", "Bob", "Bob", True),
        Account("gamma", "s301-en", "Carol", "Carol", False),
    ]
    owner = AccountSessionCoordinator(accounts, state_dir=tmp_path / "locks")
    router = SimpleNamespace()
    workers = workers_module.BrowserCookieWorkers(owner, router)
    invoked = []
    monkeypatch.setattr(
        saved, "_email_binding",
        lambda row, store: "synthetic@example.invalid",
    )
    monkeypatch.setattr(
        saved, "_world_cookie_binding",
        lambda row, store: "X" * 48 if row.id == "alpha" else None,
    )
    monkeypatch.setattr(workers, "world_reachable", lambda world: True)
    monkeypatch.setattr(workers, "start", lambda row: invoked.append(row.id))
    with pytest.raises(ValueError, match="consent"):
        workers.restore_saved(accounts, confirmed=False)
    outcome = workers.restore_saved(accounts, confirmed=True)
    assert invoked == ["alpha"]
    assert outcome == {"connected": 1, "missing_binding": 1, "unavailable": 0}


def test_unreachable_world_does_not_spawn_children_or_lose_verified_binding(
    monkeypatch, tmp_path, account_owner,
):
    import daedalus.saved_session_recovery as saved

    account, owner = account_owner
    workers = BrowserCookieWorkers(owner, SimpleNamespace())
    monkeypatch.setattr(saved, "_email_binding", lambda row, store: "synthetic@example.invalid")
    monkeypatch.setattr(saved, "_world_cookie_binding", lambda row, store: "X" * 48)
    monkeypatch.setattr(workers, "world_reachable", lambda world: False)
    monkeypatch.setattr(workers, "start", lambda row: pytest.fail("Worker must not spawn offline"))
    result = workers.restore_saved([account], confirmed=True)
    assert result == {"connected": 0, "missing_binding": 0, "unavailable": 1}
    assert owner.status(account.id) == "not_connected"


def test_canonical_world_preflight_has_short_negative_cache(monkeypatch, account_owner):
    from daedalus import browser_cookie_workers as module

    _, owner = account_owner
    workers = BrowserCookieWorkers(owner, SimpleNamespace())
    attempts = []
    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

    def connect(address, timeout):
        attempts.append((address, timeout))
        if len(attempts) == 1:
            raise TimeoutError
        return Socket()

    monkeypatch.setattr(module.socket, "create_connection", connect)
    assert not workers.world_reachable("s301-en")
    assert not workers.world_reachable("s301-en")  # no extra TCP attempt
    assert len(attempts) == 1
    assert workers.world_reachable("s301-en", refresh=True)
    assert workers.world_reachable("s301-en")
    assert len(attempts) == 2
    assert not workers.world_reachable("not-a-world")
    assert len(attempts) == 2
    assert attempts[0] == (("s301-en.ikariam.gameforge.com", 443), 3.0)


def test_saved_worker_auto_retries_after_transient_outage_without_task_replay(
    monkeypatch, tmp_path, account_owner,
):
    import threading

    import daedalus.saved_session_recovery as saved
    from daedalus.account_sessions import SessionPhase

    account, owner = account_owner
    workers = BrowserCookieWorkers(owner, SimpleNamespace())
    monkeypatch.setattr(saved, "_email_binding", lambda row, store: "synthetic@example.invalid")
    monkeypatch.setattr(saved, "_world_cookie_binding", lambda row, store: "X" * 48)
    available = threading.Event()
    connected = threading.Event()
    probes = []
    leases = []

    def online(_world):
        probes.append("world_checked")
        return available.is_set()

    def attach(row):
        lease = owner.acquire(row.id)
        lease.transition(SessionPhase.AUTHENTICATED)
        leases.append(lease)
        connected.set()

    monkeypatch.setattr(workers, "world_reachable", online)
    monkeypatch.setattr(workers, "start", attach)
    try:
        with pytest.raises(ValueError, match="consent"):
            workers.start_auto_restore([account], confirmed=False)
        workers.start_auto_restore([account], confirmed=True, retry_seconds=0.05)
        # Wait for actual first connectivity check before opening the route.
        deadline = __import__("time").monotonic() + 2
        while not probes and __import__("time").monotonic() < deadline:
            __import__("time").sleep(0.01)
        assert probes and not connected.is_set()
        available.set()
        assert connected.wait(2), "Saved cookie should reattach after route recovers"
        assert owner.status(account.id) == "authenticated"
        assert len(leases) == 1
    finally:
        workers.close()
        for lease in leases:
            lease.close()
    assert not workers._retry_thread.is_alive()


def test_restore_diagnostics_distinguish_supervisor_and_missing_binding(
    monkeypatch, tmp_path, caplog,
):
    import json
    import logging

    import daedalus.saved_session_recovery as saved

    accounts = [
        Account("blocked", "s301-en", "Alice", "Alice", True),
        Account("pending", "s301-en", "Bob", "Bob", True),
        Account("missing", "s301-en", "Carol", "Carol", True),
        Account("offline", "s302-en", "Dan", "Dan", True),
    ]
    owner = AccountSessionCoordinator(accounts, state_dir=tmp_path / "locks")
    events = {
        "blocked": {"phase": "failed", "last_reason": "token_unavailable"},
        "pending": {"phase": "grace"},
    }
    workers = BrowserCookieWorkers(
        owner, SimpleNamespace(),
        recovery_store=SimpleNamespace(event=lambda row: events.get(row.id)),
    )
    monkeypatch.setattr(saved, "_email_binding",
                        lambda row, store: "private-fixture@example.invalid")
    monkeypatch.setattr(saved, "_world_cookie_binding",
                        lambda row, store: None if row.id == "missing" else "secret-fixture")
    monkeypatch.setattr(workers, "world_reachable", lambda _world: False)
    monkeypatch.setattr(workers, "start", lambda _row: pytest.fail("Blocked restore must not start"))
    with caplog.at_level(logging.INFO, logger="daedalus.browser_cookie_workers"):
        result = workers.restore_saved(accounts, confirmed=True)
    assert result == {"connected": 0, "missing_binding": 1, "unavailable": 3}
    records = [
        record.getMessage().split("reasons=", 1)[1] for record in caplog.records
        if record.getMessage().startswith("Saved-session restore reasons=")
    ]
    assert len(records) == 1
    assert json.loads(records[0]) == {
        "binding_missing": 1, "supervisor_failed": 1,
        "supervisor_owned": 1, "world_unreachable": 1,
    }
    assert "private-fixture@example.invalid" not in caplog.text
    assert "secret-fixture" not in caplog.text
    assert all(owner.status(row.id) == "not_connected" for row in accounts)


@pytest.mark.parametrize(("phase", "task_status", "unresolved", "ipc_failure", "stop_failure", "allowed"), [
    ("needs_assistance", "finished", False, False, False, True),
    ("authenticated", "finished", False, False, False, False),
    ("needs_assistance", "running", False, False, False, False),
    ("needs_assistance", "stopping", False, False, False, False),
    ("needs_assistance", "finished", True, False, False, False),
    ("needs_assistance", "finished", False, True, False, False),
    ("needs_assistance", "finished", False, False, True, False),
])
def test_manual_fallback_reclaims_only_idle_non_authenticated_owned_worker(
    account_owner, tmp_path, monkeypatch, phase, task_status, unresolved,
    ipc_failure, stop_failure, allowed,
):
    import threading

    import daedalus.recovery_runtime as runtime
    from daedalus.account_sessions import SessionPhase
    from daedalus.engine_ipc import EngineIPCUnavailable
    from daedalus.recovery_runtime import RecoveryWorkers

    account, owner = account_owner
    lease = owner.acquire(account.id)
    lease.transition(SessionPhase.AUTHENTICATED)
    if phase != "authenticated":
        lease.transition(SessionPhase.NEEDS_ASSISTANCE)
    running = [True]
    calls = []

    def stop():
        calls.append("stop")
        if stop_failure:
            raise RecoveryWorkerError("cleanup uncertain")
        running[0] = False

    class LocalIPC:
        def __init__(self, path):
            assert path == tmp_path / "private.json"
        def list_managed_tasks(self, selected):
            assert selected == account
            if ipc_failure:
                raise EngineIPCUnavailable("local synthetic failure")
            return [{"status": task_status}]

    monkeypatch.setattr(runtime, "ControlledIPCClient", LocalIPC)
    controller = SimpleNamespace(
        _mutex=threading.RLock(),
        _ledger=SimpleNamespace(has_unresolved=lambda aid: unresolved),
    )
    router = SimpleNamespace()
    managed = RecoveryWorkers(owner, controller, router, SimpleNamespace())
    managed._workers[account.id] = SimpleNamespace(
        account=account, lease=lease, descriptor=tmp_path / "private.json",
        alive=lambda: running[0], stop=stop,
    )
    journal = SimpleNamespace(event=lambda a: {"phase": "restored"},
                              policy=lambda a: {"enabled": False})
    workers = BrowserCookieWorkers(owner, router, recovery_workers=managed,
                                   recovery_store=journal)
    if allowed:
        workers.prepare_manual_login(account)
        assert calls == ["stop"] and not running[0]
        assert owner.status(account.id) == "not_connected"
        assert managed.get(account) is None
        with owner.acquire(account.id):
            pass
    else:
        with pytest.raises(RecoveryWorkerError):
            workers.prepare_manual_login(account)
        assert owner.active_lease(account.id) is lease
        assert managed.get(account) is not None
        assert calls == (["stop"] if stop_failure else [])
        lease.close()


@pytest.mark.parametrize("enabled", [False, True])
def test_restored_history_does_not_block_opted_in_cookie_restore_when_policy_disabled(
    monkeypatch, account_owner, enabled,
):
    import daedalus.saved_session_recovery as saved
    from daedalus.account_sessions import SessionPhase

    account, owner = account_owner
    journal = SimpleNamespace(event=lambda a: {"phase": "restored"},
                              policy=lambda a: {"enabled": enabled})
    workers = BrowserCookieWorkers(owner, SimpleNamespace(), recovery_store=journal)
    monkeypatch.setattr(saved, "_email_binding", lambda a, store: "synthetic@example.invalid")
    monkeypatch.setattr(saved, "_world_cookie_binding", lambda a, store: "W" * 48)
    monkeypatch.setattr(workers, "world_reachable", lambda _: True)
    leases = []
    def attach(row):
        lease = owner.acquire(row.id)
        lease.transition(SessionPhase.AUTHENTICATED)
        leases.append(lease)
    monkeypatch.setattr(workers, "start", attach)
    try:
        result = workers.restore_saved([account], confirmed=True)
        assert result == {"connected": int(not enabled), "missing_binding": 0,
                          "unavailable": int(enabled)}
        assert len(leases) == int(not enabled)
    finally:
        for lease in leases:
            lease.close()


def test_rejected_historical_cookie_is_not_repeated(monkeypatch, account_owner):
    import daedalus.saved_session_recovery as saved
    account, owner = account_owner
    workers = BrowserCookieWorkers(owner, SimpleNamespace(), recovery_store=SimpleNamespace(
        event=lambda a: {"phase": "restored"}, policy=lambda a: {"enabled": False},
    ))
    monkeypatch.setattr(saved, "_email_binding", lambda a, store: "synthetic@example.invalid")
    monkeypatch.setattr(saved, "_world_cookie_binding", lambda a, store: "W" * 48)
    monkeypatch.setattr(workers, "world_reachable", lambda _: True)
    calls = []
    def reject(row):
        calls.append(row.id)
        raise RecoveryWorkerError("synthetic startup refusal")
    monkeypatch.setattr(workers, "start", reject)
    for _ in range(3):
        assert workers.restore_saved([account], confirmed=True)["unavailable"] == 1
    assert calls == [account.id]
