import json
import os
import sqlite3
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
