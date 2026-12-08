"""The rest of THE PROTOCOL on the page (core/protocol_doc.py): software
files, task statuses and the folder hierarchy — written from what the code
knows and from the project's own layout, never typed a second time. The
window part is skipped without Qt."""

import os

import pytest

from escale.core import (convention_doc, convention_html, filetypes, layout, protocol_doc,
                         status)
from escale.core.config import FOLDER_ROLES
from escale.core.entity import Asset
from escale.core.project import Project


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


def _chapter(doc, anchor):
    return next(c for c in doc["chapters"] if c["id"] == anchor)


def _blocks(chapter, kind):
    return [value for k, value in chapter["blocks"] if k == kind]


def _tree(chapter) -> dict:
    """``{name: (depth, what)}`` of the chapter's folder tree."""
    (tree,) = _blocks(chapter, "tree")
    return {name: (depth, what) for depth, name, what in tree["rows"]}


def _text(chapter) -> str:
    out = []
    for kind, value in chapter["blocks"]:
        if kind in ("p", "note", "path"):
            out.append(value)
        elif kind == "list":
            out += value
    return "\n".join(out)


# -- the three parts ---------------------------------------------------------------------

def test_the_page_has_the_three_parts_of_the_protocol(project):
    doc = convention_doc.build(project)
    assert [p["title"] for p in doc["parts"]] == list(protocol_doc.PARTS) == [
        "Naming convention", "Task statuses", "Folder hierarchy"]
    assert doc["parts"][0]["chapters"][-1] == "software"       # still a naming chapter
    assert doc["parts"][1]["chapters"] == ["statuses"]
    assert doc["parts"][2]["chapters"] == ["root", "assetfolder", "shotfolder"]
    # every chapter belongs to one part, and the parts cover every chapter
    assert sum(len(p["chapters"]) for p in doc["parts"]) == len(doc["chapters"]) == 15
    assert all(c["part"] in protocol_doc.PARTS for c in doc["chapters"])
    assert "tracked and filed" in doc["lead"]
    # without a project: THE PROTOCOL itself
    assert [c["id"] for c in convention_doc.build(None)["chapters"]][-5:] == [
        "software", "statuses", "root", "assetfolder", "shotfolder"]


# -- software files ----------------------------------------------------------------------

def test_the_softwares_are_the_ones_the_code_lists(project):
    doc = convention_doc.build(project)
    (table,) = _blocks(_chapter(doc, "software"), "table")
    assert [row[0] for row in table["rows"]] == [label for label, _e in
                                                 filetypes.DCC_TYPES.values()]
    for row, (_label, extensions) in zip(table["rows"], filetypes.DCC_TYPES.values()):
        assert all(f"`{e}`" in row[1] for e in extensions)
        assert row[2]                                   # every software says what it is for
    assert set(protocol_doc.SOFTWARE_USE) == set(filetypes.DCC_TYPES)
    assert f"**{len(filetypes.DCC_TYPES)} softwares**" in _text(_chapter(doc, "software"))
    # the table is said once: it left the Scene files chapter
    assert _blocks(_chapter(doc, "scenes"), "table") == []
    assert "*Software files*" in _text(_chapter(doc, "scenes"))


# -- task statuses -----------------------------------------------------------------------

def test_the_statuses_are_the_ones_the_code_uses(project, monkeypatch):
    chapter = _chapter(convention_doc.build(project), "statuses")
    (table,) = _blocks(chapter, "table")
    assert [row[0] for row in table["rows"]] == [status.STATUS_LABELS[k][0]
                                                 for k in status.STATUSES]
    assert [row[1] for row in table["rows"]] == [status.STATUS_MEANING[k]
                                                 for k in status.STATUSES]
    counts = dict(zip(status.STATUSES, (row[2] for row in table["rows"])))
    assert counts["done"] == counts["cbb"] == "all of it" and counts["wip"] == "half"
    assert counts["review"] == "three quarters" and counts["todo"] == "nothing"
    assert counts["omit"] == "left out of the count"
    text = _text(chapter)
    assert f"**{len(status.STATUSES)} statuses**" in text
    assert "Todo → Ready → WIP → Waiting For Approval → Done" in text
    assert "*Could Be Better* and *Done* mean **approved**" in text
    assert "*Waiting For Approval* counts for three quarters" in text
    assert "ESCALE does not check who sets a status" in text

    # nothing is typed twice: change what the code says, the page follows
    monkeypatch.setitem(status.STATUS_LABELS, "review", ("In Review", "review"))
    monkeypatch.setitem(status.STATUS_MEANING, "review", "Shown to the supervisor")
    monkeypatch.setitem(status.WEIGHTS, "review", 0.5)
    chapter = _chapter(convention_doc.build(project), "statuses")
    (table,) = _blocks(chapter, "table")
    assert ["In Review", "Shown to the supervisor", "half"] in table["rows"]
    assert "Waiting For Approval" not in _text(chapter)
    assert "WIP → In Review → Done" in _text(chapter)


# -- the folders -------------------------------------------------------------------------

def test_the_folders_are_the_roles_and_the_projects_layout(project):
    doc = convention_doc.build(project)
    root = _tree(_chapter(doc, "root"))
    hints = {default: what for _role, default, _where, what in FOLDER_ROLES}
    assert root["00_pipeline/"] == (0, hints["00_pipeline"])
    assert root["03_production/"] == (0, hints["03_production"])
    assert root["assets/"] == (1, hints["assets"]) and root["shots/"][0] == 1
    assert root["character/"] == (2, "the `char` assets")
    assert root["presetScenes/"][0] == 1 and "not read" not in root["presetScenes/"][1]
    assert "not read by ESCALE yet" in root["hooks/"][1]         # said, not hidden
    assert root["02_preproduction/"][1] == protocol_doc.ROOT_MEANING["02_preproduction"]
    assert "**In this project**" not in _text(_chapter(doc, "root"))

    asset = _chapter(doc, "assetfolder")
    assert _blocks(asset, "path") == ["03_production/assets/character/ADP_char_spaceMarine/"]
    inside = _tree(asset)
    assert inside["scenefiles/"] == (0, hints["scenefiles"])
    assert inside["modeling/"][0] == 1 and inside["main/"][0] == 2
    assert inside["ADP_char_spaceMarine_modeling_main_v02.001.hip"] == (3, "a version")
    assert "textures/" in inside and "v##/" in inside and "v####/" in inside
    assert "`modeling`, `rigging`" in _text(asset) and "in this project" in _text(asset)

    shot = _chapter(doc, "shotfolder")
    assert _blocks(shot, "path") == ["03_production/shots/sq0010/sq0010_sh0020/"]
    inside = _tree(shot)
    assert "textures/" not in inside and "resources/" in inside     # a shot has no textures
    assert "sq0010_sh0020_animation_main_v01.001.hip" in inside
    assert "_library/" in _text(shot)

    library = _blocks(_chapter(doc, "root"), "table")[0]
    assert [row[0] for row in library["rows"]] == ["project", "sequence", "shot", "asset"]
    assert library["rows"][0][1] == "04_ressources/<category>/"


def test_a_project_that_renamed_its_folders_reads_its_own_names(project):
    new = layout.layout_of(project.config)
    new["folders"]["scenefiles"] = "work"
    new["folders"]["production"] = "prod"
    new["folders"]["library"] = "bank"
    new["folder_hierarchy"].append("99_archive")
    new["asset_category_folders"]["char"] = "characters"
    assert layout.apply(project, new) == []
    project = Project.load(project.root)
    Asset.create(project, "char", "hero")

    doc = convention_doc.build(project)
    root = _tree(_chapter(doc, "root"))
    assert "prod/" in root and "bank/" in root and "03_production/" not in root
    assert root["characters/"] == (2, "the `char` assets")
    assert root["99_archive/"] == (0, "this project's own")
    text = _text(_chapter(doc, "root"))
    assert "**In this project**" in text and "`scenefiles` is `work` here" in text
    assert "`03_production` is `prod` here" in text

    asset = _chapter(doc, "assetfolder")
    assert _blocks(asset, "path") == ["prod/assets/characters/ADP_char_spaceMarine/"]
    assert "work/" in _tree(asset) and "scenefiles/" not in _tree(asset)
    assert "`work/<department>/<task>/`" in _text(asset)
    assert _blocks(_chapter(doc, "shotfolder"), "path") == [
        "prod/shots/sq0010/sq0010_sh0020/"]
    library = _blocks(_chapter(doc, "root"), "table")[0]
    assert library["rows"][0][1] == "bank/<category>/"
    # the naming chapters already said it; the two agree
    assert _blocks(_chapter(doc, "scenes"), "path") == [
        "<asset or shot>/work/<department>/<task>/"]


def test_the_trees_follow_the_projects_version_digits(project):
    from escale.core import convention

    convention.save(project, {"version": {"major_digits": 3, "minor_digits": 4,
                                          "counter_digits": 5}})
    inside = _tree(_chapter(convention_doc.build(project), "assetfolder"))
    assert "v###/" in inside and "v#####/" in inside


# -- the web page ------------------------------------------------------------------------

def test_the_web_page_draws_the_trees_and_groups_its_chapters(project):
    text = convention_html.render(convention_doc.build(project), "0.0.0")
    for anchor in ("software", "statuses", "root", "assetfolder", "shotfolder"):
        assert f'<section id="{anchor}">' in text and f'href="#{anchor}"' in text
    assert text.count('<div class="tree">') == 3
    assert '<div class="d2"><span class="mono">character/</span>' in text
    assert [part for part in protocol_doc.PARTS
            if f'<div class="part">{part}</div>' in text] == list(protocol_doc.PARTS)
    assert "<h1>Naming, statuses and folders</h1>" in text
    assert "Waiting For Approval" in text and "left out of the count" in text


# -- the page in the app -----------------------------------------------------------------

@pytest.fixture
def win(project, tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from qtpy.QtWidgets import QApplication

    from escale.core import user_settings as core_user
    from escale.gui import motion, theme
    from escale.gui.main_window import MainWindow

    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "user.yaml"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.delenv("ESCALE_PLUGIN_PATH", raising=False)
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    motion.set_enabled(False)
    window = MainWindow(project, core_user.load())
    window.resize(1400, 860)
    window.show()
    app.processEvents()
    yield window
    window.close()


def _section(win):
    from qtpy.QtWidgets import QApplication

    win.set_page("settings")
    win.settings_page.show_section("project", "naming")
    for _ in range(12):
        QApplication.instance().processEvents()
    return win.settings_page.convention


def test_the_app_shows_what_the_web_page_shows(win):
    from qtpy.QtWidgets import QLabel

    section = _section(win)
    assert list(section.anchors)[-6:] == ["software", "statuses", "root", "assetfolder",
                                          "shotfolder", "changing"]
    said = "\n".join(getattr(w, "plain", None) or w.text()
                     for w in section.findChildren(QLabel)).replace("​", "")
    for words in ("The project's folder", "Inside an asset", "Inside a shot",
                  "00_pipeline/", "presetScenes/", "character/", "The statuses",
                  "Waiting For Approval", "left out of the count",
                  "The softwares THE PROTOCOL is built on", "The Library's four levels"):
        assert words in said, words
    # the chapters are grouped by part, where the list of them is shown
    assert section.parts() == {"general": "Naming convention", "statuses": "Task statuses",
                               "root": "Folder hierarchy"}
    groups = [w.text() for w in win.settings_page.findChildren(QLabel)
              if w.text() in ("NAMING CONVENTION", "TASK STATUSES", "FOLDER HIERARCHY")]
    assert groups == ["NAMING CONVENTION", "TASK STATUSES", "FOLDER HIERARCHY"]
    assert set(win.settings_page.chapter_links) == set(section.anchors)
    assert win.naming_btn.toolTip().startswith("Naming convention")


def test_no_card_of_the_page_is_squeezed(win):
    """Every card (a table, a folder tree, a rule) is at least as tall as
    its lines need at the width it has. Qt's own total counted a paragraph
    kept to a readable width as if it ran the full width — fewer lines —
    so the page came out too short and the cards, which can shrink, lost
    the difference: the second line of a row was cut."""
    from qtpy.QtWidgets import QApplication, QFrame

    app = QApplication.instance()
    for width in (1400, 1180, 1020):
        win.resize(width, 760)
        section = _section(win)
        for _ in range(12):
            app.processEvents()
        assert section.height() >= section._needed_height()
        cards = [c for c in section.findChildren(QFrame)
                 if c.objectName() and c.layout() is not None and c.parent() is section]
        assert len(cards) > 20
        short = [(c.objectName(), c.height(), c.layout().totalHeightForWidth(c.width()))
                 for c in cards
                 if c.height() < c.layout().totalHeightForWidth(c.width())]
        assert short == [], (width, short[:3])
