"""Native report and preference parity checks using synthetic data only."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("qfluentwidgets")

from PySide6.QtWidgets import QApplication

from daedalus.desktop.app import MainWindow
from daedalus.desktop.pages import AccountsPage, WarehousesPage


@pytest.fixture(scope="module")
def qt_app():
    application = QApplication.instance() or QApplication([])
    yield application


def _dispose(widget, app: QApplication) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent

    widget.close()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()



def test_native_report_account_selection_preserves_choices_without_task_dispatch(qt_app):
    from PySide6.QtCore import Qt
    page = AccountsPage()
    accounts = [
        {"id": "alpha", "world": "s1-en", "player": "A", "enabled": True},
        {"id": "beta", "world": "s2-en", "player": "B", "enabled": True},
    ]
    selected = []
    writes = []
    page.report_selection_changed.connect(selected.append)
    page.account_change_requested.connect(lambda *args: writes.append(args))
    try:
        page.set_accounts(accounts)
        assert page.selected_report_account_ids() == ["alpha", "beta"]
        page.table.item(1, 6).setCheckState(Qt.Unchecked)
        assert page.selected_report_account_ids() == ["alpha"]
        assert page.report_exclusions() == {"beta"}
        page.set_accounts(list(reversed(accounts)))
        assert page.selected_report_account_ids() == ["alpha"]
        page.select_all_reports.setChecked(True)
        assert page.selected_report_account_ids() == ["beta", "alpha"]
        page.set_report_exclusions({"alpha"})
        assert page.selected_report_account_ids() == ["beta"]
        assert selected[-1] == ["beta"]
        assert writes == []
    finally:
        _dispose(page, qt_app)


def test_native_multi_account_warehouse_export_explicit_partial_failures(qt_app):
    from PySide6.QtGui import QGuiApplication
    page = WarehousesPage()
    accounts = [
        {"id": "alpha", "label": "North", "world": "s1-en", "player": "A"},
        {"id": "beta", "label": "South", "world": "s2-en", "player": "B"},
    ]
    try:
        page.set_accounts(accounts)
        page.set_selected_accounts(["alpha"])
        calls = []
        page.load_selected_requested.connect(calls.append)
        page._load_selected()
        assert calls == [["alpha"]]
        page.set_batch_snapshots([
            {"account_id": "alpha", "cities": [
                {"city_name": "Athens", "island": "12:34",
                 "island_resource": "wine", "resources": {
                    "unsecured": {"wood": 220000, "wine": 0}
                }}
            ]},
            {"account_id": "beta", "error": True},
        ])
        assert page.table.rowCount() == 1
        assert page.table.item(0, 0).text() == "Athens"
        assert page.table.item(0, 3).text() == "220000"
        assert page.table.item(0, 5).text() == "—"
        assert page.table.item(0, 11).text() == "North"
        assert "South" in page.status_label.text()
        assert "unavailable" in page.status_label.text()
        page._copy_islands()
        clipboard = QGuiApplication.clipboard().text()
        assert clipboard.startswith("===== 12:34 (Вино) =====\n\nAthens (—)\n============\n")
        assert "Лес:\t220,000" in clipboard
        assert "Вино:\t0" in clipboard
        assert "World s1-en" not in clipboard
        assert "North" not in clipboard
        assert "South" not in clipboard
        page.clear_reports()
        assert not page.copy_button.isEnabled()
        assert page.table.rowCount() == 0
    finally:
        _dispose(page, qt_app)


def test_batch_worker_uses_only_readonly_existing_session_snapshot_calls(qt_app):
    from daedalus.client import APIConnectionError
    from daedalus.desktop.app import APIWorker

    class Backend:
        def __init__(self):
            self.calls = []
        def warehouses(self, aid):
            self.calls.append(aid)
            if aid == "beta":
                raise APIConnectionError("Sanitized backend failure")
            return [{"city_name": "Athens", "resources": {}}]

    client = Backend()
    worker = APIWorker(client, "warehouses_batch", task_payload={"account_ids": ["alpha", "beta"]})
    responses, errors = [], []
    worker.completed.connect(lambda action, payload: responses.append((action, payload)))
    worker.failed.connect(lambda action, detail: errors.append((action, detail)))
    worker.run()
    assert errors == []
    assert client.calls == ["alpha", "beta"]
    assert responses[0][0] == "warehouses_batch"
    assert responses[0][1][0]["cities"][0]["city_name"] == "Athens"
    assert responses[0][1][1] == {"account_id": "beta", "error": True}
    bad = APIWorker(client, "warehouses_batch", task_payload={"account_ids": ["alpha"] * 33})
    bad.failed.connect(lambda action, detail: errors.append((action, detail)))
    bad.run()
    assert client.calls == ["alpha", "beta"]
    assert "32" in errors[0][1]


def test_native_appearance_preferences_and_scoped_selection(qt_app, monkeypatch):
    from PySide6.QtCore import Qt

    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    persisted = []
    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    monkeypatch.setattr(module, "save_gui_preferences", lambda prefs: persisted.append(
        (prefs.theme, prefs.only_220k, prefs.group_by_island, dict(prefs.excluded_by_backend))
    ))
    # Avoid depending on the host OS theme in this regression.
    monkeypatch.setattr(module, "change_app_theme", lambda *_: None)
    window = MainWindow()
    try:
        window.appearance_page.theme_combo.setCurrentIndex(2)
        window.appearance_page.only_220k.setChecked(True)
        window.appearance_page.group_island.setChecked(True)
        assert window._gui_preferences.theme == "dark"
        assert window.warehouses_page.only_220k.isChecked()
        assert window.warehouses_page.group_island.isChecked()
        window._active_backend_url = "https://one.example"
        window._show_accounts([
            {"id": "alpha", "world": "s1-en", "player": "A", "enabled": True},
            {"id": "beta", "world": "s2-en", "player": "B", "enabled": True},
        ])
        window.accounts_page.table.item(1, 6).setCheckState(Qt.Unchecked)
        assert window._gui_preferences.excluded_for("https://one.example") == {"beta"}
        assert window._gui_preferences.excluded_for("https://two.example") == set()
        assert persisted
    finally:
        _dispose(window, qt_app)


def test_account_refresh_rebinds_report_selection_to_new_backend_accounts(qt_app, monkeypatch):
    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    monkeypatch.setattr(module, "save_gui_preferences", lambda *_: None)
    window = MainWindow()
    try:
        window._show_accounts([
            {"id": "alpha", "world": "s1-en", "player": "A", "enabled": True},
        ])
        assert window.warehouses_page._included_ids == ["alpha"]
        window._show_accounts([
            {"id": "beta", "world": "s2-en", "player": "B", "enabled": True},
        ])
        assert window.warehouses_page._included_ids == ["beta"]
        assert "alpha" not in window.warehouses_page._accounts
    finally:
        _dispose(window, qt_app)



def test_dedicated_wine_and_construction_workflows_filter_registered_tasks(qt_app, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from daedalus.desktop.task_page import TasksPage

    all_operations = [
        {"name": "alertLowWine", "kind": "background_task", "config_fields": [
            {"name": "threshold", "type": "integer", "required": True}
        ]},
        {"name": "constructionList", "kind": "background_task", "config_fields": []},
        {"name": "constructBuilding", "kind": "interactive_menu"},
        {"name": "alertAttacks", "kind": "background_task"},
    ]
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    for kind, expected in (("wine", "alertLowWine"), ("construction", "constructionList")):
        seen = []
        page = TasksPage(workflow=kind)
        try:
            page.launch_requested.connect(lambda *args, captured=seen: captured.append(args))
            page.set_accounts([{
                "id": "alpha", "player": "Example", "world": "s1-en", "enabled": True,
            }])
            page.set_capabilities(all_operations, enabled=False)
            assert page._task_names == [expected]
            assert not page.start_button.isEnabled()
            page._start()
            assert seen == []
            page.set_capabilities(all_operations, enabled=True)
            assert page._task_names == [expected]
            assert not page.start_button.isEnabled()
            page.set_preflight({"account_id": "alpha", "task": expected,
                                "ready": True, "reason": "none"})
            assert page.start_button.isEnabled() is (kind == "wine")
            if kind == "wine":
                page._form_inputs["threshold"].setText("1000")
                assert page._form_config() == {"threshold": 1000}
            page.confirm_box.setChecked(True)
            page._start()
            if kind == "wine":
                assert seen[-1][0:2] == ("alpha", expected)
                assert seen[-1][2] == {"threshold": 1000}
            else:
                # No prepared plan was supplied; merely having an @task is not enough.
                assert seen == []
            assert "constructBuilding" not in page._task_names
        finally:
            _dispose(page, qt_app)


def test_native_navigation_uses_one_contextual_automation_workspace(qt_app, monkeypatch):
    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    window = MainWindow()
    try:
        assert window._task_views == (window.tasks_page,)
        operations = [
            {"name": "alertLowWine", "kind": "background_task"},
            {"name": "constructionList", "kind": "background_task"},
        ]
        window._show_accounts([{
            "id": "alpha", "player": "Example", "world": "s1-en", "enabled": True,
        }])
        window._show_capabilities({
            "operations": operations, "structured_engine_dispatch": False
        })
        page = window.tasks_page
        page.select_workflow("wine")
        assert page._task_names == ["alertLowWine"]
        assert not page.start_button.isEnabled()
        page.select_workflow("construction")
        assert page._task_names == ["constructionList"]
        assert not page.start_button.isEnabled()
        window._show_capabilities({
            "operations": operations, "structured_engine_dispatch": True
        })
        page.select_workflow("wine")
        assert not page.start_button.isEnabled()
        page.set_preflight({
            "account_id": "alpha", "task": "alertLowWine",
            "ready": True, "reason": "none"
        })
        assert page.start_button.isEnabled()
        page.select_workflow("construction")
        assert not page.start_button.isEnabled()  # no inherited preflight
        page.set_preflight({
            "account_id": "alpha", "task": "constructionList",
            "ready": True, "reason": "none"
        })
        assert not page.start_button.isEnabled()  # no reviewed construction plan
        window._on_completed("task_list", {
            "account_id": "alpha", "engine_tasks": [
                {"task": "alertLowWine", "status": "running", "pid": 1001,
                 "task_id": "a" * 24},
            ], "requests": [],
        })
        assert page.task_table.rowCount() == 1
    finally:
        _dispose(window, qt_app)


def test_protected_admin_settings_scope(qt_app):
    from daedalus.desktop.appearance_page import AppearancePage

    page = AppearancePage()
    try:
        page.set_admin_accounts([
            {"id": "a", "player": "Player A", "world": "s1-en", "enabled": True},
            {"id": "b", "player": "Player B", "world": "s2-en", "enabled": True},
            {"id": "c", "player": "Disabled", "world": "s3-en", "enabled": False},
        ])
        assert page.admin_account.count() == 3
        page.admin_account.setCurrentIndex(1)
        calls = []
        page.administrative_status_requested.connect(calls.append)
        page._request_admin_status()
        page._request_admin_status()
        assert calls == ["a"]
        assert not page.admin_refresh.isEnabled()
        settings = {"telegram": "configured", "discord": "not_configured",
                    "proxy_enabled": True, "proxy_protocol": "socks5", "proxy_port": 9050,
                    "proxy_auth": True, "challenge_provider": "default", "registered_extensions": 1}
        page.set_admin_status({"account_id": "b", "settings": settings})
        assert not page.admin_rows.text()
        page.set_admin_status({"account_id": "a", "settings": settings})
        assert "Telegram: configured" in page.admin_rows.text()
        assert page.admin_refresh.isEnabled()
        assert "connectivity has not been tested" in page.admin_note.text()
        page.admin_refresh.click()
        page.set_admin_status({"account_id": "a", "settings": dict(settings, secret="private-fixture")})
        assert not page.admin_rows.text()
        assert "unavailable" in page.admin_note.text()
        assert page.admin_refresh.isEnabled()
        page.admin_refresh.click()
        page.admin_account.setCurrentIndex(2)
        page.admin_account.setCurrentIndex(1)
        page.set_admin_status({"account_id": "a", "settings": settings})
        assert not page.admin_rows.text()
        page.admin_refresh.click()
        page.set_admin_unavailable("a")
        assert page.admin_refresh.isEnabled()
        assert not page.admin_rows.text()
        page.admin_account.setCurrentIndex(2)
        assert not page.admin_rows.text()
    finally:
        _dispose(page, qt_app)


def test_proxy_profile_editor_rejects_foreign_status_and_busy_account(qt_app):
    from daedalus.desktop.appearance_page import AppearancePage

    page = AppearancePage()
    try:
        page.set_admin_accounts([{"id":"alpha","player":"Player","world":"s1-en","enabled":True}])
        page.admin_account.setCurrentIndex(1)
        observed = {"account_id":"alpha","revision":"a"*64,"enabled":False,"current":None,
                    "allow_direct":True,"busy":False,"result":"observed",
                    "profiles":[{"id":"office","label":"Office network","protocol":"http"}]}
        page.set_proxy_profiles({**observed,"account_id":"beta"})
        assert page.proxy_picker.count() == 0
        page.set_proxy_profiles(observed)
        assert page.proxy_picker.count() == 3
        page.proxy_picker.setCurrentIndex(2)
        assert page.proxy_test.isEnabled() and page.proxy_save.isEnabled()
        page.set_proxy_profiles({**observed,"busy":True})
        page.proxy_picker.setCurrentIndex(2)
        assert not page.proxy_test.isEnabled() and not page.proxy_save.isEnabled()
    finally:
        _dispose(page, qt_app)


def test_settings_sections_keep_common_account_and_scope_visible(qt_app):
    from daedalus.desktop.appearance_page import AppearancePage

    page = AppearancePage()
    try:
        page.resize(820, 550)
        page.set_admin_accounts([{"id": "alpha", "player": "Sample", "world": "s1-en", "enabled": True}])
        page.show()
        page.admin_account.setCurrentIndex(1)
        for index, widget in enumerate((page.theme_combo, page.admin_refresh, page.notification_provider,
                                        page.challenge_mode, page.world_picker, page.proxy_picker)):
            page.select_section(index)
            qt_app.processEvents()
            assert page.section_stack.currentIndex() == index
            assert widget.isVisible()
            assert page.admin_bar.isVisible() == (index != 0)
            assert page.admin_account.currentData() == "alpha"
            assert widget.width() <= page.width()
    finally:
        _dispose(page, qt_app)


def test_warehouse_report_survives_same_backend_health_refresh(qt_app, monkeypatch):
    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    monkeypatch.setattr(module, "save_gui_preferences", lambda _: None)
    window = MainWindow()
    try:
        window._active_backend_url = "https://synthetic.example"
        rows = [{"id": "alpha", "world": "s1-en", "player": "A", "enabled": True},
                {"id": "beta", "world": "s1-en", "player": "B", "enabled": True}]
        window._show_accounts(rows)
        window._on_completed("warehouses_all", [
            {"account_id": aid, "cities": [{"city_name": aid, "island": "12:34",
                "resources": {"unsecured": {"wood": 250000}}}]} for aid in ("alpha", "beta")
        ])
        page = window.warehouses_page
        original = list(page._source_rows)
        note = window.home_page._warehouse_report_note
        assert page.table.rowCount() == 2
        window._on_completed("accounts", [dict(row, session_status="needs_assistance")
                                         for row in reversed(rows)])
        window._on_completed("connected_accounts", [])
        assert page.table.rowCount() == 2
        assert page._source_rows == original
        assert window.home_page._warehouse_report_note == note
        assert page.export_button.isEnabled()
        # A different backend, even with identical IDs, must never inherit data.
        window._active_backend_url = "https://different.example"
        window._show_accounts(rows)
        assert page.table.rowCount() == 0
        assert not page.export_button.isEnabled()
    finally:
        _dispose(window, qt_app)


def test_unchanged_worker_poll_preserves_command_draft_and_inventory(qt_app, monkeypatch):
    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    monkeypatch.setattr(module, "save_gui_preferences", lambda _: None)
    window = MainWindow()
    try:
        window._active_backend_url = "https://synthetic.example"
        rows = [{"id": aid, "world": "s1-en", "player": aid,
                 "enabled": True, "session_status": "authenticated"}
                for aid in ("alpha", "beta")]
        window.accounts_page.set_connected_ids(["alpha", "beta"])
        window._show_accounts(rows)
        window._show_capabilities({"structured_engine_dispatch": True, "operations": [
            {"name": "alertAttacks", "kind": "background_task", "config_fields": [
                {"name": "minutes", "type": "integer", "default": 20}]}]})
        page = window.tasks_page
        page.select_task("alertAttacks")
        page.set_preflight({"account_id": "alpha", "task": "alertAttacks", "ready": True})
        field = page._form_inputs["minutes"]
        field.setValue(47)
        page.confirm_box.setChecked(True)
        production = window.production_page
        production.set_cities("alpha", [{"id": 101, "name": "Sample"}])
        generation = window._scope_generation
        window._on_completed("assistance_pending", {"accounts": list(reversed(rows)),
                             "connected_accounts": ["beta", "alpha"], "tickets": []})
        assert window._scope_generation == generation
        assert page._form_inputs["minutes"] is field
        assert field.value() == 47 and page.confirm_box.isChecked()
        assert ("alpha", 101) in production._cities
        window._on_completed("connected_accounts", ["beta"])
        assert window._scope_generation > generation
        assert not page.confirm_box.isChecked()
        assert not production._cities
        assert not page.start_button.isEnabled()
    finally:
        _dispose(window, qt_app)


def test_overview_refresh_failure_labels_previous_report_without_discarding_rows(qt_app, monkeypatch):
    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    monkeypatch.setattr(module, "save_gui_preferences", lambda _: None)
    window = MainWindow()
    try:
        monkeypatch.setattr(window, "_notice", lambda *args: None)
        window._active_backend_url = "https://synthetic.example"
        window.home_page.set_connected(True)
        window._show_accounts([{"id": "alpha", "world": "s1-en", "player": "A",
                                "enabled": True, "session_status": "authenticated"}])
        window._on_completed("warehouses_all", [
            {"account_id": "alpha", "cities": [{"city_name": "City", "island": "12:34",
                "resources": {"unsecured": {"wood": 250000}}}]}
        ])
        assert window.warehouses_page.table.rowCount() == 1
        window.home_page.set_task_report(1)
        window._on_failed("warehouses_all", "synthetic unavailable")
        assert "stale" in window.home_page.report_metric.text()
        assert window.warehouses_page.table.rowCount() == 1
        assert window.home_page.task_metric.text() == "1 accounts"
        window._on_failed("task_list_batch", "synthetic unavailable")
        assert "stale" in window.home_page.task_metric.text()
        window._on_failed("accounts", "synthetic unavailable")
        assert "unknown" in window.home_page.selected_status.text().lower()
        assert not window.home_page.automation_card.open_button.isEnabled()
    finally:
        _dispose(window, qt_app)


@pytest.mark.parametrize("catalog_status", ["offline", "unavailable", "no_preview", "available"])
def test_release_settings_distinguishes_catalog_status_and_reported_builds(qt_app, monkeypatch, catalog_status):
    from daedalus import __version__
    from daedalus.desktop import appearance_page as module
    from daedalus.release_catalog import parse_releases

    monkeypatch.setattr("daedalus.release_catalog.build_revision", lambda: "a" * 40)
    page = module.AppearancePage()
    opened, requested = [], []
    monkeypatch.setattr(module.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    page.release_status_requested.connect(lambda: requested.append(True))
    tag = "desktop-preview-" + "b" * 12
    root = "https://github.com/itshak/Daedalus/releases"
    preview = parse_releases([{"tag_name": tag, "draft": False, "prerelease": True,
        "published_at": "2026-11-24T00:00:00Z", "assets": [
            {"name": name, "state": "uploaded", "size": 100,
             "browser_download_url": f"{root}/download/{tag}/{name}"}
            for name in ("Daedalus-macos-preview.dmg", "Daedalus-macos-preview.dmg.sha256")
        ]}])
    status = {"controller_version": __version__, "controller_revision": "a" * 40,
              "catalog_status": catalog_status, "preview": preview if catalog_status == "available" else None}
    try:
        page.release_check.click()
        assert requested == [True]
        assert not page.release_check.isEnabled()
        assert not page.release_download.isEnabled()
        page.set_release_status(status)
        assert page.release_check.isEnabled()
        assert {
            "offline": "no public release check performed",
            "unavailable": "Public release catalog unavailable",
            "no_preview": "No verified Mac preview",
            "available": "Published preview:",
        }[catalog_status] in page.release_result.text()
        assert "same build" in page.release_result.text()
        assert "does not establish compatibility" in page.release_result.text()
        assert page.release_download.isEnabled() == (catalog_status == "available")
        page.release_download.click()
        assert opened == ([f"{root}/tag/{tag}"] if catalog_status == "available" else [])
        page.set_release_status(dict(status, controller_revision=None))
        assert "revision is unknown" in page.release_result.text()
        page.set_release_status(dict(status, controller_version="9.9.9", controller_revision="c" * 40))
        assert "different builds" in page.release_result.text()
        assert "versions differ" in page.release_result.text()
        page.release_check.click()
        assert not page.release_download.isEnabled()
        page.set_release_unavailable()
        assert page.release_check.isEnabled()
        assert not page.release_download.isEnabled()
        page.set_release_status(status)
        page.reset_release_status()
        assert not page.release_download.isEnabled()
        if catalog_status == "available":
            page.set_release_status(dict(status, preview=dict(preview, release_url="https://example.invalid")))
            assert not page.release_download.isEnabled()
            assert "unavailable" in page.release_result.text().lower()
    finally:
        _dispose(page, qt_app)


def test_military_disconnected_refresh_releases_pending_controls(qt_app):
    window = MainWindow()
    try:
        assert window.client is None
        page = window.military_page
        page.set_accounts([{"id": "alpha", "player": "A", "world": "s1-en", "enabled": True}])
        page.refresh()
        assert "unavailable" in page.status.text()
        assert page.refresh_button.isEnabled()
        assert not page._pending
        assert page.tables[0].rowCount() == 0
    finally:
        _dispose(window, qt_app)


def test_completed_report_export_requires_current_selection_and_complete_snapshot(qt_app, monkeypatch, tmp_path):
    from daedalus.desktop import appearance_page as module

    page = module.AppearancePage()
    calls, dialogs = [], []
    target = tmp_path / "report.csv"
    monkeypatch.setattr(module.QFileDialog, "getSaveFileName",
                        lambda *args: (dialogs.append(True) or str(target), "CSV"))
    page.world_reports_requested.connect(lambda *args: calls.append(args))
    meta = {"report_id": "a" * 24, "completed_at": 1700000000, "shallow": True,
            "partial": True, "island_count": 1}
    inventory = {"account_id": "alpha", "reports": [meta]}
    report = {"account_id": "alpha", **meta, "rows": [[1, 2, 11, 1, 2, 9, None, 12]]}
    try:
        page.set_admin_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                                 for aid in ("alpha", "beta")])
        page.admin_account.setCurrentIndex(1)
        page.world_refresh.click()
        page.world_refresh.click()
        assert calls == [("alpha", None)]
        assert not page.world_refresh.isEnabled()
        page.set_world_reports(inventory)
        assert "bounded area" in page.world_picker.currentText()
        assert page.world_export.isEnabled()
        page.world_export.click()
        assert calls[-1] == ("alpha", meta["report_id"])
        assert not page.world_picker.isEnabled()
        assert not page.world_export.isEnabled()
        page.set_world_export(dict(report, rows=[]))
        assert dialogs == []
        assert not target.exists()
        page.world_refresh.click()
        page.set_world_reports(inventory)
        page.world_export.click()
        page.admin_account.setCurrentIndex(2)
        page.admin_account.setCurrentIndex(1)
        page.set_world_export(report)
        assert dialogs == []
        page.world_refresh.click()
        page.set_world_reports(inventory)
        page.world_export.click()
        page.set_world_export(report)
        assert dialogs == [True]
        assert target.read_text().splitlines()[-1] == "1,2,11,1,2,9,,12"
        assert "Exported 1 island rows" in page.world_note.text()
    finally:
        _dispose(page, qt_app)
