"""The interface kit, offscreen: windows and dialogs fit the screen they
open on, chips keep their small size, one style on every system, a long
name wraps instead of widening a panel.

Skipped without Qt.
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtCore import QRect  # noqa: E402
from qtpy.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout, QWidget  # noqa: E402

from escale.core import user_settings as core_user  # noqa: E402
from escale.core.project import Project  # noqa: E402
from escale.gui import theme, widgets  # noqa: E402


def _pump(app, n=20):
    for _ in range(n):
        app.processEvents()


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "user.yaml"))
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    return app


def _screen(monkeypatch, width, height):
    area = QRect(0, 0, width, height)
    monkeypatch.setattr(widgets, "screen_area", lambda widget=None: area)
    from escale.gui import dialogs
    monkeypatch.setattr(dialogs, "screen_area", lambda widget=None: area)
    return area


def test_one_style_and_no_default_margins(app):
    """Layouts carry no margin unless the code gives one — on every system."""
    assert isinstance(theme._style, theme.EscaleStyle)
    assert theme._style.baseStyle().objectName().lower() == "fusion"
    host = QWidget()
    lay = QVBoxLayout(host)
    assert lay.contentsMargins().left() == 0 and lay.contentsMargins().top() == 0
    inner = QHBoxLayout()
    box = QWidget()
    box.setLayout(inner)
    assert inner.contentsMargins().right() == 0


def test_a_window_never_opens_larger_than_the_screen(app, monkeypatch):
    for width, height in ((1280, 720), (1366, 768), (3840, 2160)):
        area = _screen(monkeypatch, width, height)
        window = QWidget()
        widgets.fit_to_screen(window, *theme.WINDOW_SIZE)
        assert window.width() <= area.width() * theme.SCREEN_SHARE + 1
        assert window.height() <= area.height() * theme.SCREEN_SHARE + 1
        assert area.contains(window.geometry())
        if width >= 3840:                          # room to spare: the wished size
            assert (window.width(), window.height()) == theme.WINDOW_SIZE


def test_the_main_window_fits_a_small_screen(app, monkeypatch, tmp_path):
    _screen(monkeypatch, 1280, 720)
    from escale.gui import main_window
    monkeypatch.setattr(main_window, "fit_to_screen", widgets.fit_to_screen)
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    window = main_window.MainWindow(project, core_user.load())
    assert window.width() <= 1280 and window.height() <= 720
    assert window.minimumWidth() <= 1280 and window.minimumHeight() <= 720
    window.deleteLater()


def test_geometry_is_remembered_only_when_it_is_still_on_a_screen(app):
    window = QWidget()
    assert widgets.restore_geometry(window, [10, 20, 600, 400, False])
    assert (window.x(), window.y(), window.width(), window.height()) == (10, 20, 600, 400)
    assert widgets.saved_geometry(window)[:4] == [10, 20, 600, 400]
    assert not widgets.restore_geometry(window, [90000, 90000, 600, 400, False])  # a lost monitor
    assert not widgets.restore_geometry(window, None)
    assert not widgets.restore_geometry(window, ["a", 1, 2, 3])


def test_a_dialog_scrolls_instead_of_leaving_the_screen(app, monkeypatch, tmp_path):
    from escale.gui.dialogs import NewProjectDialog

    _screen(monkeypatch, 1280, 560)                # a short screen
    dialog = NewProjectDialog(None, str(tmp_path))
    dialog.show()
    _pump(app)
    assert dialog.height() <= int(560 * theme.SCREEN_SHARE)
    assert dialog.y() >= 0 and dialog.y() + dialog.height() <= 560
    inner = dialog._scroll.widget()
    assert inner.width() >= inner.minimumSizeHint().width()      # nothing clipped sideways
    assert inner.height() > dialog._scroll.viewport().height()   # it scrolls
    dialog.reject()

    _screen(monkeypatch, 1920, 1080)               # room: no scrolling, whole content
    dialog = NewProjectDialog(None, str(tmp_path))
    dialog.show()
    _pump(app)
    inner = dialog._scroll.widget()
    assert inner.height() <= dialog._scroll.viewport().height() + 1
    dialog.reject()


def test_chips_keep_their_size_in_a_tall_row(app):
    row = QWidget()
    row.setFixedHeight(48)
    lay = QHBoxLayout(row)
    pill = widgets.StatusPill("done")
    tag = widgets.Tag("Houdini", theme.SHOT_HUE)
    latest = widgets.LatestTag()
    for chip in (pill, tag, latest):
        lay.addWidget(chip)
    row.show()
    _pump(app)
    assert pill.height() == theme.PILL_H and tag.height() == theme.TAG_H
    assert latest.height() == theme.TAG_H - 2
    row.close()


def test_long_names_get_break_points(app):
    text = "ADP_char_battleTank_1A_model_main_v01.012.hip"
    broken = widgets.breakable(text)
    assert broken.replace("​", "") == text and broken.count("​") >= 7
    assert widgets.breakable("plain words") == "plain words"


def test_the_path_folds_its_middle_when_the_bar_is_narrow(app):
    bar = widgets.PathBar()
    bar.add_right(widgets.btn("Save version", "save", primary=True))
    bar.set_crumbs([{"label": name} for name in
                    ("ADEPT", "Assets", "Character", "battleTank_1A", "Model", "main")])
    bar.resize(1400, 52)
    bar.show()
    _pump(app)
    shown = [b.text() for _sep, b in bar._parts if not b.isHidden()]
    assert shown == ["ADEPT", "Assets", "Character", "battleTank_1A", "Model", "main"]
    assert bar._more.isHidden()
    bar.resize(560, 52)
    _pump(app)
    shown = [b.text() for _sep, b in bar._parts if not b.isHidden()]
    assert shown[0] == "ADEPT" and shown[-2:] == ["Model", "main"] and len(shown) < 6
    assert not bar._more.isHidden()
    for _sep, button in bar._parts:                # a shown crumb is never squeezed
        if not button.isHidden():
            assert button.width() >= button.sizeHint().width()
    bar.close()
