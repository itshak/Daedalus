"""Keep Qt's process-global application alive across native test modules."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

# macOS frameless windows require a real Cocoa native window handle. Set the
# default before any test module imports Qt or chooses an offscreen fallback.
if sys.platform == "darwin":
    os.environ.setdefault("QT_QPA_PLATFORM", "cocoa")


def pytest_configure(config):
    # Engine modules may initialize their file logger during test collection.
    # Use a private test log, never the production /tmp/ikabot.log.
    try:
        from ikabot import config as engine_config
    except ImportError:
        return
    directory = tempfile.TemporaryDirectory(
        prefix="daedalus-engine-test-", ignore_cleanup_errors=True,
    )
    original = engine_config.LOGS_DIRECTORY_FILE
    engine_config.LOGS_DIRECTORY_FILE = str(Path(directory.name) / "ikabot.log")

    def cleanup():
        module = sys.modules.get("ikabot.helpers.logging")
        handler = getattr(module, "rotatingFileHandler", None)
        if handler is not None:
            handler.close()
        engine_config.LOGS_DIRECTORY_FILE = original
        directory.cleanup()

    config.add_cleanup(cleanup)


@pytest.fixture(scope="session", autouse=True)
def _isolated_config(tmp_path_factory):
    # Default-path reads and writes must never access the developer's actual
    # connection or account configuration, even when a module imports late.
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("XDG_CONFIG_HOME", str(tmp_path_factory.mktemp("synthetic-config")))
        patch.setenv("XDG_STATE_HOME", str(tmp_path_factory.mktemp("synthetic-state")))
        yield


@pytest.fixture(scope="session", autouse=True)
def _native_application_lifetime(_isolated_config):
    # Backend-only runs must not import optional desktop dependencies.
    # Collection has already imported QtWidgets for selected GUI tests.
    widgets = sys.modules.get("PySide6.QtWidgets")
    if widgets is None:
        yield
        return
    # Set the desktop style before Qt creates any stylesheet proxies.
    os.environ.setdefault("QT_STYLE_OVERRIDE", "Fusion")
    if sys.platform == "darwin":
        # A crashed Python.app can otherwise open an AppKit modal asking
        # whether to restore windows, blocking the next unattended run.
        from Foundation import NSArgumentDomain, NSUserDefaults

        defaults = NSUserDefaults.standardUserDefaults()
        arguments = dict(defaults.volatileDomainForName_(NSArgumentDomain))
        arguments.update(ApplePersistenceIgnoreState=True, NSQuitAlwaysKeepsWindows=False)
        defaults.setVolatileDomain_forName_(arguments, NSArgumentDomain)
    app = widgets.QApplication.instance() or widgets.QApplication([])
    app.setQuitOnLastWindowClosed(False)
    yield app


@pytest.fixture(autouse=True)
def _no_live_desktop_connection(monkeypatch):
    # Tests may override this with a synthetic backend as needed. Never let
    # startup timers read the owner's saved connection on a real Mac.
    module = sys.modules.get("daedalus.desktop.app")
    if module is not None:
        monkeypatch.setattr(module, "saved_connection", lambda: None)


@pytest.fixture(autouse=True)
def _dispose_native_test_windows(_no_live_desktop_connection):
    # Some legacy tests only close widgets. Qt close() hides them but does
    # not destroy them; Fluent still tracks their stylesheet receivers.
    widgets = sys.modules.get("PySide6.QtWidgets")
    app = widgets.QApplication.instance() if widgets else None
    if app is None:
        yield
        return
    from PySide6.QtCore import QCoreApplication, QEvent
    from shiboken6 import isValid

    previous = set(app.topLevelWidgets())
    yield
    for widget in app.topLevelWidgets():
        if widget not in previous and isValid(widget) and widget.close() and isValid(widget):
            widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
