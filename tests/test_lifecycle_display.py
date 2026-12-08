"""Contract and actual native table regressions using synthetic lifecycle fields."""
import pytest

from daedalus.lifecycle_display import display_session, lifecycle_display


def ready():
    return {"version": 1, "revision": 2, "observed_at": 1000, "freshness": "fresh",
            "process": "running", "desired": "running", "authentication": "verified",
            "policy": "enabled", "credentials": "unknown", "readiness": "ready",
            "reason": "none"}


def test_legacy_and_invalid_status_do_not_confuse_authentication():
    assert display_session({"session_status": "authenticated"}) == "authenticated"
    account = {"session_status": "authenticated", "lifecycle": ready()}
    assert display_session(account) == "authenticated"
    for change in ({"version": 2}, {"freshness": "stale"}, {"process": "conflict"},
                   {"reason": "identity_mismatch"}, {"policy": "paused"}):
        assert display_session({**account, "lifecycle": {**ready(), **change}}) == "unknown"
    assert lifecycle_display({**account, "lifecycle": None})["worker"] == "unknown"


def test_actual_accounts_table_fresh_stale_legacy():
    pytest.importorskip("PySide6")
    pytest.importorskip("qfluentwidgets")
    from PySide6.QtWidgets import QApplication

    from daedalus.desktop.pages import AccountsPage

    app = QApplication.instance() or QApplication([])
    page = AccountsPage()
    account = {"id": "alpha", "world": "s1-en", "player": "Synthetic", "enabled": True,
               "session_status": "authenticated", "lifecycle": ready()}
    try:
        page.set_accounts([account])
        page.set_connected_ids([])
        assert page.table.item(0, 4).text() == "✓"
        assert page.table.item(0, 5).text() == "✓"
        assert "Readiness: ready" in page.table.item(0, 4).toolTip()
        page.set_accounts([{**account, "lifecycle": {**ready(), "freshness": "stale"}}])
        assert page.table.item(0, 4).text() == "?"
        assert page.table.item(0, 5).text() == "?"
        page.set_accounts([{key: value for key, value in account.items() if key != "lifecycle"}])
        assert page.table.item(0, 4).text() == "✓"
        assert page.table.item(0, 5).text() == "✕"
    finally:
        page.close()
        app.processEvents()
