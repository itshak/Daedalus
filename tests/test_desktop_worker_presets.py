"""Exercise maximum workforce presets through native Qt and the real planner (synthetic)."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("qfluentwidgets")

from ikabot.function.productionWorkforce import plan_city_production
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QMessageBox

from daedalus.desktop.production_page import ProductionPage


@pytest.fixture
def page():
    app = QApplication.instance() or QApplication([])
    widget = ProductionPage()
    accounts = [{"id": aid, "player": name, "world": "s1-en", "enabled": True}
                for aid, name in (("alpha", "Alpha"), ("beta", "Beta"))]
    widget.set_accounts(accounts)
    for aid, cid in (("alpha", 101), ("beta", 202)):
        widget.set_cities(aid, [{"id": cid, "name": "Synthetic"}])
        widget.set_result(aid, cid, {
            "account_id": aid, "city_id": cid, "city_name": "Synthetic", "island_id": 2,
            "luxury": "crystal", "free_citizens": 100,
            "sites": {
                "resource": {"available": True, "current": 600, "maximum": 700, "extra": 100},
                "tradegood": {"available": True, "current": 400, "maximum": 750, "extra": 150},
                "academy": {"available": False, "reason": "building_absent"},
                "temple": {"available": False, "reason": "building_absent"},
            },
        })
    widget.resource_combo.setCurrentIndex(4)
    yield widget
    widget.close()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


@pytest.mark.parametrize("preset,desired,release", [(0, 750, 250), (1, 900, 400)])
def test_maximum_presets_are_automatic_and_account_bound(page, preset, desired, release, monkeypatch):
    assert page.mode.count() == 2
    assert page.targets.columnCount() == 4
    page.mode.setCurrentIndex(preset)
    grouped = []
    page.preview_requested.connect(grouped.append)
    page.preview_button.click()
    assert set(grouped[0]) == {"alpha", "beta"}
    reviews = []
    for aid, rows in grouped[0].items():
        row = rows[0]
        cid = row["city_id"]
        assert cid == (101 if aid == "alpha" else 202)
        assert row["draft"]["mode"] == "maximum"
        assert row["draft"]["amount"] is None
        assert row["draft"]["overcharge"] is bool(preset)
        plan = plan_city_production(page._results[aid, cid], row["draft"])
        assert (plan["desired"], plan["target_after"], plan["donor_release"]) == (desired, desired, release)
        reviews.append({"account_id": aid, "plans": [plan], "preview_id": aid[0] * 43,
                        "deadline": time.monotonic() + 120})
    page.set_reviews(reviews)
    assert page.review_table.rowCount() == 2
    starts = []
    page.start_requested.connect(starts.append)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    page.confirm_button.click()
    assert [r["account_id"] for r in starts[0]] == ["alpha", "beta"]
    assert all(r["task"] == "modifyProduction" for r in starts[0])


def test_selected_account_and_available_only(page):
    page.set_command_accounts(["beta"])
    page.mode.setCurrentIndex(1)
    page.available_only.setChecked(True)
    requests = []
    page.preview_requested.connect(requests.append)
    page.preview_button.click()
    assert set(requests[0]) == {"beta"}
    draft = requests[0]["beta"][0]["draft"]
    assert draft["available_only"] and not draft["allow_fallback"]
    plan = plan_city_production(page._results["beta", 202], draft)
    assert plan["donor_release"] == 0 and plan["target_after"] == 500
    page.set_review_unavailable()
    page.set_command_accounts(None)
    assert page.targets.rowCount() == 2


def test_missing_selected_account_blocks_preview(page):
    page.set_unavailable("beta", 202)
    requests = []
    page.preview_requested.connect(requests.append)
    page.preview_button.click()
    assert not requests
    assert "Inventory unavailable" in page.status.text()
    page.set_command_accounts(["alpha"])
    page.preview_button.click()
    assert set(requests[0]) == {"alpha"}


def _preview_rows(page):
    requests = []
    page.preview_requested.connect(requests.append)
    page.preview_button.click()
    return [{"account_id": aid,
             "plans": [plan_city_production(page._results[aid, row["city_id"]], row["draft"])
                       for row in rows],
             "preview_id": aid[0] * 43, "deadline": time.monotonic() + 120}
            for aid, rows in requests[0].items()]


@pytest.mark.parametrize("invalid", ["missing", "duplicate", "wrong_city", "unavailable"])
def test_incomplete_production_review_never_authorizes_subset(page, invalid):
    reviews = _preview_rows(page)
    if invalid == "missing":
        reviews.pop()
    elif invalid == "duplicate":
        reviews[1] = reviews[0]
    elif invalid == "wrong_city":
        reviews[1]["plans"][0]["city_id"] = 101
    else:
        reviews[1] = {"account_id": "beta", "error": "HTTP 503"}
    page.set_reviews(reviews)
    assert not page.confirm_button.isEnabled()
    assert not page._reviews
    if invalid == "unavailable":
        assert "Beta: HTTP 503" in page.status.text()


def test_scope_change_during_confirmation_cannot_launch(page, monkeypatch):
    page.set_reviews(_preview_rows(page))
    starts = []
    page.start_requested.connect(starts.append)

    def confirm(*args):
        page.set_accounts([])
        return QMessageBox.Yes

    monkeypatch.setattr(QMessageBox, "question", confirm)
    page.confirm_button.click()
    assert not starts


@pytest.mark.parametrize("status,detail,expected", [
    (503, "synthetic untrusted content", "HTTP 503"),
    (503, "Protected production journal unavailable", "HTTP 503 — Protected production journal unavailable"),
    (503, "Worker preview unavailable", "HTTP 503 — Worker preview unavailable"),
    (422, "Worker preview rejected", "HTTP 422 — Worker preview rejected"),
    (500, "Worker preview unavailable", "HTTP 500"),
])
def test_production_worker_reports_all_accounts_after_preview_error(status, detail, expected):
    from daedalus.client import APIConnectionError
    from daedalus.desktop.app import APIWorker

    class Backend:
        def worker_preview(self, aid, city, task, draft):
            if aid == "alpha":
                raise APIConnectionError(detail, status)
            return {"account_id": aid, "plans": [], "expires_in": 120}

    worker = APIWorker(Backend(), "production_preview", task_payload={
        "grouped": {"alpha": [{"city_id": 101}], "beta": [{"city_id": 202}]},
    })
    results = []
    worker.completed.connect(lambda action, result: results.extend(result))
    worker.run()
    assert results[0] == {"account_id": "alpha", "error": expected}
    assert results[1]["account_id"] == "beta"


@pytest.mark.parametrize("resource,task", [("academy", "modifyAcademyWorkers"), ("temple", "modifyTempleWorkers")])
def test_shared_building_workforce_reviews_distinct_city_ids(page, resource, task, monkeypatch):
    from daedalus.desktop.app import APIWorker

    for aid, cid in (("alpha", 101), ("beta", 202)):
        inventory = page._results[aid, cid]
        inventory["sites"][resource] = {"available": True, "current": 20, "maximum": 80, "extra": 0}
    # Alpha has a second city with the required building, on a different ID.
    page.set_cities("alpha", [{"id": 303, "name": "Another city"}])
    page.set_result("alpha", 303, {**page._results["alpha", 101], "city_id": 303,
                                  "city_name": "Another city", "account_id": "alpha"})
    page.resource_combo.setCurrentIndex(page.resource_combo.findData(resource))
    page.workforce_percentage.setValue(75)
    assert page.mode.isHidden() and page.available_only.isHidden()
    assert page.targets.rowCount() == 3
    requests = []
    page.workforce_preview_requested.connect(lambda *args: requests.append(args))
    page.preview_button.click()
    assert requests[0][0] == task
    calls = []

    class Backend:
        def worker_preview(self, aid, city, task_name, draft):
            calls.append((aid, city, task_name, draft))
            assignments = [{"city_id": cid, "city_name": "Synthetic", "project": None,
                            "maximum": 80, "current": 20, "extra": 0, "target": 60}
                           for cid in [city, *draft.get("additional_city_ids", [])]]
            return {**assignments[0], "account_id": aid, "task": task_name, "ready": True,
                    "assignments": assignments, "preview_id": aid[0] * 43, "expires_in": 120}

    worker = APIWorker(Backend(), "production_preview", task_payload={"task": task, "grouped": requests[0][1]})
    worker.completed.connect(lambda action, result: page.set_reviews(result))
    worker.run()
    assert calls == [("alpha", 101, task, {"percentage": 75, "additional_city_ids": [303]}),
                     ("beta", 202, task, {"percentage": 75})]
    assert page.review_table.rowCount() == 3
    assert page.review_table.item(0, 2).text() == "20 → 60"
    assert page.review_table.isColumnHidden(4)
    starts = []
    page.start_requested.connect(starts.append)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    page.confirm_button.click()
    assert starts == [[{"account_id": aid, "task": task, "preview_id": aid[0] * 43}
                       for aid in ("alpha", "beta")]]


def test_building_workforce_requires_explicit_exclusion_of_missing_account(page):
    page._results["alpha", 101]["sites"]["academy"] = {
        "available": True, "current": 20, "maximum": 80, "extra": 0}
    page.resource_combo.setCurrentIndex(page.resource_combo.findData("academy"))
    calls = []
    page.workforce_preview_requested.connect(lambda *args: calls.append(args))
    page.preview_button.click()
    assert not calls and "Beta" in page.status.text()
    page.set_command_accounts(["alpha"])
    page.preview_button.click()
    assert calls == [("modifyAcademyWorkers", {"alpha": [{"city_id": 101, "draft": {"percentage": 100}}]})]


def test_partial_production_review_keeps_completed_rows_without_consent(page):
    reviews = _preview_rows(page)
    reviews[1] = {"account_id": "beta", "error": "HTTP 503"}
    page.set_reviews(reviews)
    assert page.review_table.rowCount() == 1
    assert not page.review_table.isHidden()
    assert not page.confirm_button.isEnabled()
    assert "Beta" in page.status.text()
    page.set_command_accounts(["alpha"])
    assert page.review_table.rowCount() == 0


def test_live_shape_missing_current_counts_is_explicitly_blocked(page):
    # Reproduces the observed presence/type pattern, not private game data.
    page._results["alpha", 101]["sites"]["resource"]["current"] = None
    page._results["alpha", 101]["sites"]["tradegood"]["current"] = None
    page._render()
    assert page.targets.item(0, 3).text() == "Current worker allocation unknown"
    calls = []
    page.preview_requested.connect(calls.append)
    page.preview_button.click()
    assert not calls
    assert "Current worker allocation unknown" in page.status.text()
    assert not page.confirm_button.isEnabled()
    page.set_command_accounts(["beta"])
    page.preview_button.click()
    assert set(calls[0]) == {"beta"}


def test_unknown_city_in_otherwise_valid_account_requires_explicit_exclusion(page):
    from PySide6.QtCore import Qt

    page.set_cities("alpha", [{"id": 303, "name": "Unavailable sample"}])
    page.set_unavailable("alpha", 303)
    calls = []
    page.preview_requested.connect(calls.append)
    page.preview_button.click()
    assert not calls and "Unavailable sample" in page.status.text()
    index = page._target_keys.index(("alpha", 303))
    page.targets.item(index, 0).setCheckState(Qt.Unchecked)
    page.preview_button.click()
    assert [row["city_id"] for row in calls[0]["alpha"]] == [101]
    assert [row["city_id"] for row in calls[0]["beta"]] == [202]
