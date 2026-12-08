"""Settings › Project › Colour (gui/color_section.py): choosing the
project's OpenColorIO configuration, its display and its view. Skipped
without Qt."""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from qtpy.QtWidgets import QApplication, QLabel  # noqa: E402

from escale.core import color, variables  # noqa: E402
from escale.core import user_settings as core_user  # noqa: E402
from escale.core.project import Project  # noqa: E402
from escale.gui import theme  # noqa: E402

# a small OpenColorIO configuration: three displays, shared views, ACEScg
OCIO_FILE = """\
ocio_profile_version: 2.1
name: studio-config-test
roles:
  scene_linear: ACEScg
shared_views:
  - !<View> {name: Raw, colorspace: Raw}
  - !<View> {name: Un-tone-mapped, view_transform: Un-tone-mapped}
displays:
  sRGB - Display:
    - !<View> {name: ACES 1.0 - SDR Video, view_transform: ACES 1.0 - SDR Video}
    - !<Views> [Un-tone-mapped, Raw]
  Rec.1886 Rec.709 - Display:
    - !<View> {name: ACES 1.0 - SDR Video, view_transform: ACES 1.0 - SDR Video}
    - !<Views> [Raw]
  P3-D65 - Display:
    - !<View> {name: ACES 1.0 - SDR Cinema, view_transform: ACES 1.0 - SDR Cinema}
active_displays: [sRGB - Display, Rec.1886 Rec.709 - Display, P3-D65 - Display]
colorspaces:
  - !<ColorSpace>
    name: ACEScg
"""


@pytest.fixture
def win(tmp_path, monkeypatch):
    from escale.gui.main_window import MainWindow

    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "user.yaml"))
    monkeypatch.delenv("ESCALE_PLUGIN_PATH", raising=False)
    app = QApplication.instance() or QApplication([])
    theme.apply(app)
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    folder = project.pipeline_dir / "OCIO"
    folder.mkdir(parents=True)
    (folder / "studio.ocio").write_text(OCIO_FILE)
    window = MainWindow(project, core_user.load())
    window.resize(1400, 900)
    window.show()
    app.processEvents()
    yield window
    window.close()


def _section(win):
    win.set_page("settings")
    win.settings_page.show_section("project", "color")
    QApplication.instance().processEvents()
    return win.settings_page.color


def _said(section) -> str:
    return "\n".join(w.text() for w in section.findChildren(QLabel)).replace("​", "")


def test_the_section_lists_what_can_be_chosen(win):
    section = _section(win)
    project = win.pvm.project
    assert list(section.rows) == [c.id for c in color.choices(project)]
    assert section.rows["software"].selected                       # a new project
    assert "project:00_pipeline/OCIO/studio.ocio" in section.rows
    said = _said(section)
    assert "Nothing is sent: each software keeps its own default." in said
    assert "ACES - CG config" in said and "studio.ocio" in said
    assert not hasattr(section, "display")                         # nothing chosen: nothing to set
    assert win.settings_page.save_btn.isHidden()                   # a choice is saved at once


def test_choosing_a_config_saves_it_and_offers_its_displays(win):
    section = _section(win)
    project = win.pvm.project
    ident = "project:00_pipeline/OCIO/studio.ocio"
    section.rows[ident].clicked.emit()
    section = win.settings_page.color
    assert color.chosen(Project.load(project.root)) == ident        # saved in the project
    assert section.rows[ident].selected and not section.rows["software"].selected
    said = _said(section)
    assert "Working space of this configuration: ACEScg." in said
    assert "should agree" not in said                               # the project's is ACEScg too
    # its displays and views are offered as they are written in the file
    assert [o[0] for o in section.display._options] == [
        "", "sRGB - Display", "Rec.1886 Rec.709 - Display", "P3-D65 - Display"]
    section.set_display("P3-D65 - Display")
    section = win.settings_page.color
    assert [o[0] for o in section.view._options] == ["", "ACES 1.0 - SDR Cinema"]
    section.set_view("ACES 1.0 - SDR Cinema")
    sent = variables.environment(Project.load(project.root), {})
    assert sent["OCIO"].endswith("00_pipeline/OCIO/studio.ocio")
    assert sent["OCIO_ACTIVE_DISPLAYS"].startswith("P3-D65 - Display:")
    assert sent["OCIO_ACTIVE_VIEWS"] == "ACES 1.0 - SDR Cinema"
    # another configuration: its display and view start again from its own
    win.settings_page.color.choose("builtin:aces_cg")
    now = color.resolve(project)
    assert (now["ocio"], now["display"], now["view"]) == (
        "ocio://cg-config-v1.0.0_aces-v1.3_ocio-v2.1", "", "")
    section = win.settings_page.color
    assert "built into the softwares" in _said(section)             # typed by hand
    section.display.setText("sRGB - Display")
    section.display.editingFinished.emit()
    assert color.resolve(project)["display"] == "sRGB - Display"
    # a project whose colour space is not the configuration's is told
    win.settings_page.color.choose(ident)
    project.config["colorspace"] = "sRGB"
    win.settings_page.color.rebuild()
    assert "should agree" in _said(win.settings_page.color)


def test_a_file_of_your_choice_and_one_that_is_not_a_config(win, tmp_path, monkeypatch):
    section = _section(win)
    project = win.pvm.project
    said = []
    monkeypatch.setattr(win, "toast_error", said.append)
    wrong = tmp_path / "notes.ocio"
    wrong.write_text("displays: [unclosed")
    section.use_file(wrong)
    assert said and "not a configuration" in said[0] and color.chosen(project) == "software"
    mine = tmp_path / "mine.ocio"
    mine.write_text(OCIO_FILE)
    section.use_file(mine)
    assert color.chosen(project) == "file:" + mine.as_posix()
    section = win.settings_page.color
    assert section.rows["file:" + mine.as_posix()].selected
    # gone: said in red, and nothing is sent to a software
    mine.unlink()
    section.rebuild()
    assert "is not there" in _said(section) and color.environment(project) == {}
    section.choose("software")
    assert color.chosen(project) == "software"
