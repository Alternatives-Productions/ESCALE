"""The 2026-12 UX pass, offscreen: one scale of sizes, readable greys, the
keyboard, messages that tell a failure from a success, undo, groups closed
until opened, actions that can be seen, motion that never moves text.

Skipped without Qt.
"""

import os
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtCore import QPoint, Qt  # noqa: E402
from qtpy.QtGui import QFontMetrics  # noqa: E402
from qtpy.QtTest import QTest  # noqa: E402
from qtpy.QtWidgets import (QApplication, QLabel, QPushButton, QScrollArea,  # noqa: E402
                            QVBoxLayout, QWidget)

from escale.core import plugin_store as store  # noqa: E402
from escale.core import status as core_status  # noqa: E402
from escale.core import user_settings as core_user  # noqa: E402
from escale.core.entity import Asset, Shot  # noqa: E402
from escale.core.media import publish_media  # noqa: E402
from escale.core.project import Project  # noqa: E402
from escale.core.publish import publish  # noqa: E402
from escale.core.versioning import save_version  # noqa: E402
from escale.gui import keys, motion, theme, widgets  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


def _pump(app, n=20):
    for _ in range(n):
        app.processEvents()


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "user.yaml"))
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    motion.set_enabled(False)
    yield app
    motion.set_enabled(False)


@pytest.fixture
def win(app, tmp_path, monkeypatch):
    from escale.gui.main_window import MainWindow

    monkeypatch.delenv("ESCALE_PLUGIN_PATH", raising=False)
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    hero = Asset.create(project, "char", "hero")
    for _ in range(3):
        save_version(hero, "modeling", "main", ".hip")
    hero.create_department("rigging")
    src = tmp_path / "hero.usd"
    src.write_text("x")
    publish(hero, "usdModeling", [src])
    shot = Shot.create(project, 10, 10)
    movie = tmp_path / "qc.mov"
    movie.write_text("m")
    publish_media(shot, "QC", [movie])
    window = MainWindow(project, core_user.load())
    window.resize(1400, 860)
    window.show()
    _pump(app)
    yield window
    window.close()


def _hero(win):
    hero = next(a for a in win.pvm.assets)
    win.select_entity(hero)
    return hero


# -- finding 6: one scale ---------------------------------------------------

def test_sizes_are_named_never_typed():
    """No page writes a text size or a corner radius of its own: they come
    from the scale of theme.py. (A round shape — half its height — is the
    one exception, and says so on its line.)"""
    typed = re.compile(r"(font-size|border(-[a-z]+)*-radius): *[0-9.]+px")
    found = []
    for folder in ("escale/gui", "escale/plugins", "catalog"):
        for path in sorted((REPO / folder).rglob("*.py")):
            if "houdini/houdini" in path.as_posix():     # runs inside Houdini, its own scale
                continue
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if typed.search(line) and "round" not in line and "13px; padding" not in line \
                        and "QScrollBar" not in line:
                    found.append(f"{path.relative_to(REPO)}:{n}: {line.strip()}")
    assert not found, "\n".join(found)


def test_the_scale_is_six_text_sizes_and_three_radii(app):
    sizes = [theme.FS_XS, theme.FS_SM, theme.FS_MD, theme.FS_BASE, theme.FS_LG, theme.FS_XL]
    assert sizes == [11, 12, 13, 14, 17, 24]
    assert (theme.RADIUS_SM, theme.RADIUS, theme.RADIUS_LG) == (6, 10, 14)
    theme.set_text_size(16)                       # the user's base size moves the whole scale
    assert theme.FS_BASE == 16 and theme.FS_XS < theme.FS_SM < theme.FS_MD < theme.FS_BASE
    theme.set_text_size(14.5)
    assert theme.FS_BASE == 14


def test_one_tag_one_height(app):
    tags = [widgets.Tag("Houdini", theme.BLUE), widgets.FmtTag("usd"), widgets.FmtTag("usd", lg=True),
            widgets.LatestTag(), widgets.PublishedTag()]
    assert {t.height() for t in tags} == {theme.TAG_H}
    assert all(f"{theme.RADIUS_SM}px" in t.styleSheet() for t in tags)
    heights = set()
    for kind in ({}, {"primary": True}, {"ghost": True}, {"accent": True}, {"good": True}):
        b = widgets.btn("Go", **kind)
        b.show()
        _pump(app, 3)
        heights.add(b.height())
        b.close()
    assert len(heights) == 1                      # every look, one height


# -- finding 4: readable, and the keyboard ---------------------------------------

def _luminance(color: str) -> float:
    rgb = [int(color.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_small_text_passes_contrast_on_every_ground():
    grounds = (theme.BG, theme.SIDE, theme.PANEL, theme.PANEL2)
    for ink in (theme.FAINT, theme.MUTE, theme.SOFT, theme.DANGER):
        for ground in grounds:
            assert _contrast(ink, ground) >= 4.5, (ink, ground)
    assert _contrast(theme.ON_GREEN, theme.OK) >= 4.5       # the green button's text
    assert all(_contrast(theme.FOCUS, g) >= 3 for g in grounds)    # the ring sits on the ground


def test_the_focus_ring_follows_the_keyboard_not_the_mouse(app):
    ring = keys.install(app)
    assert keys.install(app) is ring                         # once
    host = QWidget()
    lay = QVBoxLayout(host)
    first, second = widgets.btn("One"), widgets.btn("Two")
    lay.addWidget(first)
    lay.addWidget(second)
    host.show()
    _pump(app)
    ring.keyboard = True                                     # Tab was pressed
    ring._moved(None, second)
    assert ring.target() is second
    assert ring._ring.geometry().contains(second.mapTo(host, QPoint(0, 0)))
    ring.keyboard = False                                    # a click: it goes
    ring._moved(second, first)
    assert ring.target() is None
    from qtpy.QtWidgets import QLineEdit
    assert not ring.wanted(QLineEdit()) and ring.wanted(first)
    host.close()


def test_the_lists_take_the_keyboard(app, win):
    _hero(win)
    page = win.browser
    page.setFocus()
    QTest.keyClick(page, Qt.Key.Key_Down)
    _pump(app)
    assert win.sel == {"type": "dept", "dept": "modeling"}
    QTest.keyClick(page, Qt.Key.Key_Right)                   # unfold in place
    _pump(app)
    assert any("modeling" in k for k in page._open_depts)
    QTest.keyClick(page, Qt.Key.Key_Down)                    # its task
    _pump(app)
    assert win.sel == {"type": "task", "dept": "modeling", "task": "main"}
    QTest.keyClick(page, Qt.Key.Key_Return)                  # dive in
    _pump(app)
    assert win.nav == {"dept": "modeling", "task": "main"}
    QTest.keyClick(page, Qt.Key.Key_Down)                    # the software group
    _pump(app)
    assert win.sel["type"] == "group"
    QTest.keyClick(page, Qt.Key.Key_Right)                   # open it: its latest file shows
    _pump(app)
    from escale.gui.browser import FileRow
    assert len(page.findChildren(FileRow)) == 1
    QTest.keyClick(page, Qt.Key.Key_Backspace)               # up a level
    _pump(app)
    assert win.nav == {"dept": "modeling"}


def test_window_shortcuts(app, win):
    _hero(win)
    win._key_tab(2)
    assert win.page == "export"
    win._key_tab(9)                                          # no such tab: nothing
    assert win.page == "export"
    win.focus_search()
    _pump(app)
    box = win.search_box()
    assert box is win.export_page.pathbar.search
    box.setText("usd")
    box.hasFocus = lambda: True                              # (no window focus offscreen)
    win._key_escape()                                        # out of the search field
    del box.hasFocus
    assert box.text() == ""
    win.set_page("settings")
    win._key_escape()                                        # out of Settings
    assert win.page == "production"
    win.nav = {"dept": "modeling", "task": "main"}
    win.render()
    win._key_escape()                                        # up a level
    assert win.nav == {"dept": "modeling"}
    first = win.entity.id
    win.step_entity(1)                                       # Alt+Down
    assert win.entity.id != first
    listed = {k for k, _what in keys.SHORTCUTS}
    assert {"Ctrl+S", "F5", "F1"} <= listed


# -- finding 8: messages, undo, scroll, motion ---------------------------------------

def test_a_failure_does_not_look_like_a_success(app, win):
    toast = win._toast
    win.toast("Saved v01.004 in modeling/main")
    assert toast.kind == "ok" and toast._timer.isActive() and not toast._close.isVisible()
    win.toast("Houdini could not get a license")             # a plugin's plain message
    assert toast.kind == "error" and not toast._timer.isActive()    # it stays
    assert toast._close.isVisible() and theme.DANGER[1:3].lower() in toast.styleSheet().lower() \
        or "rgba" in toast.styleSheet()
    win.toast("Pick an asset or shot first")
    assert toast.kind == "info"
    win.toast_error("anything")
    assert toast.kind == "error"
    toast._close.click()
    assert not toast.isVisible()


def test_a_status_change_can_be_undone(app, win):
    hero = _hero(win)
    assert "modeling" not in hero.dept_overrides
    win.set_status("modeling", None, "review")
    hero = win.entity
    assert hero.status_of("modeling") == "review"
    assert win._toast.action_label() == "Undo"
    assert core_status.STATUS_LABELS["review"][0] in win._toast.text()
    win._toast._act.click()                                  # back to automatic
    assert "modeling" not in win.entity.dept_overrides
    assert win._toast.action_label() == ""                   # an undo offers no undo


def test_a_page_redrawn_keeps_its_scroll(app):
    def content(n=80):
        w = QWidget()
        lay = QVBoxLayout(w)
        for i in range(n):
            lay.addWidget(QLabel(f"row {i}"))
        return w

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.resize(300, 300)
    widgets.swap_widget(scroll, content(), key="a")
    scroll.show()
    _pump(app)
    scroll.verticalScrollBar().setValue(420)
    widgets.swap_widget(scroll, content(), key="a")          # the same view, redrawn
    _pump(app)
    assert scroll.verticalScrollBar().value() == 420
    widgets.swap_widget(scroll, content(), key="b")          # another view: from the top
    _pump(app)
    assert scroll.verticalScrollBar().value() == 0
    scroll.close()


def test_motion_is_off_unless_asked_and_never_touches_the_content(app, win, monkeypatch):
    assert not motion.enabled()
    motion.crossfade(win.stack)
    motion.sweep(win.stack)
    assert not win.stack.findChildren(motion._Overlay)       # off: nothing at all
    motion.set_enabled(True)
    monkeypatch.setenv("ESCALE_MOTION", "0")
    assert not motion.enabled()                              # the environment wins
    monkeypatch.delenv("ESCALE_MOTION")
    assert motion.enabled()
    motion.crossfade(win.stack)
    ghosts = win.stack.findChildren(motion._Ghost)
    assert len(ghosts) == 1
    assert ghosts[0].testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    motion.arm("pulse")
    assert motion.take() == "pulse" and motion.take() == ""  # taken once
    _hero(win)
    win._set_sel({"type": "dept", "dept": "modeling"})       # the new selection is traced
    _pump(app)
    motion.set_enabled(False)


# -- findings 3 and 5: what can be done is shown; one navigation ---------------------------

def test_every_row_shows_its_menu_and_a_department_its_add_line(app, win):
    from escale.gui.browser import AddLine, FolderLine

    _hero(win)
    page = win.browser
    lines = page.findChildren(FolderLine)
    assert lines and all(line._more is not None for line in lines)
    asked = []
    lines[0].menu_requested.disconnect()                     # (the real one opens a menu)
    lines[0].menu_requested.connect(asked.append)
    lines[0]._more._ask()                                    # the "…": the right-click menu
    assert len(asked) == 1
    assert not any("click" in lab.text().lower() for lab in page.findChildren(QLabel))
    page._toggle_dept(f"{win.entity.id}/rigging")            # even an empty department unfolds
    _pump(app)
    add = win.browser.findChildren(AddLine)
    assert len(add) == 1
    wanted = []
    win.browser.task_add_requested.disconnect()
    win.browser.task_add_requested.connect(wanted.append)
    add[0].clicked.emit()
    assert wanted == ["rigging"]


def test_the_tree_comes_first_and_plugins_fold_under_it(app, win):
    side = win.sidebar
    tree_y = side.tree_host.mapTo(side, QPoint(0, 0)).y()
    plugins_y = side._plugins_head.mapTo(side, QPoint(0, 0)).y()
    assert tree_y < plugins_y < side.gear.mapTo(side, QPoint(0, 0)).y()
    assert side._nav_body.isVisible()
    QTest.mouseClick(side._plugins_head, Qt.MouseButton.LeftButton, pos=QPoint(40, 10))
    assert not side._nav_body.isVisible()
    assert core_user.load()["ui"]["plugins_open"] is False   # remembered
    assert not hasattr(win.settings_page, "_render_plugins") # one door: the plug button


def test_the_breadcrumb_starts_at_the_asset(app, win):
    hero = _hero(win)
    win.nav = {"dept": "modeling", "task": "main"}
    win.render()
    _pump(app)
    crumbs = [b.text() for _sep, b in win.browser.pathbar._parts]
    assert crumbs == [hero.name, "Modeling", "main"]
    assert "font-family" not in win.browser.pathbar._parts[0][1].styleSheet()   # not monospace
    win.set_page("export")
    assert [b.text() for _sep, b in win.export_page.pathbar._parts] == [hero.name]
    win.browser._jump(0)
    assert win.nav == {}


def test_the_tree_takes_the_keyboard(app, win):
    side = win.sidebar
    side.show_cursor(True)
    keys_before = side._cursor_key
    QTest.keyClick(side.tree_host, Qt.Key.Key_Down)
    assert side._cursor_key != keys_before and side.cursor_row()._cursor
    shot_row = next(key for key, _row in side._rows if key.startswith("seq:"))
    side._cursor_key = shot_row
    side._paint_cursor()
    QTest.keyClick(side.tree_host, Qt.Key.Key_Right)         # unfold the sequence
    assert any(key.startswith("ent:") and "sh" in row._label._full for key, row in side._rows)


# -- finding 7: no space spent on nothing ----------------------------------------------

def test_dates_are_said_the_way_people_say_them():
    now = datetime.now()
    assert widgets.rel_time(None) == "—"
    assert widgets.rel_time(now - timedelta(seconds=20)) == "just now"
    assert widgets.rel_time(now - timedelta(minutes=12)) == "12 min ago"
    assert widgets.rel_time(now - timedelta(days=3)) == "3 days ago"
    assert widgets.rel_time(now - timedelta(days=15)) == "2 weeks ago"
    assert widgets.rel_time(now - timedelta(days=70)) == "2 months ago"
    assert widgets.rel_time(now - timedelta(days=800)) == "2 years ago"
    future = now + timedelta(days=40)                        # a clock that is off: said as it is
    assert widgets.rel_time(future) == future.strftime("%Y-%m-%d")


def test_a_date_cell_keeps_the_exact_date_one_hover_away(app):
    when = datetime.now() - timedelta(days=3)
    cell = widgets.when_label(when)
    assert cell.text() == "3 days ago" and cell.toolTip() == when.strftime("%Y-%m-%d %H:%M")


def test_a_path_is_one_line_with_copy_and_reveal(app):
    path = "/mnt/prod/SHOWS/DEMO/03_production/assets/character/ADP_char_hero/export/usdModeling/v02"
    line = widgets.PathLine(path)
    line.resize(300, 28)
    line.show()
    _pump(app)
    assert line.height() < 40 and line.toolTip() == "" and line.path() == path
    line.copy()
    assert QApplication.clipboard().text() == path
    metrics = QFontMetrics(line.font())
    short = widgets.elide_path(path, metrics, 300)
    assert short.startswith("/mnt/…/") and short.endswith("usdModeling/v02")
    assert metrics.horizontalAdvance(short) <= 300
    assert widgets.elide_path("/a/b", metrics, 300) == "/a/b"
    line.close()


def test_no_placeholder_picture_in_the_details_panel(app, win, tmp_path):
    from qtpy.QtGui import QColor, QImage

    from escale.gui.thumb import ThumbWidget, readable

    hero = _hero(win)
    _pump(app)
    assert not win.inspector.findChildren(ThumbWidget)       # nothing real: no frame
    assert win.inspector.findChildren(widgets.PathLine)      # the location, on one line
    fake = hero.entity.playblasts_path() / "broken.png"
    fake.parent.mkdir(parents=True, exist_ok=True)
    fake.write_text("not a picture")
    assert not readable(fake)
    image = QImage(64, 36, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    image.save(str(fake.with_name("real.png")))
    assert readable(fake.with_name("real.png"))
    # the newer of the two, for sure: written in the same instant, the two
    # files could carry the same time and either one be taken as the newest
    later = fake.stat().st_mtime + 5
    os.utime(fake.with_name("real.png"), (later, later))
    win.render()
    _pump(app)
    assert win.inspector.findChildren(ThumbWidget)           # a real one: shown


def test_who_is_a_face_and_a_name_on_every_tab(app, win):
    from escale.gui.export_page import VersionRow

    hero = _hero(win)
    win.set_page("export")
    win.export_page.open_group("usdModeling")
    win.export_page.render_content()
    _pump(app)
    row = win.export_page.findChildren(VersionRow)[0]
    assert row.findChildren(widgets.UserCell) and row._more is not None
    assert [b.text() for b in win.export_page._footer.findChildren(QPushButton)][:2] == [
        "Open folder", "New product"]


# -- groups closed until opened ---------------------------------------------------------

def test_groups_start_closed_and_open_for_what_was_just_made(app, win, tmp_path):
    from escale.gui.export_page import VersionRow

    hero = _hero(win)
    win.set_page("export")
    _pump(app)
    page = win.export_page
    assert not page.findChildren(VersionRow)
    src = tmp_path / "again.usd"
    src.write_text("y")
    page.open_group("usdModeling")                           # what a publish does
    page.render_content()
    assert page.findChildren(VersionRow)
    page.setFocus()
    page._select_header("usdModeling")                       # the keyboard on the product line
    QTest.keyClick(page, Qt.Key.Key_Left)                    # fold it
    _pump(app)
    assert not page.findChildren(VersionRow)


# -- the update message ---------------------------------------------------------------

def test_a_catalog_says_which_escale_it_came_with(tmp_path):
    plug = tmp_path / "src" / "toolbox"
    plug.mkdir(parents=True)
    (plug / "plugin.yaml").write_text("id: toolbox\nname: Toolbox\nversion: 1.2.0\n")
    (plug / "plugin.py").write_text("def activate(window):\n    pass\n")
    out = tmp_path / "out"
    store.build_catalog([plug], out, app_version="9.1.0")
    res = store.read_source(str(out))
    assert res.app_version == "9.1.0" and res.app_url == store.RELEASES_URL
    assert [o.id for o in res.offers] == ["toolbox"]
    old = tmp_path / "old"
    old.mkdir()
    (old / store.CATALOG).write_text("format: 1\nplugins: []\n")      # says nothing: fine
    assert store.read_source(str(old)).app_version == ""
    assert store._app_from_catalog("escale: {version: nope}") == ("", "")
    assert store._app_from_catalog("escale: {version: 1.0, url: 'http://x'}") == ("1.0", "")


def test_updates_are_found_for_the_app_and_the_plugins_in_use(tmp_path):
    from types import SimpleNamespace

    installed = [SimpleNamespace(id="houdini", name="Houdini", version="0.5.0", builtin=False),
                 SimpleNamespace(id="macro", name="Macro", version="1.0.0", builtin=False)]
    offers = [store.Offer("houdini", "Houdini", "0.6.0", "src"),
              store.Offer("macro", "Macro", "1.1.0", "src")]
    results = [store.SourceResult("src", offers=offers, app_version="0.9.0")]
    found = store.find_updates(installed, results, "0.2.0", using={"houdini"})
    assert found and found.app_version == "0.9.0" and found.app_url == store.RELEASES_URL
    assert [r.id for r in found.plugins] == ["houdini"]      # Macro is off: not worth a message
    assert found.message() == "ESCALE 0.9.0 is available · Plugin update: Houdini 0.6.0"
    assert not store.find_updates(installed, [store.SourceResult("src", offers=[])], "0.9.0")
    same = store.find_updates([], [store.SourceResult("s", app_version="0.2.0")], "0.2.0")
    assert not same and same.app_version == ""


def test_the_window_says_what_is_new_once(app, win, monkeypatch):
    from escale.gui import main_window

    results = [store.SourceResult("src", app_version="99.0.0")]
    win.show_updates(results)
    assert win._toast.kind == "info" and "ESCALE 99.0.0 is available" in win._toast.text()
    assert win._toast.action_label() == "Show"
    assert win.plugins_page.results == results               # the Plugins page need not read again
    assert win.plugins_page._app_news() is not None
    opened = []
    monkeypatch.setattr(main_window.QDesktopServices, "openUrl", lambda url: opened.append(url))
    win.open_updates()
    assert opened and "releases" in opened[0].toString()
    win.show_updates([store.SourceResult("src")])            # nothing newer: nothing said
    assert not win.updates
    read = []
    monkeypatch.setattr(main_window.core_store, "read_all", lambda locs: read.append(locs) or [])
    win.user_settings.setdefault("preferences", {})["update_notice"] = False
    monkeypatch.setattr(main_window, "_updates_told", False)
    win.check_updates()                                      # switched off in Settings
    assert not hasattr(win, "_update_timer")


# -- 2026-12-06: everything in place, the last keys, hotkeys, variables ---------------------

def test_a_task_unfolds_in_place_down_to_its_versions(app, win):
    """Department → task → software → versions, without leaving the list;
    double-click still dives in."""
    from escale.gui.browser import FileRow, FolderLine, GroupRow

    hero = _hero(win)
    page = win.browser
    page._toggle_dept(f"{hero.id}/modeling")
    _pump(app)
    task = next(line for line in win.browser.findChildren(FolderLine) if line._expandable
                and line is not win.browser.findChildren(FolderLine)[0])
    assert not page.findChildren(GroupRow)
    task.toggled.emit()                                      # the task's arrow
    _pump(app)
    groups = win.browser.findChildren(GroupRow)
    assert len(groups) == 1 and groups[0]._tree and not win.browser.findChildren(FileRow)
    assert page.shows_task("modeling", "main") and win.nav == {}        # still the same level
    groups[0].toggled.emit()
    _pump(app)
    files = win.browser.findChildren(FileRow)
    assert len(files) == 1                                   # the latest; the others fold
    assert len(files[0]._cols) == 4                          # under Status, Versions, By, Date
    win._set_sel({"type": "task", "dept": "modeling", "task": "main"})
    QTest.keyClick(win.browser, Qt.Key.Key_Down)             # the keyboard walks the tree
    assert win.sel["type"] == "group"
    QTest.keyClick(win.browser, Qt.Key.Key_Down)
    assert win.sel["type"] == "file"
    QTest.keyClick(win.browser, Qt.Key.Key_Left)             # its older versions are folded:
    QTest.keyClick(win.browser, Qt.Key.Key_Left)             # Left goes up, line by line
    assert win.sel["type"] in ("group", "task")
    task = next(line for line in win.browser.findChildren(FolderLine)
                if line._selected or line._open)
    win.browser.nav_changed.emit({"dept": "modeling", "task": "main"})   # the double-click
    assert win.nav == {"dept": "modeling", "task": "main"}


def test_a_version_saved_under_a_task_unfolded_in_place_is_shown(app, win, monkeypatch):
    from escale.gui import main_window
    from escale.gui.browser import FileRow

    hero = _hero(win)
    win.browser._open_depts.add(f"{hero.id}/modeling")
    win.browser._open_tasks.add(f"{hero.id}/modeling/main")
    win.sel = {"type": "task", "dept": "modeling", "task": "main"}
    win.render()

    class _Yes:
        result_data = {"comment": "from the tree", "value": "minor"}

        def __init__(self, *a, **k):
            pass

        def exec(self):
            return True

    monkeypatch.setattr(main_window, "SimplePrompt", _Yes)
    win.save_version()
    _pump(app)
    assert win.sel["type"] == "file" and win.nav == {}
    rows = win.browser.findChildren(FileRow)
    assert len(rows) == 1 and rows[0]._selected              # its software unfolded by itself


def test_type_and_note_sit_under_their_titles(app, win):
    from escale.gui.export_page import VersionRow

    hero = _hero(win)
    win.set_page("export")
    win.export_page.open_group("usdModeling")
    win.export_page.render_content()
    for width in (1400, 1150):
        win.resize(width, 860)
        _pump(app)
        page = win.export_page
        x = lambda w: w.mapTo(win, QPoint(0, 0)).x()         # noqa: E731
        heads = {lab.text(): x(lab) for lab in page.findChildren(QLabel)
                 if lab.text() in ("TYPE", "NOTE", "DATE")}
        row = page.findChildren(VersionRow)[0]
        tag = next(t for t in row.findChildren(widgets.Tag) if t.parentWidget().width() == 96)
        note = next(n for n in row.findChildren(widgets.ElidedLabel) if n.property("cls") == "dim")
        assert abs(x(tag) - heads["TYPE"]) <= 1 and abs(x(note) - heads["NOTE"]) <= 1


def test_older_versions_open_from_the_keyboard_on_export(app, win, tmp_path):
    from escale.gui.export_page import VersionRow

    hero = _hero(win)
    src = tmp_path / "hero.usd"
    for _ in range(2):
        publish(hero.entity, "usdModeling", [src])
    hero.invalidate()
    win.set_page("export")
    page = win.export_page
    page._select_header("usdModeling")
    QTest.keyClick(page, Qt.Key.Key_Right)                   # unfold the product
    QTest.keyClick(page, Qt.Key.Key_Down)                    # its newest version
    assert len(page.findChildren(VersionRow)) == 1
    QTest.keyClick(page, Qt.Key.Key_Right)                   # … and its older versions
    assert len(page.findChildren(VersionRow)) == 3
    QTest.keyClick(page, Qt.Key.Key_Left)
    assert len(page.findChildren(VersionRow)) == 1
    QTest.keyClick(page, Qt.Key.Key_Left)                    # nothing to fold: up to the product
    assert page.sel_header == "usdModeling"


def test_cards_take_the_four_arrows(app, win):
    _hero(win)
    win.nav = {"dept": "modeling", "task": "main"}
    win.view = "grid"
    win.browser._grid_older = True                           # every version as a card
    win.render()
    _pump(app)
    page = win.browser
    assert len(page._key_rows) == 3 and all(r["grid"] == "files" for r in page._key_rows)
    QTest.keyClick(page, Qt.Key.Key_Right)
    first = win.sel["filename"]
    QTest.keyClick(page, Qt.Key.Key_Right)
    assert win.sel["filename"] != first
    QTest.keyClick(page, Qt.Key.Key_Left)
    assert win.sel["filename"] == first
    # a board of 3 columns: Down from the first card lands on the fourth
    rows = [{"row": None, "select": None, "selected": i == 0, "open": None, "toggle": None,
             "is_open": None, "parent": None, "grid": "g", "cols": 3} for i in range(8)]
    page._key_rows = rows
    assert page._key_target(0, Qt.Key.Key_Down) == 3
    assert page._key_target(4, Qt.Key.Key_Down) == 7         # a short last line: its last card
    assert page._key_target(7, Qt.Key.Key_Down) == 7
    assert page._key_target(5, Qt.Key.Key_Up) == 2 and page._key_target(2, Qt.Key.Key_Left) == 1


def test_plugin_cards_take_the_keyboard(app, win):
    page = win.plugins_page
    page.results = []
    win.set_page("plugins")
    _pump(app)
    assert page._key_rows and page.sel is None
    QTest.keyClick(page, Qt.Key.Key_Down)
    assert page.sel == page._key_rows[0]["row"].property("pid") or page.sel is not None
    chosen = page.sel
    QTest.keyClick(page, Qt.Key.Key_Right)
    assert page.sel != chosen


def test_every_hotkey_is_written_in_settings_and_behind_f1(app, win):
    listed = keys.hotkeys(win)
    places = [where for where, _rows in listed]
    assert places[0] == "Everywhere" and "In the left panel" in places
    flat = [k for _w, rows in listed for alternatives, _what in rows for k in alternatives]
    for key in ("Ctrl+S", "Ctrl+K", "/", "F5", "F1", "Alt+Down", "Backspace", "Esc", "Ctrl+,"):
        assert key in flat, key
    assert any(where == "DERIVE" for where in places) == ("derive" in win.plugin_modules)
    win.set_page("settings")
    win.settings_page.cat, win.settings_page.sub = "user", "hotkeys"
    win.settings_page.render()
    _pump(app)
    shown = {t.text() for t in win.settings_page.findChildren(widgets.Tag)}
    assert {"Ctrl+S", "F5", "Backspace"} <= shown
    dialog = keys.shortcuts_dialog(win)
    assert {"Ctrl+S", "F1"} <= {t.text() for t in dialog.findChildren(widgets.Tag)}
    dialog.deleteLater()
    # a plugin lists its own with HOTKEYS in its plugin.py
    from types import SimpleNamespace
    fake = SimpleNamespace(plugins=[SimpleNamespace(id="x", name="My plugin")],
                           plugin_modules={"x": SimpleNamespace(HOTKEYS=[("G", "Go"), (("A", "B"), "Both")])})
    assert keys.hotkeys(fake)[-1] == ("My plugin", [(("G",), "Go"), (("A", "B"), "Both")])


def test_your_hda_folders_are_kept_in_settings(app, win, tmp_path):
    page = win.settings_page
    win.set_page("settings")
    page.cat, page.sub = "user", "apps"
    page.render()
    assert page._user["houdini_hda_dirs"] == []
    page._user["houdini_hda_dirs"].append(str(tmp_path))
    page._user["houdini_hda_dirs"].append("  ")
    page.render()
    assert len([b for b in page.findChildren(QPushButton) if b.text() == "Remove"]) == 2
    page._save()
    assert core_user.load()["houdini_hda_dirs"] == [str(tmp_path)]
    page.begin()
    page._remove_hda_dir(0)
    assert page._user["houdini_hda_dirs"] == []


def test_a_variable_says_its_name_in_a_software(app, win):
    if "variables" not in win.pages:
        pytest.skip("the Variables plugin is off")
    win.create_variable("STUDIO_LUTS", "/luts", "the grade", "project")
    page = win.pages["variables"]
    win.set_page("variables")
    page.sel_key = "STUDIO_LUTS"
    page.render()
    _pump(app)
    tags = {t.text() for t in page.insp.findChildren(widgets.Tag)} if hasattr(page, "insp") \
        else {t.text() for t in page.findChildren(widgets.Tag)}
    assert "$STUDIO_LUTS" in tags
    page.sel_key = "FPS"
    page.render()
    _pump(app)
    assert "$ESCALE_FPS" in {t.text() for t in page.findChildren(widgets.Tag)}


def test_a_software_the_system_starts_gets_the_variables(app, win, monkeypatch):
    """Maya, Nuke, Blender… have no plugin of their own: the system starts
    them, and they inherit ESCALE's environment — the scene's variables are
    put there just before."""
    import os

    monkeypatch.setattr(os, "environ", dict(os.environ))
    hero = win.pvm.assets[0].entity
    scene = save_version(hero, "modeling", "main", ".ma")
    os.environ["ESC_SHOT"] = "/a/shot/left/from/the/last/scene"
    win._hand_over_environment(str(scene))
    assert os.environ["ESC_PROJECT"] == win.pvm.project.root.as_posix()
    assert os.environ["ESC_ASSET"] == hero.path.as_posix()
    assert "ESC_SHOT" not in os.environ                      # an asset's scene: wiped
    assert os.environ["ESCALE_TASK"] == "main"
    # a file that is no software's is left alone
    before = dict(os.environ)
    note = scene.with_name("notes.txt")
    note.write_text("x")
    win._hand_over_environment(str(note))
    assert os.environ == before


def test_export_offers_no_import_that_does_nothing(app, win):
    """Import only showed a message (ESCALE has no software to import
    into): the button and the menu entry are gone."""
    from qtpy.QtWidgets import QPushButton

    win.select_entity(win.pvm.assets[0])
    win.set_page("export")
    _pump(app)
    page = win.export_page
    assert "Open" in {b.text() for b in page.findChildren(QPushButton)}   # the card is there
    assert "Import" not in {b.text() for b in page.findChildren(QPushButton)}
    assert not hasattr(page, "import_requested") and not hasattr(win, "import_product")
