"""Explicit isolated packaged-app acceptance; no saved backend or game access."""
from __future__ import annotations

import os
import sys
import tempfile
import time
from unittest.mock import patch


def main() -> int:
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication
    from qfluentwidgets import Theme

    from daedalus.desktop import app as desktop
    from daedalus.desktop.theme import change_app_theme, init_app_theme
    from daedalus.gui_preferences import GuiPreferences

    with (
        tempfile.TemporaryDirectory(prefix="daedalus-synthetic-smoke-") as directory,
        patch.dict(os.environ, {"XDG_CONFIG_HOME": directory}),
        patch.object(desktop, "load_gui_preferences", return_value=GuiPreferences()),
        patch.object(desktop, "save_gui_preferences", lambda *_: None),
        patch.object(desktop, "saved_connection", lambda: None),
        patch.object(desktop.MainWindow, "_auto_reconnect_securely", lambda *_: None),
        patch("daedalus.connection_prefs.load_connection_url", return_value=None),
        patch("daedalus.desktop.ssh_tunnel.load_ssh_destination", return_value=None),
    ):
        if sys.platform == "darwin":
            from Foundation import NSArgumentDomain, NSUserDefaults

            defaults = NSUserDefaults.standardUserDefaults()
            arguments = dict(defaults.volatileDomainForName_(NSArgumentDomain))
            arguments.update(ApplePersistenceIgnoreState=True, NSQuitAlwaysKeepsWindows=False)
            defaults.setVolatileDomain_forName_(arguments, NSArgumentDomain)
        app = QApplication.instance() or QApplication(["Daedalus synthetic smoke", "-style", "Fusion"])
        app.setQuitOnLastWindowClosed(False)
        change_app_theme(Theme.LIGHT)
        init_app_theme()
        window = desktop.MainWindow()
        window.resize(900, 650)
        window.show()
        backend = None

        def idle():
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                app.processEvents()
                if window._worker is None:
                    return
                time.sleep(.02)
            raise RuntimeError("Synthetic API request did not finish")

        try:
            window.connection_page.demo_button.click()
            idle()
            backend = window._embedded_demo
            if (window.client is None or backend is None or not backend.running
                    or "SYNTHETIC DEMO" not in window.windowTitle()):
                raise RuntimeError("Synthetic demo connection failed")
            assert window.client.health()["synthetic_demo"] is True
            ids = [row["id"] for row in window._authorized_accounts]
            assert set(ids) == {"demo_alpha", "demo_beta"}
            assert window.client.capabilities()["structured_engine_dispatch"] is False
            window.switchTo(window.warehouses_page)
            window._request_warehouse_scope("warehouses_all", ids)
            idle()
            assert window.warehouses_page.table.rowCount() == 3
            page = window.tasks_page
            assert len(page._all_task_names) == 33
            for name in page._all_task_names:
                assert page.select_task(name)
                assert not page.start_button.isEnabled()
                assert not page.review_queue_start.isEnabled()
                app.processEvents()
            for view in (window.home_page, window.accounts_page, window.production_page,
                         window.military_page, window.tasks_page, window.log_page, window.desktop_logs_page,
                         window.connection_page, window.appearance_page):
                window.switchTo(view)
                app.processEvents()
            change_app_theme(Theme.DARK)
            app.processEvents()
            window.resize(1200, 800)
            app.processEvents()
            # The actual frozen application, not a mock page, must render.
            assert not window.grab().isNull()
            print("PASS: local synthetic connection, 2 accounts, 3 warehouse rows, 33 editors, navigation and theme", flush=True)
            return 0
        except Exception as exc:  # noqa: BLE001 - report only exception class
            print(f"FAIL: synthetic packaged smoke ({type(exc).__name__})", flush=True)
            return 1
        finally:
            window.close()
            idle()
            window.close()
            window.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            app.processEvents()
            if backend is not None and backend.running:
                backend.stop()


if __name__ == "__main__":
    raise SystemExit(main())
