"""Native Fluent task controls; all game mutations require explicit approval.

The page prepares JSON and sends it only to the Daedalus authenticated API,
not Gameforge. The backend and engine independently validate and own the task.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from typing import ClassVar

from PySide6.QtCore import QSignalBlocker, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CardWidget,
    CheckBox,
    ComboBox,
    DoubleSpinBox,
    LineEdit,
    ListWidget,
    Pivot,
    PrimaryPushButton,
    PushButton,
    SearchLineEdit,
    SpinBox,
    SubtitleLabel,
)

from daedalus.account_display import account_player_name, account_player_names
from daedalus.desktop.design_system import FEATURE_ICONS, PageHeading, style_form_input
from daedalus.desktop.native_controls import (
    AcademyResearchEditor,
    BarbarianWavesEditor,
    DonationPoliciesEditor,
    ExternalDestinationEditor,
    IslandMonitorEditor,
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
from daedalus.desktop.pages import _populate, _table
from daedalus.desktop.task_presentation import (
    BATCH_TASKS,
    configuration_summary,
    expert_configuration_needed,
    present_fields,
    task_explanation,
)
from daedalus.native_policy_review import POLICY_TASKS
from daedalus.reviewed_batch import BATCH_REVIEW_TASKS, validated_batch_entries
from daedalus.reviewed_operations import CITY_REVIEW_TASKS as ENGINE_REVIEW_TASKS
from daedalus.reviewed_operations import WORKER_TASKS, validated_worker_draft

CITY_REVIEW_TASKS = ENGINE_REVIEW_TASKS | POLICY_TASKS | {"sendResources", "distributeResources", "loginDaily", "buyResources", "sellResources"}

# Fixed, reviewed display labels. Unknown built-ins get a readable fallback,
# but dispatch always uses the engine's canonical original task name.
_TASK_LABELS = {
    "alertAttacks": "Attack alerts", "alertLowWine": "Low wine alerts",
    "searchForIslandSpaces": "Find island spaces", "tavernManager": "Tavern manager",
    "constructionList": "Construction planner", "research": "Research manager",
    "resourceTransportManager": "Resource transport manager",
    "consolidateResources": "Consolidate resources", "distributeResources": "Distribute resources",
    "fillCityWarehouse": "Fill city warehouse",
    "sendResources": "Send resources", "buyResources": "Buy resources",
    "sellResources": "Sell resources", "donate": "Donate once", "donationBot": "Island donations",
    "trainArmy": "Train army", "attackBarbarians": "Attack barbarians",
    "autoBarbarians": "Barbarian automation", "activateMiracle": "Activate miracle",
    "activateShrine": "Activate shrine", "UpgradeUnits": "Upgrade units",
    "loginDaily": "Daily login", "dumpWorld": "Export world data",
    "vacationMode": "Activate vacation mode",
    "stationArmy": "Station troops or fleet",
    "constructBuilding": "Build new building",
    "reorganizeCityBuildings": "Copy city building layout",
    "modifyProduction": "Production workers", "modifyAcademyWorkers": "Academy scientists",
    "modifyTempleWorkers": "Temple priests",
    "webServer": "IkaBot web server", "autoPirate": "Piracy automation",
}
_CATEGORIES = ("All automations", "Alerts & monitoring", "Resources & trade",
               "City management", "Military & missions", "Advanced")
_TEMPLATE_TASKS = {
    "wine": {"alertLowWine", "tavernManager"},
    "construction": {"constructionList", "research"},
}
_TASK_CATEGORIES = {
    "Alerts & monitoring": {"alertAttacks", "alertLowWine", "searchForIslandSpaces", "testTelegramBot", "testDiscordBot"},
    "Resources & trade": {"fillCityWarehouse", "buyResources", "sellResources", "sendResources",
                          "resourceTransportManager", "consolidateResources",
                          "distributeResources", "donationBot", "donate"},
    "City management": {"constructionList", "tavernManager", "research",
                        "loginDaily", "activateMiracle", "activateShrine",
                        "modifyProduction", "modifyAcademyWorkers", "modifyTempleWorkers", "reorganizeCityBuildings", "constructBuilding"},
    "Military & missions": {"trainArmy", "UpgradeUnits", "attackBarbarians",
                            "autoBarbarians", "autoPirate"},
}


def _friendly_task(name: str) -> str:
    if name in _TASK_LABELS:
        return _TASK_LABELS[name]
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).replace("_", " ").capitalize()


def _category(name: str) -> str:
    return next((category for category, names in _TASK_CATEGORIES.items()
                 if name in names), "Advanced")


class _AutomationActionList(ListWidget):
    """Activate the selected command consistently with a Mac keyboard."""

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.currentItem() is not None:
            self.itemActivated.emit(self.currentItem())
            event.accept()
            return
        super().keyPressEvent(event)


class TasksPage(QWidget):
    refresh_requested = Signal(str)
    preflight_requested = Signal(str, str)
    launch_requested = Signal(str, str, object, str)
    stop_requested = Signal(str, str)
    reconcile_requested = Signal(str, str)
    queue_change_requested = Signal(str, str, str)
    batch_status_requested = Signal(object)
    batch_launch_requested = Signal(object, str, object)
    reviewed_batch_requested = Signal(object)
    cities_requested = Signal(str)
    island_destinations_requested = Signal(str, int, int, str)
    shipment_preview_requested = Signal(str, object, str)
    reward_distribution_preview_requested = Signal(str, str, object, str)
    buildings_requested = Signal(str, int)
    construction_preview_requested = Signal(str, int, object)
    construction_supply_preview_requested = Signal(str, int, object, object)
    donation_preview_requested = Signal(str, object, str)
    worker_preview_requested = Signal(str, str, object, str)
    production_editor_requested = Signal()
    layout_preview_requested = Signal(str, object, str)
    station_preview_requested = Signal(str, object, str)
    training_preview_requested = Signal(str, object, str)
    grind_preview_requested = Signal(str, object, str)
    attack_inventory_requested = Signal(str, int, str)
    attack_preview_requested = Signal(str, object, str)
    vacation_preview_requested = Signal(str, int, str)
    build_options_requested = Signal(str, int, str)
    build_preview_requested = Signal(str, object, str)
    workshop_requested = Signal(str, int)
    trainable_units_requested = Signal(str, int, bool)
    market_quotes_requested = Signal(str, int, int, str)
    academies_requested = Signal(str)
    taverns_requested = Signal(str)
    miracles_requested = Signal(str)
    shrine_requested = Signal(str)
    pirate_fortresses_requested = Signal(str)

    def __init__(self, parent=None, *, workflow: str | None = None, guided_workspace: bool = False) -> None:
        super().__init__(parent)
        if workflow not in {None, "wine", "construction"}:
            raise ValueError("Unsupported native task workflow")
        self._workflow = workflow
        self.shared_production_editor = guided_workspace
        self._guided_workspace = guided_workspace
        self._editor_open = False
        self._template_filter: str | None = None
        self.setObjectName("tasks_page" if workflow is None else f"{workflow}_page")
        self._account_ids: list[str] = []
        self._task_names: list[str] = []
        self._all_task_names: list[str] = []
        self._dispatch_enabled = False
        self._prereq_ready: bool | None = None
        self._selection_generation = 0
        self._approval_revision = 0
        self._confirming_launch = False
        self._unresolved = False
        self._queue_positions: dict[str, tuple[int, int, str]] = {}
        self._config_fields_by_task: dict[str, list[dict[str, object]]] = {}
        self._catalog_operations: list[dict[str, object]] = []
        self._form_inputs: dict[str, QWidget] = {}
        self._form_dirty = False
        self._reviewed = False
        self._pending_launch = False
        self._review_queue = {}
        self._shared_batch_policy = None
        self._shared_city_names = {}
        self._shared_building_targets = None
        self._pending_building_mapping = None
        self._pending_new_building = None
        self._build_option_rows = []
        self._pending_city_mapping = None
        self._pending_compound_target = None
        self._unmatched_city_fields = set()
        self._construction_ticket = None
        self._bulk_account_ids: list[str] = []
        self._bulk_explicit = False
        self._command_scopes: dict[str, list[str] | None] = {}
        self._scope_task: str | None = None
        self._account_metadata: list[dict[str, object]] = []
        self._all_account_metadata: list[dict[str, object]] = []
        self._account_names: dict[str, str] = {}
        self._status_account_ids: list[str] = []
        self._status_selected_ids: list[str] | None = None
        # Authenticated, account-bound read-only city options; never invent IDs.
        self._cities_by_account: dict[str, list[dict[str, object]]] = {}
        self._buildings_scope: tuple[str, int] | None = None
        self._construction_prepared: dict[str, object] | None = None
        self._construction_preview_ready = False
        self._pending_preview_key: tuple[object, ...] | None = None
        self._city_review_nonce: str | None = None
        self._city_review_plan: dict[str, object] | None = None
        self._city_review_expires = 0.0
        self._building_rows: list[dict[str, object]] = []
        self._building_order: list[int] = []

        # Large native forms must scroll instead of clipping at 900x650.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 4, 16, 8)
        outer.setSpacing(4)
        scroll = QScrollArea(self)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidgetResizable(True)
        content = QWidget(scroll)
        scroll.setWidget(content)
        self.pivot = Pivot(self)
        self.pivot.setAccessibleName("Automation workspace sections")
        self.stack = QStackedWidget(self)
        outer.addWidget(self.pivot)
        outer.addWidget(self.stack, 1)
        # A single vertical scroller owns the guided fields. Keep the exact
        # approval/launch actions visible in a compact, keyboard-reachable
        # footer instead of burying them beneath large live-data tables.
        configure_root = QWidget(self.stack)
        workspace_layout = QHBoxLayout(configure_root)
        workspace_layout.setContentsMargins(0, 0, 0, 0)
        workspace_layout.setSpacing(12)
        self.chooser_panel = QWidget(configure_root)
        self.chooser_panel.setMaximumWidth(320)
        chooser_layout = QVBoxLayout(self.chooser_panel)
        chooser_layout.setContentsMargins(4, 8, 4, 8)
        chooser_layout.setSpacing(8)
        workspace_layout.addWidget(self.chooser_panel)
        self.chooser_panel.hide()
        self.editor_panel = QWidget(configure_root)
        workspace_layout.addWidget(self.editor_panel, 1)
        configure_layout = QVBoxLayout(self.editor_panel)
        configure_layout.setContentsMargins(0, 0, 0, 0)
        configure_layout.setSpacing(0)
        configure_layout.addWidget(scroll, 1)
        self.stack.addWidget(configure_root)
        self.pivot.addItem(
            routeKey="configure", text="Configure",
            onClick=lambda: self._show_section(0),
        )
        layout = QVBoxLayout(content)
        layout.setContentsMargins(4, 8, 4, 8)
        layout.setSpacing(7)
        title = (
            "Wine automation" if workflow == "wine" else
            "Construction automation" if workflow == "construction" else
            "Automations"
        )
        self.command_heading = PageHeading(title, "Choose an action, select its accounts, then review and start.")
        layout.addWidget(self.command_heading)
        self.status_label = CaptionLabel(
            "Connect to your backend to configure an automation."
        )
        layout.addWidget(self.status_label)

        template_row = QHBoxLayout()
        self.wine_template_button = PushButton("Wine", icon=FEATURE_ICONS["wine"])
        self.wine_template_button.setToolTip("Find tavern and low-wine automations")
        self.wine_template_button.clicked.connect(lambda: self.select_workflow("wine"))
        template_row.addWidget(self.wine_template_button)
        self.construction_template_button = PushButton(
            "Construction", icon=FEATURE_ICONS["construction"]
        )
        self.construction_template_button.setToolTip(
            "Find construction and research automations"
        )
        self.construction_template_button.clicked.connect(
            lambda: self.select_workflow("construction")
        )
        template_row.addWidget(self.construction_template_button)
        self.all_templates_button = PushButton("All automations")
        self.all_templates_button.clicked.connect(lambda: self.select_workflow("all"))
        template_row.addWidget(self.all_templates_button)
        self.catalog_button = PushButton("Explore catalog…", icon=FEATURE_ICONS["catalog"])
        self.catalog_button.clicked.connect(self._open_catalog)
        template_row.addWidget(self.catalog_button)
        template_row.addStretch(1)
        if workflow is None:
            # Category tabs below replace the duplicated template toolbar.
            pass
        else:
            for button in (
                self.wine_template_button, self.construction_template_button,
                self.all_templates_button, self.catalog_button,
            ):
                button.setParent(self)
                button.hide()

        account_row = QHBoxLayout()
        self.account_label = BodyLabel("Edit account")
        account_row.addWidget(self.account_label)
        self.account_combo = ComboBox()
        self.account_combo.setAccessibleName("Player account for automation")
        self.account_combo.currentIndexChanged.connect(self._account_changed)
        account_row.addWidget(self.account_combo, 1)
        self.only_account_label = BodyLabel("")
        self.only_account_label.hide()
        account_row.addWidget(self.only_account_label, 1)
        self.refresh_button = PushButton("Refresh")
        self.refresh_button.clicked.connect(self._refresh)
        account_row.addWidget(self.refresh_button)

        scope_row = QHBoxLayout()
        self.choose_bulk_button = PushButton("Choose accounts…")
        self.choose_bulk_button.setAccessibleName("Choose accounts for automation actions")
        self.choose_bulk_button.clicked.connect(self._choose_bulk_accounts)
        account_row.addWidget(self.choose_bulk_button)
        self.command_scope_row = account_row
        self.view_all_button = PushButton("View all task statuses")
        self.view_all_button.setToolTip("Read-only task status for every configured account, including disabled accounts")
        self.view_all_button.clicked.connect(self._refresh_all)
        scope_row.addWidget(self.view_all_button)
        self.view_selected_button = PushButton("Refresh selected")
        self.view_selected_button.clicked.connect(self._refresh_selected)
        scope_row.addWidget(self.view_selected_button)
        self.overview_choose_button = PushButton("Choose accounts…")
        self.overview_choose_button.clicked.connect(self._choose_status_accounts)
        scope_row.addWidget(self.overview_choose_button)
        scope_row.addStretch(1)


        self.category_combo = ComboBox(self)
        self.category_combo.hide()
        self.category_combo.addItems(list(_CATEGORIES))
        self.category_combo.currentIndexChanged.connect(self._filter_tasks)
        self.group_tabs = Pivot(self)
        self.group_tabs.setAccessibleName("Automation categories")
        for index, category in enumerate(("All", "Alerts", "Resources", "Cities", "Military", "Advanced")):
            self.group_tabs.addItem(
                routeKey=f"group-{index}", text=category,
                onClick=lambda _checked=False, index=index: self.category_combo.setCurrentIndex(index),
            )
        self.group_tabs.setCurrentItem("group-0")
        if guided_workspace:
            self.group_tabs.hide()
            chooser_layout.addWidget(SubtitleLabel("Choose an automation"))
            self.category_combo.setAccessibleName("Automation category")
            chooser_layout.addWidget(self.category_combo)
            self.category_combo.show()
        else:
            layout.addWidget(self.group_tabs)
        filter_row = QHBoxLayout()
        self.search_input = SearchLineEdit()
        self.search_input.setPlaceholderText("Search automations")
        self.search_input.textChanged.connect(self._filter_tasks)
        filter_row.addWidget(self.search_input, 1)

        # Discover is a task gallery, not an unlabelled engine-name dropdown.
        # These are read-only selection cards; only the separate, reviewed
        # Start action can contact the backend with a game mutation.
        self.browse_button = PushButton("Browse actions ▾")
        self.browse_button.setToolTip("Show or hide available automation choices")
        self._gallery_open = False
        self.browse_button.clicked.connect(self._toggle_gallery)
        filter_row.addWidget(self.browse_button)
        self.action_list = _AutomationActionList(self.chooser_panel)
        self.action_list.setAccessibleName("Available automation commands")
        self.action_list.setWordWrap(False)
        self.action_list.setSpacing(2)
        self.action_list.itemActivated.connect(self._open_action_item)
        self.action_list.itemClicked.connect(self._open_action_item)
        self.action_count = CaptionLabel("")
        self.action_count.setWordWrap(True)
        if guided_workspace:
            chooser_layout.addLayout(filter_row)
            self.browse_button.hide()
            chooser_layout.addWidget(self.action_list, 1)
            chooser_layout.addWidget(self.action_count)
        else:
            layout.addLayout(filter_row)
        self.discovery_scroll = QScrollArea(self)
        self.discovery_scroll.setWidgetResizable(True)
        self.discovery_scroll.setFrameShape(QScrollArea.NoFrame)
        self.discovery_scroll.setMinimumHeight(100)
        self.discovery_scroll.setMaximumHeight(185)
        self.discovery_container = QWidget(self.discovery_scroll)
        self.discovery_layout = QGridLayout(self.discovery_container)
        self.discovery_layout.setContentsMargins(2, 2, 10, 2)
        self.discovery_layout.setSpacing(10)
        self.discovery_scroll.setWidget(self.discovery_container)
        layout.addWidget(self.discovery_scroll)
        self.discovery_note = CaptionLabel("")
        self.discovery_note.setWordWrap(True)
        self.discovery_note.hide()
        self.discovery_scroll.hide()
        layout.addWidget(self.discovery_note)

        task_row = QHBoxLayout()
        self.action_label = BodyLabel("Action")
        task_row.addWidget(self.action_label)
        self.task_combo = ComboBox()
        task_row.addWidget(self.task_combo, 1)
        layout.addLayout(task_row)
        self.editor_back = PushButton("‹ All automations")
        self.editor_back.setAccessibleName("Back to automation list")
        self.editor_back.clicked.connect(self.show_action_chooser)
        layout.addWidget(self.editor_back)
        self.editor_back.hide()
        if guided_workspace:
            self.action_label.hide()
            self.task_combo.hide()
        layout.addLayout(self.command_scope_row)
        self.task_description = CaptionLabel(
            "Choose an automation. The game engine checks all parameters before launch."
        )
        self.task_description.setWordWrap(True)
        layout.addWidget(self.task_description)
        self.task_description.hide()
        self.production_editor_button = PrimaryPushButton("Configure resource workers…")
        self.production_editor_button.clicked.connect(self.production_editor_requested.emit)
        self.production_editor_button.hide()
        layout.addWidget(self.production_editor_button)
        self.expert_note = CaptionLabel("")
        self.expert_note.setWordWrap(True)
        self.expert_note.hide()
        layout.addWidget(self.expert_note)
        self.prerequisite_label = CaptionLabel("Select an automation to check readiness.")
        self.prerequisite_label.setWordWrap(True)
        layout.addWidget(self.prerequisite_label)
        self.parameter_heading = SubtitleLabel("Settings")
        layout.addWidget(self.parameter_heading)

        self.parameter_scroll = QScrollArea()
        self.parameter_scroll.setWidgetResizable(True)
        self.parameter_scroll.setFrameShape(QScrollArea.NoFrame)
        self.parameter_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.parameter_scroll.setMinimumHeight(72)
        self.parameter_scroll.setMaximumHeight(3200)
        self.parameter_container = QWidget()
        self.parameter_layout = QFormLayout(self.parameter_container)
        self.parameter_layout.setContentsMargins(0, 0, 4, 0)
        self.parameter_layout.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.parameter_layout.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.parameter_scroll.setWidget(self.parameter_container)
        layout.addWidget(self.parameter_scroll)
        # Source-backed construction inventory: never a fabricated plan.
        self.building_header = SubtitleLabel("Buildings in this city")
        layout.addWidget(self.building_header)
        self.building_table = _table([
            "Choose", "Building", "Slot", "Current level", "Target level", "Status", "Order"
        ])
        self.building_table.setAccessibleName("Read-only verified city building levels and draft targets")
        self.building_table.setMinimumHeight(180)
        self.building_table.setMaximumHeight(320)
        self.building_table.itemChanged.connect(self._building_choice_changed)
        self.building_table.currentCellChanged.connect(self._update_building_order_controls)
        layout.addWidget(self.building_table)
        self.building_order_panel = QWidget()
        order_layout = QHBoxLayout(self.building_order_panel)
        order_layout.setContentsMargins(0, 0, 0, 0)
        self.building_up = PushButton("Move earlier")
        self.building_down = PushButton("Move later")
        self.building_up.setAccessibleName("Move selected building earlier in construction queue")
        self.building_down.setAccessibleName("Move selected building later in construction queue")
        self.building_up.clicked.connect(lambda: self._move_building(-1))
        self.building_down.clicked.connect(lambda: self._move_building(1))
        order_layout.addWidget(self.building_up)
        order_layout.addWidget(self.building_down)
        order_layout.addStretch(1)
        self.building_up.setEnabled(False)
        self.building_down.setEnabled(False)
        layout.addWidget(self.building_order_panel)
        self.building_order_panel.hide()
        self.construction_supply_panel = QWidget()
        supply_layout = QVBoxLayout(self.construction_supply_panel)
        supply_layout.setContentsMargins(0, 0, 0, 0)
        supply_layout.addWidget(QLabel("Construction supply (optional)"))
        self.construction_suppliers = QListWidget()
        self.construction_suppliers.setAccessibleName("Owned construction supplier cities")
        self.construction_suppliers.setMaximumHeight(115)
        self.construction_suppliers.itemChanged.connect(self._mark_form_dirty)
        supply_layout.addWidget(self.construction_suppliers)
        self.construction_supply_mode = ComboBox()
        self.construction_supply_mode.addItems(["Self-funded construction", "Send supplies and build", "Send supplies only"])
        self.construction_supply_mode.currentIndexChanged.connect(self._mark_form_dirty)
        supply_layout.addWidget(self.construction_supply_mode)
        self.construction_freighters = CheckBox("Use freighters")
        self.construction_round_up = CheckBox("Round up shipment amounts")
        for checkbox in (self.construction_freighters, self.construction_round_up):
            checkbox.stateChanged.connect(self._mark_form_dirty)
            supply_layout.addWidget(checkbox)
        layout.addWidget(self.construction_supply_panel)
        self.construction_supply_panel.hide()
        self.construction_preview_button = PushButton("Calculate actual upgrade costs & queue…")
        self.construction_preview_button.clicked.connect(self._request_native_preview)
        self.construction_preview_button.setAccessibleDescription(
            "Only reads IkaBot game information. Does not upgrade or ship anything."
        )
        layout.addWidget(self.construction_preview_button)
        self.building_note = CaptionLabel(
            "Choose a city to inspect its actual buildings. Upgrade targets are drafts; "
            "starting requires an upstream-validated construction plan, not raw values."
        )
        self.building_note.setWordWrap(True)
        layout.addWidget(self.building_note)
        self.layout_moves = _table(["Step", "Building", "From slot", "To slot", "Displaced building"])
        self.layout_moves.setAccessibleName("Verified layout swaps in execution order")
        self.layout_moves.setMinimumHeight(145)
        self.layout_moves.setMaximumHeight(260)
        self.layout_moves.hide()
        layout.addWidget(self.layout_moves)
        self.layout_slots = _table(["Slot", "Current city", "Template city", "Projected city", "Status"])
        self.layout_slots.setAccessibleName("Verified current, template and projected building slots")
        self.layout_slots.setMinimumHeight(180)
        self.layout_slots.setMaximumHeight(360)
        self.layout_slots.hide()
        layout.addWidget(self.layout_slots)
        layout.addStretch(1)
        self.building_header.hide()
        self.building_table.hide()
        self.building_note.hide()
        self.construction_preview_button.hide()
        self.task_combo.currentIndexChanged.connect(self._selected_task_changed)

        launch_row = QHBoxLayout()
        self.confirm_box = CheckBox("I approve starting this automation")
        self.confirm_box.stateChanged.connect(self._approval_changed)
        launch_row.addWidget(self.confirm_box)
        launch_row.addStretch(1)
        self.start_button = PrimaryPushButton("Review and start…")
        self.start_button.setAccessibleDescription(
            "Review the account, task, and settings in a separate confirmation dialog."
        )
        self.start_button.clicked.connect(self._start)
        launch_row.addWidget(self.start_button)
        self.queue_review_button = PushButton("Add to batch")
        self.queue_review_button.setToolTip("Add this independently reviewed account to the launch batch")
        self.queue_review_button.clicked.connect(self._queue_review)
        launch_row.addWidget(self.queue_review_button)
        self.configure_footer = CardWidget(configure_root)
        self.configure_footer.setAccessibleName("Review and launch automation")
        footer_layout = QVBoxLayout(self.configure_footer)
        footer_layout.setContentsMargins(16, 9, 16, 9)
        footer_layout.setSpacing(5)
        self.validation_note = CaptionLabel("")
        self.validation_note.setWordWrap(True)
        self.validation_note.setAccessibleName("Automation settings validation")
        self.validation_note.hide()
        footer_layout.addWidget(self.validation_note)
        footer_layout.addLayout(launch_row)

        batch_row = QHBoxLayout()
        self.bulk_note = CaptionLabel(
            "Multi-account actions require a separate review. Each selected account is "
            "checked independently; dispatch stops if any account is not ready."
        )
        self.bulk_note.setWordWrap(True)
        batch_row.addStretch(1)
        self.start_selected_button = PushButton("Start for selected…")
        self.start_selected_button.setToolTip(
            "Review all chosen accounts and run a distinct authorized task request per account"
        )
        self.start_selected_button.clicked.connect(self._start_selected)
        batch_row.addWidget(self.start_selected_button)
        footer_layout.addLayout(batch_row)
        footer_layout.addWidget(self.bulk_note)
        self.match_city_names = CheckBox("Suggest matching owned city names")
        self.match_city_names.setToolTip("Resolve named targets in each account’s verified inventory; review or override each suggestion. Missing or duplicate names require manual selection. Never copy account-specific IDs.")
        self.match_city_names.hide()
        footer_layout.addWidget(self.match_city_names)
        configure_layout.addWidget(self.configure_footer)
        if guided_workspace:
            footer_layout.insertWidget(0, self.construction_preview_button)

        running_panel = QWidget(self.stack)
        layout = QVBoxLayout(running_panel)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(14)
        self.stack.addWidget(running_panel)
        self.pivot.addItem(
            routeKey="running", text="Running",
            onClick=lambda: self._show_section(1),
        )
        layout.addWidget(SubtitleLabel("Running automations"))
        running_scope = QHBoxLayout()
        running_scope.addWidget(BodyLabel("Selected account"))
        self.running_account_combo = ComboBox()
        self.running_account_combo.setAccessibleName("Account for running automations")
        self.running_account_combo.currentIndexChanged.connect(
            self.account_combo.setCurrentIndex
        )
        running_scope.addWidget(self.running_account_combo, 1)
        self.running_all_button = PushButton("All account statuses")
        self.running_all_button.clicked.connect(self._refresh_all)
        running_scope.addWidget(self.running_all_button)
        self.running_refresh_button = PushButton("Refresh")
        self.running_refresh_button.clicked.connect(self._refresh)
        running_scope.addWidget(self.running_refresh_button)
        layout.addLayout(running_scope)
        self.task_table = _table(["Automation", "Status", "Started", "Scope"])
        self.task_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.task_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.task_table.setColumnWidth(2, 180)
        self.task_table.setColumnWidth(3, 140)
        self.task_table.setAccessibleName("Daedalus-managed automations for the chosen account")
        self.task_table.itemSelectionChanged.connect(self._set_controls)
        layout.addWidget(self.task_table, 2)

        stop_row = QHBoxLayout()
        self.stop_button = PushButton("Stop selected task")
        self.stop_button.clicked.connect(self._stop)
        stop_row.addWidget(self.stop_button)
        self.running_details_button = PushButton("Task details…")
        self.running_details_button.clicked.connect(self._show_running_details)
        stop_row.addWidget(self.running_details_button)
        stop_row.addStretch(1)
        layout.addLayout(stop_row)

        history_panel = QWidget(self.stack)
        layout = QVBoxLayout(history_panel)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(14)
        self.stack.addWidget(history_panel)
        self.pivot.addItem(
            routeKey="history", text="History",
            onClick=lambda: self._show_section(2),
        )
        layout.addWidget(SubtitleLabel("Request history & recovery"))
        history_scope = QHBoxLayout()
        history_scope.addWidget(BodyLabel("Selected account"))
        self.history_account_combo = ComboBox()
        self.history_account_combo.setAccessibleName("Account for request history")
        self.history_account_combo.currentIndexChanged.connect(
            self.account_combo.setCurrentIndex
        )
        history_scope.addWidget(self.history_account_combo, 1)
        self.history_all_button = PushButton("All account statuses")
        self.history_all_button.clicked.connect(self._refresh_all)
        history_scope.addWidget(self.history_all_button)
        self.history_refresh_button = PushButton("Refresh")
        self.history_refresh_button.clicked.connect(self._refresh)
        history_scope.addWidget(self.history_refresh_button)
        layout.addLayout(history_scope)
        self.request_table = _table(["Automation", "Status", "Managed task", "Review"])
        self.request_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.request_table.setColumnWidth(1, 140)
        self.request_table.setColumnWidth(2, 140)
        self.request_table.setColumnWidth(3, 175)
        self.request_table.setAccessibleName("Account-scoped automation request history")
        self.request_table.itemSelectionChanged.connect(self._set_controls)
        layout.addWidget(self.request_table, 1)
        self.request_details_button = PushButton("Request details…")
        self.request_details_button.clicked.connect(self._show_request_details)
        history_actions = QHBoxLayout()
        history_actions.addWidget(self.request_details_button)
        self.reconcile_button = PushButton("Acknowledge manually verified request…")
        self.reconcile_button.setToolTip(
            "Only use after checking engine and game state to resolve an uncertain launch"
        )
        self.reconcile_button.clicked.connect(self._reconcile)
        history_actions.addWidget(self.reconcile_button)
        self.cancel_queued_button = PushButton("Cancel queued")
        self.queue_up_button = PushButton("Queue up")
        self.queue_down_button = PushButton("Queue down")
        for button, action in ((self.cancel_queued_button, "cancel"),
                               (self.queue_up_button, "up"), (self.queue_down_button, "down")):
            button.clicked.connect(lambda _checked=False, a=action: self._change_queue(a))
            history_actions.addWidget(button)
        history_actions.addStretch(1)
        layout.addLayout(history_actions)

        multi_panel = QWidget(self.stack)
        layout = QVBoxLayout(multi_panel)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(14)
        self.stack.addWidget(multi_panel)
        self.pivot.addItem(
            routeKey="accounts", text="All accounts",
            onClick=lambda: self._show_section(3),
        )
        layout.addWidget(SubtitleLabel("Multi-account task overview"))
        self.multi_summary = CaptionLabel(
            "View all accounts or selected accounts to see their task status side by side."
        )
        self.multi_summary.setWordWrap(True)
        layout.addLayout(scope_row)
        layout.addWidget(self.multi_summary)
        self.multi_table = _table(["Account", "Running tasks", "Needs review", "Status"])
        self.multi_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for column in (1, 2):
            self.multi_table.setColumnWidth(column, 120)
        self.multi_table.setColumnWidth(3, 160)
        layout.addWidget(self.multi_table, 1)
        self._batch_history = []
        self.batch_receipt_heading = SubtitleLabel("Batch receipts · this device")
        self.batch_receipt_heading.hide()
        layout.addWidget(self.batch_receipt_heading)
        self.batch_history_picker = ComboBox()
        self.batch_history_picker.setAccessibleName("Previously confirmed batches")
        self.batch_history_picker.currentIndexChanged.connect(self._show_history_receipts)
        self.batch_history_picker.hide()
        layout.addWidget(self.batch_history_picker)
        self.batch_receipt_summary = CaptionLabel("")
        self.batch_receipt_summary.setWordWrap(True)
        self.batch_receipt_summary.hide()
        layout.addWidget(self.batch_receipt_summary)
        self.batch_receipt_table = _table(["Account", "Dispatch status", "Detail"])
        self.batch_receipt_table.setAccessibleName("Independent account launch receipts")
        self.batch_receipt_table.hide()
        layout.addWidget(self.batch_receipt_table, 1)
        layout.addWidget(SubtitleLabel("Independently reviewed account batch"))
        self.review_queue_note = CaptionLabel("Configure and approve each account separately, then add its review. Tickets expire after two minutes.")
        self.review_queue_note.setWordWrap(True)
        layout.addWidget(self.review_queue_note)
        self.review_queue_table = _table(["Account", "Operation", "Reviewed settings"])
        self.review_queue_table.setMinimumHeight(110)
        layout.addWidget(self.review_queue_table, 1)
        queue_actions = QHBoxLayout()
        self.review_queue_edit = PushButton("Revise selected review")
        self.review_queue_edit.setAccessibleName("Reopen selected account for independent review")
        self.review_queue_edit.clicked.connect(self._revise_review)
        self.review_queue_table.itemSelectionChanged.connect(self._update_review_queue_controls)
        self.review_queue_remove = PushButton("Remove selected review")
        self.review_queue_remove.clicked.connect(self._remove_review)
        self.review_queue_clear = PushButton("Clear reviews")
        self.review_queue_clear.clicked.connect(self._clear_review_queue)
        self.review_queue_start = PrimaryPushButton("Review and start batch…")
        self.review_queue_start.clicked.connect(self._start_reviewed_batch)
        for button in (self.review_queue_edit, self.review_queue_remove, self.review_queue_clear, self.review_queue_start):
            queue_actions.addWidget(button)
        layout.addLayout(queue_actions)

        # The capability catalog belongs to this same workspace. It is not
        # a separate operations window with a second selection lifecycle.
        from daedalus.desktop.pages import OperationsPage

        self.catalog_panel = OperationsPage(self.stack)
        self.stack.addWidget(self.catalog_panel)
        self.pivot.addItem(
            routeKey="catalog", text="Catalog",
            onClick=lambda: self._show_section(4),
        )
        self.catalog_panel.configure_requested.connect(self.select_task)
        self._show_section(0)
        self._set_controls()
        self._update_workspace_layout()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_workspace_layout()

    def _update_workspace_layout(self):
        if not getattr(self, "_guided_workspace", False) or not hasattr(self, "editor_back"):
            return
        wide = self.width() >= 950
        self.chooser_panel.setMaximumWidth(310 if wide else 16777215)
        self.chooser_panel.setVisible(wide or not self._editor_open)
        self.editor_panel.setVisible(wide or self._editor_open)
        self.editor_back.setVisible(not wide and self._editor_open)

    def show_action_chooser(self):
        self._editor_open = False
        self._update_workspace_layout()
        self.search_input.setFocus()

    def _open_action_item(self, item):
        name = item.data(Qt.UserRole)
        if name not in self._task_names:
            return
        if self.selected_task_name() != name:
            self.task_combo.setCurrentIndex(self._task_names.index(name))
        self._editor_open = True
        self._update_workspace_layout()
        self._show_section(0)

    def _toggle_gallery(self) -> None:
        self._gallery_open = not self._gallery_open
        self.discovery_scroll.setVisible(self._gallery_open and bool(self._task_names))
        self.discovery_note.setVisible(self._gallery_open)
        self.browse_button.setText(
            "Hide actions" if self._gallery_open
            else "Browse actions ▾"
        )

    def _show_section(self, index: int) -> None:
        """Fluent pivot for discover/configure, running, history and multi-account views."""
        keys = ("configure", "running", "history", "accounts", "catalog")
        if not 0 <= index < len(keys):
            raise ValueError("Unknown automation section")
        self.stack.setCurrentIndex(index)
        self.pivot.setCurrentItem(keys[index])

    def selected_account_id(self) -> str | None:
        idx = self.account_combo.currentIndex()
        return self._account_ids[idx] if 0 <= idx < len(self._account_ids) else None

    def reset_backend_context(self) -> None:
        """Discard account IDs, task drafts and reviews after backend origin changes."""
        self._selection_generation += 1
        self._clear_review_queue()
        self._pending_launch = False
        self._prereq_ready = None
        self._unresolved = False
        self._bulk_account_ids.clear()
        self._bulk_explicit = False
        self._command_scopes.clear()
        self._scope_task = None
        self._status_selected_ids = None
        self._template_filter = None
        self.set_accounts([])
        self.set_capabilities([], False)
        self.multi_table.setRowCount(0)
        self.set_batch_history([])
        self.multi_summary.setText(
            "Connect to view authoritative task status for configured accounts."
        )
        self._show_section(0)

    def set_accounts(self, accounts: list[dict[str, object]]) -> None:
        self._clear_review_queue()
        previous = self.selected_account_id()
        # Read-only "All accounts" includes disabled accounts; only enabled
        # accounts can be offered as candidates for task mutation.
        self._all_account_metadata = [
            dict(a) for a in accounts
            if isinstance(a.get("id"), str) and a["id"]
        ]
        self._status_account_ids = [str(a["id"]) for a in self._all_account_metadata]
        if self._status_selected_ids is not None:
            self._status_selected_ids = [aid for aid in self._status_selected_ids if aid in self._status_account_ids]
        self._account_names = account_player_names(self._all_account_metadata)
        # A metadata refresh may represent a changed session, so discard city caches.
        self._cities_by_account.clear()
        self._buildings_scope = None
        self._building_rows = []
        self._building_order.clear()
        self._construction_ticket = None
        self._construction_prepared = None
        self._construction_preview_ready = False
        self._pending_preview_key = None
        self.building_table.setRowCount(0)
        self._update_building_order_controls()
        self._account_metadata = [
            a for a in self._all_account_metadata if a.get("enabled") is True
        ]
        self._account_ids = [str(a["id"]) for a in self._account_metadata]
        self._bulk_account_ids = [
            aid for aid in self._bulk_account_ids if aid in self._status_account_ids
        ]
        if self.shared_production_editor:
            self._command_scopes = {task: None if ids is None else [aid for aid in ids if aid in self._status_account_ids]
                                    for task, ids in self._command_scopes.items()}
        self.account_combo.blockSignals(True)
        try:
            self.account_combo.clear()
            for aid in self._account_ids:
                self.account_combo.addItem(self._account_names[aid])
            if previous in self._account_ids:
                self.account_combo.setCurrentIndex(self._account_ids.index(previous))
        finally:
            self.account_combo.blockSignals(False)
        if not self._bulk_explicit:
            self._bulk_account_ids = list(self._account_ids)
        for combo in (self.running_account_combo, self.history_account_combo):
            with QSignalBlocker(combo):
                combo.clear()
                for aid in self._account_ids:
                    combo.addItem(self._account_names[aid])
                combo.setCurrentIndex(self.account_combo.currentIndex())
        self.account_combo.setVisible(len(self._account_ids) != 1)
        self.only_account_label.setVisible(len(self._account_ids) == 1)
        self.only_account_label.setText(self._account_names[self._account_ids[0]] if len(self._account_ids) == 1 else "")
        self._update_bulk_buttons()
        self._account_changed()

    def select_account(self, account_id: str) -> None:
        if account_id in self._account_ids:
            index = self._account_ids.index(account_id)
            if self.account_combo.currentIndex() != index:
                self.account_combo.setCurrentIndex(index)

    def selected_task_name(self) -> str | None:
        index = self.task_combo.currentIndex()
        return self._task_names[index] if 0 <= index < len(self._task_names) else None

    def select_task(self, task_name: str) -> bool:
        if task_name not in self._all_task_names:
            return False
        self._template_filter = None
        self.category_combo.setCurrentIndex(0)
        self.search_input.clear()
        self._filter_tasks(force=True)
        self.task_combo.setCurrentIndex(self._task_names.index(task_name))
        self._editor_open = True
        self._update_workspace_layout()
        self._show_section(0)
        return True

    def select_workflow(self, workflow: str) -> None:
        self._show_section(0)
        self._invalidate_review()
        if workflow not in {"all", "wine", "construction"}:
            raise ValueError("Unsupported automation template")
        self._template_filter = None if workflow == "all" else workflow
        self.category_combo.setCurrentIndex(0)
        self.search_input.clear()
        self._filter_tasks()

    def _open_catalog(self) -> None:
        """Show interactive-only and dispatchable operations in the same workspace."""
        self._show_section(4)

    def _account_changed(self, *_args: object) -> None:
        for combo in (self.running_account_combo, self.history_account_combo):
            with QSignalBlocker(combo):
                combo.setCurrentIndex(self.account_combo.currentIndex())
        self._clear()
        self._invalidate_review()
        self._selected_task_changed()

    def _populate_city_picker(self, widget: ComboBox, *, optional: bool = False) -> None:
        cities = self._cities_by_account.get(self.selected_account_id() or "", [])
        with QSignalBlocker(widget):
            widget.clear()
            widget.addItem(
                ("Skip optional reward" if optional else "Choose a city…")
                if cities else "Cities unavailable — refresh to load"
            )
            for city in cities:
                suffix = str(city.get("coords") or "")
                widget.addItem(f"{city['name']} ({suffix})" if suffix else str(city["name"]))
            # Never silently choose a city for a state-changing task.
            widget.setCurrentIndex(0)

    def _populate_city_list(self, widget: QListWidget) -> None:
        cities = self._cities_by_account.get(self.selected_account_id() or "", [])
        with QSignalBlocker(widget):
            widget.clear()
            for city in cities:
                name = str(city["name"])
                coords = str(city.get("coords") or "")
                entry = QListWidgetItem(f"{name} ({coords})" if coords else name)
                entry.setData(Qt.UserRole, city["id"])
                entry.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                entry.setCheckState(Qt.Unchecked)
                widget.addItem(entry)
        widget.setToolTip(
            ("Choose every intended source; empty selection is not allowed in selected-source mode."
             if widget.property("explicit_source_scope") else "Leave every city unchecked to use engine defaults") if cities else
            "City list unavailable — connect the account and refresh"
        )

    def _refresh_city_list(self, key: str, widget: QListWidget) -> None:
        selected = {widget.item(i).data(Qt.UserRole) for i in range(widget.count())
                    if widget.item(i).checkState() == Qt.Checked}
        self._populate_city_list(widget)
        if not self._guided_workspace or not selected:
            return
        available = {widget.item(i).data(Qt.UserRole) for i in range(widget.count())}
        if not selected <= available:
            self._unmatched_city_fields.add(key)
            return
        with QSignalBlocker(widget):
            for i in range(widget.count()):
                item = widget.item(i)
                item.setCheckState(Qt.Checked if item.data(Qt.UserRole) in selected else Qt.Unchecked)

    def _populate_island_list(self, widget: QListWidget) -> None:
        cities = self._cities_by_account.get(self.selected_account_id() or "", [])
        seen: set[str] = set()
        with QSignalBlocker(widget):
            widget.clear()
            for city in cities:
                coords = str(city.get("coords") or "").strip()
                if not re.fullmatch(r"\d{1,3}:\d{1,3}", coords) or coords in seen:
                    continue
                seen.add(coords)
                entry = QListWidgetItem(f"{coords} · {city['name']}")
                entry.setData(Qt.UserRole, coords)
                entry.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                entry.setCheckState(Qt.Unchecked)
                widget.addItem(entry)

    def _lookup_destinations(self, x, y, nonce):
        account = self.selected_account_id()
        if account and self.selected_task_name() in {"sendResources","resourceTransportManager","searchForIslandSpaces"}:
            self.island_destinations_requested.emit(account, x, y, nonce)

    def set_island_destinations(self, result, nonce):
        if result.get("account_id") != self.selected_account_id() or self.selected_task_name() not in {"sendResources","resourceTransportManager","searchForIslandSpaces"}:
            return
        editor = self._form_inputs.get("routes") or self._form_inputs.get("destination_city") or self._form_inputs.get("islandList")
        if isinstance(editor, (ShipmentRoutesEditor,ExternalDestinationEditor,IslandMonitorEditor)):
            editor.set_external(result, nonce)

    def set_island_destinations_unavailable(self, account, nonce):
        if account == self.selected_account_id() and self.selected_task_name() in {"sendResources","resourceTransportManager","searchForIslandSpaces"}:
            editor = self._form_inputs.get("routes") or self._form_inputs.get("destination_city") or self._form_inputs.get("islandList")
            if isinstance(editor, (ShipmentRoutesEditor,ExternalDestinationEditor,IslandMonitorEditor)):
                editor.lookup_failed(nonce)

    def set_cities(self, account_id: str, cities: list[dict[str, object]]) -> None:
        if account_id not in self._account_ids:
            return
        verified = []
        for city in cities[:500]:
            if (isinstance(city, dict) and type(city.get("id")) is int
                    and city["id"] > 0 and isinstance(city.get("name"), str)
                    and city["name"]):
                verified.append({
                    "id": city["id"], "name": city["name"][:120],
                    "coords": str(city.get("coords") or "")[:40],
                })
        self._cities_by_account[account_id] = verified
        if account_id == self.selected_account_id():
            if self.selected_task_name() in CITY_REVIEW_TASKS:
                self._city_review_plan = None
                self._city_review_nonce = None
                self._clear_layout_moves()
            picker = self._form_inputs.get("city_id")
            if self.selected_task_name() == "constructionList" and isinstance(picker, ComboBox):
                self._populate_city_picker(picker)
                self._construction_city_changed()
            for key, input_widget in self._form_inputs.items():
                if isinstance(input_widget, QListWidget):
                    if input_widget.property("city_scope") is True:
                        self._refresh_city_list(key, input_widget)
                    elif input_widget.property("island_scope") is True:
                        self._populate_island_list(input_widget)
                    else:
                        continue
                    self._invalidate_review()
                elif (isinstance(input_widget, ComboBox)
                      and input_widget.property("city_picker") is True):
                    self._populate_city_picker(input_widget, optional=not
                                               self._field_is_required(key))
                    self._invalidate_review()
                    if self.selected_task_name() == "attackBarbarians" and key == "city_id":
                        self._clear_attack_inventory()
                    if self.selected_task_name() == "constructBuilding" and key == "city_id":
                        self._clear_build_options()
                elif isinstance(input_widget, (
                    ShipmentRoutesEditor, ExternalDestinationEditor, IslandMonitorEditor, DonationPoliciesEditor, WorkshopUpgradesEditor,
                    TrainableUnitsEditor, MarketOffersEditor,
                )):
                    # Account-scoped read data are never portable between cities/worlds.
                    input_widget.set_cities(self._cities_by_account.get(account_id, []))
                    if isinstance(input_widget, (DonationPoliciesEditor, WorkshopUpgradesEditor, TrainableUnitsEditor, IslandMonitorEditor)):
                        self._restore_pending_compound_target(input_widget)
                    self._invalidate_review()
            self._apply_city_name_suggestions()

    def _field_is_required(self, key: str) -> bool:
        return any(field["name"] == key and field["required"]
                   for field in self._config_fields_by_task.get(self.selected_task_name() or "", []))

    def _selected_construction_city(self) -> int | None:
        if self.selected_task_name() != "constructionList":
            return None
        picker = self._form_inputs.get("city_id")
        cities = self._cities_by_account.get(self.selected_account_id() or "", [])
        index = picker.currentIndex() if isinstance(picker, ComboBox) else -1
        return cities[index - 1]["id"] if 1 <= index <= len(cities) else None

    def _construction_city_changed(self, *_args: object) -> None:
        self._pending_building_mapping = None
        self._mark_form_dirty()
        self._building_rows = []
        self._building_order.clear()
        self._buildings_scope = None
        self._reset_construction_preview()
        self.building_table.setRowCount(0)
        self._update_building_order_controls()
        self.construction_preview_button.setEnabled(False)
        city_id = self._selected_construction_city()
        account_id = self.selected_account_id()
        self._populate_construction_suppliers()
        if account_id and city_id:
            self.building_note.setText("Loading real building levels for the chosen city…")
            self.buildings_requested.emit(account_id, city_id)
        else:
            self.building_note.setText("Choose an actual city to inspect its buildings.")

    def _populate_construction_suppliers(self):
        selected = self._selected_construction_city()
        with QSignalBlocker(self.construction_suppliers):
            self.construction_suppliers.clear()
            for city in self._cities_by_account.get(self.selected_account_id() or "", []):
                if city["id"] == selected:
                    continue
                item = QListWidgetItem(city["name"] + (" · " + city["coords"] if city.get("coords") else ""))
                item.setData(Qt.UserRole, city["id"])
                item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Unchecked)
                self.construction_suppliers.addItem(item)
        with QSignalBlocker(self.construction_supply_mode):
            self.construction_supply_mode.setCurrentIndex(0)
        for checkbox in (self.construction_freighters, self.construction_round_up):
            with QSignalBlocker(checkbox):
                checkbox.setChecked(False)

    def _construction_supply_draft(self):
        from daedalus.reviewed_operations import validated_construction_supply

        mode = self.construction_supply_mode.currentIndex()
        if mode == 0:
            return None
        sources = [self.construction_suppliers.item(i).data(Qt.UserRole)
                   for i in range(self.construction_suppliers.count())
                   if self.construction_suppliers.item(i).checkState() == Qt.Checked]
        if not sources:
            raise ValueError("Choose at least one verified construction supplier city")
        return validated_construction_supply(self._selected_construction_city(), {
            "source_ids": sources,
            "useFreighters": self.construction_freighters.isChecked(),
            "round_up": self.construction_round_up.isChecked(), "supply_only": mode == 2,
        })

    def set_buildings(self, account_id: str, city_id: int,
                      buildings: list[dict[str, object]]) -> None:
        if account_id != self.selected_account_id() or city_id != self._selected_construction_city():
            return  # late result from a different account/city
        self._reset_construction_preview()
        self._buildings_scope = (account_id, city_id)
        self._building_rows = [dict(item) for item in buildings]
        self._building_order.clear()
        self.building_table.clearContents()
        self.building_table.setRowCount(len(self._building_rows))
        for row_index, item in enumerate(self._building_rows):
            position, level = item["position"], item["level"]
            choice = QTableWidgetItem("")
            choice.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            choice.setCheckState(Qt.Unchecked)
            choice.setData(Qt.UserRole, position)
            self.building_table.setItem(row_index, 0, choice)
            for col, value in ((1, item["name"]), (2, position), (3, level),
                               (5, "Upgrading" if item["busy"] else
                                "Maximum level" if not item["can_upgrade"] else
                                "Ready now" if item.get("can_upgrade_now", True) else
                                "Needs materials")):
                cell = QTableWidgetItem(str(value))
                cell.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                self.building_table.setItem(row_index, col, cell)
            target = QSpinBox(self.building_table)
            target.setAccessibleName(f"Draft target level for {item['name']}")
            target.setRange(level, 150)
            target.setValue(level)
            target.setEnabled(item["can_upgrade"] and not item["busy"])
            target.valueChanged.connect(self._mark_form_dirty)
            self.building_table.setCellWidget(row_index, 4, target)
            choice.setFlags(choice.flags() if item["can_upgrade"] and not item["busy"]
                            else Qt.ItemIsEnabled)
        self.building_note.setText(
            f"{len(self._building_rows)} actual buildings loaded. Check the desired "
            "buildings, set target levels and calculate costs using the actual IkaBot "
            "planner. Missing resources must be supplied before launching."
        )
        self.construction_preview_button.setEnabled(bool(self._building_rows))
        self._invalidate_review()
        self._apply_building_suggestions()
        self._update_building_order_controls()

    def _building_choice_changed(self, item):
        if item.column() == 0:
            self._update_building_order_controls()
            self._mark_form_dirty()

    def _update_building_order_controls(self, *_):
        chosen = []
        for i, row in enumerate(self._building_rows):
            item = self.building_table.item(i, 0)
            if item is not None and item.checkState() == Qt.Checked:
                chosen.append(row["position"])
        self._building_order = [pos for pos in self._building_order if pos in chosen]
        self._building_order.extend(pos for pos in chosen if pos not in self._building_order)
        with QSignalBlocker(self.building_table):
            for i, row in enumerate(self._building_rows):
                pos = row["position"]
                label = QTableWidgetItem(str(self._building_order.index(pos) + 1)
                                         if pos in self._building_order else "—")
                label.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                self.building_table.setItem(i, 6, label)
        index = self.building_table.currentRow()
        slot = self._building_rows[index]["position"] if 0 <= index < len(self._building_rows) else None
        order = self._building_order.index(slot) if slot in self._building_order else -1
        self.building_up.setEnabled(order > 0)
        self.building_down.setEnabled(0 <= order < len(self._building_order) - 1)

    def _move_building(self, direction):
        self._update_building_order_controls()
        row = self.building_table.currentRow()
        if not 0 <= row < len(self._building_rows):
            return
        slot = self._building_rows[row]["position"]
        if slot not in self._building_order or direction not in (-1, 1):
            return
        index = self._building_order.index(slot)
        other = index + direction
        if not 0 <= other < len(self._building_order):
            return
        self._building_order[index], self._building_order[other] = (
            self._building_order[other], self._building_order[index])
        self._update_building_order_controls()
        self._mark_form_dirty()

    def _reset_construction_preview(self) -> None:
        self._construction_ticket = None
        self._construction_prepared = None
        self._construction_preview_ready = False
        self._pending_preview_key = None
        self.construction_preview_button.setEnabled(bool(self._building_rows))
        self._invalidate_review()

    def _selected_building_upgrades(self) -> list[dict[str, int]]:
        upgrades: list[dict[str, int]] = []
        for row, building in enumerate(self._building_rows):
            checkbox = self.building_table.item(row, 0)
            target = self.building_table.cellWidget(row, 4)
            if checkbox is None or checkbox.checkState() != Qt.Checked:
                continue
            if not isinstance(target, QSpinBox) or not target.isEnabled():
                raise ValueError("A selected building cannot be upgraded")
            desired = target.value()
            current = building["level"]
            if desired <= current or desired > current + 10:
                raise ValueError("Select a higher target (at most 10 levels per building)")
            upgrades.append({"position": building["position"], "target_level": desired})
        if not 0 < len(upgrades) <= 12:
            raise ValueError("Select 1 to 12 real buildings before preview")
        self._update_building_order_controls()
        by_slot = {row["position"]: row for row in upgrades}
        return [by_slot[slot] for slot in self._building_order]

    def _settings_error(self, title: str, detail: str) -> None:
        """Report local validation inline, retaining the draft for correction."""
        if not self._guided_workspace:
            QMessageBox.warning(self, title, detail)
            return
        # These are local editor validation messages, not server exceptions.
        # Translate known field identifiers without touching the typed payload.
        fields = self._config_fields_by_task.get(self.selected_task_name() or "", [])
        for field in sorted(fields, key=lambda f: len(str(f["name"])), reverse=True):
            key = str(field["name"])
            label = str(field.get("label") or key.replace("_", " "))
            detail = re.sub(r"(?<!\w)" + re.escape(key) + r"(?!\w)", lambda _, label=label: label, detail)
        self._city_review_plan = None
        self._city_review_nonce = None
        if self.selected_task_name() == "constructionList":
            self._reset_construction_preview()
        else:
            self._invalidate_review()
        self.validation_note.setText(f"{detail[:500]}. No automation started.")
        self.validation_note.show()

    def _request_native_preview(self) -> None:
        task = self.selected_task_name()
        if task == "alertLowWine":
            account = self.selected_account_id()
            if account:
                self.building_note.setText("Refreshing read-only wine observations…")
                self.taverns_requested.emit(account)
            return
        if task not in CITY_REVIEW_TASKS:
            self._request_construction_preview()
            return
        account = self.selected_account_id()
        if account is None:
            return
        if task == "reorganizeCityBuildings":
            self._clear_layout_moves()
        if task == "attackBarbarians":
            editor = self._form_inputs.get("waves")
            picker = self._form_inputs.get("city_id")
            cities = self._cities_by_account.get(account, [])
            index = picker.currentIndex() if isinstance(picker, ComboBox) else -1
            if not 1 <= index <= len(cities):
                self._settings_error("Choose origin city", "Choose an actual city first.")
                return
            if not isinstance(editor, BarbarianWavesEditor) or not editor.loaded:
                self._city_review_nonce = str(uuid.uuid4())
                self.building_note.setText("Loading actual troops and ships…")
                self.attack_inventory_requested.emit(account, cities[index-1]["id"], self._city_review_nonce)
                return
        if task == "constructBuilding":
            picker = self._form_inputs.get("city_id")
            choice = self._form_inputs.get("position")
            cities = self._cities_by_account.get(account, [])
            index = picker.currentIndex() if isinstance(picker, ComboBox) else -1
            if not 1 <= index <= len(cities):
                self._settings_error("Choose construction city", "Choose an actual city first.")
                return
            if not isinstance(choice, ComboBox) or choice.currentIndex() <= 0:
                self._city_review_nonce = str(uuid.uuid4())
                self.building_note.setText("Loading current empty slots and building options…")
                self.build_options_requested.emit(account, cities[index-1]["id"], self._city_review_nonce)
                return
        try:
            draft = self._form_inputs['city'].reviewed_draft() if task == 'trainArmy' else self._form_config()
            if task in WORKER_TASKS:
                validated_worker_draft(task, {k: v for k, v in draft.items() if k != "city_id"})
        except ValueError as exc:
            self._settings_error("Choose operation settings", str(exc))
            return
        self.validation_note.hide()
        self._city_review_plan = None
        self._invalidate_review()
        self._city_review_nonce = str(uuid.uuid4())
        if task in WORKER_TASKS:
            self.building_note.setText("Reading the actual worker capacity…")
            self.worker_preview_requested.emit(account, task, draft, self._city_review_nonce)
        elif task in POLICY_TASKS | {"loginDaily", "distributeResources", "buyResources", "sellResources"}:
            self.building_note.setText("Reading actual operation data…")
            self.reward_distribution_preview_requested.emit(account, task, draft, self._city_review_nonce)
        elif task == "sendResources":
            self.building_note.setText("Reading current fleet, stock and storage…")
            self.shipment_preview_requested.emit(account, draft, self._city_review_nonce)
        elif task == "vacationMode":
            self.building_note.setText("Checking account jobs and automatic recovery policy…")
            self.vacation_preview_requested.emit(account, draft["city_id"], self._city_review_nonce)
        elif task == "attackBarbarians":
            self.building_note.setText("Checking actual village and planned waves…")
            self.attack_preview_requested.emit(account, draft, self._city_review_nonce)
        elif task == "autoBarbarians":
            self.building_note.setText("Reading village level, unit requirements and ships…")
            self.grind_preview_requested.emit(account, draft, self._city_review_nonce)
        elif task == "trainArmy":
            self.building_note.setText("Checking actual recruitable units and cost in every selected city…")
            self.training_preview_requested.emit(account, draft, self._city_review_nonce)
        elif task == "stationArmy":
            self.building_note.setText("Checking actual available units and transport capacity…")
            self.station_preview_requested.emit(account, draft, self._city_review_nonce)
        elif task == "constructBuilding":
            self.building_note.setText("Checking selected building and actual costs…")
            self.build_preview_requested.emit(account, draft, self._city_review_nonce)
        elif task == "reorganizeCityBuildings":
            self.building_note.setText("Comparing the actual city layouts…")
            self.layout_preview_requested.emit(account, draft, self._city_review_nonce)
        else:
            self.building_note.setText("Reading the actual island project and available wood…")
            self.donation_preview_requested.emit(account, draft, self._city_review_nonce)

    def set_reward_distribution_preview(self, result, nonce):
        from daedalus.daily_distribution_review import (
            daily_draft,
            distribution_balances,
            distribution_draft,
            validate_ticket,
        )
        from daedalus.market_review import market_draft
        from daedalus.native_policy_review import policy_draft, policy_summary

        task = self.selected_task_name()
        account = self.selected_account_id()
        if (task not in POLICY_TASKS | {"loginDaily", "distributeResources", "buyResources", "sellResources"} or nonce != self._city_review_nonce
                or result.get("account_id") != account):
            return
        try:
            original = self._form_config()
            clean = (daily_draft(original) if task == "loginDaily" else distribution_draft(original)
                     if task == "distributeResources" else policy_draft(task, original) if task in POLICY_TASKS
                     else market_draft(task, original))
            validate_ticket(result, account, task, clean)
        except (ValueError, TypeError, KeyError):
            self.set_reward_distribution_unavailable(nonce)
            return
        observation = result["observation"]
        if task == "loginDaily":
            labels = observation["cities"]
            lines = [f"{key.replace('_', ' ')}: {name}" for key, name in labels.items()]
            lines += ["Favour: " + ", ".join(clean["favour_tasks"]), "Collect ambrosia: " + str(clean["collect_ambrosia"]),
                      (f"Observed favour: {observation['favour']:,}/{observation['limit']:,}; "
                      f"{observation['collectable']} collectable tasks; reset in {observation['reset_seconds']:,} s."),
                      "Recurring policy; eligibility and reward quantities can change. No reward collected by preview."]
        elif task == "distributeResources":
            lines = [f"{clean['resource']} · {clean['mode']} · {observation['available_ships']}/{observation['total_ships']} ships free."]
            for row in observation["routes"]:
                lines.append(f"{row['origin_name']} → {row['destination_name']}: {sum(row['resources']):,}; "
                             f"first load ≤ {row['first_load_limit']:,}; minimum loads {row['minimum_loads']}.")
            balances = distribution_balances(clean, observation)
            if balances:
                lines.append("City balances if all reviewed cargo arrives (excluding production, consumption and other cargo):")
                lines.extend(f"{row['name']}: {row['stock']:,} − {row['sent']:,} + {row['received']:,} → {row['after']:,}"
                             for row in balances)
            else:
                lines.append("Per-city stock balances unavailable from this controller; only reviewed routes are shown.")
            lines.append("Exact allocation; a changed plan requires a new review. No combined ETA.")
        elif task in POLICY_TASKS:
            lines = [configuration_summary(original), policy_summary(task, clean, observation),
                     "Observed current state; future eligibility and costs may change."]
            if task == "fillCityWarehouse":
                from daedalus.fill_warehouse_review import warehouse_recovery_message

                lines.append(warehouse_recovery_message(result.get("recovery_reason")))
        else:
            lines = [f"{observation['mode'].replace('_', ' ')} · quoted total {observation['gold_total']:,} gold."]
            if observation["gold_available"] is not None:
                lines.append(f"Observed available gold: {observation['gold_available']:,}; "
                             f"after quoted cost: {observation['gold_available']-observation['gold_total']:,}.")
            else:
                lines.append("Gross quoted proceeds, not guaranteed net gold or a completed sale.")
            if observation["mode"] == "create_offer":
                lines.append("Creates a listing; gold is not received merely by creating the offer.")
            lines.append("Fleet, arrival storage and transaction costs not included in this quote summary; "
                         "actual conditions are checked by the engine.")
            for row in observation["rows"]:
                lines.append(f"{row['city']} {row['player']}: {row['amount']:,} × {row['unit_price']:,} gold.")
            lines.append("Quoted allocation, not a completion receipt. Changed quotes halt execution; no automatic replay.")
        self._city_review_plan = {**original, "preview_id": result["preview_id"]}
        self._city_review_expires = time.monotonic() + result["expires_in"]
        self._city_review_nonce = None
        self.building_note.setText("\n".join(lines))
        self._invalidate_review()

    def set_reward_distribution_unavailable(self, nonce, reason=None):
        from daedalus.fill_warehouse_review import FILL_PREVIEW_MESSAGES

        if nonce == self._city_review_nonce:
            self._city_review_plan = None
            self._city_review_nonce = None
            self.building_note.setText(reason if reason in FILL_PREVIEW_MESSAGES.values()
                                       else "Operation preview unavailable; refresh before retrying.")
            self._invalidate_review()

    def set_shipment_preview(self, result, nonce):
        if (self.selected_task_name() != "sendResources" or nonce != self._city_review_nonce
                or result.get("account_id") != self.selected_account_id()):
            return
        try:
            draft = self._form_config()
        except ValueError:
            return
        if result.get("draft") != draft:
            return
        self._city_review_nonce = None
        self._city_review_plan = {**result, **draft} if result.get("ready") and result.get("preview_id") else None
        self._city_review_expires = time.monotonic() + int(result.get("expires_in") or 0)
        lines = [f"{result['available_ships']:,}/{result['total_ships']:,} "
                 + ("freighters" if draft["useFreighters"] else "trade ships")
                 + f" available; {result['capacity']:,} cargo per vessel."]
        for row in result["routes"]:
            cargo = ", ".join(f"{n} {v:,}" for n,v in zip(
                ("wood", "wine", "marble", "crystal", "sulfur"), row["resources"]) if v)
            loads = row["minimum_loads"] if row["minimum_loads"] is not None else "unavailable"
            stock = ", ".join(f"{n} {v:,}" for n,v,w in zip(
                ("wood", "wine", "marble", "crystal", "sulfur"), row["stock"], row["resources"]) if w)
            lines.append(f"{row['origin_name']} → {row['destination_name']}: {cargo}. "
                         f"Origin stock: {stock}. "
                         f"First load ≤ {row['first_load_limit']:,}; minimum loads {loads}."
                         + (" Recipient storage unknown." if row["destination_space"] is None else ""))
            timing = row.get("first_load_timing")
            if timing:
                lines.append(f"First-load estimate: {timing['total_seconds']:,} s "
                             f"(queue {timing['queue_seconds']:,}, load {timing['loading_seconds']:,}, "
                             f"travel {timing['travel_seconds']:,} s).")
            else:
                lines.append("First-load timing unavailable.")
            model = row.get("full_route_model")
            if model:
                lines.append(f"Modeled final delivery: {model['delivery_seconds']:,} s ({model['loads']} sequential loads).")
        lines.append("Model assumes exclusive available fleet, symmetric return travel, unchanged loading and storage, no extra waits. Multiple routes share the fleet; no combined ETA.")
        if not result["ready"]:
            lines.append("No usable fleet; choose another fleet or acquire ships.")
        self.building_note.setText("\n".join(lines))
        self._invalidate_review()

    def set_shipment_unavailable(self, nonce):
        if self.selected_task_name() == "sendResources" and nonce == self._city_review_nonce:
            self._city_review_nonce = None
            self._city_review_plan = None
            self.building_note.setText("Shipment preview unavailable. Check stock, recipients and fleet.")
            self._invalidate_review()

    def set_donation_preview(self, result: dict[str, object], nonce: str) -> None:
        if (self.selected_task_name() != "donate" or nonce != self._city_review_nonce
                or result.get("account_id") != self.selected_account_id()):
            return
        try:
            draft = self._form_config()
        except ValueError:
            return
        if any(result.get(key) != draft.get(key) for key in ("city_id", "project", "amount")):
            return
        self._city_review_nonce = None
        self._city_review_plan = result if (result.get("ready") and result.get("preview_id")
            and not result.get("upgrading") and result["amount"] <= min(result["stock"], result["remaining"])) else None
        self._city_review_expires = time.monotonic() + int(result.get("expires_in") or 0)
        stock, remaining, amount = result["stock"], result["remaining"], result["amount"]
        lines = [
            f"{result['city_name']} · {result['project_name']} (level {result['level']}).",
            f"Wood available: {stock:,}; project remaining: {remaining:,}.",
            f"Donate {amount:,} wood once.",
        ]
        if self._city_review_plan:
            lines.append(f"Projected wood after donation: {stock - amount:,}; "
                         f"project wood still required: {remaining - amount:,}.")
            lines.append("Snapshot only; other donations and stock changes can invalidate this review.")
            lines.append("Ready for review.")
        else:
            if result.get("upgrading"):
                lines.append("The project is currently upgrading.")
            if amount > stock:
                lines.append(f"Wood stock shortfall: {amount - stock:,}.")
            if amount > remaining:
                lines.append(f"Requested amount exceeds remaining project need by {amount - remaining:,}.")
            lines.append("Adjust and preview again; no approval available.")
        self.building_note.setText(" ".join(lines))
        self._invalidate_review()

    def set_donation_preview_unavailable(self, nonce: str) -> None:
        if self.selected_task_name() == "donate" and nonce == self._city_review_nonce:
            self._city_review_nonce = None
            self._city_review_plan = None
            self.building_note.setText("Donation preview unavailable. Refresh and try again.")
            self._invalidate_review()

    def set_vacation_preview(self, result, nonce):
        if (self.selected_task_name() != "vacationMode" or nonce != self._city_review_nonce
                or result.get("account_id") != self.selected_account_id()):
            return
        try:
            draft = self._form_config()
        except ValueError:
            return
        if result.get("city_id") != draft.get("city_id"):
            return
        self._city_review_nonce = None
        self._city_review_plan = result if result.get("ready") and result.get("preview_id") else None
        self._city_review_expires = time.monotonic() + int(result.get("expires_in") or 0)
        warnings = []
        if result["active_jobs"] or result["managed_active"]:
            warnings.append("Stop all active account jobs first.")
        if not result["recovery_disabled"]:
            warnings.append("Disable automatic recovery in Recovery settings first.")
        self.building_note.setText(
            f"{result['city_name']}: vacation mode affects the entire account, not only this city. "
            "Game access and automation may be suspended. Keep recovery disabled until you manually end vacation. "
            + ("Ready for review." if self._city_review_plan else " ".join(warnings))
        )
        self._invalidate_review()

    def set_vacation_unavailable(self, nonce):
        if self.selected_task_name() == "vacationMode" and nonce == self._city_review_nonce:
            self._city_review_nonce = None
            self._city_review_plan = None
            self.building_note.setText("Vacation preview unavailable. Check account and recovery settings.")
            self._invalidate_review()

    def _clear_attack_inventory(self, *_args):
        editor = self._form_inputs.get("waves")
        if isinstance(editor, BarbarianWavesEditor):
            editor.clear()

    def set_attack_inventory(self, result, nonce):
        if (self.selected_task_name() != "attackBarbarians" or nonce != self._city_review_nonce
                or result.get("account_id") != self.selected_account_id()):
            return
        picker = self._form_inputs.get("city_id")
        cities = self._cities_by_account.get(self.selected_account_id() or "", [])
        index = picker.currentIndex() if isinstance(picker, ComboBox) else -1
        editor = self._form_inputs.get("waves")
        if (not isinstance(editor, BarbarianWavesEditor) or not 1 <= index <= len(cities)
                or result.get("city_id") != cities[index-1]["id"]):
            return
        editor.set_inventory(result)
        self.building_note.setText("Choose quantities, then preview the attack. No troops have been sent.")
        self._invalidate_review()

    def set_attack_preview(self, result, nonce):
        if (self.selected_task_name() != "attackBarbarians" or nonce != self._city_review_nonce
                or result.get("account_id") != self.selected_account_id()):
            return
        try:
            draft = self._form_config()
        except ValueError:
            return
        if (result.get("city_id") != draft.get("city_id") or result.get("target_city_id") != draft.get("target_city_id")
                or result.get("reviewed_waves") != draft.get("waves")):
            return
        self._city_review_nonce = None
        self._city_review_plan = {**result, "waves": draft["waves"]} if result.get("ready") and result.get("preview_id") else None
        self._city_review_expires = time.monotonic() + int(result.get("expires_in") or 0)
        waves = "; ".join(f"Round {w['round']}: " + ", ".join(
            f"{u['name']} × {u['amount']}" for u in w["units"]) +
            (" (looting)" if w["loot"] else f"; loot ships {w['ships']}") for w in result["waves"])
        self.building_note.setText(f"{result['city_name']} → island of {result['target_name']}, "
                                   f"village level {result['level']}. Ships: {result['available_ships']:,}/{result['required_ships']:,}. "
                                   + waves + (". Ready for review." if self._city_review_plan else ". Prerequisites missing."))
        self._invalidate_review()

    def set_attack_unavailable(self, nonce):
        if self.selected_task_name() == "attackBarbarians" and nonce == self._city_review_nonce:
            self._city_review_nonce = None
            self._city_review_plan = None
            self.building_note.setText("Attack inventory or preview unavailable. Refresh and try again.")
            self._invalidate_review()

    def set_grind_preview(self, result: dict[str, object], nonce: str) -> None:
        if (self.selected_task_name() != "autoBarbarians" or nonce != self._city_review_nonce
                or result.get("account_id") != self.selected_account_id()):
            return
        try:
            draft = self._form_config()
        except ValueError:
            return
        if any(result.get(k) != v for k, v in draft.items()):
            return
        self._city_review_nonce = None
        self._city_review_plan = result if result.get("ready") and result.get("preview_id") else None
        self._city_review_expires = time.monotonic() + int(result.get("expires_in") or 0)
        requirements = "; ".join(f"{r['name']}: {r['available']:,}/{r['required']:,}" for r in result["requirements"])
        self.building_note.setText(
            f"{result['city_name']} → island of {result['target_name']}, village level {result['level']}. "
            f"Ships: {result['available_ships']:,}/{result['required_ships']:,}. {requirements}. "
            "Repeat using the upstream preset until stopped or unsupported. "
            + ("Ready for review." if self._city_review_plan else "Village destroyed or prerequisites missing.")
        )
        self._invalidate_review()

    def set_grind_unavailable(self, nonce: str) -> None:
        if self.selected_task_name() == "autoBarbarians" and nonce == self._city_review_nonce:
            self._city_review_nonce = None
            self._city_review_plan = None
            self.building_note.setText("Automatic attack preview unavailable. Check the village and try again.")
            self._invalidate_review()

    def set_training_preview(self, result: dict[str, object], nonce: str) -> None:
        from daedalus.training_contract import RESOURCES, validate_training_review

        if (self.selected_task_name() != "trainArmy" or nonce != self._city_review_nonce
                or result.get("account_id") != self.selected_account_id()):
            return
        try:
            draft = self._form_inputs["city"].reviewed_draft()
            validate_training_review(self.selected_account_id(), draft, result)
        except (ValueError, TypeError, KeyError, IndexError):
            self.set_training_unavailable(nonce)
            return
        self._city_review_nonce = None
        self._city_review_plan = result if result.get("ready") and result.get("preview_id") else None
        self._city_review_expires = time.monotonic() + int(result.get("expires_in") or 0)
        lines = [f"{result['cycles']} cycle(s); {len(result['rounds'])} ordered round(s)."]
        for row in result["cities"]:
            lines.append(row["city_name"] + (" — ready" if row["ready"] else " — insufficient initial stock"))
            for index, group in enumerate(row["rounds"], 1):
                lines.append(f"Round {index}: " + ", ".join(f"{u['local_name']} × {u['cantidad']:,}" for u in group))
            lines.append("Total commitment: " + ", ".join(f"{k} {v:g}" for k,v in zip(RESOURCES,row["total_costs"]) if v))
        lines.append("Later rounds stop if costs, resources, city or queue observations change. Manual recovery only.")
        self.building_note.setText("\n".join(lines))
        self._invalidate_review()

    def set_training_unavailable(self, nonce):
        if self.selected_task_name() == "trainArmy" and nonce == self._city_review_nonce:
            self._city_review_nonce = None
            self._city_review_plan = None
            self.building_note.setText("Recruitment preview unavailable. Check selected cities, buildings and units.")
            self._invalidate_review()

    def set_station_preview(self, result: dict[str, object], nonce: str) -> None:
        if (self.selected_task_name() != "stationArmy" or nonce != self._city_review_nonce
                or result.get("account_id") != self.selected_account_id()):
            return
        try:
            draft = self._form_config()
        except ValueError:
            return
        if any(result.get(k) != v for k, v in draft.items()):
            return
        self._city_review_nonce = None
        self._city_review_plan = result if result.get("ready") and result.get("preview_id") else None
        self._city_review_expires = time.monotonic() + int(result.get("expires_in") or 0)
        capacity = (f" Cargo weight {result['weight']:,} / capacity {result['capacity']:,}."
                    if result["ground"] else "")
        if result.get("deployments"):
            description = "\n".join(
                f"{row['city_name']} → {result['destination_name']}: {row['total']:,} "
                + ("ground units" if row["ground"] else "fleet units")
                for row in result["deployments"])
            description += "\nTotal: " + f"{result['total']:,} units." + capacity
        else:
            description = (f"{result['city_name']} → {result['destination_name']}: all {result['total']:,} "
                           + ("available ground units." if result["ground"] else "available fleet units.") + capacity)
        self.building_note.setText(description + (" Ready for review." if self._city_review_plan else
                                                " No units or insufficient shared capacity."))
        self._invalidate_review()

    def set_station_unavailable(self, nonce: str) -> None:
        if self.selected_task_name() == "stationArmy" and nonce == self._city_review_nonce:
            self._city_review_nonce = None
            self._city_review_plan = None
            self.building_note.setText("Deployment preview unavailable. Refresh and try again.")
            self._invalidate_review()

    def _clear_build_options(self, *_args: object) -> None:
        choice = self._form_inputs.get("position")
        if self.selected_task_name() == "constructBuilding" and isinstance(choice, ComboBox):
            self._pending_new_building = None
            self._build_option_rows = []
            with QSignalBlocker(choice):
                choice.clear()
                choice.addItem("Load actual building options first…")
            self._mark_form_dirty()

    def set_build_options(self, result: dict[str, object], nonce: str) -> None:
        if (self.selected_task_name() != "constructBuilding" or nonce != self._city_review_nonce
                or result.get("account_id") != self.selected_account_id()):
            return
        picker = self._form_inputs.get("city_id")
        choice = self._form_inputs.get("position")
        cities = self._cities_by_account.get(self.selected_account_id() or "", [])
        index = picker.currentIndex() if isinstance(picker, ComboBox) else -1
        if (not isinstance(choice, ComboBox) or not 1 <= index <= len(cities)
                or result.get("city_id") != cities[index-1]["id"]):
            return
        self._build_option_rows = [dict(row) for row in result["options"]]
        pending = self._pending_new_building
        self._pending_new_building = None
        suggestion = None
        if pending and pending[:2] == (self.selected_account_id(), result["city_id"]):
            matches = [i for i, row in enumerate(self._build_option_rows, 1)
                       if (row["name"], row["surface"]) == pending[2] and row["ready"]]
            if len(matches) == 1:
                suggestion = matches[0]
        with QSignalBlocker(choice):
            choice.clear()
            choice.addItem("Choose an actual building and slot…")
            for row in self._build_option_rows:
                label = f"{row['name']} · slot {row['position']} ({row['surface']})"
                if not row["ready"]:
                    label += " — not ready"
                choice.addItem(label, userData={"position": row["position"], "building_id": row["building_id"]})
            choice.setCurrentIndex(suggestion or 0)
        self._city_review_nonce = None
        self._city_review_plan = None
        self.building_note.setText(
            "Suggested building uses this city's verified empty slot. Review or override it and preview the cost."
            if suggestion else
            "Shared building has no unique ready slot here. Choose a verified option manually."
            if pending else
            f"{len(result['options'])} actual building choices. Select one and preview the cost."
        )
        self._invalidate_review()

    def set_build_preview(self, result: dict[str, object], nonce: str) -> None:
        if (self.selected_task_name() != "constructBuilding" or nonce != self._city_review_nonce
                or result.get("account_id") != self.selected_account_id()):
            return
        try:
            draft = self._form_config()
        except ValueError:
            return
        if any(result.get(k) != v for k, v in draft.items()):
            return
        self._city_review_nonce = None
        self._city_review_plan = result if result.get("ready") and result.get("preview_id") else None
        self._city_review_expires = time.monotonic() + int(result.get("expires_in") or 0)
        costs = ", ".join(f"{r}: {n:,}" for r, n in zip(("wood", "wine", "marble", "crystal", "sulfur"), result["costs"]))
        self.building_note.setText(
            f"{result['name']} · slot {result['position']}. Cost: {costs}. "
            + ("Ready for review." if self._city_review_plan else "City is busy or materials are missing.")
        )
        self._invalidate_review()

    def set_build_unavailable(self, nonce: str) -> None:
        if self.selected_task_name() == "constructBuilding" and nonce == self._city_review_nonce:
            self._clear_build_options()
            self._city_review_nonce = None
            self._city_review_plan = None
            self.building_note.setText("Building inventory or preview unavailable. Retry after refresh.")
            self._invalidate_review()

    def _clear_layout_moves(self):
        self.layout_moves.setRowCount(0)
        self.layout_moves.hide()
        self.layout_slots.setRowCount(0)
        self.layout_slots.hide()

    def _review_summary(self):
        summary = self.building_note.text()
        if self.selected_task_name() == "reorganizeCityBuildings" and self._city_review_plan:
            summary += "\n" + "; ".join(
                f"{m['building']} {m['from']} → {m['to']} (swap {m['displaced']})"
                for m in self._city_review_plan["moves"])
        return summary

    def set_layout_preview(self, result: dict[str, object], nonce: str) -> None:
        if (self.selected_task_name() != "reorganizeCityBuildings"
                or nonce != self._city_review_nonce
                or result.get("account_id") != self.selected_account_id()):
            return
        try:
            draft = self._form_config()
        except ValueError:
            return
        if any(result.get(k) != v for k, v in draft.items()):
            return
        projection = None
        if "layout" in result:
            from daedalus.reviewed_operations import validate_layout_projection

            try:
                projection = validate_layout_projection(result["layout"], result["moves"])
            except (ValueError, TypeError, KeyError):
                self.set_layout_preview_unavailable(nonce)
                return
        self._city_review_nonce = None
        self._city_review_plan = result if result.get("ready") and result.get("preview_id") else None
        self._city_review_expires = time.monotonic() + int(result.get("expires_in") or 0)
        moves = result["moves"]
        self._clear_layout_moves()
        if projection is not None:
            maps = {k: {row["position"]: row for row in rows} for k, rows in projection.items()}

            def describe(row):
                if row is None:
                    return "Not observed"
                return f"{row['building']} · level {row['level']}" + (" · busy" if row["busy"] else "")

            rows = []
            for pos in sorted(set(maps["current"]) | set(maps["template"])):
                current, template, projected = (maps[k].get(pos) for k in ("current", "template", "projected"))
                status = ("No target slot" if current is None else "Changed" if current != projected else
                          "Busy / unchanged" if current["busy"] else "Unchanged")
                rows.append([pos, describe(current), describe(template), describe(projected), status])
            _populate(self.layout_slots, rows)
            self.layout_slots.show()
        _populate(self.layout_moves, [[i, move["building"], move["from"], move["to"], move["displaced"]]
                                      for i, move in enumerate(moves, 1)])
        self.layout_moves.setVisible(bool(moves))
        self.building_note.setText(
            f"{result['template_name']} → {result['city_name']}: {len(moves)} swaps. "
            + ("Review the ordered swaps below; only verified moves are shown."
               if moves else "No applicable layout swaps.")
            + (" Slot comparison is schematic, not a physical city map; projected levels are retained from the target city."
               if projection is not None else " Complete slot observations are unavailable from this controller.")
        )
        self._invalidate_review()

    def set_layout_preview_unavailable(self, nonce: str) -> None:
        if self.selected_task_name() == "reorganizeCityBuildings" and nonce == self._city_review_nonce:
            self._city_review_nonce = None
            self._city_review_plan = None
            self._clear_layout_moves()
            self.building_note.setText("Layout preview unavailable. Choose different owned cities.")
            self._invalidate_review()

    def set_worker_preview(self, result: dict[str, object], nonce: str) -> None:
        task = self.selected_task_name()
        if (task not in WORKER_TASKS or result.get("task") != task
                or nonce != self._city_review_nonce
                or result.get("account_id") != self.selected_account_id()):
            return
        try:
            draft = self._form_config()
        except ValueError:
            return
        if any(result.get(key) != value for key, value in draft.items()):
            return
        self._city_review_nonce = None
        self._city_review_plan = result if result.get("ready") and result.get("preview_id") else None
        self._city_review_expires = time.monotonic() + int(result.get("expires_in") or 0)
        rows = result.get("assignments") or [result]
        lines = []
        for row in rows:
            current = row["current"] if row["current"] is not None else "not reported"
            project = {"resource": "forest", "tradegood": "luxury resource"}.get(row.get("project"), task)
            lines.append(f"{row['city_name']} · {project}: current {current}; maximum {row['maximum']}; "
                         f"extra {row['extra']}; set to {row['target']} workers.")
        self.building_note.setText("\n".join(lines) +
            "\nThe game may reject assignments if population is insufficient. Review and approve before starting.")
        self._invalidate_review()

    def set_worker_preview_unavailable(self, nonce: str) -> None:
        if self.selected_task_name() in WORKER_TASKS and nonce == self._city_review_nonce:
            self._city_review_nonce = None
            self._city_review_plan = None
            self.building_note.setText("Worker preview unavailable. Check the city and try again.")
            self._invalidate_review()

    def _request_construction_preview(self) -> None:
        account_id = self.selected_account_id()
        city_id = self._selected_construction_city()
        if not account_id or city_id is None or self._buildings_scope != (account_id, city_id):
            self._settings_error("City data needed",
                                "Load real buildings for the selected city first.")
            return
        try:
            upgrades = self._selected_building_upgrades()
            supply = self._construction_supply_draft()
        except ValueError as exc:
            self._settings_error("Choose upgrades", str(exc))
            return
        self.validation_note.hide()
        self._reset_construction_preview()
        self._pending_preview_key = (
            account_id, city_id,
            tuple((row["position"], row["target_level"]) for row in upgrades),
            supply,
        )
        self.construction_preview_button.setEnabled(False)
        self.building_note.setText(
            "Reading IkaBot's actual building costs and queue durations. "
            "No upgrade or shipment has started."
        )
        if supply is None:
            self.construction_preview_requested.emit(account_id, city_id, upgrades)
        else:
            self.construction_supply_preview_requested.emit(account_id, city_id, upgrades, supply)

    def set_construction_preview(self, result: dict[str, object]) -> None:
        account_id, city_id = result.get("account_id"), result.get("city_id")
        try:
            upgrades = self._selected_building_upgrades()
            supply = self._construction_supply_draft()
        except ValueError:
            return
        scope = (account_id, city_id, tuple(
            (row["position"], row["target_level"]) for row in upgrades
        ), supply)
        if (self.selected_task_name() != "constructionList"
                or self._pending_preview_key != scope
                or self.selected_account_id() != account_id
                or self._selected_construction_city() != city_id):
            return
        self._pending_preview_key = None
        config = result.get("config")
        ready = result.get("ready") is True
        if not isinstance(config, dict):
            self.set_construction_preview_unavailable(account_id, city_id)
            return
        if supply is not None and (not isinstance(result.get("supply"), dict) or result["supply"].get("options") != supply):
            self.set_construction_preview_unavailable(account_id, city_id)
            return
        self._construction_prepared = config if ready else None
        key, ttl = result.get("preview_id"), result.get("expires_in")
        self._construction_ticket = (
            (key, time.monotonic() + ttl)
            if ready and isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", key)
            and type(ttl) is int and 0 < ttl <= 120 else None
        )
        self._construction_preview_ready = ready and (supply is None or self._construction_ticket is not None)
        names = ("Wood", "Wine", "Marble", "Crystal", "Sulfur")
        costs, missing = result["costs"], result["missing"]
        cost_text = " · ".join(f"{name} {qty:,}" for name, qty in zip(names, costs))
        shortages = " · ".join(
            f"{name} {qty:,}" for name, qty in zip(names, missing) if qty
        )
        seconds = result["estimated_seconds"]
        description = (f"Actual IkaBot costs: {cost_text}. Estimated queue: "
                       f"{seconds // 3600}h {(seconds % 3600) // 60}m. ")
        if supply is not None:
            observation = result["supply"]
            fleet = observation.get("shipment")
            description += "\n" + ("Supply only." if supply["supply_only"] else "Supply, then build when resources arrive.")
            if fleet:
                description += f"\n{'Freighters' if supply['useFreighters'] else 'Trade ships'}: {fleet['available_ships']} free / {fleet['total_ships']} total; capacity {fleet['capacity']:,} each."
                for row in fleet["routes"]:
                    amounts = ", ".join(f"{name} {n:,}" for name,n in zip(names,row["resources"]) if n)
                    description += f"\n{row['origin_name']} → {row['destination_name']}: {amounts}; minimum loads {row['minimum_loads']}."
                    timing = row.get("first_load_timing")
                    if timing:
                        description += f" First-load estimate: {timing['total_seconds']:,} s."
                    else:
                        description += " First-load timing unavailable."
                    model = row.get("full_route_model")
                    if model:
                        description += f" Modeled final delivery: {model['delivery_seconds']:,} s."
            if any(observation["remaining"]):
                description += "\nUncovered shortage: " + ", ".join(f"{n} {v:,}" for n,v in zip(names,observation["remaining"]) if v)
            description += "\nModel assumes exclusive fleet and unchanged route conditions; no combined ETA. Manual recovery only."
            if not ready:
                description += " Cannot start: choose more suppliers, check storage and fleet, or use self-funded construction."
        elif ready:
            description += "Resources are sufficient. Review and approve the queue to start."
        else:
            description += (f"Missing: {shortages}. Supply the shortages, then preview again. "
                            "This queue cannot start until it is affordable.")
        self.building_note.setText(description)
        self.construction_preview_button.setEnabled(True)
        self._invalidate_review()

    def set_construction_preview_unavailable(self, account_id: str, city_id: int, reason: str | None = None) -> None:
        if (account_id == self.selected_account_id()
                and city_id == self._selected_construction_city()):
            self._reset_construction_preview()
            self.building_note.setText(
                (reason + ". " if reason else "IkaBot could not safely calculate this upgrade queue. ")
                + "No upgrade has started; reconnect and recheck the building targets."
            )

    def _workshop_city_requested(self, city_id: int) -> None:
        account_id = self.selected_account_id()
        if (account_id and self.selected_task_name() == "UpgradeUnits"
                and type(city_id) is int):
            self.workshop_requested.emit(account_id, city_id)

    def set_workshop_upgrades(self, result: dict[str, object]) -> None:
        if (result.get("account_id") != self.selected_account_id()
                or self.selected_task_name() != "UpgradeUnits"):
            return
        editor = self._form_inputs.get("jobs")
        if isinstance(editor, WorkshopUpgradesEditor):
            editor.set_workshop_data(
                result["city_id"], result["upgrades"], result["workshop_level"]
            )

    def set_workshop_unavailable(self, account_id: str, city_id: int) -> None:
        if account_id != self.selected_account_id():
            return
        editor = self._form_inputs.get("jobs")
        if isinstance(editor, WorkshopUpgradesEditor):
            editor.set_unavailable(city_id)

    def _trainable_city_requested(self, city_id: int, train_troops: bool) -> None:
        account_id = self.selected_account_id()
        if (account_id and self.selected_task_name() == "trainArmy"
                and type(city_id) is int and type(train_troops) is bool):
            self.trainable_units_requested.emit(account_id, city_id, train_troops)

    def set_trainable_units(self, result: dict[str, object]) -> None:
        if (result.get("account_id") != self.selected_account_id()
                or self.selected_task_name() != "trainArmy"):
            return
        editor = self._form_inputs.get("city")
        if isinstance(editor, TrainableUnitsEditor):
            editor.set_trainables(result)

    def set_trainable_units_unavailable(
        self, account_id: str, city_id: int, train_troops: bool,
    ) -> None:
        if account_id != self.selected_account_id():
            return
        editor = self._form_inputs.get("city")
        if isinstance(editor, TrainableUnitsEditor):
            editor.set_unavailable(city_id, train_troops)

    def _market_quotes_requested(self, city_id: int, resource_type: int, side: str) -> None:
        account_id = self.selected_account_id()
        expected = "buy" if self.selected_task_name() == "buyResources" else (
            "sell_to_offers", "create_offer"
        ) if self.selected_task_name() == "sellResources" else ()
        if (account_id and type(city_id) is int and type(resource_type) is int
                and side in (expected if isinstance(expected, tuple) else (expected,))):
            self.market_quotes_requested.emit(account_id, city_id, resource_type, side)

    def set_market_quotes(self, result: dict[str, object]) -> None:
        if (result.get("account_id") != self.selected_account_id()
                or self.selected_task_name() not in {"buyResources", "sellResources"}):
            return
        key = "city" if self.selected_task_name() == "buyResources" else "mode"
        editor = self._form_inputs.get(key)
        if isinstance(editor, MarketOffersEditor):
            editor.set_quotes(result)

    def set_market_unavailable(self, account_id: str, city_id: int,
                               resource_type: int, side: str) -> None:
        if account_id != self.selected_account_id():
            return
        key = "city" if self.selected_task_name() == "buyResources" else "mode"
        editor = self._form_inputs.get(key)
        if isinstance(editor, MarketOffersEditor):
            editor.set_unavailable(city_id, resource_type, side)

    def set_academies(self, result: dict[str, object]) -> None:
        if (result.get("account_id") != self.selected_account_id()
                or self.selected_task_name() != "research"):
            return
        editor = self._form_inputs.get("cities_ids")
        if isinstance(editor, AcademyResearchEditor):
            editor.set_academies(result["academies"], result.get("studies"))
            self._restore_pending_compound_target(editor)

    def set_academies_unavailable(self, account_id: str) -> None:
        if account_id != self.selected_account_id():
            return
        editor = self._form_inputs.get("cities_ids")
        if isinstance(editor, AcademyResearchEditor):
            editor.set_unavailable()

    def set_taverns(self, result: dict[str, object]) -> None:
        if result.get("account_id") != self.selected_account_id():
            return
        if self.selected_task_name() == "alertLowWine":
            from daedalus.tavern_choices import wine_alert_snapshot

            try:
                self.building_note.setText(wine_alert_snapshot(result.get("taverns")))
            except ValueError:
                self.set_taverns_unavailable(self.selected_account_id())
            return
        if self.selected_task_name() != "tavernManager":
            return
        editor = self._form_inputs.get("cities_ids")
        if isinstance(editor, TavernCitiesEditor):
            editor.set_taverns(result["taverns"])
            self._restore_pending_compound_target(editor)

    def set_taverns_unavailable(self, account_id: str) -> None:
        if account_id != self.selected_account_id():
            return
        if self.selected_task_name() == "alertLowWine":
            self.building_note.setText("Current wine observations unavailable. No depletion estimate or donor is verified. Refresh when connected.")
            return
        editor = self._form_inputs.get("cities_ids")
        if isinstance(editor, TavernCitiesEditor):
            editor.set_unavailable()

    def set_miracles(self, result: dict[str, object]) -> None:
        if (result.get("account_id") != self.selected_account_id()
                or self.selected_task_name() != "activateMiracle"):
            return
        editor = self._form_inputs.get("wonder")
        if isinstance(editor, MiracleTempleEditor):
            editor.set_miracles(result["miracles"])
            self._restore_pending_compound_target(editor)

    def set_miracles_unavailable(self, account_id: str) -> None:
        if account_id != self.selected_account_id():
            return
        editor = self._form_inputs.get("wonder")
        if isinstance(editor, MiracleTempleEditor):
            editor.set_unavailable()

    def set_shrine(self, result: dict[str, object]) -> None:
        if (result.get("account_id") != self.selected_account_id()
                or self.selected_task_name() != "activateShrine"):
            return
        editor = self._form_inputs.get("godids")
        if isinstance(editor, OlympusShrineEditor):
            editor.set_shrine(result["shrine"])
            self._restore_pending_compound_target(editor)

    def set_pirate_fortresses(self, result: dict[str, object]) -> None:
        if (result.get("account_id") != self.selected_account_id()
                or self.selected_task_name() != "autoPirate"):
            return
        editor = self._form_inputs.get("pirateCount")
        if isinstance(editor, PiracyMissionsEditor):
            editor.set_fortresses(result["fortresses"])
            self._restore_pending_compound_target(editor)

    def set_pirate_fortresses_unavailable(self, account_id: str) -> None:
        if account_id != self.selected_account_id():
            return
        editor = self._form_inputs.get("pirateCount")
        if isinstance(editor, PiracyMissionsEditor):
            editor.set_unavailable()

    def set_shrine_unavailable(self, account_id: str) -> None:
        if account_id != self.selected_account_id():
            return
        editor = self._form_inputs.get("godids")
        if isinstance(editor, OlympusShrineEditor):
            editor.set_unavailable()

    def set_buildings_unavailable(self, account_id: str, city_id: int) -> None:
        if account_id == self.selected_account_id() and city_id == self._selected_construction_city():
            self._buildings_scope = None
            self._building_rows.clear()
            self._building_order.clear()
            self._reset_construction_preview()
            self.building_table.setRowCount(0)
            self._update_building_order_controls()
            self.construction_preview_button.setEnabled(False)
            self.building_note.setText(
                "Building information is unavailable for this city. "
                "No upgrade assumptions were made; reconnect the account and refresh."
            )
            self._invalidate_review()

    def set_cities_unavailable(self, account_id: str) -> None:
        self._cities_by_account.pop(account_id, None)
        if account_id == self.selected_account_id():
            self._clear_layout_moves()
            self._clear_build_options()
            if self.selected_task_name() == "alertLowWine":
                self.set_taverns_unavailable(account_id)
            self._city_review_plan = None
            self._city_review_nonce = None
            picker = self._form_inputs.get("city_id")
            if self.selected_task_name() == "constructionList" and isinstance(picker, ComboBox):
                self._populate_city_picker(picker)
                self._construction_city_changed()
            for key, input_widget in self._form_inputs.items():
                if isinstance(input_widget, QListWidget):
                    if input_widget.property("city_scope") is True:
                        self._refresh_city_list(key, input_widget)
                    elif input_widget.property("island_scope") is True:
                        self._populate_island_list(input_widget)
                    else:
                        continue
                    self._invalidate_review()
                elif (isinstance(input_widget, ComboBox)
                      and input_widget.property("city_picker") is True):
                    self._populate_city_picker(input_widget, optional=not
                                               self._field_is_required(key))
                    self._invalidate_review()
                elif isinstance(input_widget, (
                    ShipmentRoutesEditor, IslandMonitorEditor, DonationPoliciesEditor, WorkshopUpgradesEditor,
                    TrainableUnitsEditor, MarketOffersEditor,
                )):
                    # Account-scoped read data are never portable between cities/worlds.
                    input_widget.set_cities(self._cities_by_account.get(account_id, []))
                    self._invalidate_review()

    def _choose_status_accounts(self) -> None:
        from daedalus.desktop.account_scope import AccountSelectionDialog

        dialog = AccountSelectionDialog(
            self._all_account_metadata, self._status_selection(), self,
            title="Accounts for task status", allow_all=True,
            display_names=self._account_names,
            explanation="Read-only status selection. This does not change the accounts for any automation command.",
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._status_selected_ids = None if dialog.all_mode else dialog.selected_ids()
            self._update_bulk_buttons()

    def _status_selection(self):
        return list(self._status_account_ids if self._status_selected_ids is None else self._status_selected_ids)

    def _choose_bulk_accounts(self) -> None:
        from daedalus.desktop.account_scope import AccountSelectionDialog

        generation = self._selection_generation
        task = self.selected_task_name()
        dialog = AccountSelectionDialog(
            self._account_metadata, self._bulk_account_ids, self,
            title="Accounts for this command",
            allow_all=True,
            display_names=self._account_names,
            explanation=(
                "Choose enabled accounts within the working scope. "
                "Every account needs independent readiness checks. City-specific settings "
                "must be reviewed separately; no job starts from this selection."
            ),
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            if generation != self._selection_generation or task != self.selected_task_name() or self._pending_launch:
                self.bulk_note.setText("Account context changed. Choose the command accounts again.")
                return
            new_ids = dialog.selected_ids()
            explicit = not dialog.all_mode
            if new_ids != self._bulk_account_ids or explicit != self._bulk_explicit:
                self._clear_review_queue()
            self._bulk_account_ids = new_ids
            self._bulk_explicit = explicit
            if self.shared_production_editor and self.selected_task_name():
                self._command_scopes[self.selected_task_name()] = list(new_ids) if self._bulk_explicit else None
            if (self.selected_task_name() in BATCH_REVIEW_TASKS | BATCH_TASKS
                    and self.selected_account_id() not in new_ids):
                for aid in new_ids:
                    if aid in self._account_ids:
                        self.select_account(aid)
                        break
            self._invalidate_review()
            self._update_bulk_buttons()

    def _update_bulk_buttons(self) -> None:
        count = len(self._bulk_account_ids)
        self.view_all_button.setEnabled(bool(self._status_account_ids))
        status_count = len(self._status_selection())
        self.view_selected_button.setEnabled(bool(status_count))
        self.choose_bulk_button.setEnabled(bool(self._account_ids) and not self._pending_launch and not self._confirming_launch)
        self.overview_choose_button.setEnabled(bool(self._status_account_ids))
        all_selected = not self._bulk_explicit and set(self._bulk_account_ids) == set(self._account_ids)
        self.choose_bulk_button.setText(
            f"All command accounts ({count})…" if all_selected else f"Selected command accounts ({count})…"
        )
        self.overview_choose_button.setText(f"Choose status accounts ({status_count})…")
        self.view_selected_button.setText(f"Refresh selected ({status_count})")
        self.start_selected_button.setText(f"Start for selected ({count})…")
        ineligible = [aid for aid in self._bulk_account_ids
                      if aid not in self._account_ids]
        can_start = bool(count) and count <= 32 and not ineligible
        # One city's construction plan cannot be dispatched against other account IDs.
        if self.selected_task_name() not in BATCH_TASKS:
            can_start = False
        if expert_configuration_needed(
                self._config_fields_by_task.get(self.selected_task_name() or "", [])):
            can_start = False
        task = self.selected_task_name()
        compound_targets = {"research", "tavernManager", "activateMiracle", "activateShrine", "donationBot", "UpgradeUnits", "trainArmy", "searchForIslandSpaces"}
        caption = ("Suggest matching cities and building target levels" if task == "constructionList"
                   else "Suggest matching owned shipment routes and amounts" if task == "sendResources"
                   else "Suggest matching named targets" if task in compound_targets
                   else "Suggest matching owned city names")
        self.match_city_names.setText(caption)
        self.match_city_names.setVisible(self.shared_production_editor and count > 1
                                         and (task in self._CITY_NAME_FIELDS or task in compound_targets))
        self.match_city_names.setEnabled(not self._review_queue and not self._pending_launch)
        if self.shared_production_editor:
            self.choose_bulk_button.setVisible(task in BATCH_TASKS | BATCH_REVIEW_TASKS and task != "vacationMode")
            if task in BATCH_TASKS:
                self.start_button.setText(f"Review and start ({count})…")
            else:
                self.start_button.setText("Review and start…")
        if self.shared_production_editor and task in BATCH_TASKS and not can_start:
            self.start_button.setEnabled(False)
        self.start_selected_button.setVisible(task in BATCH_TASKS and not self.shared_production_editor)
        self.start_selected_button.setEnabled(
            self._dispatch_enabled and can_start
            and not self._pending_launch and bool(self._task_names)
        )
        if self.shared_production_editor and (task not in BATCH_TASKS | BATCH_REVIEW_TASKS or task == "vacationMode"):
            self.bulk_note.setText("This command applies only to the account shown above.")
        elif self.shared_production_editor and task in BATCH_TASKS | BATCH_REVIEW_TASKS and ineligible:
            self.bulk_note.setText(f"{len(ineligible)} selected accounts are disabled. Re-enable them or explicitly change the command selection.")
        elif self.shared_production_editor and task in BATCH_REVIEW_TASKS and count > 32:
            self.bulk_note.setText("This command supports at most 32 accounts per reviewed batch. Choose a smaller scope; no account is silently omitted.")
        elif self.shared_production_editor and task in BATCH_REVIEW_TASKS:
            self.bulk_note.setText(f"{len(self._review_queue)} of {count} accounts reviewed. Select each account’s own targets and approve its preview. "
                                   "All selected accounts must be reviewed before launch." if count > 1 else "Review the selected account’s own targets before launch.")
        elif self.selected_task_name() not in BATCH_TASKS:
            self.bulk_note.setText(
                "Choose accounts for this command. City-specific plans need independent previews."
            )
        elif count > 32:
            self.bulk_note.setText(
                "View status for any number of accounts. To start tasks, "
                "choose at most 32 accounts and review each one."
            )
        elif ineligible:
            self.bulk_note.setText(
                "Status viewing includes disabled accounts. To start tasks, "
                "select enabled accounts only."
            )
        else:
            self.bulk_note.setText(
                "Each selected account is checked separately before a batch starts."
            )

    def _refresh_all(self) -> None:
        if self._status_account_ids:
            self._show_section(3)
            self.multi_summary.setText(
                f"Checking tasks across all {len(self._status_account_ids)} accounts…"
            )
            self.batch_status_requested.emit(list(self._status_account_ids))

    def _refresh_selected(self) -> None:
        ids = self._status_selection()
        if ids:
            self._show_section(3)
            self.multi_summary.setText(f"Checking tasks for {len(ids)} selected accounts…")
            self.batch_status_requested.emit(ids)

    def set_batch_status(self, rows: list[dict[str, object]]) -> None:
        # Read-only, from each backend account's independently authorized status.
        data = []
        error_count = 0
        for row in rows:
            if not isinstance(row, dict) or row.get("account_id") not in self._status_account_ids:
                continue
            account = next(
                (a for a in self._all_account_metadata if a["id"] == row["account_id"]), {}
            )
            label = self._account_names.get(str(row["account_id"])) or str(row["account_id"])
            if row.get("error"):
                error_count += 1
                data.append([label, "—", "—",
                             "Disabled · unavailable" if not account.get("enabled")
                             else "Unavailable"])
                continue
            tasks = row.get("engine_tasks")
            requests = row.get("requests")
            if not isinstance(tasks, list) or not isinstance(requests, list):
                error_count += 1
                data.append([label, "—", "—",
                             "Disabled · unavailable" if not account.get("enabled")
                             else "Unavailable"])
                continue
            running = sum(
                isinstance(item, dict) and item.get("status") == "running" for item in tasks
            )
            unresolved = sum(
                isinstance(item, dict)
                and item.get("status") in {"dispatching", "unconfirmed"}
                for item in requests
            )
            if row.get("engine_tasks_status") == "unavailable":
                error_count += 1
                data.append([label, "—", unresolved, "Live status unavailable · suspended"])
                continue
            data.append([label, running, unresolved,
                         "Needs review" if unresolved else
                         "Disabled account" if not account.get("enabled") else
                         "Up to date"])
        _populate(self.multi_table, data)
        self.multi_summary.setText(
            f"{len(data)} accounts checked"
            + (f" · {error_count} unavailable — safe read-only retry available"
               if error_count else "")
        )

    def _current_review_ticket(self):
        task = self.selected_task_name()
        if task == "constructionList":
            return self._construction_ticket
        if task in CITY_REVIEW_TASKS and self._city_review_plan:
            return self._city_review_plan.get("preview_id"), self._city_review_expires
        return None

    def _explicit_review_scope(self):
        if self.shared_production_editor and self.selected_task_name() == "vacationMode":
            return None
        if (self._bulk_explicit or self.shared_production_editor) and (self.selected_task_name() in BATCH_REVIEW_TASKS or self._review_queue):
            return set(self._bulk_account_ids)
        return None

    def _batch_scope_complete(self):
        scope = self._explicit_review_scope()
        return scope is None or (
            bool(scope) and len(scope) <= 32 and scope <= set(self._account_ids)
            and set(self._review_queue) == scope
            and all(row["task"] == self.selected_task_name() for row in self._review_queue.values())
        )

    def _update_review_queue_controls(self):
        ticket = self._current_review_ticket()
        task = self.selected_task_name()
        account = self.selected_account_id()
        scope = self._explicit_review_scope()
        multi_review = scope is not None and len(scope) != 1
        self.queue_review_button.setVisible(task in BATCH_REVIEW_TASKS and (not self.shared_production_editor or multi_review))
        if self.shared_production_editor:
            self.start_button.setVisible(not multi_review)
            self.queue_review_button.setVisible(task in BATCH_REVIEW_TASKS and task != "vacationMode" and multi_review)
        self.queue_review_button.setText("Approve account & continue" if scope is not None else "Add to batch")
        self.queue_review_button.setEnabled(bool(
            ticket and ticket[0] and ticket[1] > time.monotonic() and account
            and self.start_button.isEnabled() and self._reviewed and self.confirm_box.isChecked()
            and (scope is None or (account in scope and len(scope) <= 32 and scope <= set(self._account_ids)))
            and (account in self._review_queue or len(self._review_queue) < 32)))
        selected = self._selected_review_account()
        self.review_queue_edit.setEnabled(bool(selected and selected in self._account_ids
                                              and self._review_queue[selected]["task"] == task
                                              and (scope is None or selected in scope)
                                              and self._dispatch_enabled
                                              and not self._pending_launch and not self._confirming_launch))
        self.review_queue_remove.setEnabled(bool(self._review_queue) and not self._pending_launch)
        self.review_queue_clear.setEnabled(bool(self._review_queue) and not self._pending_launch)
        self.review_queue_start.setEnabled(bool(self._review_queue) and self._batch_scope_complete()
                                           and self._dispatch_enabled and not self._pending_launch
                                           and all(row["expires"] > time.monotonic() for row in self._review_queue.values()))

    def _render_review_queue(self):
        _populate(self.review_queue_table, [
            [self._account_names.get(aid, aid), _friendly_task(row["task"]), row["summary"]]
            for aid,row in self._review_queue.items()
        ])
        self.review_queue_note.setText(
            f"{len(self._review_queue)} independently approved accounts. Expired reviews block the whole batch; no job starts until all checks pass."
            if self._review_queue else "Configure and approve each account separately, then add its review. Tickets expire after two minutes.")
        scope = self._explicit_review_scope()
        if scope is not None:
            self.review_queue_note.setText(
                f"{len(set(self._review_queue) & scope)} of {len(scope)} selected accounts reviewed. "
                "Each account needs an independent preview; all selected accounts must be approved before starting."
            )
        self._update_review_queue_controls()

    def _clear_review_queue(self):
        self._review_queue.clear()
        self._shared_batch_policy = None
        self._shared_city_names = {}
        self._shared_building_targets = None
        self._pending_building_mapping = None
        self._pending_new_building = None
        self._pending_city_mapping = None
        self._pending_compound_target = None
        self._unmatched_city_fields.clear()
        self.match_city_names.setChecked(False)
        self._render_review_queue()

    def _selected_review_account(self):
        if not self.review_queue_table.selectedItems():
            return None
        index = self.review_queue_table.currentRow()
        return list(self._review_queue)[index] if 0 <= index < len(self._review_queue) else None

    def _open_independent_review(self, account, task, policy, city_names):
        self.select_account(account)
        if self.selected_account_id() != account or self.selected_task_name() != task:
            return
        self._restore_shared_policy(policy)
        self._invalidate_review()
        self._show_section(0)
        self.building_note.setText("Independent review: suggested settings only. Choose or override targets and prepare a fresh preview.")
        if city_names:
            self._pending_city_mapping = (account, task, dict(city_names))
            self._apply_city_name_suggestions()

    def _revise_review(self):
        account = self._selected_review_account()
        if (not self.review_queue_edit.isEnabled() or account is None
                or self._pending_launch or self._confirming_launch):
            return
        row = self._review_queue[account]
        task = self.selected_task_name()
        scope = self._explicit_review_scope()
        if (row["task"] != task or account not in self._account_ids
                or (scope is not None and account not in scope)):
            return
        # Drop the old consent before reopening the editor. Keep other account
        # tickets and the original common settings unchanged.
        self._review_queue.pop(account)
        policy = row.get("policy", self._shared_batch_policy or {})
        names = row.get("city_names", self._shared_city_names)
        self._render_review_queue()
        if account == self.selected_account_id():
            self._selected_task_changed()
        self._open_independent_review(account, task, policy, names if task != "constructionList" else {})

    def _remove_review(self):
        index = self.review_queue_table.currentRow()
        if 0 <= index < len(self._review_queue):
            self._review_queue.pop(list(self._review_queue)[index])
            if not self._review_queue:
                self._clear_review_queue()
            else:
                self._render_review_queue()

    # Only source-defined, account-independent policy fields are transferable.
    # All live city IDs, offers, slots, coordinates, observed quantities and
    # selections in inventory tables must be chosen afresh per account.
    _SHARED_POLICY_FIELDS: ClassVar[dict[str, set[str]]] = {
        "fillCityWarehouse": {"resource", "useFreighters", "selected_sources_only", "source_reserve", "target_stock"},
        "sendResources": {"useFreighters"},
        "consolidateResources": {"shipType", "intervalInHours", "limits"},
        "donate": {"project", "amount"},
        "donationBot": {"donate_method", "waiting_time"},
        "distributeResources": {"resource", "mode", "useFreighters"},
        "resourceTransportManager": {"mode", "send_mode", "interval_hours", "useFreighters", "notify", "resource_config"},
        "searchForIslandSpaces": {"time", "fights"},
        "dumpWorld": {"waiting_time", "shallow", "non_empty_islands"},
        "loginDaily": {"favour_tasks", "collect_ambrosia"},
        "stationArmy": {"ground", "all_origins", "both"},
        "autoBarbarians": {"send_notifications"},
    }
    _SHARED_COMPOUND_FIELDS: ClassVar[dict[str, tuple[type, tuple[str, ...]]]] = {
        "donationBot": (DonationPoliciesEditor, ()),
        "research": (AcademyResearchEditor, ("count",)),
        "tavernManager": (TavernCitiesEditor, ("mode", "percentage", "interval", "notifications", "all_cities")),
        "activateMiracle": (MiracleTempleEditor, ("iterations",)),
        "activateShrine": (OlympusShrineEditor, ("mode", "count")),
        "buyResources": (MarketOffersEditor, ("resource", "mode", "amount")),
        "sellResources": (MarketOffersEditor, ("resource", "mode", "amount")),
        "trainArmy": (TrainableUnitsEditor, ("mode", "cycles")),
        "UpgradeUnits": (WorkshopUpgradesEditor, ()),
        "searchForIslandSpaces": (IslandMonitorEditor, ("all_owned",)),
        "dumpWorld": (MapAreaEditor, ()),
        "autoPirate": (PiracyMissionsEditor, ("count", "schedule", "day_start", "day_end",
                                            "night_start", "night_end", "convert", "convert_all",
                                            "convert_amount", "waiting")),
    }

    @staticmethod
    def _policy_value(widget):
        if isinstance(widget, ComboBox) and not widget.property("city_picker"):
            return "choice", widget.currentText()
        if isinstance(widget, CheckBox):
            return "check", widget.isChecked()
        if isinstance(widget, (QSpinBox, QDoubleSpinBox)):
            return "number", widget.value()
        if isinstance(widget, (ResourceLimitsEditor, ResourceAmountsEditor)):
            return "amounts", tuple(field.value() for field in widget.values)
        if isinstance(widget, QListWidget) and not widget.property("city_scope"):
            # Only allowlisted static option lists (daily favour policy), not
            # arbitrary inventory selections or identifiers.
            return "options", tuple(widget.item(i).data(Qt.UserRole) for i in range(widget.count())
                                    if widget.item(i).checkState() == Qt.Checked)
        return None

    @staticmethod
    def _apply_policy_value(widget, snapshot):
        kind, value = snapshot
        if kind == "choice" and isinstance(widget, ComboBox) and not widget.property("city_picker"):
            index = widget.findText(value)
            if index >= 0:
                widget.setCurrentIndex(index)
        elif kind == "check" and isinstance(widget, CheckBox):
            widget.setChecked(value)
        elif kind == "number" and isinstance(widget, (QSpinBox, QDoubleSpinBox)):
            widget.setValue(value)
        elif kind == "amounts" and isinstance(widget, (ResourceLimitsEditor, ResourceAmountsEditor)):
            for field, amount in zip(widget.values, value, strict=True):
                field.setValue(amount)
        elif kind == "options" and isinstance(widget, QListWidget) and not widget.property("city_scope"):
            for i in range(widget.count()):
                item = widget.item(i)
                item.setCheckState(Qt.Checked if item.data(Qt.UserRole) in value else Qt.Unchecked)

    def _shared_policy_values(self):
        task = self.selected_task_name()
        values = {}
        for key in self._SHARED_POLICY_FIELDS.get(task, set()):
            widget = self._form_inputs.get(key)
            snapshot = self._policy_value(widget)
            if task == "fillCityWarehouse" and key == "target_stock" and isinstance(widget, LineEdit):
                raw = widget.text().strip()
                if not raw:
                    snapshot = ("optional_stock", None)
                elif re.fullmatch(r"[0-9]{1,13}", raw) and int(raw) <= 10**12:
                    snapshot = ("optional_stock", int(raw))
            if snapshot is not None:
                values[key] = snapshot
        compound = self._SHARED_COMPOUND_FIELDS.get(task)
        if compound is not None:
            editor_type, fields = compound
            for key, widget in self._form_inputs.items():
                if isinstance(widget, editor_type):
                    values[key] = ("compound", tuple((field, snapshot) for field in fields
                        if (snapshot := self._policy_value(getattr(widget, field))) is not None))
                    if task == "sellResources" and isinstance(widget, MarketOffersEditor):
                        intent = widget.shared_listing_price()
                        if intent is not None:
                            values[key] = ("listing_policy", values[key][1], intent)
                    if (self.match_city_names.isChecked() or isinstance(widget, MapAreaEditor)) and hasattr(widget, "shared_target"):
                        values[key] = ("compound", values[key][1], widget.shared_target())
        return values

    def _restore_shared_policy(self, values):
        task = self.selected_task_name()
        compound = self._SHARED_COMPOUND_FIELDS.get(task)
        for key, snapshot in values.items():
            widget = self._form_inputs.get(key)
            if key in self._SHARED_POLICY_FIELDS.get(task, set()):
                if task == "fillCityWarehouse" and key == "target_stock" and isinstance(widget, LineEdit) and snapshot[0] == "optional_stock":
                    widget.setText("" if snapshot[1] is None else str(snapshot[1]))
                else:
                    self._apply_policy_value(widget, snapshot)
            elif (snapshot[0] in {"compound", "listing_policy"} and compound is not None
                  and isinstance(widget, compound[0])):
                for field, value in snapshot[1]:
                    if field in compound[1]:
                        self._apply_policy_value(getattr(widget, field), value)
                if snapshot[0] == "listing_policy" and task == "sellResources" and isinstance(widget, MarketOffersEditor):
                    widget.restore_listing_price(snapshot[2])
                elif snapshot[0] == "compound" and len(snapshot) == 3 and snapshot[2] is not None:
                    self._pending_compound_target = (self.selected_account_id(), task, snapshot[2])
                    if (isinstance(widget, MapAreaEditor)
                            or (isinstance(widget, (DonationPoliciesEditor, WorkshopUpgradesEditor, TrainableUnitsEditor, IslandMonitorEditor)) and widget._cities)
                            or (isinstance(widget, PiracyMissionsEditor) and widget._fortresses is not None)):
                        self._restore_pending_compound_target(widget)

    def _restore_pending_compound_target(self, editor):
        pending = self._pending_compound_target
        if pending is None or pending[:2] != (self.selected_account_id(), self.selected_task_name()):
            return
        self._pending_compound_target = None
        editor.restore_shared_target(pending[2])

    _CITY_NAME_FIELDS: ClassVar[dict[str, tuple[str, ...]]] = {
        "fillCityWarehouse": ("destination_city", "source_city_ids"),
        "buyResources": ("city",),
        "sellResources": ("mode",),
        "sendResources": ("routes",),
        "consolidateResources": ("destinationCityId", "sourceCityIds"),
        "distributeResources": ("cities_ids",),
        "donate": ("city_id",),
        "loginDaily": ("wine_city", "wood_city", "luxury_city"),
        "constructionList": ("city_id",),
        "constructBuilding": ("city_id",),
        "stationArmy": ("city_id", "destination_city_id"),
        "autoBarbarians": ("city_id", "target_city_id"),
        "attackBarbarians": ("city_id", "target_city_id"),
        "reorganizeCityBuildings": ("city_id", "template_city_id"),
        "resourceTransportManager": ("origin_city", "destination_cities", "origin_cities", "destination_city"),
    }

    def _capture_city_names(self):
        cities = self._cities_by_account.get(self.selected_account_id(), [])
        names = {}
        task = self.selected_task_name()
        keys = self._CITY_NAME_FIELDS.get(task, ())
        if task == "fillCityWarehouse":
            selector = self._form_inputs.get("selected_sources_only")
            if not isinstance(selector, CheckBox) or not selector.isChecked():
                keys = ("destination_city",)
        if task == "resourceTransportManager":
            mode = self._form_inputs.get("mode")
            keys = ("origin_cities", "destination_city") if isinstance(mode, ComboBox) and mode.currentIndex() == 0 else ("origin_city", "destination_cities")
        for key in keys:
            widget = self._form_inputs.get(key)
            if isinstance(widget, ShipmentRoutesEditor):
                names[key] = widget.shared_owned_policy()
            elif isinstance(widget, MarketOffersEditor):
                selected = widget.city_picker.currentData()
                owned = [city for city in cities if city["id"] == selected]
                names[key] = (owned[0]["name"] if len(owned) == 1 and
                              sum(city["name"] == owned[0]["name"] for city in cities) == 1 else None)
            elif isinstance(widget, ExternalDestinationEditor):
                # Only owned destinations are transferable as name suggestions.
                # An external recipient must be chosen again from a fresh lookup.
                selected = widget.picker.currentData()
                if selected is not None:
                    owned = next((city for city in cities if city["id"] == selected), None)
                    names[key] = (owned["name"] if owned is not None and
                                  sum(city["name"] == owned["name"] for city in cities) == 1 else None)
            elif isinstance(widget, ComboBox) and 1 <= widget.currentIndex() <= len(cities):
                name = cities[widget.currentIndex() - 1]["name"]
                names[key] = name if sum(city["name"] == name for city in cities) == 1 else None
            elif isinstance(widget, QListWidget) and widget.property("city_scope") is True:
                # Empty optional lists intentionally mean the existing all-city
                # policy. A nonempty selection must map in its entirety.
                ids = {widget.item(i).data(Qt.UserRole) for i in range(widget.count())
                       if widget.item(i).checkState() == Qt.Checked}
                if ids:
                    selected = tuple(city["name"] for city in cities if city["id"] in ids)
                    names[key] = selected if len(selected) == len(ids) and all(
                        sum(city["name"] == name for city in cities) == 1 for name in selected) else None
        if task == "constructBuilding":
            choice = self._form_inputs.get("position")
            index = choice.currentIndex() if isinstance(choice, ComboBox) else 0
            if 1 <= index <= len(self._build_option_rows):
                row = self._build_option_rows[index - 1]
                names["_new_building"] = (row["name"], row["surface"])
        if task == "constructionList":
            mode = self.construction_supply_mode.currentIndex()
            if mode > 0:
                selected = {self.construction_suppliers.item(i).data(Qt.UserRole)
                            for i in range(self.construction_suppliers.count())
                            if self.construction_suppliers.item(i).checkState() == Qt.Checked}
                sources = tuple(city["name"] for city in cities if city["id"] in selected)
                unique = (len(sources) == len(selected) and bool(sources)
                          and all(sum(c["name"] == name for c in cities) == 1 for name in sources))
                names["_construction_supply"] = (
                    mode, self.construction_freighters.isChecked(),
                    self.construction_round_up.isChecked(), sources if unique else None,
                )
        return names

    def _apply_city_name_suggestions(self):
        pending = self._pending_city_mapping
        if pending is None:
            return
        aid, task, names = pending
        if aid != self.selected_account_id() or task != self.selected_task_name():
            self._pending_city_mapping = None
            return
        if aid not in self._cities_by_account:
            return
        self._pending_city_mapping = None
        cities = self._cities_by_account[aid]
        self._unmatched_city_fields.clear()
        for key, name in names.items():
            if key in {"_construction_supply", "_new_building"}:
                continue
            widget = self._form_inputs.get(key)
            if isinstance(widget, ShipmentRoutesEditor):
                if widget.apply_shared_owned_policy(name):
                    continue
            elif isinstance(widget, MarketOffersEditor) and isinstance(name, str):
                matches = [city["id"] for city in cities if city["name"] == name]
                if len(matches) == 1:
                    index = widget.city_picker.findData(matches[0])
                    if index > 0:
                        widget.city_picker.setCurrentIndex(index)
                        continue
            elif isinstance(widget, ExternalDestinationEditor) and isinstance(name, str):
                matching = [city["id"] for city in cities if city["name"] == name]
                if len(matching) == 1:
                    indices = [i for i in range(1, widget.picker.count())
                               if widget.picker.itemData(i) == matching[0]]
                    if len(indices) == 1:
                        widget.picker.setCurrentIndex(indices[0])
                        continue
            elif isinstance(widget, ComboBox) and isinstance(name, str):
                indices = [i + 1 for i, city in enumerate(cities) if city["name"] == name]
                if len(indices) == 1:
                    widget.setCurrentIndex(indices[0])
                    continue
            elif (isinstance(widget, QListWidget) and widget.property("city_scope") is True
                  and isinstance(name, tuple) and name):
                matches = [[city["id"] for city in cities if city["name"] == n] for n in name]
                if all(len(ids) == 1 for ids in matches):
                    ids = {ids[0] for ids in matches}
                    for i in range(widget.count()):
                        item = widget.item(i)
                        item.setCheckState(Qt.Checked if item.data(Qt.UserRole) in ids else Qt.Unchecked)
                    continue
            self._unmatched_city_fields.add(key)
            if isinstance(widget, QListWidget):
                for i in range(widget.count()):
                    widget.item(i).setCheckState(Qt.Unchecked)
            elif isinstance(widget, MarketOffersEditor):
                widget.city_picker.setCurrentIndex(0)
                widget.description.setText("Shared market city missing or ambiguous. Choose a city and load fresh quotes.")
            elif isinstance(widget, ExternalDestinationEditor):
                widget.picker.setCurrentIndex(0)
            elif isinstance(widget, ComboBox):
                widget.setCurrentIndex(0)
        if task == "constructionList" and "_construction_supply" in names:
            mode, freighters, round_up, sources = names["_construction_supply"]
            self.construction_supply_mode.setCurrentIndex(mode)
            self.construction_freighters.setChecked(freighters)
            self.construction_round_up.setChecked(round_up)
            matches = [[city["id"] for city in cities if city["name"] == name]
                       for name in sources or ()]
            eligible = {self.construction_suppliers.item(i).data(Qt.UserRole)
                        for i in range(self.construction_suppliers.count())}
            valid = bool(matches) and all(len(ids) == 1 and ids[0] in eligible for ids in matches)
            selected = {ids[0] for ids in matches} if valid else set()
            for i in range(self.construction_suppliers.count()):
                item = self.construction_suppliers.item(i)
                item.setCheckState(Qt.Checked if item.data(Qt.UserRole) in selected else Qt.Unchecked)
            if not valid:
                self._unmatched_city_fields.add("_construction_supply")
        self._invalidate_review()
        self.building_note.setText(
            "Shipment amounts retained. At least one route has a missing, ambiguous or external city; choose every route using this account’s inventory and a fresh external lookup if needed. No partial plan selected."
            if task == "sendResources" and self._unmatched_city_fields else
            "City suggestions use this account’s own inventory. Review or override, then preview."
            if not self._unmatched_city_fields else
            "City name missing or ambiguous. Choose this account’s own cities before preview; no partial list or all-city fallback is assumed.")
        if (task == "constructBuilding" and "city_id" not in self._unmatched_city_fields
                and "_new_building" in names):
            picker = self._form_inputs.get("city_id")
            index = picker.currentIndex() if isinstance(picker, ComboBox) else 0
            if 1 <= index <= len(cities):
                self._pending_new_building = (aid, cities[index - 1]["id"], names["_new_building"])
                self.building_note.setText("Matching city selected. Load fresh empty-slot options to suggest the building.")
        if (task == "constructionList" and "city_id" not in self._unmatched_city_fields
                and self._shared_building_targets and self._selected_construction_city() is not None):
            self._pending_building_mapping = (aid, self._selected_construction_city(), self._shared_building_targets)
            self._apply_building_suggestions()

    def _capture_building_targets(self):
        """Store absolute target levels by unique building type, never slot."""
        try:
            upgrades = self._selected_building_upgrades()
        except ValueError:
            return None
        by_slot = {row["position"]: row for row in self._building_rows}
        targets = []
        for upgrade in upgrades:
            row = by_slot[upgrade["position"]]
            kind = row.get("building")
            if not isinstance(kind, str) or sum(b.get("building") == kind for b in self._building_rows) != 1:
                return None
            targets.append((kind, upgrade["target_level"]))
        return tuple(targets)

    def _apply_building_suggestions(self):
        pending = self._pending_building_mapping
        if pending is None or self._buildings_scope != pending[:2]:
            return
        self._pending_building_mapping = None
        selected = []
        for kind, target in pending[2]:
            matches = [(i, row) for i, row in enumerate(self._building_rows) if row.get("building") == kind]
            if len(matches) != 1:
                break
            i, row = matches[0]
            if not row["can_upgrade"] or row["busy"] or not row["level"] < target <= min(150, row["level"] + 10):
                break
            selected.append((i, target))
        if len(selected) != len(pending[2]):
            self.building_note.setText("Building targets could not all be matched: missing, duplicate, busy, already reached or outside the permitted level range. Choose the desired upgrades manually; no partial plan was selected.")
            return
        for i, target in selected:
            self.building_table.cellWidget(i, 4).setValue(target)
            self.building_table.item(i, 0).setCheckState(Qt.Checked)
        self._building_order = [self._building_rows[i]["position"] for i, _ in selected]
        self._update_building_order_controls()
        self.building_note.setText("Suggested building targets use this city's actual slots and levels. Review or override the order, then calculate the actual costs.")

    def _queue_review(self):
        ticket = self._current_review_ticket()
        account, task = self.selected_account_id(), self.selected_task_name()
        if (not self.queue_review_button.isEnabled() or not ticket or not account
                or task not in BATCH_REVIEW_TASKS or time.monotonic() >= ticket[1]):
            return
        # For construction include the exact queue of named building targets.
        summary = self._review_summary()
        if task == "constructionList" and self._construction_prepared:
            buildings = self._construction_prepared.get("buildings", [])
            summary = "; ".join(f"{b['name']} {b['level']} → {b['upgradeTo']}" for b in buildings) + ". " + summary
        if (self._explicit_review_scope() is not None
                and any(row["task"] != task for row in self._review_queue.values())):
            self._clear_review_queue()
        row = {"account_id": account, "task": task, "preview_id": ticket[0]}
        validated_batch_entries([row])
        if self._shared_batch_policy is None:
            self._shared_batch_policy = self._shared_policy_values()
            self._shared_city_names = self._capture_city_names() if self.match_city_names.isChecked() else {}
            if task == "constructionList" and self.match_city_names.isChecked():
                self._shared_building_targets = self._capture_building_targets()
        self._review_queue[account] = {**row, "summary": summary, "expires": ticket[1],
                                       "policy": self._shared_policy_values(),
                                       "city_names": self._capture_city_names() if self.match_city_names.isChecked() else {}}
        self._city_review_plan = None
        self._construction_ticket = None
        self._construction_prepared = None
        self._construction_preview_ready = False
        self._invalidate_review()
        self._render_review_queue()
        scope = self._explicit_review_scope()
        if scope is not None:
            remaining = [aid for aid in self._bulk_account_ids
                         if aid not in self._review_queue and aid in self._account_ids]
            if remaining:
                self._open_independent_review(remaining[0], task, self._shared_batch_policy, self._shared_city_names)
                return
        self._show_section(3)

    def _start_reviewed_batch(self):
        if self._confirming_launch or not self.review_queue_start.isEnabled():
            return
        if any(aid not in self._account_ids or row["expires"] <= time.monotonic()
               for aid,row in self._review_queue.items()):
            self.review_queue_note.setText("One or more reviews expired or the account is unavailable. Replace those reviews before starting.")
            return
        entries = validated_batch_entries([
            {k:row[k] for k in ("account_id", "task", "preview_id")}
            for row in self._review_queue.values()
        ])
        summaries = "\n\n".join(self._account_description(aid) + " · " + _friendly_task(row["task"]) +
                                 "\n" + row["summary"] for aid,row in self._review_queue.items())
        generation = self._selection_generation
        frozen = {aid: dict(row) for aid, row in self._review_queue.items()}
        self._confirming_launch = True
        try:
            answer = QMessageBox.question(self, "Review independent account batch",
            summaries + "\n\nStart these exact independently approved operations? All tickets and prerequisites are checked first. Dispatch stops on uncertainty.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        finally:
            self._confirming_launch = False
        if (answer == QMessageBox.Yes and generation == self._selection_generation
                and self._dispatch_enabled and not self._pending_launch
                and self._batch_scope_complete() and frozen == self._review_queue
                and all(row["expires"] > time.monotonic() for row in frozen.values())
                and all(row["account_id"] in self._account_ids for row in entries)):
            self._pending_launch = True
            self._clear_review_queue()
            self.reviewed_batch_requested.emit(entries)
            self._invalidate_review()
        elif answer == QMessageBox.Yes:
            self.review_queue_note.setText("The scope or review changed, or a ticket expired. Prepare fresh reviews before starting.")
            self._update_review_queue_controls()

    def _start_selected(self) -> None:
        # Preserve current form's explicit approval; all accounts get independent
        # server preflight and separate UUIDs inside the off-thread API worker.
        if (not self._dispatch_enabled or self._pending_launch or self._confirming_launch
                or self.selected_task_name() not in BATCH_TASKS
                or not self._bulk_account_ids or len(self._bulk_account_ids) > 32
                or any(aid not in self._account_ids for aid in self._bulk_account_ids)
                or not self.selected_task_name()
                or expert_configuration_needed(self._config_fields_by_task.get(
                    self.selected_task_name() or "", []))):
            return
        if not self._reviewed or not self.confirm_box.isChecked():
            # Invalid consent should be contextual, not an unexpected modal.
            # A modal also traps offscreen/keyboard-only users in this path.
            self.bulk_note.setText(
                "Review this automation and check the authorization box above "
                "before starting tasks for selected accounts."
            )
            return
        try:
            config = self._form_config()
        except (ValueError, TypeError) as exc:
            self._settings_error("Invalid automation settings", str(exc))
            return
        task = self.selected_task_name()
        # Display the *entire* approved scope, including worlds. Never hide
        # 20 accounts behind "and more" before an irreversible group action.
        targets = list(self._bulk_account_ids)
        generation = self._selection_generation
        revision = self._approval_revision
        names = [self._account_description(aid) for aid in targets]
        summary = "\n".join(f"• {name}" for name in names)
        self._confirming_launch = True
        try:
            answer = QMessageBox.question(
                self, "Review multi-account automation",
                f"Start {_friendly_task(task)} for {len(names)} selected accounts?\n\n"
            f"Accounts (review all):\n{summary}\n\n"
            f"Settings: {configuration_summary(config)}\n\n"
            "Daedalus checks every account's readiness before starting any. "
            "Each account gets its own validated request; on an uncertain result "
            "dispatch stops without retrying. Game state can change.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
        finally:
            self._confirming_launch = False
        if (answer == QMessageBox.Yes and generation == self._selection_generation
                and revision == self._approval_revision and not self._pending_launch
                and self._dispatch_enabled
                and targets == self._bulk_account_ids and all(aid in self._account_ids for aid in targets)):
            self._pending_launch = True
            self.batch_launch_requested.emit(targets, task, config)
            self._invalidate_review()

    def set_batch_launch_result(self, data: dict[str, object]) -> None:
        self.finish_launch()
        self._show_section(3)
        self._render_batch_receipts(data)

    def set_batch_history(self, batches):
        self._batch_history = list(batches)
        with QSignalBlocker(self.batch_history_picker):
            self.batch_history_picker.clear()
            for batch in batches:
                stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(batch["created_at"]))
                names = sorted(set(batch.get("tasks", {}).values()))
                label = _friendly_task(names[0]) if len(names) == 1 else "Multiple commands"
                self.batch_history_picker.addItem(f"{stamp} · {label} · {len(batch['account_ids'])} accounts")
            self.batch_history_picker.setCurrentIndex(0 if batches else -1)
        self.batch_history_picker.setVisible(bool(batches))
        self._show_history_receipts(self.batch_history_picker.currentIndex())

    def _show_history_receipts(self, index):
        if 0 <= index < len(self._batch_history):
            self._render_batch_receipts(self._batch_history[index], historical=True)
        else:
            self.batch_receipt_table.setRowCount(0)
            self.batch_receipt_table.hide()
            self.batch_receipt_heading.hide()
            self.batch_receipt_summary.hide()

    def _render_batch_receipts(self, data, *, historical=False):
        submitted = data.get("submitted", [])
        blocked = data.get("blocked", [])
        halted = data.get("halted")
        receipts = {row["account_id"]: row for row in submitted if isinstance(row, dict) and "account_id" in row}
        blockers = {row["account_id"]: row for row in blocked if isinstance(row, dict) and "account_id" in row}
        rows = []
        for aid in data.get("account_ids", []):
            if aid not in self._status_account_ids:
                continue
            if aid in receipts:
                status = {"started": "Accepted", "running": "Accepted", "queued": "Queued"}.get(receipts[aid].get("status"), "Receipt received")
                detail = "Check task history for current state"
            elif aid in blockers:
                status = "Blocked"
                detail = {"prerequisites": "Prerequisites not met", "review_unavailable": "Review unavailable",
                          "unavailable": "Backend unavailable"}.get(blockers[aid].get("reason"), "Account not ready")
            elif isinstance(halted, dict) and halted.get("account_id") == aid:
                status, detail = "Unconfirmed", "Check request history before retrying"
            else:
                status, detail = "Not attempted", "Batch blocked" if blocked else "Dispatch stopped"
            if aid in receipts or isinstance(halted, dict) and halted.get("account_id") == aid:
                receipt = receipts.get(aid, halted)
                rid = receipt.get("request_id")
                if isinstance(rid, str):
                    detail += f" · Request {rid}"
            rows.append([self._account_names.get(aid, aid), status, detail])
        _populate(self.batch_receipt_table, rows)
        self.batch_receipt_heading.setVisible(bool(rows))
        self.batch_receipt_table.setVisible(bool(rows))
        self.batch_receipt_summary.setVisible(bool(rows))
        accepted = len(submitted)
        uncertain = int(bool(halted))
        remaining = max(0, len(data.get("account_ids", [])) - accepted - len(blocked) - uncertain)
        self.batch_receipt_summary.setText(f"{accepted} receipts · {len(blocked)} blocked · {uncertain} unconfirmed · {remaining} not attempted. "
                                           "Dispatch history only; check the server task ledger for current state.")
        if historical:
            return
        if blocked:
            details = ", ".join(
                str(x.get("account_id") or "") for x in blocked[:8]
            )
            self.multi_summary.setText(
                f"No tasks started: accounts not ready ({details}). "
                "Review prerequisites before trying again."
            )
        elif halted:
            self.multi_summary.setText(
                f"{len(submitted)} accounts received a task receipt; "
                f"dispatch stopped at {halted.get('account_id')}. "
                "Check this account's request ledger before any further action; "
                "Daedalus will not retry automatically."
            )
        else:
            self.multi_summary.setText(
                f"Start receipts received for {len(submitted)} selected accounts. "
                "View all statuses to verify their current state."
            )

    def set_capabilities(self, operations: list[dict[str, object]], enabled: bool) -> None:
        self._dispatch_enabled = enabled
        self._catalog_operations = [dict(item) for item in operations if isinstance(item, dict)]
        self.catalog_panel.set_operations(self._catalog_operations)
        self._all_task_names = sorted((
            str(item["name"]) for item in operations
            if item.get("kind") == "background_task" and item.get("name")
            and (not isinstance(item.get("workflow"), dict)
                 or item["workflow"].get("desktop") == "native")
            and (self._workflow is None
                 or self._workflow in str(item["name"]).casefold())
        ), key=_friendly_task)
        self._config_fields_by_task = {}
        for item in operations:
            name = item.get("name")
            if name not in self._all_task_names:
                continue
            fields: list[dict[str, object]] = []
            raw_fields = item.get("config_fields")
            if isinstance(raw_fields, (list, tuple)):
                for field in raw_fields[:32]:
                    if not isinstance(field, dict):
                        continue
                    key = field.get("name")
                    if (
                        not isinstance(key, str)
                        or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", key)
                        or key.casefold() in {"session", "token", "password", "cookie"}
                        or field.get("type") not in {"boolean", "integer", "number", "text", "json"}
                    ):
                        continue
                    # Accept only metadata supplied by the authenticated
                    # backend, never guess valid city IDs or enum choices.
                    choices = field.get("choices")
                    safe_choices = (
                        list(choices) if isinstance(choices, (tuple, list))
                        and 0 < len(choices) <= 100
                        and all(type(choice) in (str, int, float, bool)
                                and len(str(choice)) <= 120 for choice in choices)
                        else None
                    )
                    fields.append({
                        "name": key, "type": field["type"],
                        "required": field.get("required") is True,
                        **({"default": field["default"]} if "default" in field else {}),
                        **({"choices": safe_choices} if safe_choices is not None else {}),
                    })
            self._config_fields_by_task[str(name)] = present_fields(str(name), fields)
        self.status_label.setText(
            "Choose an automation. Daedalus checks prerequisites before enabling Start."
            if enabled and self._all_task_names else
            "No background automations for this workflow."
            if enabled and self._workflow is not None else
            "Task control disabled on this backend; use a privately enabled server."
        )
        self.status_label.setVisible(not (enabled and self._all_task_names))
        self._clear()
        self._filter_tasks(force=True)
        self._update_bulk_buttons()

    def _filter_tasks(self, *_args: object, force: bool = False) -> None:
        old = self.selected_task_name()
        category = self.category_combo.currentText() or _CATEGORIES[0]
        self.group_tabs.setCurrentItem(f"group-{self.category_combo.currentIndex()}")
        search = self.search_input.text().strip().casefold()
        self._task_names = [name for name in self._all_task_names
            if (category == "All automations" or _category(name) == category)
            and (self._template_filter is None
                 or name in _TEMPLATE_TASKS[self._template_filter])
            and (not search or search in _friendly_task(name).casefold()
                 or search in name.casefold())]
        self.task_combo.blockSignals(True)
        try:
            self.task_combo.clear()
            for name in self._task_names:
                self.task_combo.addItem(_friendly_task(name))
            if old in self._task_names:
                self.task_combo.setCurrentIndex(self._task_names.index(old))
        finally:
            self.task_combo.blockSignals(False)
        if force or not self._guided_workspace or old != self.selected_task_name():
            self._selected_task_changed()
        if self._guided_workspace:
            with QSignalBlocker(self.action_list):
                self.action_list.clear()
                for name in sorted(self._task_names, key=lambda n: (_category(n), _friendly_task(n))):
                    item = QListWidgetItem(_friendly_task(name))
                    item.setSizeHint(QSize(0, 38))
                    item.setData(Qt.UserRole, name)
                    item.setToolTip(f"{_category(name)} — {task_explanation(name)}")
                    self.action_list.addItem(item)
                    if name == self.selected_task_name():
                        self.action_list.setCurrentItem(item)
            self.action_count.setText(f"{len(self._task_names)} matching commands" if self._task_names else "No matching commands. Try another search or category.")
        else:
            self._render_discovery()
        self._update_bulk_buttons()

    def _render_discovery(self) -> None:
        """Build a small Fluent gallery from the actual advertised registry."""
        while self.discovery_layout.count():
            item = self.discovery_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        shown = self._task_names[:24]
        for index, name in enumerate(shown):
            card = CardWidget(self.discovery_container)
            card.setMinimumHeight(88)
            panel = QVBoxLayout(card)
            panel.setContentsMargins(13, 10, 13, 10)
            panel.setSpacing(4)
            heading = BodyLabel(_friendly_task(name))
            heading.setAccessibleName(_friendly_task(name))
            panel.addWidget(heading)
            detail = CaptionLabel(
                f"{_category(name)} · {task_explanation(name)}"
            )
            detail.setWordWrap(True)
            panel.addWidget(detail)
            permission_note = CaptionLabel(
                "Review and preflight required" if self._dispatch_enabled
                else "Read-only: backend task starts unavailable"
            )
            permission_note.setWordWrap(True)
            card.setToolTip(permission_note.text())
            panel.addStretch(1)
            category = _category(name)
            feature = (
                "alerts" if category == "Alerts & monitoring"
                else "resources" if category == "Resources & trade"
                else "construction" if category == "City management"
                else "catalog"
            )
            action = PushButton("Configure", icon=FEATURE_ICONS[feature])
            action.setAccessibleName(f"Configure {_friendly_task(name)}")
            action.setToolTip(
                "Choose this automation and inspect its settings; does not start it"
            )
            action.clicked.connect(
                lambda _checked=False, task_name=name:
                self._select_discovered_task(task_name)
            )
            panel.addWidget(action)
            self.discovery_layout.addWidget(card, index // 2, index % 2)
        self.discovery_note.setText(
            "No matching background automations. Try another category or search."
            if not self._task_names else
            f"Showing 24 of {len(self._task_names)} matches. "
            "Use the Automation selector for the full list."
            if len(self._task_names) > 24 else
            f"{len(self._task_names)} background automations available for selection. "
            "Selection alone never starts an operation."
        )
        self.discovery_scroll.setVisible(self._gallery_open and bool(shown))
        self.discovery_note.setVisible(self._gallery_open)

    def _select_discovered_task(self, name: str) -> None:
        if name in self._task_names:
            self.task_combo.setCurrentIndex(self._task_names.index(name))
            self.parameter_scroll.ensureVisible(0, 0)
            self._show_section(0)

    def _approval_changed(self, *_args: object) -> None:
        # Consent is scoped to the current account, task and configuration.
        self._approval_revision += 1
        self._reviewed = self.confirm_box.isChecked()
        self._set_controls()

    def _invalidate_review(self) -> None:
        self._approval_revision += 1
        self._reviewed = False
        self.confirm_box.blockSignals(True)
        try:
            self.confirm_box.setChecked(False)
        finally:
            self.confirm_box.blockSignals(False)
        self._set_controls()

    def _mark_form_dirty(self, *_args: object) -> None:
        self._form_dirty = True
        self.validation_note.hide()
        if self.selected_task_name() in CITY_REVIEW_TASKS:
            self._city_review_plan = None
            self._city_review_nonce = None
            self._clear_layout_moves()
            self.building_note.setText("Preview the chosen city and settings before approval.")
        if self.selected_task_name() == "constructionList":
            self._construction_ticket = None
            self._construction_prepared = None
            self._construction_preview_ready = False
            self._pending_preview_key = None
            self.construction_preview_button.setEnabled(bool(self._building_rows))
        self._invalidate_review()

    def _selected_task_changed(self, *_args: object) -> None:
        # A response from a prior visit to the same account/task must not
        # unlock the new draft merely because its identifiers match again.
        self._selection_generation += 1
        self._approval_revision += 1
        self.validation_note.hide()
        self._pending_city_mapping = None
        self._pending_compound_target = None
        self._pending_building_mapping = None
        self._pending_new_building = None
        self._build_option_rows = []
        self._clear_layout_moves()
        self._unmatched_city_fields.clear()
        self._city_review_plan = None
        self._city_review_nonce = None
        while self.parameter_layout.rowCount():
            self.parameter_layout.removeRow(0)
        self._form_inputs.clear()
        self._buildings_scope = None
        self._building_rows = []
        self._building_order.clear()
        self._construction_ticket = None
        self._construction_prepared = None
        self._construction_preview_ready = False
        self._pending_preview_key = None
        self.building_table.setRowCount(0)
        self._update_building_order_controls()
        name = self.selected_task_name()
        if self.shared_production_editor and self._scope_task != name:
            self._scope_task = name
            saved_scope = self._command_scopes.get(name)
            self._bulk_explicit = saved_scope is not None
            self._bulk_account_ids = list(self._account_ids) if saved_scope is None else [aid for aid in saved_scope if aid in self._status_account_ids]
            self._clear_review_queue()
            if (name in BATCH_TASKS | BATCH_REVIEW_TASKS and name != "vacationMode"
                    and self._bulk_account_ids and self.selected_account_id() not in self._bulk_account_ids):
                candidates = [aid for aid in self._bulk_account_ids if aid in self._account_ids]
                if candidates:
                    self.select_account(candidates[0])
                    return
        show_buildings = name == "constructionList"
        self.building_header.setVisible(show_buildings)
        self.building_table.setVisible(show_buildings)
        self.building_order_panel.setVisible(show_buildings)
        self.construction_supply_panel.setVisible(show_buildings)
        if show_buildings:
            self._populate_construction_suppliers()
        self.building_note.setVisible(show_buildings or name in CITY_REVIEW_TASKS or name == "alertLowWine")
        self.construction_preview_button.setVisible(show_buildings or name in CITY_REVIEW_TASKS or name == "alertLowWine")
        self.construction_preview_button.setText(
            "Refresh wine observations…" if name == "alertLowWine" else
            "Preview island donation…" if name == "donate" else
            "Preview worker assignment…" if name in WORKER_TASKS else
            "Preview layout changes…" if name == "reorganizeCityBuildings" else
            "Preview operation…" if name in POLICY_TASKS else
            "Preview market allocation…" if name in {"buyResources", "sellResources"} else
            "Preview daily rewards…" if name == "loginDaily" else
            "Preview distribution allocation…" if name == "distributeResources" else
            "Preview shipment capacity…" if name == "sendResources" else
            "Preview vacation activation…" if name == "vacationMode" else
            "Load troops / preview attack…" if name == "attackBarbarians" else
            "Preview automatic attacks…" if name == "autoBarbarians" else
            "Preview recruitment rounds…" if name == "trainArmy" else
            "Preview deployment…" if name == "stationArmy" else
            "Load options / preview building…" if name == "constructBuilding" else "Calculate actual upgrade costs & queue…")
        self.construction_preview_button.setEnabled(name in CITY_REVIEW_TASKS or (name == "alertLowWine" and bool(self.selected_account_id())))
        if name == "alertLowWine":
            self.building_note.setText("Read-only wine observations are optional context for the selected account; other accounts are checked independently at launch.")
        if name in CITY_REVIEW_TASKS:
            self.building_note.setText("Choose a city, then preview.")

        if show_buildings:
            self.building_note.setText("Choose a city to load its actual buildings.")
        fields = self._config_fields_by_task.get(name or "", [])
        if self._guided_workspace:
            self.command_heading.title.setText(_friendly_task(name) if name else "Choose an automation")
            for i in range(self.action_list.count()):
                if self.action_list.item(i).data(Qt.UserRole) == name:
                    self.action_list.setCurrentRow(i)
                    break
        self.task_description.setText(
            f"{_friendly_task(name)}  ·  {_category(name)}. {task_explanation(name)}"
            if name else "No automations match this filter."
        )
        self.task_description.setVisible(True)
        self.task_combo.setToolTip(self.task_description.text())
        self.task_combo.setAccessibleDescription(self.task_description.text())
        self.task_description.setAccessibleName(
            f"Automation description: {_friendly_task(name)}" if name else
            "No matching automations"
        )
        expert_needed = name == "webServer" or (
            name != "constructionList" and expert_configuration_needed(fields)
        )
        self.expert_note.setVisible(expert_needed)
        if expert_needed:
            self.expert_note.setText(
                "Not yet available in the desktop app: this action needs a dedicated "
                "game-data editor. Starting is disabled until that editor is supported."
            )
        shared_production = self.shared_production_editor and name in WORKER_TASKS
        self.production_editor_button.setVisible(shared_production)
        self.browse_button.setVisible(not self.shared_production_editor and not self._guided_workspace)
        if shared_production:
            self.account_label.hide()
            self.account_combo.hide()
            self.only_account_label.hide()
            self.refresh_button.hide()
        else:
            self.account_label.show()
            self.account_combo.setVisible(len(self._account_ids) != 1)
            self.only_account_label.setVisible(len(self._account_ids) == 1)
            self.refresh_button.show()
        self.parameter_heading.setVisible(not shared_production and bool(fields))
        self.configure_footer.setVisible(not shared_production)
        if shared_production:
            self.production_editor_button.setText(f"Configure {_friendly_task(name).lower()}…")
            self.task_description.setText(
                "Set normal or maximum including extra workers automatically for one or more accounts. "
                "The Production editor reviews city capacity and any donor workforce changes." if name == "modifyProduction" else
                "Set one percentage across selected cities with this building. The Production editor reviews each city’s actual capacity.")
            self.building_note.hide()
            self.construction_preview_button.hide()
            self.prerequisite_label.hide()
            fields = []
        else:
            self.prerequisite_label.show()
        for field in fields:
            key = str(field["name"])
            if name == "constructionList" and key not in {"city_id", "city_name"}:
                # Construction internals are supplied by the verified preview.
                continue
            if (field.get("type") in {"hidden_derived", "json"}
                    and not (name == "constructionList" and key == "city_id")):
                # Opaque engine structures never become editable text fields.
                continue
            if name == "constructionList" and key == "city_name":
                # The paired, verified name comes from the selected city's read-only record.
                continue
            kind = str(field["type"])
            default = field.get("default")
            label = (
                str(field.get("label") or key.replace("_", " ").capitalize())
                + (" *" if field["required"] else "")
            )
            if kind == "resource_limits":
                widget = ResourceLimitsEditor(self)
                widget.changed.connect(self._mark_form_dirty)
            elif kind == "resource_config":
                widget = ResourceAmountsEditor(self)
                widget.changed.connect(self._mark_form_dirty)
            elif kind == "shipment_routes":
                widget = ShipmentRoutesEditor(self)
                widget.lookup_requested.connect(self._lookup_destinations)
                widget.set_cities(self._cities_by_account.get(self.selected_account_id() or "", []))
                widget.changed.connect(self._mark_form_dirty)
            elif kind == "donation_policies":
                widget = DonationPoliciesEditor(self)
                widget.set_cities(self._cities_by_account.get(self.selected_account_id() or "", []))
                widget.changed.connect(self._mark_form_dirty)
            elif kind == "map_center":
                widget = MapAreaEditor(self)
                widget.changed.connect(self._mark_form_dirty)
            elif kind == "piracy_missions":
                widget = PiracyMissionsEditor(self)
                widget.changed.connect(self._mark_form_dirty)
            elif kind == "olympus_shrine":
                widget = OlympusShrineEditor(self)
                widget.changed.connect(self._mark_form_dirty)
            elif kind == "miracle_temple":
                widget = MiracleTempleEditor(self)
                widget.changed.connect(self._mark_form_dirty)
            elif kind == "tavern_cities":
                widget = TavernCitiesEditor(self)
                widget.changed.connect(self._mark_form_dirty)
            elif kind == "academy_research":
                widget = AcademyResearchEditor(self)
                widget.changed.connect(self._mark_form_dirty)
            elif kind in {"market_buy", "market_sell"}:
                widget = MarketOffersEditor(self, buying=kind == "market_buy")
                widget.set_cities(self._cities_by_account.get(self.selected_account_id() or "", []))
                widget.changed.connect(self._mark_form_dirty)
                widget.market_requested.connect(self._market_quotes_requested)
            elif kind == "train_units":
                widget = TrainableUnitsEditor(self)
                widget.set_cities(self._cities_by_account.get(self.selected_account_id() or "", []))
                widget.changed.connect(self._mark_form_dirty)
                widget.city_requested.connect(self._trainable_city_requested)
            elif kind == "workshop_jobs":
                widget = WorkshopUpgradesEditor(self)
                widget.set_cities(self._cities_by_account.get(self.selected_account_id() or "", []))
                widget.changed.connect(self._mark_form_dirty)
                widget.city_requested.connect(self._workshop_city_requested)
            elif kind == "island_list":
                widget = IslandMonitorEditor(self)
                widget.set_cities(self._cities_by_account.get(self.selected_account_id() or "", []))
                widget.lookup_requested.connect(self._lookup_destinations)
                widget.changed.connect(self._mark_form_dirty)
            elif kind == "city_list":
                widget = QListWidget(self)
                widget.setProperty("city_scope", True)
                widget.setProperty("explicit_source_scope", name == "fillCityWarehouse" and key == "source_city_ids")
                widget.setAccessibleName(f"Choose account cities for {label}")
                widget.setMinimumHeight(105)
                widget.setMaximumHeight(135)
                self._populate_city_list(widget)

                widget.itemChanged.connect(self._mark_form_dirty)
            elif kind == "choices_list":
                widget = QListWidget(self)
                widget.setAccessibleName(f"Choose options for {label}")
                widget.setMinimumHeight(105)
                widget.setMaximumHeight(135)
                for idx, choice in enumerate(field["choices"]):
                    labels = field.get("choice_labels", [])
                    item = QListWidgetItem(str(labels[idx] if idx < len(labels) else choice))
                    item.setData(Qt.UserRole, choice)
                    item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Unchecked)
                    widget.addItem(item)
                widget.itemChanged.connect(self._mark_form_dirty)
            elif kind == "external_destination":
                widget = ExternalDestinationEditor(self)
                widget.set_cities(self._cities_by_account.get(self.selected_account_id() or "", []))
                widget.lookup_requested.connect(self._lookup_destinations)
                widget.changed.connect(self._mark_form_dirty)
            elif kind == "attack_waves":
                widget = BarbarianWavesEditor(self)
                widget.changed.connect(self._mark_form_dirty)
            elif kind == "build_choice":
                widget = ComboBox()
                widget.addItem("Load actual building options first…")
                widget.currentIndexChanged.connect(self._mark_form_dirty)
            elif kind == "city_picker":
                widget = ComboBox()
                widget.setProperty("city_picker", True)
                widget.setAccessibleName(f"Choose actual city for {label}")
                self._populate_city_picker(widget, optional=not field["required"])
                widget.currentIndexChanged.connect(self._mark_form_dirty)
                if name == "attackBarbarians" and key == "city_id":
                    widget.currentIndexChanged.connect(self._clear_attack_inventory)
                if name == "constructBuilding" and key == "city_id":
                    widget.currentIndexChanged.connect(self._clear_build_options)
            elif name == "constructionList" and key == "city_id":
                widget = ComboBox()
                widget.setAccessibleName("Choose a real city for construction")
                self._populate_city_picker(widget)
                widget.currentIndexChanged.connect(self._construction_city_changed)
            elif field.get("choices"):
                widget = ComboBox()
                choices = field["choices"]
                choice_labels = field.get("choice_labels", [])
                for idx, choice in enumerate(choices):
                    text = choice_labels[idx] if idx < len(choice_labels) else choice
                    widget.addItem(str(text))
                if default in choices:
                    widget.setCurrentIndex(choices.index(default))
                else:
                    widget.setCurrentIndex(-1)
                widget.currentIndexChanged.connect(self._mark_form_dirty)
            elif kind == "boolean":
                widget = CheckBox("Enabled")
                widget.setChecked(default is True)
                widget.stateChanged.connect(self._mark_form_dirty)
            elif kind == "integer" and (
                (type(default) is int and -1_000_000 <= default <= 1_000_000)
                or field.get("explicit_input") is True
            ):
                widget = SpinBox()
                minimum = int(field.get("minimum", -1_000_000))
                maximum = int(field.get("maximum", 1_000_000))
                if field.get("explicit_input") is True:
                    # Native spinner with a *missing* sentinel rather than an
                    # invented game setting. The sentinel cannot be dispatched.
                    widget.setRange(minimum - 1, maximum)
                    widget.setSpecialValueText("Choose a value")
                    widget.setValue(minimum - 1)
                else:
                    widget.setRange(minimum, maximum)
                    widget.setValue(default)
                if key == "minutes" and name == "alertAttacks":
                    widget.setMinimum(3)
                    widget.setSuffix(" min")
                elif field.get("suffix"):
                    widget.setSuffix(str(field["suffix"]))
                widget.valueChanged.connect(self._mark_form_dirty)
            elif kind == "number" and type(default) in (int, float) and -1_000_000 <= default <= 1_000_000:
                widget = DoubleSpinBox()
                widget.setRange(float(field.get("minimum", -1_000_000)),
                                float(field.get("maximum", 1_000_000)))
                widget.setDecimals(2)
                widget.setValue(float(default))
                if field.get("suffix"):
                    widget.setSuffix(str(field["suffix"]))
                widget.valueChanged.connect(self._mark_form_dirty)
            else:
                widget = LineEdit()
                if default is not None:
                    widget.setText(str(default))
                else:
                    widget.setPlaceholderText("Required" if field["required"] else "Optional")
                widget.textChanged.connect(self._mark_form_dirty)
            help_text = str(field.get("help") or "")
            style_form_input(widget, label, help_text)
            self.parameter_layout.addRow(label, widget)
            self._form_inputs[key] = widget
        self.parameter_scroll.setVisible(bool(self._form_inputs))
        if name == "research" and self.selected_account_id():
            self.academies_requested.emit(self.selected_account_id())
        if name == "tavernManager" and self.selected_account_id():
            self.taverns_requested.emit(self.selected_account_id())
        if name == "activateMiracle" and self.selected_account_id():
            self.miracles_requested.emit(self.selected_account_id())
        if name == "activateShrine" and self.selected_account_id():
            self.shrine_requested.emit(self.selected_account_id())
        if name == "autoPirate" and self.selected_account_id():
            self.pirate_fortresses_requested.emit(self.selected_account_id())
        if name == "alertLowWine":
            transfer = self._form_inputs.get("auto_transfer")
            amount = self._form_inputs.get("transfer_amount")
            if isinstance(transfer, CheckBox) and amount is not None:
                amount.setEnabled(transfer.isChecked())
                transfer.toggled.connect(amount.setEnabled)
        if name == "donationBot":
            method = self._form_inputs.get("donate_method")
            policy = self._form_inputs.get("cities_dict")
            if isinstance(method, ComboBox) and isinstance(policy, DonationPoliciesEditor):
                method.currentIndexChanged.connect(
                    lambda _index: policy.update_method(
                        [1, 2, 3][method.currentIndex()]
                        if 0 <= method.currentIndex() < 3 else 1
                    )
                )
                policy.update_method([1, 2, 3][method.currentIndex()]
                                     if 0 <= method.currentIndex() < 3 else 1)
        if name in {"autoPirate", "activateShrine", "resourceTransportManager", "fillCityWarehouse"}:
            driver = self._form_inputs.get("selected_sources_only" if name == "fillCityWarehouse"
                                           else "pirateSchedule" if name == "autoPirate" else "mode")
            if isinstance(driver, ComboBox):
                driver.currentIndexChanged.connect(self._update_native_visibility)
            elif isinstance(driver, CheckBox):
                driver.stateChanged.connect(self._update_native_visibility)
            self._update_native_visibility()
        if fields:
            # Match the form to its contents instead of leaving a large empty
            # box under single-parameter workflows.
            visible_fields = [f for f in fields if f.get("type") != "hidden_derived"
                              and (name != "constructionList" or f.get("name") == "city_id")]
            list_extra = 135 if any(field.get("type") in {
                "city_list", "choices_list", "island_list", "shipment_routes",
                "donation_policies", "resource_limits", "resource_config",
                "workshop_jobs", "train_units", "market_buy", "market_sell",
                "academy_research", "tavern_cities", "miracle_temple",
                "olympus_shrine", "piracy_missions",
            } for field in visible_fields) else 0
            # Use the outer page's one scrollbar: native tables and policy
            # editors should never create a second tiny scrolling viewport.
            self.parameter_container.adjustSize()
            content_height = max(
                self.parameter_container.sizeHint().height() + 16,
                len(visible_fields) * 44 + 24 + list_extra,
            )
            self.parameter_scroll.setFixedHeight(min(3000, max(72, content_height)))
        self._form_dirty = False
        self._invalidate_review()
        self._prereq_ready = None
        self.prerequisite_label.setText(
            "Checking this account's task prerequisites…" if self._dispatch_enabled and name
            else "Choose an automation to check readiness."
        )
        self._set_controls()
        account_id = self.selected_account_id()
        if self._dispatch_enabled and account_id and name and not shared_production:
            self.preflight_requested.emit(account_id, name)
        if (account_id and account_id not in self._cities_by_account
                and (name == "constructionList"
                     or any(field.get("type") in {
                         "city_list", "city_picker", "island_list", "shipment_routes", "attack_waves", "external_destination",
                         "donation_policies", "workshop_jobs", "train_units",
                         "market_buy", "market_sell", "academy_research",
                         "tavern_cities", "miracle_temple", "olympus_shrine",
                     } for field in fields))):
            self.cities_requested.emit(account_id)

    def _update_native_visibility(self, *_args: object) -> None:
        """Hide irrelevant options in multi-mode upstream planners."""
        name = self.selected_task_name()
        visible: dict[str, bool] = {}
        if name == "fillCityWarehouse":
            selector = self._form_inputs.get("selected_sources_only")
            visible["source_city_ids"] = isinstance(selector, CheckBox) and selector.isChecked()
        elif name == "autoPirate":
            schedule = self._form_inputs.get("pirateSchedule")
            active = isinstance(schedule, CheckBox) and schedule.isChecked()
            visible["pirateMissionChoice"] = not active
            for key in ("pirateMissionDayChoice", "pirateMissionNightChoice",
                        "dayStart", "dayEnd", "nightStart", "nightEnd"):
                visible[key] = active
        elif name == "activateShrine":
            mode = self._form_inputs.get("mode")
            visible["times"] = not (isinstance(mode, ComboBox)
                                    and mode.currentIndex() == 1)
        elif name == "resourceTransportManager":
            mode = self._form_inputs.get("mode")
            index = mode.currentIndex() if isinstance(mode, ComboBox) else -1
            for key in ("origin_cities", "destination_city", "send_mode"):
                visible[key] = index == 0
            for key in ("origin_city", "destination_cities"):
                visible[key] = index == 1
            visible["island"] = False  # external routes require separate verified location
        for key, show in visible.items():
            widget = self._form_inputs.get(key)
            if widget is None:
                continue
            widget.setVisible(show)
            label = self.parameter_layout.labelForField(widget)
            if label is not None:
                label.setVisible(show)
        self._mark_form_dirty()

    def set_preflight(self, result: dict[str, object]) -> None:
        if (result.get("account_id") != self.selected_account_id()
                or result.get("task") != self.selected_task_name()):
            return
        self._prereq_ready = result.get("ready") is True
        self._unresolved = result.get("unresolved_request") is True or self._unresolved
        if self._unresolved:
            self.prerequisite_label.setText(
                "A previous task request needs manual reconciliation below before "
                "starting any further automation."
            )
        elif result.get("reason") == "queued_conflict":
            self.prerequisite_label.setText("Review now; the approved task will queue until its conflict clears.")
        elif self._prereq_ready:
            self.prerequisite_label.setText(
                "Ready for review. Final checks run before launch."
            )
        elif result.get("reason") == "protected_transport_unavailable":
            self.prerequisite_label.setText("This operation is unavailable for protected cookie workers; no task will be started.")
        elif result.get("reason") == "notifications_required":
            self.prerequisite_label.setText(
                "Needs setup: attack/wine alerts require Telegram or Discord notifications. "
                "Configure notifications in IkaBot before starting this alert."
            )
        else:
            self.prerequisite_label.setText("Not ready: check this account in Accounts.")
        if not self._prereq_ready or self._unresolved:
            self._invalidate_review()
        else:
            self._set_controls()

    def set_preflight_unavailable(self) -> None:
        self._prereq_ready = None
        if self._dispatch_enabled:
            self.prerequisite_label.setText(
                "Could not check task readiness. Refresh your connection; no task was started."
            )
        self._invalidate_review()

    def _form_config(self) -> dict[str, object]:
        name = self.selected_task_name() or ""
        config: dict[str, object] = {}
        for field in self._config_fields_by_task.get(name, []):
            key = str(field["name"])
            if name == "constructionList":
                # Construction is assembled only by the engine preview.
                continue
            kind = str(field["type"])
            if kind == "hidden_derived":
                continue
            if kind == "json":
                if field["required"]:
                    raise ValueError("This action needs a dedicated native editor before it can start")
                # An optional opaque game value is intentionally left unset.
                continue
            if name == "fillCityWarehouse":
                if key == "selected_sources_only":
                    continue
                if key == "source_city_ids" and not self._form_inputs["selected_sources_only"].isChecked():
                    continue
            if name == "autoPirate":
                schedule_widget = self._form_inputs.get("pirateSchedule")
                scheduled = isinstance(schedule_widget, CheckBox) and schedule_widget.isChecked()
                if (key in {"pirateMissionChoice"} and scheduled
                        or key in {"pirateMissionDayChoice", "pirateMissionNightChoice",
                                   "dayStart", "dayEnd", "nightStart", "nightEnd"}
                        and not scheduled):
                    continue
            if name == "activateShrine" and key == "times":
                mode_widget = self._form_inputs.get("mode")
                if isinstance(mode_widget, ComboBox) and mode_widget.currentIndex() == 1:
                    continue
            if name == "resourceTransportManager":
                mode_widget = self._form_inputs.get("mode")
                index = mode_widget.currentIndex() if isinstance(mode_widget, ComboBox) else -1
                if (key in {"origin_cities", "destination_city", "send_mode"} and index != 0
                        or key in {"origin_city", "destination_cities"} and index != 1
                        or key == "island"):
                    continue
            widget = self._form_inputs[key]
            if isinstance(widget, ExternalDestinationEditor):
                config.update(widget.to_config())
                continue
            if isinstance(widget, BarbarianWavesEditor):
                config[key] = widget.to_config()
                continue
            if isinstance(widget, IslandMonitorEditor):
                config[key] = widget.to_config()
                continue
            if isinstance(widget, ResourceLimitsEditor):
                config[key] = widget.to_config()
                continue
            if isinstance(widget, ShipmentRoutesEditor):
                config[key] = widget.to_config()
                continue
            if isinstance(widget, PiracyMissionsEditor):
                config.update(widget.to_config())
                continue
            if isinstance(widget, OlympusShrineEditor):
                config.update(widget.to_config())
                continue
            if isinstance(widget, MiracleTempleEditor):
                config.update(widget.to_config())
                continue
            if isinstance(widget, TavernCitiesEditor):
                config.update(widget.to_config())
                continue
            if isinstance(widget, AcademyResearchEditor):
                config.update(widget.to_config())
                continue
            if isinstance(widget, MarketOffersEditor):
                config.update(widget.to_config())
                continue
            if isinstance(widget, TrainableUnitsEditor):
                config.update(widget.to_config())
                continue
            if isinstance(widget, WorkshopUpgradesEditor):
                config[key] = widget.to_config()
                continue
            if isinstance(widget, DonationPoliciesEditor):
                method_widget = self._form_inputs.get("donate_method")
                idx = method_widget.currentIndex() if isinstance(method_widget, ComboBox) else -1
                if idx < 0:
                    raise ValueError("Choose a donation method")
                config[key] = widget.to_config([1, 2, 3][idx])
                continue
            if isinstance(widget, ResourceAmountsEditor):
                mode_widget = self._form_inputs.get("send_mode")
                keep = (name == "resourceTransportManager"
                        and isinstance(mode_widget, ComboBox)
                        and mode_widget.currentIndex() == 0)
                config[key] = widget.to_config(ignore_allowed=keep)
                continue
            if isinstance(widget, MapAreaEditor):
                area = widget.to_config()
                if area is not None:
                    config[key], config["radius"] = area
                continue
            if isinstance(widget, QListWidget):
                chosen = [widget.item(i).data(Qt.UserRole)
                          for i in range(widget.count())
                          if widget.item(i).checkState() == Qt.Checked]
                if not chosen:
                    if key in self._unmatched_city_fields:
                        raise ValueError(f"Choose cities for {key}; the previous selection or shared city names did not match this account")
                    if field["required"] and kind != "island_list":
                        raise ValueError(f"Choose at least one option for {key}")
                    continue
                if name == "distributeResources" and kind == "city_list" and len(chosen) < 2:
                    raise ValueError("Choose at least two cities to distribute resources")
                config[key] = ([str(city) for city in chosen] if kind == "city_list"
                               else chosen)
                continue
            if kind == "build_choice" and isinstance(widget, ComboBox):
                selected = widget.currentData()
                if not isinstance(selected, dict) or set(selected) != {"position", "building_id"}:
                    raise ValueError("Choose a verified building option")
                config.update(selected)
                continue
            if kind == "city_picker" and isinstance(widget, ComboBox):
                cities = self._cities_by_account.get(self.selected_account_id() or "", [])
                index = widget.currentIndex()
                if 1 <= index <= len(cities):
                    config[key] = cities[index - 1]["id"]
                elif field["required"] or key in self._unmatched_city_fields:
                    raise ValueError(f"Select an actual city for {key}")
                continue
            if isinstance(widget, ComboBox):
                index = widget.currentIndex()
                choices = field["choices"]
                if index < 0 or index >= len(choices):
                    if field["required"]:
                        raise ValueError(f"Choose an option for {key}")
                    continue
                config[key] = choices[index]
                continue
            if isinstance(widget, CheckBox):
                config[key] = widget.isChecked()
                continue
            if isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                value = widget.value()
                if (field.get("explicit_input") is True
                        and value < int(field.get("minimum", 0))):
                    raise ValueError(f"Choose a value for {key} before starting")
                if field.get("omit_zero") is True and value == 0:
                    continue
                config[key] = value
                continue
            text = widget.text().strip()
            if not text:
                if field["required"]:
                    raise ValueError(f"Missing required parameter: {key}")
                continue
            if len(text) > 2000:
                raise ValueError(f"Parameter too long: {key}")
            if kind == "text":
                value: object = text
            elif kind == "integer":
                if not re.fullmatch(r"-?[0-9]{1,15}", text):
                    raise ValueError(f"Enter a whole number for {key}")
                value = int(text)
            else:
                try:
                    value = json.loads(text, parse_constant=lambda _: (
                        _ for _ in ()
                    ).throw(ValueError("Nonfinite number")))
                except ValueError as exc:
                    raise ValueError(f"Enter a valid value for {key}") from exc
                if kind == "number" and type(value) not in (float, int):
                    raise ValueError(f"Enter a number for {key}")
            config[key] = value
        if (name == "research" and type(config.get("qty")) is int and config["qty"] > 0
                and len(config.get("cities_ids", [])) != 1):
            raise ValueError("Choose exactly one academy city for a fixed number of experiments")
        if (name == "fillCityWarehouse" and self._form_inputs.get("selected_sources_only") is not None
                and self._form_inputs["selected_sources_only"].isChecked()):
            if not config.get("source_city_ids"):
                raise ValueError("Choose at least one source city")
            if str(config["destination_city"]) in config["source_city_ids"]:
                raise ValueError("Destination cannot also be a source city")
        if name == "fillCityWarehouse":
            from daedalus.fill_warehouse_review import draft_fill

            draft_fill(config)
        if name == "consolidateResources":
            destination = config.get("destinationCityId")
            if destination is not None and str(destination) in config.get("sourceCityIds", []):
                raise ValueError("Destination cannot also be a source city")
        if name == "resourceTransportManager":
            if "mode" not in config:
                raise ValueError("Choose a transport strategy")
            if config["mode"] == "consolidate":
                if not config.get("origin_cities") or config.get("destination_city") is None:
                    raise ValueError("Choose source cities and a receiving city")
                if str(config["destination_city"]) in config["origin_cities"]:
                    raise ValueError("Destination cannot also be a source city")
                config["origin_cities"] = [int(c) for c in config["origin_cities"]]
        if name == "dumpWorld" and config.get("shallow") is True and "coords" in config:
            raise ValueError("Whole-world shallow scans cannot be limited to a map area")
        if name == "distributeResources" and config.get("mode") == "producers" and config.get("resource") == "wood":
            raise ValueError("Every city produces wood; choose the Even distribution policy")
        if name == "constructionList":
            picker = self._form_inputs.get("city_id")
            cities = self._cities_by_account.get(self.selected_account_id() or "", [])
            index = picker.currentIndex() if isinstance(picker, ComboBox) else -1
            if index < 1 or index > len(cities):
                raise ValueError("Select a city loaded from this account before starting construction")
            config["city_id"] = cities[index - 1]["id"]
            config["city_name"] = cities[index - 1]["name"]
        if name == "alertLowWine" and config.get("auto_transfer") is False:
            config["transfer_amount"] = 0
        if (name == "alertLowWine" and config.get("auto_transfer") is True
                and (type(config.get("transfer_amount")) is not int
                     or config["transfer_amount"] < 1)):
            raise ValueError(
                "Set a positive transfer amount before enabling automatic wine transfers"
            )
        if len(json.dumps(config, allow_nan=False).encode("utf-8")) > 16384:
            raise ValueError("Task configuration exceeds the safe size limit")
        if name == "stationArmy":
            for option in ("all_origins", "both"):
                if not config.get(option):
                    config.pop(option, None)
            if config.get("both"):
                config["ground"] = True
        if name in WORKER_TASKS and "additional_city_ids" in config:
            config["additional_city_ids"] = [int(cid) for cid in config["additional_city_ids"]
                                             if int(cid) != config["city_id"]]
            if not config["additional_city_ids"]:
                config.pop("additional_city_ids")
        return config

    def set_tasks(self, data: dict[str, object]) -> None:
        task_rows = data.get("engine_tasks")
        request_rows = data.get("requests")
        tasks = [row for row in task_rows if isinstance(row, dict)] if isinstance(task_rows, list) else []
        requests = [row for row in request_rows if isinstance(row, dict)] if isinstance(request_rows, list) else []
        # Waiting requests follow the authoritative server order, not receipt
        # creation order, so move-up/down visibly changes the queue.
        queue_entries = data.get("queue_entries")
        self._queue_positions.clear()
        lanes: dict[str, list[str]] = {}
        if isinstance(queue_entries, list):
            for entry in queue_entries:
                if (isinstance(entry, dict) and isinstance(entry.get("request_id"), str)
                        and entry.get("lane") in {"transport", "production"}):
                    lanes.setdefault(entry["lane"], []).append(entry["request_id"])
        for lane, ids in lanes.items():
            for index, rid in enumerate(ids, 1):
                self._queue_positions[rid] = (index, len(ids), lane)
        order = {rid: i for i, rid in enumerate(self._queue_positions)}
        requests.sort(key=lambda row: (0, order.get(row.get("request_id"), 10**6))
                      if row.get("status") == "queued" else (1, 0))
        self._unresolved = any(
            row.get("status") in {"dispatching", "unconfirmed"} for row in requests
        )
        _populate(self.task_table, [
            [_friendly_task(str(task.get("task", ""))),
             str(task.get("status", "unknown")).replace("_", " ").capitalize() + (
                 " · " + str(task["outcome"]).replace("_", " ") if task.get("outcome") in
                 {"accepted", "failed_or_uncertain"} else "") + (
                 " · " + str(task["progress"]["stage"]).replace("_", " ")
                 + f' · submitted {task["progress"]["submitted"]:,}; verified {task["progress"]["verified"]:,}'
                 if isinstance(task.get("progress"), dict) else ""),
             task.get("started_at") or "Not provided", "Selected account"]
            for task in tasks
        ])
        for index, task in enumerate(tasks):
            # Raw UUID/PID are available in deliberate Details, not the
            # everyday table. Never use a process PID for Stop.
            self.task_table.item(index, 0).setData(Qt.UserRole, task)
        _populate(self.request_table, [
            [_friendly_task(str(row.get("task", ""))),
             str(row.get("status", "unknown")).replace("_", " ").capitalize(),
             "Tracked" if row.get("task_id") else
             self._queue_position_label(row) if row.get("status") == "queued" else
             "Canceled" if row.get("status") == "canceled" else "Not confirmed",
             "Needs reconciliation" if row.get("status") in
             {"dispatching", "unconfirmed"} else "Recorded"]
            for row in requests
        ])
        for index, row in enumerate(requests):
            self.request_table.item(index, 0).setData(Qt.UserRole, row)
        if data.get("engine_tasks_status") == "unavailable":
            self._prereq_ready = False
            self.prerequisite_label.setText(
                "Live task status unavailable while upstream activity is suspended. "
                "Historical receipts remain available."
            )
        elif self._unresolved:
            self.prerequisite_label.setText(
                "A previous request is unconfirmed. Check game state, then "
                "reconcile it below before starting another task."
            )
        self._set_controls()

    def _queue_position_label(self, row: dict) -> str:
        position = self._queue_positions.get(row.get("request_id"))
        if position is None:
            return "Queue position unavailable"
        index, total, lane = position
        return f"{lane.capitalize()} · {index}/{total}"

    def _clear(self, *_args: object) -> None:
        self._queue_positions.clear()
        self.task_table.setRowCount(0)
        self.request_table.setRowCount(0)
        self._unresolved = False
        self._set_controls()

    def _set_controls(self) -> None:
        enabled = self._dispatch_enabled and bool(self._account_ids)
        self.start_button.setEnabled(
            enabled and bool(self._task_names)
            and not (self.shared_production_editor and self.selected_task_name() in WORKER_TASKS)
            and self._prereq_ready is True and not self._unresolved
            and not self._pending_launch
            and self.selected_task_name() != "webServer"
            and (self.selected_task_name() not in CITY_REVIEW_TASKS or self._city_review_plan is not None)
            # A native editor must cover all required structured parameters.
            and (self.selected_task_name() == "constructionList"
                 or not expert_configuration_needed(
                     self._config_fields_by_task.get(self.selected_task_name() or "", [])))
            and (self.selected_task_name() != "constructionList"
                 or self._construction_preview_ready)
        )
        # Status/history is read-only even on a backend that refuses dispatch.
        has_read_scope = bool(self._account_ids)
        self.refresh_button.setEnabled(has_read_scope)
        self.running_refresh_button.setEnabled(has_read_scope)
        self.history_refresh_button.setEnabled(has_read_scope)
        selected_task = self._selected_running_record()
        selected_request = self._selected_request_record()
        self.stop_button.setEnabled(
            enabled and isinstance(selected_task, dict)
            and selected_task.get("status") == "running"
            and bool(selected_task.get("task_id"))
        )
        self.running_details_button.setEnabled(isinstance(selected_task, dict))
        self.request_details_button.setEnabled(isinstance(selected_request, dict))
        self.reconcile_button.setEnabled(
            enabled and isinstance(selected_request, dict)
            and selected_request.get("status") in {"unconfirmed", "dispatching"}
            and bool(selected_request.get("request_id"))
        )
        queued = enabled and isinstance(selected_request, dict) and selected_request.get("status") == "queued"
        position = self._queue_positions.get(selected_request.get("request_id")) if queued else None
        self.cancel_queued_button.setEnabled(queued)
        self.queue_up_button.setEnabled(position is not None and position[0] > 1)
        self.queue_down_button.setEnabled(position is not None and position[0] < position[1])
        self._update_bulk_buttons()
        self._update_review_queue_controls()

    def _refresh(self) -> None:
        account_id = self.selected_account_id()
        if account_id:
            self.refresh_requested.emit(account_id)

    def _account_description(self, account_id: str) -> str:
        record = next(
            (a for a in self._all_account_metadata if a["id"] == account_id),
            {},
        )
        label = account_player_name(record or {"id": account_id})
        world = str(record.get("world") or "world unspecified")
        return f"{label} · {world} (account {account_id})"

    def _start(self) -> None:
        account_id = self.selected_account_id()
        task = self.selected_task_name()
        if (not self._dispatch_enabled or account_id is None or task is None
                or self._pending_launch or self._confirming_launch or not self.start_button.isEnabled()):
            return
        if self.shared_production_editor and task in BATCH_TASKS and self._bulk_account_ids != [account_id]:
            self._start_selected()
            return
        scope = self._explicit_review_scope()
        if task in BATCH_REVIEW_TASKS and scope is not None and scope != {account_id}:
            QMessageBox.information(self, "Review selected accounts",
                "Use Approve account & continue to review each selected account before starting the batch.")
            return
        if self._unresolved:
            self._settings_error("Request needs review",
                "Resolve the earlier unconfirmed request before starting another task.")
            return
        if self._prereq_ready is not True:
            self._settings_error("Task not ready",
                "Check the setup message above. No game task was started.")
            return
        if not self._reviewed or not self.confirm_box.isChecked():
            self._settings_error("Confirm automation",
                "Check the authorization box before starting this automation.")
            return
        try:
            if task in CITY_REVIEW_TASKS:
                if self._city_review_plan is None or time.monotonic() >= self._city_review_expires:
                    raise ValueError("Operation preview expired; prepare a new preview")
                draft = self._form_inputs["city"].reviewed_draft() if task == "trainArmy" else self._form_config()
                if any(self._city_review_plan.get(key) != value for key, value in draft.items()):
                    raise ValueError("Operation settings changed; prepare a new preview")
                config = {"preview_id": self._city_review_plan["preview_id"]}
            elif task == "constructionList":
                if not self._construction_preview_ready or self._construction_prepared is None:
                    raise ValueError("Calculate and approve the actual IkaBot construction preview first")
                if self._construction_ticket is not None:
                    key, expires = self._construction_ticket
                    if time.monotonic() >= expires:
                        raise ValueError("Construction review expired; prepare a new preview")
                    config = {"preview_id": key}
                else:
                    config = dict(self._construction_prepared)
            else:
                config = self._form_config()
        except (ValueError, TypeError) as exc:
            self._settings_error("Invalid automation settings", str(exc))
            return
        params = self._review_summary() if task in CITY_REVIEW_TASKS | {"constructionList"} else configuration_summary(config)
        if task == "resourceTransportManager" and config.get("mode") == "consolidate":
            editor = self._form_inputs.get("destination_city")
            names = {c["id"]:c["name"] for c in self._cities_by_account.get(account_id, [])}
            params = (", ".join(names[c] for c in config["origin_cities"]) + " → "
                      + editor.picker.currentText() + "\n"
                      + ("Keep reserve: " if config.get("send_mode") == "keep" else "Send: ")
                      + ", ".join(f"{n} {v:,}" for n,v in zip(
                          ("wood","wine","marble","crystal","sulfur"),config["resource_config"]) if v is not None)
                      + f"\nRepeat every {config['interval_hours']} hours; "
                      + ("freighters" if config.get("useFreighters") else "trade ships")
                      + f"; notifications: {config.get('notify','none')}"
                      + ("\nExternal shipments require manual recovery." if "recipient" in config else ""))
        if task == "searchForIslandSpaces" and "preview_id" not in config:
            params = ("All owned islands" if not config.get("islandList") else ", ".join(config["islandList"]))
            params += f"\nCheck every {config['time']} minutes; fights: {config.get('fights', 'n')}"
        if task == "tavernManager" and "fixed_servings" in config:
            draft = config["fixed_servings"]
            params = f"Set {draft['percentage']}% of maximum serving once.\n" + "\n".join(
                f"{r['city_name']}: level {r['current_level']} → {r['target_level']}; "
                f"wine/hour {r['current_wine']} → {r['target_wine']}" for r in draft["rows"])
        if task in {"testTelegramBot", "testDiscordBot"}:
            params = "Send one fixed test message to the existing configured provider. Check task Activity for acceptance."
        generation = self._selection_generation
        revision = self._approval_revision
        ticket = self._current_review_ticket()
        self._confirming_launch = True
        try:
            answer = QMessageBox.question(
                self, "Review automation",
                f"Start {_friendly_task(task)} for "
            f"{self._account_description(account_id)}?\n\n"
            f"Settings: {params if task in {'sendResources', 'stationArmy', 'trainArmy', 'constructionList', 'tavernManager', 'searchForIslandSpaces', 'distributeResources', 'loginDaily', 'buyResources', 'sellResources'} | WORKER_TASKS | POLICY_TASKS else params[:600]}\n\n"
            "This automation can change game state. "
            "You can stop a running task on this page.",
            QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
        finally:
            self._confirming_launch = False
        if (answer != QMessageBox.Yes or generation != self._selection_generation
                or revision != self._approval_revision or self._pending_launch
                or not self._reviewed or self.selected_account_id() != account_id
                or not self._dispatch_enabled or self._prereq_ready is not True or self._unresolved
                or (ticket is not None and (ticket != self._current_review_ticket()
                                           or ticket[1] <= time.monotonic()))):
            return
        self._pending_launch = True
        self._set_controls()
        self.launch_requested.emit(account_id, task, config, str(uuid.uuid4()))
        if task in CITY_REVIEW_TASKS:
            self._city_review_plan = None
        self._invalidate_review()

    def finish_launch(self) -> None:
        """Restore controls only after the asynchronous response is handled."""
        self._pending_launch = False
        self._invalidate_review()

    def _selected_running_record(self) -> dict[str, object] | None:
        item = self.task_table.item(self.task_table.currentRow(), 0)
        data = item.data(Qt.UserRole) if item else None
        return data if isinstance(data, dict) else None

    def _selected_request_record(self) -> dict[str, object] | None:
        item = self.request_table.item(self.request_table.currentRow(), 0)
        data = item.data(Qt.UserRole) if item else None
        return data if isinstance(data, dict) else None

    @staticmethod
    def _display_identifier(value: object) -> str:
        token = str(value or "")
        return token if re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", token) else "Unavailable"

    def _show_running_details(self) -> None:
        task = self._selected_running_record()
        if not task:
            return
        QMessageBox.information(
            self, "Managed task details",
            f"Automation: {_friendly_task(str(task.get('task', '')))}\n"
            f"State: {str(task.get('status', 'unknown'))[:32]}\n"
            f"Task ID: {self._display_identifier(task.get('task_id'))}\n"
            f"Process ID (diagnostic only): {self._display_identifier(task.get('pid'))}\n"
            "Only tasks managed by this backend can be stopped here.",
        )

    def _show_request_details(self) -> None:
        record = self._selected_request_record()
        if not record:
            return
        QMessageBox.information(
            self, "Request details",
            f"Automation: {_friendly_task(str(record.get('task', '')))}\n"
            f"State: {str(record.get('status', 'unknown'))[:32]}\n"
            f"Request ID: {self._display_identifier(record.get('request_id'))}\n"
            f"Managed task: {self._display_identifier(record.get('task_id'))}\n"
            "An unconfirmed request must be checked in the game and backend "
            "before acknowledgement. Daedalus will not retry it automatically.",
        )

    def _stop(self) -> None:
        account_id = self.selected_account_id()
        task = self._selected_running_record()
        if (account_id is None or not self._dispatch_enabled
                or not task or task.get("status") != "running"
                or not isinstance(task.get("task_id"), str)):
            return
        task_id = task["task_id"]
        answer = QMessageBox.question(
            self, "Stop IkaBot task",
            "Stop this Daedalus-managed background task? No unrelated task will be stopped.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer == QMessageBox.Yes:
            self.stop_requested.emit(account_id, task_id)

    def _change_queue(self, action: str) -> None:
        account_id = self.selected_account_id()
        record = self._selected_request_record()
        if (account_id is None or not self._dispatch_enabled or not record
                or record.get("status") != "queued" or not isinstance(record.get("request_id"), str)):
            return
        position = self._queue_positions.get(record["request_id"])
        if action not in {"cancel", "up", "down"}:
            return
        if action == "up" and (position is None or position[0] <= 1):
            return
        if action == "down" and (position is None or position[0] >= position[1]):
            return
        if action == "cancel" and QMessageBox.question(
                self, "Cancel queued task", "Cancel this waiting task without starting it?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if self.selected_account_id() != account_id or self._selected_request_record() != record:
            return
        self.queue_change_requested.emit(account_id, record["request_id"], action)

    def _reconcile(self) -> None:
        account_id = self.selected_account_id()
        record = self._selected_request_record()
        if (account_id is None or not self._dispatch_enabled or not record
                or record.get("status") not in {"unconfirmed", "dispatching"}
                or not isinstance(record.get("request_id"), str)):
            return
        answer = QMessageBox.question(
            self, "Manual game-state reconciliation",
            "Have you independently checked the task list and game state to confirm that "
            "this uncertain request will not be replayed? This action does not start a task.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer == QMessageBox.Yes:
            self.reconcile_requested.emit(account_id, record["request_id"])
