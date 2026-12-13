"""Contract and actual native table regressions using synthetic lifecycle fields."""
import pytest

from daedalus.lifecycle_display import display_session, lifecycle_display, local_worker_display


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
        assert page.table.item(0, 5).text() == "?"
        page.set_connected_ids(["alpha"])
        assert page.table.item(0, 5).text() == "✓"
        assert "Readiness: ready" in page.table.item(0, 4).toolTip()
        page.set_accounts([{**account, "lifecycle": {**ready(), "freshness": "stale"}}])
        assert page.table.item(0, 4).text() == "?"
        assert page.table.item(0, 5).text() == "?"
        page.set_accounts([{key: value for key, value in account.items() if key != "lifecycle"}])
        page.set_connected_ids([])
        assert page.table.item(0, 4).text() == "✓"
        assert page.table.item(0, 5).text() == "✕"
    finally:
        page.close()
        app.processEvents()


def test_client_freshness_decay_multi_account_isolation_and_warehouse_retention():
    pytest.importorskip("PySide6")
    pytest.importorskip("qfluentwidgets")
    from PySide6.QtWidgets import QApplication

    from daedalus.desktop.home_page import HomePage
    from daedalus.desktop.pages import AccountsPage

    # Pure adapter freshness decay via now and received_age.
    account_a = {"id": "alpha", "world": "s1-en", "player": "Alpha", "enabled": True,
                 "session_status": "authenticated", "lifecycle": ready()}
    assert display_session(account_a, now=1025) == "authenticated"
    assert display_session(account_a, now=1031) == "unknown"
    assert lifecycle_display(account_a, received_age=31)["freshness"] == "stale"
    # Observation already approaching expiration when received decays within remaining_ttl.
    nearly_expired = {**account_a, "lifecycle": {**ready(), "remaining_ttl": 4.0}}
    assert display_session(nearly_expired, received_age=3.0) == "authenticated"
    assert display_session(nearly_expired, received_age=5.0) == "unknown"
    assert lifecycle_display(nearly_expired, received_age=5.0)["freshness"] == "stale"

    # Real desktop views: unavailable account does not invalidate unrelated account,
    # stale client-side observations degrade to unknown, and warehouse snapshots survive.
    app = QApplication.instance() or QApplication([])
    accounts_page = AccountsPage()
    home_page = HomePage()
    account_b = {
        "id": "beta", "world": "s2-en", "player": "Beta", "enabled": True,
        "session_status": "authenticated",
        "lifecycle": {**ready(), "process": "stopped", "authentication": "unknown",
                      "readiness": "unavailable", "reason": "process_stopped"},
    }
    try:
        home_page.set_connected(True, demo=False)
        home_page.set_accounts([account_a, account_b])
        home_page.set_warehouse_report(2, 0)
        accounts_page.set_accounts([account_a, account_b])
        assert accounts_page.table.item(0, 4).text() == "✓"
        assert accounts_page.table.item(1, 4).text() == "?"
        assert "1 of 2 authenticated" in home_page.session_metric.text()
        assert "2 account reports" in home_page.report_metric.text()
        # Advance monotonic clock past 30s without a backend refresh -> degrades to unknown!
        future = accounts_page._accounts_received_at + 45.0
        accounts_page.refresh_freshness(now=future)
        home_page.refresh_freshness(now=home_page._accounts_received_at + 45.0)
        assert accounts_page.table.item(0, 4).text() == "?"
        assert "stale" in accounts_page.table.item(0, 4).toolTip()
        assert "0 of 2 authenticated" in home_page.session_metric.text()
        # Previously retrieved warehouse snapshot note is retained with a stale indicator.
        degraded_a = {**account_a, "lifecycle": {**ready(), "freshness": "stale"}}
        home_page.set_accounts([degraded_a, account_b])
        assert "stale" in home_page.report_metric.text().lower()
    finally:
        accounts_page.close()
        home_page.close()
        app.processEvents()


@pytest.mark.parametrize("current", ["needs_assistance", "verification_unavailable", "not_connected", "paused"])
def test_current_negative_session_cannot_be_overruled_by_cached_positive(current):
    account = {"session_status": current, "lifecycle": ready()}
    display = lifecycle_display(account)
    assert display["session"] == "unknown"
    assert display["readiness"] == "unknown"
    assert display["reason"] == "conflicting_session_status"
    assert display["worker"] == "running"


def test_conflicting_observations_do_not_show_double_green():
    pytest.importorskip("PySide6")
    pytest.importorskip("qfluentwidgets")
    from PySide6.QtWidgets import QApplication

    from daedalus.desktop.pages import AccountsPage

    app = QApplication.instance() or QApplication([])
    page = AccountsPage()
    a = {"id": "alpha", "world": "s1-en", "player": "Alpha", "enabled": True,
         "session_status": "needs_assistance", "lifecycle": ready()}
    b = {**a, "id": "beta", "player": "Beta", "session_status": "authenticated"}
    try:
        page.set_accounts([a, b])
        page.set_connected_ids(["beta"])
        assert page.table.item(0, 4).text() == "?"
        assert page.table.item(0, 5).text() == "?"
        assert page.table.item(1, 4).text() == "✓"
        assert page.table.item(1, 5).text() == "✓"
    finally:
        page.close()
        app.processEvents()

def test_local_process_is_independent_and_expires():
    account = {"session_status": "verification_unavailable", "worker_process": "running",
               "lifecycle": {**ready(), "freshness": "stale"}}
    assert local_worker_display(account, received_age=1) == "running"
    assert display_session(account, received_age=1) == "unknown"
    assert local_worker_display(account, received_age=31) == "unknown"
    assert local_worker_display({}, received_age=1) is None
    assert local_worker_display({"worker_process": []}, received_age=1) == "unknown"


def test_local_process_table_does_not_claim_authentication():
    pytest.importorskip("PySide6")
    pytest.importorskip("qfluentwidgets")
    from PySide6.QtWidgets import QApplication

    from daedalus.desktop.pages import AccountsPage

    app = QApplication.instance() or QApplication([])
    page = AccountsPage()
    try:
        account = {"id": "alpha", "world": "s1-en", "player": "Synthetic",
                   "enabled": True, "session_status": "verification_unavailable",
                   "worker_process": "running",
                   "lifecycle": {**ready(), "freshness": "stale"}}
        page.set_accounts([account])
        page.set_connected_ids([])
        assert page.table.item(0, 4).text() == "!"
        assert page.table.item(0, 5).text() == "Running"
        assert "Local worker process running" in page.table.item(0, 5).toolTip()
        page.refresh_freshness(now=page._accounts_received_at + 31)
        assert page.table.item(0, 4).text() == "?"
        assert page.table.item(0, 5).text() == "?"
    finally:
        page.close()
        app.processEvents()
