"""The naming convention on screen and as a web page: the reference text
(core/convention_doc.py), the HTML page (core/convention_html.py), the
command line, and Settings → Project → Naming convention with its dialogs
(gui/convention_section.py). The window part is skipped without Qt."""

import os
import re

import pytest

from escale.core import convention, convention_doc, convention_html
from escale.core.entity import Asset, Shot
from escale.core.project import Project


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


# -- the reference ---------------------------------------------------------------------

def test_the_reference_is_the_protocol_and_follows_the_project(project):
    doc = convention_doc.build(project)
    assert doc["protocol"] and doc["changed"] == [] and doc["project"] == "ADEPT"
    assert [c["title"] for c in doc["chapters"]] == [
        "General rules", "Assets", "Shots", "Scene files", "Versions", "Publishes",
        "Textures", "Materials", "HDAs", "Renders and media",
        # the rest of THE PROTOCOL, from the code too (tests/test_protocol_doc.py)
        "Software files", "Task statuses", "Project root", "Asset folder", "Shot folder"]
    assert doc["title"] == "Naming, statuses and folders"
    rules = doc["rules"]
    assert rules["asset"]["pattern"] == "XXX_category_assetName[_LODGeo]"
    assert rules["asset"]["example"] == "ADP_char_spaceMarine"
    assert rules["scene"]["example"] == "ADP_char_spaceMarine_modeling_main_v02.001.hip"
    assert {rules[k]["state"] for k in ("names", "asset", "shot", "scene", "version",
                                        "export", "render")} == {"editable"}
    assert rules["texture"]["state"] == "fixed" and rules["material"]["state"] == "reference"
    assert rules["render"]["pattern"] == "[XXX_]entityName_identifier_v####[_type].$F4.exr"
    assert rules["render"]["example"] == "ADP_sq0010_sh0020_beauty_v0003_rgba.1001.exr"
    # what the code knows is what the page lists
    texts = str(doc)
    for code in ("DIFF", "SPCR", "ISO_<name>", "usdModeling", "bgeoFX", "slapComp", ".hipnc"):
        assert code in texts, code

    convention.save(project, {"scene": {"template": "$ENTITY-$TASK"}})
    convention.add_category(project, "veh", "vehicle")
    Asset.create(project, "veh", "tank")
    project.config["texture_types"] = {"DIFF2": "second base color"}
    project.config["media_identifiers"] = ["turntable"]
    doc = convention_doc.build(project)
    assert not doc["protocol"] and doc["changed_titles"] == ["Scene file", "Asset categories"]
    assert doc["rules"]["scene"]["pattern"] == "entityName-task_vMM.mmm.ext"
    assert doc["rules"]["asset"]["state"] == "locked"
    assert "1 asset already carries" in doc["rules"]["asset"]["why"]
    texts = str(doc)
    for own in ("veh", "vehicle", "DIFF2", "second base color", "turntable"):
        assert own in texts, own
    assert "Scene file" in convention_doc.summary(project)


def test_a_prism_project_says_so(project):
    project.config["naming_style"] = "prism"
    doc = convention_doc.build(project)
    assert doc["prism"] and doc["editing"]["title"] == "This project follows Prism"
    assert doc["rules"]["asset"]["state"] == "fixed"


# -- the web page -------------------------------------------------------------------------

def test_the_web_page_is_one_file_that_loads_nothing(project, tmp_path):
    convention.save(project, {"export": {"template": "$PRODUCT-$ENTITY"}})
    page = convention_html.write(project, tmp_path / "out" / "convention.html")
    text = page.read_text(encoding="utf-8")
    assert text.startswith("<!DOCTYPE html>")
    assert "<title>Naming, statuses and folders — ADEPT</title>" in text
    assert "THE PROTOCOL, adapted" in text and "changed: Exported file" in text
    assert "usdModeling-ADP_char_spaceMarine_v003.usd" in text
    assert 'id="changing"' in text and "Changing the convention" in text
    assert "Names are chosen once" in text and "ESCALE › Settings › Project" in text
    # nothing fetched from anywhere: no link, no script file, no web font
    assert not re.search(r'(src|href)="(https?:)?//', text)
    assert "<link" not in text and "@import" not in text and "url(" not in text
    for section in ("glance", "general", "assets", "shots", "scenes", "versions",
                    "publishes", "textures", "materials", "hdas", "renders"):
        assert f'id="{section}"' in text and f'href="#{section}"' in text
    # at a glance + the 15 chapters + changing the convention
    assert text.count("<section") == text.count("</section>") == 17
    # what a project types is shown as text, never as markup
    project.name = '<script>alert("x")</script>'
    assert "<script>alert" not in convention_html.render(convention_doc.build(project))
    plain = convention_html.render(convention_doc.build(None))
    assert "THE PROTOCOL" in plain and "ADP_char_spaceMarine" in plain


def test_the_command_line_shows_and_writes_it(project, tmp_path, capsys):
    from escale import cli

    assert cli.main(["convention", "--project", str(project.root)]) == 0
    out = capsys.readouterr().out
    assert "Naming convention — ADEPT" in out and "sq####_sh####" in out
    target = tmp_path / "page.html"
    assert cli.main(["convention", "--project", str(project.root), "--html", str(target)]) == 0
    assert target.is_file() and str(target) in capsys.readouterr().out


# -- Settings → Project → Naming convention ---------------------------------------------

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
    Asset.create(project, "char", "hero")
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
    QApplication.instance().processEvents()
    return win.settings_page.convention


def test_the_section_shows_each_rule_and_what_can_change(win):
    section = _section(win)
    assert set(section.buttons) == {"names", "asset", "shot", "scene", "version", "export",
                                    "render"}
    assert not section.buttons["asset"].isEnabled()          # an asset exists: chosen once
    assert section.buttons["shot"].isEnabled() and section.buttons["scene"].isEnabled()
    assert not section.reset.isVisible()
    assert not section.remove_buttons["char"].isEnabled()    # in use
    assert section.remove_buttons["lib"].isEnabled()
    # the old table that changed nothing is gone from Folder structure
    win.settings_page.show_section("project", "folders")
    assert not hasattr(win.settings_page, "_tpl_examples")


def test_changing_a_rule_from_its_dialog(win, monkeypatch):
    from escale.gui import convention_section as cs

    section = _section(win)
    project = win.pvm.project
    dialog = cs.EditRuleDialog(win, project, "scene")
    assert dialog.preview.text() == "ADP_char_spaceMarine_modeling_main_v02.001.hip"
    dialog.edits["template"].setText("$DEPT_$TASK")
    assert not dialog.save.isEnabled() and "ENTITY is needed" in dialog.problem.text()
    dialog.edits["template"].setText("")
    assert not dialog.save.isEnabled()
    dialog.edits["template"].setText("$ENTITY-$TASK")
    assert dialog.save.isEnabled() and dialog.preview.text() == \
        "ADP_char_spaceMarine-main_v02.001.hip"
    dialog._to_default()
    assert dialog.edits["template"].text() == "$ENTITY_$DEPT_$TASK"
    dialog.edits["template"].setText("$ENTITY-$TASK")
    dialog._submit()
    assert section._save(dialog.result_data)
    assert project.convention.scene_template == "$ENTITY-$TASK"
    assert Project.load(project.root).convention.scene_template == "$ENTITY-$TASK"
    assert section.reset.isVisible() or not section.isVisible()

    shot = cs.EditRuleDialog(win, project, "shot")
    shot.edits["sequence_prefix"].setText("seq")
    shot.edits["shot_prefix"].setText("")
    shot.pills["padding"].set_value("3", emit=True)
    assert shot.preview.text() == "seq010_020" and shot.save.isEnabled()
    shot.edits["step"].setText("ten")
    assert not shot.save.isEnabled()

    names = cs.EditRuleDialog(win, project, "names")
    names.pills["case"].set_value("free", emit=True)
    assert names.save.isEnabled() and names.preview.text() == "ADP_char_SpaceMarine"


def test_the_warning_comes_first_and_only_once(win, monkeypatch):
    from escale.gui import convention_section as cs

    section = _section(win)
    asked, opened = [], []
    monkeypatch.setattr(cs.ConventionWarning, "exec", lambda self: asked.append(1) or False)
    monkeypatch.setattr(cs.EditRuleDialog, "exec", lambda self: opened.append(self.rule) or False)
    section.change("scene")
    assert asked == [1] and opened == []                    # refused: nothing opens
    monkeypatch.setattr(cs.ConventionWarning, "exec", lambda self: asked.append(1) or True)
    section.change("scene")
    section.change("export")
    assert asked == [1, 1] and opened == ["scene", "export"]   # explained once
    warning = cs.ConventionWarning(win, win.pvm.project)
    assert not warning.enter_accepts and warning.go.text() == "I understand, change it"


def test_categories_from_the_section(win, monkeypatch):
    from escale.gui import convention_section as cs

    section = _section(win)
    project = win.pvm.project
    dialog = cs.AddCategoryDialog(win, project)
    assert not dialog.save.isEnabled()
    dialog.code.setText("Veh")
    assert not dialog.save.isEnabled()
    dialog.code.setText("veh")
    dialog.folder.setText("vehicle")
    assert dialog.save.isEnabled() and dialog.preview.text() == "ADP_veh_tank"
    dialog._submit()
    monkeypatch.setattr(cs.ConventionWarning, "exec", lambda self: True)
    picked = dialog.result_data

    def approve(self):                       # the dialog, answered at once
        self.result_data = picked
        return True

    monkeypatch.setattr(cs.AddCategoryDialog, "exec", approve)
    section.add_category()
    assert "veh" in project.convention.categories
    assert "veh" in [c["code"] for c in win.pvm.categories]       # New asset offers it
    assert "veh" in section.remove_buttons
    section.remove_category("veh")
    assert "veh" not in project.convention.categories


def test_open_as_a_web_page(win, monkeypatch, tmp_path):
    from escale.gui import convention_section as cs

    section = _section(win)
    opened = []
    monkeypatch.setattr(cs.QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    section.open_page()
    page = tmp_path / "cache" / "escale" / "convention" / "naming_convention_ADEPT.html"
    assert page.is_file() and opened and opened[0].toLocalFile() == str(page)


# -- the studio default, the Protocol tab gone, the texture reminder -----------------------

def test_the_command_line_creates_with_the_studio_names(project, tmp_path, monkeypatch, capsys):
    from escale import cli

    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "user.yaml"))
    monkeypatch.delenv(convention.STUDIO_ENV, raising=False)
    convention.save(project, {"scene": {"template": "$ENTITY-$TASK"}})
    convention.save_studio_default(convention.snapshot(project))
    assert cli.main(["create-project", "--name", "Beta", "--abbr", "BET",
                     "--root", str(tmp_path / "BETA")]) == 0
    assert "names: the studio's convention (this computer)" in capsys.readouterr().out
    assert Project.load(tmp_path / "BETA").convention.scene_template == "$ENTITY-$TASK"
    assert cli.main(["create-project", "--name", "Gamma", "--abbr", "GAM",
                     "--root", str(tmp_path / "GAMMA"), "--protocol-names"]) == 0
    assert "studio" not in capsys.readouterr().out
    assert Project.load(tmp_path / "GAMMA").convention.is_protocol


def test_the_page_reminds_to_convert_textures(project):
    texts = str(convention_doc.build(project))
    assert "Convert for the render engine when you can" in texts
    assert "`.tex` for RenderMan" in texts and "`.rat` for Karma" in texts


def test_the_protocol_tab_is_gone():
    import importlib.util

    assert importlib.util.find_spec("escale.core.protocol") is None
    assert importlib.util.find_spec("escale.gui.protocol_page") is None
    from escale.core import user_settings

    prefs = user_settings.defaults()["preferences"]
    assert "protocol_dir" not in prefs and prefs["studio_convention_file"] == ""


def test_make_it_the_studio_default_from_settings(win, monkeypatch):
    from escale.gui import convention_section as cs

    monkeypatch.delenv(convention.STUDIO_ENV, raising=False)
    assert "protocol" not in win.pages                       # no such page any more
    section = _section(win)
    project = win.pvm.project
    assert section.studio.text() == "Studio default" and not section.studio.isEnabled()
    assert section._save({"scene": {"template": "$ENTITY-$TASK"}})
    assert section.studio.text() == "Make it the studio default"
    assert section.studio.isEnabled()
    dialog = cs.StudioDefaultDialog(win, project, win.user_settings)
    assert not dialog.enter_accepts and "this computer only" in dialog.where.text()
    monkeypatch.setattr(cs.StudioDefaultDialog, "exec", lambda self: False)
    section.make_studio_default()
    assert convention.studio_default(win.user_settings) == {}             # cancelled
    monkeypatch.setattr(cs.StudioDefaultDialog, "exec", lambda self: True)
    section.make_studio_default()
    assert convention.studio_default(win.user_settings)[convention.CONFIG_KEY] == {
        "scene": {"template": "$ENTITY-$TASK"}}
    assert section.studio.text() == "Studio default" and not section.studio.isEnabled()

    # Settings > User > Preferences: where the studio's file is set
    win.settings_page.show_section("user", "prefs")
    win.settings_page.studio_file.setText("/share/pipeline/escale_convention.yaml")
    assert win.settings_page._user["preferences"]["studio_convention_file"] == \
        "/share/pipeline/escale_convention.yaml"


def test_new_project_offers_the_studio_names_only_when_there_are_some(win):
    from escale.gui.dialogs import NewProjectDialog

    plain = NewProjectDialog(win, "/tmp")
    assert plain.names is None
    plain.name.setText("Beta")
    plain.abbr.setText("BET")
    plain._create()
    assert plain.result_data["names"] == "protocol"
    studio = NewProjectDialog(win, "/tmp", studio_names=True)
    assert studio.names.value() == "studio"
    studio.name.setText("Beta")
    studio.abbr.setText("BET")
    studio._create()
    assert studio.result_data["names"] == "studio"
    studio.names.set_value("protocol")
    studio._create()
    assert studio.result_data["names"] == "protocol"


# -- the whole convention is on the page, not behind a button --------------------------------

def _said(section) -> str:
    """Everything the page says, as plain text."""
    from qtpy.QtWidgets import QLabel, QPushButton

    parts = [getattr(w, "plain", None) or w.text() for w in section.findChildren(QLabel)]
    parts += [b.text() for b in section.findChildren(QPushButton)]
    return "\n".join(parts).replace("\u200b", "")


def test_settings_shows_the_whole_convention_in_place(win):
    from qtpy.QtWidgets import QApplication

    section = _section(win)
    doc = section.doc
    # every chapter of the document has its place on the page, in order
    assert list(section.anchors) == ["glance"] + [c["id"] for c in doc["chapters"]] + [
        "changing"]
    assert [a for a, _title in section.chapters()] == list(section.anchors)
    said = _said(section)
    # what used to be only on the web page: every rule, the tables, the fixed and
    # reference rules, where things live on disk, what a change does
    for text in ("XXX_category_assetName[_LODGeo]", "entityName_department_task_vMM.mmm.ext",
                 "assetName_matType_matName_MTL", "XXX_context_nameOfHDA.major.minor.hdanc",
                 "Subsurface radius", "usdStaticFurLookdev", "bgeoFX", "slapComp",
                 "Substance Painter", "Intended for rigging and animation",
                 "Names are chosen once", "ON DISK", "stays last", "RenderMan",
                 "THE PROTOCOL", "from its name alone", "At a glance"):
        assert text in said, text
    # one Change button per rule a project may change, where the rule is explained
    assert set(section.buttons) == {"names", "asset", "shot", "scene", "version", "export",
                                    "render"}
    # the page has nothing waiting to be saved: its Save button is not shown
    assert not win.settings_page.save_btn.isVisible()
    win.settings_page.show_section("project", "general")
    assert win.settings_page.save_btn.isVisible()
    assert win.settings_page.chapter_links == {}          # the chapters leave with the page

    # the chapters are listed in the left column: a click goes there, the one being
    # read is lit
    section = _section(win)
    app = QApplication.instance()
    app.processEvents()
    links = win.settings_page.chapter_links
    assert list(links) == list(section.anchors)
    bar = win.settings_page.scroll.verticalScrollBar()
    assert bar.value() == 0 and links["glance"].on and not links["textures"].on
    links["textures"].click()
    app.processEvents()
    assert bar.value() > 1000 and links["textures"].on and not links["glance"].on
    # a line of the summary leads to its chapter too
    section.glance_links["shots"].click()
    app.processEvents()
    assert links["shots"].on
    bar.setValue(bar.maximum())
    app.processEvents()
    assert links["changing"].on


def test_no_text_is_cut_whatever_the_width(win):
    """The page is as tall as its text needs at the width it has, and no
    line of it is ever given less than a line's height. (On a narrower
    window the paragraphs take more lines; the page used to stay as short
    as before and the table rows were squeezed until the text was cut.)"""
    from qtpy.QtWidgets import QApplication, QLabel

    app = QApplication.instance()
    for width in (1400, 1020):
        win.resize(width, 760)
        section = _section(win)
        for _ in range(8):
            app.processEvents()
        needed = section._lay.totalHeightForWidth(section.width())
        assert section.height() >= needed, (width, section.height(), needed)
        labels = section.findChildren(QLabel)
        assert len(labels) > 300
        short = [lab.text()[:40] for lab in labels
                 if lab.text() and lab.height() < lab.minimumHeight()]
        assert short == []
        unguarded = [lab.text()[:40] for lab in labels
                     if lab.text().strip() and lab.minimumHeight() == 0]
        assert unguarded == [], unguarded[:5]
        # and nothing pushes the page wider than its view
        view = win.settings_page.scroll.viewport().width()
        assert section.width() <= view


def test_a_name_copied_from_the_page_is_the_name(win):
    """A long name folds at its ``_ . -`` through invisible break points:
    while folded it cannot be selected, so a copied name is never one with
    hidden characters in it. A name that fits is plain and can be copied."""
    from qtpy.QtCore import Qt
    from qtpy.QtWidgets import QApplication, QLabel

    from escale.gui import convention_section as cs

    win.resize(1020, 760)
    section = _section(win)
    for _ in range(8):
        QApplication.instance().processEvents()
    selectable = Qt.TextInteractionFlag.TextSelectableByMouse
    for lab in section.findChildren(QLabel):
        if "\u200b" in lab.text():
            assert not (lab.textInteractionFlags() & selectable), lab.text()
    names = section.findChildren(cs.Name)
    assert any(n._folded for n in names) and any(not n._folded for n in names)
    for name in names:
        assert bool(name.textInteractionFlags() & selectable) is (not name._folded)
        assert "\u200b" not in name.plain


def test_the_top_bar_opens_the_convention(win):
    from qtpy.QtWidgets import QApplication

    win.set_page("production")
    assert win.naming_btn.toolTip().startswith("Naming convention")
    win.naming_btn.click()
    QApplication.instance().processEvents()
    assert win.page == "settings"
    assert (win.settings_page.cat, win.settings_page.sub) == ("project", "naming")
    assert win.settings_page.convention.anchors


def test_the_version_and_the_render_are_changed_from_their_dialogs(win):
    from escale.gui import convention_section as cs

    section = _section(win)
    project = win.pvm.project
    assert section.buttons["version"].isEnabled() and section.buttons["render"].isEnabled()
    dialog = cs.EditRuleDialog(win, project, "version")
    assert dialog.preview.text().split() == ["v02.001", "publish", "v02.003", "render", "v0003"]
    dialog.pills["major_digits"].set_value("3", emit=True)
    assert not dialog.save.isEnabled() and "more digits than the major" in dialog.problem.text()
    dialog.pills["minor_digits"].set_value("4", emit=True)
    dialog.pills["counter_digits"].set_value("3", emit=True)
    assert dialog.save.isEnabled()
    assert dialog.preview.text().split() == ["v002.0001", "publish", "v002.0003", "render",
                                             "v003"]
    dialog._submit()
    assert section._save(dialog.result_data)
    assert project.convention.digits == (3, 4) and project.convention.counter_digits == 3
    said = _said(win.settings_page.convention)
    assert "vMMM.mmmm" in said and "v001.0001" in said and "v01.001" not in said.replace(
        "THE PROTOCOL's `v01.004`", "").replace("v01.004", "")

    render = cs.EditRuleDialog(win, project, "render")
    assert render.preview.text() == "ADP_sq0010_sh0020_beauty_v003_rgba.1001.exr"
    render.edits["template"].setText("$ENTITY_$VERSION")
    assert not render.save.isEnabled() and "IDENTIFIER is needed" in render.problem.text()
    render.edits["template"].setText("$IDENTIFIER-$ENTITY-$VERSION[-$TYPE]")
    assert render.save.isEnabled() and render.preview.text() == \
        "beauty-sq0010_sh0020-v003-rgba.1001.exr"


# -- files take the convention's name once in the pipeline -------------------------------------

def test_the_tab_is_called_export(win):
    """Like the folder it shows (``export``). It read *Publishes* for one
    version (0.5.4) and went back: one word for the tab and the folder."""
    from qtpy.QtWidgets import QPushButton

    from escale.gui import main_window

    assert [t[2] for t in main_window.CORE_TABS] == ["Production", "Export", "Media"]
    assert main_window._TITLES["export"] == "Export"
    shown = [b.text() for b in win._tabs.findChildren(QPushButton)]
    assert "Export" in shown and "Publishes" not in shown


def test_the_publish_dialog_shows_the_name_a_file_gets(win):
    from escale.core.publish import published_names
    from escale.gui.dialogs import PublishFilesDialog

    project = win.pvm.project
    hero = project.list_assets()[0]
    files = ["my model FINAL.usd"]
    nexts = {"usdModeling": {"minor": project.convention.version((1, 1)),
                             "major": project.convention.version((1, 1))},
             "abcModeling": {"minor": project.convention.version((2, 4)),
                             "major": project.convention.version((3, 1))}}
    dialog = PublishFilesDialog(
        win, hero.full_name, files, ["usdModeling", "abcModeling"], {}, nexts, {},
        names=lambda product, step: published_names(
            hero, product, files, nexts[product][step].minor))
    plain = lambda: dialog.becomes.text().replace("​", "")            # noqa: E731
    assert plain() == "ADP_char_hero_usdModeling_v001.usd"
    dialog.options.set_value("abcModeling", emit=True)
    assert plain() == "ADP_char_hero_abcModeling_v004.usd"
    dialog.step.set_value("major", emit=True)
    assert plain() == "ADP_char_hero_abcModeling_v001.usd"
    assert not dialog._becomes_field.isHidden()
    old_way = PublishFilesDialog(win, hero.full_name, files, ["usdModeling"], {}, nexts, {})
    assert old_way._becomes_field.isHidden()                 # nothing to say without names


def test_a_loose_scene_file_is_renamed_when_the_app_reads_the_task(win):
    import os
    import time

    from qtpy.QtWidgets import QApplication

    from escale.gui import viewmodel

    project = win.pvm.project
    hero = project.list_assets()[0]
    hero.create_department("modeling")
    task = hero.scenefiles_path("modeling", "main")
    task.mkdir(parents=True, exist_ok=True)
    loose = task / "blockout final.hip"
    loose.write_text("made in Houdini, saved by hand")
    os.utime(loose, (time.time() - 60,) * 2)
    assert viewmodel.CURRENT_USER == win.user_settings.get("login", "")

    win.refresh()                                            # the app reads the project again
    vm = next(a for a in win.pvm.assets if a.full_name == hero.full_name)
    win.select_entity(vm)
    assert [v.filename for v in vm.depts["modeling"]["main"]] == [
        "ADP_char_hero_modeling_main_v01.001.hip"]
    assert not loose.exists()
    assert viewmodel.ADOPTED and viewmodel.ADOPTED[-1][3:] == (
        "blockout final.hip", "ADP_char_hero_modeling_main_v01.001.hip")
    win._tell_adopted()                                      # said once, then forgotten
    assert viewmodel.ADOPTED == []
    QApplication.instance().processEvents()
    assert "blockout final.hip" in win._toast._text.text()
    assert win._toast.kind == "info"


def test_rename_existing_files_from_the_page(win, monkeypatch, tmp_path):
    from escale.core import versioning
    from escale.core.publish import list_publishes, publish
    from escale.gui import convention_section as cs

    project = win.pvm.project
    hero = project.list_assets()[0]
    hero.create_department("modeling")
    versioning.save_version(hero, "modeling", "main", ".hip", comment="first")
    geo = tmp_path / "geo.usd"
    geo.write_text("u")
    publish(hero, "usdModeling", [geo])
    section = _section(win)
    assert section.rename.isEnabled()
    opened = []
    monkeypatch.setattr(cs.RenameDialog, "exec", lambda self: opened.append(self) or True)
    section.rename_existing()
    assert opened == []                      # everything already carries the rule's name

    convention.save(project, {"export": {"template": "test_$ENTITY_$PRODUCT"},
                              "scene": {"template": "$ENTITY-$TASK"}})
    from escale.core import rename as core_rename

    dialog = cs.RenameDialog(win, project, core_rename.plan(project))
    assert not dialog.enter_accepts and dialog.go.text() == "Rename 2 files"
    assert ("ADP_char_hero_usdModeling_v001.usd",
            "test_ADP_char_hero_usdModeling_v001.usd") in dialog.rows

    monkeypatch.setattr(cs.RenameDialog, "exec", lambda self: False)        # Cancel
    win.settings_page.convention.rename_existing()
    assert [f.name for i in list_publishes(hero, "usdModeling") for f in i.files] == [
        "ADP_char_hero_usdModeling_v001.usd"]
    monkeypatch.setattr(cs.RenameDialog, "exec", lambda self: True)
    win.settings_page.convention.rename_existing()
    assert [f.name for i in list_publishes(hero, "usdModeling") for f in i.files] == [
        "test_ADP_char_hero_usdModeling_v001.usd"]
    assert [v.filename for v in versioning.list_versions(hero, "modeling", "main")] == [
        "ADP_char_hero-main_v01.001.hip"]
