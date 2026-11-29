import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from daedalus.task_telemetry import TaskTelemetry, TelemetryUnavailable, metric_coverage

IDENTITY = "a" * 64


def test_receipt_lifecycle_is_persistent_idempotent_and_partial(tmp_path):
    journal = TaskTelemetry(tmp_path / "telemetry" / "tasks.sqlite3")
    rid = str(uuid4())
    assert journal.observe("a", IDENTITY, rid, "fillCityWarehouse", "queued")
    assert not journal.observe("a", IDENTITY, rid, "fillCityWarehouse", "queued")
    assert journal.observe("a", IDENTITY, rid, "fillCityWarehouse", "dispatching")
    assert journal.observe("a", IDENTITY, rid, "fillCityWarehouse", "started")
    page = TaskTelemetry(journal.path).detail("a", IDENTITY, rid, limit=2)
    assert page["receipt_status"] == "started"
    assert page["execution_status"] is None
    assert page["domain_metrics"] is None
    assert page["completeness"] == "partial"
    assert [row["receipt_status"] for row in page["events"]] == ["started", "dispatching"]
    older = journal.detail("a", IDENTITY, rid, before=page["next_before"])
    assert [row["receipt_status"] for row in older["events"]] == ["queued"]
    if os.name != "nt":
        assert journal.path.stat().st_mode & 0o077 == 0


def test_identity_isolation_conflicting_observation_and_terminal_state(tmp_path):
    journal = TaskTelemetry(tmp_path / "telemetry" / "tasks.sqlite3")
    rid = str(uuid4())
    journal.observe("a", IDENTITY, rid, "sendResources", "queued")
    for account, identity in [("b", IDENTITY), ("a", "b" * 64)]:
        with pytest.raises(KeyError):
            journal.detail(account, identity, rid)
    with pytest.raises(ValueError):
        journal.observe("a", IDENTITY, rid, "trainArmy", "queued")
    journal.observe("a", IDENTITY, rid, "sendResources", "canceled")
    with pytest.raises(ValueError):
        journal.observe("a", IDENTITY, rid, "sendResources", "dispatching")
    assert journal.detail("a", IDENTITY, rid)["receipt_status"] == "canceled"


def test_schema_failure_and_lock_do_not_rewrite_state(tmp_path):
    journal = TaskTelemetry(tmp_path / "telemetry" / "tasks.sqlite3")
    rid = str(uuid4())
    journal.observe("a", IDENTITY, rid, "trainArmy", "dispatching")
    with sqlite3.connect(journal.path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError):
            journal.observe("a", IDENTITY, rid, "trainArmy", "started")
        conn.rollback()
        conn.execute("PRAGMA user_version=99")
    with pytest.raises(TelemetryUnavailable):
        journal.detail("a", IDENTITY, rid)


def test_coverage_is_exact_and_does_not_claim_domain_measurements():
    path = Path(__file__).resolve().parents[1] / "docs" / "operation-coverage.json"
    existing = json.loads(path.read_text())["operations"]
    coverage = metric_coverage()["operations"]
    assert set(existing) == set(coverage)
    manifest = json.loads((path.parent / "task-telemetry-coverage.json").read_text())
    assert manifest == metric_coverage()
    assert all(row["domain_metrics"] is None for row in coverage.values())
    assert coverage["importExportCookie"]["coverage"] == "unavailable"


def test_quota_rejection_is_atomic(tmp_path, monkeypatch):
    monkeypatch.setattr("daedalus.task_telemetry.MAX_EVENTS", 1)
    journal = TaskTelemetry(tmp_path / "telemetry" / "tasks.sqlite3")
    rid = str(uuid4())
    journal.observe("a", IDENTITY, rid, "trainArmy", "dispatching")
    with pytest.raises(TelemetryUnavailable):
        journal.observe("a", IDENTITY, rid, "trainArmy", "started")
    assert journal.detail("a", IDENTITY, rid)["receipt_status"] == "dispatching"


def test_foreign_database_is_not_modified(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    path = directory / "foreign.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE authoritative_receipts (id TEXT)")
    path.chmod(0o600)
    journal = TaskTelemetry(path)
    with pytest.raises(TelemetryUnavailable):
        journal.observe("a", IDENTITY, str(uuid4()), "trainArmy", "dispatching")
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == [
            ("authoritative_receipts",)]


def _event(seq, kind, data, correlation=None, mono=None):
    return {"seq": seq, "kind": kind, "data": data,
            "correlation": seq if correlation is None else correlation,
            "at": 1000+seq, "mono_ms": seq*1000 if mono is None else mono}


def _started(journal, task="fillCityWarehouse"):
    rid, desired = str(uuid4()), str(uuid4())
    journal.observe("a", IDENTITY, rid, task, "dispatching")
    journal.configure("a", IDENTITY, rid, task, {"resource": "wood", "secret": "not retained"})
    journal.bind_run("a", IDENTITY, rid, rid, "started", "1"*24, desired)
    journal.observe("a", IDENTITY, rid, task, "started")
    return rid, desired


def test_run_identity_recovery_and_evidence_projection_survive_restart(tmp_path):
    journal = TaskTelemetry(tmp_path/"private"/"telemetry.db")
    rid, desired = _started(journal)
    cargo = {"source_city_id": 1, "destination_city_id": 2, "resources": [100,0,0,0,0],
             "ships": 1, "freighters": False}
    for event in [_event(1,"run_begin",{}), _event(2,"shipment_submitted",cargo),
                  _event(3,"shipment_accepted",cargo,2),
                  _event(4,"wait_enter",{"reason":"fleet"}),
                  _event(5,"wait_exit",{"reason":"fleet"},4),
                  _event(6,"run_end",{"outcome":"returned"},1)]:
        assert journal.record_domain("a", IDENTITY, rid, event)
        assert not journal.record_domain("a", IDENTITY, rid, event)
    journal.observe_engine("a", IDENTITY, "1"*24, "finished")
    assert journal.rebuild_projection("a", IDENTITY, rid)["transport"]["accepted"]["shipments"] == 1
    first = journal.detail("a", IDENTITY, rid)
    assert first["domain_metrics"]["transport"]["accepted"]["resources"][0] == 100
    assert first["domain_metrics"]["transport"]["delivered"] is None
    assert first["domain_metrics"]["observed_wait_ms"]["fleet"] == 1000
    assert first["domain_metrics"]["observed_active_ms"] == 4000
    assert first["configuration"] == {"resource":"wood"}
    journal.prune("a", IDENTITY, cutoff=10**10)
    assert journal.detail("a", IDENTITY, rid)["timeline_truncated"]
    assert journal.rebuild_projection("a", IDENTITY, rid)["transport"]["accepted"]["resources"][0] == 100
    restored = TaskTelemetry(journal.path)
    epoch, request = str(uuid4()), str(uuid4())
    restored.bind_recovery("a", IDENTITY, desired, epoch, request, "dispatching")
    restored.bind_recovery("a", IDENTITY, desired, epoch, request, "started", "2"*24)
    restored.record_domain("a", IDENTITY, request, _event(1,"shipment_submitted",cargo))
    restored.record_domain("a", IDENTITY, request, _event(2,"shipment_accepted",cargo,1))
    detail = restored.detail("a", IDENTITY, rid)
    assert len(detail["runs"]) == 2 and detail["runs"][0]["recovery"]
    assert detail["domain_metrics"]["transport"]["accepted"]["resources"][0] == 200
    assert detail["domain_metrics"]["elapsed_seconds"] is None
    assert len(restored.collection("a", IDENTITY)["tasks"]) == 1
    with pytest.raises(ValueError):
        restored.bind_recovery("a", "b"*64, desired, epoch, str(uuid4()), "started", "3"*24)
    assert not restored.record_domain("a", IDENTITY, rid, _event(3,"shipment_accepted",cargo,2))


def test_sequence_conflict_gap_and_cursor_scope(tmp_path):
    journal = TaskTelemetry(tmp_path/"private"/"telemetry.db")
    rid, _ = _started(journal, "trainArmy")
    data = {"city_id": 2, "troops": True, "units": [[301,3]]}
    journal.record_domain("a", IDENTITY, rid, _event(1,"recruitment_submitted",data))
    assert journal.record_domain("a", IDENTITY, rid, _event(3,"recruitment_accepted",data,1))
    assert not journal.record_domain("a", IDENTITY, rid, _event(3,"recruitment_accepted",{**data,"units":[[301,4]]},1))
    detail = journal.detail("a", IDENTITY, rid)
    assert detail["observation_gap"]
    assert detail["domain_metrics"]["recruitment"]["accepted"] == {"301": 3}
    assert detail["domain_metrics"]["recruitment"]["trained"] is None
    first = journal.event_page("a", IDENTITY, rid, limit=1)
    second = journal.event_page("a", IDENTITY, rid, limit=1, cursor=first["next_cursor"])
    assert first["events"] != second["events"]
    with pytest.raises(ValueError):
        journal.event_page("a", "b"*64, rid, cursor=first["next_cursor"])
    with pytest.raises(ValueError):
        journal.record_domain("a", IDENTITY, rid, _event(4,"construction_accepted",{"city_id":2,"position":1,"level":2}))


def test_retention_preserves_created_date_and_scope_pagination(tmp_path):
    journal = TaskTelemetry(tmp_path/"private"/"telemetry.db")
    rid, _ = _started(journal)
    journal.observe_engine("a", IDENTITY, "1"*24, "finished")
    before = journal.collection("a", IDENTITY)["tasks"][0]["created_at"]
    journal.prune("a", IDENTITY, cutoff=10**10)
    assert journal.collection("a", IDENTITY)["tasks"][0]["created_at"] == before
    other = str(uuid4())
    journal.observe("a", IDENTITY, other, "trainArmy", "queued")
    first = journal.collection("a", IDENTITY, limit=1)
    second = journal.collection("a", IDENTITY, limit=1, cursor=first["next_cursor"])
    assert first["tasks"][0]["logical_task_id"] == other
    assert second["tasks"][0]["logical_task_id"] == rid
    assert journal.collection("a", IDENTITY, status="waiting")["summary"]["waiting"] == 1
    with pytest.raises(ValueError):
        journal.collection("a", IDENTITY, status="history", cursor=first["next_cursor"])


@pytest.mark.parametrize("interrupt", [False, True])
def test_v1_migration_preserves_receipts_and_backup(tmp_path, monkeypatch, interrupt):
    directory = tmp_path/"private"
    directory.mkdir(mode=0o700)
    path = directory/"telemetry.db"
    rid = str(uuid4())
    with sqlite3.connect(path) as conn:
        conn.executescript("""
        CREATE TABLE logical_tasks(account_id TEXT NOT NULL, identity TEXT NOT NULL, logical_id TEXT NOT NULL,
            operation TEXT NOT NULL, status TEXT NOT NULL, last_observed_at REAL NOT NULL,
            PRIMARY KEY(account_id,identity,logical_id));
        CREATE TABLE receipt_events(event_id INTEGER PRIMARY KEY AUTOINCREMENT, account_id TEXT NOT NULL,
            identity TEXT NOT NULL, logical_id TEXT NOT NULL,status TEXT NOT NULL,observed_at REAL NOT NULL,
            UNIQUE(account_id,identity,logical_id,status));
        PRAGMA user_version=1;
        """)
        conn.execute("INSERT INTO logical_tasks VALUES(?,?,?,?,?,?)",("a",IDENTITY,rid,"trainArmy","started",1234))
        conn.execute("INSERT INTO receipt_events(account_id,identity,logical_id,status,observed_at) VALUES(?,?,?,?,?)",
                     ("a",IDENTITY,rid,"started",1234))
    path.chmod(0o600)
    journal = TaskTelemetry(path)
    if interrupt:
        import daedalus.task_telemetry as module
        migrate = module.migrate

        def interrupted(conn):
            migrate(conn)
            raise RuntimeError("synthetic migration interruption")

        with monkeypatch.context() as patch:
            patch.setattr(module,"migrate",interrupted)
            with pytest.raises(RuntimeError,match="synthetic migration"):
                journal.detail("a",IDENTITY,rid)
        with sqlite3.connect(path) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
            assert conn.execute("SELECT status FROM logical_tasks").fetchone()[0] == "started"
    detail = journal.detail("a",IDENTITY,rid)
    assert detail["receipt_status"]=="started" and detail["execution_status"] is None
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
    backup = path.with_name(path.name+".v1.bak")
    with sqlite3.connect(backup) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
    if os.name != "nt":
        assert backup.stat().st_mode & 0o077 == 0


def test_configurable_rollup_expiry_keeps_recovery_bindings(tmp_path):
    journal = TaskTelemetry(tmp_path / "telemetry" / "tasks.sqlite3",
                            detail_days=1, rollup_days=2, event_limit=20)
    retired = str(uuid4())
    journal.observe("a", IDENTITY, retired, "trainArmy", "canceled")
    bound = str(uuid4())
    journal.observe("a", IDENTITY, bound, "trainArmy", "started")
    journal.bind_run("a", IDENTITY, bound, bound, "finished", desired_id=str(uuid4()))
    future = 10**10
    journal.prune("a", IDENTITY, cutoff=future, rollup_cutoff=future)
    with pytest.raises(KeyError):
        journal.detail("a", IDENTITY, retired)
    assert journal.detail("a", IDENTITY, bound)["receipt_status"] == "started"


def test_combined_event_quota_is_account_scoped(tmp_path):
    journal = TaskTelemetry(tmp_path / "telemetry" / "tasks.sqlite3", event_limit=1)
    journal.observe("a", IDENTITY, str(uuid4()), "trainArmy", "queued")
    with pytest.raises(TelemetryUnavailable):
        journal.observe("a", "1"*64, str(uuid4()), "trainArmy", "queued")
    assert journal.observe("b", IDENTITY, str(uuid4()), "trainArmy", "queued")


def test_concurrent_duplicate_domain_event_is_counted_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    journal = TaskTelemetry(tmp_path/"private"/"telemetry.db")
    rid, _ = _started(journal)
    cargo = {"source_city_id":1, "destination_city_id":2, "resources":[50,0,0,0,0],
             "ships":1, "freighters":False}
    event = _event(1,"shipment_submitted",cargo)
    with ThreadPoolExecutor(max_workers=4) as pool:
        result = list(pool.map(lambda _: journal.record_domain("a", IDENTITY, rid, event), range(12)))
    assert sum(result) == 1
    assert journal.detail("a", IDENTITY, rid)["domain_metrics"]["transport"]["submitted"]["shipments"] == 1


def test_disk_full_rolls_back_event_and_projection(tmp_path, monkeypatch):
    journal = TaskTelemetry(tmp_path/"private"/"telemetry.db")
    rid, _ = _started(journal)
    original = journal._connect

    def limited():
        conn = original()
        pages = conn.execute("PRAGMA page_count").fetchone()[0]
        conn.execute(f"PRAGMA max_page_count={pages}")
        return conn

    # Force a real SQLITE_FULL in the same transaction as the projection update.
    with original() as conn:
        conn.execute("CREATE TABLE fill_space (payload BLOB)")
        conn.execute("""CREATE TRIGGER force_disk_full BEFORE UPDATE OF projection_json ON execution_runs
            BEGIN INSERT INTO fill_space VALUES(zeroblob(1048576)); END""")
    monkeypatch.setattr(journal, "_connect", limited)
    with pytest.raises(sqlite3.OperationalError, match="full"):
        journal.record_domain("a", IDENTITY, rid, _event(1,"run_begin",{}))
    monkeypatch.setattr(journal, "_connect", original)
    with original() as conn:
        assert conn.execute("SELECT count(*) FROM domain_events").fetchone()[0] == 0
        assert conn.execute("SELECT last_seq,projection_json FROM execution_runs").fetchone() == (0,"{}")
        conn.execute("DROP TRIGGER force_disk_full")
    assert journal.record_domain("a", IDENTITY, rid, _event(1,"run_begin",{}))


def test_corrupt_database_and_unclean_observer_session(tmp_path):
    journal = TaskTelemetry(tmp_path/"private"/"telemetry.db")
    _started(journal)
    journal.open_session()
    assert not journal.has_loss()
    reopened = TaskTelemetry(journal.path)
    reopened.open_session()
    assert reopened.has_loss()
    reopened.close_session()
    corrupt = journal.path.parent/"corrupt.db"
    corrupt.write_bytes(b"not a database")
    corrupt.chmod(0o600)
    with pytest.raises(sqlite3.DatabaseError):
        TaskTelemetry(corrupt).collection("a", IDENTITY)
    assert corrupt.read_bytes() == b"not a database"


def test_interrupted_schema_transaction_is_rolled_back(tmp_path, monkeypatch):
    import daedalus.task_telemetry as module

    path = tmp_path/"private"/"telemetry.db"
    original = module.migrate

    def interrupted(conn):
        original(conn)
        raise OSError("simulated interruption before schema commit")

    monkeypatch.setattr(module,"migrate",interrupted)
    with pytest.raises(OSError):
        TaskTelemetry(path).collection("a", IDENTITY)
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0] == 0
    monkeypatch.setattr(module,"migrate",original)
    assert TaskTelemetry(path).collection("a", IDENTITY)["tasks"] == []


def test_ring_overwrite_and_invalid_event_boundaries():
    from ikabot.helpers.taskTelemetry import CAPACITY, EventRing

    from daedalus.telemetry_contract import validate_event

    ring = EventRing()
    ring.attach()
    for _ in range(CAPACITY+3):
        ring.emit("run_begin", {})
    page = ring.page(0,32)
    assert page["gap"] and page["events"][0]["seq"] == 4
    assert len(page["events"]) == 32
    for malformed in ([], {"secret":"x"}, _event(1,"run_begin",{"password":"x"})):
        with pytest.raises(ValueError):
            validate_event(malformed)


def test_fresh_waiting_stage_and_expired_observation(tmp_path):
    journal = TaskTelemetry(tmp_path/"private"/"telemetry.db")
    rid, _ = _started(journal)
    journal.observe_engine("a", IDENTITY, "1"*24, "running")
    journal.record_domain("a", IDENTITY, rid, _event(1,"wait_enter",{"reason":"fleet"}))
    page = journal.collection("a", IDENTITY, status="waiting")
    assert page["summary"]["waiting"] == 1
    assert page["tasks"][0]["execution_status"] == "running"
    assert page["tasks"][0]["latest_run_metrics"]["wait_reason"] == "fleet"
    with sqlite3.connect(journal.path) as conn:
        conn.execute("UPDATE execution_runs SET updated_at=1")
    page = journal.collection("a", IDENTITY, status="attention")
    assert page["tasks"][0]["execution_status"] is None
    assert "stage" not in (page["tasks"][0]["latest_run_metrics"] or {})


def test_exact_authority_resume_binding_and_stale_notification(tmp_path):
    from daedalus.accounts import Account
    from daedalus.recovery_state import RecoveryStore
    from daedalus.task_control import queue_identity

    account=Account("a","s1-en","Synthetic","Synthetic",True)
    identity=queue_identity(account)
    now=[1000.]
    store=RecoveryStore(tmp_path/"authority"/"recovery.db",clock=lambda:now[0])
    journal=TaskTelemetry(tmp_path/"private"/"telemetry.db")
    rid=str(uuid4())
    desired=store.capture_started(account,"alertAttacks",{},"1"*24)
    journal.observe("a",identity,rid,"alertAttacks","started")
    journal.bind_run("a",identity,rid,rid,"started","1"*24,desired)
    event=store.record_loss(account)
    now[0]+=300
    store.claim_due(account)
    epoch=event["epoch"]
    store.outcome(account,epoch,success=True)
    prepared=store.begin_resume(account,desired,epoch)
    req=prepared["request_id"]
    store.finish_resume(account,desired,epoch,status="started",task_id="2"*24,revision=prepared["revision"])
    # Dispatch observation may arrive late; final authority receipt wins.
    journal.verify_recovery(store,account,identity,desired,epoch,req,"dispatching")
    journal.verify_recovery(store,account,identity,desired,epoch,req,"started","2"*24)
    with pytest.raises(ValueError):
        journal.verify_recovery(store,account,identity,desired,epoch,str(uuid4()),"started","2"*24)
    with pytest.raises(ValueError):
        journal.verify_recovery(store,account,identity,desired,str(uuid4()),req,"started","2"*24)
    assert len(journal.detail("a",identity,rid)["runs"])==2


@pytest.mark.parametrize("boundary", ["INSERT INTO domain_events", "UPDATE execution_runs SET last_seq", "COMMIT", "after_commit"])
def test_process_exit_at_domain_commit_boundaries(tmp_path, boundary):
    journal = TaskTelemetry(tmp_path / "private" / "telemetry.db")
    rid, _ = _started(journal)
    event = _event(1, "shipment_submitted", {"source_city_id": 1, "destination_city_id": 2,
                                          "resources": [100, 0, 0, 0, 0], "ships": 1, "freighters": False})
    script = """
import json, os, sys
from daedalus.task_telemetry import TaskTelemetry
path, identity, rid, payload, boundary = sys.argv[1:]
journal = TaskTelemetry(path)
original = journal._connect
def connect():
    conn = original()
    conn.set_trace_callback(lambda sql: os._exit(77) if sql.startswith(boundary) else None)
    return conn
journal._connect = connect
journal.record_domain("a", identity, rid, json.loads(payload))
os._exit(77)
"""
    result = subprocess.run([sys.executable, "-c", script, str(journal.path), IDENTITY,
                             rid, json.dumps(event), boundary], check=False, timeout=15)
    assert result.returncode == 77
    recovered = TaskTelemetry(journal.path)
    assert recovered.record_domain("a", IDENTITY, rid, event) == (boundary != "after_commit")
    assert recovered.rebuild_projection("a", IDENTITY, rid)["transport"]["submitted"]["shipments"] == 1
    assert len(recovered.event_page("a", IDENTITY, rid)["events"]) == 3


@pytest.mark.parametrize("boundary", ["INSERT INTO receipt_events", "INSERT INTO logical_tasks", "COMMIT", "after_commit"])
def test_process_exit_at_receipt_commit_boundaries(tmp_path, boundary):
    journal = TaskTelemetry(tmp_path / "private" / "telemetry.db")
    rid = str(uuid4())
    journal.observe("a",IDENTITY,rid,"sendResources","queued")
    script = """
import os, sys
from daedalus.task_telemetry import TaskTelemetry
path, identity, rid, boundary = sys.argv[1:]
journal = TaskTelemetry(path)
original = journal._connect
def connect():
    conn = original()
    conn.set_trace_callback(lambda sql: os._exit(77) if sql.startswith(boundary) else None)
    return conn
journal._connect = connect
journal.observe("a", identity, rid, "sendResources", "dispatching")
os._exit(77)
"""
    result = subprocess.run([sys.executable, "-c", script, str(journal.path), IDENTITY,
                             rid, boundary], check=False, timeout=15)
    assert result.returncode == 77
    recovered = TaskTelemetry(journal.path)
    assert recovered.observe("a", IDENTITY, rid, "sendResources", "dispatching") == (boundary != "after_commit")
    assert recovered.detail("a", IDENTITY, rid)["receipt_status"] == "dispatching"
    assert len(recovered.event_page("a", IDENTITY, rid)["events"]) == 2
