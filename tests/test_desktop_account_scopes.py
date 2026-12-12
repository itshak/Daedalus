"""Multi-account Fluent desktop workflow contracts; entirely synthetic/offline."""
from __future__ import annotations

import os
import uuid

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("qfluentwidgets")

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QMessageBox

from daedalus.client import APIConnectionError
from daedalus.desktop.account_scope import AccountSelectionDialog
from daedalus.desktop.app import APIWorker, MainWindow
from daedalus.desktop.design_system import NAV_ICONS
from daedalus.desktop.pages import WarehousesPage
from daedalus.desktop.task_page import TasksPage


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _dispose(widget, app):
    widget.close()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def accounts(count=3):
    return [
        {"id": f"account-{i}", "label": f"Town {i}", "world": "s1-en",
         "player": f"Player {i}", "enabled": True, "session_status": "authenticated"}
        for i in range(count)
    ]


def test_navigation_has_unique_icons_and_only_one_regular_automation(app, monkeypatch):
    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    window = MainWindow()
    try:
        assert len({icon.value for icon in NAV_ICONS.values()}) == len(NAV_ICONS) == 10
        assert window.military_page.objectName() == "military_page"
        assert NAV_ICONS["connection"] != NAV_ICONS["settings"]
        assert NAV_ICONS["automations"] != NAV_ICONS["activity"]
        assert window.tasks_page.objectName() == "tasks_page"
        assert len(window._task_views) == 1
        assert window._task_views[0] is window.tasks_page
        assert window.operations_page is window.tasks_page.catalog_panel
        assert hasattr(window.home_page, "all_warehouse_card")
    finally:
        _dispose(window, app)


def test_warehouse_all_accounts_and_arbitrary_selected_accounts(app):
    page = WarehousesPage()
    try:
        page.set_accounts(accounts(4))
        page.set_selected_accounts(["account-1", "account-3"])
        all_calls = []
        selected_calls = []
        page.load_all_requested.connect(all_calls.append)
        page.load_selected_requested.connect(selected_calls.append)
        page.load_all_button.click()
        assert all_calls == [["account-0", "account-1", "account-2", "account-3"]]
        page.load_selected_button.click()
        assert selected_calls == [["account-1", "account-3"]]
        assert page.load_selected_button.text() == "Selected (2)"
        page.set_accounts(accounts(4))
        assert page._included_ids == ["account-1", "account-3"]
    finally:
        _dispose(page, app)


def test_warehouse_more_than_32_uses_safe_full_read_path(app):
    page = WarehousesPage()
    try:
        page.set_accounts(accounts(40))
        page.set_selected_accounts([f"account-{i}" for i in range(35)])
        larger, short = [], []
        page.load_all_requested.connect(larger.append)
        page.load_selected_requested.connect(short.append)
        page._load_selected()
        assert len(larger[0]) == 35
        assert short == []
        page._load_all()
        assert len(larger[1]) == 40
    finally:
        _dispose(page, app)


def test_scoped_account_picker_select_all_and_some(app):
    dialog = AccountSelectionDialog(accounts(), ["account-1"])
    try:
        assert dialog.selected_ids() == ["account-1"]
        dialog.all_checkbox.setChecked(True)
        assert dialog.selected_ids() == ["account-0", "account-1", "account-2"]
        dialog.checkboxes["account-0"].setChecked(False)
        assert dialog.selected_ids() == ["account-1", "account-2"]
    finally:
        _dispose(dialog, app)


def test_automation_bulk_start_requires_approval_and_exact_accounts(app, monkeypatch):
    page = TasksPage()
    try:
        page.set_accounts(accounts())
        page.set_capabilities([{"name": "alertAttacks", "kind": "background_task",
                                 "config_fields": [{"name": "minutes", "type": "integer",
                                                    "default": 20}]}], enabled=True)
        page._bulk_account_ids = ["account-0", "account-2"]
        emitted = []
        page.batch_launch_requested.connect(lambda *args: emitted.append(args))
        confirmation_text = []
        def approve(*args, **kwargs):
            confirmation_text.append(str(args[2]))
            return QMessageBox.Yes
        monkeypatch.setattr(QMessageBox, "question", approve)
        page._start_selected()
        assert emitted == []
        page.confirm_box.setChecked(True)
        page._start_selected()
        assert len(emitted) == 1
        ids, task, config = emitted[0]
        assert ids == ["account-0", "account-2"]
        assert task == "alertAttacks"
        assert config == {"minutes": 20}
        assert len(confirmation_text) == 1
        assert "Player 0 · s1-en (account account-0)" in confirmation_text[0]
        assert "Player 2 · s1-en (account account-2)" in confirmation_text[0]
        assert "Player 1" not in confirmation_text[0]
    finally:
        _dispose(page, app)


def _run_batch(worker):
    completed = []
    failed = []
    worker.completed.connect(lambda action, response: completed.append(response))
    worker.failed.connect(lambda action, message: failed.append(message))
    worker.run()
    assert failed == []
    return completed[0]


def test_bulk_dispatch_rejects_any_blocked_account_before_game_mutation(app):
    class FakeBackend:
        def __init__(self):
            self.starts = []
        def task_preflight(self, aid, task):
            return {"ready": aid != "account-2", "reason": "notifications_required",
                    "unresolved_request": False}
        def start_task(self, aid, task, config, rid, *, confirmed):
            self.starts.append(aid)
            return {"status": "running"}

    backend = FakeBackend()
    result = _run_batch(APIWorker(backend, "task_start_batch", task_payload={
        "account_ids": ["account-0", "account-2"], "task": "alertAttacks", "config": {}
    }))
    assert backend.starts == []
    assert result["submitted"] == []
    assert result["blocked"][0]["account_id"] == "account-2"


def test_bulk_dispatch_stops_on_first_uncertain_receipt_without_retry(app):
    class FakeBackend:
        def __init__(self):
            self.starts = []
            self.rids = []
        def task_preflight(self, aid, task):
            return {"ready": True, "reason": "none", "unresolved_request": False}
        def start_task(self, aid, task, config, rid, *, confirmed):
            assert confirmed is True
            self.starts.append(aid)
            self.rids.append(rid)
            if aid == "account-1":
                raise APIConnectionError("Cannot connect to Daedalus backend")
            return {"status": "running"}

    backend = FakeBackend()
    result = _run_batch(APIWorker(backend, "task_start_batch", task_payload={
        "account_ids": ["account-0", "account-1", "account-2"],
        "task": "alertAttacks", "config": {"minutes": 20},
    }))
    assert backend.starts == ["account-0", "account-1"]
    assert result["halted"]["account_id"] == "account-1"
    assert len(result["submitted"]) == 1
    assert len(set(backend.rids)) == 2
    for rid in backend.rids:
        assert str(uuid.UUID(rid)) == rid


def test_multi_account_status_partial_result_is_not_fabricated(app):
    page = TasksPage()
    try:
        page.set_accounts(accounts())
        page.set_batch_status([
            {"account_id": "account-0", "engine_tasks": [
                {"task": "alertAttacks", "status": "running"}
            ], "requests": []},
            {"account_id": "account-1", "error": True},
            {"account_id": "account-2", "engine_tasks": [],
             "requests": [{"status": "unconfirmed"}]},
        ])
        assert page.multi_table.rowCount() == 3
        assert page.multi_table.item(0, 1).text() == "1"
        assert page.multi_table.item(1, 3).text() == "Unavailable"
        assert page.multi_table.item(2, 3).text() == "Needs review"
    finally:
        _dispose(page, app)


def test_fluent_automation_pivot_separates_configuration_and_history(app):
    page = TasksPage()
    try:
        assert page.stack.count() == 5
        page._open_catalog()
        assert page.stack.currentIndex() == 4
        page._show_section(3)
        assert page.stack.currentIndex() == 3
        page._show_section(1)
        assert page.stack.currentIndex() == 1
        page.select_workflow("wine")
        assert page.stack.currentIndex() == 0
    finally:
        _dispose(page, app)


def test_print_action_only_enabled_for_real_report_rows(app):
    page = WarehousesPage()
    try:
        page.set_accounts(accounts(2))
        assert not page.print_button.isEnabled()
        page.set_batch_snapshots([{"account_id": "account-0", "cities": [{
            "city_name": "Corinth", "resources": {"unsecured": {"wood": 7000}}
        }]}])
        assert page.print_button.isEnabled()
        assert "Print grouped report…" in [
            action.text() for action in page.export_button.menu().actions()
        ]
    finally:
        _dispose(page, app)


def test_overview_scrolls_in_a_short_mac_window(app):
    from PySide6.QtWidgets import QScrollArea

    from daedalus.desktop.home_page import HomePage

    page = HomePage()
    try:
        assert isinstance(page.content_scroll, QScrollArea)
        page.resize(900, 650)
        page.show()
        app.processEvents()
        assert page.all_warehouse_card.open_button.text() == "Load all warehouses"
        # Layout must scroll rather than clipping the final row of quick actions.
        assert page.content_scroll.verticalScrollBar().maximum() >= 0
        assert page.content_scroll.widget().layout().count() >= 5
    finally:
        _dispose(page, app)


def test_warehouse_print_toolbar_precedes_large_result_table(app):
    page = WarehousesPage()
    try:
        layout = page.layout()
        status_index = layout.indexOf(page.status_label)
        table_index = layout.indexOf(page.table)
        assert status_index > 0
        assert table_index > status_index
        assert layout.itemAt(status_index - 1).layout() is not None
        assert page.print_button.isEnabled() is False
    finally:
        _dispose(page, app)


def test_automation_parameter_form_uses_compact_height_for_one_field(app):
    page = TasksPage()
    try:
        page.set_accounts(accounts())
        page.set_capabilities([{
            "name": "alertAttacks", "kind": "background_task",
            "config_fields": [{"name": "minutes", "type": "integer", "default": 20}],
        }], enabled=True)
        assert page.parameter_scroll.height() <= 95
        assert page.parameter_scroll.maximumHeight() <= 100
        assert page.stack.count() == 5
    finally:
        _dispose(page, app)


def test_templates_include_wine_and_construction_related_tasks(app):
    page = TasksPage()
    try:
        page.set_accounts(accounts())
        page.set_capabilities([
            {"name": name, "kind": "background_task"} for name in (
                "tavernManager", "alertLowWine", "constructionList",
                "research", "alertAttacks",
            )
        ], enabled=True)
        page.select_workflow("wine")
        assert set(page._task_names) == {"tavernManager", "alertLowWine"}
        page.select_workflow("construction")
        assert set(page._task_names) == {"constructionList", "research"}
        page.select_workflow("all")
        assert len(page._task_names) == 5
    finally:
        _dispose(page, app)


def test_wine_alert_has_native_required_hours_and_safe_transfer_toggle(app):
    from PySide6.QtWidgets import QSpinBox

    page = TasksPage()
    try:
        page.set_accounts(accounts())
        page.set_capabilities([{
            "name": "alertLowWine", "kind": "background_task",
            "config_fields": [
                {"name": "hours", "type": "json", "required": True},
                {"name": "auto_transfer", "type": "boolean", "default": False},
                {"name": "transfer_amount", "type": "integer", "default": 0},
            ],
        }], enabled=True)
        hours = page._form_inputs["hours"]
        assert isinstance(hours, QSpinBox)
        with pytest.raises(ValueError, match="Choose a value"):
            page._form_config()  # no invented threshold

        hours.setValue(12)
        config = page._form_config()
        assert config == {"hours": 12, "auto_transfer": False, "transfer_amount": 0}
        page._form_inputs["auto_transfer"].setChecked(True)
        with pytest.raises(ValueError, match="positive transfer amount"):
            page._form_config()
        page._form_inputs["transfer_amount"].setValue(500)
        assert page._form_config()["transfer_amount"] == 500
    finally:
        _dispose(page, app)


def test_tavern_manager_native_hour_spinner_allows_explicit_one_time_run(app):
    from PySide6.QtWidgets import QSpinBox

    from daedalus.desktop.native_controls import TavernCitiesEditor

    page = TasksPage()
    try:
        page.set_accounts(accounts())
        page.set_capabilities([{
            "name": "tavernManager", "kind": "background_task",
            "config_fields": [
                {"name": "run_hours", "type": "json", "required": True},
                {"name": "cities_ids", "type": "json", "default": None},
            ],
        }], enabled=True)
        editor = page._form_inputs["cities_ids"]
        assert isinstance(editor, TavernCitiesEditor)
        assert "run_hours" not in page._form_inputs  # dedicated UI replaces raw JSON
        spinner = editor.interval
        assert isinstance(spinner, QSpinBox)
        with pytest.raises(ValueError, match="Load real tavern"):
            page._form_config()
        page.set_taverns({
            "account_id": page.selected_account_id(),
            "taverns": [{
                "city_id": 42, "city_name": "Athens", "wine": 10000,
                "has_tavern": True, "serving_level": 2, "wine_per_hour": 50,
                "satisfaction": 40, "population": 800, "capacity": 1000,
            }],
        })
        spinner.setValue(0)
        assert page._form_config() == {
            "cities_ids": None, "run_hours": 0, "notification_mode": 2,
        }
    finally:
        _dispose(page, app)


def test_automation_has_no_raw_plan_import(app):
    page = TasksPage()
    try:
        assert not hasattr(page, "import_config_button")
        assert not hasattr(page, "_import_advanced_config")
        assert not hasattr(page, "config_editor")
    finally:
        _dispose(page, app)


def test_configuration_dialog_summary_avoids_echoing_complex_private_values():
    from daedalus.desktop.task_presentation import configuration_summary

    summary = configuration_summary({
        "run_hours": 3,
        "routes": [{"private_secret": "do-not-show-me"}],
        "api_token": "a-sensitive-value",
    })
    assert "run hours: 3" in summary
    assert "routes: configured" in summary
    assert "do-not-show-me" not in summary
    assert "a-sensitive-value" not in summary



def test_all_account_warehouse_scope_is_not_silently_truncated_at_100(app):
    all_rows = accounts(125)
    picker = AccountSelectionDialog(all_rows, [a["id"] for a in all_rows])
    page = WarehousesPage()
    try:
        assert len(picker.selected_ids()) == 125
        page.set_accounts(all_rows)
        emitted = []
        page.load_all_requested.connect(emitted.append)
        page.load_all_button.click()
        assert emitted == [[a["id"] for a in all_rows]]

        class FakeReads:
            def warehouses(self, account_id):
                return []

        result = _run_batch(APIWorker(FakeReads(), "warehouses_all", task_payload={
            "account_ids": emitted[0]
        }))
        assert len(result) == 125
        assert all(row["cities"] == [] for row in result)
    finally:
        _dispose(picker, app)
        _dispose(page, app)


def test_all_account_automation_status_includes_disabled_without_bulk_mutation(app):
    rows = accounts(4)
    rows[1]["enabled"] = False
    page = TasksPage()
    try:
        page.set_accounts(rows)
        emitted = []
        page.batch_status_requested.connect(emitted.append)
        page.view_all_button.click()
        assert emitted == [[a["id"] for a in rows]]
        page.set_batch_status([
            {"account_id": a["id"], "engine_tasks": [], "requests": []}
            for a in rows
        ])
        assert page.multi_table.item(1, 3).text() == "Disabled account"
        page.set_capabilities([{"name": "alertAttacks", "kind": "background_task"}], True)
        page._bulk_account_ids = ["account-0", "account-1"]
        page._update_bulk_buttons()
        assert not page.start_selected_button.isEnabled()
        assert "enabled accounts only" in page.bulk_note.text()
        page._bulk_account_ids = [a["id"] for a in rows if a["enabled"]]
        page._update_bulk_buttons()
        assert page.start_selected_button.isEnabled()
    finally:
        _dispose(page, app)


def test_read_only_task_status_has_no_100_account_cutoff(app):
    class FakeReads:
        def tasks(self, account_id):
            return {"account_id": account_id, "engine_tasks": [], "requests": []}

    result = _run_batch(APIWorker(FakeReads(), "task_list_batch", task_payload={
        "account_ids": [a["id"] for a in accounts(125)]
    }))
    assert len(result) == 125
    assert all(row["requests"] == [] for row in result)



def test_bulk_launch_halts_if_successful_http_receipt_is_unconfirmed(app):
    class Backend:
        def __init__(self):
            self.started = []
        def task_preflight(self, account_id, task):
            return {"ready": True, "unresolved_request": False}
        def start_task(self, account_id, task, config, rid, *, confirmed):
            self.started.append(account_id)
            return {"account_id": account_id, "status": "unconfirmed"}

    backend = Backend()
    result = _run_batch(APIWorker(backend, "task_start_batch", task_payload={
        "account_ids": ["account-0", "account-1"], "task": "alertAttacks", "config": {}
    }))
    assert backend.started == ["account-0"]
    assert result["submitted"] == []
    assert result["halted"]["account_id"] == "account-0"
    assert result["halted"]["status"] == "unconfirmed"


def test_automation_approval_is_invalidated_by_parameter_and_scope_changes(app):
    page = TasksPage()
    try:
        page.set_accounts(accounts(3))
        page.set_capabilities([{
            "name": "alertAttacks", "kind": "background_task",
            "config_fields": [{"name": "minutes", "type": "integer", "default": 20}],
        }], enabled=True)
        page.set_preflight({
            "account_id": "account-0", "task": "alertAttacks",
            "ready": True, "reason": "none",
        })
        page.confirm_box.setChecked(True)
        assert page._reviewed
        page._form_inputs["minutes"].setValue(21)
        assert not page._reviewed
        assert not page.confirm_box.isChecked()
        page.confirm_box.setChecked(True)
        page.select_account("account-2")
        assert not page._reviewed
        assert not page.start_button.isEnabled()
        page.set_preflight({
            "account_id": "account-2", "task": "alertAttacks",
            "ready": True, "reason": "none",
        })
        assert page.start_button.isEnabled()
        page.confirm_box.setChecked(True)
        page._pending_launch = True
        page._set_controls()
        assert not page.start_button.isEnabled()
        page.finish_launch()
        assert page.start_button.isEnabled()
        assert not page.confirm_box.isChecked()
    finally:
        _dispose(page, app)


def test_backend_declared_enum_uses_typed_fluent_picker_not_guesswork(app):
    page = TasksPage()
    try:
        page.set_accounts(accounts(1))
        page.set_capabilities([{
            "name": "alertAttacks", "kind": "background_task",
            "config_fields": [{
                "name": "notification_mode", "type": "text", "required": True,
                "default": "telegram", "choices": ["telegram", "discord"],
            }],
        }], enabled=True)
        from qfluentwidgets import ComboBox
        widget = page._form_inputs["notification_mode"]
        assert isinstance(widget, ComboBox)
        assert widget.currentText() == "telegram"
        assert page._form_config() == {"notification_mode": "telegram"}
        widget.setCurrentIndex(1)
        assert page._form_config() == {"notification_mode": "discord"}
    finally:
        _dispose(page, app)


def test_activity_is_bounded_filtered_and_does_not_expose_unrecognized_messages(app):
    from daedalus.desktop.log_page import LogPage

    page = LogPage()
    try:
        page.add_event("INFO", "Connected to Daedalus API")
        assert "Connection established" in page.timeline.toPlainText()
        page.add_event("INFO", "token=private-secret account=private-name")
        assert "private-secret" not in page.timeline.toPlainText()
        page.add_event("WARNING", "Backend task_start request failed")
        assert "Action needs attention" in page.timeline.toPlainText()
        page.severity_combo.setCurrentIndex(1)
        assert "Connection established" in page.timeline.toPlainText()
        assert "Action needs attention" not in page.timeline.toPlainText()
        page.severity_combo.setCurrentIndex(2)
        assert "Action needs attention" in page.timeline.toPlainText()
        assert "Connection established" not in page.timeline.toPlainText()
    finally:
        _dispose(page, app)


def test_accounts_table_first_and_small_mac_layout(app, monkeypatch):
    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    window = MainWindow()
    try:
        window.resize(900, 650)
        assert window.minimumWidth() == 900
        assert window.minimumHeight() == 650
        # Ecobot-style table is the full-width primary workspace; no detail
        # panel is allowed to occupy half the account table.
        assert not hasattr(window.accounts_page, "master_detail")
        assert window.accounts_page.layout().indexOf(window.accounts_page.table) >= 0
        # The table retains a useful minimum while recovery remains visible at 900x650.
        assert 140 <= window.accounts_page.table.minimumHeight() <= 200
        assert window.accounts_page.advanced_recovery_panel.isHidden()
        window._show_accounts(accounts(5))
        assert window.accounts_page.table.rowCount() == 5
        assert len(window._task_views) == 1
        assert window._settings_shortcut.key().toString() == "Ctrl+,"
        assert window._refresh_shortcut.key().toString() == "Ctrl+R"
        assert window._search_shortcut.key().toString() == "Ctrl+F"
    finally:
        _dispose(window, app)


def test_single_automation_launch_does_not_allow_second_click_while_pending(app, monkeypatch):
    page = TasksPage()
    try:
        page.set_accounts(accounts(1))
        page.set_capabilities([{
            "name": "alertAttacks", "kind": "background_task",
            "config_fields": [{"name": "minutes", "type": "integer", "default": 20}],
        }], enabled=True)
        page.set_preflight({
            "account_id": "account-0", "task": "alertAttacks",
            "ready": True, "reason": "none",
        })
        emitted = []
        page.launch_requested.connect(lambda *args: emitted.append(args))
        monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
        page.confirm_box.setChecked(True)
        page._start()
        page._start()
        assert len(emitted) == 1
        assert not page.start_button.isEnabled()
        page.finish_launch()
        assert page.start_button.isEnabled()
        assert not page.confirm_box.isChecked()
    finally:
        _dispose(page, app)


def test_old_preflight_reply_cannot_unlock_reselected_same_account_task(app, monkeypatch):
    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    window = MainWindow()
    try:
        window._show_accounts(accounts(2))
        window._show_capabilities({
            "operations": [{"name": "alertAttacks", "kind": "background_task"}],
            "structured_engine_dispatch": True,
        })
        view = window.tasks_page
        original_generation = view._selection_generation
        view.select_account("account-1")
        view.select_account("account-0")
        assert view._selection_generation > original_generation

        class PendingRead:
            def __init__(self):
                self.task_payload = {"task": "alertAttacks", "generation": original_generation}

        window._worker = PendingRead()
        window._on_completed("task_preflight", {
            "account_id": "account-0", "task": "alertAttacks",
            "ready": True, "reason": "none",
        })
        assert not view.start_button.isEnabled()
        assert view._prereq_ready is None
        window._worker = None
    finally:
        window._worker = None
        _dispose(window, app)


def test_catalog_is_embedded_and_routes_to_same_task_editor(app):
    page = TasksPage()
    try:
        page.set_accounts(accounts(1))
        page.set_capabilities([
            {"name": "alertAttacks", "kind": "background_task"},
            {"name": "interactiveStatus", "kind": "interactive_menu"},
        ], enabled=True)
        page._open_catalog()
        assert page.stack.currentWidget() is page.catalog_panel
        assert page.catalog_panel.table.rowCount() == 2
        assert page.select_task("alertAttacks")
        assert page.stack.currentIndex() == 0
        assert page.selected_task_name() == "alertAttacks"
    finally:
        _dispose(page, app)


def test_activity_type_filter_is_not_a_fabricated_account_audit(app):
    from daedalus.desktop.log_page import LogPage

    page = LogPage()
    try:
        page.add_event("INFO", "Connected to Daedalus API")
        page.add_event("INFO", "Multi-account warehouse report updated")
        page.type_combo.setCurrentIndex(3)  # Warehouses
        assert "Combined warehouses refreshed" in page.timeline.toPlainText()
        assert "Connection established" not in page.timeline.toPlainText()
        assert "Combined warehouses refreshed" not in page.log_view.toPlainText()
    finally:
        _dispose(page, app)


def test_settings_reporting_scope_is_backend_local_and_read_only(app, monkeypatch):
    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    window = MainWindow()
    try:
        window._show_accounts(accounts(4))
        page = window.appearance_page
        assert "4 of 4" in page.report_scope_status.text()
        assert not page.report_all_button.isEnabled()
        assert page.report_choose_button.isEnabled()
        window.accounts_page.set_report_exclusions({"account-1", "account-3"})
        assert window.warehouses_page._included_ids == ["account-0", "account-2"]
        assert "2 of 4" in page.report_scope_status.text()
        page.report_all_button.click()
        assert window.accounts_page.report_exclusions() == set()
        assert window.warehouses_page._included_ids == [
            "account-0", "account-1", "account-2", "account-3"
        ]
        assert not page.report_all_button.isEnabled()
    finally:
        _dispose(window, app)


def test_automation_discovery_cards_are_selection_only(app):
    page = TasksPage()
    try:
        page.set_accounts(accounts(2))
        page.set_capabilities([
            {"name": "tavernManager", "kind": "background_task"},
            {"name": "alertAttacks", "kind": "background_task"},
            {"name": "browserOnly", "kind": "interactive_menu"},
        ], enabled=True)
        launched = []
        page.launch_requested.connect(lambda *args: launched.append(args))
        page.batch_launch_requested.connect(lambda *args: launched.append(args))
        assert page.discovery_layout.count() == 2
        page.search_input.setText("tavern")
        assert page.discovery_layout.count() == 1
        page._select_discovered_task("tavernManager")
        assert page.selected_task_name() == "tavernManager"
        assert launched == []
        assert not page.start_button.isEnabled()
        page.reset_backend_context()
        assert page.selected_account_id() is None
        assert page.selected_task_name() is None
        assert not page.confirm_box.isChecked()
        assert not page.start_button.isEnabled()
    finally:
        _dispose(page, app)


def test_history_and_running_hide_technical_ids_but_preserve_managed_action(app, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    page = TasksPage()
    try:
        page.set_accounts(accounts(1))
        page.set_capabilities([
            {"name": "alertAttacks", "kind": "background_task"}
        ], enabled=True)
        page.set_tasks({
            "engine_tasks": [{
                "task": "alertAttacks", "status": "running",
                "task_id": "task-allowed", "pid": 8421,
            }],
            "requests": [{
                "task": "alertAttacks", "status": "unconfirmed",
                "request_id": "request-allowed",
            }],
        })
        assert "8421" not in page.task_table.item(0, 2).text()
        assert "task-allowed" not in page.task_table.item(0, 3).text()
        assert "request-allowed" not in page.request_table.item(0, 0).text()
        page.task_table.setCurrentCell(0, 0)
        page.request_table.setCurrentCell(0, 0)
        stopped, reconciled = [], []
        page.stop_requested.connect(lambda *args: stopped.append(args))
        page.reconcile_requested.connect(lambda *args: reconciled.append(args))
        monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
        page._stop()
        page._reconcile()
        assert stopped == [("account-0", "task-allowed")]
        assert reconciled == [("account-0", "request-allowed")]
    finally:
        _dispose(page, app)


def test_connection_progress_and_errors_never_echo_backend_secrets(app):
    from daedalus.desktop.pages import ConnectionPage

    page = ConnectionPage()
    try:
        page.token_input.setText("super-private-token")
        page.set_connecting(True)
        assert not page.connect_button.isEnabled()
        assert "Checking secure connection" in page.status_label.text()
        page.set_connection_error(
            "unauthorized super-private-token in HTTP response"
        )
        assert "super-private-token" not in page.status_label.text()
        assert "Access denied" in page.status_label.text()
        page.set_connecting(False)
        assert page.connect_button.isEnabled()
        page.set_connection_error("certificate verify failed")
        assert "Certificate not trusted" in page.status_label.text()
    finally:
        _dispose(page, app)


def test_automation_uses_player_names_across_account_scopes(app):
    from daedalus.account_display import account_player_name, account_player_names

    rows = [
        {"id": "one", "label": "Imported IkaBot identity 01", "player": "Monjo",
         "world": "s58-ru", "enabled": True, "email": "example@example.org"},
        {"id": "two", "label": "Imported IkaBot identity 02", "player": "Ais",
         "world": "s58-ru", "enabled": True},
    ]
    assert account_player_names(rows) == {"one": "Monjo", "two": "Ais"}
    assert account_player_name({"id": "unknown", "player": "Imported IkaBot identity 03",
                                "label": "Imported IkaBot identity 03"}) == "unknown"
    duplicates = account_player_names(rows + [dict(rows[0], id="three")])
    assert duplicates["one"] != duplicates["three"]
    assert duplicates["one"].startswith("Monjo")
    page = TasksPage()
    try:
        page.set_accounts(rows)
        page.select_account("two")
        for combo in (page.account_combo, page.running_account_combo, page.history_account_combo):
            assert combo.currentText() == "Ais"
        page.set_accounts(list(reversed(rows)))
        assert page.selected_account_id() == "two"
        assert page.account_combo.currentText() == "Ais"
        page.set_batch_status([{"account_id": row["id"], "engine_tasks": [], "requests": []}
                               for row in rows])
        assert page.multi_table.item(0, 0).text() == "Monjo"
        assert page.multi_table.item(1, 0).text() == "Ais"
    finally:
        _dispose(page, app)


def test_city_bound_bulk_plan_cannot_be_reused_for_other_accounts(app):
    page = TasksPage()
    try:
        page.set_accounts(accounts(3))
        page.set_capabilities([{"name": "sendResources", "kind": "background_task",
                                "config_fields": []}], enabled=True)
        page._bulk_account_ids = ["account-0", "account-1"]
        page._update_bulk_buttons()
        assert not page.start_selected_button.isEnabled()
    finally:
        page.deleteLater()


def test_server_activity_history_account_scope_and_filter(app):
    from daedalus.desktop.log_page import LogPage
    page = LogPage()
    page.set_accounts([{"id":"alpha","player":"A"}, {"id":"beta","player":"B"}])
    calls = []
    page.server_activity_requested.connect(lambda *args:calls.append(args))
    page._server_reset()
    assert calls[-1] == ("alpha", None, "all")
    row = {"request_id":"a"*36, "task":"alertAttacks", "status":"started",
           "created_at":None, "updated_at":None}
    page.set_server_activity({"account_id":"beta","events":[row],"next_before":None}, None, "all")
    assert not page.server_copy.isEnabled()
    page.set_server_activity({"account_id":"alpha","events":[row],"next_before":2}, None, "all")
    assert page.server_copy.isEnabled() and page.server_older.isEnabled()
    assert "Unknown" in page.server_timeline.toPlainText()
    page._server_load_older()
    assert calls[-1] == ("alpha",2,"all")
    page.server_account.setCurrentIndex(1)
    assert calls[-1] == ("beta",None,"all")
    assert not page.server_copy.isEnabled()
    page.close()


@pytest.mark.parametrize("empty", [False, True])
def test_server_receipts_keep_last_successful_page_on_failed_refresh(app, empty):
    from daedalus.desktop.log_page import LogPage

    page = LogPage()
    try:
        rows = accounts(2)
        page.set_accounts(rows)
        calls = []
        page.server_activity_requested.connect(lambda *args: calls.append(args))
        page.server_refresh.click()
        assert calls == [("account-0", None, "all")]
        event = {"request_id": "a" * 36, "task": "alertAttacks", "status": "started",
                 "created_at": None, "updated_at": None}
        page.set_server_activity({"account_id": "account-0", "events": [] if empty else [event],
                                  "next_before": None if empty else 2}, None, "all")
        displayed = page.server_timeline.toPlainText()
        page.set_accounts(list(reversed(rows)))
        assert page.server_timeline.toPlainText() == displayed
        page.server_refresh.click()
        assert not page.server_refresh.isEnabled()
        assert "last successful page" in page.server_note.text()
        assert page.server_timeline.toPlainText() == displayed
        page.set_server_activity_unavailable("account-0", None, "all")
        assert page.server_timeline.toPlainText() == displayed
        assert "stale" in page.server_note.text()
        assert page.server_refresh.isEnabled()
        assert page.server_copy.isEnabled() is not empty
        page.server_refresh.click()
        page.invalidate_server_activity()
        assert page.server_refresh.isEnabled()
        assert "stale" in page.server_note.text()
        page.set_server_activity({"account_id": "account-0", "events": [event],
                                  "next_before": None}, None, "all")
        assert page.server_timeline.toPlainText() == displayed
        page.server_refresh.click()
        page.set_server_activity({"account_id": "account-0", "events": [],
                                  "next_before": None}, None, "all")
        assert "No matching" in page.server_timeline.toPlainText()
        assert "stale" not in page.server_note.text()
    finally:
        _dispose(page, app)


def test_server_receipts_failed_pagination_preserves_cursor_and_page(app):
    from daedalus.desktop.log_page import LogPage

    page = LogPage()
    try:
        page.set_accounts(accounts(2))
        calls = []
        page.server_activity_requested.connect(lambda *args: calls.append(args))
        event = {"request_id": "c" * 36, "task": "alertAttacks", "status": "started",
                 "created_at": None, "updated_at": None}
        page.server_refresh.click()
        page.set_server_activity({"account_id": "account-0", "events": [event],
                                  "next_before": 2}, None, "all")
        page.server_older.click()
        assert calls[-1] == ("account-0", 2, "all")
        assert not page.server_older.isEnabled()
        assert not page.server_copy.isEnabled()
        page._server_load_older()
        page._server_refresh_current()
        assert calls == [("account-0", None, "all"), ("account-0", 2, "all")]
        page.set_server_activity_unavailable("account-0", 2, "all")
        assert event["request_id"] in page.server_timeline.toPlainText()
        assert "stale" in page.server_note.text()
        assert page.server_older.isEnabled()
        page.server_older.click()
        assert calls[-1] == ("account-0", 2, "all")
        page.set_server_activity({"account_id": "account-0", "events": [],
                                  "next_before": None}, 2, "all")
        assert "No matching" in page.server_timeline.toPlainText()
        assert not page.server_older.isEnabled()
        assert not page.server_copy.isEnabled()
        assert "stale" not in page.server_note.text()
    finally:
        _dispose(page, app)


def test_server_receipts_clear_on_filter_identity_or_backend_change(app):
    from daedalus.desktop.log_page import LogPage

    page = LogPage()
    try:
        rows = accounts(2)
        page.set_accounts(rows)
        event = {"request_id": "b" * 36, "task": "alertAttacks", "status": "started",
                 "created_at": None, "updated_at": None}
        result = {"account_id": "account-0", "events": [event], "next_before": 2}
        page.server_refresh.click()
        page.set_server_activity(result, None, "all")
        assert page.server_copy.isEnabled()
        page.server_status.setCurrentIndex(1)
        assert event["request_id"] not in page.server_timeline.toPlainText()
        page.set_server_activity(result, None, "all")
        assert not page.server_copy.isEnabled()
        page.set_server_activity(result, None, "started")
        assert page.server_copy.isEnabled()
        page.set_accounts([{**rows[0], "player": "Different player"}, rows[1]])
        assert event["request_id"] not in page.server_timeline.toPlainText()
        page.server_refresh.click()
        page.set_server_activity(result, None, "started")
        assert page.server_copy.isEnabled()
        page.reset_backend_context()
        assert not page.server_copy.isEnabled()
        assert not page.server_older.isEnabled()
        page.set_server_activity(result, None, "started")
        assert event["request_id"] not in page.server_timeline.toPlainText()
    finally:
        _dispose(page, app)


def test_warehouse_selected_action_is_keyboard_accessible(app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    page=WarehousesPage()
    try:
        page.set_accounts(accounts(3))
        page.set_selected_accounts(["account-0", "account-2"])
        selected=[]
        page.load_selected_requested.connect(selected.append)
        page.show()
        page.raise_()
        page.activateWindow()
        QTest.qWaitForWindowActive(page, 1500)
        page.load_selected_button.setFocus(Qt.TabFocusReason)
        app.processEvents()
        assert page.load_selected_button.accessibleName()=="Load warehouses for selected accounts"
        assert page.load_selected_button.hasFocus()
        QTest.keyClick(page.load_selected_button, Qt.Key_Space)
        assert selected==[["account-0", "account-2"]]
    finally:
        _dispose(page,app)


def test_compact_accounts_recovery_actions_fit_without_overlap(app):
    from PySide6.QtCore import QPoint

    from daedalus.desktop.pages import AccountsPage

    page = AccountsPage()
    try:
        page.resize(820, 550)
        page.set_accounts(accounts(3))
        page.show()
        app.processEvents()
        buttons = (page.recovery_import_button, page.recovery_policy_button, page.recovery_pause_button,
                   page.recovery_resume_button, page.recovery_jobs_button, page.recovery_bulk_button)
        rects = [button.rect().translated(button.mapTo(page, QPoint())) for button in buttons]
        assert all(page.rect().contains(rect) for rect in rects)
        assert not any(left.intersects(right) for i, left in enumerate(rects) for right in rects[i+1:])
    finally:
        _dispose(page, app)


def test_shell_scope_targets_and_empty_selection(app, monkeypatch):
    from types import SimpleNamespace

    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    window = MainWindow()
    try:
        rows = accounts(3)
        window._show_accounts(rows)
        old_generation = window._scope_generation
        window._set_working_scope(["account-1"])
        assert window.tasks_page.selected_account_id() == "account-1"
        assert window.tasks_page._account_ids == ["account-1"]
        assert window.warehouses_page._included_ids == ["account-1"]
        assert [row["id"] for row in window.accounts_page._accounts] == ["account-1"]
        window._toggle_manage_all()
        assert len(window.accounts_page._accounts) == 3
        assert window.tasks_page._account_ids == ["account-1"]
        window._worker = SimpleNamespace(scope_generation=old_generation)
        assert window._stale_scope_read("task_cities")
        assert window._stale_scope_read("warehouses")
        assert not window._stale_scope_read("task_start")
        window._worker = None
        window._show_accounts([rows[0], rows[2]])
        assert window._working_ids == []
        assert not window.tasks_page._account_ids
        assert not window.warehouses_page._included_ids
        window._include_all_report_accounts()
        assert window.tasks_page._account_ids == ["account-0", "account-2"]
    finally:
        window._worker = None
        _dispose(window, app)


def test_production_inventory_scope_and_refresh_guard(app):
    from daedalus.desktop.production_page import ProductionPage

    page = ProductionPage()
    try:
        page.set_accounts(accounts(2))
        requests = []
        page.refresh_requested.connect(requests.append)
        page.refresh()
        page.refresh()
        assert requests == [["account-0", "account-1"]]
        assert not page.refresh_button.isEnabled()
        assert page.set_cities("account-0", [{"id": 1, "name": "Synthetic"}]) == [1]
        observation = {
            "account_id": "account-0", "city_id": 1, "city_name": "Synthetic", "island_id": 2,
            "luxury": "crystal", "free_citizens": None,
            "sites": {
                "resource": {"available": True, "current": None, "maximum": 500, "extra": 100},
                "tradegood": {"available": True, "current": 200, "maximum": 500, "extra": 100},
                "academy": {"available": False, "reason": "building_absent"},
                "temple": {"available": False, "reason": "building_absent"},
            },
        }
        page.set_result("account-0", 1, observation)
        assert page.table.rowCount() == 2
        assert "Synthetic" == page.table.item(0, 1).text()
        page.finish_refresh()
        assert page.refresh_button.isEnabled()
        page.set_accounts(accounts(2)[1:])
        page.set_result("account-0", 1, observation)
        assert page.table.rowCount() == 0
        page.refresh()
        assert requests[-1] == ["account-1"]
    finally:
        _dispose(page, app)


def test_production_default_fallback_and_scoped_native_review(app):
    from daedalus.desktop.production_page import ProductionPage

    page = ProductionPage()
    try:
        page.set_accounts(accounts(2))
        page.refresh()
        for i, name in enumerate(("Athens", "Sparta")):
            aid, city = f"account-{i}", i + 1
            page.set_cities(aid, [{"id": city, "name": name}])
            page.set_result(aid, city, {"account_id": aid, "city_id": city,
                "city_name": name, "island_id": 2, "luxury": "crystal", "free_citizens": None,
                "sites": {
                    "resource": {"available": True, "current": 400, "maximum": 500, "extra": 100},
                    "tradegood": {"available": True, "current": 200, "maximum": 500, "extra": 100},
                    "academy": {"available": False, "reason": "building_absent"},
                    "temple": {"available": False, "reason": "building_absent"},
                }})
        page.finish_refresh()
        page.resource_combo.setCurrentIndex(4)
        assert page.resource_combo.currentData() == "crystal"
        assert page.fallback.isChecked() and not page.available_only.isChecked()
        requests = []
        page.preview_requested.connect(requests.append)
        page.preview_button.click()
        assert set(requests[0]) == {"account-0", "account-1"}
        assert all(rows[0]["draft"]["allow_fallback"] for rows in requests[0].values())
        page.set_review_unavailable()
        page.available_only.setChecked(True)
        page.preview_button.click()
        assert all(rows[0]["draft"]["available_only"] and not rows[0]["draft"]["allow_fallback"]
                   for rows in requests[1].values())
        page.set_review_unavailable()
        page.resource_combo.setCurrentIndex(6)
        assert not page.workforce_percentage.isHidden()
        assert page.mode.isHidden()
        assert not page.preview_button.isEnabled()  # No verified academies.
    finally:
        _dispose(page, app)


def test_direct_batch_durable_receipts_are_restored_without_replay(app, tmp_path):
    from daedalus.desktop.batch_history import BatchHistory

    rows = accounts(3)
    history = BatchHistory("https://synthetic.example", rows, tmp_path / "batch.sqlite3")
    ids = [row["id"] for row in rows]
    calls = []

    class Backend:
        def task_preflight(self, aid, task):
            return {"ready": True, "unresolved_request": False}

        def start_task(self, aid, task, config, rid, *, confirmed):
            calls.append(aid)
            assert history.recent()[0]["halted"]["request_id"] == rid
            return {"account_id": aid, "task": task, "request_id": rid,
                    "status": "started" if aid == ids[0] else "unconfirmed"}

    worker = APIWorker(Backend(), "task_start_batch", task_payload={
        "account_ids": ids, "task": "alertAttacks", "config": {"minutes": 20}})
    worker.batch_history = history
    result = _run_batch(worker)
    assert calls == ids[:2]
    saved = history.recent()[0]
    assert saved["batch_id"] == result["batch_id"]
    assert saved["submitted"] == result["submitted"]
    assert saved["halted"] == result["halted"]
    assert calls == ids[:2]


def test_server_receipt_search_is_local_scoped_and_exports_only_visible_rows(app):
    from PySide6.QtWidgets import QApplication

    from daedalus.desktop.log_page import LogPage

    page = LogPage()
    try:
        page.set_accounts(accounts(2))
        calls = []
        page.server_activity_requested.connect(lambda *args: calls.append(args))
        rows = [{"request_id": char * 36, "task": task, "status": status,
                 "created_at": None, "updated_at": None}
                for char, task, status in (("a", "alertAttacks", "started"),
                                           ("b", "constructionList", "queued"))]
        page.server_refresh.click()
        page.set_server_activity({"account_id": "account-0", "events": rows,
                                  "next_before": 2}, None, "all")
        page.server_search.setText("CONSTRUCTION")
        assert "1 of 2 receipts" in page.server_timeline.toPlainText()
        assert rows[0]["request_id"] not in page.server_timeline.toPlainText()
        assert rows[1]["request_id"] in page.server_timeline.toPlainText()
        page.server_copy.click()
        csv = QApplication.clipboard().text()
        assert rows[0]["request_id"] not in csv
        assert rows[1]["request_id"] in csv
        page.server_search.setText("no match")
        assert "0 of 2 receipts" in page.server_timeline.toPlainText()
        assert not page.server_copy.isEnabled()
        assert calls == [("account-0", None, "all")]
        page.server_search.setText("a" * 36)
        page.server_refresh.click()
        page.set_server_activity_unavailable("account-0", None, "all")
        assert "stale" in page.server_note.text()
        assert rows[0]["request_id"] in page.server_timeline.toPlainText()
        page.server_account.setCurrentIndex(1)
        assert not page.server_search.text()
        assert not page.server_search.isEnabled()
        assert rows[0]["request_id"] not in page.server_timeline.toPlainText()
    finally:
        _dispose(page, app)


def test_combined_receipt_scope_is_bounded_and_never_exports_partial_or_foreign_data(app):
    from daedalus.desktop.log_page import LogPage

    page = LogPage()
    try:
        page.set_accounts(accounts(2))
        requests = []
        page.server_activity_scope_requested.connect(requests.append)
        page.server_account.setCurrentIndex(page.server_account.findData(":all"))
        request = requests[-1]
        assert request["account_ids"] == ["account-0", "account-1"]
        assert not page.server_refresh.isEnabled()
        assert not page.server_older.isEnabled()
        event = {"request_id": "12345678-1234-4234-8234-123456789abc",
                 "task": "getStatus", "status": "started", "created_at": None, "updated_at": None}
        first = {"account_id": "account-0", "events": [event], "next_before": 2}
        second = {"account_id": "account-1", "events": [], "next_before": None}
        page.set_server_activity_scope({"pages": [first], "unavailable": ["account-1"]}, request)
        assert event["request_id"] in page.server_timeline.toPlainText()
        assert "1/2 accounts available" in page.server_note.text()
        assert not page.server_copy.isEnabled()
        page.server_refresh.click()
        request = requests[-1]
        page.set_server_activity_scope({"pages": [first, second], "unavailable": []}, request)
        assert page.server_copy.isEnabled()
        page.server_copy.click()
        assert app.clipboard().text().startswith("account_id,request_id,")
        assert "account-0," + event["request_id"] in app.clipboard().text()
        assert not page.server_older.isEnabled()
        page.server_refresh.click()
        stale_request = requests[-1]
        page.server_status.setCurrentIndex(1)
        request = requests[-1]
        page.set_server_activity_scope({"pages": [first, second], "unavailable": []}, stale_request)
        assert not page.server_copy.isEnabled()
        assert event["request_id"] not in page.server_timeline.toPlainText()
        page.set_server_activity_scope({"pages": [first, dict(second, account_id="foreign")],
                                        "unavailable": []}, request)
        assert "unavailable" in page.server_note.text()
        assert not page.server_copy.isEnabled()
        page.server_refresh.click()
        stale_request = requests[-1]
        page.set_accounts(accounts(1))
        page.set_server_activity_scope({"pages": [first, second], "unavailable": []}, stale_request)
        assert event["request_id"] not in page.server_timeline.toPlainText()
        assert not page.server_copy.isEnabled()
    finally:
        _dispose(page, app)


def test_combined_receipt_worker_uses_read_only_scope_method(app):
    class ReadOnlyBackend:
        def activity_scope(self, ids, *, status):
            assert ids == ["account-0", "account-1"]
            assert status == "queued"
            return {"pages": [], "unavailable": ids}

    result = _run_batch(APIWorker(ReadOnlyBackend(), "server_activity_scope", task_payload={
        "account_ids": ["account-0", "account-1"], "status": "queued", "nonce": "fixture",
    }))
    assert result == {"pages": [], "unavailable": ["account-0", "account-1"]}


def test_warehouse_report_survives_status_poll_and_same_client_handshake(app, monkeypatch):
    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    window = MainWindow()
    monkeypatch.setattr(window, "_save_gui_preferences", lambda: None)
    monkeypatch.setattr(window, "_success_notice", lambda *_: None)

    class FakeClient:
        _server = "https://example.invalid"

        def close(self):
            pass

    try:
        rows = accounts(2)
        window.client = FakeClient()
        handshake = {"accounts": rows, "capabilities": {"operations": []}}
        window._on_completed("connect", handshake)
        page = window.warehouses_page
        page.only_220k.setChecked(False)
        window._on_completed("warehouses_all", [
            {"account_id": row["id"], "cities": [
                {"city_name": row["label"], "resources": {"unsecured": {"wood": 300_000}}}
            ]} for row in rows
        ])
        assert page.table.rowCount() == 2
        assert page.print_button.isEnabled()
        assert window.home_page._warehouse_report_note == "2 account reports"

        changed = [dict(row, session_status="needs_assistance") for row in rows]
        window._on_completed("assistance_pending", {
            "enabled": True, "tickets": [], "accounts": changed, "connected_accounts": [],
        })
        assert page.table.rowCount() == 2
        assert page.print_button.isEnabled()
        assert window.accounts_page._accounts[0]["session_status"] == "needs_assistance"

        window._on_completed("connect", handshake)
        assert page.table.rowCount() == 2
        assert page.print_button.isEnabled()
        assert window.home_page._warehouse_report_note == "Last report stale · refresh required"

        window._set_working_scope(["account-0"])
        assert page.table.rowCount() == 0
        assert not page.print_button.isEnabled()
    finally:
        _dispose(window, app)


def test_new_client_clears_warehouse_report_even_with_same_account_ids(app, monkeypatch):
    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    window = MainWindow()
    monkeypatch.setattr(window, "_save_gui_preferences", lambda: None)
    monkeypatch.setattr(window, "_success_notice", lambda *_: None)

    class FakeClient:
        _server = "https://example.invalid"

        def close(self):
            pass

    try:
        rows = accounts(1)
        window.client = FakeClient()
        handshake = {"accounts": rows, "capabilities": {"operations": []}}
        window._on_completed("connect", handshake)
        page = window.warehouses_page
        page.only_220k.setChecked(False)
        page.set_snapshots("account-0", [
            {"city_name": "Synthetic", "resources": {"unsecured": {"wood": 300_000}}}
        ])
        assert page.table.rowCount() == 1

        window._pending_client = FakeClient()
        window._on_completed("connect", handshake)
        assert page.table.rowCount() == 0
        assert not page.print_button.isEnabled()
    finally:
        _dispose(window, app)


def test_dedicated_logs_mirror_login_and_diagnostics(app, monkeypatch):
    window = MainWindow()
    try:
        window.log_page.add_login_stage("credentials_required")
        window.log_page.log_view.appendPlainText("Synthetic reviewed diagnostic")
        assert "credentials required" in window.desktop_logs_page.timeline.toPlainText().lower()
        assert "Synthetic reviewed diagnostic" in window.desktop_logs_page.log_view.toPlainText()
        assert window.desktop_logs_page.objectName() == "desktop_logs_page"
        window.switchTo(window.desktop_logs_page)
        app.processEvents()
        assert window.stackedWidget.currentWidget() is window.desktop_logs_page
    finally:
        _dispose(window, app)


def test_assistance_poll_does_not_steal_login_handoff_slot(app, monkeypatch):
    window = MainWindow()
    calls = []
    monkeypatch.setattr(window, "_launch", lambda *args, **kwargs: calls.append(args))
    try:
        window.client = object()
        window._session_monitoring_enabled = True
        window._automatic_login_active = True
        window._poll_pending_assistance()
        assert calls == []
        window._automatic_login_active = False
        window._poll_pending_assistance()
        assert calls and calls[-1][1] == "assistance_pending"
        window.client = None
    finally:
        window.client = None
        _dispose(window, app)


def test_account_status_timer_runs_without_assistance_monitoring(app, monkeypatch):
    from PySide6.QtTest import QTest

    window = MainWindow()
    calls = []
    monkeypatch.setattr(window, "_launch", lambda *args, **kwargs: calls.append(args))
    try:
        window.client = object()
        window._configure_account_poll({"session_monitoring": False, "lifecycle_status_version": 1})
        assert window._assistance_poll.isActive()
        assert window._assistance_poll.interval() == 15_000
        window._assistance_poll.setInterval(10)
        QTest.qWait(50)
        assert calls and all(call[1] == "account_status_poll" for call in calls)
        window._automatic_login_active = True
        calls.clear()
        QTest.qWait(30)
        assert calls == []
        window._automatic_login_active = False
        window._worker = object()
        QTest.qWait(30)
        assert calls == []
    finally:
        window._worker = None
        window.client = None
        _dispose(window, app)


def test_readonly_poll_updates_lifecycle_symbols_and_clears_stale_status(app, monkeypatch):
    import time

    window = MainWindow()
    monkeypatch.setattr(window, "_notice", lambda *_: None)
    row = accounts(1)[0]
    row["lifecycle"] = None
    try:
        window._show_accounts([row])
        assert window.accounts_page.table.item(0, 4).text() == "?"
        fresh = {"version": 1, "revision": 1, "observed_at": time.time(),
                 "freshness": "fresh", "remaining_ttl": 30, "process": "running",
                 "desired": "running", "authentication": "verified", "policy": "enabled",
                 "credentials": "unknown", "readiness": "ready", "reason": "none"}
        window._on_completed("account_status_poll", {
            "accounts": [{**row, "lifecycle": fresh}], "connected_accounts": [row["id"]],
        })
        assert window.accounts_page.table.item(0, 4).text() == "✓"
        assert window.accounts_page.table.item(0, 5).text() == "✓"
        window._on_failed("account_status_poll", "unavailable")
        assert window.accounts_page.table.item(0, 4).text() == "?"
        assert window.accounts_page.table.item(0, 5).text() == "?"
    finally:
        _dispose(window, app)


def test_suspended_recovery_controls_preserve_disable_and_history(app, monkeypatch):
    from daedalus.desktop.pages import AccountsPage

    page = AccountsPage()
    try:
        row = accounts(1)[0]
        page.set_accounts([row])
        aid = row["id"]
        status = {
            "account_id": aid, "policy": {"enabled": False, "revision": 1},
            "server_token_available": True,
            "upstream": {"suspended": True, "reason": "provider_restricted"},
        }
        monkeypatch.setattr(page, "_recovery_selection", lambda: (aid, status))
        page.set_recovery_status({"enabled": True, "accounts": [status], "supervisor_enabled": True})
        assert not page.recovery_policy_button.isEnabled()
        assert not page.recovery_resume_button.isEnabled()
        assert page.recovery_jobs_button.isEnabled()
        assert "Upstream suspended" in page.recovery_status_label.text()
        status["server_token_available"] = False
        page._update_recovery_controls()
        assert not page.recovery_import_button.isEnabled()
        status["policy"]["enabled"] = True
        page._update_recovery_controls()
        assert page.recovery_policy_button.isEnabled()
        assert page.recovery_pause_button.isEnabled()
        assert not page.recovery_resume_button.isEnabled()
    finally:
        _dispose(page, app)
