"""Read-only native task monitor; all reads go through the shared HTTP client."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta

from PySide6.QtCore import QSignalBlocker, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QProgressBar,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import CaptionLabel, ComboBox, LineEdit, PushButton

from daedalus.account_display import account_player_names
from daedalus.desktop.pages import _populate, _table
from daedalus.telemetry_client import CATEGORIES


def _date(value):
    return datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M") if value is not None else "Unknown"


def _display(value):
    if value is None:
        return "Unknown"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value).replace("_", " ")


def _tree(parent, key, value):
    item = QTreeWidgetItem(parent, [key.replace("_", " ").capitalize(), "" if isinstance(value, (dict, list)) else _display(value)])
    if isinstance(value, dict):
        for k, child in value.items():
            _tree(item, k, child)
    elif isinstance(value, list):
        labels = ("Wood", "Wine", "Marble", "Crystal", "Sulfur") if key in {"resources", "requested", "remaining_approved_cap", "verified_incoming", "accepted_resources_per_run_hour"} and len(value) == 5 else None
        for i, child in enumerate(value):
            _tree(item, labels[i] if labels else str(i+1), child)


class LogicalTaskMonitor(QWidget):
    requested = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._accounts = []
        self._pages = []
        self._rows = []
        self._unavailable = []
        self._nonce = 0
        self._busy = False
        self._selected = None
        self._event_cursor = None
        self._enabled = False
        self._older = False
        self._detail_next = False
        self._scope_key = None
        self._request_action = None
        self._refresh_failed = False
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        controls = QHBoxLayout()
        self.account = ComboBox()
        self.account.setAccessibleName("Task account")
        self.status = ComboBox()
        self.status.setAccessibleName("Task category")
        self.status.addItems(["All", "Active", "Waiting", "Needs attention", "History"])
        self.world = ComboBox()
        self.world.setAccessibleName("Task world")
        self.world.addItem("All worlds", userData=None)
        self.search = LineEdit()
        self.search.setPlaceholderText("Search operation or account")
        self.search.setAccessibleName("Search tasks")
        self.refresh = PushButton("Refresh")
        for widget in (self.account, self.world, self.status):
            controls.addWidget(widget)
        root.addLayout(controls)
        filters = QHBoxLayout()
        self.since = LineEdit()
        self.since.setPlaceholderText("From YYYY-MM-DD")
        self.since.setAccessibleName("From date")
        self.until = LineEdit()
        self.until.setPlaceholderText("Through YYYY-MM-DD")
        self.until.setAccessibleName("Through date")
        for widget in (self.search, self.since, self.until, self.refresh):
            filters.addWidget(widget)
        root.addLayout(filters)
        self.summary = CaptionLabel("No task observations loaded.")
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)
        self.table = _table(["Account / world", "Operation", "Execution", "Receipt", "Queue / stage", "Last observation"])
        self.table.setSortingEnabled(False)
        self.table.setAccessibleName("Logical tasks")
        self.table.setMinimumHeight(100)
        root.addWidget(self.table, 2)
        pagination = QHBoxLayout()
        self.older = PushButton("Older")
        self.export = PushButton("Copy CSV")
        self.older.setEnabled(False)
        self.export.setEnabled(False)
        pagination.addWidget(self.older)
        pagination.addWidget(self.export)
        pagination.addStretch()
        root.addLayout(pagination)
        self.tabs = QTabWidget()
        self.views = {}
        for name in ("Activities", "Statistics", "Configuration", "Runs & recovery", "Technical receipts"):
            tree = QTreeWidget()
            tree.setHeaderLabels(["Observation", "Value"])
            tree.setAccessibleName(name)
            tree.setRootIsDecorated(True)
            tree.setMinimumHeight(90)
            self.tabs.addTab(tree, name)
            self.views[name] = tree
        root.addWidget(self.tabs, 3)
        self.more_events = PushButton("Older activities")
        self.more_events.setEnabled(False)
        root.addWidget(self.more_events)
        self.account.currentIndexChanged.connect(self._reload)
        self.status.currentIndexChanged.connect(self._reload)
        self.world.currentIndexChanged.connect(self._reload)
        self.since.editingFinished.connect(self._reload)
        self.until.editingFinished.connect(self._reload)
        self.search.textChanged.connect(self._render)
        self.refresh.clicked.connect(self._reload)
        self.older.clicked.connect(self._load_older)
        self.export.clicked.connect(self._export)
        self.table.itemSelectionChanged.connect(self._select)
        self.more_events.clicked.connect(lambda: self._detail(self._event_cursor))
        self.timer = QTimer(self)
        self.timer.setInterval(15000)
        self.timer.timeout.connect(self._poll)
        self.timer.start()

    def set_enabled(self, enabled):
        self._enabled = enabled
        self.setVisible(enabled)
        if not enabled:
            self._invalidate()

    def set_accounts(self, accounts):
        rows = [{k: a[k] for k in ("id", "player", "world", "label") if k in a}
                for a in accounts if isinstance(a, dict) and isinstance(a.get("id"), str)]
        if rows == self._accounts:
            return
        self._accounts = rows
        names = account_player_names(rows)
        current = self.account.currentData()
        with QSignalBlocker(self.account):
            self.account.clear()
            self.account.addItem("All selected accounts", userData=None)
            for row in rows:
                self.account.addItem(names[row["id"]], userData=row["id"])
            self.account.setCurrentIndex(next((i+1 for i, r in enumerate(rows) if r["id"] == current), 0))
        old_world = self.world.currentData()
        worlds = sorted({str(r["world"]) for r in rows if r.get("world")})
        with QSignalBlocker(self.world):
            self.world.clear()
            self.world.addItem("All worlds", userData=None)
            for world in worlds:
                self.world.addItem(world, userData=world)
            self.world.setCurrentIndex(worlds.index(old_world)+1 if old_world in worlds else 0)
        self._invalidate()

    def _invalidate(self):
        self._nonce += 1
        self._busy = False
        self._pages = []
        self._unavailable = []
        self._selected = None
        self._older = False
        self._detail_next = False
        self._scope_key = None
        self._request_action = None
        self._refresh_failed = False
        self._clear_detail()
        self._render()

    def _scope(self):
        current = self.account.currentData()
        world = self.world.currentData()
        return [r["id"] for r in self._accounts if (current is None or r["id"] == current)
                and (world is None or r.get("world") == world)]

    def _filters(self):
        try:
            since = int(datetime.strptime(self.since.text(), "%Y-%m-%d").timestamp()) if self.since.text() else None
            until = int((datetime.strptime(self.until.text(), "%Y-%m-%d")+timedelta(days=1)).timestamp())-1 if self.until.text() else None
            if (since is not None and since < 0) or (until is not None and until < 0) or (since is not None and until is not None and since > until):
                raise ValueError
        except (ValueError, OverflowError, OSError):
            self.summary.setText("Enter a valid date range (YYYY-MM-DD).")
            return None
        return {"status": CATEGORIES[max(self.status.currentIndex(), 0)], "since": since, "until": until}

    def _send(self, action, **payload):
        self._nonce += 1
        self._busy = True
        self._request_action = action
        self.older.setEnabled(False)
        self.more_events.setEnabled(False)
        self.requested.emit(action, {"nonce": self._nonce, **payload})

    def _reload(self, *_):
        filters = self._filters()
        scope = self._scope()
        key = (tuple(scope), tuple(filters.items())) if filters is not None else None
        if key != self._scope_key or key is None:
            self._invalidate()
            self._scope_key = key
        if filters is None:
            self.summary.setText("Enter a valid date range (YYYY-MM-DD).")
        elif self._enabled and scope and not self._busy:
            self._send("logical_tasks_scope", account_ids=scope, **filters)

    def _poll(self):
        if self._enabled and self.isVisible() and not self._busy and not self._older and self._scope():
            if self._selected and self._detail_next:
                self._detail_next = False
                self._detail()
            else:
                self._detail_next = bool(self._selected)
                self._reload()

    def _load_older(self):
        if self._busy:
            return
        page = next((p for p in self._pages if p["next_cursor"]
                     and p["account_id"] not in self._unavailable), None)
        filters = self._filters()
        if page and filters is not None:
            self._older = True
            self._send("logical_task_page", account_id=page["account_id"], cursor=page["next_cursor"], **filters)

    def _render(self, *_):
        names = account_player_names(self._accounts)
        worlds = {r["id"]:str(r.get("world","")) for r in self._accounts}
        needle = self.search.text().strip().casefold()
        rows = [(p["account_id"], r) for p in self._pages for r in p["tasks"]
                if needle in (names.get(p["account_id"], "")+" "+worlds.get(p["account_id"],"")+" "+r["operation"]).casefold()]
        rows.sort(key=lambda row: row[1]["last_observed_at"], reverse=True)
        self._rows = rows
        with QSignalBlocker(self.table):
            _populate(self.table, [[names.get(a, a)+" · "+worlds.get(a,""), r["operation"],
                                   r["execution_status"] or "Unknown", r["receipt_status"],
                                   ("Stale" if a in self._unavailable else
                                    r["queue"]["position"] if r["queue"] else
                                    (r.get("latest_run_metrics") or {}).get("stage")),
                                   _date(r["last_observed_at"])] for a, r in rows])
            selected = next((i for i, (a, r) in enumerate(rows)
                             if (a, r["logical_task_id"]) == self._selected), None)
            if selected is not None:
                self.table.selectRow(selected)
            else:
                self.table.clearSelection()
                if self._selected is not None:
                    self._selected = None
                    self._clear_detail()
        fresh = [p for p in self._pages if p["account_id"] not in self._unavailable]
        counts = [sum(p["summary"][c] for p in fresh) for c in CATEGORIES[1:]]
        notes = ["Partial observations — not proof of game effects."]
        if fresh:
            notes.insert(0, f"Active {counts[0]} · Waiting {counts[1]} · Attention {counts[2]} · History {counts[3]}")
        if self._unavailable:
            notes.append(f"{len(self._unavailable)} account(s) unavailable; retained rows are stale.")
        if self._refresh_failed:
            notes.append("Refresh failed; refresh to retry.")
        if any(p["observation_degraded"] for p in self._pages):
            notes.append("Observation gaps reported.")
        self.summary.setText(" ".join(notes))
        self.older.setEnabled(not self._busy and any(
            p["next_cursor"] and p["account_id"] not in self._unavailable for p in self._pages))
        self.more_events.setEnabled(not self._busy and bool(self._event_cursor)
                                   and self._selected is not None
                                   and self._selected[0] not in self._unavailable)
        self.export.setEnabled(bool(rows) and not self._unavailable)

    def _clear_detail(self):
        for view in self.views.values():
            view.clear()
        self._event_cursor = None
        self.more_events.setEnabled(False)

    def _select(self):
        index = self.table.currentRow()
        if not 0 <= index < len(self._rows):
            return
        account, row = self._rows[index]
        self._selected = (account, row["logical_task_id"])
        self._clear_detail()
        self._detail()

    def _detail(self, cursor=None):
        if self._selected and self._selected[0] not in self._unavailable:
            self._send("logical_task_detail", account_id=self._selected[0], logical_id=self._selected[1], cursor=cursor)

    def accept(self, action, request, result):
        if request["nonce"] != self._nonce:
            return
        self._busy = False
        self._older = False
        self._request_action = None
        self._refresh_failed = False
        if action == "logical_tasks_scope":
            scope = set(self._scope())
            self._unavailable = [aid for aid in result["unavailable"] if aid in scope]
            retainable = set(result.get("retainable", [])) & set(self._unavailable)
            previous = {p["account_id"]: p for p in self._pages}
            fresh = {p["account_id"]: p for p in result["pages"] if p["account_id"] in scope}
            self._pages = [fresh[aid] if aid in fresh else previous[aid]
                           for aid in self._scope()
                           if aid in fresh or (aid in retainable and aid in previous)]
            if self._selected and self._selected[0] in self._unavailable:
                self._clear_detail()
            self._render()
        elif action == "logical_task_page":
            for page in self._pages:
                if page["account_id"] == result["account_id"]:
                    known = {r["logical_task_id"] for r in page["tasks"]}
                    page["tasks"].extend(r for r in result["tasks"] if r["logical_task_id"] not in known)
                    page["tasks"] = page["tasks"][:500]
                    page["next_cursor"] = result["next_cursor"] if len(page["tasks"])<500 else None
            self._render()
        elif action == "logical_task_detail":
            detail, timeline = result["detail"], result["timeline"]
            if self._selected != (detail["account_id"], detail["logical_task_id"]):
                return
            for name, view in self.views.items():
                if name != "Activities" or not request.get("cursor"):
                    view.clear()
            for event in timeline["events"][:max(0,500-self.views["Activities"].topLevelItemCount())]:
                _tree(self.views["Activities"], _date(event["observed_at"])+" — "+event.get("kind", event.get("receipt_status", "")),
                      event.get("data", {"receipt": event.get("receipt_status")}))
            for key, value in (detail["domain_metrics"] or {"metrics": None}).items():
                _tree(self.views["Statistics"], key, value)
            fixed=(detail["domain_metrics"] or {}).get("fixed_transport") or {}
            requested, accepted = fixed.get("requested"), (fixed.get("accepted") or {}).get("resources")
            if (not fixed.get("uncertain") and isinstance(requested,list) and isinstance(accepted,list)
                    and len(requested)==len(accepted)==5
                    and all(type(n) is int and type(a) is int and 0<=a<=n for n,a in zip(requested,accepted))):
                tree=self.views["Statistics"]
                group=QTreeWidgetItem(tree,["Accepted cargo / approved target","Not delivery"])
                for resource,n,a in zip(("Wood","Wine","Marble","Crystal","Sulfur"),requested,accepted):
                    if n:
                        item=QTreeWidgetItem(group,[resource,f"{a:,} / {n:,}"])
                        bar=QProgressBar()
                        bar.setRange(0,1000)
                        bar.setValue(a*1000//n)
                        bar.setFormat(f"{a:,} / {n:,}")
                        bar.setAccessibleName(f"{resource} accepted cargo / approved target")
                        tree.setItemWidget(item,1,bar)
                group.setExpanded(True)
            for key, value in (detail["configuration"] or {"configuration": None}).items():
                _tree(self.views["Configuration"], key, value)
            for run in detail["runs"]:
                _tree(self.views["Runs & recovery"], run["run_id"], run)
            for key in ("receipt_status", "execution_status", "observation_gap", "timeline_truncated", "observation_degraded"):
                _tree(self.views["Technical receipts"], key, detail[key])
            self._event_cursor = timeline["next_cursor"] if self.views["Activities"].topLevelItemCount()<500 else None
            self._render()

    def unavailable(self, request, *, skipped=False):
        if request["nonce"] == self._nonce:
            self._busy = False
            self._older = False
            action, self._request_action = self._request_action, None
            self._refresh_failed = True
            # The caller cannot distinguish authorization failure from a
            # transport error here. Do not retain unverified account data.
            if not skipped and action == "logical_tasks_scope":
                self._pages = []
                self._unavailable = self._scope()
                self._selected = None
                self._clear_detail()
            elif not skipped and action in {"logical_task_page", "logical_task_detail"}:
                account = request.get("account_id")
                if account in self._scope():
                    self._pages = [p for p in self._pages if p["account_id"] != account]
                    self._unavailable = list(dict.fromkeys([*self._unavailable, account]))
                    if self._selected and self._selected[0] == account:
                        self._selected = None
                        self._clear_detail()
            self._render()

    def _export(self):
        if self._unavailable:
            return
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["account", "logical_task_id", "operation", "receipt", "execution", "last observed"])
        names = account_player_names(self._accounts)
        for account, row in self._rows:
            name = names.get(account, account)
            if name.lstrip().startswith(("=", "+", "-", "@")):
                name = "'"+name
            writer.writerow([name, row["logical_task_id"], row["operation"], row["receipt_status"], row["execution_status"], _date(row["last_observed_at"])])
        QApplication.clipboard().setText(output.getvalue())
