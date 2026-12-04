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
    assert page.targets.columnCount() == 3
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
    assert "No eligible selected cities" in page.status.text()
    page.set_command_accounts(["alpha"])
    page.preview_button.click()
    assert set(requests[0]) == {"alpha"}
