"""Isolated runtime theme and palette regression (synthetic desktop only)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("qfluentwidgets")

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

from daedalus.desktop.app import MainWindow


@pytest.fixture
def qt_app():
    return QApplication.instance() or QApplication([])


def _dispose(window, app):
    window.close()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()

def test_native_scroll_surfaces_follow_runtime_theme(qt_app, monkeypatch):
    from PySide6.QtGui import QPalette
    from qfluentwidgets import Theme

    import daedalus.desktop.app as module
    from daedalus.desktop.theme import apply_app_palette, change_app_theme
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    monkeypatch.setattr(MainWindow, "_auto_reconnect_securely", lambda _: None)
    change_app_theme(Theme.LIGHT)
    apply_app_palette()
    window = MainWindow()
    window.show()
    qt_app.processEvents()
    try:
        for theme, expected in ((Theme.DARK, "#1c1c1e"), (Theme.LIGHT, "#f5f5f7")):
            change_app_theme(theme)
            apply_app_palette()
            qt_app.processEvents()
            for scroll in (window.home_page.content_scroll, window.tasks_page.discovery_scroll, window.tasks_page.parameter_scroll):
                for surface in (scroll, scroll.viewport(), scroll.widget()):
                    assert surface.palette().color(QPalette.Window).name() == expected
    finally:
        change_app_theme(Theme.LIGHT)
        apply_app_palette()
        _dispose(window, qt_app)


def test_theme_after_repeated_native_window_disposal(qt_app, monkeypatch):
    from qfluentwidgets import Theme

    import daedalus.desktop.app as module
    from daedalus.desktop.theme import apply_app_palette, change_app_theme
    from daedalus.gui_preferences import GuiPreferences

    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    monkeypatch.setattr(MainWindow, "_auto_reconnect_securely", lambda _: None)
    try:
        for _ in range(3):
            window = MainWindow()
            try:
                for theme in (Theme.DARK, Theme.LIGHT):
                    change_app_theme(theme)
                    apply_app_palette()
                    qt_app.processEvents()
            finally:
                _dispose(window, qt_app)
            # Exercise Fluent's global stylesheet registry after Qt deletes
            # the native receivers belonging to the previous window.
            change_app_theme(Theme.DARK)
            qt_app.processEvents()
            assert QApplication.instance() is qt_app
    finally:
        change_app_theme(Theme.LIGHT)
        apply_app_palette()


def test_closed_window_never_reconnects_from_queued_startup(qt_app, monkeypatch):
    import daedalus.desktop.app as module
    from daedalus.gui_preferences import GuiPreferences

    calls = []
    monkeypatch.setattr(module, "load_gui_preferences", lambda: GuiPreferences())
    monkeypatch.setattr(module, "saved_connection", lambda: calls.append("connect"))
    window = MainWindow()
    _dispose(window, qt_app)
    assert not calls


def test_runtime_palette_does_not_replace_existing_style(qt_app):
    from daedalus.desktop.theme import apply_app_palette

    style = qt_app.style()
    apply_app_palette()
    assert qt_app.style() is style
