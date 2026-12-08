"""The project's colour configuration (core/color.py): what can be chosen,
what a .ocio file says, and the variables a software receives."""

import pytest

from escale.core import color, variables
from escale.core.project import Project

OCIO_FILE = """\
ocio_profile_version: 2.1
name: studio-config-test
roles:
  scene_linear: ACEScg
  color_timing: ACEScct
shared_views:
  - !<View> {name: Raw, colorspace: Raw}
  - !<View> {name: Un-tone-mapped, view_transform: Un-tone-mapped, display_colorspace: <USE_DISPLAY_NAME>}
displays:
  sRGB - Display:
    - !<View> {name: ACES 1.0 - SDR Video, view_transform: ACES 1.0 - SDR Video, display_colorspace: sRGB - Display}
    - !<Views> [Un-tone-mapped, Raw]
  Rec.1886 Rec.709 - Display:
    - !<View> {name: ACES 1.0 - SDR Video, view_transform: ACES 1.0 - SDR Video, display_colorspace: Rec.1886 Rec.709 - Display}
    - !<Views> [Raw]
  P3-D65 - Display:
    - !<View> {name: ACES 1.0 - SDR Cinema, view_transform: ACES 1.0 - SDR Cinema, display_colorspace: P3-D65 - Display}
active_displays: [sRGB - Display, Rec.1886 Rec.709 - Display, P3-D65 - Display]
active_views: [ACES 1.0 - SDR Video, ACES 1.0 - SDR Cinema, Un-tone-mapped, Raw]
colorspaces:
  - !<ColorSpace>
    name: ACEScg
    family: ACES
  - !<ColorSpace>
    name: Raw
    isdata: true
"""


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


@pytest.fixture
def studio(project):
    """A studio config kept in the project's pipeline folder."""
    folder = project.pipeline_dir / "OCIO" / "studio"
    folder.mkdir(parents=True)
    path = folder / "config.ocio"
    path.write_text(OCIO_FILE)
    return path


def test_a_new_project_leaves_each_software_its_own(project):
    assert color.chosen(project) == color.SOFTWARE
    assert color.environment(project) == {} and color.environment(None) == {}
    now = color.resolve(project)
    assert (now["ocio"], now["display"], now["view"], now["problem"]) == ("", "", "", "")
    listed = color.choices(project)
    assert listed[0].id == "software" and listed[0].value == ""
    assert [c.id for c in listed[1:]] == [f"builtin:{i}" for i, *_rest in color.BUILTIN]
    assert all(c.value.startswith("ocio://") for c in listed[1:])
    assert "OCIO" not in variables.environment(project, {})


def test_a_ocio_file_is_read_for_its_displays_and_views(studio):
    config = color.read_config(studio)
    assert config.name == "studio-config-test" and config.working_space == "ACEScg"
    assert list(config.displays) == ["sRGB - Display", "Rec.1886 Rec.709 - Display",
                                     "P3-D65 - Display"]
    assert config.views("sRGB - Display") == ["ACES 1.0 - SDR Video", "Un-tone-mapped", "Raw"]
    assert config.views("P3-D65 - Display") == ["ACES 1.0 - SDR Cinema"]
    assert config.colorspaces == ("ACEScg", "Raw")
    assert color.read_config(studio.parent / "missing.ocio") is None
    broken = studio.parent / "broken.ocio"
    broken.write_text("displays: [unclosed")
    assert color.read_config(broken) is None


def test_the_projects_own_configs_are_offered_and_travel_with_it(project, studio, tmp_path):
    assert color.project_configs(project) == ["00_pipeline/OCIO/studio/config.ocio"]
    ident = "project:00_pipeline/OCIO/studio/config.ocio"
    listed = {c.id: c for c in color.choices(project)}
    assert listed[ident].kind == "project" and listed[ident].value == studio.as_posix()
    # a file inside the project is kept as a path from its root; another one, whole
    assert color.file_id(project, studio) == ident
    outside = tmp_path / "elsewhere.ocio"
    outside.write_text(OCIO_FILE)
    assert color.file_id(project, outside) == "file:" + outside.as_posix()

    now = color.set_choice(project, ident, "Rec.1886 Rec.709 - Display", "Raw")
    assert now["ocio"] == studio.as_posix() and now["problem"] == ""
    again = Project.load(project.root)                     # it is saved with the project
    assert color.chosen(again) == ident
    env = color.environment(again)
    assert env["OCIO"] == studio.as_posix()
    # the chosen display and view come first; the others stay available after them
    assert env["OCIO_ACTIVE_DISPLAYS"] == \
        "Rec.1886 Rec.709 - Display:sRGB - Display:P3-D65 - Display"
    assert env["OCIO_ACTIVE_VIEWS"] == "Raw:ACES 1.0 - SDR Video"
    # every software ESCALE starts receives them, with the project's other variables
    sent = variables.environment(again, {})
    assert sent["OCIO"] == studio.as_posix() and sent["ESCALE_FPS"] == "24"
    assert sent["OCIO_ACTIVE_DISPLAYS"].startswith("Rec.1886 Rec.709 - Display:")
    # a variable created by hand under that name has the last word
    again.config["variables"] = {"OCIO": "/somewhere/else.ocio"}
    assert variables.environment(again, {})["OCIO"] == "/somewhere/else.ocio"

    # only a config: no display, no view imposed
    color.set_choice(project, ident)
    assert color.environment(project) == {"OCIO": studio.as_posix()}
    # a file from outside the project
    color.set_choice(project, color.file_id(project, outside), "sRGB - Display")
    env = color.environment(project)
    assert env["OCIO"] == outside.as_posix() and "OCIO_ACTIVE_VIEWS" not in env
    assert [c.kind for c in color.choices(project)][-1] == "file"   # still listed


def test_a_built_in_config_needs_no_file(project):
    now = color.set_choice(project, "builtin:aces_cg", "sRGB - Display", "ACES 1.0 - SDR Video")
    assert now["ocio"] == "ocio://cg-config-v1.0.0_aces-v1.3_ocio-v2.1" and not now["problem"]
    assert color.config_of(project) is None                 # nothing to read: typed by hand
    # the others are not known: only what was chosen is named
    assert color.environment(project) == {
        "OCIO": "ocio://cg-config-v1.0.0_aces-v1.3_ocio-v2.1",
        "OCIO_ACTIVE_DISPLAYS": "sRGB - Display", "OCIO_ACTIVE_VIEWS": "ACES 1.0 - SDR Video"}


def test_a_config_that_is_gone_is_not_sent(project, studio):
    color.set_choice(project, color.file_id(project, studio))
    studio.unlink()
    now = color.resolve(project)
    assert "is not there" in now["problem"]
    assert color.environment(project) == {}                 # a software must not start on it
    assert "OCIO" not in variables.environment(project, {})
    assert color.choices(project)[-1].id.startswith("project:")    # still shown, to be changed
    project.config["color"] = {"ocio": "builtin:gone"}
    assert "not known any more" in color.resolve(project)["problem"]
    color.set_choice(project, "software")
    assert color.resolve(project)["problem"] == "" and color.environment(project) == {}
