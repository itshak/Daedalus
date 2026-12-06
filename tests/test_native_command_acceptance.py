"""Per-command native prerequisite and isolation acceptance, no live dispatch."""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("qfluentwidgets")
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

from daedalus.desktop.task_page import TasksPage
from daedalus.engine_registry import inspect_engine
from daedalus.operation_manifest import operation_workflow

CAPABILITIES = [{**item.to_dict(), "workflow": operation_workflow(item.name)} for item in inspect_engine()]
COMMANDS = [item["name"] for item in CAPABILITIES if item["workflow"]["desktop"] == "native"]


@pytest.mark.parametrize("task", COMMANDS)
def test_native_command_rejects_unavailable_and_foreign_account_readiness(task):
    app = QApplication.instance() or QApplication([])
    page = TasksPage(guided_workspace=True)
    try:
        page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": enabled}
                           for aid, enabled in (("alpha", True), ("beta", True), ("disabled", False))])
        page.set_capabilities(CAPABILITIES, True)
        assert page.select_task(task)
        page.select_account("alpha")
        launches = []
        for signal in (page.launch_requested, page.reviewed_batch_requested, page.batch_launch_requested):
            signal.connect(lambda *args: launches.append(args))
        assert "disabled" not in page._account_ids
        page.set_preflight({"account_id": "alpha", "task": task, "ready": False, "reason": "unavailable"})
        page.set_preflight({"account_id": "beta", "task": task, "ready": True})
        assert not page.start_button.isEnabled()
        assert not page.queue_review_button.isEnabled()
        page._start()
        page._start_reviewed_batch()
        assert not launches
        page.select_account("beta")
        page.set_preflight({"account_id": "alpha", "task": task, "ready": True})
        assert not page.start_button.isEnabled()
        page.set_preflight_unavailable()
        assert not page.confirm_box.isChecked()
        assert not page.start_button.isEnabled()
        assert not page.review_queue_start.isEnabled()
        assert not launches
    finally:
        page.close()
        page.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()
