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
    dialog.set_folders_shown(True)                 # the folder tree: more than the screen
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
    dialog.set_folders_shown(True)                 # the whole tree: one scroll, the dialog's
    _pump(app)
    assert dialog.height() <= int(1080 * theme.SCREEN_SHARE)
    assert not dialog.editor.parentWidget().findChildren(type(dialog._scroll))
    tall = dialog.height()
    dialog.set_folders_shown(False)                # folded again: back to its small size
    _pump(app)
    assert dialog.height() < tall and dialog.width() == 540
    dialog.reject()


def test_new_project_asks_three_things_first(app, tmp_path):
    """Step one is the name, the abbreviation and the place; the folder tree
    is one click away, and comes forward by itself when it has a problem."""
    from escale.core import layout as core_layout
    from escale.gui.dialogs import NewProjectDialog

    dialog = NewProjectDialog(None, str(tmp_path))
    dialog.show()
    _pump(app)
    short = dialog.height()
    assert not dialog.folders_shown() and not dialog.editor.isVisible()
    assert "PROTOCOL" in dialog._layout_name.text()
    dialog.name.setText("Nebula")
    dialog.abbr.setText("nbl")
    assert dialog.create.isEnabled() and dialog.abbr.text() == "NBL"
    dialog.customise.click()
    _pump(app)
    assert dialog.folders_shown() and dialog.editor.isVisible() and dialog.height() > short
    assert dialog.customise.text() == "Hide folders"
    dialog._create()
    assert dialog.result_data["layout"] == core_layout.default_layout()
    dialog.close()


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
    assert latest.height() == theme.TAG_H           # one tag, one height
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


@pytest.fixture
def win(app, tmp_path):
    from escale.core.entity import Asset
    from escale.gui.main_window import MainWindow

    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    Asset.create(project, "char", "aVeryLongAssetNameThatDoesNotFitTheFolderPanel")
    window = MainWindow(project, core_user.load())
    window.resize(1300, 800)
    window.show()
    _pump(app)
    yield window
    window.close()


def test_the_folder_panel_can_be_dragged_wider_and_is_remembered(app, win):
    grip = win.findChild(widgets.PanelGrip)
    assert grip is not None and win.sidebar.width() == theme.SIDEBAR_W
    grip.resized.emit(400)
    grip.released.emit(400)
    _pump(app)
    assert win.sidebar.width() == 400
    assert core_user.load()["ui"]["sidebar_w"] == 400          # kept for the next start
    grip._width = 400
    grip.mouseDoubleClickEvent(None)                           # back to the default
    _pump(app)
    assert win.sidebar.width() == theme.SIDEBAR_W
    # the limits hold whatever the mouse does
    grip._press_x, grip._press_w = 0.0, theme.SIDEBAR_W

    class _Move:
        def __init__(self, x): self._x = x
        def globalPosition(self):
            from qtpy.QtCore import QPointF
            return QPointF(self._x, 0)

    grip.mouseMoveEvent(_Move(5000))
    assert win.sidebar.width() == theme.SIDEBAR_MAX
    grip.mouseMoveEvent(_Move(-5000))
    assert win.sidebar.width() == theme.SIDEBAR_MIN


def test_page_and_panel_actions_sit_on_one_line(app, win):
    """Add department (the page's footer) and Open / Publish / Save version
    (the inspector's) share one height and one vertical position."""
    from qtpy.QtCore import QPoint
    from qtpy.QtWidgets import QPushButton

    asset = win.pvm.assets[0]
    win.select_entity(asset)
    _pump(app)
    buttons = {b.text(): b for b in win.findChildren(QPushButton) if b.isVisible()}
    add, save = buttons["Add department"], None
    for b in win.inspector.findChildren(QPushButton):
        if b.text() == "Save version":
            save = b
    assert save is not None
    y_add = add.mapTo(win, QPoint(0, 0)).y()
    y_save = save.mapTo(win, QPoint(0, 0)).y()
    assert abs(y_add - y_save) <= 1 and add.height() == save.height()
    assert win.browser._footer.height() == theme.FOOTER_H


def test_a_prism_project_shows_only_the_departments_that_exist(app, tmp_path):
    import json

    from escale.core import prism
    from escale.gui.viewmodel import ProjectVM

    root = tmp_path / "Show"
    (root / "00_Pipeline").mkdir(parents=True)
    (root / "00_Pipeline" / "pipeline.json").write_text(json.dumps({}))
    (root / "03_Production/Assets/hero/Scenefiles/mod/Modeling").mkdir(parents=True)
    (root / "03_Production/Assets/hero/Scenefiles/surf").mkdir(parents=True)
    (root / "03_Production/Assets/sword/Scenefiles/rig").mkdir(parents=True)
    (root / "03_Production/Assets/empty/Export").mkdir(parents=True)
    project = prism.adopt(root)
    assert sorted(project.asset_departments) == ["mod", "rig", "surf"]   # the project's union
    pvm = ProjectVM(project)
    shown = {a.name: list(a.dept_order) for a in pvm.assets}
    assert shown == {"empty": [], "hero": ["mod", "surf"], "sword": ["rig"]}
    assert {a.name: a.dept_planned for a in pvm.assets}["sword"] == ["mod", "surf"]


def test_a_protocol_asset_shows_only_created_departments_and_proposes_the_plan(app, win):
    from escale.gui.dialogs import NewDepartmentDialog
    from qtpy.QtWidgets import QPushButton

    asset = win.pvm.assets[0]
    plan = win.pvm.project.asset_departments
    assert asset.dept_order == [] and asset.dept_planned == plan
    win.select_entity(asset)
    _pump(app)
    texts = [b.text() for b in win.findChildren(QPushButton) if b.isVisible()]
    assert "Add department" in texts                      # the way forward is on screen
    dialog = NewDepartmentDialog(win, asset.full_name, "asset", [], planned=plan)
    dialog.plan.set_value(plan[1], emit=True)             # one click on a planned department
    assert dialog.name.text() == plan[1] and dialog.create.isEnabled()
    assert dialog.scope.value() == "entity"
    dialog.reject()
    asset.entity.create_department(plan[1])
    asset.invalidate()
    assert asset.dept_order == [plan[1]] and plan[1] not in asset.dept_planned


def test_the_thumbnail_and_the_scroll_bar_do_not_chase_each_other(app, tmp_path):
    """At window heights where the inspector's content just fits, the
    thumbnail (height follows width) and the panel's scroll bar (takes
    width) used to flip for ever: 1300 x 760 took the application down."""
    from escale.core.entity import Asset
    from escale.gui.main_window import MainWindow

    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    Asset.create(project, "char", "hero")
    window = MainWindow(project, core_user.load())
    window.show()
    _pump(app)
    for width, height in [(1300, 760)] + [(1300, h) for h in range(700, 861, 8)]:
        window.nav, window.entity = {}, None
        window.render()
        window.resize(width, height)
        _pump(app, 3)
        window.select_entity(window.pvm.assets[0])        # crashed here
        _pump(app, 3)
    for height in range(700, 861, 8):                     # and while resizing a shown panel
        window.resize(1300, height)
        _pump(app, 3)
    window.close()
