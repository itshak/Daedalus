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
