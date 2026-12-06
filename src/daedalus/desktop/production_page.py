"""Globally scoped production inventory and independently reviewed allocations."""
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import CaptionLabel, CheckBox, ComboBox, PrimaryPushButton, PushButton, SpinBox

from daedalus.account_display import account_player_names
from daedalus.desktop.design_system import PageHeading
from daedalus.desktop.pages import _populate, _table
from daedalus.production_inventory import validate_production_inventory
from daedalus.reviewed_operations import validated_worker_draft

BUILDING_WORKFORCE = {"academy": "modifyAcademyWorkers", "temple": "modifyTempleWorkers"}


def building_worker_request(task, rows):
    """Map a shared percentage to this account's verified city identifiers."""
    if task not in BUILDING_WORKFORCE.values() or not 1 <= len(rows) <= 32:
        raise ValueError("Choose 1 to 32 cities with the required building per account")
    ids = [row["city_id"] for row in rows]
    if any(type(cid) is not int or not 0 < cid < 10**12 for cid in ids) or len(set(ids)) != len(ids):
        raise ValueError("Invalid worker city selection")
    draft = dict(rows[0]["draft"])
    if set(draft) != {"percentage"} or any(row["draft"] != draft for row in rows):
        raise ValueError("Choose a common workforce percentage")
    if len(ids) > 1:
        draft["additional_city_ids"] = ids[1:]
    return ids[0], validated_worker_draft(task, draft)


class ProductionPage(QWidget):
    refresh_requested = Signal(list)
    preview_requested = Signal(dict)
    workforce_preview_requested = Signal(str, dict)
    start_requested = Signal(list)
    history_requested = Signal(list)
    reconciliation_requested = Signal(dict)
    reconcile_confirmed = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("production_page")
        self._accounts = {}
        self._cities = {}
        self._results = {}
        self._unavailable = set()
        self._loading = False
        self._busy = False
        self._reviews = []
        self._pending_review_scope = None
        self._review_task = "modifyProduction"
        self._blocked_review = False
        self._excluded = set()
        self._command_account_ids = None
        self._target_keys = []
        self._target_issues = {}
        self._nonmatching_count = 0
        self._history = []
        self._reconciliation = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 22)
        layout.addWidget(PageHeading("Production", "Current city workforce and resource capacity"))
        toolbar = QHBoxLayout()
        self.resource_combo = ComboBox()
        self.resource_combo.setAccessibleName("Production resource or workforce section")
        for key, text in (("all", "All resources"), ("wood", "Wood"), ("wine", "Wine"),
                          ("marble", "Marble"), ("crystal", "Crystal"), ("sulfur", "Sulfur"),
                          ("academy", "Academy scientists"), ("temple", "Temple priests")):
            self.resource_combo.addItem(text, userData=key)
        self.resource_combo.currentIndexChanged.connect(self._resource_changed)
        toolbar.addWidget(self.resource_combo, 1)
        self.scope_button = PushButton("All accounts")
        self.scope_button.setAccessibleName("Choose accounts for this production command")
        self.scope_button.clicked.connect(self._choose_command_accounts)
        toolbar.addWidget(self.scope_button)
        self.refresh_button = PrimaryPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh)
        toolbar.addWidget(self.refresh_button)
        self.history_button = PushButton("Execution history")
        self.history_button.clicked.connect(self._request_history)
        toolbar.addWidget(self.history_button)
        layout.addLayout(toolbar)
        self.status = CaptionLabel("Use free citizens first; other production may release workers.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.table = _table(["Account", "City", "Resource", "Current", "Normal capacity",
                             "Extra capacity", "Free citizens"])
        self.table.setAccessibleName("Production workforce inventory")
        self.inventory_button = PushButton("Show current workforce")
        self.inventory_button.setCheckable(True)
        self.inventory_button.toggled.connect(self._toggle_inventory)
        layout.addWidget(self.inventory_button)
        layout.addWidget(self.table, 1)
        self.table.hide()
        policy = QHBoxLayout()
        self.both_priority = ComboBox()
        for key, text in (("", "Choose priority"), ("wood", "Wood first"), ("luxury", "Luxury first")):
            self.both_priority.addItem(text, userData=key)
        self.both_priority.setAccessibleName("Both-resource priority")
        self.both_priority.currentIndexChanged.connect(self._resource_changed)
        policy.addWidget(self.both_priority)
        self.mode = ComboBox()
        self.mode.addItem("Maximum normal workers", userData="maximum")
        self.mode.addItem("Maximum including extra workers", userData="maximum_extra")
        self.mode.setAccessibleName("Automatic production capacity")
        self.mode.setToolTip("Capacity is determined from each city's actual resource production.")
        self.available_only = CheckBox("Use only free citizens")
        self.available_only.setToolTip("Leave workers in other resource production unchanged.")
        self.fallback = CheckBox("Allow reviewed full donor release")
        self.fallback.setToolTip("Only if available citizens or target capacity are unknown; restore unused donor workers.")
        self.fallback.setChecked(False)
        self.fallback.hide()
        self.available_only.toggled.connect(self._available_policy_changed)
        self.mode.currentIndexChanged.connect(self._discard_review)
        self.available_only.toggled.connect(self._discard_review)
        self.workforce_percentage = SpinBox()
        self.workforce_percentage.setRange(0, 100)
        self.workforce_percentage.setValue(100)
        self.workforce_percentage.setSuffix("% of capacity")
        self.workforce_percentage.setAccessibleName("Scientists or priests as a percentage of building capacity")
        self.workforce_percentage.valueChanged.connect(self._discard_review)
        policy.addWidget(self.workforce_percentage)
        for widget in (self.mode, self.available_only):
            policy.addWidget(widget)
        layout.addLayout(policy)
        self.policy_note = CaptionLabel("Use free citizens first, then move workers from other production if needed. "
                                        "Unused donor workers are restored after a reviewed fallback.")
        self.policy_note.setWordWrap(True)
        layout.addWidget(self.policy_note)
        self.targets = _table(["Include", "Account", "City", "Readiness"])
        self.targets.setAccessibleName("Cities for reviewed allocation")
        target_header = self.targets.horizontalHeader()
        target_header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        target_header.setSectionResizeMode(1, QHeaderView.Stretch)
        target_header.setSectionResizeMode(2, QHeaderView.Stretch)
        target_header.setSectionResizeMode(3, QHeaderView.Stretch)
        self.targets.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.targets.itemChanged.connect(self._target_changed)
        layout.addWidget(self.targets, 1)
        controls = QHBoxLayout()
        self.preview_button = PrimaryPushButton("Preview selected cities")
        self.preview_button.clicked.connect(self._preview)
        self.confirm_button = PrimaryPushButton("Confirm and start")
        self.confirm_button.clicked.connect(self._confirm)
        self.cancel_button = PushButton("Cancel review")
        self.cancel_button.clicked.connect(self._discard_review)
        for widget in (self.preview_button, self.confirm_button, self.cancel_button):
            controls.addWidget(widget)
        controls.addStretch(1)
        layout.addLayout(controls)
        self.review_table = _table(["Account", "City", "Target before → after", "Donor before → after", "Release", "Shortfall"])
        self.review_table.setAccessibleName("Reviewed production impact")
        review_header = self.review_table.horizontalHeader()
        for column in range(6):
            review_header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        review_header.setSectionResizeMode(2, QHeaderView.Stretch)
        review_header.setSectionResizeMode(3, QHeaderView.Stretch)
        layout.addWidget(self.review_table, 1)
        self._update_controls()

    def _toggle_inventory(self, checked):
        self.table.setVisible(checked)
        self.inventory_button.setText("Hide current workforce" if checked else "Show current workforce")

    def _choose_command_accounts(self):
        from daedalus.desktop.account_scope import AccountSelectionDialog

        dialog = AccountSelectionDialog(
            [self._accounts[aid] for aid in self.eligible_ids()], self.command_account_ids(), self,
            title="Accounts for this production command", allow_all=True,
            explanation="Choose one or more accounts from the working scope. Disabled or unavailable "
                        "accounts cannot be applied without a valid review.",
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.set_command_accounts(None if dialog.all_mode else dialog.selected_ids())

    def command_account_ids(self):
        return self.eligible_ids() if self._command_account_ids is None else [
            aid for aid in self._accounts if aid in self._command_account_ids
        ]

    def set_command_accounts(self, ids):
        if self._busy or self._loading:
            return
        self._command_account_ids = None if ids is None else set(ids) & set(self._accounts)
        self._excluded.clear()
        self._discard_review()
        self._render()

    def _resource_changed(self):
        self._excluded.clear()
        if self.resource_combo.currentData() == "all":
            self.mode.setCurrentIndex(0)
            self.fallback.setChecked(False)
        elif self.resource_combo.currentData() in {"wood", "wine", "marble", "crystal", "sulfur"}:
            self.fallback.setChecked(not self.available_only.isChecked())
        self._discard_review()
        self._render()

    def _available_policy_changed(self, checked):
        if self.resource_combo.currentData() in {"wood", "wine", "marble", "crystal", "sulfur"}:
            self.fallback.setChecked(not checked)

    def _discard_review(self):
        self._pending_review_scope = None
        self._reviews = []
        self._blocked_review = False
        self.review_table.setRowCount(0)
        self._update_controls()

    def _update_controls(self, *_):
        resource = self.resource_combo.currentData()
        both = resource == "all"
        building = resource in BUILDING_WORKFORCE
        self.workforce_percentage.setVisible(building)
        self.workforce_percentage.setEnabled(not self._loading and not self._busy and not self._reviews)
        self.both_priority.setVisible(both)
        self.both_priority.setEnabled(not self._busy and not self._reviews and not self._loading)
        editing = not self._loading and not self._busy and not self._reviews and (
            resource in {"wood", "wine", "marble", "crystal", "sulfur"} or building or both and bool(self.both_priority.currentData()))
        self.mode.setVisible(resource not in {"academy", "temple"})
        self.available_only.setVisible(resource not in {"academy", "temple"})
        self.policy_note.show()
        self.mode.setEnabled(editing and not building)
        self.available_only.setEnabled(editing and not building)
        self.fallback.setEnabled(editing and not building and not both and not self.available_only.isChecked())
        self.scope_button.setEnabled(not self._busy and not self._loading and bool(self._accounts))
        count = len(self.command_account_ids())
        self.scope_button.setText(f"All accounts ({count})" if self._command_account_ids is None else f"Selected accounts ({count})")
        self.policy_note.setText(
            "Choose the percentage once. Each selected city gets an independent capacity check; no resource workers are moved by this command." if building else
            "Use free citizens only; other resource production stays unchanged."
            if self.available_only.isChecked() else
            "Use free citizens first, then move workers from other production if needed. "
            "Unused donor workers are restored after a reviewed fallback."
        )
        self.targets.setEnabled(editing)
        self.targets.setVisible(not self._reviews and (
            resource in {"wood", "wine", "marble", "crystal", "sulfur"} or building
            or both and bool(self.both_priority.currentData())))
        self.preview_button.setVisible(not self._reviews)
        self.confirm_button.setVisible(bool(self._reviews))
        self.cancel_button.setVisible(bool(self._reviews))
        self.preview_button.setEnabled(editing and bool(self._target_keys))
        self.confirm_button.setEnabled(not self._busy and bool(self._reviews))
        self.cancel_button.setEnabled(not self._busy and bool(self._reviews))
        self.review_table.setVisible(bool(self._reviews) or self._blocked_review)
        self.resource_combo.setEnabled(not self._busy)
        self.refresh_button.setEnabled(not self._busy and not self._loading)
        self.history_button.setEnabled(not self._busy and not self._loading and bool(self._accounts))

    def _target_changed(self, item):
        if not 0 <= item.row() < len(self._target_keys):
            return
        key = self._target_keys[item.row()]
        if item.column() == 0:
            if item.checkState() == Qt.Checked:
                self._excluded.discard(key)
            else:
                self._excluded.add(key)
            if self._blocked_review:
                self._discard_review()

    def _target_issue(self, key, resource):
        """Explain missing observations without inferring current allocations."""
        result = self._results.get(key)
        if result is None:
            return "Inventory unavailable" if key in self._unavailable else "Inventory not loaded"
        sites = result["sites"]
        if resource in BUILDING_WORKFORCE:
            site = sites[resource]
            if not site["available"]:
                return "Building worker slider unavailable"
            if type(site.get("maximum")) is not int:
                return "Building capacity unknown"
            return None
        for kind in ("resource", "tradegood"):
            site = sites[kind]
            if not site["available"]:
                return "Resource worker slider unavailable"
            if type(site.get("current")) is not int:
                return "Current worker allocation unknown"
        # Remaining capacity/population constraints depend on the selected
        # reviewed policy and the authoritative backend planner, not a guess.
        return None

    def _render_targets(self, names):
        resource = self.resource_combo.currentData()
        chosen = set(self.command_account_ids())
        self._target_keys = []
        self._target_issues = {}
        self._nonmatching_count = 0
        for key in self._cities:
            if key[0] not in chosen:
                continue
            result = self._results.get(key)
            if result is not None:
                if resource in BUILDING_WORKFORCE:
                    site = result["sites"][resource]
                    if not site["available"] and site.get("reason") == "building_absent":
                        self._nonmatching_count += 1
                        continue
                elif resource not in ("all", "wood") and resource != result["luxury"]:
                    self._nonmatching_count += 1
                    continue
            self._target_keys.append(key)
            issue = self._target_issue(key, resource)
            if issue:
                self._target_issues[key] = issue
        self.targets.blockSignals(True)
        try:
            self.targets.setRowCount(len(self._target_keys))
            for i, key in enumerate(self._target_keys):
                aid, _cid = key
                selected = QTableWidgetItem()
                selected.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                selected.setCheckState(Qt.Unchecked if key in self._excluded else Qt.Checked)
                self.targets.setItem(i, 0, selected)
                for column, value in ((1, names[aid]), (2, self._cities[key]),
                                      (3, self._target_issues.get(key, "Ready to preview"))):
                    item = QTableWidgetItem(value)
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                    item.setToolTip(value)
                    self.targets.setItem(i, column, item)
        finally:
            self.targets.blockSignals(False)
        self._update_controls()

    def _preview(self):
        from daedalus.production_inventory import validate_priority_draft

        if not self.preview_button.isEnabled():
            return
        grouped = {}
        names = account_player_names(list(self._accounts.values()))
        blocked = [key for key in self._target_keys
                   if key not in self._excluded and key in self._target_issues]
        if blocked:
            first = blocked[0]
            reason = self._target_issues[first]
            self.status.setText(f"{len(blocked)} selected cities cannot be reviewed. "
                                f"{names[first[0]]} · {self._cities[first]}: {reason}. "
                                "Refresh or explicitly exclude affected cities. No assignments started.")
            return
        resource = self.resource_combo.currentData()
        include_extra = self.mode.currentData() == "maximum_extra"
        task = BUILDING_WORKFORCE.get(resource, "modifyProduction")
        for key in self._target_keys:
            if key in self._excluded:
                continue
            aid, cid = key
            if task != "modifyProduction":
                grouped.setdefault(aid, []).append({"city_id": cid, "draft": {"percentage": self.workforce_percentage.value()}})
                continue
            draft = {"resource": resource, "mode": "maximum", "amount": None,
                     "overcharge": include_extra,
                     "available_only": self.available_only.isChecked(),
                     "allow_fallback": self.fallback.isChecked() and not self.available_only.isChecked()}
            if resource == "all":
                draft.update(resource="wood" if self.both_priority.currentData() == "wood" else self._results[key]["luxury"],
                             mode="maximum", amount=None, allow_fallback=False, fill_both=True)
            grouped.setdefault(aid, []).append({"city_id": cid, "draft": draft})
        missing = set(self.command_account_ids()) - set(grouped)
        if missing:
            names = account_player_names(list(self._accounts.values()))
            omitted = ", ".join(names.get(aid, aid) for aid in sorted(missing))
            self.status.setText("No eligible selected cities for: " + omitted +
                                ". Change account selection or review only eligible accounts.")
            return
        try:
            if not grouped or len(grouped) > 32:
                raise ValueError("Choose 1 to 32 accounts")
            for rows in grouped.values():
                if task == "modifyProduction":
                    validate_priority_draft(rows[0]["city_id"], rows)
                else:
                    building_worker_request(task, rows)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self._discard_review()
        self._review_task = task
        self._pending_review_scope = {aid: {row["city_id"] for row in rows} for aid, rows in grouped.items()}
        self._busy = True
        self.status.setText("Preparing fresh account-scoped review…")
        self._update_controls()
        if task == "modifyProduction":
            self.preview_requested.emit(grouped)
        else:
            self.workforce_preview_requested.emit(task, grouped)

    def set_reviews(self, reviews):
        expected, self._pending_review_scope = self._pending_review_scope, None
        self._busy = False
        self._reviews = []
        names = account_player_names([{k: row.get(k) for k in ("id", "player", "world")}
                                      for row in self._accounts.values()])
        # Never authorize a subset of the frozen request, even when another
        # account has a valid ticket. Failed accounts must be explicitly removed.
        if not expected or not isinstance(reviews, list) or len(reviews) != len(expected):
            self.set_review_unavailable("Review scope changed or incomplete. Prepare a fresh preview.")
            return
        observed = set()
        failures = []
        rows = []
        for review in reviews:
            if not isinstance(review, dict):
                self.set_review_unavailable("Invalid review. Prepare a fresh preview.")
                return
            aid = review.get("account_id")
            if aid in observed or aid not in expected or aid not in self.eligible_ids():
                self.set_review_unavailable("Review account scope changed. Prepare a fresh preview.")
                return
            observed.add(aid)
            if review.get("error"):
                failures.append(f'{names[aid]}: {review["error"]}')
                continue
            if self._review_task != "modifyProduction" and review.get("task") != self._review_task:
                self.set_review_unavailable("Review operation changed. Prepare a fresh preview.")
                return
            plans = review.get("plans")
            if (not isinstance(plans, list) or any(not isinstance(plan, dict) or type(plan.get("city_id")) is not int for plan in plans)
                    or len(plans) != len(expected[aid])
                    or {plan["city_id"] for plan in plans} != expected[aid]):
                self.set_review_unavailable("Review city scope changed. Prepare a fresh preview.")
                return
            for plan in plans:
                key = (aid, plan["city_id"])
                if key not in self._results:
                    self.set_review_unavailable()
                    return
                if self._review_task != "modifyProduction":
                    rows.append([names[aid], self._cities[key],
                                 f'{plan["current"] if plan["current"] is not None else "unknown"} → {plan["target"]}',
                                 f'Capacity: {plan["maximum"]}', None, None])
                    continue
                target = "unknown" if plan["target_after"] is None else str(plan["target_after"])
                donor = "unknown" if plan["donor_after"] is None else str(plan["donor_after"])
                rows.append([names[aid], self._cities[key],
                             f'{plan["resource"]}: {plan["target_before"]} → {target}',
                             f'{plan["donor_before"]} → {donor}', plan["donor_release"], plan["shortfall"]])
        if failures:
            self._blocked_review = True
            _populate(self.review_table, rows)
            self.status.setText("No assignments started. Review blocked: " + "; ".join(failures)
                                + ". Retry or explicitly change account selection.")
            self._update_controls()
            return
        self._reviews = reviews
        _populate(self.review_table, rows)
        self.status.setText(f"Review {len(rows)} cities in {len(reviews)} accounts. No assignments started.")
        self._update_controls()

    def set_review_unavailable(self, reason=None):
        self._busy = False
        self._discard_review()
        self.status.setText(reason or "Review or dispatch unavailable. Check Tasks before retrying.")

    def _confirm(self):
        if not self.confirm_button.isEnabled():
            return
        if any(r["deadline"] <= time.monotonic() for r in self._reviews):
            self._discard_review()
            self.status.setText("Review expired; prepare a new preview.")
            return
        reviews = self._reviews
        count = sum(len(r["plans"]) for r in reviews)
        task = self._review_task
        self._busy = True
        self._update_controls()
        accepted = QMessageBox.question(self, "Confirm production allocation",
                f"Apply the reviewed allocation to {count} cities in {len(self._reviews)} accounts? "
                + ("Other production may be reduced as shown. " if task == "modifyProduction" else "")
                + "Check Activity for results.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes
        if self._reviews is not reviews:
            return
        if not accepted or any(r["deadline"] <= time.monotonic() for r in reviews):
            self._busy = False
            if accepted:
                self.set_review_unavailable("Review expired; prepare a new preview.")
            self._update_controls()
            return
        entries = [{"account_id": r["account_id"], "task": task,
                    "preview_id": r["preview_id"]} for r in reviews]
        self._busy = True
        self._update_controls()
        self.start_requested.emit(entries)

    def set_launch_result(self, result):
        self._busy = False
        self._discard_review()
        if result.get("blocked"):
            self.status.setText("Batch blocked; no account launched. Prepare a fresh review.")
        elif result.get("halted"):
            self.status.setText("Dispatch unconfirmed. Check Activity before retrying.")
        else:
            self.status.setText(f'Received {len(result.get("submitted", []))} account launch receipts. Check per-city results.')
        self._update_controls()

    def _request_history(self):
        if not self.history_button.isEnabled():
            return
        self._busy = True
        self._update_controls()
        self.history_requested.emit(list(self._accounts))

    def set_history(self, result):
        self._busy = False
        self._history = result
        self._update_controls()
        names = account_player_names([{k: row.get(k) for k in ("id", "player", "world")}
                                      for row in self._accounts.values()])
        lines, pending = [], []
        for item in result:
            aid = item.get("account_id")
            if aid not in names:
                continue
            if item.get("error"):
                lines.append(f"{names[aid]}: unavailable")
                continue
            for run in item["runs"]:
                status = "running or needs review" if run["status"] == "prepared" else run["status"]
                lines.append(f'{names[aid]} · {status} · {run["run_id"]}')
                for city in run["cities"]:
                    city_name = self._cities.get((aid, city["city_id"]), str(city["city_id"]))
                    lines.append(f'  {city_name} · {city["resource"]}: {city["status"]}')
                    for stage in city["stages"]:
                        observed = stage.get("observed")
                        counts = f' (wood {observed["resource"]}, luxury {observed["tradegood"]})' if observed else ""
                        lines.append(f'    {stage["stage"]}: {stage["value"]} · {stage["status"]}{counts}')
                    if city["result"]:
                        r = city["result"]
                        lines.append(f'    Verified: target {r["target"]}, other resource {r["donor"]}, shortfall {r["shortfall"]}')
                if run["status"] == "prepared" and aid in self.eligible_ids():
                    pending.append((aid, run["run_id"]))
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Production execution history")
        dialog.setText("Actual receipts; pending assignments are never automatically retried.")
        dialog.setDetailedText("\n".join(lines) or "No production receipts")
        dialog.setStandardButtons(QMessageBox.Close)
        reconcile = dialog.addButton("Review actual allocations", QMessageBox.ActionRole) if pending else None
        dialog.exec()
        if reconcile is not None and dialog.clickedButton() is reconcile:
            labels = [f"{names[aid]} · {run}" for aid, run in pending]
            selected, accepted = QInputDialog.getItem(self, "Reconcile production",
                "Choose a stopped or interrupted run", labels, 0, False)
            if accepted and selected in labels:
                aid, run = pending[labels.index(selected)]
                if aid not in self.eligible_ids():
                    return
                self._busy = True
                self._update_controls()
                self.reconciliation_requested.emit({"account_id": aid, "run_id": run})

    def set_reconciliation(self, review):
        self._busy = False
        self._update_controls()
        if review["account_id"] not in self.eligible_ids():
            return
        lines = [f'{r["city_name"]}: wood {r["resource"]}, {r["luxury"]} {r["tradegood"]}'
                 for r in review["observations"]]
        if QMessageBox.question(self, "Review actual allocations",
            "\n".join(lines) + "\n\nAcknowledge these counts and clear the production fence? "
            "This does not change any workers. Any new assignment requires a fresh review.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self._busy = True
        self._update_controls()
        self.reconcile_confirmed.emit({"account_id": review["account_id"], "run_id": review["run_id"],
                                      "preview_id": review["preview_id"]})

    def set_reconciled(self, result):
        self._busy = False
        self._update_controls()
        self.status.setText("Production fence cleared. No workers were changed.")

    def set_accounts(self, accounts):
        self._accounts = {row["id"]: dict(row) for row in accounts if isinstance(row.get("id"), str)}
        if self._command_account_ids is not None:
            self._command_account_ids &= set(self._accounts)
        self._cities.clear()
        self._results.clear()
        self._unavailable.clear()
        self._busy = False
        self._history = []
        self._reconciliation = None
        self._excluded.clear()
        self._discard_review()
        self.finish_refresh()
        self._render()

    def refresh(self):
        if self._loading or self._busy:
            return
        self._loading = True
        self._discard_review()
        self.refresh_button.setEnabled(False)
        self._cities.clear()
        self._results.clear()
        self._unavailable = {(aid, None) for aid, row in self._accounts.items() if row.get("enabled") is not True}
        self._render()
        self.refresh_requested.emit(self.eligible_ids())

    def finish_refresh(self):
        self._loading = False
        self._update_controls()

    def eligible_ids(self):
        return [aid for aid, row in self._accounts.items() if row.get("enabled") is True]

    def set_cities(self, aid, cities):
        if aid not in self.eligible_ids() or not isinstance(cities, list) or len(cities) > 500:
            return []
        valid = {}
        for city in cities:
            if (not isinstance(city, dict) or type(city.get("id")) is not int
                    or not 0 < city["id"] < 10**12 or city["id"] in valid
                    or not isinstance(city.get("name"), str)):
                self.set_unavailable(aid)
                return []
            valid[city["id"]] = city["name"]
        for cid, name in valid.items():
            self._cities[aid, cid] = name
        self._render()
        return list(valid)

    def set_result(self, aid, cid, data):
        if aid not in self.eligible_ids() or (aid, cid) not in self._cities:
            return
        try:
            if not isinstance(data, dict) or data.get("account_id") != aid:
                raise ValueError("Production identity mismatch")
            clean = validate_production_inventory(cid, {k: v for k, v in data.items() if k != "account_id"})
        except ValueError:
            self.set_unavailable(aid, cid)
            return
        self._results[aid, cid] = clean
        self._unavailable.discard((aid, cid))
        self._render()

    def set_unavailable(self, aid, cid=None):
        if aid in self._accounts:
            if cid is not None:
                self._results.pop((aid, cid), None)
            self._unavailable.add((aid, cid))
            self._render()

    def _render(self):
        names = account_player_names([{k: row.get(k) for k in ("id", "player", "world")}
                                      for row in self._accounts.values()])
        selected = self.resource_combo.currentData() or "all"
        rows = []
        for (aid, cid), city in self._cities.items():
            data = self._results.get((aid, cid))
            if data is None:
                rows.append([names[aid], city, "Unavailable" if (aid, cid) in self._unavailable else "Loading…",
                             None, None, None, None])
                continue
            luxury = data["luxury"]
            if selected in ("academy", "temple"):
                kinds = [selected]
            elif selected == "all":
                kinds = ["resource", "tradegood"]
            elif selected == "wood":
                kinds = ["resource"]
            else:
                kinds = ["tradegood"] if selected == luxury else []
            for kind in kinds:
                site = data["sites"][kind]
                label = "Wood" if kind == "resource" else luxury.capitalize() if kind == "tradegood" else kind.capitalize()
                if site["available"]:
                    rows.append([names[aid], city, label, site["current"], site["maximum"], site["extra"], data["free_citizens"]])
                else:
                    rows.append([names[aid], city, label, "Absent" if site["reason"] == "building_absent" else "Unavailable",
                                 None, None, data["free_citizens"]])
        for aid, cid in sorted(self._unavailable, key=lambda v: (v[0], v[1] or 0)):
            if cid is None and aid in names:
                rows.append([names[aid], "Unavailable", None, None, None, None, None])
        _populate(self.table, rows)
        self._render_targets(names)
        self.review_table.horizontalHeaderItem(3).setText("Capacity" if selected in BUILDING_WORKFORCE else "Donor before → after")
        self.review_table.setColumnHidden(4, selected in BUILDING_WORKFORCE)
        self.review_table.setColumnHidden(5, selected in BUILDING_WORKFORCE)
        self.status.setText(f"{len(self._results)} city observations · "
                            f"{len(self._target_keys)} candidate cities · {len(self._target_issues)} need attention · "
                            f"{self._nonmatching_count} do not match the resource/building. "
                            "Unknown values are not zero.")
