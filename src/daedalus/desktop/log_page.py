"""Bounded, nonsecret desktop activity and opt-in technical diagnostics.

This is local client activity, never a substitute for authoritative server
request history. A compact timeline is the primary view; raw logs stay behind
Advanced diagnostics.
"""
from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    ComboBox,
    LineEdit,
    PushButton,
)

from daedalus.account_display import account_player_names
from daedalus.desktop.design_system import PageHeading
from daedalus.desktop.logical_tasks import LogicalTaskMonitor

_EVENTS = {
    "military inventory refreshed": ("Military inventory refreshed", "Current troops and fleets were received from the authenticated account."),
    "military movements refreshed": ("Military movements refreshed", "Current movements were received from the authenticated account."),
    "backend military_overview request failed": ("Military inventory unavailable", "The backend could not verify current troops and fleets. Check account connection and retry the military refresh."),
    "backend military_movements request failed": ("Military movements unavailable", "The backend could not verify current movements. Check account connection and retry."),
    "connected to daedalus api": ("Connection established", "Your backend is available."),
    "accounts refreshed": ("Accounts refreshed", "Account status was updated."),
    "warehouse snapshot report updated": (
        "Warehouse report refreshed", "A new read-only warehouse snapshot is available."
    ),
    "multi-account warehouse report updated": (
        "Combined warehouses refreshed", "All requested accounts returned warehouse data."
    ),
    "multi-account warehouse report partial": (
        "Partial warehouse refresh", "Some requested accounts did not return warehouse data."
    ),
    "multi-account warehouse report unavailable": (
        "Warehouse refresh unavailable", "No requested account returned warehouse data."
    ),
    "backend native_login_complete request failed": (
        "Server rejected game login",
        "The encrypted session was not accepted. Visible Chrome recovery is attempted once with a new ticket.",
    ),
    "backend native_login_start request failed": (
        "Server could not prepare game login",
        "The selected account or worker is not ready for a new login ticket. Review account ownership.",
    ),
    "backend native_login_cancel request failed": (
        "Game login cancellation was rejected",
        "The one-use handoff may have expired. Review the account before another attempt.",
    ),
    "server declined headless cookie handoff": (
        "Visible browser recovery required",
        "The saved headless session failed server verification. A new visible Chrome attempt is queued.",
    ),
    "isolated gameforge sign-in failed": (
        "Gameforge sign-in unsuccessful",
        "Chrome or Gameforge login could not finish. Review the sign-in stages and retry.",
    ),
    "isolated selenium login exceeded": (
        "Gameforge sign-in timed out",
        "Chrome was terminated after its watchdog deadline; retry or inspect Chrome installation.",
    ),
    "saved gameforge login unavailable": (
        "Saved credentials unavailable",
        "Enter the account's Gameforge credentials in the secure prompt.",
    ),
    "backend task_start request failed": (
        "Action needs attention", "Review Activity before retrying the automation."
    ),
    "managed tasks refreshed": ("Automations refreshed", "Running tasks and request history were checked."),
    "multi-account read-only managed task statuses refreshed": (
        "All-account status refreshed", "Read-only task status was checked across accounts."
    ),
    "task operation acknowledged": (
        "Automation response received", "Review the task status for authoritative confirmation."
    ),
}


# Only reviewed, nonsecret stages emitted by the isolated browser helper are
# eligible for display. Do not display arbitrary subprocess diagnostics.
_LOGIN_STAGES = {
    "sign_in_requested": "Sign-in requested",
    "backend_handoff_requested": "Preparing secure server handoff",
    "backend_handoff_ready": "Secure server handoff prepared",
    "helper_starting": "Starting isolated login helper",
    "helper_running": "Isolated login helper started",
    "resolving_saved_login": "Checking saved Gameforge credentials",
    "keychain_unavailable": "Mac Keychain unavailable",
    "launching_chrome": "Launching Chrome",
    "starting_headless_browser": "Starting background Chrome",
    "checking_saved_session": "Checking saved world session",
    "saved_session_expired": "Saved world session unavailable; checking saved credentials",
    "saved_session_restored": "Saved world session restored",
    "headless_login": "Trying background Gameforge login",
    "opening_lobby": "Opening Gameforge lobby",
    "lobby_loaded": "Gameforge lobby loaded",
    "waiting_for_login_form": "Waiting for the login form",
    "login_submitted": "Gameforge login form submitted",
    "sign_in_tab_selected": "Gameforge sign-in tab selected",
    "sign_in_tab_not_found": "Gameforge sign-in form unavailable; visible help required",
    "lobby_session_active": "Existing lobby session found",
    "waiting_for_world": "Waiting for the selected game world",
    "play_clicked": "Opening selected game world",
    "world_ready": "Selected game world opened",
    "world_cookie_ready": "World session obtained; awaiting server verification",
    "headless_login_failed": "Background login failed",
    "opening_visible_captcha": "CAPTCHA detected; opening visible Chrome",
    "opening_visible_recovery": "Opening visible Chrome after login failure",
    "opening_visible_browser": "Starting visible Chrome",
    "visible_captcha_login": "Continuing in visible Chrome",
    "captcha_required": "CAPTCHA requires manual completion",
    "captcha_resolved": "CAPTCHA completed",
    "manual_login_required": "Manual sign-in needed in visible Chrome",
    "login_form_timeout": "Gameforge login form timed out",
    "browser_navigation_error": "Chrome could not navigate the login page",
    "visible_login_failed": "Visible login recovery failed",
    "helper_protocol_error": "Login helper returned invalid data",
    "helper_exited_early": "Login helper stopped unexpectedly",
    "helper_start_failed": "Isolated login helper could not start",
    "keychain_save_failed": "Secure login backup could not be saved",
    "credentials_required": "Saved login unavailable; credentials required",
    "handoff_verifying": "Waiting for independent server verification",
    "handoff_verified": "Game session verified; worker reconnected",
    "handoff_saved": "Game session verified and saved; worker not connected",
    "server_rejected_headless": "Server rejected headless session; visible retry queued",
    "handoff_failed": "Game session could not be verified",
    "sign_in_cancelled": "Sign-in cancelled",
    "sign_in_finished": "Sign-in attempt finished",
}


def _login_stage_severity(stage: str) -> str:
    if stage in {
        "headless_login_failed", "helper_exited_early", "helper_protocol_error",
        "keychain_unavailable", "keychain_save_failed", "login_form_timeout",
        "browser_navigation_error", "manual_login_required", "credentials_required",
        "server_rejected_headless",
    }:
        return "Warning"
    if stage in {"visible_login_failed", "helper_start_failed", "handoff_failed"}:
        return "Error"
    return "Information"


class DesktopLogsPage(QWidget):
    """Dedicated always-visible, bounded client diagnostics; no raw server logs."""

    def __init__(self, source, parent=None):
        super().__init__(parent)
        self.setObjectName("desktop_logs_page")
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.addWidget(PageHeading("Logs", "Live local sign-in stages and reviewed diagnostics.", self))
        root.addWidget(BodyLabel("Recent activity"))
        self.timeline = QPlainTextEdit(self)
        self.timeline.setReadOnly(True)
        self.timeline.setMaximumBlockCount(250)
        root.addWidget(self.timeline, 1)
        root.addWidget(BodyLabel("Technical diagnostics"))
        self.log_view = QPlainTextEdit(self)
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(2000)
        self.log_view.setFont(source.log_view.font())
        root.addWidget(self.log_view, 2)
        note = CaptionLabel("Local client diagnostics only. Server task receipts remain in Tasks.")
        note.setWordWrap(True)
        root.addWidget(note)
        for original, target in ((source.timeline, self.timeline), (source.log_view, self.log_view)):
            def sync(original=original, target=target):
                target.setPlainText(original.toPlainText())
                target.verticalScrollBar().setValue(target.verticalScrollBar().maximum())
            original.textChanged.connect(sync)
            sync()


class LogPage(QWidget):
    server_activity_requested = Signal(str, object, str)
    server_activity_scope_requested = Signal(object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("log_page")
        self._events: list[tuple[str, str, str, str, str]] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(9)
        root.addWidget(PageHeading(
            "Tasks", "Observed tasks and technical activity across your selected accounts.", self
        ))
        self.monitor = LogicalTaskMonitor(self)
        root.addWidget(self.monitor, 4)
        self.monitor.hide()
        self.technical_toggle = PushButton("Technical receipts and diagnostics")
        root.addWidget(self.technical_toggle)
        self.technical_toggle.hide()
        self.technical = QWidget(self)
        root.addWidget(self.technical, 3)
        self.technical_toggle.clicked.connect(lambda: self.technical.setVisible(not self.technical.isVisible()))
        root = QVBoxLayout(self.technical)
        root.setContentsMargins(0, 0, 0, 0)
        note = CaptionLabel(
            "This is a local, bounded activity timeline, not a complete server audit. "
            "For task request IDs and uncertain launches, use Automations → History."
        )
        note.setWordWrap(True)
        self.timeline_explanation = note
        self.setToolTip(note.text())
        filters = QHBoxLayout()
        filters.addWidget(BodyLabel("Show"))
        self.severity_combo = ComboBox()
        self.severity_combo.addItems(["All events", "Information", "Warnings", "Errors"])
        self.severity_combo.currentIndexChanged.connect(self._render_events)
        filters.addWidget(self.severity_combo)
        filters.addWidget(BodyLabel("Type"))
        self.type_combo = ComboBox()
        self.type_combo.addItems([
            "All types", "Connection", "Accounts", "Warehouses", "Automations", "Other"
        ])
        self.type_combo.currentIndexChanged.connect(self._render_events)
        filters.addWidget(self.type_combo)
        filters.addStretch()
        self.diagnostics_button = PushButton("Diagnostics ▾")
        self.diagnostics_button.clicked.connect(self._toggle_diagnostics)
        filters.addWidget(self.diagnostics_button)
        root.addLayout(filters)
        self.timeline = QPlainTextEdit(self)
        self.timeline.setObjectName("activity_timeline")
        self.timeline.setReadOnly(True)
        self.timeline.setAccessibleName("Recent local Daedalus activity")
        self.timeline.setMaximumBlockCount(250)
        self.timeline.setPlainText("No local activity yet. Connect to see status updates.")
        self.timeline.setMinimumHeight(85)
        root.addWidget(self.timeline, 1)
        server_controls = QHBoxLayout()
        server_controls.addWidget(BodyLabel("Server receipts"))
        self.server_account = ComboBox()
        self.server_account.setAccessibleName("Server activity account")
        self.server_status = ComboBox()
        self.server_status.addItems(["All statuses", "Started", "Rejected", "Unconfirmed", "Dispatching", "Operator reconciled", "Queued", "Canceled"])
        self.server_status.setAccessibleName("Server receipt status")
        self.server_refresh = PushButton("Refresh")
        self.server_older = PushButton("Older")
        self.server_copy = PushButton("Copy CSV")
        for widget in (self.server_account, self.server_status, self.server_refresh, self.server_older, self.server_copy):
            server_controls.addWidget(widget)
        root.addLayout(server_controls)
        self.server_search = LineEdit()
        self.server_search.setAccessibleName("Find task or request ID in the loaded receipt page")
        self.server_search.setPlaceholderText("Find task or request ID on this page")
        self.server_search.setClearButtonEnabled(True)
        self.server_search.setMaxLength(120)
        root.addWidget(self.server_search)
        self.server_note = CaptionLabel("Server request history only; raw engine logs remain host-local.")
        self.server_note.setWordWrap(True)
        root.addWidget(self.server_note)
        self.server_timeline = QPlainTextEdit()
        self.server_timeline.setReadOnly(True)
        self.server_timeline.setMaximumBlockCount(700)
        self.server_timeline.setAccessibleName("Server task receipt history")
        self.server_timeline.setMinimumHeight(85)
        root.addWidget(self.server_timeline, 2)
        self._server_names = {}
        self._server_group_request = None
        self._server_group_partial = False
        self._server_ids = []
        self._server_identity = frozenset()
        self._server_loaded = False
        self._server_stale = False
        self._server_rows = []
        self._server_before = None
        self._server_requested = None
        self.server_account.currentIndexChanged.connect(self._server_reset)
        self.server_status.currentIndexChanged.connect(self._server_reset)
        self.server_refresh.clicked.connect(self._server_refresh_current)
        self.server_older.clicked.connect(self._server_load_older)
        self.server_copy.clicked.connect(self._server_export)
        self.server_search.textChanged.connect(self._render_server_page)
        self._server_controls()
        self.log_view = QPlainTextEdit(self)
        self.log_view.setObjectName("advanced_diagnostics")
        self.log_view.setReadOnly(True)
        self.log_view.setAccessibleName("Advanced bounded technical diagnostics")
        self.log_view.setMaximumBlockCount(2000)
        font = self.log_view.font()
        font.setFamily("Menlo")
        font.setPointSize(11)
        self.log_view.setFont(font)
        self.log_view.hide()
        root.addWidget(self.log_view, 1)

    def set_telemetry_enabled(self, enabled):
        self.monitor.set_enabled(enabled)
        self.technical_toggle.setVisible(enabled)
        self.technical.setVisible(not enabled)

    def set_accounts(self, accounts):
        self.monitor.set_accounts(accounts)
        previous = self.server_account.currentData()
        rows = [row for row in accounts if isinstance(row, dict) and isinstance(row.get("id"), str)]
        names = account_player_names(rows)
        with QSignalBlocker(self.server_account):
            self.server_account.clear()
            for row in rows:
                self.server_account.addItem(names[row["id"]], userData=row["id"])
            if 1 < len(rows) <= 32:
                self.server_account.addItem("All selected accounts", userData=":all")
            self.server_account.setCurrentIndex(next(
                (i for i in range(self.server_account.count()) if self.server_account.itemData(i) == previous),
                0 if rows else -1))
        self.server_account.setToolTip("Combined history supports up to 32 selected accounts. Narrow the working scope for a combined view." if len(rows) > 32 else "Choose one account for full paginated history, or all selected accounts for recent receipts.")
        self._server_names = names
        self._server_ids = [row["id"] for row in rows]
        identity = frozenset((row["id"], row.get("world"), row.get("player")) for row in rows)
        if identity != self._server_identity or self.server_account.currentData() != previous:
            self._server_clear()
        self._server_identity = identity
        self._server_controls()

    def invalidate_server_activity(self):
        """Release a pending read when its application scope generation changes."""
        if self._server_requested is not None:
            self.set_server_activity_unavailable(*self._server_requested)
        if self._server_group_request is not None:
            self.set_server_activity_scope_unavailable(self._server_group_request)

    def reset_backend_context(self):
        """Discard receipts even if a replacement connection uses identical account IDs."""
        self.monitor.reset_backend_context()
        self._server_clear()
        self._server_controls()

    def _server_filter(self):
        return ("all", "started", "rejected", "unconfirmed", "dispatching",
                "operator_reconciled", "queued", "canceled")[max(0, self.server_status.currentIndex())]

    def _server_controls(self):
        idle = self._server_requested is None and self._server_group_request is None
        self.server_refresh.setEnabled(bool(self._server_ids) and idle)
        self.server_older.setEnabled(self._server_before is not None and idle)
        self.server_copy.setEnabled(bool(self._matching_server_rows()) and idle and not self._server_group_partial)
        self.server_search.setEnabled(self._server_loaded)

    def _server_clear(self):
        self._server_loaded = False
        self._server_stale = False
        self._server_rows = []
        self._server_before = None
        self._server_requested = None
        self._server_group_request = None
        self._server_group_partial = False
        with QSignalBlocker(self.server_search):
            self.server_search.clear()
        self.server_timeline.setPlainText("Select an account and refresh its server receipts.")
        self.server_note.setText("Server request history only; raw engine logs remain host-local.")

    def _server_reset(self, *_args):
        self._server_clear()
        self._server_load(None)

    def _server_refresh_current(self):
        if self._server_requested is None:
            self._server_load(None)

    def _server_load_older(self):
        if self._server_before is not None:
            self._server_load(self._server_before)

    def _server_load(self, before):
        if self._server_requested is not None or self._server_group_request is not None:
            return
        account = self.server_account.currentData()
        if not account:
            self._server_controls()
            return
        status = self._server_filter()
        if account == ":all":
            request = {"account_ids": list(self._server_ids), "status": status, "nonce": str(uuid.uuid4())}
            self._server_group_request = request
            self.server_note.setText("Loading latest receipts from each selected account…")
            self._server_loaded = False
            self._server_rows = []
            self.server_timeline.setPlainText("Waiting for current account receipts…")
            self._server_controls()
            self.server_activity_scope_requested.emit(request)
            return
        self._server_requested = (account, before, status)
        self.server_note.setText("Loading server receipts… Showing the last successful page."
                                 if self._server_loaded else "Loading server receipts…")
        self._server_controls()
        self.server_activity_requested.emit(account, before, status)

    @staticmethod
    def _server_time(value):
        if value is None:
            return "Unknown"
        try:
            return datetime.fromtimestamp(value).strftime("%Y-%m-%d %H:%M:%S")
        except (ValueError, OverflowError, OSError):
            return "Unknown"

    def set_server_activity(self, result, before, status):
        key = (result.get("account_id"), before, status)
        if key != self._server_requested or key[0] != self.server_account.currentData() or status != self._server_filter():
            return
        self._server_requested = None
        self._server_loaded = True
        self._server_stale = False
        self._server_rows = result["events"]
        self._server_before = result["next_before"]
        self._render_server_page()
        self.server_note.setText("Showing a page of server receipts. Started is a dispatch receipt, not proof of completion.")

    def set_server_activity_scope(self, result, request):
        if self._server_group_request != request or self.server_account.currentData() != ":all":
            return
        from daedalus.activity_history import validate_activity_page

        try:
            ids = request["account_ids"]
            pages, missing = result["pages"], result["unavailable"]
            if not isinstance(pages, list) or not isinstance(missing, list):
                raise TypeError("Invalid receipt scope")
            returned = [page["account_id"] for page in pages]
            if (len(returned + missing) != len(ids) or set(returned + missing) != set(ids)):
                raise ValueError("Invalid receipt scope")
            rows = []
            for page in pages:
                aid = page["account_id"]
                validated = validate_activity_page(page, aid, None, 10, request["status"])
                rows.extend(dict(row, account_id=aid) for row in validated["events"])
        except (KeyError, TypeError, ValueError):
            self.set_server_activity_scope_unavailable(request)
            return
        self._server_group_request = None
        self._server_loaded = True
        self._server_stale = False
        self._server_group_partial = bool(missing)
        self._server_rows = rows
        self._server_before = None
        self._render_server_page()
        note = (f"Latest 10 receipts per account · {len(pages)}/{len(ids)} accounts available. "
                "Select an individual account for older pages. Started does not prove completion.")
        if missing:
            note += " Unavailable: " + ", ".join(self._server_names.get(a, a) for a in missing)
            note += ". Partial results cannot be exported."
        self.server_note.setText(note)

    def set_server_activity_scope_unavailable(self, request):
        if self._server_group_request != request:
            return
        self._server_clear()
        self.server_note.setText("Combined receipt history unavailable. Refresh to retry.")
        self._server_controls()

    def _matching_server_rows(self):
        query = self.server_search.text().strip().casefold().replace("_", " ")
        return [row for row in self._server_rows if not query or any(
            query in str(row.get(key, "")).casefold().replace("_", " ") for key in ("request_id", "task", "status", "account_id"))]

    def _render_server_page(self, *_args):
        if not self._server_loaded:
            return
        rows = self._matching_server_rows()
        entries = [
            (f"{self._server_names.get(row['account_id'], row['account_id'])}  ·  " if "account_id" in row else "")
            + f"{self._server_time(row['updated_at'])}  ·  {row['task']}  ·  {row['status'].replace('_', ' ')}\n{row['request_id']}"
            for row in rows
        ]
        if self.server_search.text().strip():
            entries.insert(0, f"{len(rows)} of {len(self._server_rows)} receipts on this loaded page (not all server history).")
        self.server_timeline.setPlainText("\n".join(entries) or "No matching server receipts.")
        self._server_controls()

    def set_server_activity_unavailable(self, account, before, status):
        if (account, before, status) == self._server_requested:
            self._server_requested = None
            self._server_stale = self._server_loaded
            self.server_note.setText("Server receipt history unavailable. Showing the last successful page (stale). Refresh to retry."
                                     if self._server_stale else "Server receipt history unavailable. Refresh to retry.")
            self._server_controls()

    def _server_export(self):
        if not self.server_copy.isEnabled():
            return
        output = io.StringIO()
        writer = csv.writer(output)
        grouped = self.server_account.currentData() == ":all"
        writer.writerow((["account_id"] if grouped else []) + ["request_id", "task", "status", "created_at", "updated_at"])
        for row in self._matching_server_rows():
            writer.writerow(([row["account_id"]] if grouped else []) + [row["request_id"], row["task"], row["status"],
                             row["created_at"], row["updated_at"]])
        QApplication.clipboard().setText(output.getvalue())
        if grouped:
            self.server_note.setText("Latest 10 receipts per selected account, filtered as displayed, copied as CSV. Select an individual account for older pages.")
        else:
            self.server_note.setText("Last successful page (stale) copied as CSV." if self._server_stale
                                     else "Displayed page copied as CSV.")

    def _toggle_diagnostics(self) -> None:
        show = not self.log_view.isVisible()
        self.log_view.setVisible(show)
        self.diagnostics_button.setText(
            "Hide advanced diagnostics" if show else "Show advanced diagnostics"
        )

    def add_login_stage(self, stage: str) -> None:
        """Append one account sign-in step without storing secret-bearing input."""
        title = _LOGIN_STAGES.get(stage)
        if title is None:
            return
        severity = _login_stage_severity(stage)
        self._events.append((
            datetime.now().strftime("%H:%M:%S"), severity, "Accounts", title,
            {
                "handoff_saved": "Server verified this cookie and stored it securely. No game worker was attached; the account may still be marked Not connected.",
                "handoff_verified": "The authoritative server verified the session and reconnected its existing worker.",
                "handoff_failed": "Session verification or handoff failed; this is not a connected account.",
                "server_rejected_headless": "The consumed login ticket cannot be reused. A new ticket and visible Chrome recovery are required.",
                "saved_session_restored": "A local world cookie was restored. This is not yet an authenticated server worker.",
                "sign_in_finished": "The current sign-in batch ended. Check the Accounts Worker column and the result message for actual connectivity.",
            }.get(stage, "Local browser step; server verification and worker attachment are separate."),
        ))
        if len(self._events) > 250:
            del self._events[:-250]
        self._render_events()

    def add_event(self, level: str, message: str) -> None:
        """Accept only reviewed generic client events, never arbitrary payloads."""
        safe_message = message.casefold()
        known = next((key for key in _EVENTS if key in safe_message), None)
        if known:
            title, detail = _EVENTS[known]
        elif level in {"WARNING", "ERROR", "CRITICAL"}:
            title, detail = (
                ("Desktop warning", "Open Advanced diagnostics for the reviewed, nonsecret warning category.")
                if level == "WARNING" else
                ("Request failed", "Check the connection or retry a read-only refresh.")
            )
        else:
            return
        severity = "Error" if level in {"ERROR", "CRITICAL"} else (
            "Warning" if level == "WARNING" else "Information"
        )
        category = (
            "Warehouses" if "warehouse" in known.lower() else
            "Automations" if "task" in known.lower() or "automation" in known.lower()
            else "Connection" if "connect" in known.lower()
            else "Accounts" if "account" in known.lower()
            else "Other"
        ) if known else "Other"
        self._events.append((datetime.now().strftime("%H:%M"), severity, category, title, detail))
        if len(self._events) > 250:
            del self._events[:-250]
        self._render_events()

    def _render_events(self, *_args: object) -> None:
        selection = self.severity_combo.currentText()
        category_filter = self.type_combo.currentText()
        entries = [
            f"{when}  ·  {severity}  ·  {title}\n{detail}"
            for when, severity, category, title, detail in reversed(self._events)
            if (selection == "All events" or selection == severity + "s"
                or selection == severity)
            and (category_filter == "All types" or category_filter == category)
        ]
        self.timeline.setPlainText(
            "\n\n".join(entries) if entries
            else "No local activity matches this filter."
        )
