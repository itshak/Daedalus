"""Native Qt task control smoke tests; all backend calls are mocked/offline."""

from __future__ import annotations

import os
import uuid

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("qfluentwidgets")

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from daedalus.desktop.task_page import TasksPage


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    yield application


@pytest.fixture
def page(app):
    widget = TasksPage()
    widget.set_accounts([
        {"id": "alpha", "label": "Primary", "world": "s301-en",
         "player": "ExamplePlayer", "enabled": True},
        {"id": "disabled", "label": "Disabled", "world": "s302-en",
         "player": "ExampleTwo", "enabled": False},
    ])
    widget.set_capabilities([
        {"name": "alertAttacks", "kind": "background_task"},
        {"name": "constructionList", "kind": "background_task"},
        {"name": "getStatus", "kind": "interactive_menu"},
    ], enabled=False)
    yield widget
    widget.close()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def test_disabled_backend_cannot_launch_any_game_task(page):
    emitted = []
    page.launch_requested.connect(lambda *args: emitted.append(args))
    assert not page.start_button.isEnabled()
    assert not page.stop_button.isEnabled()
    assert page.selected_account_id() == "alpha"
    assert "disabled" not in page._account_ids
    assert "getStatus" not in page._task_names
    page._start()
    assert emitted == []


def test_enabled_task_explicit_confirmation_and_uuid(page, monkeypatch):
    page.set_capabilities([
        {"name": "alertAttacks", "kind": "background_task", "config_fields": [
            {"name": "minutes", "type": "integer", "default": 20, "required": False},
        ]},
    ], enabled=True)
    assert not page.start_button.isEnabled()
    page.set_preflight({"account_id": "alpha", "task": "alertAttacks", "ready": True, "reason": "none"})
    assert page.start_button.isEnabled()
    emitted = []
    page.launch_requested.connect(lambda *args: emitted.append(args))
    answers = []
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: (answers.append(True) or QMessageBox.Yes))
    assert not hasattr(page, "config_editor")
    page.confirm_box.setChecked(True)
    page._start()
    assert answers == [True]
    assert len(emitted) == 1
    account_id, task, config, rid = emitted[0]
    assert account_id == "alpha"
    assert task == "alertAttacks"
    assert config == {"minutes": 20}
    assert uuid.UUID(rid).version == 4
    assert page.confirm_box.isChecked() is False


def test_no_raw_configuration_entry_points(page):
    for name in ("config_editor", "advanced_toggle", "import_config_button",
                 "build_json_button", "_toggle_advanced", "_import_advanced_config"):
        assert not hasattr(page, name)


def test_task_listing_stop_only_selected_managed_id(page, monkeypatch):
    page.set_capabilities([{"name": "alertAttacks", "kind": "background_task"}], enabled=True)
    page.set_tasks({
        "engine_tasks": [{"task": "alertAttacks", "status": "running",
                         "pid": 4242, "task_id": "f" * 24}],
        "requests": [{"request_id": str(uuid.uuid4()), "task": "alertAttacks",
                      "status": "started", "task_id": "f" * 24}],
    })
    assert page.task_table.rowCount() == 1
    assert page.request_table.rowCount() == 1
    page.task_table.setCurrentCell(0, 0)
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    emitted = []
    page.stop_requested.connect(lambda *args: emitted.append(args))
    page._stop()
    assert emitted == [("alpha", "f" * 24)]


def test_uncertain_task_request_needs_manual_review(page, monkeypatch):
    page.set_capabilities([{"name": "alertAttacks", "kind": "background_task"}], enabled=True)
    rid = str(uuid.uuid4())
    page.set_tasks({
        "engine_tasks": [],
        "requests": [{"request_id": rid, "task": "alertAttacks",
                      "status": "unconfirmed", "task_id": None}],
    })
    page.request_table.setCurrentCell(0, 0)
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    emitted = []
    page.reconcile_requested.connect(lambda *args: emitted.append(args))
    page._reconcile()
    assert emitted == [("alpha", rid)]


def test_parameter_form_builds_internal_payload_and_requires_explicit_review(page, monkeypatch):
    from daedalus.engine_registry import inspect_engine

    record = next(cap for cap in inspect_engine() if cap.name == "alertAttacks")
    page.set_capabilities([record.to_dict()], enabled=True)
    assert "minutes" in page._form_inputs
    widget = page._form_inputs["minutes"]
    assert widget.value() == 20
    assert widget.minimum() == 3

    emitted = []
    warnings = []
    page.launch_requested.connect(lambda *args: emitted.append(args))
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args: warnings.append(True))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)

    widget.setValue(42)
    assert page._form_dirty is True
    page.set_preflight({"account_id": "alpha", "task": "alertAttacks", "ready": True, "reason": "none"})
    page.confirm_box.setChecked(True)
    page._start()
    assert warnings == []
    assert emitted[0][2] == {"minutes": 42}
    assert not hasattr(page, "config_editor")


def test_required_and_boolean_fields_are_typed_and_validated(page):
    from daedalus.engine_registry import inspect_engine

    record = next(cap for cap in inspect_engine() if cap.name == "alertLowWine")
    page.set_capabilities([record.to_dict()], enabled=True)
    with pytest.raises(ValueError):
        page._form_config()
    page._form_inputs["hours"].setValue(4)
    page._form_inputs["auto_transfer"].setChecked(True)
    page._form_inputs["transfer_amount"].setValue(1500)
    assert page._form_config() == {
        "hours": 4, "auto_transfer": True, "transfer_amount": 1500,
    }
    page._form_inputs["hours"].setValue(0)
    with pytest.raises(ValueError):
        page._form_config()


def test_switching_tasks_clears_previous_task_configuration_and_confirmation(page):
    from daedalus.engine_registry import inspect_engine

    operations = [
        cap.to_dict() for cap in inspect_engine()
        if cap.name in {"alertAttacks", "alertLowWine"}
    ]
    page.set_capabilities(operations, enabled=True)
    page._form_inputs["minutes"].setValue(15)
    assert page._form_config() == {"minutes": 15}
    page.confirm_box.setChecked(True)
    page.task_combo.setCurrentIndex(1)
    assert "minutes" not in page._form_inputs
    assert not page.confirm_box.isChecked()
    assert "hours" in page._form_inputs


def test_alert_requires_verified_prerequisites_before_gui_dispatch(page, monkeypatch):
    page.set_capabilities([{"name": "alertAttacks", "kind": "background_task"}], enabled=True)
    assert page.selected_task_name() == "alertAttacks"
    assert not page.start_button.isEnabled()
    page.set_preflight({"account_id": "alpha", "task": "alertAttacks",
                        "ready": False, "reason": "notifications_required"})
    assert not page.start_button.isEnabled()
    assert "Telegram or Discord" in page.prerequisite_label.text()
    page.set_preflight({"account_id": "another", "task": "alertAttacks",
                        "ready": True, "reason": "none"})
    assert not page.start_button.isEnabled()  # another account cannot unlock it
    page.set_preflight({"account_id": "alpha", "task": "alertAttacks",
                        "ready": True, "reason": "none"})
    assert page.start_button.isEnabled()
    page.set_tasks({"engine_tasks": [], "requests": [
        {"request_id": str(uuid.uuid4()), "task": "alertAttacks", "status": "unconfirmed"},
    ]})
    assert not page.start_button.isEnabled()
    assert "reconcile" in page.prerequisite_label.text()


def test_category_filter_and_friendly_labels_preserve_engine_identifiers(page):
    records = [{"name": t, "kind": "background_task"} for t in
               ("alertAttacks", "constructionList", "sellResources")]
    page.set_capabilities(records, enabled=True)
    assert page.task_combo.count() == 3
    assert "Attack alerts" in [page.task_combo.itemText(i)
                                for i in range(page.task_combo.count())]
    page.category_combo.setCurrentIndex(1)
    assert page._task_names == ["alertAttacks"]
    page.category_combo.setCurrentIndex(0)
    page.search_input.setText("sell")
    assert page._task_names == ["sellResources"]
    assert page.select_task("constructionList")
    assert page.selected_task_name() == "constructionList"
    assert page.category_combo.currentIndex() == 0
    assert page.search_input.text() == ""


def test_construction_city_picker_uses_only_account_bound_real_cities(page):
    requested = []
    page.cities_requested.connect(requested.append)
    page.set_capabilities([{
        "name": "constructionList",
        "kind": "background_task",
        "config_fields": [
            {"name": "city_id", "type": "json", "required": True},
            {"name": "city_name", "type": "json", "required": True},
        ],
    }], enabled=True)
    assert requested == ["alpha"]
    assert page.group_tabs is not None
    assert not page.start_selected_button.isEnabled()  # City-specific plan cannot be broadcast.
    picker = page._form_inputs["city_id"]
    assert picker.count() == 1
    with pytest.raises(ValueError, match="Select a city"):
        page._form_config()

    # A different account cannot contaminate this draft's choices.
    page.set_cities("disabled", [{"id": 77, "name": "Other account"}])
    assert picker.count() == 1
    page.set_cities("alpha", [
        {"id": 101, "name": "Olympia", "coords": "50:48"},
        {"id": 102, "name": "Sparta", "coords": "50:49"},
    ])
    assert picker.count() == 3
    assert "Olympia" in picker.itemText(1)
    with pytest.raises(ValueError, match="Select a city"):
        page._form_config()  # No automatic first-city selection.
    picker.setCurrentIndex(2)
    assert page._form_config() == {"city_id": 102, "city_name": "Sparta"}

    # Changing the account data revokes the selection and invalidates consent.
    page.confirm_box.setChecked(True)
    page.set_cities_unavailable("alpha")
    assert not page.confirm_box.isChecked()
    with pytest.raises(ValueError, match="Select a city"):
        page._form_config()


def test_category_pivot_mirrors_existing_canonical_task_filter(page):
    records = [{"name": t, "kind": "background_task"} for t in
               ("alertAttacks", "constructionList", "sellResources")]
    page.set_capabilities(records, enabled=True)
    page.category_combo.setCurrentIndex(3)
    assert page._task_names == ["constructionList"]
    assert page.category_combo.currentIndex() == 3
    assert page.group_tabs.isEnabled()


def test_clicking_visible_category_tabs_filters_actual_catalog(page):
    groups = {
        1: ["alertAttacks", "testTelegramBot"],
        2: ["fillCityWarehouse", "sendResources", "sellResources"],
        3: ["constructionList", "research"],
        4: ["trainArmy"],
        5: ["dumpWorld"],
    }
    names = [name for group in groups.values() for name in group]
    page.set_capabilities([{"name": name, "kind": "background_task"} for name in names], enabled=True)
    for index in (2, 1, 3, 4, 5, 2):
        page.group_tabs.widget(f"group-{index}").click()
        assert page.category_combo.currentIndex() == index
        assert page.group_tabs.currentRouteKey() == f"group-{index}"
        assert set(page._task_names) == set(groups[index])
        assert page.selected_task_name() in groups[index]
    page.group_tabs.widget("group-0").click()
    assert set(page._task_names) == set(names)


def test_construction_table_renders_real_building_levels_and_draft_target(page):
    requests = []
    page.buildings_requested.connect(lambda account_id, city_id: requests.append((account_id, city_id)))
    page.set_capabilities([{
        "name": "constructionList", "kind": "background_task",
        "config_fields": [
            {"name": "city_id", "type": "json", "required": True},
            {"name": "city_name", "type": "json", "required": True},
            {"name": "buildings", "type": "json", "required": True},
            {"name": "shipments", "type": "json", "required": True},
            {"name": "expand_overall", "type": "json", "required": True},
            {"name": "wait_resources", "type": "json", "required": True},
            {"name": "construction_queue", "type": "json", "required": True},
            {"name": "total_time", "type": "json", "required": True},
        ],
    }], enabled=True)
    page.set_cities("alpha", [{"id": 101, "name": "Olympia"}])
    page._form_inputs["city_id"].setCurrentIndex(1)
    assert requests == [("alpha", 101)]
    page.set_buildings("disabled", 101, [])
    assert page.building_table.rowCount() == 0
    page.set_buildings("alpha", 102, [])
    assert page.building_table.rowCount() == 0
    page.set_buildings("alpha", 101, [
        {"position": 2, "level": 10, "name": "Town Hall", "building": "townHall",
         "busy": False, "can_upgrade": True},
        {"position": 4, "level": 5, "name": "Academy", "building": "academy",
         "busy": True, "can_upgrade": False},
    ])
    assert page.building_table.rowCount() == 2
    assert page.building_table.item(0, 1).text() == "Town Hall"
    assert page.building_table.item(0, 3).text() == "10"
    target = page.building_table.cellWidget(0, 4)
    assert target.value() == 10
    assert target.isEnabled()
    target.setValue(12)
    assert page.building_table.cellWidget(1, 4).isEnabled() is False
    assert "actual IkaBot planner" in page.building_note.text()
    page.set_preflight({"account_id": "alpha", "task": "constructionList",
                        "ready": True, "reason": "none", "unresolved_request": False})
    # Rendering a read-only inventory is not permission to start an unprepared task.
    assert page.start_button.isEnabled() is False
    page._form_inputs["city_id"].setCurrentIndex(0)
    assert page.building_table.rowCount() == 0


def test_construction_has_no_raw_plan_override(page):
    page.set_capabilities([{
        "name": "constructionList", "kind": "background_task",
        "config_fields": [
            {"name": key, "type": "json", "required": True}
            for key in ("city_id", "city_name", "buildings", "shipments",
                        "expand_overall", "wait_resources", "construction_queue", "total_time")
        ],
    }], enabled=True)
    assert set(page._form_inputs) == {"city_id"}
    assert not hasattr(page, "config_editor")
    assert not page.start_button.isEnabled()


def test_distribution_uses_verified_resource_policy_and_actual_city_multiselect(page):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QListWidget

    requested = []
    page.cities_requested.connect(requested.append)
    page.set_capabilities([{
        "name": "distributeResources", "kind": "background_task",
        "config_fields": [
            {"name": "resource", "type": "json", "required": True},
            {"name": "mode", "type": "text", "default": "even", "required": False},
            {"name": "cities_ids", "type": "json", "required": False},
            {"name": "useFreighters", "type": "boolean", "required": False},
        ],
    }], enabled=True)
    assert requested == ["alpha"]
    cities = page._form_inputs["cities_ids"]
    assert isinstance(cities, QListWidget)
    assert cities.count() == 0
    page.set_cities("alpha", [
        {"id": 11, "name": "Athens", "coords": "1:2"},
        {"id": 12, "name": "Olympia", "coords": "1:3"},
        {"id": 13, "name": "Sparta", "coords": "1:4"},
    ])
    assert cities.count() == 3
    assert "Athens" in cities.item(0).text()
    resource = page._form_inputs["resource"]
    values = [resource.itemText(i) for i in range(resource.count())]
    assert values == ["wood", "wine", "marble", "crystal", "sulfur"]
    # Required resource is deliberately not assumed: user must choose one.
    with pytest.raises(ValueError, match="Choose an option for resource"):
        page._form_config()
    resource.setCurrentIndex(0)
    assert page._form_config()["resource"] == "wood"
    assert "cities_ids" not in page._form_config()  # all cities through upstream default

    cities.item(0).setCheckState(Qt.Checked)
    with pytest.raises(ValueError, match="at least two"):
        page._form_config()
    cities.item(1).setCheckState(Qt.Checked)
    assert page._form_config()["cities_ids"] == ["11", "12"]
    page._form_inputs["mode"].setCurrentIndex(1)
    with pytest.raises(ValueError, match="Every city produces wood"):
        page._form_config()
    resource.setCurrentIndex(1)
    assert page._form_config()["resource"] == "wine"

    # A refreshed authenticated city set invalidates the previous chosen IDs.
    page.set_cities_unavailable("alpha")
    assert cities.count() == 0
    assert "cities_ids" not in page._form_config()


def test_tavern_cities_are_native_and_never_fabricated(page):
    from PySide6.QtCore import Qt

    from daedalus.desktop.native_controls import TavernCitiesEditor

    page.set_capabilities([{
        "name": "tavernManager", "kind": "background_task",
        "config_fields": [
            {"name": "run_hours", "type": "json", "required": True},
            {"name": "cities_ids", "type": "json", "required": False},
        ],
    }], enabled=True)
    editor = page._form_inputs["cities_ids"]
    assert isinstance(editor, TavernCitiesEditor)
    # A list of city names is not sufficient: real tavern state must come
    # from the selected account before the UI can prepare an executable plan.
    page.set_cities("alpha", [{"id": 30, "name": "Ephesus"}])
    with pytest.raises(ValueError, match="Load real tavern"):
        page._form_config()
    page.set_taverns({
        "account_id": "other", "taverns": [],
    })
    with pytest.raises(ValueError, match="Load real tavern"):
        page._form_config()
    page.set_taverns({
        "account_id": "alpha",
        "taverns": [{
            "city_id": 30, "city_name": "Ephesus",
            "wine": 4000, "wine_per_hour": 25, "has_tavern": True,
            "serving_level": 3, "population": 150, "capacity": 300,
            "satisfaction": 50,
        }],
    })
    assert editor.table.rowCount() == 1
    editor.interval.setValue(1)
    assert page._form_config() == {
        "cities_ids": None, "run_hours": 1, "notification_mode": 2,
    }
    editor.all_cities.setChecked(False)
    with pytest.raises(ValueError, match="Choose at least one city"):
        page._form_config()
    editor.table.item(0, 0).setCheckState(Qt.Checked)
    assert page._form_config()["cities_ids"] == ["30"]


def test_construction_cannot_start_without_verified_preview(page):
    page.set_capabilities([{
        "name": "constructionList", "kind": "background_task",
        "config_fields": [
            {"name": key, "type": "json", "required": True}
            for key in ("city_id", "city_name", "buildings", "shipments", "expand_overall",
                        "wait_resources", "construction_queue", "total_time")
        ],
    }], enabled=True)
    page.set_cities("alpha", [{"id": 101, "name": "Olympia"}])
    page._form_inputs["city_id"].setCurrentIndex(1)
    page.set_preflight({"account_id": "alpha", "task": "constructionList",
                        "ready": True, "reason": "none"})
    emitted = []
    page.launch_requested.connect(lambda *args: emitted.append(args))
    page.confirm_box.setChecked(True)
    assert not page.start_button.isEnabled()
    page._start()
    assert not emitted


def test_daily_rewards_use_three_actual_city_pickers_and_native_favour_options(page):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QListWidget

    requested = []
    page.cities_requested.connect(requested.append)
    page.set_capabilities([{
        "name": "loginDaily", "kind": "background_task",
        "config_fields": [
            {"name": "wine_city", "type": "json", "required": True},
            {"name": "wood_city", "type": "json", "required": False},
            {"name": "luxury_city", "type": "json", "required": False},
            {"name": "favour_tasks", "type": "json", "required": False},
            {"name": "collect_ambrosia", "type": "boolean", "required": False},
        ],
    }], enabled=True)
    assert requested == ["alpha"]
    with pytest.raises(ValueError, match="Select an actual city for wine_city"):
        page._form_config()
    page.set_cities("alpha", [
        {"id": 101, "name": "Olympia", "coords": "15:20"},
        {"id": 102, "name": "Sparta", "coords": "15:22"},
    ])
    wine = page._form_inputs["wine_city"]
    wood = page._form_inputs["wood_city"]
    luxury = page._form_inputs["luxury_city"]
    assert wine.count() == 3
    assert wood.itemText(0) == "Skip optional reward"
    assert luxury.itemText(0) == "Skip optional reward"
    wine.setCurrentIndex(1)
    assert page._form_config()["wine_city"] == 101
    assert "wood_city" not in page._form_config()
    wood.setCurrentIndex(2)
    assert page._form_config()["wood_city"] == 102
    options = page._form_inputs["favour_tasks"]
    assert isinstance(options, QListWidget)
    assert [options.item(i).text() for i in range(options.count())] == [
        "resource", "look", "online", "complete"
    ]
    options.item(0).setCheckState(Qt.Checked)
    options.item(3).setCheckState(Qt.Checked)
    assert page._form_config()["favour_tasks"] == ["resource", "complete"]
    # No city data available after session revocation: old IDs must not persist.
    page.set_cities_unavailable("alpha")
    assert wine.currentIndex() == 0
    assert wood.currentIndex() == 0
    with pytest.raises(ValueError, match="Select an actual city"):
        page._form_config()
    assert options.item(0).checkState() == Qt.Checked


def test_construction_preview_launch_requires_fresh_verified_queue(page, monkeypatch):
    from PySide6.QtCore import Qt

    fields = [{"name": name, "type": "json", "required": True}
              for name in ("city_id", "city_name", "buildings", "shipments",
                           "expand_overall", "wait_resources", "construction_queue",
                           "total_time")]
    page.set_capabilities([{
        "name": "constructionList", "kind": "background_task",
        "config_fields": fields,
    }], enabled=True)
    page.set_cities("alpha", [{"id": 101, "name": "Olympia"}])
    page._form_inputs["city_id"].setCurrentIndex(1)
    page.set_buildings("alpha", 101, [{
        "position": 2, "level": 10, "name": "Town Hall", "building": "townHall",
        "busy": False, "can_upgrade": True,
    }])
    page.set_preflight({
        "account_id": "alpha", "task": "constructionList",
        "ready": True, "reason": "none", "unresolved_request": False,
    })
    button = page.construction_preview_button
    assert button.isEnabled()
    assert not page.start_button.isEnabled()
    target = page.building_table.cellWidget(0, 4)
    target.setValue(11)
    choice = page.building_table.item(0, 0)
    choice.setCheckState(Qt.Checked)
    requests = []
    page.construction_preview_requested.connect(
        lambda aid, city, upgrades: requests.append((aid, city, upgrades))
    )
    page._request_construction_preview()
    assert requests == [("alpha", 101, [{"position": 2, "target_level": 11}])]
    assert not page.start_button.isEnabled()
    config = {
        "city_id": 101, "city_name": "Olympia", "buildings": [{
            "position": 2, "level": 10, "name": "Town Hall",
            "building": "townHall", "upgradeTo": 11, "isBusy": False,
            "constructionTime": 90, "constructionTimes": [90],
        }],
        "shipments": [], "expand_overall": True, "wait_resources": False,
        "construction_queue": [90], "total_time": 90,
    }
    page.set_construction_preview({
        "account_id": "disabled", "city_id": 101, "ready": True,
        "config": config, "costs": [400, 0, 0, 0, 0],
        "missing": [0] * 5, "estimated_seconds": 90,
    })
    assert not page.start_button.isEnabled()
    page.set_construction_preview({
        "account_id": "alpha", "city_id": 101, "ready": True,
        "config": config, "costs": [400, 0, 0, 0, 0],
        "missing": [0] * 5, "estimated_seconds": 90,
    })
    assert page.start_button.isEnabled()
    assert "Actual IkaBot costs" in page.building_note.text()
    emitted = []
    page.launch_requested.connect(lambda *args: emitted.append(args))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page.confirm_box.setChecked(True)
    page._start()
    assert len(emitted) == 1
    assert emitted[0][0:3] == ("alpha", "constructionList", config)


def test_editing_construction_queue_after_preview_revokes_approval(page):
    from PySide6.QtCore import Qt

    page.set_capabilities([{
        "name": "constructionList", "kind": "background_task",
        "config_fields": [
            {"name": key, "type": "json", "required": True}
            for key in ("city_id", "city_name", "buildings", "shipments",
                        "expand_overall", "wait_resources", "construction_queue",
                        "total_time")
        ],
    }], enabled=True)
    page.set_cities("alpha", [{"id": 101, "name": "Olympia"}])
    page._form_inputs["city_id"].setCurrentIndex(1)
    page.set_buildings("alpha", 101, [{
        "position": 2, "level": 10, "name": "Town Hall", "building": "townHall",
        "busy": False, "can_upgrade": True,
    }])
    target = page.building_table.cellWidget(0, 4)
    target.setValue(11)
    page.building_table.item(0, 0).setCheckState(Qt.Checked)
    page._request_construction_preview()
    page.set_construction_preview({
        "account_id": "alpha", "city_id": 101, "ready": False,
        "config": {"city_id": 101}, "costs": [400, 0, 0, 0, 0],
        "missing": [300, 0, 0, 0, 0], "estimated_seconds": 90,
    })
    assert page._construction_prepared is None
    assert "Missing: Wood" in page.building_note.text()
    page._request_construction_preview()
    page.set_construction_preview({
        "account_id": "alpha", "city_id": 101, "ready": True,
        "config": {"city_id": 101}, "costs": [400, 0, 0, 0, 0],
        "missing": [0] * 5, "estimated_seconds": 90,
    })
    assert page._construction_preview_ready
    target.setValue(12)
    assert not page._construction_preview_ready
    assert page._construction_prepared is None
    assert page._pending_preview_key is None
    page.set_cities_unavailable("alpha")
    assert not page._construction_preview_ready
    assert page.building_table.rowCount() == 0


def test_unknown_compound_engine_fields_do_not_create_raw_json_form_wall(page):
    """Unreviewed complex configs must not impersonate a native game plan."""
    page.set_capabilities([{
        "name": "attackBarbarians", "kind": "background_task",
        "config_fields": [
            {"name": "island", "type": "json", "required": True},
            {"name": "city", "type": "json", "required": True},
            {"name": "plan", "type": "json", "required": True},
            {"name": "ship_capacity", "type": "json", "required": True},
        ],
    }], enabled=True)
    assert not page._form_inputs
    assert page.expert_note.isVisible() is False or not page.expert_note.isHidden()
    page.set_preflight({
        "account_id": "alpha", "task": "attackBarbarians",
        "ready": True, "reason": "none", "unresolved_request": False,
    })
    assert not page.start_button.isEnabled()
    with pytest.raises(ValueError, match="dedicated native editor"):
        page._form_config()
    assert not page.start_selected_button.isEnabled()
    assert not hasattr(page, "advanced_toggle")


def test_donate_once_requires_scoped_preview(page, monkeypatch):
    from daedalus.engine_registry import inspect_engine

    capability = next(c for c in inspect_engine() if c.name == "donate")
    page.set_capabilities([capability.to_dict()], enabled=True)
    page.set_cities("alpha", [{"id": 1, "name": "Town"}])
    page.set_preflight({"account_id": "alpha", "task": "donate", "ready": True,
                        "reason": "none"})
    page._form_inputs["city_id"].setCurrentIndex(1)
    page._form_inputs["project"].setCurrentIndex(0)
    page._form_inputs["amount"].setValue(100)
    assert not page.start_button.isEnabled()
    calls = []
    page.donation_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    assert calls[0][:2] == ("alpha", {"city_id": 1, "project": "resource", "amount": 100})
    nonce = calls[0][2]
    result = {"account_id": "alpha", "city_id": 1, "project": "resource",
              "city_name": "Town", "project_name": "Forest", "amount": 100,
              "stock": 1000, "remaining": 400, "level": 2, "ready": True,
              "preview_id": "a" * 43, "expires_in": 120}
    page.set_donation_preview(result, "wrong")
    assert not page.start_button.isEnabled()
    page.set_donation_preview(result, nonce)
    assert page.start_button.isEnabled()
    page.confirm_box.setChecked(True)
    page._form_inputs["amount"].setValue(101)
    assert not page.start_button.isEnabled()
    assert not page.confirm_box.isChecked()
    page._request_native_preview()
    page.set_donation_preview({**result, "amount": 101}, calls[-1][2])
    launched = []
    page.launch_requested.connect(lambda *args: launched.append(args))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page.confirm_box.setChecked(True)
    page._start()
    assert launched[0][:3] == ("alpha", "donate", {"preview_id": "a" * 43})


@pytest.mark.parametrize("task", ["modifyProduction", "modifyAcademyWorkers", "modifyTempleWorkers"])
def test_worker_editor_requires_scope_bound_preview(page, monkeypatch, task):
    from daedalus.engine_registry import inspect_engine

    capability = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([capability.to_dict()], enabled=True)
    page.set_cities("alpha", [{"id": 1, "name": "Town"}])
    page.set_preflight({"account_id": "alpha", "task": task, "ready": True,
                        "reason": "none"})
    page._form_inputs["city_id"].setCurrentIndex(1)
    page._form_inputs["percentage"].setValue(50)
    if task == "modifyProduction":
        page._form_inputs["project"].setCurrentIndex(0)
        page._form_inputs["overcharge"].setChecked(False)
    assert not page.start_button.isEnabled()
    calls = []
    page.worker_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    account, name, draft, nonce = calls[0]
    assert account == "alpha" and name == task
    assert draft["percentage"] == 50 and draft["city_id"] == 1
    result = {"account_id": "alpha", "task": task, **draft, "city_name": "Town",
              "current": 25, "maximum": 100, "extra": 0, "target": 50, "ready": True,
              "preview_id": "a" * 43, "expires_in": 120}
    page.set_worker_preview(result, "wrong")
    assert not page.start_button.isEnabled()
    page.set_worker_preview(result, nonce)
    assert page.start_button.isEnabled()
    page.confirm_box.setChecked(True)
    page._form_inputs["percentage"].setValue(51)
    assert not page.start_button.isEnabled()
    assert not page.confirm_box.isChecked()
    page._request_native_preview()
    page.set_worker_preview({**result, "percentage": 51, "target": 51}, calls[-1][3])
    launched = []
    page.launch_requested.connect(lambda *args: launched.append(args))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page.confirm_box.setChecked(True)
    page._start()
    assert launched[0][:3] == ("alpha", task, {"preview_id": "a" * 43})


def test_layout_editor_two_owned_cities_and_review(page, monkeypatch):
    from daedalus.engine_registry import inspect_engine

    task = "reorganizeCityBuildings"
    capability = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([capability.to_dict()], enabled=True)
    page.set_cities("alpha", [{"id": 1, "name": "Town"}, {"id": 2, "name": "Template"}])
    page.set_preflight({"account_id": "alpha", "task": task, "ready": True, "reason": "none"})
    page._form_inputs["city_id"].setCurrentIndex(1)
    page._form_inputs["template_city_id"].setCurrentIndex(2)
    calls = []
    page.layout_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    account, draft, nonce = calls[0]
    assert account == "alpha" and draft == {"city_id": 1, "template_city_id": 2}
    assert not page.start_button.isEnabled()
    result = {"account_id": "alpha", **draft, "city_name": "Town", "template_name": "Template",
              "moves": [{"from": 1, "to": 2, "building": "academy", "displaced": "warehouse"}],
              "ready": True, "preview_id": "a" * 43, "expires_in": 120}
    page.set_layout_preview(result, "wrong")
    assert not page.start_button.isEnabled()
    page.set_layout_preview(result, nonce)
    assert page.start_button.isEnabled()
    launched = []
    page.launch_requested.connect(lambda *args: launched.append(args))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page.confirm_box.setChecked(True)
    page._start()
    assert launched[0][:3] == ("alpha", task, {"preview_id": "a" * 43})


def test_new_building_editor_inventory_and_review(page, monkeypatch):
    from daedalus.engine_registry import inspect_engine

    task = "constructBuilding"
    capability = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([capability.to_dict()], enabled=True)
    page.set_cities("alpha", [{"id": 1, "name": "Town"}, {"id": 2, "name": "Other"}])
    page.set_preflight({"account_id": "alpha", "task": task, "ready": True, "reason": "none"})
    page._form_inputs["city_id"].setCurrentIndex(1)
    calls = []
    page.build_options_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    assert calls[0][:2] == ("alpha", 1)
    result = {"account_id": "alpha", "city_id": 1, "options": [
        {"position": 1, "building_id": 4, "name": "Academy", "surface": "land",
         "costs": [20, 0, 0, 0, 0], "ready": True}]}
    page.set_build_options(result, "wrong")
    assert page._form_inputs["position"].count() == 1
    page.set_build_options(result, calls[0][2])
    page._form_inputs["position"].setCurrentIndex(1)
    reviews = []
    page.build_preview_requested.connect(lambda *args: reviews.append(args))
    page._request_native_preview()
    assert reviews[0][:2] == ("alpha", {"city_id": 1, "position": 1, "building_id": 4})
    assert not page.start_button.isEnabled()
    plan = {"account_id": "alpha", "city_id": 1, **result["options"][0],
            "preview_id": "a" * 43, "expires_in": 120}
    page.set_build_preview(plan, reviews[0][2])
    assert page.start_button.isEnabled()
    launched = []
    page.launch_requested.connect(lambda *args: launched.append(args))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page.confirm_box.setChecked(True)
    page._start()
    assert launched[0][:3] == ("alpha", task, {"preview_id": "a" * 43})
    page._form_inputs["city_id"].setCurrentIndex(2)
    assert page._form_inputs["position"].count() == 1


def test_station_editor_requires_owned_city_preview(page, monkeypatch):
    from daedalus.engine_registry import inspect_engine

    task = "stationArmy"
    capability = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([capability.to_dict()], enabled=True)
    page.set_cities("alpha", [{"id": 1, "name": "Origin"}, {"id": 2, "name": "Target"}])
    page.set_preflight({"account_id": "alpha", "task": task, "ready": True, "reason": "none"})
    page._form_inputs["city_id"].setCurrentIndex(1)
    page._form_inputs["destination_city_id"].setCurrentIndex(2)
    page._form_inputs["ground"].setChecked(True)
    calls = []
    page.station_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    assert calls[0][:2] == ("alpha", {"city_id": 1, "destination_city_id": 2, "ground": True})
    assert not page.start_button.isEnabled()
    result = {"account_id": "alpha", **calls[0][1], "city_name": "Origin", "destination_name": "Target",
              "total": 5, "weight": 10, "capacity": 20, "ready": True,
              "preview_id": "a" * 43, "expires_in": 120}
    page.set_station_preview(result, "wrong")
    assert not page.start_button.isEnabled()
    page.set_station_preview(result, calls[0][2])
    assert page.start_button.isEnabled()
    launched = []
    page.launch_requested.connect(lambda *args: launched.append(args))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page.confirm_box.setChecked(True)
    page._start()
    assert launched[0][:3] == ("alpha", task, {"preview_id": "a" * 43})


def test_grind_editor_named_cities_and_review(page, monkeypatch):
    from daedalus.engine_registry import inspect_engine

    task = "autoBarbarians"
    capability = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([capability.to_dict()], enabled=True)
    page.set_cities("alpha", [{"id": 1, "name": "Origin"}, {"id": 2, "name": "Target"}])
    page.set_preflight({"account_id": "alpha", "task": task, "ready": True, "reason": "none"})
    page._form_inputs["city_id"].setCurrentIndex(1)
    page._form_inputs["target_city_id"].setCurrentIndex(2)
    page._form_inputs["send_notifications"].setChecked(False)
    calls = []
    page.grind_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    assert calls[0][:2] == ("alpha", {"city_id": 1, "target_city_id": 2, "send_notifications": False})
    result = {"account_id": "alpha", **calls[0][1], "city_name": "Origin", "target_name": "Target",
              "level": 1, "requirements": [{"name": "Unit", "available": 100, "required": 90}],
              "available_ships": 10, "required_ships": 8, "ready": True,
              "preview_id": "a" * 43, "expires_in": 120}
    page.set_grind_preview(result, "wrong")
    assert not page.start_button.isEnabled()
    page.set_grind_preview(result, calls[0][2])
    assert page.start_button.isEnabled()
    launched = []
    page.launch_requested.connect(lambda *args: launched.append(args))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page.confirm_box.setChecked(True)
    page._start()
    assert launched[0][:3] == ("alpha", task, {"preview_id": "a" * 43})


def test_attack_editor_native_waves_and_review(page, monkeypatch):
    from daedalus.engine_registry import inspect_engine

    task = "attackBarbarians"
    capability = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([capability.to_dict()], enabled=True)
    page.set_cities("alpha", [{"id": 1, "name": "Origin"}, {"id": 2, "name": "Target"}])
    page.set_preflight({"account_id": "alpha", "task": task, "ready": True, "reason": "none"})
    page._form_inputs["city_id"].setCurrentIndex(1)
    page._form_inputs["target_city_id"].setCurrentIndex(2)
    inventory = []
    page.attack_inventory_requested.connect(lambda *args: inventory.append(args))
    page._request_native_preview()
    assert inventory[0][:2] == ("alpha", 1)
    result = {"account_id": "alpha", "city_id": 1, "available_ships": 100,
              "units": [{"unit_id": "302", "name": "Unit", "available": 100}]}
    editor = page._form_inputs["waves"]
    page.set_attack_inventory(result, "wrong")
    assert not editor.loaded
    page.set_attack_inventory(result, inventory[0][2])
    assert editor.loaded and len(editor.waves) == 1
    editor.waves[0][3][0].setValue(30)
    editor.waves[0][1].setValue(2)
    editor.add_wave()
    editor.waves[1][3][0].setValue(10)
    editor.waves[1][2].setChecked(True)
    calls = []
    page.attack_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    draft = calls[0][1]
    assert draft["city_id"] == 1 and draft["target_city_id"] == 2
    assert draft["waves"][0]["units"] == {"302": 30}
    assert draft["waves"][1]["loot"] is True
    plan = {"account_id": "alpha", "city_id": 1, "target_city_id": 2, "city_name": "Origin",
            "target_name": "Target", "level": 1, "available_ships": 100, "required_ships": 4,
            "reviewed_waves": draft["waves"], "waves": [
                {"round": 1, "loot": False, "ships": 2, "units": [{"name": "Unit", "amount": 30}]},
                {"round": 2, "loot": True, "ships": 0, "units": [{"name": "Unit", "amount": 10}]},
            ], "ready": True, "preview_id": "a" * 43, "expires_in": 120}
    page.set_attack_preview(plan, calls[0][2])
    assert page.start_button.isEnabled()
    launched = []
    page.launch_requested.connect(lambda *args: launched.append(args))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page.confirm_box.setChecked(True)
    page._start()
    assert launched[0][:3] == ("alpha", task, {"preview_id": "a" * 43})
    page._form_inputs["city_id"].setCurrentIndex(2)
    assert not editor.loaded


def test_vacation_editor_blocks_recovery_and_active_jobs(page, monkeypatch):
    from daedalus.engine_registry import inspect_engine

    task = "vacationMode"
    capability = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([capability.to_dict()], enabled=True)
    page.set_cities("alpha", [{"id": 1, "name": "Town"}])
    page.set_preflight({"account_id": "alpha", "task": task, "ready": True, "reason": "none"})
    page._form_inputs["city_id"].setCurrentIndex(1)
    calls = []
    page.vacation_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    assert calls[0][:2] == ("alpha", 1)
    result = {"account_id": "alpha", "city_id": 1, "city_name": "Town",
              "active_jobs": 0, "managed_active": False, "recovery_disabled": False,
              "ready": False, "preview_id": None, "expires_in": None}
    page.set_vacation_preview(result, calls[0][2])
    assert not page.start_button.isEnabled()
    page._request_native_preview()
    page.set_vacation_preview({**result, "recovery_disabled": True, "ready": True,
                               "preview_id": "a" * 43, "expires_in": 120}, calls[1][2])
    assert page.start_button.isEnabled()
    launched = []
    page.launch_requested.connect(lambda *args: launched.append(args))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page.confirm_box.setChecked(True)
    page._start()
    assert launched[0][:3] == ("alpha", task, {"preview_id": "a" * 43})


def test_construction_review_queue_uses_ticket_and_explicit_batch_confirmation(page, monkeypatch):
    from PySide6.QtCore import Qt

    fields = [{"name": name, "type": "json", "required": True}
              for name in ("city_id", "city_name", "buildings", "shipments",
                           "expand_overall", "wait_resources", "construction_queue",
                           "total_time")]
    page.set_capabilities([{
        "name": "constructionList", "kind": "background_task",
        "config_fields": fields,
    }], enabled=True)
    page.set_cities("alpha", [{"id": 101, "name": "Olympia"}])
    page._form_inputs["city_id"].setCurrentIndex(1)
    page.set_buildings("alpha", 101, [{
        "position": 2, "level": 10, "name": "Town Hall", "building": "townHall",
        "busy": False, "can_upgrade": True,
    }])
    page.set_preflight({
        "account_id": "alpha", "task": "constructionList",
        "ready": True, "reason": "none", "unresolved_request": False,
    })
    button = page.construction_preview_button
    assert button.isEnabled()
    assert not page.start_button.isEnabled()
    target = page.building_table.cellWidget(0, 4)
    target.setValue(11)
    choice = page.building_table.item(0, 0)
    choice.setCheckState(Qt.Checked)
    requests = []
    page.construction_preview_requested.connect(
        lambda aid, city, upgrades: requests.append((aid, city, upgrades))
    )
    page._request_construction_preview()
    assert requests == [("alpha", 101, [{"position": 2, "target_level": 11}])]
    assert not page.start_button.isEnabled()
    config = {
        "city_id": 101, "city_name": "Olympia", "buildings": [{
            "position": 2, "level": 10, "name": "Town Hall",
            "building": "townHall", "upgradeTo": 11, "isBusy": False,
            "constructionTime": 90, "constructionTimes": [90],
        }],
        "shipments": [], "expand_overall": True, "wait_resources": False,
        "construction_queue": [90], "total_time": 90,
    }
    page.set_construction_preview({
        "account_id": "disabled", "city_id": 101, "ready": True,
        "config": config, "costs": [400, 0, 0, 0, 0],
        "missing": [0] * 5, "estimated_seconds": 90,
    })
    assert not page.start_button.isEnabled()
    page.set_construction_preview({
        "account_id": "alpha", "city_id": 101, "ready": True,
        "config": config, "costs": [400, 0, 0, 0, 0],
        "missing": [0] * 5, "estimated_seconds": 90,
        "preview_id": "a" * 43, "expires_in": 120,
    })
    assert page.start_button.isEnabled()
    assert "Actual IkaBot costs" in page.building_note.text()
    emitted = []
    page.reviewed_batch_requested.connect(lambda entries: emitted.append(entries))
    page.confirm_box.setChecked(True)
    assert page.queue_review_button.isEnabled()
    page._queue_review()
    assert not page.start_button.isEnabled()
    assert page.review_queue_table.rowCount() == 1
    assert not emitted
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.No)
    page._start_reviewed_batch()
    assert not emitted and page.review_queue_table.rowCount() == 1
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page._start_reviewed_batch()
    assert emitted == [[{"account_id": "alpha", "task": "constructionList", "preview_id": "a" * 43}]]
    assert page.review_queue_table.rowCount() == 0


def test_station_editor_all_origins_and_both_categories(page, monkeypatch):
    from daedalus.engine_registry import inspect_engine

    task = "stationArmy"
    capability = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([capability.to_dict()], enabled=True)
    page.set_cities("alpha", [{"id": 1, "name": "Origin"}, {"id": 2, "name": "Target"}, {"id": 3, "name": "Another"}])
    page.set_preflight({"account_id": "alpha", "task": task, "ready": True, "reason": "none"})
    page._form_inputs["city_id"].setCurrentIndex(1)
    page._form_inputs["destination_city_id"].setCurrentIndex(2)
    page._form_inputs["ground"].setChecked(False)
    page._form_inputs["all_origins"].setChecked(True)
    page._form_inputs["both"].setChecked(True)
    calls = []
    page.station_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    assert calls[0][:2] == ("alpha", {"city_id": 1, "destination_city_id": 2, "ground": True, "all_origins": True, "both": True})
    assert not page.start_button.isEnabled()
    result = {"account_id": "alpha", **calls[0][1], "city_name": "Origin", "destination_name": "Target",
              "total": 20, "weight": 20, "capacity": 20, "ready": True,
              "deployments": [{"city_id": i, "city_name": name, "ground": g, "total": 5,
                               "weight": 10 if g else None, "capacity": 20 if g else None}
                              for i, name in [(1, "Origin"), (3, "Another")] for g in (True, False)],
              "preview_id": "a" * 43, "expires_in": 120}
    page.set_station_preview(result, "wrong")
    assert not page.start_button.isEnabled()
    page.set_station_preview(result, calls[0][2])
    assert page.start_button.isEnabled()
    assert "Another → Target" in page.building_note.text()
    launched = []
    page.launch_requested.connect(lambda *args: launched.append(args))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page.confirm_box.setChecked(True)
    page._start()
    assert launched[0][:3] == ("alpha", task, {"preview_id": "a" * 43})


def test_worker_editor_reviews_both_projects_in_selected_cities(page):
    from PySide6.QtCore import Qt

    from daedalus.engine_registry import inspect_engine

    task = "modifyProduction"
    capability = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([capability.to_dict()], enabled=True)
    page.set_cities("alpha", [{"id": 1, "name": "Town"}, {"id": 2, "name": "Another"}])
    page.set_preflight({"account_id": "alpha", "task": task, "ready": True, "reason": "none"})
    page._form_inputs["city_id"].setCurrentIndex(1)
    page._form_inputs["project"].setCurrentIndex(2)
    page._form_inputs["percentage"].setValue(50)
    page._form_inputs["additional_city_ids"].item(1).setCheckState(Qt.Checked)
    calls = []
    page.worker_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    _, _, draft, nonce = calls[-1]
    assert draft == {"city_id": 1, "percentage": 50, "project": "both", "overcharge": False,
                     "additional_city_ids": [2]}
    rows = [{"city_id": cid, "city_name": name, "project": project,
             "current": 25, "maximum": 100, "extra": 20, "target": 50}
            for cid, name in ((1, "Town"), (2, "Another"))
            for project in ("resource", "tradegood")]
    page.set_worker_preview({"account_id": "alpha", "task": task, **draft, "city_name": "Town",
                             "current": 100, "maximum": 400, "extra": 80, "target": 200,
                             "assignments": rows, "ready": True,
                             "preview_id": "a"*43, "expires_in": 120}, nonce)
    assert page.start_button.isEnabled()
    assert "Another" in page.building_note.text()
    page._form_inputs["additional_city_ids"].item(1).setCheckState(Qt.Unchecked)
    assert not page.start_button.isEnabled()


def test_construction_supplier_choices_are_scoped_and_invalidate_ticket(page):
    from PySide6.QtCore import Qt

    fields = [{"name": name, "type": "json", "required": True}
              for name in ("city_id", "city_name", "buildings", "shipments",
                           "expand_overall", "wait_resources", "construction_queue", "total_time")]
    page.set_capabilities([{"name": "constructionList", "kind": "background_task",
                            "config_fields": fields}], enabled=True)
    page.set_cities("alpha", [{"id": 101, "name": "Target"}, {"id": 102, "name": "Supplier"}])
    page._form_inputs["city_id"].setCurrentIndex(1)
    page.set_buildings("alpha", 101, [{"position": 2, "level": 10, "name": "Town Hall",
                                       "building": "townHall", "busy": False, "can_upgrade": True}])
    page.set_preflight({"account_id": "alpha", "task": "constructionList",
                        "ready": True, "reason": "none", "unresolved_request": False})
    page.building_table.item(0,0).setCheckState(Qt.Checked)
    page.building_table.cellWidget(0,4).setValue(11)
    page.construction_supply_mode.setCurrentIndex(1)
    assert page.construction_suppliers.count() == 1
    page.construction_suppliers.item(0).setCheckState(Qt.Checked)
    requests = []
    page.construction_supply_preview_requested.connect(lambda *args: requests.append(args))
    page._request_construction_preview()
    assert requests[-1][3] == {"source_ids": [102], "useFreighters": False,
                               "round_up": False, "supply_only": False}
    page._construction_ticket = ("a"*43, 999999999)
    page._construction_preview_ready = True
    page.construction_round_up.setChecked(True)
    assert page._construction_ticket is None and not page._construction_preview_ready
    page._form_inputs["city_id"].setCurrentIndex(2)
    assert page.construction_suppliers.item(0).data(Qt.UserRole) == 101
    assert page.construction_supply_mode.currentIndex() == 0


def test_explicit_review_scope_requires_every_selected_account(page):
    import time

    page.set_accounts([
        {"id": aid, "label": aid, "world": "s301-en", "player": aid, "enabled": True}
        for aid in ("alpha", "beta", "gamma")
    ])
    page.set_capabilities([{"name": "constructionList", "kind": "background_task"},
                           {"name": "alertAttacks", "kind": "background_task"}], enabled=True)
    page.select_task("constructionList")
    page._bulk_account_ids = ["alpha", "beta"]
    page._bulk_explicit = True
    page._review_queue["alpha"] = {
        "account_id": "alpha", "task": "constructionList", "preview_id": "a" * 43,
        "summary": "Example", "expires": time.monotonic() + 120,
    }
    page._render_review_queue()
    assert not page.review_queue_start.isEnabled()
    page.select_task("alertAttacks")
    assert not page.review_queue_start.isEnabled()
    page.select_task("constructionList")
    page._review_queue["beta"] = {
        "account_id": "beta", "task": "constructionList", "preview_id": "b" * 43,
        "summary": "Example", "expires": time.monotonic() + 120,
    }
    page._render_review_queue()
    assert page.review_queue_start.isEnabled()
    page._bulk_account_ids.append("gamma")
    page._update_review_queue_controls()
    assert not page.review_queue_start.isEnabled()


def test_native_command_scopes_are_local_and_status_scope_is_independent(page, monkeypatch):
    from daedalus.desktop.account_scope import AccountSelectionDialog

    page.shared_production_editor = True
    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": aid != "disabled"}
                       for aid in ("alpha", "beta", "disabled")])
    page.set_capabilities([{"name": task, "kind": "background_task"} for task in
                           ("constructionList", "alertAttacks", "vacationMode")], True)
    page.select_task("constructionList")
    assert page._explicit_review_scope() == {"alpha", "beta"}

    def select_beta(dialog):
        assert set(dialog.checkboxes) == {"alpha", "beta"}
        dialog.checkboxes["alpha"].setChecked(False)
        dialog.checkboxes["beta"].setChecked(True)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(AccountSelectionDialog, "exec", select_beta)
    page._choose_bulk_accounts()
    assert page._explicit_review_scope() == {"beta"}
    assert page.selected_account_id() == "beta"
    page.select_task("alertAttacks")
    assert page._bulk_account_ids == ["alpha", "beta"]
    page.select_task("constructionList")
    assert page._explicit_review_scope() == {"beta"}

    def select_status(dialog):
        assert "disabled" in dialog.checkboxes
        for aid, checkbox in dialog.checkboxes.items():
            checkbox.setChecked(aid == "disabled")
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(AccountSelectionDialog, "exec", select_status)
    page._choose_status_accounts()
    assert page._status_selection() == ["disabled"]
    assert page._explicit_review_scope() == {"beta"}
    page.select_task("vacationMode")
    assert page._explicit_review_scope() is None
    assert page.choose_bulk_button.isHidden()


def test_all_account_dialog_button_restores_every_account(page, monkeypatch):
    from daedalus.desktop.account_scope import AccountSelectionDialog

    page.shared_production_editor = True
    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    page.set_capabilities([{"name": "constructionList", "kind": "background_task"}], True)
    page._bulk_account_ids = ["alpha"]
    page._bulk_explicit = True

    def accept_all(dialog):
        assert dialog.selected_ids() == ["alpha"]
        dialog._accept_all()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(AccountSelectionDialog, "exec", accept_all)
    page._choose_bulk_accounts()
    assert page._bulk_account_ids == ["alpha", "beta"]
    assert not page._bulk_explicit
    assert page._explicit_review_scope() == {"alpha", "beta"}


def test_review_batch_cannot_launch_after_expiry_inside_confirmation(page, monkeypatch):
    import time

    page.set_capabilities([{"name": "constructionList", "kind": "background_task"}], True)
    page._review_queue["alpha"] = {"account_id": "alpha", "task": "constructionList",
                                  "preview_id": "a" * 43, "summary": "Synthetic review",
                                  "expires": time.monotonic() + 120}
    page._render_review_queue()
    emitted = []
    page.reviewed_batch_requested.connect(emitted.append)

    def expire(*args):
        page._review_queue["alpha"]["expires"] = time.monotonic() - 1
        return QMessageBox.Yes

    monkeypatch.setattr(QMessageBox, "question", expire)
    page._start_reviewed_batch()
    assert not emitted


def test_batch_receipts_distinguish_queued_uncertain_and_unattempted(page):
    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta", "gamma")])
    page.set_batch_launch_result({"account_ids": ["alpha", "beta", "gamma"],
        "submitted": [{"account_id": "alpha", "status": "queued"}], "blocked": [],
        "halted": {"account_id": "beta", "status": "unconfirmed"}})
    assert [page.batch_receipt_table.item(i, 1).text() for i in range(3)] == [
        "Queued", "Unconfirmed", "Not attempted"]
    page.set_batch_status([])
    assert page.batch_receipt_table.rowCount() == 3
    page.reset_backend_context()
    assert page.batch_receipt_table.rowCount() == 0


def test_common_warehouse_policy_never_copies_city_selection(page):
    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "fillCityWarehouse")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", [{"id": 101, "name": "Alpha port"}])
    page.set_cities("beta", [{"id": 202, "name": "Beta port"}])
    page.select_account("alpha")
    page._form_inputs["destination_city"].setCurrentIndex(1)
    page._form_inputs["resource"].setCurrentIndex(3)
    page._form_inputs["useFreighters"].setChecked(True)
    common = page._shared_policy_values()
    assert set(common) == {"resource", "useFreighters", "selected_sources_only", "source_reserve", "target_stock"}
    assert common["source_reserve"] == ("number", 0)
    assert common["target_stock"] == ("optional_stock", None)
    assert common["selected_sources_only"] == ("check", False)
    page.select_account("beta")
    page._restore_shared_policy(common)
    assert page._form_inputs["resource"].currentIndex() == 3
    assert page._form_inputs["useFreighters"].isChecked()
    assert page._form_inputs["destination_city"].currentIndex() == 0
    assert not page.confirm_box.isChecked()


def test_shared_resource_reserves_carry_without_source_or_destination_ids(page):
    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "consolidateResources")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", [{"id": 101, "name": "Alpha"}])
    page.set_cities("beta", [{"id": 202, "name": "Beta"}])
    page.select_account("alpha")
    page._form_inputs["limits"].values[0].setValue(12345)
    page._form_inputs["destinationCityId"].setCurrentIndex(1)
    common = page._shared_policy_values()
    assert common["limits"] == ("amounts", (12345, -1, -1, -1, -1))
    assert "destinationCityId" not in common and "sourceCityIds" not in common
    page.select_account("beta")
    page._restore_shared_policy(common)
    assert page._form_inputs["limits"].to_config() == [12345, -1, -1, -1, -1]
    assert page._form_inputs["destinationCityId"].currentIndex() == 0
    assert not page.confirm_box.isChecked()


def test_tavern_common_policy_reuses_percentage_without_account_city_selection(page):
    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "tavernManager")
    page.set_capabilities([cap.to_dict()], True)
    page.select_account("alpha")
    editor = page._form_inputs["cities_ids"]
    editor.mode.setCurrentIndex(1)
    editor.percentage.setValue(63)
    editor.all_cities.setChecked(False)
    common = page._shared_policy_values()
    page.select_account("beta")
    page._restore_shared_policy(common)
    next_editor = page._form_inputs["cities_ids"]
    assert next_editor.mode.currentIndex() == 1
    assert next_editor.percentage.value() == 63
    assert not next_editor.all_cities.isChecked()
    assert next_editor.table.rowCount() == 0
    assert not page.confirm_box.isChecked()


def test_reopened_batch_history_is_read_only_and_keeps_parent_summary(page, tmp_path):
    from uuid import uuid4

    from daedalus.desktop.batch_history import BatchHistory

    rows = [{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
            for aid in ("alpha", "beta", "gamma")]
    page.set_accounts(rows)
    history = BatchHistory("https://example.invalid", rows, tmp_path / "batch.sqlite3")
    entries = [{"account_id": row["id"], "task": "donate"} for row in rows]
    batch = history.begin(entries)
    first, second = str(uuid4()), str(uuid4())
    history.record(batch, "alpha", "dispatching", request_id=first)
    history.record(batch, "alpha", "queued", request_id=first)
    history.record(batch, "beta", "dispatching", request_id=second)
    emitted = []
    page.reviewed_batch_requested.connect(emitted.append)
    page.set_batch_history(history.recent())
    assert page.batch_history_picker.count() == 1
    assert page.batch_receipt_table.item(0, 1).text() == "Queued"
    assert page.batch_receipt_table.item(1, 1).text() == "Unconfirmed"
    assert page.batch_receipt_table.item(2, 1).text() == "Not attempted"
    assert second in page.batch_receipt_table.item(1, 2).text()
    assert "1 receipts · 0 blocked · 1 unconfirmed · 1 not attempted" in page.batch_receipt_summary.text()
    page.set_batch_status([])
    assert page.batch_receipt_table.rowCount() == 3
    assert not emitted
    page.reset_backend_context()
    assert page.batch_history_picker.count() == 0
    assert page.batch_receipt_table.rowCount() == 0


@pytest.mark.parametrize("targets,expected", [
    ([{"id": 202, "name": "Port"}], 1),
    ([{"id": 202, "name": "Other"}], 0),
    ([{"id": 202, "name": "Port"}, {"id": 203, "name": "Port"}], 0),
])
def test_explicit_name_suggestion_uses_only_unique_owned_city(page, targets, expected):
    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "fillCityWarehouse")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", [{"id": 101, "name": "Port"}])
    page._form_inputs["destination_city"].setCurrentIndex(1)
    names = page._capture_city_names()
    assert names == {"destination_city": "Port"}
    page.select_account("beta")
    page._pending_city_mapping = ("beta", "fillCityWarehouse", names)
    page.set_cities("beta", targets)
    assert page._form_inputs["destination_city"].currentIndex() == expected
    assert not page.confirm_box.isChecked()
    assert page._pending_city_mapping is None
    if expected:
        page._form_inputs["resource"].setCurrentIndex(0)
        assert page._form_config()["destination_city"] == 202
    else:
        assert "missing or ambiguous" in page.building_note.text()


def test_three_account_review_keeps_first_shared_policy_after_override(page):
    import time

    from daedalus.engine_registry import inspect_engine

    page.shared_production_editor = True
    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta", "gamma")])
    cap = next(c for c in inspect_engine() if c.name == "fillCityWarehouse")
    page.set_capabilities([cap.to_dict()], True)
    for aid, cid in (("alpha", 101), ("beta", 202), ("gamma", 303)):
        page.set_cities(aid, [{"id": cid, "name": "Port"}, {"id": cid + 1, "name": "Alternate"}])
    page.match_city_names.setChecked(True)
    page._form_inputs["destination_city"].setCurrentIndex(1)
    page._form_inputs["resource"].setCurrentIndex(3)
    page._form_inputs["useFreighters"].setChecked(True)

    def approve(aid):
        page.set_preflight({"account_id": aid, "task": "fillCityWarehouse", "ready": True,
                            "reason": "none", "unresolved_request": False})
        page._city_review_plan = {"preview_id": aid[0] * 43}
        page._city_review_expires = time.monotonic() + 120
        page.confirm_box.setChecked(True)
        assert page.queue_review_button.isEnabled()
        page._queue_review()

    page._form_inputs["source_reserve"].setValue(12345)
    page._form_inputs["target_stock"].setText("3000000000")
    approve("alpha")
    assert page.selected_account_id() == "beta"
    assert page._form_config()["source_reserve"] == 12345
    assert page._form_config()["target_stock"] == 3000000000
    assert page._form_config()["destination_city"] == 202
    assert page._form_inputs["resource"].currentIndex() == 3
    assert not page.confirm_box.isChecked()
    page._form_inputs["destination_city"].setCurrentIndex(2)
    page._form_inputs["resource"].setCurrentIndex(1)
    page._form_inputs["useFreighters"].setChecked(False)
    page._form_inputs["source_reserve"].setValue(54321)
    page._form_inputs["target_stock"].setText("0")
    approve("beta")
    assert page.selected_account_id() == "gamma"
    assert page._form_config()["source_reserve"] == 12345
    assert page._form_config()["target_stock"] == 3000000000
    assert page._form_config()["destination_city"] == 303
    assert page._form_inputs["resource"].currentIndex() == 3
    assert page._form_inputs["useFreighters"].isChecked()
    assert not page.confirm_box.isChecked()
    assert set(page._review_queue) == {"alpha", "beta"}
    assert not page.review_queue_start.isEnabled()


    # Revisit beta's approved override without touching alpha's ticket or
    # retaining beta's old consent. The original baseline remains frozen.
    baseline = dict(page._shared_batch_policy)
    first = dict(page._review_queue["alpha"])
    page.review_queue_table.selectRow(1)
    assert page.review_queue_edit.isEnabled()
    page._revise_review()
    assert page.selected_account_id() == "beta"
    assert page._form_config()["destination_city"] == 203
    assert page._form_config()["source_reserve"] == 54321
    assert page._form_config()["target_stock"] == 0
    assert not page.confirm_box.isChecked()
    assert not page.review_queue_start.isEnabled()
    assert page._review_queue == {"alpha": first}
    assert page._shared_batch_policy == baseline

def test_shared_shipment_route_reviews_use_independent_account_ids_and_stable_amounts(page, monkeypatch):
    import json

    import httpx

    from daedalus.client import DaedalusClient
    from daedalus.engine_registry import inspect_engine
    from daedalus.reviewed_batch import dispatch_reviewed_batch

    page.shared_production_editor = True
    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta", "gamma")])
    cap = next(c for c in inspect_engine() if c.name == "sendResources")
    page.set_capabilities([cap.to_dict()], True)
    for aid, base in (("alpha", 100), ("beta", 200), ("gamma", 300)):
        page.set_cities(aid, [{"id": base + 1, "name": "Port"}, {"id": base + 2, "name": "Mine"},
                              {"id": base + 3, "name": "Warehouse"}])
    page.match_city_names.setChecked(True)
    page._form_inputs["useFreighters"].setChecked(True)
    editor = page._form_inputs["routes"]
    for origin, destination, amount in ((1, 2, 50), (2, 3, 100)):
        editor.add_button.click()
        row = editor.table.rowCount() - 1
        editor.table.cellWidget(row, 0).setCurrentIndex(origin)
        editor.table.cellWidget(row, 1).setCurrentIndex(destination)
        editor.resource_field(row, 0).setValue(amount)
    calls, launched = [], []
    page.shipment_preview_requested.connect(lambda *args: calls.append(args))
    page.reviewed_batch_requested.connect(launched.append)

    def approve(aid, base, amounts, destination=2, freighters=True):
        page.set_preflight({"account_id": aid, "task": "sendResources", "ready": True,
                            "reason": "none", "unresolved_request": False})
        assert not page.confirm_box.isChecked()
        page.construction_preview_button.click()
        account, draft, nonce = calls[-1]
        assert account == aid
        assert draft == {"routes": [
            {"from": base + 1, "to": base + destination, "resources": [amounts[0], 0, 0, 0, 0]},
            {"from": base + 2, "to": base + 3, "resources": [amounts[1], 0, 0, 0, 0]},
        ], "useFreighters": freighters}
        result = {"account_id": aid, "draft": draft, "ready": True, "preview_id": aid[0] * 43,
                  "expires_in": 120, "available_ships": 1, "total_ships": 2, "capacity": 1000,
                  "useFreighters": freighters,
                  "routes": [{**route, "origin_name": "Source", "destination_name": "Target",
                              "stock": [1000] * 5, "first_load_limit": sum(route["resources"]),
                              "minimum_loads": 1, "destination_space": [1000] * 5}
                             for route in draft["routes"]]}

        def preview_handler(request):
            assert request.method == "POST"
            assert request.url.path == f"/api/v1/accounts/{aid}/shipment-plan"
            assert json.loads(request.content) == draft
            return httpx.Response(200, json=result)

        with DaedalusClient("http://127.0.0.1:8765", "x" * 48,
                            transport=httpx.MockTransport(preview_handler)) as client:
            page.set_shipment_preview(client.shipment_preview(aid, draft), nonce)
        page.confirm_box.setChecked(True)
        assert page.queue_review_button.isEnabled()
        page.queue_review_button.click()
        assert not launched

    approve("alpha", 100, (50, 100))
    assert page.selected_account_id() == "beta"
    assert page._form_inputs["routes"].to_config()[0]["from"] == 201
    editor = page._form_inputs["routes"]
    editor.table.cellWidget(0, 1).setCurrentIndex(3)
    editor.resource_field(0, 0).setValue(75)
    page._form_inputs["useFreighters"].setChecked(False)
    approve("beta", 200, (75, 100), destination=3, freighters=False)
    assert page.selected_account_id() == "gamma"
    assert not page.review_queue_start.isEnabled()
    approve("gamma", 300, (50, 100))
    assert page.review_queue_start.isEnabled()
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page.review_queue_start.click()
    assert launched == [[{"account_id": aid, "task": "sendResources", "preview_id": aid[0] * 43}
                         for aid in ("alpha", "beta", "gamma")]]

    dispatched = []

    def dispatch_handler(request):
        assert request.method == "POST"
        body = json.loads(request.content)
        if request.url.path == "/api/v1/tasks/reviewed-batch-check":
            assert body == {"entries": launched[0]}
            return httpx.Response(200, json={"account_ids": ["alpha", "beta", "gamma"], "blocked": []})
        aid = ("alpha", "beta", "gamma")[len(dispatched)]
        assert request.url.path == f"/api/v1/accounts/{aid}/tasks/shipment-start"
        assert body == {"preview_id": aid[0] * 43, "request_id": body["request_id"], "confirmed": True}
        assert uuid.UUID(body["request_id"]).version == 4
        dispatched.append(body["request_id"])
        if aid == "gamma":
            raise httpx.ReadTimeout("Synthetic uncertain result", request=request)
        return httpx.Response(200, json={"account_id": aid, "task": "sendResources",
                                         "request_id": body["request_id"],
                                         "status": "started" if aid == "alpha" else "queued"})

    with DaedalusClient("http://127.0.0.1:8765", "x" * 48,
                        transport=httpx.MockTransport(dispatch_handler)) as client:
        page.set_batch_launch_result(dispatch_reviewed_batch(client, launched[0]))
    assert len(dispatched) == len(set(dispatched)) == 3
    assert [page.batch_receipt_table.item(i, 1).text() for i in range(3)] == [
        "Accepted", "Queued", "Unconfirmed"]
    assert "will not retry automatically" in page.multi_summary.text()
    assert len(launched) == 1


@pytest.mark.parametrize("other_cities", [
    [{"id": 201, "name": "Port"}, {"id": 202, "name": "Mine"}],
    [{"id": 201, "name": "Port"}, {"id": 202, "name": "Mine"},
     {"id": 203, "name": "Warehouse"}, {"id": 204, "name": "Warehouse"}],
    [{"id": 201, "name": "Port"}],
    [],
])
def test_shared_shipment_unresolved_route_retains_all_amounts_without_partial_selection(page, other_cities):
    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "sendResources")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", [{"id": 101, "name": "Port"}, {"id": 102, "name": "Mine"},
                              {"id": 103, "name": "Warehouse"}])
    editor = page._form_inputs["routes"]
    for origin, destination, amount in ((1, 2, 50), (2, 3, 100)):
        editor.add_button.click()
        row = editor.table.rowCount() - 1
        editor.table.cellWidget(row, 0).setCurrentIndex(origin)
        editor.table.cellWidget(row, 1).setCurrentIndex(destination)
        editor.resource_field(row, 0).setValue(amount)
    names = page._capture_city_names()
    assert names == {"routes": (("Port", "Mine", (50, 0, 0, 0, 0)),
                                 ("Mine", "Warehouse", (100, 0, 0, 0, 0)))}
    page.select_account("beta")
    page._pending_city_mapping = ("beta", "sendResources", names)
    page.set_cities("beta", other_cities)
    editor = page._form_inputs["routes"]
    assert editor.table.rowCount() == 2
    for row, amount in enumerate((50, 100)):
        assert editor.table.cellWidget(row, 0).currentIndex() == 0
        assert editor.table.cellWidget(row, 1).currentIndex() == 0
        assert editor.resource_field(row, 0).value() == amount
    with pytest.raises(ValueError, match="verified source city"):
        page._form_config()
    assert "No partial plan" in page.building_note.text()
    previews = []
    page.shipment_preview_requested.connect(lambda *args: previews.append(args))
    page.set_preflight({"account_id": "beta", "task": "sendResources", "ready": True,
                        "reason": "none", "unresolved_request": False})
    page._guided_workspace = True
    page.construction_preview_button.click()
    assert not previews
    assert "No automation started" in page.validation_note.text()
    assert not page.confirm_box.isChecked()
    if len(other_cities) >= 2:
        for row in range(2):
            editor.table.cellWidget(row, 0).setCurrentIndex(1)
            editor.table.cellWidget(row, 1).setCurrentIndex(2)
        assert [route["from"] for route in page._form_config()["routes"]] == [201, 201]


def test_explicit_disabled_account_is_not_silently_dropped_when_switching_commands(page):
    page.shared_production_editor = True
    rows = [{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
            for aid in ("alpha", "beta")]
    page.set_accounts(rows)
    page.set_capabilities([{"name": task, "kind": "background_task"} for task in
                           ("constructionList", "alertAttacks")], True)
    page.select_task("constructionList")
    page._command_scopes["constructionList"] = ["alpha", "beta"]
    page._bulk_account_ids = ["alpha", "beta"]
    page._bulk_explicit = True
    page.set_accounts([rows[0], {**rows[1], "enabled": False}])
    page.select_task("alertAttacks")
    page.select_task("constructionList")
    assert page._bulk_account_ids == ["alpha", "beta"]
    assert page._explicit_review_scope() == {"alpha", "beta"}
    assert "disabled" in page.bulk_note.text()
    assert not page.queue_review_button.isEnabled()
    assert not page.review_queue_start.isEnabled()


def test_command_scope_dialog_ignores_selection_after_context_change(page, monkeypatch):
    from daedalus.desktop.account_scope import AccountSelectionDialog

    page.shared_production_editor = True
    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    page.set_capabilities([{"name": task, "kind": "background_task"} for task in
                           ("constructionList", "alertAttacks")], True)
    page.select_task("constructionList")

    def accept_stale(dialog):
        dialog.checkboxes["alpha"].setChecked(False)
        page.select_task("alertAttacks")
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(AccountSelectionDialog, "exec", accept_stale)
    page._choose_bulk_accounts()
    assert page.selected_task_name() == "alertAttacks"
    assert page._bulk_account_ids == ["alpha", "beta"]
    assert "context changed" in page.bulk_note.text()


def test_guided_validation_is_inline_and_retains_entered_settings(app, monkeypatch):
    from daedalus.engine_registry import inspect_engine

    page = TasksPage(guided_workspace=True)
    try:
        page.set_accounts([{"id": "alpha", "world": "s1-en", "player": "Example", "enabled": True}])
        cap = next(c for c in inspect_engine() if c.name == "fillCityWarehouse")
        page.set_capabilities([cap.to_dict()], True)
        page.set_cities("alpha", [{"id": 101, "name": "Port"}])
        page.select_task("fillCityWarehouse")
        page._form_inputs["resource"].setCurrentIndex(2)
        page._form_inputs["useFreighters"].setChecked(True)
        monkeypatch.setattr(QMessageBox, "warning", lambda *_: pytest.fail("Unexpected modal"))
        calls = []
        page.reward_distribution_preview_requested.connect(lambda *args: calls.append(args))
        page._request_native_preview()
        assert not calls and not page.validation_note.isHidden()
        assert "Destination city" in page.validation_note.text()
        assert "destination_city" not in page.validation_note.text()
        assert page._form_inputs["resource"].currentIndex() == 2
        assert page._form_inputs["useFreighters"].isChecked()
        page._form_inputs["destination_city"].setCurrentIndex(1)
        assert page.validation_note.isHidden()
        page._request_native_preview()
        assert calls[0][2]["destination_city"] == 101
        assert not page.confirm_box.isChecked()
    finally:
        page.close()
        page.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()


def test_low_wine_alert_disables_inactive_transfer_and_preserves_draft(page):
    from daedalus.engine_registry import inspect_engine

    cap = next(c for c in inspect_engine() if c.name == "alertLowWine")
    page.set_capabilities([cap.to_dict()], True)
    page._form_inputs["hours"].setValue(6)
    toggle = page._form_inputs["auto_transfer"]
    amount = page._form_inputs["transfer_amount"]
    assert not amount.isEnabled()
    toggle.setChecked(True)
    assert amount.isEnabled()
    amount.setValue(500)
    assert page._form_config()["transfer_amount"] == 500
    toggle.setChecked(False)
    assert not amount.isEnabled()
    assert page._form_config()["transfer_amount"] == 0
    toggle.setChecked(True)
    assert amount.value() == 500
    assert page._form_config()["transfer_amount"] == 500
    assert not page.confirm_box.isChecked()


@pytest.mark.parametrize("other_cities,matched", [
    ([{"id": 201, "name": "Port"}, {"id": 202, "name": "Mine"}], True),
    ([{"id": 201, "name": "Port"}, {"id": 202, "name": "Other"}], False),
    ([{"id": 201, "name": "Port"}, {"id": 202, "name": "Mine"}, {"id": 203, "name": "Mine"}], False),
])
def test_shared_city_list_never_falls_back_to_all_or_partial(page, other_cities, matched):
    from PySide6.QtCore import Qt

    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "distributeResources")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", [{"id": 101, "name": "Port"}, {"id": 102, "name": "Mine"}])
    for i in range(2):
        page._form_inputs["cities_ids"].item(i).setCheckState(Qt.Checked)
    names = page._capture_city_names()
    assert names == {"cities_ids": ("Port", "Mine")}
    page.select_account("beta")
    page._pending_city_mapping = ("beta", "distributeResources", names)
    page.set_cities("beta", other_cities)
    page._form_inputs["resource"].setCurrentIndex(1)
    cities = page._form_inputs["cities_ids"]
    if matched:
        assert page._form_config()["cities_ids"] == ["201", "202"]
    else:
        assert all(cities.item(i).checkState() == Qt.Unchecked for i in range(cities.count()))
        with pytest.raises(ValueError, match="shared city names"):
            page._form_config()
        cities.item(0).setCheckState(Qt.Checked)
        cities.item(1).setCheckState(Qt.Checked)
        assert page._form_config()["cities_ids"] == ["201", "202"]
    assert not page.confirm_box.isChecked()


def test_guided_city_list_refresh_retains_exact_selection_or_blocks(app):
    from PySide6.QtCore import Qt

    from daedalus.engine_registry import inspect_engine

    page = TasksPage(guided_workspace=True)
    try:
        page.set_accounts([{"id": "alpha", "world": "s1-en", "player": "Example", "enabled": True}])
        cap = next(c for c in inspect_engine() if c.name == "distributeResources")
        page.set_capabilities([cap.to_dict()], True)
        rows = [{"id": cid, "name": name} for cid, name in ((101, "A"), (102, "B"), (103, "C"))]
        page.set_cities("alpha", rows)
        page._form_inputs["resource"].setCurrentIndex(1)
        cities = page._form_inputs["cities_ids"]
        cities.item(0).setCheckState(Qt.Checked)
        cities.item(1).setCheckState(Qt.Checked)
        page.set_cities("alpha", list(reversed(rows)))
        assert set(page._form_config()["cities_ids"]) == {"101", "102"}
        page.set_cities("alpha", rows[1:])
        with pytest.raises(ValueError, match="previous selection"):
            page._form_config()
        assert all(cities.item(i).checkState() == Qt.Unchecked for i in range(cities.count()))
        cities.item(0).setCheckState(Qt.Checked)
        cities.item(1).setCheckState(Qt.Checked)
        assert set(page._form_config()["cities_ids"]) == {"102", "103"}
        assert not page.confirm_box.isChecked()
    finally:
        page.close()
        page.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()


@pytest.mark.parametrize("strategy", ["consolidate", "distribute"])
def test_transport_policy_maps_only_owned_targets_in_active_strategy(page, strategy):
    from PySide6.QtCore import Qt

    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "resourceTransportManager")
    page.set_capabilities([cap.to_dict()], True)
    for aid, offset in (("alpha", 100), ("beta", 200)):
        page.set_cities(aid, [{"id": offset + 1, "name": "Port"}, {"id": offset + 2, "name": "Mine"}])
    fields = page._form_inputs
    fields["mode"].setCurrentIndex(0 if strategy == "consolidate" else 1)
    # Populate both modes; only the selected mode may contribute suggestions.
    fields["origin_cities"].item(0).setCheckState(Qt.Checked)
    fields["destination_city"].picker.setCurrentIndex(2)
    fields["origin_city"].setCurrentIndex(1)
    fields["destination_cities"].item(1).setCheckState(Qt.Checked)
    names = page._capture_city_names()
    expected = ({"origin_cities": ("Port",), "destination_city": "Mine"}
                if strategy == "consolidate" else {"origin_city": "Port", "destination_cities": ("Mine",)})
    assert names == expected
    common = page._shared_policy_values()
    page.select_account("beta")
    page._restore_shared_policy(common)
    page._pending_city_mapping = ("beta", "resourceTransportManager", names)
    page._apply_city_name_suggestions()
    fields = page._form_inputs
    if strategy == "consolidate":
        assert fields["destination_city"].to_config() == {"destination_city": 202}
        assert fields["origin_cities"].item(0).checkState() == Qt.Checked
    else:
        assert fields["origin_city"].currentIndex() == 1
        assert fields["destination_cities"].item(1).checkState() == Qt.Checked
    assert not page._unmatched_city_fields
    assert not page.confirm_box.isChecked()


def test_readiness_failure_inside_final_confirmation_revokes_consent(page, monkeypatch):
    page.set_capabilities([{"name": "alertAttacks", "kind": "background_task", "config_fields": [
        {"name": "minutes", "type": "integer", "default": 20}]}], True)
    page.set_preflight({"account_id": "alpha", "task": "alertAttacks", "ready": True})
    page.confirm_box.setChecked(True)
    launches = []
    page.launch_requested.connect(lambda *args: launches.append(args))

    def lost_readiness(*_):
        page.set_preflight_unavailable()
        return QMessageBox.Yes

    monkeypatch.setattr(QMessageBox, "question", lost_readiness)
    page._start()
    assert not launches
    assert not page.confirm_box.isChecked()
    assert not page.start_button.isEnabled()
    page.set_preflight({"account_id": "alpha", "task": "alertAttacks", "ready": True})
    assert page.start_button.isEnabled()
    assert not page.confirm_box.isChecked()


@pytest.mark.parametrize("missing", [False, True])
def test_construction_suggests_absolute_levels_on_owned_slots_or_no_partial_plan(page, missing):
    from PySide6.QtCore import Qt

    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "constructionList")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", [{"id": 101, "name": "Port"}])
    page._form_inputs["city_id"].setCurrentIndex(1)
    def building(pos, kind, level):
        return {"position": pos, "building": kind, "level": level, "name": kind,
                "busy": False, "can_upgrade": True}
    page.set_buildings("alpha", 101, [building(2, "townHall", 10), building(4, "academy", 5)])
    for i, level in enumerate((12, 7)):
        page.building_table.item(i, 0).setCheckState(Qt.Checked)
        page.building_table.cellWidget(i, 4).setValue(level)
    names = page._capture_city_names()
    page._shared_building_targets = page._capture_building_targets()
    assert page._shared_building_targets == (("townHall", 12), ("academy", 7))
    page.select_account("beta")
    page._pending_city_mapping = ("beta", "constructionList", names)
    page.set_cities("beta", [{"id": 202, "name": "Port"}])
    rows = [building(9, "townHall", 11)]
    if not missing:
        rows.append(building(7, "academy", 6))
    page.set_buildings("beta", 202, rows)
    if missing:
        assert all(page.building_table.item(i, 0).checkState() == Qt.Unchecked for i in range(len(rows)))
        assert "no partial plan" in page.building_note.text()
    else:
        assert page._selected_building_upgrades() == [{"position": 9, "target_level": 12}, {"position": 7, "target_level": 7}]
    assert not page.confirm_box.isChecked()
    assert not page.start_button.isEnabled()


def test_shared_daily_rewards_map_selected_owned_cities_and_static_options(page):
    from PySide6.QtCore import Qt

    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "loginDaily")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", [{"id": 101, "name": "Wine"}, {"id": 102, "name": "Wood"}])
    page._form_inputs["wine_city"].setCurrentIndex(1)
    page._form_inputs["wood_city"].setCurrentIndex(2)
    page._form_inputs["favour_tasks"].item(0).setCheckState(Qt.Checked)
    page._form_inputs["collect_ambrosia"].setChecked(True)
    common = page._shared_policy_values()
    names = page._capture_city_names()
    page.select_account("beta")
    page._restore_shared_policy(common)
    page._pending_city_mapping = ("beta", "loginDaily", names)
    page.set_cities("beta", [{"id": 202, "name": "Wood"}, {"id": 201, "name": "Wine"}])
    config = page._form_config()
    assert config["wine_city"] == 201 and config["wood_city"] == 202
    assert config["favour_tasks"] == ["resource"]
    assert config["collect_ambrosia"] is True
    assert "luxury_city" not in config
    assert not page.confirm_box.isChecked()


@pytest.mark.parametrize("match", ["unique", "missing", "duplicate"])
def test_shared_construction_supply_preserves_intent_and_resolves_independent_cities(page, match):
    from PySide6.QtCore import Qt

    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "constructionList")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", [{"id": 101, "name": "Port"},
                              {"id": 102, "name": "Mine"}, {"id": 103, "name": "Forest"}])
    page._form_inputs["city_id"].setCurrentIndex(1)
    page.construction_supply_mode.setCurrentIndex(2)
    page.construction_freighters.setChecked(True)
    page.construction_round_up.setChecked(True)
    for i in range(2):
        page.construction_suppliers.item(i).setCheckState(Qt.Checked)
    names = page._capture_city_names()
    assert names["_construction_supply"] == (2, True, True, ("Mine", "Forest"))
    page.select_account("beta")
    page._pending_city_mapping = ("beta", "constructionList", names)
    rows = [{"id": 201, "name": "Port"}, {"id": 202, "name": "Mine"},
            {"id": 203, "name": "Forest"}]
    if match == "missing":
        rows.pop()
    elif match == "duplicate":
        rows.append({"id": 204, "name": "Forest"})
    page.set_cities("beta", rows)
    assert page._selected_construction_city() == 201
    assert page.construction_supply_mode.currentIndex() == 2
    assert page.construction_freighters.isChecked()
    assert page.construction_round_up.isChecked()
    if match == "unique":
        assert page._construction_supply_draft() == {
            "source_ids": [202, 203], "useFreighters": True,
            "round_up": True, "supply_only": True,
        }
    else:
        assert all(page.construction_suppliers.item(i).checkState() == Qt.Unchecked
                   for i in range(page.construction_suppliers.count()))
        with pytest.raises(ValueError, match="verified construction supplier"):
            page._construction_supply_draft()
    assert not page.confirm_box.isChecked()


def test_native_queue_positions_are_lane_scoped_and_boundary_controls(page, monkeypatch):
    page.set_capabilities([{"name": "alertAttacks", "kind": "background_task"}], enabled=True)
    a, b, c = (str(uuid.uuid4()) for _ in range(3))
    entries = [{"request_id": a, "task": "modifyProduction", "lane": "production"},
               {"request_id": b, "task": "fillCityWarehouse", "lane": "transport"},
               {"request_id": c, "task": "sendResources", "lane": "transport"}]
    requests = [{**row, "status": "queued"} for row in reversed(entries)]
    page.set_tasks({"engine_tasks": [], "requests": requests, "queue_entries": entries})
    assert [page.request_table.item(i, 2).text() for i in range(3)] == [
        "Production · 1/1", "Transport · 1/2", "Transport · 2/2"]
    emitted = []
    page.queue_change_requested.connect(lambda *args: emitted.append(args))
    page.request_table.setCurrentCell(0, 0)
    assert not page.queue_up_button.isEnabled()
    assert not page.queue_down_button.isEnabled()
    page._change_queue("down")
    assert not emitted
    page.request_table.setCurrentCell(2, 0)
    assert page.queue_up_button.isEnabled()
    assert not page.queue_down_button.isEnabled()
    page._change_queue("up")
    assert emitted == [("alpha", c, "up")]
    page.set_tasks({"engine_tasks": [], "requests": requests})
    page.request_table.setCurrentCell(0, 0)
    assert page.request_table.item(0, 2).text() == "Queue position unavailable"
    assert not page.queue_up_button.isEnabled()
    assert not page.queue_down_button.isEnabled()
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page._change_queue("cancel")
    assert emitted[-1] == ("alpha", c, "cancel")

def test_construction_priority_preserves_upstream_order_and_revokes_preview(page):
    from PySide6.QtCore import Qt

    from daedalus.engine_registry import inspect_engine

    cap = next(c for c in inspect_engine() if c.name == "constructionList")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", [{"id": 101, "name": "Port"}])
    page._form_inputs["city_id"].setCurrentIndex(1)
    page.set_buildings("alpha", 101, [
        {"position": 2, "building": "townHall", "level": 10, "name": "Town Hall",
         "busy": False, "can_upgrade": True},
        {"position": 4, "building": "academy", "level": 5, "name": "Academy",
         "busy": False, "can_upgrade": True},
    ])
    for i, target in enumerate((11, 6)):
        page.building_table.cellWidget(i, 4).setValue(target)
        page.building_table.item(i, 0).setCheckState(Qt.Checked)
    page.building_table.selectRow(1)
    assert page.building_up.isEnabled()
    assert not page.building_down.isEnabled()
    page._construction_preview_ready = True
    page._construction_ticket = ("ticket", 99999999)
    page.confirm_box.setChecked(True)
    page.building_up.click()
    assert not page._construction_preview_ready
    assert page._construction_ticket is None
    assert not page.confirm_box.isChecked()
    assert page.building_table.item(1, 6).text() == "1"
    assert page.building_table.item(0, 6).text() == "2"
    assert not page.building_up.isEnabled()
    assert page.building_down.isEnabled()
    requests = []
    page.construction_preview_requested.connect(lambda *args: requests.append(args))
    page._request_construction_preview()
    assert requests == [("alpha", 101, [
        {"position": 4, "target_level": 6}, {"position": 2, "target_level": 11}])]
    assert page._capture_building_targets() == (("academy", 6), ("townHall", 11))
    page.building_table.item(1, 0).setCheckState(Qt.Unchecked)
    assert page.building_table.item(0, 6).text() == "1"
    page.set_buildings_unavailable("alpha", 101)
    assert not page.building_up.isEnabled()
    assert not page.building_down.isEnabled()

@pytest.mark.parametrize("matching_slots", [0, 1, 2])
def test_shared_new_building_uses_unique_fresh_ready_slot(page, matching_slots):
    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "constructBuilding")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", [{"id": 101, "name": "Town"}])
    page._form_inputs["city_id"].setCurrentIndex(1)
    requests = []
    page.build_options_requested.connect(lambda *args: requests.append(args))
    page._request_native_preview()
    def option(slot, kind=4, ready=True):
        return {"position": slot, "building_id": kind, "name": "Academy",
                "surface": "land", "costs": [20, 0, 0, 0, 0], "ready": ready}
    page.set_build_options({"account_id": "alpha", "city_id": 101, "options": [option(1)]},
                           requests[-1][2])
    page._form_inputs["position"].setCurrentIndex(1)
    names = page._capture_city_names()
    assert names == {"city_id": "Town", "_new_building": ("Academy", "land")}
    page.select_account("beta")
    page._pending_city_mapping = ("beta", "constructBuilding", names)
    page.set_cities("beta", [{"id": 202, "name": "Town"}])
    page._request_native_preview()
    assert requests[-1][:2] == ("beta", 202)
    options = [option(9 + i, 8) for i in range(matching_slots)]
    options += [option(1, ready=False)]
    nonce = requests[-1][2]
    page.set_build_options({"account_id": "alpha", "city_id": 101, "options": [option(1)]}, nonce)
    assert page._form_inputs["position"].currentIndex() == 0
    page.set_build_options({"account_id": "beta", "city_id": 202, "options": options}, nonce)
    if matching_slots == 1:
        assert page._form_config() == {"city_id": 202, "position": 9, "building_id": 8}
    else:
        assert page._form_inputs["position"].currentIndex() == 0
        assert "no unique ready slot" in page.building_note.text()
    assert not page.start_button.isEnabled()
    assert not page.confirm_box.isChecked()


def test_layout_swap_table_is_scoped_and_cleared_when_draft_changes(page):
    from daedalus.engine_registry import inspect_engine

    cap = next(c for c in inspect_engine() if c.name == "reorganizeCityBuildings")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", [{"id": 1, "name": "Town"}, {"id": 2, "name": "Template"}])
    page._form_inputs["city_id"].setCurrentIndex(1)
    page._form_inputs["template_city_id"].setCurrentIndex(2)
    calls = []
    page.layout_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    _, draft, nonce = calls[-1]
    result = {"account_id": "alpha", **draft, "city_name": "Town", "template_name": "Template",
              "moves": [{"from": 1, "to": 2, "building": "academy", "displaced": "warehouse"}],
              "ready": True, "preview_id": "a" * 43, "expires_in": 120}
    current = [{"position": i, "building": name, "level": 2, "busy": False, "type": "land"}
               for i, name in enumerate(("townHall", "academy", "warehouse"))]
    projected = [{**current[i], "position": pos} for pos, i in enumerate((0, 2, 1))]
    result["layout"] = {"current": current, "template": projected, "projected": projected}
    page.set_layout_preview({**result, "account_id": "beta"}, nonce)
    assert page.layout_moves.rowCount() == 0 and page.layout_slots.rowCount() == 0
    page.set_layout_preview(result, nonce)
    assert page.layout_slots.rowCount() == 3
    assert page.layout_slots.item(1, 1).text() == "academy · level 2"
    assert page.layout_slots.item(1, 3).text() == "warehouse · level 2"
    assert page.layout_slots.item(1, 4).text() == "Changed"
    assert page.layout_moves.rowCount() == 1
    assert [page.layout_moves.item(0, i).text() for i in range(5)] == [
        "1", "academy", "1", "2", "warehouse"]
    assert "academy 1 → 2 (swap warehouse)" in page._review_summary()
    page._form_inputs["template_city_id"].setCurrentIndex(1)
    assert page.layout_moves.rowCount() == 0
    assert page.layout_moves.isHidden()
    assert page.layout_slots.isHidden() and page.layout_slots.rowCount() == 0
    assert page._city_review_plan is None
    page.set_layout_preview(result, nonce)
    assert page.layout_moves.rowCount() == 0

def test_distribution_preview_displays_verified_balances_and_invalidates_review(page):
    from PySide6.QtCore import Qt

    from daedalus.daily_distribution_review import distribution_draft
    from daedalus.engine_registry import inspect_engine

    task = "distributeResources"
    capability = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([capability.to_dict()], enabled=True)
    page.set_cities("alpha", [{"id": 101, "name": "Athens"}, {"id": 102, "name": "Sparta"}])
    page.set_preflight({"account_id": "alpha", "task": task, "ready": True, "reason": "none"})
    page._form_inputs["resource"].setCurrentIndex(0)
    for i in range(2):
        page._form_inputs["cities_ids"].item(i).setCheckState(Qt.Checked)
    calls = []
    page.reward_distribution_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    account, _, draft, nonce = calls[-1]
    result = {"account_id": account, "task": task, "draft": distribution_draft(draft),
              "preview_id": "a" * 43, "expires_in": 120, "observation": {
                  "useFreighters": False, "capacity": 100, "available_ships": 1,
                  "total_ships": 1, "ready": True, "routes": [
                      {"from": 101, "to": 102, "origin_name": "Athens", "destination_name": "Sparta",
                       "stock": [400, 0, 0, 0, 0], "destination_space": [500, 0, 0, 0, 0],
                       "resources": [200, 0, 0, 0, 0], "first_load_limit": 100, "minimum_loads": 2}],
                  "city_balances": [{"city_id": 101, "name": "Athens", "stock": 400, "space": 100},
                                    {"city_id": 102, "name": "Sparta", "stock": 25, "space": 500}]}}
    page.set_reward_distribution_preview(result, nonce)
    assert "Athens: 400 − 200 + 0 → 200" in page.building_note.text()
    assert "Sparta: 25 − 0 + 200 → 225" in page.building_note.text()
    assert "excluding production" in page.building_note.text()
    assert page.start_button.isEnabled()
    page.confirm_box.setChecked(True)
    page._form_inputs["resource"].setCurrentIndex(1)
    assert not page.start_button.isEnabled()
    assert not page.confirm_box.isChecked()
    assert "Sparta: 25" not in page.building_note.text()
    page.set_reward_distribution_preview(result, nonce)
    assert not page.start_button.isEnabled()

@pytest.mark.parametrize("task", ["attackBarbarians", "autoBarbarians"])
@pytest.mark.parametrize("missing", [False, True])
def test_shared_npc_targets_resolve_independent_owned_cities_without_troop_plan(page, task, missing):
    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", [{"id": 101, "name": "Port"}, {"id": 102, "name": "Island"}])
    page.set_cities("beta", [{"id": 201, "name": "Port"}, {"id": 202, "name": "Other" if missing else "Island"}])
    page.select_account("alpha")
    page.match_city_names.setChecked(True)
    page._form_inputs["city_id"].setCurrentIndex(1)
    page._form_inputs["target_city_id"].setCurrentIndex(2)
    if task == "autoBarbarians":
        page._form_inputs["send_notifications"].setChecked(True)
    common, names = page._shared_policy_values(), page._capture_city_names()
    assert names == {"city_id": "Port", "target_city_id": "Island"}
    assert common == ({"send_notifications": ("check", True)} if task == "autoBarbarians" else {})
    page.select_account("beta")
    page._restore_shared_policy(common)
    page._pending_city_mapping = ("beta", task, names)
    page._apply_city_name_suggestions()
    assert page._form_inputs["city_id"].currentIndex() == 1
    assert page._form_inputs["target_city_id"].currentIndex() == (0 if missing else 2)
    if task == "attackBarbarians":
        assert not page._form_inputs["waves"].loaded
    elif missing:
        with pytest.raises(ValueError, match="Select an actual city"):
            page._form_config()
    else:
        assert page._form_config() == {"city_id": 201, "target_city_id": 202, "send_notifications": True}
    assert not page.confirm_box.isChecked()

def test_shared_donation_batch_independent_projects_shortfalls_and_receipts(page, monkeypatch):
    import json

    import httpx

    from daedalus.client import DaedalusClient
    from daedalus.engine_registry import inspect_engine
    from daedalus.reviewed_batch import dispatch_reviewed_batch

    page.shared_production_editor = True
    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta", "gamma")])
    cap = next(c for c in inspect_engine() if c.name == "donate")
    page.set_capabilities([cap.to_dict()], True)
    for aid, cid in (("alpha", 101), ("beta", 201), ("gamma", 301)):
        page.set_cities(aid, [{"id": cid, "name": "Port"}])
    page.match_city_names.setChecked(True)
    page._form_inputs["city_id"].setCurrentIndex(1)
    page._form_inputs["project"].setCurrentIndex(1)
    page._form_inputs["amount"].setValue(100)
    calls, launched = [], []
    page.donation_preview_requested.connect(lambda *args: calls.append(args))
    page.reviewed_batch_requested.connect(launched.append)

    def review(aid, cid, amount, project, *, stock=500, remaining=400, ready=True, upgrading=False):
        page.set_preflight({"account_id": aid, "task": "donate", "ready": True,
                            "reason": "none", "unresolved_request": False})
        page._request_native_preview()
        account, draft, nonce = calls[-1]
        assert account == aid and draft == {"city_id": cid, "project": project, "amount": amount}
        plan = {"account_id": aid, **draft, "city_name": "Port",
                "project_name": "Luxury" if project == "tradegood" else "Forest",
                "level": 3, "stock": stock, "remaining": remaining, "ready": ready, "upgrading": upgrading,
                **({"preview_id": aid[0]*43, "expires_in": 120} if ready else {})}
        def handler(request):
            assert request.url.path == f"/api/v1/accounts/{aid}/cities/{cid}/donation-plan"
            assert json.loads(request.content) == {"project": project, "amount": amount}
            return httpx.Response(200, json=plan)
        with DaedalusClient("http://127.0.0.1:8765", "x"*48, transport=httpx.MockTransport(handler)) as client:
            result = client.donation_preview(aid, cid, project, amount)
        page.set_donation_preview({**result, "account_id": "foreign"}, nonce)
        assert not page.queue_review_button.isEnabled()
        page.set_donation_preview(result, nonce)
        if not ready:
            assert not page.start_button.isEnabled()
            assert not page.queue_review_button.isEnabled()
            return
        assert f"Projected wood after donation: {stock-amount:,}" in page.building_note.text()
        page.confirm_box.setChecked(True)
        assert page.queue_review_button.isEnabled()
        page._queue_review()

    review("alpha", 101, 100, "tradegood")
    assert page.selected_account_id() == "beta"
    review("beta", 201, 100, "tradegood", stock=80, remaining=70, ready=False)
    assert "Wood stock shortfall: 20" in page.building_note.text()
    assert "remaining project need by 30" in page.building_note.text()
    assert not page.review_queue_start.isEnabled()
    page._form_inputs["amount"].setValue(50)
    page._form_inputs["project"].setCurrentIndex(0)
    review("beta", 201, 50, "resource")
    assert page.selected_account_id() == "gamma"
    review("gamma", 301, 100, "tradegood")
    assert page.review_queue_start.isEnabled()
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    page._start_reviewed_batch()
    assert len(launched) == 1 and [r["account_id"] for r in launched[0]] == ["alpha", "beta", "gamma"]
    sent = []
    def dispatch(request):
        body = json.loads(request.content)
        if request.url.path == "/api/v1/tasks/reviewed-batch-check":
            assert body == {"entries": launched[0]}
            return httpx.Response(200, json={"account_ids": ["alpha", "beta", "gamma"], "blocked": []})
        aid = ["alpha", "beta", "gamma"][len(sent)]
        assert request.url.path == f"/api/v1/accounts/{aid}/tasks/donation-start"
        assert body["preview_id"] == aid[0]*43 and body["confirmed"] is True
        sent.append(body["request_id"])
        return httpx.Response(200, json={"account_id": aid, "task": "donate",
                                         "request_id": body["request_id"], "status": "started"})
    with DaedalusClient("http://127.0.0.1:8765", "x"*48, transport=httpx.MockTransport(dispatch)) as client:
        page.set_batch_launch_result(dispatch_reviewed_batch(client, launched[0]))
    assert len(set(sent)) == 3
    assert all(page.batch_receipt_table.item(i, 1).text() == "Accepted" for i in range(3))


def test_shared_station_batch_maps_each_city_and_requires_fresh_capacity(page, monkeypatch):
    from daedalus.engine_registry import inspect_engine

    task = "stationArmy"
    page.shared_production_editor = True
    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta", "gamma")])
    cap = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([cap.to_dict()], True)
    for aid, cid in (("alpha", 100), ("beta", 200), ("gamma", 300)):
        page.set_cities(aid, [{"id": cid+1, "name": "Port"}, {"id": cid+2, "name": "Home"},
                              {"id": cid+3, "name": "Other" if aid != "beta" else "Alternate"}])
    page.match_city_names.setChecked(True)
    page._form_inputs["city_id"].setCurrentIndex(1)
    page._form_inputs["destination_city_id"].setCurrentIndex(2)
    page._form_inputs["all_origins"].setChecked(True)
    page._form_inputs["both"].setChecked(True)
    calls, launched = [], []
    page.station_preview_requested.connect(lambda *args: calls.append(args))
    page.reviewed_batch_requested.connect(launched.append)

    def review(aid, cid, both, all_origins, *, ready=True):
        page.set_preflight({"account_id": aid, "task": task, "ready": True, "reason": "none"})
        page._request_native_preview()
        account, draft, nonce = calls[-1]
        assert account == aid
        expected = {"city_id": cid+1, "destination_city_id": cid+2, "ground": True}
        if both:
            expected["both"] = True
        if all_origins:
            expected["all_origins"] = True
        assert draft == expected
        plan = {"account_id": aid, **draft, "city_name": "Port", "destination_name": "Home",
                "total": 5, "weight": 10, "capacity": 20 if ready else 1, "ready": ready,
                **({"preview_id": aid[0]*43, "expires_in": 120} if ready else {})}
        page.set_station_preview(plan, nonce)
        if not ready:
            assert not page.queue_review_button.isEnabled() and not page.start_button.isEnabled()
            return
        page.confirm_box.setChecked(True)
        assert page.queue_review_button.isEnabled()
        page._queue_review()

    review("alpha", 100, True, True)
    assert page.selected_account_id() == "beta"
    review("beta", 200, True, True, ready=False)
    page._form_inputs["both"].setChecked(False)
    page._form_inputs["all_origins"].setChecked(False)
    review("beta", 200, False, False)
    assert page.selected_account_id() == "gamma"
    review("gamma", 300, True, True)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    assert page.review_queue_start.isEnabled()
    page._start_reviewed_batch()
    assert launched == [[{"account_id": aid, "task": task, "preview_id": aid[0]*43}
                         for aid in ("alpha", "beta", "gamma")]]

def test_low_wine_observation_is_read_only_account_scoped_and_not_a_trigger_estimate(page):
    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "alertLowWine")
    page.set_capabilities([cap.to_dict()], True)
    page.select_account("alpha")
    calls = []
    page.taverns_requested.connect(calls.append)
    page._request_native_preview()
    assert calls == ["alpha"]
    rows = [{"city_id": 101, "city_name": "Port", "wine": 300, "has_tavern": True, "wine_per_hour": 10,
             "alert_inputs": {"wine_spendings": 10, "wine_press_level": 25, "wine_producer": True}},
            {"city_id": 102, "city_name": "Mine", "wine": 100, "has_tavern": False, "wine_per_hour": None},
            {"city_id": 103, "city_name": "Home", "wine": 100, "has_tavern": True, "wine_per_hour": 0}]
    page.set_taverns({"account_id": "beta", "taverns": rows})
    assert "Port:" not in page.building_note.text()
    page.set_taverns({"account_id": "alpha", "taverns": rows})
    assert "30h 00m" in page.building_note.text()
    assert "Alert-model stock duration: 40h 00m" in page.building_note.text()
    assert "donor candidate only" in page.building_note.text()
    assert "not the alert trigger estimate" in page.building_note.text()
    assert "no tavern" in page.building_note.text() and "no serving consumption" in page.building_note.text()
    assert "Donor availability is not verified" in page.building_note.text()
    assert not page.confirm_box.isChecked() and not page.start_button.isEnabled()
    page.set_taverns({"account_id": "alpha", "taverns": rows + [rows[0]]})
    assert "unavailable" in page.building_note.text() and "Port:" not in page.building_note.text()
    page.select_account("beta")
    page.set_taverns({"account_id": "alpha", "taverns": rows})
    assert "Port:" not in page.building_note.text()
    page.set_taverns_unavailable("beta")
    assert "unavailable" in page.building_note.text()


def test_suspended_task_status_displays_history_not_false_empty_success(page):
    page.set_capabilities([{"name": "alertAttacks", "kind": "background_task"}], enabled=True)
    page.set_preflight({"account_id": "alpha", "task": "alertAttacks",
                        "ready": True, "reason": "none"})
    assert page.start_button.isEnabled()
    page.set_tasks({"engine_tasks": [], "engine_tasks_status": "unavailable",
                    "requests": [{"request_id": str(uuid.uuid4()), "task": "alertAttacks",
                                  "status": "started", "task_id": "f" * 24}]})
    assert page.request_table.rowCount() == 1
    assert not page.start_button.isEnabled()
    assert not page.stop_button.isEnabled()
    assert "suspended" in page.prerequisite_label.text()
    assert "Historical receipts" in page.prerequisite_label.text()
