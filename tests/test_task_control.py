"""Synthetic engine and persistent idempotency tests; no Gameforge traffic."""

from __future__ import annotations

import os
import stat
import uuid

import pytest

from daedalus.account_sessions import AccountSessionCoordinator, SessionPhase
from daedalus.accounts import Account
from daedalus.engine_ipc import EngineIPCUnavailable, EngineTaskRejected
from daedalus.task_control import (
    TaskConflict,
    TaskController,
    TaskLedger,
    TaskPrerequisiteMissing,
    TaskRejected,
    TaskUnavailable,
    validated_configuration,
)


class FakeTaskIPC:
    def __init__(self) -> None:
        self.online = True
        self.sent = []
        self.stopped = []

    def has_account(self, account):
        return self.online and account.player == "ExamplePlayer"

    def preflight_task(self, account, task):
        return {"task": task, "ready": True, "reason": "none",
                "notifications_required": False, "checked": []}

    def start_managed_task(self, account, task, config, request_id, *, telemetry=False):
        self.sent.append((account.id, task, config))
        return {"task_id": "f" * 24, "pid": 4242, "task": task, "status": "running"}

    def list_managed_tasks(self, account):
        return [{"task_id": "f" * 24, "pid": 4242, "task": "alertAttacks",
                 "status": "running", "started_at": 1700000000.0}]

    def stop_managed_task(self, account, task_id):
        self.stopped.append((account.id, task_id))
        return {"task_id": task_id, "status": "stopped"}


@pytest.fixture
def fixtures(tmp_path):
    accounts = [Account("alpha", "s301-en", "ExamplePlayer", "Example", True)]
    owner = AccountSessionCoordinator(accounts, state_dir=tmp_path / "leases")
    ipc = FakeTaskIPC()
    manager = TaskController(accounts, owner, ipc, ledger_path=tmp_path / "ledger.sqlite3")
    yield manager, ipc, owner, tmp_path
    manager.close()


def test_task_start_uses_one_owner_and_durable_dedup(fixtures):
    controller, ipc, owner, temp = fixtures
    request_id = str(uuid.uuid4())
    started = controller.start("alpha", "alertAttacks", {"minutes": 20}, request_id,
                               confirmed=True)
    assert started["status"] == "started"
    assert started["task_id"] == "f" * 24
    assert ipc.sent == [("alpha", "alertAttacks", {"minutes": 20})]
    assert owner.status("alpha") == SessionPhase.AUTHENTICATED.value

    retry = controller.start("alpha", "alertAttacks", {"minutes": 20}, request_id,
                             confirmed=True)
    assert retry == started
    assert len(ipc.sent) == 1

    with pytest.raises(TaskConflict, match="different task"):
        controller.start("alpha", "alertAttacks", {"minutes": 25}, request_id,
                         confirmed=True)
    assert len(ipc.sent) == 1
    assert (temp / "ledger.sqlite3").exists()
    if os.name != "nt":
        assert stat.S_IMODE((temp / "ledger.sqlite3").stat().st_mode) == 0o600


def test_retry_after_backend_restart_does_not_relaunch(fixtures):
    controller, ipc, _owner, temp = fixtures
    request_id = str(uuid.uuid4())
    controller.start("alpha", "alertAttacks", {"minutes": 1}, request_id, confirmed=True)
    controller.close()
    second_owner = AccountSessionCoordinator(
        [Account("alpha", "s301-en", "ExamplePlayer", "Example", True)],
        state_dir=temp / "leases",
    )
    second = TaskController([Account("alpha", "s301-en", "ExamplePlayer", "Example", True)],
                            second_owner, ipc, ledger_path=temp / "ledger.sqlite3")
    try:
        result = second.start("alpha", "alertAttacks", {"minutes": 1}, request_id,
                              confirmed=True)
        assert result["status"] == "started"
        assert len(ipc.sent) == 1
        assert second_owner.status("alpha") == "not_connected"
    finally:
        second.close()


def test_opt_in_and_confirmation_required(fixtures):
    controller, ipc, owner, _ = fixtures
    with pytest.raises(ValueError, match="confirmation"):
        controller.start("alpha", "alertAttacks", {}, str(uuid.uuid4()), confirmed=False)
    with pytest.raises(ValueError, match="UUID"):
        controller.start("alpha", "alertAttacks", {}, "not-an-id", confirmed=True)
    with pytest.raises(ValueError, match="Unsupported"):
        controller.start("alpha", "notAnEngineTask", {}, str(uuid.uuid4()), confirmed=True)
    assert ipc.sent == []
    assert owner.status("alpha") == "not_connected"


def test_missing_session_releases_lease_and_does_not_dispatch(fixtures):
    controller, ipc, owner, _ = fixtures
    ipc.online = False
    with pytest.raises(TaskUnavailable, match="already-authenticated"):
        controller.start("alpha", "alertAttacks", {}, str(uuid.uuid4()), confirmed=True)
    assert owner.status("alpha") == "not_connected"
    assert ipc.sent == []


def test_unconfirmed_ipc_result_cannot_be_automatically_replayed(fixtures):
    controller, ipc, _owner, _ = fixtures

    def fails(*_args, **_kwargs):
        raise EngineIPCUnavailable("Fake disconnected reply")

    ipc.start_managed_task = fails
    request_id = str(uuid.uuid4())
    with pytest.raises(EngineIPCUnavailable):
        controller.start("alpha", "alertAttacks", {}, request_id, confirmed=True)
    result = controller.start("alpha", "alertAttacks", {}, request_id, confirmed=True)
    assert result["status"] == "unconfirmed"
    assert result["task_id"] is None
    assert controller.preflight("alpha", "alertAttacks")["unresolved_request"] is True


def test_list_stop_reports_only_current_engine_managed_tasks(fixtures):
    controller, ipc, owner, _ = fixtures
    rows = controller.list_tasks("alpha")
    assert rows["engine_tasks"][0]["task_id"] == "f" * 24
    assert rows["requests"] == []
    stopped = controller.stop("alpha", "f" * 24)
    assert stopped["status"] == "stopped"
    assert ipc.stopped == [("alpha", "f" * 24)]
    assert owner.status("alpha") == "authenticated"


def test_configuration_secret_and_size_checks_are_recursive():
    for config in (
        {"password": "example"},
        {"nested": [{"gf_token": "not-a-real-token"}]},
        {"cookie": {}},
        {"outer": {"authKey": "sensitive"}},
        {"number": float("nan")},
        {"text": "x" * 2001},
    ):
        with pytest.raises((TypeError, ValueError)):
            validated_configuration(config)
    safe, digest = validated_configuration({"minutes": 20, "cities": [1, 2]})
    assert safe == {"minutes": 20, "cities": [1, 2]}
    assert len(digest) == 64


def test_ledger_reserve_creates_no_directory_before_first_write(tmp_path):
    ledger = TaskLedger(tmp_path / "private" / "ledger.sqlite3")
    assert not (tmp_path / "private").exists()
    saved, receipt = ledger.reserve("alpha", str(uuid.uuid4()), "alertAttacks", "a" * 64)
    assert saved is True
    assert receipt["status"] == "dispatching"
    assert (tmp_path / "private").exists()
    assert len(ledger.entries("alpha")) == 1


def test_missing_notifications_fail_before_ledger_reservation(fixtures):
    controller, ipc, _owner, temp = fixtures
    def missing(_account, task):
        return {"task": task, "ready": False,
                "reason": "notifications_required", "checked": ["notifications"],
                "notifications_required": True}
    ipc.preflight_task = missing
    request_id = str(uuid.uuid4())
    assert controller.preflight("alpha", "alertAttacks")["ready"] is False
    with pytest.raises(TaskPrerequisiteMissing, match="Configure Telegram or Discord"):
        controller.start("alpha", "alertAttacks", {}, request_id, confirmed=True)
    assert ipc.sent == []
    assert TaskLedger(temp / "ledger.sqlite3").entries("alpha") == []
    # Prerequisites that become available later can be tried safely.
    ipc.preflight_task = lambda a, t: {"ready": True, "reason": "none"}
    assert controller.start("alpha", "alertAttacks", {}, request_id, confirmed=True)["status"] == "started"


def test_unknown_preflight_does_not_mark_task_unconfirmed(fixtures):
    controller, ipc, _owner, temp = fixtures
    def unreachable(*args):
        raise EngineIPCUnavailable("preflight probe unavailable")
    ipc.preflight_task = unreachable
    with pytest.raises(EngineIPCUnavailable):
        controller.start("alpha", "alertAttacks", {}, str(uuid.uuid4()), confirmed=True)
    assert TaskLedger(temp / "ledger.sqlite3").entries("alpha") == []
    assert not ipc.sent


def test_duplicate_request_id_remains_readable_even_if_prerequisites_change(fixtures):
    manager, ipc, _owner, _path = fixtures
    rid = str(uuid.uuid4())
    first = manager.start("alpha", "alertAttacks", {"minutes": 10}, rid, confirmed=True)
    ipc.preflight_task = lambda *_args: {"ready": False, "reason": "notifications_required"}
    assert manager.start("alpha", "alertAttacks", {"minutes": 10}, rid, confirmed=True) == first
    assert len(ipc.sent) == 1


def test_engine_pre_spawn_rejection_is_definite_and_does_not_block_future_requests(fixtures):
    controller, ipc, _owner, _temp = fixtures
    def definite(*_args):
        raise EngineTaskRejected("invalid_configuration")
    ipc.start_managed_task = definite
    request_id = str(uuid.uuid4())
    with pytest.raises(TaskRejected, match="Invalid automation parameters"):
        controller.start("alpha", "alertAttacks", {"minutes": "bad"}, request_id,
                         confirmed=True)
    receipts = controller.list_tasks("alpha")["requests"]
    assert receipts[0]["status"] == "rejected"
    assert receipts[0]["task_id"] is None
    assert controller.start("alpha", "alertAttacks", {"minutes": "bad"}, request_id,
                            confirmed=True)["status"] == "rejected"
    ipc.start_managed_task = lambda a, t, c, rid: {
        "task_id": "f" * 24, "pid": 4242, "task": t, "status": "running"}
    assert controller.start("alpha", "alertAttacks", {"minutes": 20},
                            str(uuid.uuid4()), confirmed=True)["status"] == "started"


def test_browser_cookie_worker_lease_is_adopted_before_dispatch(fixtures):
    """The production native-cookie path already owns this exact account lease."""
    controller, ipc, owner, _ = fixtures
    lease = owner.acquire("alpha")
    lease.transition(SessionPhase.AUTHENTICATED)
    request_id = str(uuid.uuid4())
    result = controller.start("alpha", "fillCityWarehouse", {
        "destination_city": 123, "resource": "wood", "useFreighters": False,
        "reviewed_sources": [{"city_id": 456, "amount": 50}],
    }, request_id, confirmed=True)
    assert result["status"] == "started"
    assert controller.owned_sessions() == (lease,)
    assert len(ipc.sent) == 1
    assert controller.preflight("alpha", "fillCityWarehouse")["unresolved_request"] is False


def test_unverified_local_lease_does_not_reserve_dispatch(fixtures):
    controller, ipc, owner, temp = fixtures
    lease = owner.acquire("alpha")
    try:
        with pytest.raises(TaskUnavailable, match="verified local account owner"):
            controller.start("alpha", "alertAttacks", {}, str(uuid.uuid4()), confirmed=True)
        assert not ipc.sent
        assert TaskLedger(temp / "ledger.sqlite3").entries("alpha") == []
    finally:
        lease.close()


def test_closed_adopted_lease_can_be_replaced(fixtures):
    controller, ipc, owner, _ = fixtures
    first = owner.acquire("alpha")
    first.transition(SessionPhase.AUTHENTICATED)
    controller.start("alpha", "alertAttacks", {}, str(uuid.uuid4()), confirmed=True)
    first.close()
    replacement = owner.acquire("alpha")
    replacement.transition(SessionPhase.AUTHENTICATED)
    controller.start("alpha", "alertAttacks", {}, str(uuid.uuid4()), confirmed=True)
    assert controller.owned_sessions() == (replacement,)
    assert len(ipc.sent) == 2


def test_protected_transport_unavailable_is_deterministic_before_dispatch(fixtures):
    controller, ipc, _owner, temp = fixtures
    ipc.preflight_task = lambda *_: {"ready": False, "reason": "protected_transport_unavailable"}
    with pytest.raises(TaskPrerequisiteMissing, match="protected cookie worker"):
        controller.start("alpha", "alertAttacks", {}, str(uuid.uuid4()), confirmed=True)
    assert not ipc.sent
    assert TaskLedger(temp / "ledger.sqlite3").entries("alpha") == []


def test_reviewed_transport_conflict_queues_and_dispatches_once(fixtures):
    controller, ipc, _, temp = fixtures
    active = [{"task": "distributeResources", "status": "running"}]
    ipc.list_managed_tasks = lambda account: list(active)
    readiness = controller.preflight("alpha", "fillCityWarehouse")
    assert readiness["ready"] is True
    assert readiness["reason"] == "queued_conflict"
    rid = str(uuid.uuid4())
    config = {"destination_city": 101, "resource": "wood", "useFreighters": False,
              "reviewed_sources": [{"city_id": 102, "amount": 100}]}
    receipt = controller.start("alpha", "fillCityWarehouse", config, rid,
                               confirmed=True, queue_reviewed=True)
    assert receipt["status"] == "queued"
    assert receipt["task_id"] is None
    assert controller.start("alpha", "fillCityWarehouse", config, rid,
                            confirmed=True, queue_reviewed=True) == receipt
    assert not ipc.sent
    controller.queue_tick()
    assert not ipc.sent
    active.clear()
    controller.queue_tick()
    assert ipc.sent == [("alpha", "fillCityWarehouse", config)]
    assert TaskLedger(temp / "ledger.sqlite3").entries("alpha")[0]["status"] == "started"
    controller.queue_tick()
    assert len(ipc.sent) == 1


def test_queue_cancellation_and_restart_preserve_review(fixtures):
    controller, ipc, _, temp = fixtures
    active = [{"task": "distributeResources", "status": "running"}]
    ipc.list_managed_tasks = lambda account: list(active)
    config = {"destination_city": 101, "resource": "wood", "useFreighters": False,
              "reviewed_sources": [{"city_id": 102, "amount": 100}]}
    first, second = str(uuid.uuid4()), str(uuid.uuid4())
    for rid in (first, second):
        assert controller.start("alpha", "fillCityWarehouse", config, rid,
                                confirmed=True, queue_reviewed=True)["status"] == "queued"
    controller.cancel_queued("alpha", first, confirmed=True)
    with pytest.raises(ValueError):
        controller.cancel_queued("alpha", first, confirmed=True)
    controller.close()
    accounts = [Account("alpha", "s301-en", "ExamplePlayer", "Example", True)]
    owner = AccountSessionCoordinator(accounts, state_dir=temp / "leases")
    restarted = TaskController(accounts, owner, ipc, ledger_path=temp / "ledger.sqlite3")
    try:
        active.clear()
        restarted.queue_tick()
        assert ipc.sent == [("alpha", "fillCityWarehouse", config)]
        states = {r["request_id"]: r["status"] for r in restarted._ledger.entries("alpha")}
        assert states == {first: "canceled", second: "started"}
    finally:
        restarted.close()


def test_queue_never_replays_ambiguous_dispatch(fixtures):
    controller, ipc, _, _temp = fixtures
    active = [{"task": "distributeResources", "status": "running"}]
    ipc.list_managed_tasks = lambda account: list(active)
    rid = str(uuid.uuid4())
    controller.start("alpha", "fillCityWarehouse", {}, rid, confirmed=True, queue_reviewed=True)
    active.clear()
    attempts = []
    def ambiguous(*args):
        attempts.append(args)
        raise EngineIPCUnavailable("Lost launch receipt")
    ipc.start_managed_task = ambiguous
    controller.queue_tick()
    controller.queue_tick()
    assert len(attempts) == 1
    assert controller._ledger.entries("alpha")[0]["status"] == "unconfirmed"
    assert controller._ledger.queued() == []


def test_generic_conflicting_launch_does_not_queue(fixtures):
    controller, ipc, _, _temp = fixtures
    ipc.list_managed_tasks = lambda account: [{"task": "distributeResources", "status": "running"}]
    with pytest.raises(TaskPrerequisiteMissing, match="Another transport task"):
        controller.start("alpha", "fillCityWarehouse", {}, str(uuid.uuid4()), confirmed=True)
    assert not ipc.sent
    assert not controller._ledger.queued()


def test_queue_reordering_is_lane_scoped(fixtures):
    controller, ipc, _, _temp = fixtures
    active = [{"task": "distributeResources", "status": "running"}]
    ipc.list_managed_tasks = lambda account: list(active)
    first, second = str(uuid.uuid4()), str(uuid.uuid4())
    for rid in (first, second):
        controller.start("alpha", "fillCityWarehouse", {"destination_city": 101},
                         rid, confirmed=True, queue_reviewed=True)
    result = controller.move_queued("alpha", second, direction="up", confirmed=True)
    assert [row["request_id"] for row in result["entries"]] == [second, first]
    assert all(set(row) == {"request_id", "task", "lane"} for row in result["entries"])
    active.clear()
    controller.queue_tick()
    assert controller._ledger.entries("alpha")[0]["status"] == "started"
    assert [row["request_id"] for row in controller.queue_status("alpha")["entries"]] == [first]


def test_waiting_account_does_not_block_other_accounts(tmp_path):
    accounts = [Account("alpha", "s301-en", "ExamplePlayer", "Example", True),
                Account("beta", "s301-en", "AnotherPlayer", "Another", True)]
    owner = AccountSessionCoordinator(accounts, state_dir=tmp_path / "leases")
    ipc = FakeTaskIPC()
    ipc.has_account = lambda account: True
    active = {"alpha": [{"task": "distributeResources", "status": "running"}],
              "beta": [{"task": "distributeResources", "status": "running"}]}
    ipc.list_managed_tasks = lambda account: active[account.id]
    controller = TaskController(accounts, owner, ipc, ledger_path=tmp_path / "queue.sqlite3")
    try:
        for aid in ("alpha", "beta"):
            controller.start(aid, "fillCityWarehouse", {}, str(uuid.uuid4()), confirmed=True, queue_reviewed=True)
        active["beta"] = []
        controller.queue_tick()
        assert [row[0] for row in ipc.sent] == ["beta"]
        assert len(controller.queue_status("alpha")["entries"]) == 1
        assert controller.queue_status("beta")["entries"] == []
    finally:
        controller.close()


def test_queued_warehouse_checkpoint_prepared_only_on_dispatch(tmp_path):
    from daedalus.recovery_state import RecoveryStore

    account = Account("alpha", "s301-en", "ExamplePlayer", "Example", True)
    owner = AccountSessionCoordinator([account], state_dir=tmp_path / "leases")
    ipc = FakeTaskIPC()
    active = [{"task": "distributeResources", "status": "running"}]
    ipc.list_managed_tasks = lambda _account: list(active)
    store = RecoveryStore(tmp_path / "recovery.sqlite3")
    controller = TaskController([account], owner, ipc, ledger_path=tmp_path / "ledger.sqlite3",
                                recovery_store=store)
    rid = str(uuid.uuid4())
    config = {"destination_city": 101, "resource": "wood", "useFreighters": False,
              "reviewed_sources": [{"city_id": 102, "amount": 100}]}
    try:
        receipt = controller.start("alpha", "fillCityWarehouse", config, rid,
                                   confirmed=True, queue_reviewed=True)
        assert receipt["status"] == "queued"
        assert store.desired(account) == []
        active.clear()
        controller.queue_tick()
        assert ipc.sent == [("alpha", "fillCityWarehouse", {**config, "transfer_id": rid})]
        jobs = store.desired(account)
        assert len(jobs) == 1 and jobs[0]["id"] == rid and jobs[0]["desired_state"] == "running"
        assert controller._ledger.entries("alpha")[0]["status"] == "started"
        assert not controller._ledger.queued()
    finally:
        controller.close()


def test_telemetry_queue_preserves_logical_identity_and_never_infers_execution(fixtures):
    original, ipc, owner, temp = fixtures
    original.close()
    accounts = [Account("alpha", "s301-en", "ExamplePlayer", "Example", True)]
    controller = TaskController(accounts, owner, ipc, ledger_path=temp / "ledger.sqlite3",
                                telemetry_path=temp / "telemetry" / "tasks.sqlite3")
    active = [{"task": "distributeResources", "status": "running"}]
    ipc.list_managed_tasks = lambda account: list(active)
    rid, canceled = str(uuid.uuid4()), str(uuid.uuid4())
    config = {"destination_city": 101, "resource": "wood", "useFreighters": False,
              "reviewed_sources": [{"city_id": 102, "amount": 100}]}
    try:
        for request in (rid, canceled):
            receipt = controller.start("alpha", "fillCityWarehouse", config, request,
                                       confirmed=True, queue_reviewed=True)
            assert receipt["status"] == "queued"
        controller.cancel_queued("alpha", canceled, confirmed=True)
        active.clear()
        controller.queue_tick()
        controller._telemetry._pending.join()
        detail = controller.logical_tasks("alpha", logical_id=rid)
        assert [r["receipt_status"] for r in detail["events"]] == [
            "started", "dispatching", "queued"]
        assert detail["execution_status"] is None
        assert detail["domain_metrics"]["run_count"] == 1
        assert detail["domain_metrics"]["elapsed_seconds"] is None
        assert controller.logical_tasks("alpha", logical_id=canceled)["receipt_status"] == "canceled"
        assert len(controller.logical_tasks("alpha")["tasks"]) == 2
        assert len(ipc.sent) == 1
    finally:
        controller.close()


def test_telemetry_failure_does_not_block_or_retry_dispatch(fixtures):
    original, ipc, owner, temp = fixtures
    original.close()
    accounts = [Account("alpha", "s301-en", "ExamplePlayer", "Example", True)]
    controller = TaskController(accounts, owner, ipc, ledger_path=temp / "ledger.sqlite3",
                                telemetry_path=temp / "telemetry" / "tasks.sqlite3")
    try:
        def fail(*args):
            raise OSError("synthetic disk failure")

        controller._telemetry.journal.observe = fail
        rid = str(uuid.uuid4())
        receipt = controller.start("alpha", "alertAttacks", {}, rid, confirmed=True)
        assert receipt["status"] == "started"
        controller._telemetry._pending.join()
        assert controller._telemetry.degraded.is_set()
        assert controller.start("alpha", "alertAttacks", {}, rid, confirmed=True) == receipt
        assert len(ipc.sent) == 1
    finally:
        controller.close()


def test_telemetry_api_is_authenticated_scoped_and_read_only(fixtures):
    from fastapi.testclient import TestClient

    from daedalus.api import create_app

    original, ipc, owner, temp = fixtures
    original.close()
    accounts = [Account("alpha", "s301-en", "ExamplePlayer", "Example", True)]
    controller = TaskController(accounts, owner, ipc, ledger_path=temp / "ledger.sqlite3",
                                telemetry_path=temp / "telemetry" / "tasks.sqlite3")
    accounts_file = temp / "accounts.toml"
    accounts_file.write_text(
        'schema = 1\n[[accounts]]\nid = "alpha"\nworld = "s301-en"\n'
        'player = "ExamplePlayer"\nlabel = "Example"\nenabled = true\n',
        encoding="utf-8")
    token = "synthetic-token-" * 3
    headers = {"Authorization": f"Bearer {token}"}
    try:
        rid = str(uuid.uuid4())
        controller.start("alpha", "alertAttacks", {}, rid, confirmed=True)
        controller._telemetry._pending.join()
        client = TestClient(create_app(accounts_path=accounts_file, api_token=token,
                                       session_coordinator=owner, task_controller=controller))
        path = "/api/v1/accounts/alpha/logical-tasks"
        assert client.get(path).status_code in (401, 403)
        assert client.get(path, headers=headers).json()["tasks"][0]["logical_task_id"] == rid
        assert client.get(f"{path}/{rid}", headers=headers).json()["execution_status"] is None
        assert client.get(path + "?limit=101", headers=headers).status_code == 422
        assert client.get(f"{path}/{uuid.uuid4()}", headers=headers).status_code == 404
        assert client.get("/api/v1/accounts/other/logical-tasks", headers=headers).status_code == 404
        assert client.post(path, headers=headers, json={}).status_code == 405
        assert client.get("/api/v1/capabilities", headers=headers).json()["task_telemetry_version"] == 2
        assert len(ipc.sent) == 1
    finally:
        controller.close()


def test_telemetry_drains_final_ipc_events_after_transient_failure(fixtures):
    original, ipc, owner, temp = fixtures
    original.close()
    accounts = [Account("alpha", "s301-en", "ExamplePlayer", "Example", True)]
    controller = TaskController(accounts, owner, ipc, ledger_path=temp/"ledger.sqlite3",
                                telemetry_path=temp/"telemetry"/"tasks.sqlite3")
    try:
        rid = str(uuid.uuid4())
        controller.start("alpha","alertAttacks",{},rid,confirmed=True)
        controller._telemetry._pending.join()
        ipc.list_managed_tasks = lambda account: [{"task_id":"f"*24,"status":"finished"}]
        def fail(*args):
            raise EngineIPCUnavailable("synthetic connection failure")
        ipc.task_telemetry = fail
        controller._scan_telemetry()
        assert controller.logical_tasks("alpha",logical_id=rid)["execution_status"] == "unavailable"
        ipc.task_telemetry = lambda *args: {"events":[{"seq":1,"at":1000,"mono_ms":1,
            "kind":"run_begin","correlation":1,"data":{}},
            {"seq":2,"at":1001,"mono_ms":1001,"kind":"run_end","correlation":1,"data":{"outcome":"returned"}}],
            "gap":False,"available":True,"next_after":2,"latest_seq":2}
        controller._scan_telemetry()
        detail = controller.logical_tasks("alpha",logical_id=rid)
        assert detail["execution_status"] == "finished"
        assert detail["observation_gap"]
        assert detail["domain_metrics"]["observed_run_ms"] == 1000
        assert len(ipc.sent) == 1
    finally:
        controller.close()


def test_telemetry_authority_reconciliation_of_lost_queue_notification(fixtures):
    original, ipc, owner, temp = fixtures
    original.close()
    accounts = [Account("alpha", "s301-en", "ExamplePlayer", "Example", True)]
    controller = TaskController(accounts, owner, ipc, ledger_path=temp/"ledger.sqlite3",
                                telemetry_path=temp/"telemetry"/"tasks.sqlite3")
    active=[{"task":"distributeResources","status":"running"}]
    ipc.list_managed_tasks=lambda account:list(active)
    config={"destination_city":101,"resource":"wood","useFreighters":False,
            "reviewed_sources":[{"city_id":102,"amount":100}]}
    try:
        rid=str(uuid.uuid4())
        controller.start("alpha","fillCityWarehouse",config,rid,confirmed=True,queue_reviewed=True)
        controller._telemetry._pending.join()
        # Simulate committed cancellation with a lost journal notification.
        controller._ledger.cancel_queued("alpha",rid)
        controller._scan_telemetry()
        assert controller.logical_tasks("alpha",logical_id=rid)["receipt_status"]=="canceled"
        assert not ipc.sent
    finally:
        controller.close()


def test_suspended_task_listing_preserves_receipts_without_ipc(fixtures):
    controller, ipc, owner, _ = fixtures
    request_id = str(uuid.uuid4())
    receipt = controller.start("alpha", "alertAttacks", {}, request_id, confirmed=True)
    before = controller.list_tasks("alpha")["requests"]
    owner.upstream.suspend("s301-en", "provider_restricted")
    ipc.list_managed_tasks = lambda _: pytest.fail("Suspended listing must be local")
    result = controller.list_tasks("alpha")
    assert result["engine_tasks"] == []
    assert result["engine_tasks_status"] == "unavailable"
    assert result["requests"] == before
    assert controller.start("alpha", "alertAttacks", {}, request_id, confirmed=True) == receipt
    assert len(ipc.sent) == 1
