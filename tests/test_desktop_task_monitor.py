"""Synthetic native task-monitor regression; no backend or game connection."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("qfluentwidgets")
from PySide6.QtWidgets import QApplication

from daedalus.desktop.logical_tasks import LogicalTaskMonitor


def test_scope_filters_stale_results_and_safe_export():
    app = QApplication.instance() or QApplication([])
    monitor = LogicalTaskMonitor()
    calls = []
    monitor.requested.connect(lambda action, request: calls.append((action, request)))
    monitor.set_accounts([
        {"id": "test", "player": "Test", "world": "s1", "email": "never retained"},
        {"id": "other", "player": "Other", "world": "s2"},
    ])
    monitor.set_enabled(True)
    monitor.world.setCurrentIndex(1)
    assert monitor._scope() == ["test"]
    assert "email" not in monitor._accounts[0]
    monitor.since.setText("2026-11-01")
    monitor._reload()
    action, request = calls[-1]
    assert request["account_ids"] == ["test"]
    assert request["since"] is not None
    row = {"logical_task_id": "12345678-1234-4234-8234-123456789abc",
           "operation": "fillCityWarehouse", "receipt_status": "started",
           "execution_status": None, "queue": None, "last_observed_at": 1700000000}
    page = {"account_id": "test", "tasks": [row], "summary": {
        "active": 0, "waiting": 0, "attention": 1, "history": 0},
        "next_cursor": None, "observation_degraded": False}
    monitor.accept(action, request, {"pages": [page], "unavailable": []})
    assert monitor.table.rowCount() == 1
    monitor._export()
    assert "fillCityWarehouse" in app.clipboard().text()
    monitor.world.setCurrentIndex(2)
    monitor.accept(action, request, {"pages": [page], "unavailable": []})
    assert monitor.table.rowCount() == 0
    monitor.set_enabled(False)
    monitor.close()


@pytest.mark.parametrize("dark",[False,True])
@pytest.mark.parametrize("size",[(900,650),(1200,800)])
def test_native_task_monitor_compact_theme_and_detail(dark, size, tmp_path):
    from qfluentwidgets import Theme

    from daedalus.desktop.theme import change_app_theme

    app=QApplication.instance() or QApplication([])
    change_app_theme(Theme.DARK if dark else Theme.LIGHT)
    monitor=LogicalTaskMonitor()
    try:
        monitor.set_accounts([{"id":"test","player":"Synthetic","world":"s1"}])
        monitor.set_enabled(True)
        monitor.resize(*size)
        monitor.show()
        app.processEvents()
        rid="12345678-1234-4234-8234-123456789abc"
        row={"logical_task_id":rid,"operation":"fillCityWarehouse","receipt_status":"started",
             "execution_status":None,"queue":None,"last_observed_at":1700000000,"observation_gap":True}
        monitor.accept("logical_tasks_scope",{"nonce":monitor._nonce},{
            "pages":[{"account_id":"test","tasks":[row],"summary":{"active":0,"waiting":0,"attention":1,"history":0},
                "next_cursor":None,"observation_degraded":True}],"unavailable":[]})
        monitor.table.selectRow(0)
        monitor.accept("logical_task_detail",{"nonce":monitor._nonce},{
            "detail":{**row,"account_id":"test","configuration":{"amount":500},
                      "domain_metrics":{"transport":{"delivered":None}},
                      "runs":[],"timeline_truncated":False,"observation_degraded":True},
            "timeline":{"events":[{"observed_at":1700000000,"receipt_status":"started"}],"next_cursor":None}})
        assert monitor.table.item(0,2).text()=="Unknown"
        assert monitor.table.item(0,3).text()=="started"
        assert monitor.views["Statistics"].topLevelItemCount()==1
        assert all(view.accessibleName() for view in monitor.views.values())
        assert monitor.grab().save(str(tmp_path/"native-tasks.png"))
        assert monitor.width()==size[0]
    finally:
        monitor.close()
        change_app_theme(Theme.LIGHT)

def test_same_scope_authorized_stale_refresh_and_pagination_retry():
    app = QApplication.instance() or QApplication([])
    monitor = LogicalTaskMonitor()
    calls = []
    monitor.requested.connect(lambda action, request: calls.append((action, request)))
    try:
        monitor.set_accounts([{"id": "test", "player": "Test", "world": "s1"},
                              {"id": "other", "player": "Other", "world": "s2"}])
        monitor.set_enabled(True)
        monitor.world.setCurrentIndex(1)
        action, request = calls[-1]
        row = {"logical_task_id": "12345678-1234-4234-8234-123456789abc",
               "operation": "fillCityWarehouse", "receipt_status": "queued",
               "execution_status": None, "queue": {"position": 1}, "last_observed_at": 1700000000}
        page = {"account_id": "test", "tasks": [row], "summary": {
            "active": 0, "waiting": 1, "attention": 0, "history": 0},
            "next_cursor": "next", "observation_degraded": False}
        monitor.accept(action, request, {"pages": [page], "unavailable": []})
        monitor._reload()
        assert monitor.table.rowCount() == 1
        action, request = calls[-1]
        monitor.accept(action, request, {"pages": [], "unavailable": ["test"],
                                         "retainable": ["test"]})
        assert monitor.table.rowCount() == 1
        assert monitor.table.item(0, 4).text() == "Stale"
        assert not monitor.older.isEnabled()
        assert not monitor.export.isEnabled()
        assert "Waiting 1" not in monitor.summary.text()
        monitor._reload()
        action, request = calls[-1]
        monitor.accept(action, request, {"pages": [page], "unavailable": []})
        monitor._load_older()
        assert monitor._older
        action, request = calls[-1]
        monitor.unavailable(request, skipped=True)
        assert not monitor._older
        assert monitor.older.isEnabled()
        monitor._load_older()
        action, request = calls[-1]
        monitor.accept(action, request, {**page, "tasks": [], "next_cursor": None})
        assert not monitor._older
        monitor._reload()
        action, request = calls[-1]
        monitor.accept(action, request, {"pages": [{**page, "next_cursor": "next"}], "unavailable": []})
        monitor._load_older()
        action, request = calls[-1]
        assert action == "logical_task_page"
        monitor.unavailable(request)
        assert not monitor._older
        assert monitor.table.rowCount() == 0
        monitor._reload()
        action, request = calls[-1]
        monitor.accept(action, request, {"pages": [], "unavailable": ["test"]})
        assert monitor.table.rowCount() == 0
        monitor.world.setCurrentIndex(2)
        monitor.accept(action, request, {"pages": [page], "unavailable": []})
        assert monitor.table.rowCount() == 0
    finally:
        monitor.close()
        monitor.deleteLater()
        app.processEvents()

def _management_monitor(status="running"):
    app = QApplication.instance() or QApplication([])
    monitor = LogicalTaskMonitor()
    calls = []
    monitor.requested.connect(lambda action, request: calls.append((action, request)))
    monitor.set_accounts([{"id": "test", "player": "Synthetic", "world": "s1"},
                          {"id": "other", "player": "Other", "world": "s2"}])
    monitor.set_enabled(True)
    monitor.set_management_enabled(True)
    monitor._reload()
    action, request = calls[-1]
    rid = "12345678-1234-4234-8234-123456789abc"
    row = {"logical_task_id": rid, "operation": "fillCityWarehouse",
           "receipt_status": "queued" if status == "queued" else "started",
           "execution_status": None if status == "queued" else status,
           "queue": {"lane": "transport", "position": 1} if status == "queued" else None,
           "last_observed_at": 1700000000}
    page = {"account_id": "test", "tasks": [row],
            "summary": {"active": 1, "waiting": 0, "attention": 0, "history": 0},
            "next_cursor": None, "observation_degraded": False}
    monitor.accept(action, request, {"pages": [page], "unavailable": []})
    monitor.table.selectRow(0)
    action, request = calls[-1]
    monitor.accept(action, request, {
        "detail": {**row, "account_id": "test", "domain_metrics": None, "configuration": None,
                   "runs": [], "observation_gap": False, "timeline_truncated": False,
                   "observation_degraded": False},
        "timeline": {"events": [], "next_cursor": None},
    })
    return app, monitor, calls, rid


def test_management_requires_fresh_matching_running_record_and_explicit_confirmation(monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    _app, monitor, calls, rid = _management_monitor()
    try:
        assert monitor.manage.isEnabled()
        monitor._manage_selected()
        action, request = calls[-1]
        assert action == "logical_task_management"
        assert request["account_id"] == "test"
        assert not monitor.manage.isEnabled()
        task_id = "a" * 24
        confirmed = []
        monkeypatch.setattr(QMessageBox, "question", lambda *_args: confirmed.append(True) or QMessageBox.Yes)
        result = {"account_id": "test", "requests": [{"account_id": "test", "request_id": rid, "task": "fillCityWarehouse",
                                                       "status": "started", "task_id": task_id}],
                  "engine_tasks": [{"task_id": task_id, "task": "fillCityWarehouse", "status": "running"}]}
        monitor.accept(action, request, result)
        assert confirmed == [True]
        action, request = calls[-1]
        assert action == "logical_task_manage_action"
        assert request["management_action"] == "stop" and request["identifier"] == task_id
        assert request["account_id"] == "test"
        assert not monitor.manage.isEnabled()
        assert monitor.management_dispatch_current(request)
        monitor.accept(action, request, {"account_id": "test", "task_id": task_id, "status": "stopping"})
        assert monitor.table.rowCount() == 0
        assert "Refresh to verify" in monitor.summary.text()
    finally:
        monitor.close()


@pytest.mark.parametrize("failure", ["foreign", "unmatched", "changed", "scope", "permission"])
def test_management_blocks_unverified_target(monkeypatch, failure):
    from PySide6.QtWidgets import QMessageBox

    _app, monitor, calls, rid = _management_monitor()
    try:
        monitor._manage_selected()
        action, request = calls[-1]
        task_id = "b" * 24
        result = {"account_id": "other" if failure == "foreign" else "test",
                  "requests": [{"account_id": "test", "request_id": rid, "task": "fillCityWarehouse",
                                "status": "started", "task_id": task_id}],
                  "engine_tasks": [{"task_id": task_id if failure != "unmatched" else "c" * 24,
                                    "task": "fillCityWarehouse", "status": "running"}]}
        def confirm(*_args):
            if failure == "changed":
                monitor.table.clearSelection()
            return QMessageBox.Yes
        monkeypatch.setattr(QMessageBox, "question", confirm)
        if failure == "scope":
            monitor.world.setCurrentIndex(2)
        if failure == "permission":
            monitor.set_management_enabled(False)
        monitor.accept(action, request, result)
        assert not any(a == "logical_task_manage_action" for a, _ in calls)
    finally:
        monitor.close()


def test_management_queue_only_uses_verified_current_lane_and_request(monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    _app, monitor, calls, rid = _management_monitor("queued")
    try:
        assert monitor.manage.isEnabled()
        monitor._manage_selected()
        action, request = calls[-1]
        clicked = []
        def choose(dialog):
            buttons = {b.text(): b for b in dialog.buttons()}
            assert not buttons["Move earlier"].isEnabled()
            assert buttons["Move later"].isEnabled()
            clicked.append(buttons["Move later"])
            return 0
        monkeypatch.setattr(QMessageBox, "exec", choose)
        monkeypatch.setattr(QMessageBox, "clickedButton", lambda _dialog: clicked[-1])
        monitor.accept(action, request, {"account_id": "test", "queue_entries": [
            {"request_id": rid, "task": "fillCityWarehouse", "lane": "transport"},
            {"request_id": "22345678-1234-4234-8234-123456789abc", "task": "sendResources", "lane": "transport"},
            {"request_id": "32345678-1234-4234-8234-123456789abc", "task": "modifyProduction", "lane": "production"},
        ]})
        action, request = calls[-1]
        assert action == "logical_task_manage_action"
        assert request["management_action"] == "down" and request["identifier"] == rid
        monitor.unavailable(request)
        assert not monitor.manage.isEnabled()
        assert "outcome unconfirmed" in monitor.summary.text()
    finally:
        monitor.close()

@pytest.mark.parametrize("management_action", ["cancel", "up", "down", "stop"])
def test_monitor_worker_uses_existing_typed_client_methods(management_action):
    from unittest.mock import Mock

    from daedalus.desktop.app import APIWorker

    _app = QApplication.instance() or QApplication([])
    client = Mock()
    task_id = "a" * 24
    rid = "12345678-1234-4234-8234-123456789abc"
    identifier = task_id if management_action == "stop" else rid
    expected = {"account_id": "test", "task_id": task_id, "status": "stopping"} if management_action == "stop" else {
        "account_id": "test", "request_id": rid, "status": "canceled" if management_action == "cancel" else "queue_reordered"}
    client.stop_task.return_value = expected
    client.change_queued_task.return_value = expected
    worker = APIWorker(client, "logical_task_manage_action", task_payload={
        "account_id": "test", "identifier": identifier, "management_action": management_action})
    completed, failed = [], []
    worker.completed.connect(lambda action, result: completed.append(result))
    worker.failed.connect(lambda action, error: failed.append(error))
    worker.run()
    assert completed == [expected] and not failed
    if management_action == "stop":
        client.stop_task.assert_called_once_with("test", task_id)
        client.change_queued_task.assert_not_called()
    else:
        client.change_queued_task.assert_called_once_with("test", rid, management_action)
        client.stop_task.assert_not_called()


def test_monitor_management_dispatch_invalidated_by_selection_and_backend_reset(monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    _app, monitor, calls, rid = _management_monitor()
    try:
        monitor._manage_selected()
        action, request = calls[-1]
        monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
        monitor.accept(action, request, {"account_id": "test",
            "requests": [{"account_id": "test", "request_id": rid, "task": "fillCityWarehouse",
                          "status": "started", "task_id": "a" * 24}],
            "engine_tasks": [{"task_id": "a" * 24, "task": "fillCityWarehouse", "status": "running"}]})
        action, request = calls[-1]
        assert monitor.management_dispatch_current(request)
        monitor.table.clearSelection()
        assert not monitor.management_dispatch_current(request)
        monitor.reset_backend_context()
        assert not monitor.management_dispatch_current(request)
        assert not monitor.manage.isEnabled() and monitor.table.rowCount() == 0
    finally:
        monitor.close()
