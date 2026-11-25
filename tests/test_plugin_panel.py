"""The plugin panel (the sidebar's plug button), offscreen: it opens on
screen, remembers where the user moved and resized it, and resets.

Skipped without Qt.
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtWidgets import QApplication  # noqa: E402

from escale.core import user_settings as core_user  # noqa: E402
from escale.core.project import Project  # noqa: E402


def _pump(app, n=20):
    for _ in range(n):
        app.processEvents()


@pytest.fixture
def win(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "user.yaml"))
    app = QApplication.instance() or QApplication([])
    from escale.gui.main_window import MainWindow

    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    w = MainWindow(project, core_user.load())
    w.resize(1200, 760)
    w.move(0, 0)
    w.show()
    _pump(app)
    yield w
    w.close()


def test_panel_toggles_moves_and_remembers(win):
    app = QApplication.instance()
    win.show_plugin_menu()
    _pump(app)
    panel = win._plugin_popover
    area = app.primaryScreen().availableGeometry()
    assert panel.isVisible() and area.contains(panel.frameGeometry())
    default = panel.geometry()

    panel.user_placed = True                    # as the header / corner grip do
    panel.setGeometry(default.x() + 120, default.y() - 40, 420, 260)
    win.show_plugin_menu()                      # the plug button again: closes
    _pump(app)
    saved = core_user.load()["ui"]["plugin_panel"]
    assert saved[2:] == [420, 260]

    win.show_plugin_menu()                      # reopens where it was left
    _pump(app)
    again = win._plugin_popover
    assert [again.x(), again.y(), again.width(), again.height()] == saved

    again.reset_place()                         # double-click on the header
    _pump(app)
    assert again.geometry() == default
    assert "plugin_panel" not in core_user.load().get("ui", {})
