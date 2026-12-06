"""Offline, synthetic native automation editors; no game access or dispatch."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("qfluentwidgets")

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import QApplication

from daedalus.desktop.native_controls import (
    AcademyResearchEditor,
    DonationPoliciesEditor,
    MapAreaEditor,
    MarketOffersEditor,
    MiracleTempleEditor,
    OlympusShrineEditor,
    PiracyMissionsEditor,
    ResourceAmountsEditor,
    ResourceLimitsEditor,
    ShipmentRoutesEditor,
    TavernCitiesEditor,
    TrainableUnitsEditor,
    WorkshopUpgradesEditor,
)
from daedalus.desktop.task_page import TasksPage

CITIES = [
    {"id": 101, "name": "Athens", "coords": "12:13"},
    {"id": 102, "name": "Sparta", "coords": "12:15"},
    {"id": 103, "name": "Olympia", "coords": "12:13"},
]


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def page(app):
    widget = TasksPage()
    widget.set_accounts([{
        "id": "alpha", "world": "s301-en", "player": "TestPlayer",
        "enabled": True,
    }])
    yield widget
    widget.close()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def set_native(page, task, fields):
    page.set_capabilities([{"name": task, "kind": "background_task",
                            "config_fields": fields}], enabled=True)
    page.set_cities("alpha", CITIES)


def field(name, kind="json", *, required=False, default=None):
    result = {"name": name, "type": kind, "required": required}
    if default is not None:
        result["default"] = default
    return result


def test_shipments_are_a_verifiable_route_matrix_not_json(app):
    editor = ShipmentRoutesEditor()
    try:
        assert not editor.add_button.isEnabled()
        with pytest.raises(ValueError, match="Add at least one"):
            editor.to_config()
        editor.set_cities(CITIES)
        editor.add_route()
        from_city = editor.table.cellWidget(0, 0)
        to_city = editor.table.cellWidget(0, 1)
        amounts = editor.resource_field(0, 0)
        from_city.setCurrentIndex(1)
        to_city.setCurrentIndex(2)
        with pytest.raises(ValueError, match="nonzero"):
            editor.to_config()
        amounts.setValue(6000)
        assert editor.to_config() == [{
            "from": 101, "to": 102, "resources": [6000, 0, 0, 0, 0]
        }]
        to_city.setCurrentIndex(1)
        with pytest.raises(ValueError, match="same city"):
            editor.to_config()
        editor.set_cities([{"id": 303, "name": "Different world"}])
        assert editor.table.rowCount() == 0
        assert not editor.add_button.isEnabled()
    finally:
        editor.close()
        editor.deleteLater()


def test_retention_and_transport_amount_controls(app):
    limits = ResourceLimitsEditor()
    amounts = ResourceAmountsEditor()
    try:
        with pytest.raises(ValueError, match="at least one resource"):
            limits.to_config()
        limits.values[0].setValue(0)
        limits.values[1].setValue(5000)
        assert limits.to_config() == [0, 5000, -1, -1, -1]
        with pytest.raises(ValueError, match="Select at least one resource"):
            amounts.to_config(ignore_allowed=True)
        amounts.values[0].setValue(0)
        assert amounts.to_config(ignore_allowed=True) == [0, None, None, None, None]
        with pytest.raises(ValueError, match="positive"):
            amounts.to_config(ignore_allowed=False)
        amounts.values[2].setValue(800)
        assert amounts.to_config(ignore_allowed=False) == [0, 0, 800, 0, 0]
    finally:
        for widget in (limits, amounts):
            widget.close()
            widget.deleteLater()


def test_donation_policies_use_actual_account_city_rows(app):
    widget = DonationPoliciesEditor()
    try:
        widget.set_cities(CITIES)
        assert widget.table.rowCount() == 3
        with pytest.raises(ValueError, match="Choose at least one"):
            widget.to_config(1)
        kind = widget.table.cellWidget(0, 1)
        amount = widget.table.cellWidget(0, 2)
        kind.setCurrentIndex(1)
        assert amount.isEnabled()
        amount.setValue(75)
        assert widget.to_config(1) == {
            "101": {"donation_type": "resource", "percentage": 75}
        }
        widget.update_method(3)
        amount.setValue(10000)
        assert widget.to_config(3)["101"]["percentage"] == 10000
        widget.set_cities([])
        assert widget.table.rowCount() == 0
        with pytest.raises(ValueError, match="Choose at least one"):
            widget.to_config(3)
    finally:
        widget.close()
        widget.deleteLater()


def test_map_area_has_bounded_optional_native_controls(app):
    widget = MapAreaEditor()
    try:
        assert widget.to_config() is None
        widget.enabled.setChecked(True)
        widget.x.setValue(50)
        widget.y.setValue(70)
        widget.radius.setValue(20)
        assert widget.to_config() == ([50, 70], 20)
        widget.x.setValue(999)
        assert widget.x.value() == 100
    finally:
        widget.close()
        widget.deleteLater()


def test_send_resources_native_editor_serializes_only_verified_city_ids(page):
    set_native(page, "sendResources", [
        field("routes", required=True), field("useFreighters", "boolean", default=False),
    ])
    routes = page._form_inputs["routes"]
    assert isinstance(routes, ShipmentRoutesEditor)
    routes.add_route()
    routes.table.cellWidget(0, 0).setCurrentIndex(1)
    routes.table.cellWidget(0, 1).setCurrentIndex(2)
    routes.resource_field(0, 0).setValue(300)
    config = page._form_config()
    assert config["routes"] == [{
        "from": 101, "to": 102, "resources": [300, 0, 0, 0, 0]
    }]
    assert config["useFreighters"] is False
    page.set_cities_unavailable("alpha")
    with pytest.raises(ValueError, match="Add at least one"):
        page._form_config()


def test_consolidation_has_source_city_checkboxes_destination_and_resource_matrix(page):
    set_native(page, "consolidateResources", [
        field("limits", required=True),
        field("sourceCityIds", required=True),
        field("destinationCityId", required=True),
        field("intervalInHours", "integer", default=1),
        field("shipType", "integer", default=1),
    ])
    assert isinstance(page._form_inputs["limits"], ResourceLimitsEditor)
    page._form_inputs["limits"].values[0].setValue(200)
    page._form_inputs["intervalInHours"].setValue(1)
    page._form_inputs["sourceCityIds"].item(0).setCheckState(Qt.Checked)
    page._form_inputs["destinationCityId"].setCurrentIndex(2)
    config = page._form_config()
    assert config["limits"] == [200, -1, -1, -1, -1]
    assert config["sourceCityIds"] == ["101"]
    assert config["destinationCityId"] == 102
    assert config["shipType"] == 1
    page._form_inputs["destinationCityId"].setCurrentIndex(1)
    with pytest.raises(ValueError, match="Destination cannot"):
        page._form_config()


def test_shrine_gods_are_native_source_verified_multichoices(page):
    set_native(page, "activateShrine", [
        field("godids", required=True), field("mode", required=True),
        field("times", "integer", default=1), field("selected_gods"),
        field("wait_time", "integer", default=43200),
    ])
    editor = page._form_inputs["godids"]
    assert isinstance(editor, OlympusShrineEditor)
    with pytest.raises(ValueError, match="actual owned Shrine"):
        page._form_config()
    page.set_shrine({
        "account_id": "alpha",
        "shrine": {"city_id": 101, "city_name": "Athens", "position": 4, "favor": 310},
    })
    editor.table.item(0, 0).setCheckState(Qt.Checked)
    editor.table.item(5, 0).setCheckState(Qt.Checked)
    assert page._form_config()["godids"] == [1, 6]
    assert "selected_gods" not in page._form_config()
    editor.mode.setCurrentIndex(1)
    assert page._form_config()["times"] == 0


def test_island_search_uses_real_own_island_coordinates_and_not_raw_json(page):
    set_native(page, "searchForIslandSpaces", [
        field("time", "integer", required=True),
        field("islandList"), field("fights", "text", default="n"),
    ])
    islands = page._form_inputs["islandList"]
    assert islands.count() == 2  # shared island deduplicated
    assert islands.item(0).text().startswith("12:13")
    islands.item(0).setCheckState(Qt.Checked)
    page._form_inputs["time"].setValue(15)
    config = page._form_config()
    assert config["islandList"] == ["12:13"]
    assert config["time"] == 15


def test_auto_pirate_mode_switch_only_submits_verified_missions(page):
    set_native(page, "autoPirate", [
        field("pirateCount", required=True),
        field("pirateSchedule", "boolean", default=False),
        field("pirateMissionChoice"), field("pirateMissionDayChoice"),
        field("pirateMissionNightChoice"),
        field("dayStart", "integer", default=10),
        field("dayEnd", "integer", default=18),
        field("nightStart", "integer", default=19),
        field("nightEnd", "integer", default=9),
        field("autoConvert", "text", default="n"),
        field("convertPerMission", "integer", default=0),
        field("maxRandomWaitingTime", "integer", default=0),
        field("piracyCities"),
    ])
    editor = page._form_inputs["pirateCount"]
    assert isinstance(editor, PiracyMissionsEditor)
    with pytest.raises(ValueError, match="real owned pirate fortress"):
        page._form_config()
    result = {
        "account_id": "alpha",
        "fortresses": [{
            "city_id": 101, "city_name": "Athens", "fortress_level": 3,
            "missions": [{"number": 1, "duration_seconds": 180},
                         {"number": 2, "duration_seconds": 360}],
        }],
    }
    page.set_pirate_fortresses({**result, "account_id": "beta"})
    with pytest.raises(ValueError, match="real owned pirate fortress"):
        page._form_config()
    page.set_pirate_fortresses(result)
    editor.city.setCurrentIndex(1)
    editor.count.setValue(3)
    editor.main_mission.setCurrentIndex(2)
    config = page._form_config()
    assert config["pirateCount"] == 3
    assert config["pirateMissionChoice"] == 2
    assert config["pirateMissionDayChoice"] is None
    editor.schedule.setChecked(True)
    editor.day_mission.setCurrentIndex(1)
    editor.night_mission.setCurrentIndex(2)
    scheduled = page._form_config()
    assert scheduled["pirateMissionChoice"] is None
    assert scheduled["pirateMissionDayChoice"] == 1
    assert scheduled["pirateMissionNightChoice"] == 2
    assert scheduled["piracyCities"] == [{"id": 101}]
    page.set_pirate_fortresses_unavailable("alpha")
    with pytest.raises(ValueError, match="real owned pirate fortress"):
        page._form_config()


def test_donation_policy_and_map_editor_use_no_json_fields(page):
    set_native(page, "donationBot", [
        field("cities_dict", required=True),
        field("waiting_time", "integer", default=1440),
        field("donate_method", "integer", default=1),
        field("cities_ids"),
    ])
    donation = page._form_inputs["cities_dict"]
    assert isinstance(donation, DonationPoliciesEditor)
    donation.table.cellWidget(0, 1).setCurrentIndex(1)
    assert page._form_config()["cities_dict"]["101"]["donation_type"] == "resource"
    page.set_capabilities([{"name": "dumpWorld", "kind": "background_task",
                            "config_fields": [
                                field("waiting_time", "number", default=1.5),
                                field("coords"), field("radius"),
                                field("shallow", "boolean", default=False),
                                field("non_empty_islands", "boolean", default=False),
                                field("show_progress", "boolean", default=False),
                            ]}], enabled=True)
    area = page._form_inputs["coords"]
    assert isinstance(area, MapAreaEditor)
    area.enabled.setChecked(True)
    area.x.setValue(9)
    area.y.setValue(17)
    assert page._form_config()["coords"] == [9, 17]
    page._form_inputs["shallow"].setChecked(True)
    with pytest.raises(ValueError, match="cannot be limited"):
        page._form_config()


def test_workshop_editor_loads_real_unit_levels_and_refuses_cross_city_data(app):
    widget = WorkshopUpgradesEditor()
    try:
        seen = []
        widget.city_requested.connect(seen.append)
        widget.set_cities(CITIES)
        assert widget.table.rowCount() == 0
        widget.city_picker.setCurrentIndex(1)
        assert seen == [101]
        with pytest.raises(ValueError, match="load its verified unit levels"):
            widget.to_config()
        units = [
            {"unit_id": "12", "name": "Swordsman", "upgrade_type": "offensive",
             "description": "Attack", "current_level": 3, "max_level": 15},
            {"unit_id": "12", "name": "Swordsman", "upgrade_type": "defensive",
             "description": "Defense", "current_level": 6, "max_level": 15},
        ]
        widget.set_workshop_data(102, units, 15)
        assert widget.table.rowCount() == 0
        widget.set_workshop_data(101, units, 15)
        assert widget.table.rowCount() == 2
        with pytest.raises(ValueError, match="Select 1 to 50"):
            widget.to_config()
        target = widget.table.cellWidget(0, 4)
        target.setValue(7)
        widget.table.item(0, 0).setCheckState(Qt.Checked)
        assert widget.to_config() == [{
            "city_id": 101, "upgrades": [{
                "unitId": "12", "upgradeType": "offensive", "target": 7
            }],
        }]
        widget.city_picker.setCurrentIndex(2)
        assert seen == [101, 102]
        with pytest.raises(ValueError, match="load its verified"):
            widget.to_config()
        widget.set_unavailable(101)  # late error for a different city
        assert "Reading" in widget.description.text()
        widget.set_unavailable(102)
        assert "No verified" in widget.description.text()
    finally:
        widget.close()
        widget.deleteLater()


def test_upgrade_units_is_prepared_from_actual_unit_choices_not_untrusted_json(page):
    requests = []
    page.workshop_requested.connect(
        lambda account_id, city_id: requests.append((account_id, city_id))
    )
    set_native(page, "UpgradeUnits", [field("jobs", required=True)])
    widget = page._form_inputs["jobs"]
    assert isinstance(widget, WorkshopUpgradesEditor)
    widget.city_picker.setCurrentIndex(1)
    assert requests == [("alpha", 101)]
    page.set_workshop_upgrades({
        "account_id": "beta", "city_id": 101, "workshop_level": 12,
        "upgrades": [],
    })
    assert widget.table.rowCount() == 0
    page.set_workshop_upgrades({
        "account_id": "alpha", "city_id": 101, "workshop_level": 12,
        "upgrades": [{
            "unit_id": "99", "name": "Ram", "upgrade_type": "offensive",
            "description": "Attack", "current_level": 5, "max_level": 12,
        }],
    })
    assert widget.table.rowCount() == 1
    widget.table.cellWidget(0, 4).setValue(6)
    widget.table.item(0, 0).setCheckState(Qt.Checked)
    assert page._form_config()["jobs"] == [{
        "city_id": 101, "upgrades": [{
            "unitId": "99", "upgradeType": "offensive", "target": 6,
        }],
    }]
    page.set_cities_unavailable("alpha")
    with pytest.raises(ValueError, match="load its verified"):
        page._form_config()


TRAINABLE = {
    "account_id": "alpha", "city_id": 101, "train_troops": True,
    "city": {"id": "101", "cityName": "Athens", "pos": "3"},
    "available": [3000, 100, 0, 0, 1000], "free_citizens": 20,
    "units": [
        {"unit_type_id": 301, "local_name": "Swordsman",
         "costs": {"wood": 100, "sulfur": 50, "citizens": 1, "upkeep": 3}},
        {"unit_type_id": 302, "local_name": "Hoplite",
         "costs": {"wood": 200, "sulfur": 70, "citizens": 1}},
    ],
}


def test_unit_recruitment_table_validates_real_city_budget_and_modes(app):
    editor = TrainableUnitsEditor()
    try:
        requested = []
        editor.city_requested.connect(lambda *args: requested.append(args))
        editor.set_cities(CITIES)
        editor.city_picker.setCurrentIndex(1)
        assert requested == [(101, True)]
        with pytest.raises(ValueError, match="load its actual recruitable"):
            editor.to_config()
        editor.set_trainables({**TRAINABLE, "city_id": 102})
        assert editor.table.rowCount() == 0
        editor.set_trainables(TRAINABLE)
        assert editor.table.rowCount() == 2
        first = editor.table.cellWidget(0, 2)
        first.setValue(4)
        plan = editor.to_config()
        assert plan["city"]["id"] == "101"
        assert plan["tranings"] == [[{"unit_type_id": 301, "cantidad": 4}]]
        assert plan["trainTroops"] is True
        assert plan["replicate"] == "n"
        first.setValue(100)
        with pytest.raises(ValueError, match="Not enough wood"):
            editor.to_config()
        editor.mode.setCurrentIndex(1)
        assert requested[-1] == (101, False)
        with pytest.raises(ValueError, match="load its actual recruitable"):
            editor.to_config()
        editor.set_unavailable(101, False)
        assert editor.table.rowCount() == 0
        editor.set_cities([])
        with pytest.raises(ValueError):
            editor.to_config()
    finally:
        editor.close()
        editor.deleteLater()


def test_native_army_task_ignores_outside_account_training_results(page):
    requested = []
    page.trainable_units_requested.connect(
        lambda account_id, city, troops: requested.append((account_id, city, troops))
    )
    set_native(page, "trainArmy", [
        field("city", required=True), field("tranings", required=True),
        field("trainTroops", required=True), field("replicate", required=True),
        field("countRepeat", required=True), field("cityTrainings", required=True),
        field("units", required=True),
    ])
    editor = page._form_inputs["city"]
    assert isinstance(editor, TrainableUnitsEditor)
    editor.city_picker.setCurrentIndex(1)
    assert requested == [("alpha", 101, True)]
    page.set_trainable_units({**TRAINABLE, "account_id": "beta"})
    with pytest.raises(ValueError, match="load its actual recruitable"):
        page._form_config()
    page.set_trainable_units(TRAINABLE)
    editor.table.cellWidget(0, 2).setValue(5)
    config = page._form_config()
    assert config["tranings"][0][0] == {"unit_type_id": 301, "cantidad": 5}
    assert config["city"]["id"] == "101"
    page.set_cities_unavailable("alpha")
    with pytest.raises(ValueError, match="load its actual recruitable"):
        page._form_config()


MARKET_QUOTE = {
    "ciudadDestino": "Marketville", "jugadorAComprar": "Seller",
    "amountAvailable": 300, "tipo": "wood", "precio": 7,
    "destinationCityId": "987", "cityId": "101", "position": "4",
    "type": "444", "resource": "resource",
}
MARKET_BASE = {
    "account_id": "alpha", "city_id": 101, "resource_type": 0,
    "city": {"id": "101", "pos": 4, "rango": 4, "name": "Athens",
             "cityName": "Athens", "availableResources": [1000, 0, 0, 0, 0]},
}


def test_buy_market_uses_checked_real_quotes_with_live_limits(app):
    editor = MarketOffersEditor(buying=True)
    try:
        requested = []
        editor.market_requested.connect(lambda *items: requested.append(items))
        editor.set_cities(CITIES)
        editor.city_picker.setCurrentIndex(1)
        assert requested == [(101, 0, "buy")]
        with pytest.raises(ValueError, match="load real market offers"):
            editor.to_config()
        editor.set_quotes({**MARKET_BASE, "account_id": "beta",
                           "side": "buy", "offers": [MARKET_QUOTE]})
        # Scope-matched replies are already validated by TasksPage, not this widget.
        editor.set_quotes({**MARKET_BASE, "side": "buy", "offers": [MARKET_QUOTE]})
        assert editor.table.rowCount() == 1
        with pytest.raises(ValueError, match="Select 1 to 50"):
            editor.to_config()
        editor.table.item(0, 0).setCheckState(Qt.Checked)
        editor.amount.setValue(200)
        plan = editor.to_config()
        assert plan["amount_to_buy"] == 200
        assert plan["offers"] == [MARKET_QUOTE]
        editor.amount.setValue(301)
        with pytest.raises(ValueError, match="exceeds selected"):
            editor.to_config()
        editor.resource.setCurrentIndex(1)
        assert requested[-1] == (101, 1, "buy")
        with pytest.raises(ValueError, match="load real"):
            editor.to_config()
        editor.set_cities([])
        with pytest.raises(ValueError, match="load real"):
            editor.to_config()
    finally:
        editor.close()
        editor.deleteLater()


def test_sell_market_editor_lists_only_current_quote_or_valid_price(app):
    editor = MarketOffersEditor(buying=False)
    try:
        editor.set_cities(CITIES)
        editor.city_picker.setCurrentIndex(1)
        buyer = ["Marketville", "Buyer", 300, 12, 4, 987]
        editor.set_quotes({**MARKET_BASE, "side": "sell_to_offers",
                           "offers": [buyer], "price_min": None, "price_max": None})
        editor.table.item(0, 0).setCheckState(Qt.Checked)
        editor.amount.setValue(250)
        assert editor.to_config()["offers"] == [buyer]
        editor.amount.setValue(301)
        with pytest.raises(ValueError, match="exceeds actual"):
            editor.to_config()
        editor.mode.setCurrentIndex(1)
        with pytest.raises(ValueError, match="load real"):
            editor.to_config()
        editor.set_quotes({
            **MARKET_BASE, "side": "create_offer", "offers": [],
            "price_min": 5, "price_max": 25,
            "sell_market_capacity": 2000, "currently_on_sale": 100,
        })
        assert not editor.table.isVisible() or editor.table.isHidden()
        assert editor.price.minimum() == 5
        assert editor.price.maximum() == 25
        editor.price.setValue(17)
        editor.amount.setValue(300)
        result = editor.to_config()
        assert result["mode"] == "create_offer"
        assert result["price"] == 17
        assert result["sell_market_capacity"] == 2000
        editor.set_unavailable(101, 0, "create_offer")
        with pytest.raises(ValueError, match="load real"):
            editor.to_config()
    finally:
        editor.close()
        editor.deleteLater()


@pytest.mark.parametrize("name,field_name,side,expected", [
    ("buyResources", "city", "buy", "amount_to_buy"),
    ("sellResources", "mode", "sell_to_offers", "amount_to_sell"),
])
def test_task_market_config_uses_real_quotes_and_account_guard(
    page, name, field_name, side, expected,
):
    requests = []
    page.market_quotes_requested.connect(lambda *args: requests.append(args))
    fields = ([field("city", required=True), field("offers", required=True),
               field("amount_to_buy", required=True)]
              if name == "buyResources" else [
                  field("mode", required=True), field("amount_to_sell", required=True),
                  field("offers"), field("resource_type"), field("city_to_buy_from"),
                  field("price"), field("sell_market_capacity"), field("city"),
              ])
    set_native(page, name, fields)
    editor = page._form_inputs[field_name]
    assert isinstance(editor, MarketOffersEditor)
    editor.city_picker.setCurrentIndex(1)
    assert requests == [("alpha", 101, 0, side)]
    page.set_market_quotes({
        **MARKET_BASE, "side": side, "offers": [MARKET_QUOTE] if name == "buyResources"
        else [["Marketville", "Buyer", 300, 12, 4, 987]],
        "account_id": "beta",
    })
    with pytest.raises(ValueError, match="load real market"):
        page._form_config()
    page.set_market_quotes({
        **MARKET_BASE, "side": side, "offers": [MARKET_QUOTE] if name == "buyResources"
        else [["Marketville", "Buyer", 300, 12, 4, 987]],
    })
    editor.table.item(0, 0).setCheckState(Qt.Checked)
    editor.amount.setValue(200)
    result = page._form_config()
    assert result[expected] == 200
    assert name == "buyResources" or result["mode"] == "sell_to_offers"
    page.set_cities_unavailable("alpha")
    with pytest.raises(ValueError, match="load real market"):
        page._form_config()


ACADEMIES = [
    {"city_id": 101, "city_name": "Athens", "position": 5,
     "crystal": 600000, "cooldown": False, "can_experiment_now": True},
    {"city_id": 102, "city_name": "Sparta", "position": 7,
     "crystal": 100000, "cooldown": True, "can_experiment_now": False},
]


def test_native_academy_table_has_verified_crystal_and_cooldown(app):
    editor = AcademyResearchEditor()
    try:
        with pytest.raises(ValueError, match="Load actual academies"):
            editor.to_config()
        editor.set_academies(ACADEMIES)
        assert editor.table.rowCount() == 2
        assert editor.table.item(0, 2).text() == "600,000"
        assert editor.table.item(1, 3).text() == "Cooling down"
        editor.table.item(0, 0).setCheckState(Qt.Checked)
        assert editor.to_config() == {"cities_ids": ["101"], "qty": None}
        editor.count.setValue(3)
        assert editor.to_config()["qty"] == 3
        editor.table.item(1, 0).setCheckState(Qt.Checked)
        with pytest.raises(ValueError, match="exactly one"):
            editor.to_config()
        editor.table.item(0, 0).setCheckState(Qt.Unchecked)
        with pytest.raises(ValueError, match="300,000 crystal"):
            editor.to_config()
        editor.count.setValue(0)
        assert editor.to_config() == {"cities_ids": ["102"], "qty": None}
        editor.set_unavailable()
        assert editor.table.rowCount() == 0
        with pytest.raises(ValueError, match="Load actual academies"):
            editor.to_config()
    finally:
        editor.close()
        editor.deleteLater()


def test_research_task_uses_real_academy_rows_not_city_json(page):
    requested = []
    page.academies_requested.connect(requested.append)
    set_native(page, "research", [
        field("cities_ids"), field("qty"), field("mode"),
        field("experiments"), field("automatic"),
        field("cities"), field("info"),
    ])
    # Open task form and fetch current game inventory for the selected account.
    editor = page._form_inputs["cities_ids"]
    assert isinstance(editor, AcademyResearchEditor)
    page.set_academies({"account_id": "other", "academies": ACADEMIES})
    with pytest.raises(ValueError, match="Load actual academies"):
        page._form_config()
    page.set_academies({"account_id": "alpha", "academies": ACADEMIES})
    editor.table.item(0, 0).setCheckState(Qt.Checked)
    config = page._form_config()
    assert config["cities_ids"] == ["101"]
    assert config["qty"] is None
    editor.count.setValue(2)
    assert page._form_config()["qty"] == 2
    page.set_academies_unavailable("alpha")
    with pytest.raises(ValueError, match="Load actual academies"):
        page._form_config()


TAVERNS = [
    {"city_id": 101, "city_name": "Athens", "wine": 20000,
     "has_tavern": True, "serving_level": 5, "wine_per_hour": 24,
     "satisfaction": 40, "population": 300, "capacity": 500},
    {"city_id": 102, "city_name": "Sparta", "wine": 4000,
     "has_tavern": False, "serving_level": None, "wine_per_hour": None,
     "satisfaction": None, "population": 200, "capacity": 600},
    {"city_id": 103, "city_name": "Olympia", "wine": 1000,
     "has_tavern": True, "serving_level": 3, "wine_per_hour": 50,
     "satisfaction": -10, "population": 500, "capacity": 600},
]


def test_tavern_editor_displays_actual_wine_and_manages_all_or_selected(app):
    editor = TavernCitiesEditor()
    try:
        with pytest.raises(ValueError, match="Load real tavern"):
            editor.to_config()
        editor.set_taverns(TAVERNS)
        assert editor.table.rowCount() == 3
        assert editor.table.item(0, 2).text() == "20,000"
        assert editor.table.item(0, 3).text() == "Level 5 · 24/h"
        assert editor.table.item(1, 3).text() == "Unavailable"
        assert editor.table.isEnabled()
        assert not editor.table.item(0, 0).flags() & Qt.ItemIsUserCheckable
        assert "every 2 hour" in editor.schedule_note.text()
        assert editor.table.item(2, 5).text() == "-10"
        config = editor.to_config()
        assert config == {
            "cities_ids": None, "run_hours": 2, "notification_mode": 2,
        }
        editor.all_cities.setChecked(False)
        editor.table.item(0, 0).setCheckState(Qt.Checked)
        editor.interval.setValue(0)
        assert "no recurring schedule" in editor.schedule_note.text()
        assert editor.table.item(0, 0).flags() & Qt.ItemIsUserCheckable
        assert not editor.table.item(1, 0).flags() & Qt.ItemIsUserCheckable
        editor.notifications.setCurrentIndex(2)
        assert editor.to_config() == {
            "cities_ids": ["101"], "run_hours": 0, "notification_mode": 3,
        }
        editor.table.item(0, 0).setCheckState(Qt.Unchecked)
        with pytest.raises(ValueError, match="at least one"):
            editor.to_config()
        editor.set_taverns([TAVERNS[1]])
        editor.all_cities.setChecked(True)
        with pytest.raises(ValueError, match="No actual taverns"):
            editor.to_config()
        editor.set_unavailable()
        with pytest.raises(ValueError, match="Load real tavern"):
            editor.to_config()
    finally:
        editor.close()
        editor.deleteLater()


def test_tavern_task_uses_real_city_status_not_optional_json(page):
    requests = []
    page.taverns_requested.connect(requests.append)
    set_native(page, "tavernManager", [
        field("run_hours", required=True), field("cities_ids"),
        field("cities"), field("notification_mode", default=2),
        field("check_now", default=True),
    ])
    editor = page._form_inputs["cities_ids"]
    assert isinstance(editor, TavernCitiesEditor)
    page.set_taverns({"account_id": "beta", "taverns": TAVERNS})
    with pytest.raises(ValueError, match="Load real tavern"):
        page._form_config()
    page.set_taverns({"account_id": "alpha", "taverns": TAVERNS})
    assert page._form_config() == {
        "cities_ids": None, "run_hours": 2, "notification_mode": 2,
    }
    editor.all_cities.setChecked(False)
    editor.table.item(2, 0).setCheckState(Qt.Checked)
    assert page._form_config()["cities_ids"] == ["103"]
    page.set_taverns_unavailable("alpha")
    with pytest.raises(ValueError, match="Load real tavern"):
        page._form_config()


MIRACLES = [
    {"city_id": 101, "temple_city": "Athens",
     "island_id": "123", "wonder": "5",
     "wonder_name": "Temple of Hermes", "level": 5,
     "available": True, "available_in_seconds": 0},
    {"city_id": 102, "temple_city": "Sparta",
     "island_id": "456", "wonder": "1",
     "wonder_name": "Hephaestus' Forge", "level": 4,
     "available": False, "available_in_seconds": 7200},
]


def test_miracle_native_table_shows_owned_temple_level_and_cooldown(app):
    editor = MiracleTempleEditor()
    try:
        with pytest.raises(ValueError, match="Load actual owned miracles"):
            editor.to_config()
        editor.set_miracles(MIRACLES)
        assert editor.table.rowCount() == 2
        assert editor.table.item(1, 4).text() == "2 h 0 min"
        with pytest.raises(ValueError, match="Select one real wonder"):
            editor.to_config()
        editor.table.setCurrentCell(1, 0)
        editor.iterations.setValue(3)
        assert editor.to_config() == {"wonder": "1", "iterations": 3}
        editor.set_unavailable()
        with pytest.raises(ValueError, match="Load actual owned miracles"):
            editor.to_config()
    finally:
        editor.close()
        editor.deleteLater()


def test_activate_miracle_is_real_wonder_table_not_static_fake_names(page):
    set_native(page, "activateMiracle", [
        field("wonder", required=True),
        field("iterations", "integer", required=True, default=1),
        field("island"),
    ])
    editor = page._form_inputs["wonder"]
    assert isinstance(editor, MiracleTempleEditor)
    page.set_miracles({"account_id": "other", "miracles": MIRACLES})
    with pytest.raises(ValueError, match="Load actual"):
        page._form_config()
    page.set_miracles({"account_id": "alpha", "miracles": MIRACLES})
    editor.table.setCurrentCell(0, 0)
    assert page._form_config() == {"wonder": "5", "iterations": 1}
    page.set_miracles_unavailable("alpha")
    with pytest.raises(ValueError, match="Load actual"):
        page._form_config()


def test_olympus_shrine_editor_shows_favor_needed_and_repeat_policy(app):
    editor = OlympusShrineEditor()
    try:
        with pytest.raises(ValueError, match="actual owned Shrine"):
            editor.to_config()
        editor.set_shrine({"city_id": 101, "city_name": "Athens",
                           "position": 4, "favor": 320})
        editor.table.item(0, 0).setCheckState(Qt.Checked)
        editor.table.item(1, 0).setCheckState(Qt.Checked)
        assert "Favour required per cycle: 200" in editor.summary.text()
        assert "320" in editor.summary.text()
        editor.mode.setCurrentIndex(2)
        editor.count.setValue(3)
        assert editor.to_config() == {
            "godids": [1, 2], "mode": 3, "times": 3,
        }
        editor.mode.setCurrentIndex(1)
        assert editor.to_config() == {"godids": [1, 2], "mode": 2, "times": 0}
        assert not editor.count.isEnabled()
        assert editor.count.isHidden()
        editor.mode.setCurrentIndex(0)
        assert not editor.count.isHidden()
        assert editor.count.value() == 3
        editor.set_shrine({"city_id": 101, "city_name": "Athens",
                           "position": 4, "favor": None})
        assert "Current favour: Unknown" in editor.summary.text()
        editor.set_shrine(None)
        with pytest.raises(ValueError, match="actual owned Shrine"):
            editor.to_config()
        editor.set_unavailable()
        with pytest.raises(ValueError, match="actual owned Shrine"):
            editor.to_config()
    finally:
        editor.close()
        editor.deleteLater()


def test_shrine_task_uses_verified_olympus_snapshot_not_fake_gods(page):
    set_native(page, "activateShrine", [
        field("godids", required=True),
        field("mode", "integer", required=True),
        field("times", "integer", default=1),
        field("selected_gods"), field("wait_time"),
    ])
    editor = page._form_inputs["godids"]
    assert isinstance(editor, OlympusShrineEditor)
    page.set_shrine({"account_id": "beta", "shrine": {
        "city_id": 101, "city_name": "Athens", "position": 4, "favor": 50
    }})
    with pytest.raises(ValueError, match="actual owned Shrine"):
        page._form_config()
    page.set_shrine({"account_id": "alpha", "shrine": {
        "city_id": 101, "city_name": "Athens", "position": 4, "favor": 50
    }})
    editor.table.item(3, 0).setCheckState(Qt.Checked)
    assert page._form_config() == {
        "godids": [4], "mode": 1, "times": 1,
    }
    page.set_shrine_unavailable("alpha")
    with pytest.raises(ValueError, match="actual owned Shrine"):
        page._form_config()


def test_external_city_selection_rejects_stale_lookup_and_preserves_own_origins(app):
    editor = ShipmentRoutesEditor()
    editor.set_cities([{"id": 101, "name": "Home"}])
    editor.x.setValue(50)
    editor.y.setValue(60)
    calls = []
    editor.lookup_requested.connect(lambda *args: calls.append(args))
    editor._lookup()
    result = {"x": 50, "y": 60, "cities": [
        {"id": 999, "recipient": 888, "island": 44, "name": "Town", "owner": "Other"}
    ]}
    editor.set_external(result, "stale")
    assert not editor.add_button.isEnabled()
    editor.set_external(result, calls[0][2])
    assert editor.add_button.isEnabled()
    editor.add_route()
    source, target = editor.table.cellWidget(0, 0), editor.table.cellWidget(0, 1)
    assert source.count() == 2 and target.count() == 3
    source.setCurrentIndex(1)
    target.setCurrentIndex(2)
    editor.resource_field(0, 0).setValue(50)
    assert editor.to_config() == [{"from": 101, "to": 999, "recipient": 888, "island": 44,
                                   "resources": [50, 0, 0, 0, 0]}]
    assert "Town — Other" in editor.summary()
    editor.x.setValue(51)
    assert target.currentData() == 999
    assert "50:60" in target.currentText()
    editor._lookup()
    editor.set_external(result, calls[0][2])
    assert target.currentData() == 999
    editor.set_external({"x": 51, "y": 60, "cities": [
        {"id": 1000, "recipient": 777, "island": 45, "name": "Second", "owner": "Another"}
    ]}, calls[-1][2])
    editor.add_route()
    editor.table.cellWidget(1, 0).setCurrentIndex(1)
    editor.table.cellWidget(1, 1).setCurrentIndex(3)
    editor.resource_field(1, 0).setValue(20)
    assert [r["island"] for r in editor.to_config()] == [44,45]
    assert "51:60" in editor.table.cellWidget(1, 1).currentText()
    editor._lookup()
    assert target.currentData() == 999
    assert editor.table.cellWidget(1, 1).currentIndex() == 0
    editor.set_external({"x": 51, "y": 60, "cities": [
        {"id": 999, "recipient": 555, "island": 45, "name": "Moved", "owner": "Changed"}
    ]}, calls[-1][2])
    assert target.currentIndex() == 0
    with pytest.raises(ValueError):
        editor.to_config()
    editor.clear_external_button.click()
    assert target.count() == 2
    editor.close()


def test_shared_shipment_external_recipient_requires_fresh_lookup(app):
    source = ShipmentRoutesEditor()
    target = ShipmentRoutesEditor()
    try:
        source.set_cities([{"id": 101, "name": "Home"}])
        calls = []
        source.lookup_requested.connect(lambda *args: calls.append(args))
        source.lookup_button.click()
        source.set_external({"x": 1, "y": 1, "cities": [
            {"id": 999, "recipient": 888, "island": 44, "name": "Town", "owner": "Other"},
        ]}, calls[-1][2])
        source.add_button.click()
        source.table.cellWidget(0, 0).setCurrentIndex(1)
        source.table.cellWidget(0, 1).setCurrentIndex(2)
        source.resource_field(0, 0).setValue(50)
        policy = source.shared_owned_policy()
        assert policy == (("Home", None, (50, 0, 0, 0, 0)),)
        target.set_cities([{"id": 201, "name": "Home"}, {"id": 202, "name": "Town"}])
        assert not target.apply_shared_owned_policy(policy)
        assert target.table.cellWidget(0, 0).currentIndex() == 0
        assert target.table.cellWidget(0, 1).currentIndex() == 0
        assert target.resource_field(0, 0).value() == 50
        assert target.table.cellWidget(0, 1).findData(999) == -1
        with pytest.raises(ValueError, match="verified source city"):
            target.to_config()
    finally:
        source.close()
        target.close()
        source.deleteLater()
        target.deleteLater()


def test_shipment_requires_current_capacity_ticket(page, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    set_native(page, "sendResources", [field("routes", required=True), field("useFreighters", "boolean", default=False)])
    page.set_preflight({"account_id": "alpha", "task": "sendResources", "ready": True, "reason": "none"})
    editor = page._form_inputs["routes"]
    editor.add_route()
    editor.table.cellWidget(0,0).setCurrentIndex(1)
    editor.table.cellWidget(0,1).setCurrentIndex(2)
    editor.resource_field(0, 0).setValue(50)
    calls = []
    page.shipment_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    assert not page.start_button.isEnabled()
    draft = calls[0][1]
    result = {"account_id": "alpha", "draft": draft, "ready": True, "preview_id": "a"*43,
              "expires_in": 120, "available_ships": 1, "total_ships": 2, "capacity": 100,
              "routes": [{"origin_name": "Athens", "destination_name": "Sparta",
                          "resources": [50,0,0,0,0], "stock": [100]*5,
                          "first_load_limit": 50, "minimum_loads": 1,
                          "destination_space": [100]*5}]}
    page.set_shipment_preview(result, "wrong")
    assert not page.start_button.isEnabled()
    page.set_shipment_preview(result, calls[0][2])
    assert page.start_button.isEnabled()
    launches = []
    page.launch_requested.connect(lambda *args: launches.append(args))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.Yes)
    page.confirm_box.setChecked(True)
    editor.resource_field(0, 0).setValue(60)
    assert not page.confirm_box.isChecked()
    assert page._city_review_plan is None
    assert not page.start_button.isEnabled()
    page.start_button.click()
    assert not launches
    page._request_native_preview()
    assert len(calls) == 2
    fresh = {**result, "draft": calls[1][1], "preview_id": "b"*43,
             "routes": [{**result["routes"][0], "resources": [60,0,0,0,0],
                         "first_load_limit": 60}]}
    page.set_shipment_preview(fresh, calls[1][2])
    assert page.start_button.isEnabled()
    page.confirm_box.setChecked(True)
    page._start()
    assert launches[0][:3] == ("alpha", "sendResources", {"preview_id": "b"*43})


def test_recurring_external_destination_editor(page):
    from daedalus.engine_registry import inspect_engine
    task = "resourceTransportManager"
    capability = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([capability.to_dict()], enabled=True)
    page.set_cities("alpha", CITIES)
    editor = page._form_inputs["destination_city"]
    page._form_inputs["mode"].setCurrentIndex(0)
    calls = []
    page.island_destinations_requested.connect(lambda *args:calls.append(args))
    editor.x.setValue(50)
    editor.y.setValue(60)
    editor._lookup()
    assert calls[-1][:3] == ("alpha", 50, 60)
    result = {"account_id":"alpha","x":50,"y":60,"cities":[
        {"id":999,"recipient":888,"island":44,"name":"Town","owner":"Other"}
    ]}
    page.set_island_destinations(result, "stale")
    assert editor.picker.count() == 4
    page.set_island_destinations(result, calls[-1][3])
    editor.picker.setCurrentIndex(4)
    assert editor.to_config() == {"destination_city":999,"island":44,"recipient":888}
    page._form_inputs["origin_cities"].item(0).setCheckState(Qt.Checked)
    page._form_inputs["send_mode"].setCurrentIndex(0)
    page._form_inputs["resource_config"].values[0].setValue(50)
    config = page._form_config()
    assert config["origin_cities"] == [101]
    assert config["recipient"] == 888
    editor.x.setValue(51)
    with pytest.raises(ValueError):
        editor.to_config()


def test_reviewed_recruitment_widget_rounds_and_selected_cities(app):
    editor = TrainableUnitsEditor()
    try:
        editor.set_cities(CITIES)
        editor.city_picker.setCurrentIndex(1)
        editor.set_trainables(TRAINABLE)
        editor.table.cellWidget(0, 2).setValue(4)
        editor.add_round.click()
        editor.table.cellWidget(1, 2).setValue(2)
        editor.additional.item(0).setCheckState(Qt.Checked)
        editor.cycles.setValue(2)
        draft = editor.reviewed_draft()
        assert draft == {"city_ids": [101, 102], "train_troops": True, "cycles": 2,
                         "rounds": [[{"unit_type_id": 301, "cantidad": 4}],
                                    [{"unit_type_id": 302, "cantidad": 2}]]}
        editor.round_picker.setCurrentIndex(0)
        assert editor.table.cellWidget(0, 2).value() == 4
        assert editor.table.cellWidget(1, 2).value() == 0
        editor.remove_round.click()
        assert editor.reviewed_draft()["rounds"] == [[{"unit_type_id": 302, "cantidad": 2}]]
        editor.mode.setCurrentIndex(1)
        with pytest.raises(ValueError):
            editor.reviewed_draft()
    finally:
        editor.close()
        editor.deleteLater()


def test_study_uses_named_verified_choice_and_resets_on_refresh(app):
    editor = AcademyResearchEditor()
    choice = {"index": 0, "name": "Navigation", "research_type": "seafaring"}
    try:
        editor.set_academies(ACADEMIES, [choice])
        editor.study_picker.setCurrentIndex(1)
        assert editor.to_config() == {"study_choice": choice}
        editor.set_academies(ACADEMIES, [])
        assert editor.study_picker.count() == 1
        with pytest.raises(ValueError, match="Choose at least"):
            editor.to_config()
    finally:
        editor.close()
        editor.deleteLater()


def test_fixed_tavern_editor_requires_observed_serving_choices(app):
    editor = TavernCitiesEditor()
    try:
        row = {**TAVERNS[0], "serving_level": 1, "wine_per_hour": 5,
               "serving_options": [[0, 0], [1, 5], [2, 12], [3, 20], [4, 30]]}
        editor.set_taverns([row])
        editor.mode.setCurrentIndex(1)
        editor.percentage.setValue(75)
        assert "One-time serving adjustment" in editor.schedule_note.text()
        assert not editor.interval.isEnabled()
        config = editor.to_config()
        assert config["run_hours"] == 0
        assert config["fixed_servings"]["rows"][0]["target_wine"] == 20
        editor.set_taverns([TAVERNS[0]])
        with pytest.raises(ValueError, match="Serving choices unavailable"):
            editor.to_config()
    finally:
        editor.close()
        editor.deleteLater()


def test_external_island_monitor_requires_matching_verified_response(page):
    set_native(page, "searchForIslandSpaces", [
        field("time", "integer", required=True),
        field("islandList"), field("fights", "text", default="n"),
    ])
    editor = page._form_inputs["islandList"]
    requests = []
    page.island_destinations_requested.connect(lambda *args: requests.append(args))
    editor.x.setValue(60)
    editor.y.setValue(70)
    editor._lookup()
    account, x, y, nonce = requests[-1]
    assert (account, x, y) == ("alpha", 60, 70)
    with pytest.raises(ValueError, match="Finish island verification"):
        editor.to_config()
    page.set_island_destinations({"account_id": "beta", "x": 60, "y": 70, "cities": []}, nonce)
    assert editor.count() == 2
    page.set_island_destinations({"account_id": "alpha", "x": 60, "y": 70, "cities": []}, nonce)
    assert editor.to_config() == ["60:70"]
    editor._lookup()
    page.set_island_destinations_unavailable("alpha", requests[-1][3])
    with pytest.raises(ValueError, match="Select at least one"):
        editor.to_config()
    editor.all_owned.setChecked(True)
    assert editor.to_config() == []


def test_fill_city_warehouse_has_native_city_and_resource_selectors(page):
    set_native(page, "fillCityWarehouse", [
        field("destination_city", required=True),
        field("resource", required=True),
        field("useFreighters", "boolean", default=False),
        field("reviewed_sources"),
    ])
    page._form_inputs["destination_city"].setCurrentIndex(2)
    page._form_inputs["resource"].setCurrentIndex(2)
    assert page._form_config() == {"destination_city": 102, "resource": "marble", "useFreighters": False}
    assert "reviewed_sources" not in page._form_inputs


def test_fill_preview_unlocks_reviewed_start_and_failure_is_visible(page, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    set_native(page, "fillCityWarehouse", [
        field("destination_city", required=True), field("resource", required=True),
        field("useFreighters", "boolean", default=False), field("reviewed_sources"),
    ])
    page.set_preflight({"account_id":"alpha","task":"fillCityWarehouse","ready":True,"reason":"none"})
    page._form_inputs["destination_city"].setCurrentIndex(2)
    page._form_inputs["resource"].setCurrentIndex(2)
    assert not page.start_button.isEnabled()
    requests = []
    page.reward_distribution_preview_requested.connect(lambda *args: requests.append(args))
    launches = []
    page.launch_requested.connect(lambda *args: launches.append(args))
    page._request_native_preview()
    account, task, draft, nonce = requests[-1]
    assert (account, task) == ("alpha","fillCityWarehouse")
    page.set_reward_distribution_unavailable(nonce, "Incoming cargo could not be verified. No transfer was started.")
    assert "Incoming cargo" in page.building_note.text()
    assert not page.start_button.isEnabled()
    page._request_native_preview()
    _, _, draft, nonce = requests[-1]
    page.set_reward_distribution_preview({
        "account_id": account, "task": task, "draft": draft, "preview_id": "a"*43,
        "expires_in": 120, "observation": {
            "destination_city":102,"destination_name":"Sparta","stock":350,"free_space":150,
            "incoming":20,"budget":130,"amount":130,"capacity":100,"total_ships":2,"available_ships":2,
            "sources":[{"city_id":101,"city_name":"Athens","stock":100,"amount":100},
                       {"city_id":103,"city_name":"Olympia","stock":200,"amount":30}],
        }}, nonce)
    assert "planned transfer: 130" in page.building_note.text()
    assert "Projected destination stock: 500" in page.building_note.text()
    assert "Olympia: 200 → 170 (send 30)" in page.building_note.text()
    assert "minimum loads with full fleet: 2" in page.building_note.text()
    assert page.start_button.isEnabled()
    page.confirm_box.setChecked(True)
    monkeypatch.setattr(QMessageBox,"question",lambda *_args: QMessageBox.Yes)
    page._start()
    assert len(launches) == 1
    assert launches[0][:3] == ("alpha","fillCityWarehouse",{"preview_id":"a"*43})


@pytest.mark.parametrize("missing", [False, True, "ambiguous"])
def test_shared_academy_city_names_resolve_all_or_none(app, missing):
    editor = AcademyResearchEditor()
    try:
        editor.set_academies(ACADEMIES)
        for i in range(2):
            editor.table.item(i, 0).setCheckState(Qt.Checked)
        intent = editor.shared_target()
        rows = [{**row, "city_id": row["city_id"] + 900} for row in ACADEMIES]
        if missing is True:
            rows.pop()
        elif missing == "ambiguous":
            rows.append({**rows[0], "city_id": 9999})
        editor.set_academies(rows)
        editor.restore_shared_target(intent)
        if missing:
            with pytest.raises(ValueError, match="Choose at least"):
                editor.to_config()
            assert "missing or ambiguous" in editor.description.text()
        else:
            assert editor.to_config() == {"cities_ids": ["1001", "1002"], "qty": None}
    finally:
        editor.deleteLater()


def test_shared_study_uses_new_verified_index_and_not_previous_choice(app):
    editor = AcademyResearchEditor()
    try:
        study = {"index": 0, "name": "Navigation", "research_type": "seafaring"}
        editor.set_academies(ACADEMIES, [study])
        editor.study_picker.setCurrentIndex(1)
        assert not editor.count.isEnabled() and not editor.table.isEnabled()
        intent = editor.shared_target()
        newer = {**study, "index": 3}
        editor.set_academies(ACADEMIES, [newer])
        editor.restore_shared_target(intent)
        assert editor.to_config() == {"study_choice": newer}
        editor.set_academies(ACADEMIES, [{**newer, "name": "Different study"}])
        editor.restore_shared_target(intent)
        assert editor.table.isEnabled() and editor.count.isEnabled()
        with pytest.raises(ValueError, match="Choose at least"):
            editor.to_config()
    finally:
        editor.deleteLater()


@pytest.mark.parametrize("ineligible", [False, True])
def test_shared_tavern_city_never_expands_to_all(app, ineligible):
    editor = TavernCitiesEditor()
    try:
        editor.set_taverns(TAVERNS)
        editor.all_cities.setChecked(False)
        editor.table.item(0, 0).setCheckState(Qt.Checked)
        intent = editor.shared_target()
        rows = [{**row, "city_id": row["city_id"] + 900} for row in TAVERNS]
        if ineligible:
            rows[0]["has_tavern"] = False
        editor.set_taverns(rows)
        editor.restore_shared_target(intent)
        assert not editor.all_cities.isChecked()
        if ineligible:
            with pytest.raises(ValueError, match="Choose at least"):
                editor.to_config()
        else:
            assert editor.to_config()["cities_ids"] == ["1001"]
    finally:
        editor.deleteLater()


def test_shared_miracle_name_resolves_fresh_row_and_rejects_ambiguity(app):
    editor = MiracleTempleEditor()
    try:
        editor.set_miracles(MIRACLES)
        editor.table.setCurrentCell(0, 0)
        intent = editor.shared_target()
        rows = [{**row, "city_id": row["city_id"] + 900} for row in reversed(MIRACLES)]
        editor.set_miracles(rows)
        editor.restore_shared_target(intent)
        assert editor.table.currentRow() == 1
        assert editor.to_config()["wonder"] == "5"
        editor.set_miracles(rows + [dict(rows[1], city_id=9999)])
        editor.restore_shared_target(intent)
        with pytest.raises(ValueError, match="Select one real wonder"):
            editor.to_config()
    finally:
        editor.deleteLater()


def test_shared_shrine_gods_still_require_owned_shrine(app):
    editor = OlympusShrineEditor()
    try:
        editor.set_shrine({"city_id": 101, "city_name": "Athens", "position": 4, "favor": 200})
        editor.table.item(2, 0).setCheckState(Qt.Checked)
        intent = editor.shared_target()
        editor.set_shrine(None)
        editor.restore_shared_target(intent)
        with pytest.raises(ValueError, match="actual owned Shrine"):
            editor.to_config()
        editor.set_shrine({"city_id": 202, "city_name": "Sparta", "position": 8, "favor": 50})
        assert editor.to_config()["godids"] == [3]
        assert "Current favour: 50" in editor.summary.text()
    finally:
        editor.deleteLater()


def test_shared_research_target_waits_for_correct_account_and_applies_once(page):
    page.set_accounts([{"id": aid, "world": "s301-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    set_native(page, "research", [field("cities_ids"), field("qty"), field("mode")])
    page.select_account("alpha")
    page.set_academies({"account_id": "alpha", "academies": ACADEMIES})
    page._form_inputs["cities_ids"].table.item(0, 0).setCheckState(Qt.Checked)
    page.match_city_names.setChecked(True)
    common = page._shared_policy_values()
    page.select_account("beta")
    page._restore_shared_policy(common)
    page.set_academies({"account_id": "alpha", "academies": ACADEMIES})
    with pytest.raises(ValueError, match="Load actual"):
        page._form_config()
    rows = [{**row, "city_id": row["city_id"] + 900} for row in ACADEMIES]
    page.set_academies({"account_id": "beta", "academies": rows})
    assert page._form_config()["cities_ids"] == ["1001"]
    assert not page.confirm_box.isChecked()
    page.set_academies({"account_id": "beta", "academies": rows})
    with pytest.raises(ValueError, match="Choose at least"):
        page._form_config()


@pytest.mark.parametrize("missing", [False, True, "ambiguous"])
def test_owned_shipment_policy_maps_every_route_or_none(app, missing):
    editor = ShipmentRoutesEditor()
    try:
        editor.set_cities(CITIES)
        editor.add_route()
        editor.table.cellWidget(0, 0).setCurrentIndex(1)
        editor.table.cellWidget(0, 1).setCurrentIndex(2)
        editor.resource_field(0, 0).setValue(500)
        editor.add_route()
        editor.table.cellWidget(1, 0).setCurrentIndex(2)
        editor.table.cellWidget(1, 1).setCurrentIndex(3)
        editor.resource_field(1, 1).setValue(200)
        intent = editor.shared_owned_policy()
        rows = [{**row, "id": row["id"] + 900} for row in CITIES]
        if missing is True:
            rows.pop()
        elif missing == "ambiguous":
            rows.append({**rows[0], "id": 9999})
        editor.set_cities(rows)
        assert editor.apply_shared_owned_policy(intent) is (not bool(missing))
        if missing:
            assert editor.table.rowCount() == 2
            assert editor.table.cellWidget(0, 0).currentIndex() == 0
            assert editor.table.cellWidget(1, 1).currentIndex() == 0
            assert editor.resource_field(0, 0).value() == 500
            assert editor.resource_field(1, 1).value() == 200
            with pytest.raises(ValueError, match="verified source city"):
                editor.to_config()
        else:
            assert editor.to_config() == [
                {"from": 1001, "to": 1002, "resources": [500, 0, 0, 0, 0]},
                {"from": 1002, "to": 1003, "resources": [0, 200, 0, 0, 0]},
            ]
    finally:
        editor.deleteLater()


def test_external_route_intent_requires_manual_configuration(app):
    editor = ShipmentRoutesEditor()
    try:
        editor.set_cities(CITIES)
        assert not editor.apply_shared_owned_policy((("Athens", None, (50, 0, 0, 0, 0)),))
        assert editor.table.cellWidget(0, 0).currentIndex() == 0
        assert editor.table.cellWidget(0, 1).currentIndex() == 0
        assert editor.resource_field(0, 0).value() == 50
        with pytest.raises(ValueError, match="verified source city"):
            editor.to_config()
    finally:
        editor.deleteLater()


@pytest.mark.parametrize("missing", [False, True, "ambiguous"])
def test_shared_donation_policies_use_new_city_ids_and_method_bounds(app, missing):
    editor = DonationPoliciesEditor()
    try:
        editor.set_cities(CITIES)
        editor.update_method(2)
        for i, value in enumerate((25, 40)):
            editor.table.cellWidget(i, 1).setCurrentIndex(i + 1)
            editor.table.cellWidget(i, 2).setValue(value)
        intent = editor.shared_target()
        rows = [{**row, "id": row["id"] + 900} for row in CITIES]
        if missing is True:
            rows.pop(1)
        elif missing == "ambiguous":
            rows.append({**rows[0], "id": 9999})
        editor.set_cities(rows)
        assert editor.table.cellWidget(0, 2).maximum() == 100
        editor.restore_shared_target(intent)
        if missing:
            with pytest.raises(ValueError, match="Choose at least one"):
                editor.to_config(2)
        else:
            assert editor.to_config(2) == {
                "1001": {"donation_type": "resource", "percentage": 25},
                "1002": {"donation_type": "tradegood", "percentage": 40},
            }
    finally:
        editor.deleteLater()


def test_shared_shipment_form_resolves_late_inventory_without_foreign_ids(page):
    page.set_accounts([{"id": aid, "world": "s301-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    set_native(page, "sendResources", [field("routes", required=True),
               field("useFreighters", "boolean", default=False)])
    page.select_account("alpha")
    editor = page._form_inputs["routes"]
    editor.add_route()
    editor.table.cellWidget(0, 0).setCurrentIndex(1)
    editor.table.cellWidget(0, 1).setCurrentIndex(2)
    editor.resource_field(0, 0).setValue(500)
    page.match_city_names.setChecked(True)
    common = page._shared_policy_values()
    names = page._capture_city_names()
    page.select_account("beta")
    page._restore_shared_policy(common)
    page._pending_city_mapping = ("beta", "sendResources", names)
    page._apply_city_name_suggestions()
    page.set_cities("alpha", CITIES)
    with pytest.raises(ValueError, match="Add at least one"):
        page._form_config()
    page.set_cities("beta", [{**row, "id": row["id"] + 900} for row in CITIES])
    assert page._form_config()["routes"] == [{"from": 1001, "to": 1002,
                                              "resources": [500, 0, 0, 0, 0]}]
    assert not page.confirm_box.isChecked()


@pytest.mark.parametrize(("factory", "field_name"), [
    (ResourceLimitsEditor, "values"),
    (ResourceAmountsEditor, "values"),
    (MapAreaEditor, "radius"),
    (TrainableUnitsEditor, "cycles"),
    (lambda: MarketOffersEditor(buying=True), "amount"),
    (lambda: MarketOffersEditor(buying=False), "price"),
    (AcademyResearchEditor, "count"),
    (TavernCitiesEditor, "percentage"),
    (TavernCitiesEditor, "interval"),
    (MiracleTempleEditor, "iterations"),
    (OlympusShrineEditor, "count"),
    (PiracyMissionsEditor, "count"),
])
def test_native_numeric_changes_emit_review_invalidation(app, factory, field_name):
    editor = factory()
    try:
        field = getattr(editor, field_name)
        if isinstance(field, list):
            field = field[0]
        observed = []
        editor.changed.connect(lambda: observed.append(True))
        before = field.value()
        field.setValue(before + 1 if before < field.maximum() else before - 1)
        assert field.value() != before
        assert observed == [True]
    finally:
        editor.close()
        editor.deleteLater()


@pytest.mark.parametrize("task,key,side", [
    ("buyResources", "city", "buy"),
    ("sellResources", "mode", "sell_to_offers"),
])
@pytest.mark.parametrize("match", ["unique", "missing", "duplicate"])
def test_shared_market_city_needs_independent_quotes(page, task, key, side, match):
    from daedalus.engine_registry import inspect_engine

    page.shared_production_editor = True
    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", CITIES)
    page.select_account("alpha")
    editor = page._form_inputs[key]
    editor.city_picker.setCurrentIndex(1)
    editor.amount.setValue(200)
    assert editor.price.isHidden()
    common = page._shared_policy_values()
    names = page._capture_city_names()
    assert names == {key: "Athens"}
    page.select_account("beta")
    page._restore_shared_policy(common)
    page._pending_city_mapping = ("beta", task, names)
    requests = []
    page.market_quotes_requested.connect(lambda *args: requests.append(args))
    rows = [{**row, "id": row["id"] + 900} for row in CITIES]
    if match == "missing":
        rows.pop(0)
    elif match == "duplicate":
        rows.append({**rows[0], "id": 9999})
    page.set_cities("beta", rows)
    editor = page._form_inputs[key]
    assert editor.amount.value() == 200
    assert not page.confirm_box.isChecked()
    with pytest.raises(ValueError, match="load real market offers"):
        page._form_config()
    if match == "unique":
        assert editor.city_picker.currentData() == 1001
        assert requests[-1] == ("beta", 1001, 0, side)
        page.set_market_quotes({**MARKET_BASE, "account_id": "alpha", "city_id": 1001,
                               "side": side, "offers": [MARKET_QUOTE]})
        assert editor.table.rowCount() == 0
        quote = ({**MARKET_QUOTE, "cityId": "1001", "destinationCityId": "777",
                  "precio": 11} if task == "buyResources" else
                 ["New market", "Buyer B", 300, 13, 4, 777])
        city = {**MARKET_BASE["city"], "id": "1001"}
        page.set_market_quotes({**MARKET_BASE, "account_id": "beta", "city_id": 1001,
                               "city": city, "side": side, "offers": [quote]})
        with pytest.raises(ValueError, match="Select 1 to 50"):
            page._form_config()
        editor.table.item(0, 0).setCheckState(Qt.Checked)
        assert page._form_config()["offers"] == [quote]
        amount_key = "amount_to_buy" if task == "buyResources" else "amount_to_sell"
        assert page._form_config()[amount_key] == 200
    else:
        assert editor.city_picker.currentIndex() == 0
        assert "missing or ambiguous" in editor.description.text()
        assert not requests


@pytest.mark.parametrize("condition", ["matched", "missing-city", "ambiguous-city", "missing-unit", "ambiguous-unit", "target-reached"])
def test_shared_workshop_uses_fresh_city_unit_ids_and_exact_levels(page, condition):
    from daedalus.engine_registry import inspect_engine

    page.shared_production_editor = True
    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "UpgradeUnits")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", CITIES)
    page.select_account("alpha")
    editor = page._form_inputs["jobs"]
    editor.city_picker.setCurrentIndex(1)
    units = [
        {"unit_id": "12", "name": "Unit A", "upgrade_type": "offensive",
         "description": "Attack", "current_level": 3, "max_level": 15},
        {"unit_id": "13", "name": "Unit B", "upgrade_type": "defensive",
         "description": "Defense", "current_level": 6, "max_level": 15},
    ]
    page.set_workshop_upgrades({"account_id": "alpha", "city_id": 101, "upgrades": units, "workshop_level": 15})
    for i, level in enumerate((7, 9)):
        editor.table.cellWidget(i, 4).setValue(level)
        editor.table.item(i, 0).setCheckState(Qt.Checked)
    page.match_city_names.setChecked(True)
    common = page._shared_policy_values()
    assert common["jobs"][2] == ("Athens", (("Unit A", "offensive", 7), ("Unit B", "defensive", 9)))
    page.select_account("beta")
    page._restore_shared_policy(common)
    cities = [{**c, "id": c["id"] + 900} for c in CITIES]
    if condition == "missing-city":
        cities.pop(0)
    elif condition == "ambiguous-city":
        cities.append({**cities[0], "id": 9999})
    requests = []
    page.workshop_requested.connect(lambda *args: requests.append(args))
    page.set_cities("beta", cities)
    editor = page._form_inputs["jobs"]
    if condition.endswith("-city"):
        assert editor.city_picker.currentIndex() == 0
        assert not requests
    else:
        assert requests == [("beta", 1001)]
        fresh = [{**row, "unit_id": str(int(row["unit_id"]) + 100)} for row in units]
        if condition == "missing-unit":
            fresh.pop()
        elif condition == "ambiguous-unit":
            fresh.append({**fresh[0], "unit_id": "999"})
        elif condition == "target-reached":
            fresh[0]["current_level"] = 7
        page.set_workshop_upgrades({"account_id": "alpha", "city_id": 1001,
                                    "upgrades": fresh, "workshop_level": 15})
        assert editor.table.rowCount() == 0
        page.set_workshop_upgrades({"account_id": "beta", "city_id": 1001,
                                    "upgrades": fresh, "workshop_level": 15})
        if condition == "matched":
            assert page._form_config() == {"jobs": [{"city_id": 1001, "upgrades": [
                {"unitId": "112", "upgradeType": "offensive", "target": 7},
                {"unitId": "113", "upgradeType": "defensive", "target": 9},
            ]}]}
        else:
            assert all(editor.table.item(i, 0).checkState() == Qt.Unchecked
                       for i in range(editor.table.rowCount()))
    if condition != "matched":
        with pytest.raises(ValueError):
            page._form_config()
    assert not page.confirm_box.isChecked()


@pytest.mark.parametrize("condition", ["matched", "missing-city", "ambiguous-city", "missing-unit", "ambiguous-unit"])
def test_shared_training_requires_all_named_cities_and_round_units(page, condition):
    from daedalus.engine_registry import inspect_engine

    page.shared_production_editor = True
    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "trainArmy")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", CITIES)
    page.select_account("alpha")
    editor = page._form_inputs["city"]
    editor.city_picker.setCurrentIndex(1)
    page.set_trainable_units(TRAINABLE)
    editor.additional.item(0).setCheckState(Qt.Checked)
    editor.cycles.setValue(2)
    editor.table.cellWidget(0, 2).setValue(3)
    editor.add_round.click()
    editor.table.cellWidget(1, 2).setValue(4)
    page.match_city_names.setChecked(True)
    common = page._shared_policy_values()
    assert common["city"][2] == (("Athens", "Sparta"), ((("Swordsman", 3),), (("Hoplite", 4),)))
    page.select_account("beta")
    page._restore_shared_policy(common)
    cities = [{**c, "id": c["id"] + 900} for c in CITIES]
    if condition == "missing-city":
        cities.pop(1)
    elif condition == "ambiguous-city":
        cities.append({**cities[1], "id": 9999})
    requests = []
    page.trainable_units_requested.connect(lambda *args: requests.append(args))
    page.set_cities("beta", cities)
    editor = page._form_inputs["city"]
    assert editor.cycles.value() == 2
    if condition.endswith("-city"):
        assert editor.city_picker.currentIndex() == 0
        assert not requests
    else:
        assert requests == [("beta", 1001, True)]
        fresh = [{**row, "unit_type_id": row["unit_type_id"] + 900} for row in TRAINABLE["units"]]
        if condition == "missing-unit":
            fresh.pop()
        elif condition == "ambiguous-unit":
            fresh.append({**fresh[0], "unit_type_id": 999})
        snapshot = {**TRAINABLE, "city_id": 1001, "units": fresh,
                    "city": {**TRAINABLE["city"], "id": "1001"}}
        page.set_trainable_units(snapshot)
        assert editor.table.rowCount() == 0
        page.set_trainable_units({**snapshot, "account_id": "beta"})
        if condition == "matched":
            assert editor.reviewed_draft() == {"city_ids": [1001, 1002], "train_troops": True,
                "rounds": [[{"unit_type_id": 1201, "cantidad": 3}],
                           [{"unit_type_id": 1202, "cantidad": 4}]], "cycles": 2}
        else:
            assert all(editor.table.cellWidget(i, 2).value() == 0
                       for i in range(editor.table.rowCount()))
    if condition != "matched":
        with pytest.raises(ValueError):
            editor.reviewed_draft()
    assert not page.confirm_box.isChecked()


@pytest.mark.parametrize("condition", ["matched", "missing", "ambiguous", "split"])
def test_shared_selected_islands_require_complete_independent_city_mapping(page, condition):
    from daedalus.engine_registry import inspect_engine

    page.shared_production_editor = True
    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "searchForIslandSpaces")
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", CITIES)
    page.select_account("alpha")
    editor = page._form_inputs["islandList"]
    editor.item(0).setCheckState(Qt.Checked)
    editor.item(1).setCheckState(Qt.Checked)
    page.match_city_names.setChecked(True)
    common = page._shared_policy_values()
    assert common["islandList"][2] == ("selected", (("Athens", "Olympia"), ("Sparta",)))
    page.select_account("beta")
    page._restore_shared_policy(common)
    cities = [
        {"id": 201, "name": "Athens", "coords": "22:23"},
        {"id": 202, "name": "Sparta", "coords": "24:25"},
        {"id": 203, "name": "Olympia", "coords": "22:23"},
    ]
    if condition == "missing":
        cities.pop()
    elif condition == "ambiguous":
        cities.append({"id": 204, "name": "Athens", "coords": "26:27"})
    elif condition == "split":
        cities[2]["coords"] = "28:29"
    page.set_cities("beta", cities)
    editor = page._form_inputs["islandList"]
    assert not editor.all_owned.isChecked()
    if condition == "matched":
        assert editor.to_config() == ["22:23", "24:25"]
        page.set_cities("beta", cities[:-1])
        assert editor.to_config() == ["22:23", "24:25"]
        page.set_cities("beta", cities[:1])
    with pytest.raises(ValueError, match="Select at least one"):
        editor.to_config()
    assert not editor.all_owned.isChecked()
    assert not page.confirm_box.isChecked()


def test_island_refresh_never_promotes_external_selection_to_all_owned(page):
    set_native(page, "searchForIslandSpaces", [
        field("time", "integer", required=True), field("islandList"), field("fights", "text", default="n"),
    ])
    editor = page._form_inputs["islandList"]
    calls = []
    page.island_destinations_requested.connect(lambda *args: calls.append(args))
    editor.x.setValue(60)
    editor.y.setValue(70)
    editor.lookup.click()
    page.set_island_destinations({"account_id": "alpha", "x": 60, "y": 70, "cities": []}, calls[-1][3])
    assert editor.to_config() == ["60:70"]
    assert editor.shared_target() == ("manual", ())
    page.set_cities("alpha", CITIES)
    assert not editor.all_owned.isChecked()
    with pytest.raises(ValueError, match="Select at least one"):
        editor.to_config()


def test_shared_bounded_map_preserves_scope_but_requires_world_specific_confirmation(page):
    from daedalus.engine_registry import inspect_engine

    page.shared_production_editor = True
    page.set_accounts([{"id": aid, "world": world, "player": aid, "enabled": True}
                       for aid, world in (("alpha", "s1-en"), ("beta", "s2-en"))])
    cap = next(c for c in inspect_engine() if c.name == "dumpWorld")
    page.set_capabilities([cap.to_dict()], True)
    page.select_account("alpha")
    editor = page._form_inputs["coords"]
    editor.enabled.setChecked(True)
    editor.x.setValue(50)
    editor.y.setValue(70)
    editor.radius.setValue(20)
    common = page._shared_policy_values()
    page.select_account("beta")
    page._restore_shared_policy(common)
    editor = page._form_inputs["coords"]
    assert editor.enabled.isChecked()
    assert editor.radius.value() == 20
    assert [editor.x.value(), editor.y.value()] == [0, 0]
    with pytest.raises(ValueError, match="Confirm the map area"):
        page._form_config()
    editor.x.setValue(60)
    editor.y.setValue(80)
    editor.confirm_area.setChecked(True)
    assert page._form_config()["coords"] == [60, 80]
    editor.radius.setValue(10)
    with pytest.raises(ValueError, match="Confirm the map area"):
        page._form_config()


def test_shared_training_rounds_resolve_owned_cities_and_fresh_unit_catalog(app):
    editor = TrainableUnitsEditor()
    try:
        editor.set_cities(CITIES)
        editor.city_picker.setCurrentIndex(1)
        editor.set_trainables(TRAINABLE)
        editor.table.cellWidget(0, 2).setValue(4)
        editor.add_round.click()
        editor.table.cellWidget(1, 2).setValue(2)
        editor.additional.item(0).setCheckState(Qt.Checked)
        editor.cycles.setValue(3)
        intent = editor.shared_target()
        receiving = [{"id": 201, "name": "Athens"}, {"id": 202, "name": "Sparta"}]
        editor.set_cities(receiving)
        editor.restore_shared_target(intent)
        assert editor.city_picker.currentData() == 201
        with pytest.raises(ValueError):
            editor.reviewed_draft()
        fresh = {**TRAINABLE, "account_id": "beta", "city_id": 201,
                 "units": list(reversed(TRAINABLE["units"]))}
        editor.set_trainables(fresh)
        assert editor.reviewed_draft() == {"city_ids": [201, 202], "train_troops": True, "cycles": 3,
            "rounds": [[{"unit_type_id": 301, "cantidad": 4}], [{"unit_type_id": 302, "cantidad": 2}]]}
        editor.set_cities(receiving)
        editor.restore_shared_target(intent)
        editor.set_trainables({**fresh, "units": fresh["units"][:1]})
        assert "no partial plan" in editor.description.text()
        with pytest.raises(ValueError):
            editor.reviewed_draft()
        editor.set_cities(receiving[:1])
        editor.restore_shared_target(intent)
        assert editor.city_picker.currentData() is None
        assert "missing or ambiguous" in editor.description.text()
    finally:
        editor.close()
        editor.deleteLater()


def test_shared_workshop_targets_use_new_city_and_reject_partial_upgrade_plan(app):
    editor = WorkshopUpgradesEditor()
    unit = {"unit_id": "12", "name": "Swordsman", "upgrade_type": "offensive",
            "description": "Attack", "current_level": 3, "max_level": 15}
    try:
        editor.set_cities(CITIES)
        editor.city_picker.setCurrentIndex(1)
        editor.set_workshop_data(101, [unit], 15)
        editor.table.cellWidget(0, 4).setValue(7)
        editor.table.item(0, 0).setCheckState(Qt.Checked)
        intent = editor.shared_target()
        editor.set_cities([{"id": 201, "name": "Athens"}])
        editor.restore_shared_target(intent)
        assert editor.city_picker.currentData() == 201
        editor.set_workshop_data(101, [unit], 15)
        assert editor.table.rowCount() == 0
        editor.set_workshop_data(201, [{**unit, "current_level": 4}], 15)
        assert editor.to_config() == [{"city_id": 201, "upgrades": [
            {"unitId": "12", "upgradeType": "offensive", "target": 7}]}]
        editor.set_cities([{"id": 201, "name": "Athens"}])
        editor.restore_shared_target(intent)
        editor.set_workshop_data(201, [{**unit, "max_level": 6}], 6)
        assert "no partial plan" in editor.description.text()
        with pytest.raises(ValueError):
            editor.to_config()
    finally:
        editor.close()
        editor.deleteLater()

def test_tavern_stock_duration_distinguishes_zero_unknown_and_constant_serving(app):
    editor = TavernCitiesEditor()
    try:
        rows = [
            {**TAVERNS[0], "wine": 151, "wine_per_hour": 60},
            {**TAVERNS[0], "city_id": 202, "wine": 0, "wine_per_hour": 60},
            {**TAVERNS[0], "city_id": 303, "wine_per_hour": 0},
            {**TAVERNS[0], "city_id": 404, "wine_per_hour": None},
            {**TAVERNS[1], "city_id": 505},
        ]
        editor.set_taverns(rows)
        assert [editor.table.item(i, 6).text() for i in range(5)] == [
            "2h 31m", "0h 00m", "No serving consumption", "Unavailable", "Unavailable"]
        assert "not a depletion forecast" in editor.description.text()
        editor.set_unavailable()
        assert editor.table.rowCount() == 0
    finally:
        editor.close()
        editor.deleteLater()

def test_consolidation_review_displays_capacity_aware_snapshot(page):
    from daedalus.native_policy_review import policy_draft

    task = "consolidateResources"
    set_native(page, task, [
        field("limits", required=True), field("sourceCityIds", required=True),
        field("destinationCityId", required=True), field("intervalInHours", "integer", default=1),
        field("shipType", "integer", default=1),
    ])
    page.set_preflight({"account_id": "alpha", "task": task, "ready": True, "reason": "none"})
    page._form_inputs["limits"].values[0].setValue(200)
    page._form_inputs["intervalInHours"].setValue(1)
    page._form_inputs["sourceCityIds"].item(0).setCheckState(Qt.Checked)
    page._form_inputs["destinationCityId"].setCurrentIndex(2)
    calls = []
    page.reward_distribution_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    account, _, draft, nonce = calls[-1]
    ticket = {"account_id": account, "task": task, "draft": policy_draft(task, draft),
              "preview_id": "a"*43, "expires_in": 120, "observation": {
                  "cities": [{"id": 101, "name": "Athens", "coords": "12:13",
                              "stock": [1000]*5, "space": [2000]*5},
                             {"id": 102, "name": "Sparta", "coords": "12:13",
                              "stock": [500]*5, "space": [300]*5}],
                  "fleets": {"trade": {"capacity": 100, "free": 0, "total": 3}}, "external": None}}
    page.set_reward_distribution_preview(ticket, nonce)
    assert "Athens → Sparta: 300 / 0 / 0 / 0 / 0" in page.building_note.text()
    assert "Projected owned stock" in page.building_note.text()
    assert "fleet busy" in page.building_note.text()
    assert page.start_button.isEnabled()
    page.confirm_box.setChecked(True)
    page._form_inputs["limits"].values[0].setValue(300)
    assert not page.start_button.isEnabled()
    assert not page.confirm_box.isChecked()
    assert "Projected owned stock" not in page.building_note.text()
    page.set_reward_distribution_preview(ticket, nonce)
    assert not page.start_button.isEnabled()

def test_research_preview_updates_budget_and_revokes_approval(page):
    from daedalus.native_policy_review import policy_draft

    task = "research"
    set_native(page, task, [field("cities_ids"), field("qty"), field("mode"),
                             field("experiments"), field("automatic"), field("cities"), field("info")])
    page.set_preflight({"account_id": "alpha", "task": task, "ready": True, "reason": "none"})
    page.set_academies({"account_id": "alpha", "academies": ACADEMIES})
    editor = page._form_inputs["cities_ids"]
    editor.table.item(0, 0).setCheckState(Qt.Checked)
    assert editor.table.item(0, 5).text() == "2"
    editor.count.setValue(3)
    assert "900,000 crystal" in editor.budget.text()
    assert "Current-stock shortfall: 300,000" in editor.budget.text()
    calls = []
    page.reward_distribution_preview_requested.connect(lambda *args: calls.append(args))
    page._request_native_preview()
    account, _, draft, nonce = calls[-1]
    ticket = {"account_id": account, "task": task, "draft": policy_draft(task, draft),
              "preview_id": "a"*43, "expires_in": 120, "observation": {
                  "academies": [{k: ACADEMIES[0][k] for k in
                                 ("city_id", "city_name", "crystal", "cooldown", "can_experiment_now")}]}}
    page.set_reward_distribution_preview(ticket, nonce)
    assert "Current-stock shortfall: 300,000" in page.building_note.text()
    assert page.start_button.isEnabled()
    page.confirm_box.setChecked(True)
    editor.count.setValue(1)
    assert "Current-stock shortfall: 0" in editor.budget.text()
    assert not page.start_button.isEnabled()
    assert not page.confirm_box.isChecked()
    page.set_reward_distribution_preview(ticket, nonce)
    assert not page.start_button.isEnabled()


def test_missing_shared_study_never_reuses_checked_experiments(app):
    editor = AcademyResearchEditor()
    try:
        editor.set_academies(ACADEMIES)
        editor.table.item(0, 0).setCheckState(Qt.Checked)
        editor.count.setValue(2)
        editor.restore_shared_target(("study", "science", "Missing"))
        with pytest.raises(ValueError, match="Choose at least"):
            editor.to_config()
        assert "Shared study unavailable" in editor.description.text()
    finally:
        editor.close()
        editor.deleteLater()

def test_fill_selected_sources_require_explicit_complete_scope(page):
    set_native(page, "fillCityWarehouse", [
        field("destination_city", required=True), field("resource", required=True),
        field("useFreighters", "boolean", default=False), field("reviewed_sources"),
    ])
    page._form_inputs["destination_city"].setCurrentIndex(2)
    page._form_inputs["resource"].setCurrentIndex(2)
    selected = page._form_inputs["selected_sources_only"]
    cities = page._form_inputs["source_city_ids"]
    assert "source_city_ids" not in page._form_config()
    assert cities.isHidden()
    selected.setChecked(True)
    assert not cities.isHidden()
    with pytest.raises(ValueError, match="Choose at least one source city"):
        page._form_config()
    cities.item(0).setCheckState(Qt.Checked)
    assert page._form_config()["source_city_ids"] == ["101"]
    cities.item(1).setCheckState(Qt.Checked)
    with pytest.raises(ValueError, match="Destination cannot"):
        page._form_config()
    cities.item(1).setCheckState(Qt.Unchecked)
    selected.setChecked(False)
    assert "source_city_ids" not in page._form_config()

def test_fill_stock_limit_controls_and_approval_invalidation(page):
    from daedalus.engine_registry import inspect_engine
    from daedalus.fill_warehouse_review import draft_fill

    task = "fillCityWarehouse"
    capability = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([capability.to_dict()], enabled=True)
    page.set_cities("alpha", [{"id": 101, "name": "Athens"}, {"id": 102, "name": "Sparta"},
                              {"id": 103, "name": "Olympia"}])
    page.set_preflight({"account_id": "alpha", "task": task, "ready": True, "reason": "none"})
    page._form_inputs["destination_city"].setCurrentIndex(2)
    page._form_inputs["resource"].setCurrentIndex(2)
    reserve = page._form_inputs["source_reserve"]
    target = page._form_inputs["target_stock"]
    assert "source_reserve" not in page._form_config()
    assert "target_stock" not in page._form_config()
    reserve.setValue(80)
    target.setText("440")
    requests = []
    page.reward_distribution_preview_requested.connect(lambda *args: requests.append(args))
    page._request_native_preview()
    account, _, draft, nonce = requests[-1]
    assert draft_fill(draft) == {"destination_city": 102, "resource": "marble", "useFreighters": False,
                                 "source_reserve": 80, "target_stock": 440}
    ticket = {"account_id": account, "task": task, "draft": draft_fill(draft),
              "preview_id": "a" * 43, "expires_in": 120, "observation": {
                  "destination_city": 102, "destination_name": "Sparta", "stock": 350,
                  "free_space": 150, "incoming": 20, "budget": 70, "amount": 70,
                  "capacity": 100, "total_ships": 2, "available_ships": 2,
                  "sources": [{"city_id": 101, "city_name": "Athens", "stock": 100, "amount": 20},
                              {"city_id": 103, "city_name": "Olympia", "stock": 200, "amount": 50}]}}
    page.set_reward_distribution_preview(ticket, nonce)
    assert "Destination stock target: 440" in page.building_note.text()
    assert "Minimum retained stock per source: 80" in page.building_note.text()
    assert page.start_button.isEnabled()
    page.confirm_box.setChecked(True)
    target.setText("450")
    assert not page.start_button.isEnabled()
    assert not page.confirm_box.isChecked()
    page.set_reward_distribution_preview(ticket, nonce)
    assert not page.start_button.isEnabled()
    target.setText("-1")
    with pytest.raises(ValueError, match="Invalid warehouse stock limit"):
        page._form_config()

@pytest.mark.parametrize("missing", [None, "city", "mission", "ambiguous"])
def test_shared_piracy_schedule_requires_fresh_exact_fortress_and_missions(page, missing):
    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s301-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta", "gamma")])
    cap = next(c for c in inspect_engine() if c.name == "autoPirate")
    page.set_capabilities([cap.to_dict()], True)
    page.select_account("alpha")
    page.match_city_names.setChecked(True)
    row = {"city_id": 101, "city_name": "Port", "fortress_level": 3,
           "missions": [{"number": 1, "duration_seconds": 180}, {"number": 2, "duration_seconds": 360}]}
    page.set_pirate_fortresses({"account_id": "alpha", "fortresses": [row]})
    editor = page._form_inputs["pirateCount"]
    editor.city.setCurrentIndex(1)
    editor.count.setValue(5)
    editor.schedule.setChecked(True)
    editor.day_start.setValue(8)
    editor.night_end.setValue(7)
    editor.day_mission.setCurrentIndex(1)
    editor.night_mission.setCurrentIndex(2)
    editor.convert.setChecked(True)
    editor.convert_amount.setValue(100)
    common = page._shared_policy_values()
    assert common["pirateCount"][2] == ("Port", True, (1, 2))
    page.select_account("beta")
    page._restore_shared_policy(common)
    editor = page._form_inputs["pirateCount"]
    assert editor.count.value() == 5 and editor.schedule.isChecked()
    assert editor.day_start.value() == 8 and editor.night_end.value() == 7
    assert "08:00" in editor.schedule_note.text()
    assert editor.convert.isChecked() and editor.convert_amount.value() == 100
    with pytest.raises(ValueError, match="real owned pirate fortress"):
        page._form_config()
    receiving = {**row, "city_id": 202, "missions": list(reversed(row["missions"]))}
    if missing == "city":
        receiving["city_name"] = "Different port"
    elif missing == "mission":
        receiving["missions"] = row["missions"][:1]
    rows = [receiving]
    if missing == "ambiguous":
        rows.append({**receiving, "city_id": 203})
    page.set_pirate_fortresses({"account_id": "gamma", "fortresses": rows})
    with pytest.raises(ValueError, match="real owned pirate fortress"):
        page._form_config()
    page.set_pirate_fortresses({"account_id": "beta", "fortresses": rows})
    if missing:
        assert editor.city.currentIndex() == 0
        assert "missing, ambiguous or ineligible" in editor.note.text()
        with pytest.raises(ValueError, match="real owned pirate fortress"):
            page._form_config()
    else:
        config = page._form_config()
        assert config["piracyCities"] == [{"id": 202}]
        assert config["pirateMissionDayChoice"] == 1 and config["pirateMissionNightChoice"] == 2
        assert config["pirateCount"] == 5
        assert not page.confirm_box.isChecked()
        editor.count.setValue(9)
        page.select_account("gamma")
        page._restore_shared_policy(common)
        assert page._form_inputs["pirateCount"].count.value() == 5
        assert not page.confirm_box.isChecked()


def test_shared_piracy_without_name_matching_never_selects_fortress(page):
    from daedalus.engine_registry import inspect_engine

    page.set_accounts([{"id": aid, "world": "s301-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta")])
    cap = next(c for c in inspect_engine() if c.name == "autoPirate")
    page.set_capabilities([cap.to_dict()], True)
    row = {"city_id": 101, "city_name": "Port", "fortress_level": 1,
           "missions": [{"number": 1, "duration_seconds": 180}]}
    page.set_pirate_fortresses({"account_id": "alpha", "fortresses": [row]})
    editor = page._form_inputs["pirateCount"]
    editor.city.setCurrentIndex(1)
    editor.main_mission.setCurrentIndex(1)
    editor.count.setValue(3)
    page.match_city_names.setChecked(False)
    common = page._shared_policy_values()
    assert len(common["pirateCount"]) == 2
    page.select_account("beta")
    page._restore_shared_policy(common)
    page.set_pirate_fortresses({"account_id": "beta", "fortresses": [{**row, "city_id": 202}]})
    editor = page._form_inputs["pirateCount"]
    assert editor.count.value() == 3
    assert editor.city.currentIndex() == 0
    with pytest.raises(ValueError, match="real owned pirate fortress"):
        page._form_config()

@pytest.mark.parametrize("bounds", [(5, 25), (20, 35)])
def test_shared_listing_price_requires_independent_bounds(page, bounds):
    from daedalus.engine_registry import inspect_engine

    task = "sellResources"
    page.set_accounts([{"id": aid, "world": "s1-en", "player": aid, "enabled": True}
                       for aid in ("alpha", "beta", "gamma")])
    cap = next(c for c in inspect_engine() if c.name == task)
    page.set_capabilities([cap.to_dict()], True)
    page.set_cities("alpha", CITIES)
    page.select_account("alpha")
    page.match_city_names.setChecked(True)
    editor = page._form_inputs["mode"]
    editor.mode.setCurrentIndex(1)
    editor.city_picker.setCurrentIndex(1)
    snapshot = {**MARKET_BASE, "side": "create_offer", "offers": [],
                "price_min": 5, "price_max": 25, "sell_market_capacity": 2000, "currently_on_sale": 100}
    page.set_market_quotes({**snapshot, "account_id": "alpha"})
    editor.price.setValue(17)
    editor.amount.setValue(300)
    policy, names = page._shared_policy_values(), page._capture_city_names()
    assert policy["mode"][0] == "listing_policy"
    assert policy["mode"][2] == (0, 17)
    page.select_account("beta")
    page._restore_shared_policy(policy)
    page._pending_city_mapping = ("beta", task, names)
    page.set_cities("beta", [{**row, "id": row["id"]+900} for row in CITIES])
    editor = page._form_inputs["mode"]
    assert editor.city_picker.currentData() == 1001
    assert editor.amount.value() == 300
    fresh = {**snapshot, "city_id": 1001, "city": {**snapshot["city"], "id": "1001"},
             "price_min": bounds[0], "price_max": bounds[1]}
    page.set_market_quotes({**fresh, "account_id": "alpha"})
    with pytest.raises(ValueError, match="load real market"):
        page._form_config()
    page.set_market_quotes({**fresh, "account_id": "beta"})
    if bounds[0] > 17:
        assert "outside this account's bounds" in editor.description.text()
        with pytest.raises(ValueError, match="outside the market"):
            page._form_config()
        # A changed observation, even with a lower minimum, cannot turn
        # an unresolved price sentinel into a valid decision.
        newer = {**fresh, "price_min": 5}
        page.set_market_quotes({**newer, "account_id": "beta"})
        with pytest.raises(ValueError, match="outside the market"):
            page._form_config()
        editor.price.setValue(22)
        assert page._form_config()["price"] == 22
    else:
        assert page._form_config()["price"] == 17
    assert page._form_config()["city"]["id"] == "1001"
    assert not page.confirm_box.isChecked()
    page.select_account("gamma")
    page._restore_shared_policy(policy)
    assert page._form_inputs["mode"]._shared_listing_price == (0, 17)
