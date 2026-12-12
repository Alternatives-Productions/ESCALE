"""The window's layout, offscreen: the main pages as top tabs, the left list
for plugins, right-hand panels that resize together, and older versions
folded away on every page.

Skipped without Qt.
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtWidgets import QApplication  # noqa: E402

from escale.core import user_settings as core_user  # noqa: E402
from escale.core.entity import Asset, Shot  # noqa: E402
from escale.core.media import publish_media  # noqa: E402
from escale.core.project import Project  # noqa: E402
from escale.core.publish import publish, set_published  # noqa: E402
from escale.core.versioning import save_version  # noqa: E402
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


@pytest.fixture
def win(app, tmp_path, monkeypatch):
    import shutil

    from escale.core.plugin_store import repo_catalog
    from escale.gui.main_window import MainWindow

    # the Library is a downloadable plugin: install a copy for the test
    plugins = tmp_path / "plugins"
    shutil.copytree(repo_catalog() / "library", plugins / "library",
                    ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setenv("ESCALE_PLUGIN_PATH", str(plugins))

    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    hero = Asset.create(project, "char", "hero")
    for _ in range(4):
        save_version(hero, "modeling", "main", ".hip")
    src = tmp_path / "hero.usd"
    src.write_text("x")
    for _ in range(4):
        publish(hero, "usdModeling", [src])
    set_published(hero, "usdModeling", "v01.002")
    shot = Shot.create(project, 10, 10)
    movie = tmp_path / "qc.mov"
    movie.write_text("m")
    for _ in range(3):
        publish_media(shot, "QC", [movie])
    window = MainWindow(project, core_user.load())
    window.resize(1400, 860)
    window.show()
    _pump(app)
    yield window
    window.close()


def test_main_pages_are_top_tabs_and_the_left_list_is_for_plugins(app, win):
    assert win._tabs.value() == "production"
    assert not {"production", "export", "media"} & set(win.sidebar._nav_items)
    assert "plugins" not in win.sidebar._nav_items          # one door: the plug button
    win._tabs._pick("export")
    _pump(app)
    assert win.page == "export" and win.stack.currentWidget() is win.pages["export"]
    assert win._tabs._extra is None                         # a tab says where we are
    win.set_page("plugins")
    _pump(app)
    # a page without a tab of its own shows as a passing one: a tab is always lit
    assert win._tabs.value() == "plugins" and win._tabs._extra[2] == "Plugins"
    assert "plugins" not in win._tabs.options() and win.sidebar.plug._on
    win._tabs._pick("media")
    _pump(app)
    assert win.page == "media" and win._tabs.value() == "media" and win._tabs._extra is None


def test_right_panels_resize_together_and_are_remembered(app, win):
    panels = widgets.right_panels()
    assert win.inspector.width() == theme.INSPECTOR_W
    grips = [g for g in win.findChildren(widgets.PanelGrip) if g._sign == -1]
    assert len(grips) >= 3                                  # production, export, media…
    grips[0].resized.emit(480)
    grips[0].released.emit(480)
    _pump(app)
    assert win.inspector.width() == 480
    assert win.export_page.insp.width() == 480 and win.media_page.insp.width() == 480
    assert core_user.load()["ui"]["inspector_w"] == 480
    panels.set_width(5000)                                  # the limits hold
    assert win.inspector.width() == theme.INSPECTOR_MAX
    panels.set_width(10)
    assert win.inspector.width() == theme.INSPECTOR_MIN


def test_a_right_grip_widens_when_dragged_left(app):
    from qtpy.QtCore import QPointF

    grip = widgets.PanelGrip(360, 300, 720, 360, theme.PANEL, left_of_panel=True)
    seen = []
    grip.resized.connect(seen.append)

    class _Move:
        def __init__(self, x): self._x = x
        def globalPosition(self): return QPointF(self._x, 0)

    grip._press_x, grip._press_w = 1000.0, 360
    grip.mouseMoveEvent(_Move(900))                         # 100 px to the left
    assert seen[-1] == 460
    grip.mouseMoveEvent(_Move(1040))                        # to the right: narrower
    assert seen[-1] == 320


def test_fold_keeps_the_latest_and_what_is_in_use():
    shown, older = widgets.fold([5, 4, 3, 2, 1], lambda v: v == 2)
    assert shown == [5, 2] and older == [4, 3, 1]
    assert widgets.fold([], lambda v: True) == ([], [])
    assert widgets.fold([7], lambda v: False) == ([7], [])


def test_older_versions_are_folded_on_every_page(app, win):
    from escale.gui.browser import FileRow
    from escale.gui.export_page import VersionRow
    from escale.gui.media_page import MediaRow

    hero = next(a for a in win.pvm.assets)
    win.select_entity(hero)
    win.nav = {"dept": "modeling", "task": "main"}
    win.render()
    _pump(app)
    page = win.browser
    assert len(page.findChildren(FileRow)) == 0             # a software group starts closed
    from escale.gui.browser import GroupRow
    page.findChildren(GroupRow)[0].toggled.emit()
    _pump(app)
    page = win.browser
    assert len(page.findChildren(FileRow)) == 1             # the latest of four
    fold_row = page.findChildren(widgets.OlderRow)[0]
    fold_row.toggled.emit(True)
    _pump(app)
    assert len(win.browser.findChildren(FileRow)) == 4

    win.set_page("export")
    _pump(app)
    assert not win.export_page.findChildren(VersionRow)     # a product starts closed…
    head = win.export_page.findChildren(widgets.GroupHeader)[0]
    assert head._when is not None and not head._when.isHidden()   # …and says when it last moved
    for product in hero.products:
        win.export_page.open_group(product.name)
    win.export_page.render_content()
    _pump(app)
    head = win.export_page.findChildren(widgets.GroupHeader)[0]
    assert head._when.isHidden()                            # open: the rows carry the dates
    rows = win.export_page.findChildren(VersionRow)
    assert len(rows) == 2                                   # the latest + the PUBLISH one
    win.export_page.findChildren(widgets.OlderRow)[0].toggled.emit(True)
    _pump(app)
    assert len(win.export_page.findChildren(VersionRow)) == 4

    shot = win.pvm.shots[0]
    win.select_entity(shot)
    win.set_page("media")
    _pump(app)
    assert not win.media_page.findChildren(MediaRow)        # an identifier starts closed
    win.media_page.open_group("QC")
    win.media_page.render_content()
    _pump(app)
    assert len(win.media_page.findChildren(MediaRow)) == 1  # the latest of three
    win.media_page._toggle_older("QC", True)
    _pump(app)
    assert len(win.media_page.findChildren(MediaRow)) == 3


def test_media_rows_say_the_file_format():
    from types import SimpleNamespace

    from escale.gui.media_page import _type_text

    assert _type_text(SimpleNamespace(type="mov", frames=None, codec="mp4")) == "Movie · mp4"
    assert _type_text(SimpleNamespace(type="render", frames=(1001, 1050), codec="exr")) \
        == "Render 1001–1050 · exr"
    assert _type_text(SimpleNamespace(type="still", frames=None, codec="")) == "Still"


def test_small_pixmap_reads_an_image_small(app, tmp_path):
    from qtpy.QtGui import QColor, QImage

    path = tmp_path / "frame.png"
    image = QImage(1920, 1080, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    image.save(str(path))
    pix = widgets.small_pixmap(path, 46, 26)
    assert pix is not None and (pix.width(), pix.height()) == (46, 26)
    assert widgets.small_pixmap(tmp_path / "missing.png", 46, 26) is None


def _library(win):
    """The Library plugin's page and the modules it was loaded as."""
    import sys

    page = win.pages["library"]
    module = sys.modules[type(page).__module__]
    return page, module, module.core_library


def test_without_the_plugin_there_is_no_library_tab(app, tmp_path, monkeypatch):
    from escale.gui.main_window import MainWindow

    monkeypatch.delenv("ESCALE_PLUGIN_PATH", raising=False)
    project = Project.create(tmp_path / "BARE", "BARE", "BRE")
    window = MainWindow(project, core_user.load())
    assert window._tabs.options() == ["production", "export", "media"]
    assert "library" not in window.pages
    window.deleteLater()


def test_the_library_is_a_plugin_shown_as_a_top_tab(app, win):
    assert "library" in win._tabs.options()                 # after the three core tabs
    assert "library" not in win.sidebar._nav_items          # not in the plugins list
    assert any(info.id == "library" and info.extra.get("tab") for info in win.plugins)
    win.toggle_plugin("library", False)                     # switched off: the tab goes
    _pump(app)
    assert "library" not in win._tabs.options() and "library" not in win.pages
    win.toggle_plugin("library", True)
    _pump(app)
    assert "library" in win._tabs.options()


def test_the_library_tab_lists_levels_and_imports(app, win, tmp_path, monkeypatch):
    src = tmp_path / "downloads"
    src.mkdir()
    for name in ("sky.hdr", "ref.jpg"):
        (src / name).write_text("x")
    hero = next(a for a in win.pvm.assets)
    win.select_entity(hero)
    win._tabs._pick("library")
    _pump(app)
    page, lp, library = _library(win)
    assert win.page == "library" and page.level().kind == "entity"
    assert [lv.kind for lv in page._levels] == ["entity", "project"]

    class _Dialog:                                   # the import dialog, answered
        def __init__(self, *a, **k):
            self.result_data = {"level": 1, "category": "HDRI", "link": False,
                                "tags": ["sky", "warm"], "comment": "sky"}
        def exec(self):
            return 1

    monkeypatch.setattr(lp, "ImportDialog", _Dialog)
    page.import_files([str(src / "sky.hdr"), str(src / "ref.jpg")])
    _pump(app)
    project_level = library.project_level(win.pvm.project)
    assert sorted(p.name for p in (project_level.root / "HDRI").iterdir()
                  if not p.name.startswith(".")) == ["ref.jpg", "sky.hdr"]
    assert page.level().kind == "project"            # the page follows where it went
    cards = page.findChildren(lp.ResourceCard)       # the wall, by default
    assert len(cards) == 2 and cards[0].drag_paths   # draggable out
    assert all(i.tags == ("sky", "warm") for i in page._items)   # tagged at import

    # tags: add, filter, remove
    item = page._items[0]
    page._select(item)
    page._add_tags(project_level, item, "sunset, hero")
    _pump(app)
    assert set(library.all_tags(project_level)) == {"sky", "warm", "sunset", "hero"}
    page._toggle_tag("sunset")
    _pump(app)
    assert [i.name for i in page._items] == [item.name]          # only the tagged one
    page._toggle_tag("sunset")
    page._remove_tag(project_level, page._items[0], "sunset")
    _pump(app)
    assert "sunset" not in library.all_tags(project_level)

    page._set_view("list")                           # the list is the other way to look
    _pump(app)
    assert len(page.findChildren(lp.LibraryRow)) == 2 and not page.findChildren(lp.ResourceCard)
    page._set_view("grid")

    shot = win.pvm.shots[0]                          # a shot: its sequence is a level too
    win.select_entity(shot)
    _pump(app)
    assert win.page == "library"                     # the tab stays, the level follows
    assert [lv.kind for lv in page._levels] == ["entity", "sequence", "project"]
    assert page.level().kind == "entity"
    page._set_level("sequence")
    _pump(app)
    assert page.level().root.name == "_library"


def test_files_dropped_from_outside_are_imported(app, win, tmp_path, monkeypatch):
    from qtpy.QtCore import QMimeData, QPoint, QUrl, Qt
    from qtpy.QtGui import QDragEnterEvent, QDropEvent

    page, lp, library = _library(win)
    win._tabs._pick("library")
    _pump(app)
    level = library.project_level(win.pvm.project)
    library.create_category(level, "HDRI")
    page._set_level("project")
    _pump(app)
    src = tmp_path / "out"
    src.mkdir()
    (src / "dome.hdr").write_text("x")
    seen = {}

    class _Dialog:
        def __init__(self, parent, names, levels, current, category):
            seen.update(names=names, category=category)
            self.result_data = {"level": current, "category": category, "link": False,
                                "tags": [], "comment": ""}
        def exec(self):
            return 1

    monkeypatch.setattr(lp, "ImportDialog", _Dialog)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(src / "dome.hdr"))])
    head = next(w for w in page.findChildren(lp.GroupHeader) if w.property("category") == "HDRI")
    pos = head.mapTo(page, QPoint(40, 10))            # over the HDRI section
    enter = QDragEnterEvent(pos, Qt.DropAction.CopyAction, mime,
                            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    page.dragEnterEvent(enter)
    assert enter.isAccepted() and page._drop_hint.isVisible()
    drop = QDropEvent(pos, Qt.DropAction.CopyAction, mime,
                      Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    page.dropEvent(drop)
    _pump(app)
    assert seen == {"names": ["dome.hdr"], "category": "HDRI"}     # dropped on a category
    assert (level.root / "HDRI" / "dome.hdr").is_file() and not page._drop_hint.isVisible()


def test_the_import_dialog_checks_the_category(app, win, tmp_path):
    _page, lp, library = _library(win)
    project = Project.create(tmp_path / "P2", "P2", "PTW")
    level = library.project_level(project)
    library.create_category(level, "HDRI")
    dialog = lp.ImportDialog(None, ["a.hdr"], [level], 0)
    assert dialog.go.isEnabled()                     # no category: the level's root
    dialog.category.setText("v0003")                 # reads as a texture set
    assert not dialog.go.isEnabled()
    dialog.category.setText("HDRI/sky")
    assert dialog.go.isEnabled()
    dialog.tags.setText("sky, a/b")                  # a slash is not a tag
    assert not dialog.go.isEnabled()
    dialog.tags.setText("sky, sunset")
    dialog.mode.set_value("link", emit=True)
    dialog._import()
    assert dialog.result_data == {"level": 0, "category": "HDRI/sky", "link": True,
                                  "tags": ["sky", "sunset"], "comment": ""}


def test_the_library_shows_udim_tiles_where_they_sit(app, win, tmp_path):
    src = tmp_path / "tiles"
    src.mkdir()
    for tile in (1001, 1002, 1011):
        (src / f"ground_diff.{tile}.tif").write_text("t")
    win.entity = None
    win._tabs._pick("library")
    _pump(app)
    page, lp, library = _library(win)
    library.import_items(page.level(), sorted(src.iterdir()), category="packs")
    page.sel = ("packs", "ground_diff.<UDIM>.tif")
    page._unfolded.add("packs")                          # sections start closed
    page.render()
    _pump(app)
    view = page.findChild(lp.TileMapView)
    assert view is not None
    assert view.tile_tip(1011) == "1011 · U1 V2" and view.tile_tip(1012).endswith("no file")
    # 2 x 2 cells, laid out with V going up: 1011 is above 1001
    assert view._grid == [[1011, 1012], [1001, 1002]]
    assert view._rect(0, 0).y() < view._rect(1, 0).y()
    card = next(c for c in page.findChildren(lp.ResourceCard))
    assert card.picture.badge == "UDIM · 3" and len(card.samples) == 3
    view.picked.emit(1002)                               # a click on a tile: said on the picture
    assert page._preview.badge == "1002"
    view.hovered.emit(-1)
    assert page._preview.badge == "UDIM · 3"


def test_the_library_shows_and_renames_textures_off_the_rule(app, win, monkeypatch):
    hero = next(a for a in win.pvm.assets)
    asset = hero.entity
    folder = asset.textures_path() / "v0001"
    folder.mkdir(parents=True)
    good = f"{asset.full_name}_4K_DIFF_ACEScg"
    for name in (f"{good}.1001.tif", "_4K_DIFF2_ACEScg.1002.tif", "hero_Roughness_2K.1001.tif",
                 "reference.png"):
        (folder / name).write_text("t")
    win.select_entity(hero)
    win._tabs._pick("library")
    _pump(app)
    page, lp, library = _library(win)
    level = page.level()
    page._unfolded.update(i.category for i in page._items)   # sections start closed
    page.render()
    _pump(app)
    assert [i.name for i in page._items if i.stray is not None] == [
        "_4K_DIFF2_ACEScg.<UDIM>.tif", "hero_Roughness_2K.<UDIM>.tif", "reference.png"]
    flags = {c.picture.flag for c in page.findChildren(lp.ResourceCard)}
    assert flags == {"3 UNRECOGNIZED", "UNRECOGNIZED"}      # said on the set and on each file
    assert library.category_title(level, "v0001") == "Unrecognized · v0001"
    page._search("unrecog")                                  # found by the word, too
    assert len([i for i in page._items if i.stray is not None]) == 3 and \
        all(i.stray is not None for i in page._items)
    page._search("")
    assert lp._is_off_rule(level, "v0001") and not lp._is_off_rule(level, "references")

    # the dialog: pre-filled from the name, refuses a name already taken
    item = next(i for i in page._items if i.name == "_4K_DIFF2_ACEScg.<UDIM>.tif")
    dlg = lp.RenameTextureDialog(win, asset, item)
    assert dlg.values() == {"type": "DIFF", "resolution": "4K", "color_space": "ACEScg"}
    assert dlg.check() == (f"{good}.<UDIM>.tif", "") and dlg.go.isEnabled()
    dlg.type_edit.setText("diff 2")                         # not a name a map can have
    assert not dlg.go.isEnabled()
    dlg.type_edit.setText("SPCR")                           # the name says ACEScg: kept
    assert dlg.values()["color_space"] == "ACEScg" and dlg.go.isEnabled()
    dlg.close()
    # a name that says no colour space: it follows the map (data = raw, colour = the project's)
    rough = next(i for i in page._items if i.name == "hero_Roughness_2K.<UDIM>.tif")
    dlg = lp.RenameTextureDialog(win, asset, rough)
    assert dlg.values() == {"type": "SPCR", "resolution": "2K", "color_space": "raw"}
    dlg.type_edit.setText("DIFF")
    assert dlg.values()["color_space"] == "ACEScg"
    dlg.close()

    # rename all as proposed: asked once, then done
    asked = []
    monkeypatch.setattr(page, "_confirm_renames", lambda pairs: asked.append(pairs) or True)
    page._rename_all(level, "v0001")
    _pump(app)
    assert [new for _old, new in asked[0]] == [f"{good}.<UDIM>.tif",
                                               f"{asset.full_name}_2K_SPCR_raw.<UDIM>.tif"]
    assert (folder / f"{good}.1002.tif").exists() and \
        (folder / f"{asset.full_name}_2K_SPCR_raw.1001.tif").exists()
    assert [i.name for i in page._items if i.stray is not None] == ["reference.png"]

    # what is not a texture: moved to a category, out of the set
    class _Move:
        def __init__(self, *a, **k):
            self.result_data = {"category": "references"}
        def exec(self):
            return 1

    monkeypatch.setattr(lp, "MoveDialog", _Move)
    page._move(level, next(i for i in page._items if i.name == "reference.png"))
    _pump(app)
    assert (asset.textures_path() / "references" / "reference.png").exists()
    assert not [i for i in page._items if i.stray is not None]
    assert page.sel == ("references", "reference.png")


def test_one_refresh_button_serves_every_tab(app, win, tmp_path):
    hero = next(a for a in win.pvm.assets)
    win.select_entity(hero)
    assert win.refresh_btn.isVisibleTo(win)
    for tab in ("production", "export", "media", "library"):
        win._tabs._pick(tab)
        _pump(app)
        assert win.page == tab and win.refresh_btn.isVisibleTo(win)
    # a file put there outside ESCALE shows after Refresh, on the tab we are on
    page, lp, library = _library(win)
    folder = hero.entity.textures_path() / "references"
    folder.mkdir(parents=True)
    (folder / "new_ref.jpg").write_text("x")
    page.pictures._made["stale"] = None
    assert "new_ref.jpg" not in [i.name for i in page._items]
    win.refresh_btn.click()
    _pump(app)
    assert win.page == "library" and "new_ref.jpg" in [i.name for i in page._items]
    assert win.entity is not None and win.entity.full_name == hero.full_name   # selection kept
    assert "stale" not in page.pictures._made                 # pictures are made again
    win.set_page("settings")
    _pump(app)
    assert not win.refresh_btn.isVisibleTo(win)               # unsaved settings are not redrawn
    win.set_page("production")


def test_refresh_is_said_by_its_name_and_folds_when_the_bar_is_short(app, win):
    """As a faint icon among two others Refresh was not found: it has its
    name, in a frame. Short of room, the name is the first thing the bar
    takes back — the icon stays, nothing else is cut."""
    from qtpy.QtWidgets import QHBoxLayout, QWidget

    from escale.gui.widgets import FoldButton

    button = win.refresh_btn
    win.resize(1500, 940)
    _pump(app)
    assert isinstance(button, FoldButton) and button.text() == "Refresh"
    assert not button.folded() and button.toolTip().startswith("Refresh (F5)")
    assert button.height() == win._new_buttons[0].height()      # one bar, one button height
    win.resize(win.minimumSizeHint().width(), 640)               # as narrow as the window goes
    _pump(app)
    top = win._frame_top
    assert top.width() >= top.layout().minimumSize().width()    # the bar is not cut
    assert button.folded() == (button.width() < button.sizeHint().width())

    # the folding itself, in a bar of its own
    host = QWidget()
    lay = QHBoxLayout(host)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    lay.addStretch(1)
    fold = FoldButton("Refresh", "refresh")
    lay.addWidget(fold)
    other = QWidget()
    other.setFixedWidth(200)
    lay.addWidget(other)
    full, least = fold.sizeHint().width(), fold.minimumSizeHint().width()
    assert least < full
    host.resize(200 + full + 50, 40)
    host.show()
    _pump(app)
    assert fold.text() == "Refresh" and fold.width() == full
    host.resize(200 + full - 1, 40)                              # one pixel short: the name goes
    _pump(app)
    assert fold.folded() and not fold.icon().isNull() and fold.width() >= least
    assert (fold.sizeHint().width(), fold.minimumSizeHint().width()) == (full, least)
    host.resize(200 + least, 40)
    _pump(app)
    assert fold.folded() and fold.width() == least and other.width() == 200
    host.resize(200 + full, 40)                                  # room again: the name is back
    _pump(app)
    assert fold.text() == "Refresh" and fold.width() == full
    host.close()


def test_a_windows_path_cannot_push_a_panel_out_of_the_window(app):
    """A Windows path has no space and no "/" to wrap at: shown raw, it
    made the version cards wider than the right panel (seen on Export)."""
    from qtpy.QtWidgets import QFrame, QLabel, QVBoxLayout

    from escale.gui import theme, widgets

    path = r"D:\SHOWS\DEMO\03_production\assets\character\ADP_char_spaceMarine" \
           r"\export\usdAssetPackage\v01"

    def card(label):
        frame = QFrame()
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.addWidget(label)
        return frame

    raw = QLabel(path)
    raw.setWordWrap(True)
    raw_card = card(raw)                       # kept: a dropped card takes its label with it
    assert raw_card.minimumSizeHint().width() > theme.INSPECTOR_W        # the bug: wider than the panel
    fixed = widgets.path_label(path)
    frame = card(fixed)
    assert frame.minimumSizeHint().width() < theme.INSPECTOR_MIN - 36    # fits the narrowest panel
    assert fixed.toolTip() == path and "\u200b" in fixed.text()
    frame.setFixedWidth(theme.INSPECTOR_MIN - 36)
    frame.show()
    _pump(app)
    assert fixed.width() <= theme.INSPECTOR_MIN - 36 and fixed.height() > 30   # wrapped on lines
    frame.close()


def test_colour_has_one_job_each(app, win):
    """Red is the accent (main action, tab line, selection mark); what is
    selected is a neutral lift; LATEST is neutral; an error has its own colour."""
    from escale.gui import theme, widgets

    assert theme.ACCENT == theme.RED and theme.DANGER != theme.RED
    assert "255,255,255" in theme.SELECT and "224,37,44" not in theme.SELECT
    assert theme.RED not in widgets.LatestTag().styleSheet()
    assert theme.OK in widgets.PublishedTag().styleSheet()
    assert theme.CHIP in widgets.Pill("Done", "done").styleSheet()      # colour in the dot only
    assert theme.STATUS_COLORS["done"] in widgets.Pill("Done", "done").text()
    hero = next(a for a in win.pvm.assets)
    win.select_entity(hero)
    win.set_page("production")
    _pump(app)
    # one red button on the screen: the panel's Save version
    from qtpy.QtWidgets import QPushButton
    red = [b for b in win.findChildren(QPushButton)
           if b.isVisibleTo(win) and "primary" in str(b.property("cls") or "").split()]
    assert [b.text() for b in red] == ["Save version"]
    # a selected row: neutral ground + the accent mark
    row = widgets.QFrame()
    widgets.mark_selected(row, True)
    assert isinstance(row._selection_mark, widgets.SelectionMark)
    assert theme.ACCENT in row._selection_mark.styleSheet()
    widgets.mark_selected(row, False)
    assert not row._selection_mark.isVisibleTo(row)


def test_the_rename_window_can_add_a_map_to_the_project(app, win, monkeypatch):
    hero = next(a for a in win.pvm.assets)
    asset = hero.entity
    folder = asset.textures_path() / "v0001"
    folder.mkdir(parents=True)
    good = f"{asset.full_name}_4K_DIFF_ACEScg"
    for name in (f"{good}.1001.tif", "_4K_DIFF2_ACEScg.1001.tif"):
        (folder / name).write_text("t")
    win.select_entity(hero)
    win._tabs._pick("library")
    _pump(app)
    page, lp, library = _library(win)
    level = page.level()
    item = next(i for i in page._items if i.stray is not None)
    dlg = lp.RenameTextureDialog(win, asset, item, maps=library.map_names(level))
    dlg.show()
    assert dlg.values()["type"] == "DIFF" and not dlg.go.isEnabled()      # DIFF 1001 is taken
    dlg.type_edit.setText("DIFF2")                                        # a map that does not exist
    assert dlg.is_new_map() and dlg.go.isEnabled() and dlg.go.text() == "Add DIFF2 and rename"
    assert dlg.new_label.isVisibleTo(dlg) and "not a map yet" in dlg.meaning.text()
    assert dlg.check() == (f"{asset.full_name}_4K_DIFF2_ACEScg.<UDIM>.tif", "")
    assert dlg.values()["color_space"] == "ACEScg"                        # the name says so
    for bad in ("diff2", "D", "TOOLONGNAME9"):
        dlg.type_edit.setText(bad)
        assert not dlg.is_new_map() and not dlg.go.isEnabled()
    dlg.type_edit.setText("DIFF2")
    dlg.new_label.setText("second base color")
    values = dlg.values()
    dlg.close()
    assert values["new_map"] == "second base color"

    class _Dialog:
        def __init__(self, *a, **k):
            self.result_data = values
        def exec(self):
            return 1

    monkeypatch.setattr(lp, "RenameTextureDialog", _Dialog)
    page._rename_stray(level, item)
    _pump(app)
    assert (folder / f"{asset.full_name}_4K_DIFF2_ACEScg.1001.tif").exists()
    assert library.map_names(page.level())["DIFF2"] == "second base color"   # the project has it now
    assert not [i for i in page._items if i.stray is not None]
    from escale.core import textures
    assert list(textures.texture_array(asset, "v0001").maps) == ["DIFF", "DIFF2"]


def test_enter_approves_a_dialog(app, win):
    """Typing a name and pressing Enter creates the asset or the shot — as
    the red button would; it does nothing while the name is not valid."""
    from qtpy.QtCore import Qt
    from qtpy.QtTest import QTest

    from escale.gui import dialogs
    from escale.gui.plugins_page import ConfirmDialog

    dlg = dialogs.CreateAssetDialog(win, win.pvm)
    dlg.show()
    _pump(app)
    assert dlg.primary_button() is dlg.create
    QTest.keyClick(dlg.name, Qt.Key.Key_Return)                 # nothing typed: nothing happens
    assert dlg.result_data is None and dlg.isVisible()
    QTest.keyClicks(dlg.name, "newTank")
    QTest.keyClick(dlg.name, Qt.Key.Key_Return)
    assert dlg.result_data is not None and dlg.result_data["name"] == "newTank"
    assert not dlg.isVisible()

    # the numeric keypad's Enter, and after a pill was the last thing clicked
    dlg = dialogs.CreateAssetDialog(win, win.pvm)
    dlg.show()
    _pump(app)
    QTest.keyClicks(dlg.name, "otherTank")
    pill = dlg.findChildren(dialogs.PillRow)[0]
    first = next(iter(pill._buttons.values()))[0]
    first.setFocus()
    QTest.keyClick(first, Qt.Key.Key_Enter)
    assert dlg.result_data is not None and not dlg.isVisible()

    dlg = dialogs.CreateShotDialog(win, win.pvm)
    dlg.show()
    _pump(app)
    QTest.keyClicks(dlg.seq, "40")
    QTest.keyClick(dlg.seq, Qt.Key.Key_Return)                  # the shot number is still missing
    assert dlg.result_data is None and dlg.isVisible()
    QTest.keyClicks(dlg.shot, "10")
    QTest.keyClick(dlg.shot, Qt.Key.Key_Return)
    assert dlg.result_data == {**dlg.result_data, "sequence": 40, "shot": 10}
    assert not dlg.isVisible()

    # Enter on Cancel cancels; a destructive confirmation is never approved by Enter
    dlg = dialogs.CreateShotDialog(win, win.pvm)
    dlg.show()
    _pump(app)
    QTest.keyClicks(dlg.seq, "50")
    QTest.keyClicks(dlg.shot, "10")
    cancel = next(dlg.foot.itemAt(i).widget() for i in range(dlg.foot.count())
                  if dlg.foot.itemAt(i).widget() is not None
                  and dlg.foot.itemAt(i).widget() is not dlg.create)
    cancel.setFocus()
    QTest.keyClick(cancel, Qt.Key.Key_Return)
    assert dlg.result_data is None and not dlg.isVisible()
    confirm = ConfirmDialog(win, "Uninstall Tool", "Remove it?", "Uninstall")
    confirm.show()
    _pump(app)
    QTest.keyClick(confirm, Qt.Key.Key_Return)
    assert confirm.isVisible() and confirm.result() == 0
    confirm.reject()


def test_the_library_takes_the_keyboard(app, win, tmp_path):
    """Sections and what they hold: Up / Down, Right / Left to unfold and
    fold, the arrows on the wall, Left back to the section's line."""
    from qtpy.QtCore import Qt
    from qtpy.QtTest import QTest

    src = tmp_path / "pack"
    src.mkdir()
    for name in ("a.hdr", "b.hdr", "c.hdr"):
        (src / name).write_text("h")
    win.entity = None
    win._tabs._pick("library")
    _pump(app)
    page, lp, library = _library(win)
    library.import_items(page.level(), sorted(src.iterdir()), category="HDRI")
    page.render()
    _pump(app)
    assert not page.findChildren(lp.ResourceCard)            # sections start closed
    QTest.keyClick(page, Qt.Key.Key_Down)                    # onto the first section's line
    assert page.sel_header is not None
    section = page.sel_header
    QTest.keyClick(page, Qt.Key.Key_Right)                   # unfold it
    _pump(app)
    cards = page.findChildren(lp.ResourceCard)
    assert len(cards) == 3
    QTest.keyClick(page, Qt.Key.Key_Down)                    # the first card
    assert page.sel_header is None and page.sel is not None
    first = page.sel
    QTest.keyClick(page, Qt.Key.Key_Right)                   # along the wall
    assert page.sel != first
    QTest.keyClick(page, Qt.Key.Key_Left)
    assert page.sel == first
    QTest.keyClick(page, Qt.Key.Key_Up)                      # above the wall: its section
    assert page.sel_header == section
    QTest.keyClick(page, Qt.Key.Key_Left)                    # fold it
    _pump(app)
    assert not page.findChildren(lp.ResourceCard)
    page._set_view("list") if hasattr(page, "_set_view") else None
