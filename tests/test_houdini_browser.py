"""The ESCALE Browser window of the Houdini plugin, opened outside Houdini:
it must come up at a size one can read and use, whatever the screen and the
interface scale (Houdini scales its interface itself and does not let Qt do
it — a window sized in plain pixels was tiny on a 4K screen).

Skipped without Qt."""

import os
import sys

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtWidgets import QApplication  # noqa: E402

from escale.core.entity import Asset  # noqa: E402
from escale.core.plugin_store import repo_catalog  # noqa: E402
from escale.core.project import Project  # noqa: E402

sys.path.insert(0, str(repo_catalog() / "houdini" / "houdini" / "python"))

from escale_houdini import browser  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_the_window_size_follows_the_scale_and_the_screen():
    # a 4K screen where the scale is known: twice the base size
    assert browser.window_size(2.0, (3840, 2080)) == (2227, 1320)       # 58 % of the screen at least
    # the scale could not be read (1.0): still a good half of the screen, not 980 px lost in 3840
    w, h = browser.window_size(1.0, (3840, 2080))
    assert w >= 3840 * 0.58 - 1 and h >= 2080 * 0.62 - 1
    # a small laptop screen: never larger than it
    w, h = browser.window_size(1.5, (1366, 728))
    assert w <= 1366 * 0.92 + 1 and h <= 728 * 0.90 + 1
    assert browser.window_size(1.0) == browser.BASE_SIZE
    assert "font-size: 30px" in browser.stylesheet(2.0) and "font-size: 15px" in browser.stylesheet(1.0)
    assert "border: 1px" in browser.stylesheet(3.0)                     # hairlines stay hairlines


def test_the_browser_opens_readable_and_remembers_its_size(app, tmp_path, monkeypatch):
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    Asset.create(project, "char", "hero")
    assert 1.0 <= browser.ui_scale() <= 4.0                              # the real one, whatever the machine
    monkeypatch.setattr(browser, "ui_scale", lambda: 2.0)
    monkeypatch.setattr(browser, "_last_size", None)
    window = browser.Browser(project)
    screen = window._screen_rect()
    assert window.scale == 2.0
    assert window.width() >= min(browser.BASE_SIZE[0] * 2, screen.width()) * 0.92 - 2
    assert window.width() <= screen.width() and window.height() <= screen.height()
    assert window.thumb.width() == browser.THUMB_W * 2                  # the preview scales too
    assert window.minimumWidth() <= window.width()
    window.resize(window.width() - 40, window.height() - 30)
    kept = (window.width(), window.height())
    window.reject()                                                     # closed: the size is kept
    again = browser.Browser(project)
    assert (again.width(), again.height()) == kept
    again.reject()


def test_the_save_as_window_picks_a_place(app, tmp_path, monkeypatch):
    """Save As in ESCALE: asset or shot, department, task - and the name the
    scene will get, said before anything is saved."""
    from escale.core.entity import Shot
    from escale.core.versioning import save_version
    from escale_houdini import library, place

    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    hero = Asset.create(project, "char", "hero")
    Shot.create(project, 10, 10)
    save_version(hero, "lookdev", "main", ".hip")
    monkeypatch.setattr(browser, "ui_scale", lambda: 1.0)
    monkeypatch.setattr(place, "_last_size", None)
    picked = []
    window = place.PlacePicker(project, extension=".hip", on_pick=picked.append)
    assert not window.ok.isEnabled() and window.pick() is None      # nothing chosen yet
    assert window.width() >= 700

    # the scene's own place is pre-selected when it has one
    window = place.PlacePicker(project, on_pick=picked.append, current={
        "entity": library.entity_id(hero), "department": "lookdev", "task": "main"})
    assert window._entity.full_name == hero.full_name
    assert (window.department(), window.task()) == ("lookdev", "main")
    assert window.summary.text().endswith("_lookdev_main_v01.002.hip") and window.ok.isEnabled()
    window.step.setCurrentIndex(1)                                    # a new take
    assert window.summary.text().endswith("_lookdev_main_v02.001.hip")
    window.task_edit.setText("My Task")                               # not a task name
    assert not window.ok.isEnabled() and "camelCase" in window.summary.text()
    window.task_edit.setText("blocking")                              # a new task
    window.step.setCurrentIndex(0)
    assert window.summary.text().endswith("_lookdev_blocking_v01.001.hip")
    # a department of the plan the asset does not have yet is offered as (new)
    names = [window.dept_list.item(i).text() for i in range(window.dept_list.count())]
    assert names[0] == "lookdev" and any(n.endswith("(new)") for n in names)
    window.comment.setText("first pass")
    window.accept_pick()
    assert picked and picked[0]["department"] == "lookdev" and picked[0]["task"] == "blocking"
    assert picked[0]["comment"] == "first pass" and picked[0]["step"] == "minor"
    assert picked[0]["entity"].full_name == hero.full_name

    # the shots
    window = place.PlacePicker(project, on_pick=picked.append)
    window.set_kind("shot")
    assert window.tree.topLevelItemCount() == 1
    window.reject()
