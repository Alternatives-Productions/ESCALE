"""Tests for variables: collection, scopes, template resolution."""

import pytest

from escale.core import variables
from escale.core.project import Project


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


# --- collection ---

def test_builtin_project_variables(project):
    got = {v.key: v for v in variables.builtin_project_variables(project)}
    assert got["PROJECT"].value == "ADEPT"
    assert got["PROJECT_ABBR"].value == "ADP"
    assert got["FPS"].value == "24"
    assert got["RES_W"].value == "3840"
    assert got["RES_H"].value == "2160"
    assert got["COLORSPACE"].value == "ACEScg"
    assert got["START_FRAME"].value == "1001"
    assert got["ESCALE_PROJECT"].value == str(project.root)
    assert got["ESCALE_PROJECT"].editable is False     # this machine's root, not a setting
    assert got["ESC_PROJECT"].value == str(project.root) and not got["ESC_PROJECT"].editable
    assert got["ESC_PROJECT_LOCAL"].value == ""         # no local project yet
    assert got["OCIO"].value == ""                      # a new project sends no colour config
    assert all(v.scope == "project" for v in got.values())


def test_resolution_accepts_legacy_string(project):
    project.config["resolution"] = "1920 × 1080"
    assert variables.project_resolution(project.config) == (1920, 1080)


def test_collect_includes_all_scopes(project):
    got = variables.collect(
        project,
        context={"dept": "model", "task": "main", "version": 12},
        user_settings={"login": "a.rourke", "dcc": {"houdini": "/opt/hfs21"}},
    )
    assert got["DEPT"].value == "model"
    assert got["DEPT"].scope == "context"
    assert got["VERSION"].value == "v0012"
    assert got["USER"].value == "a.rourke"
    assert got["USER"].scope == "user"
    assert got["HOUDINI_PATH"].value == "/opt/hfs21"
    assert got["ENTITY"].scope == "derived"
    assert not got["ENTITY"].editable


def test_collect_custom_project_variables(project):
    project.config["variables"] = {"STUDIO": {"value": "ALT", "desc": "Studio code"}}
    got = variables.collect(project)
    assert got["STUDIO"].value == "ALT"
    assert got["STUDIO"].scope == "project"


def test_custom_variables_reject_bad_keys():
    out = variables.custom_variables({"lower": "x", "GOOD_1": "y"}, "project")
    assert [v.key for v in out] == ["GOOD_1"]


# --- resolution ---

def test_resolve_longest_key_wins():
    vals = {"PROJECT": "ADEPT", "PROJECT_ABBR": "ADP", "CATEGORY": "char"}
    assert variables.resolve("$PROJECT_ABBR_$CATEGORY", vals) == "ADP_char"


def test_resolve_optional_kept_and_dropped():
    tpl = "$PROJECT_ABBR_$NAME[_$VARIANT]"
    vals = {"PROJECT_ABBR": "ADP", "NAME": "battleTank", "VARIANT": "1A"}
    assert variables.resolve(tpl, vals) == "ADP_battleTank_1A"
    vals["VARIANT"] = ""
    assert variables.resolve(tpl, vals) == "ADP_battleTank"
    del vals["VARIANT"]
    assert variables.resolve(tpl, vals) == "ADP_battleTank"


def test_resolve_reports_missing():
    text, missing = variables.resolve_detailed("$A/$UNKNOWN", {"A": "x"})
    assert text == "x/$UNKNOWN"
    assert missing == {"UNKNOWN"}


def test_used_in():
    templates = {
        "scene": {"template": "$ENTITY_$DEPT_$VERSION.$EXT"},
        "assetName": {"template": "$PROJECT_ABBR_$NAME"},
    }
    known = ["ENTITY", "DEPT", "VERSION", "EXT", "PROJECT", "PROJECT_ABBR", "NAME"]
    assert variables.used_in("DEPT", templates, known) == ["scene"]
    assert variables.used_in("PROJECT", templates, known) == []  # not PROJECT_ABBR


# --- for the software ESCALE starts ---

def test_a_software_gets_the_pipeline_variables_and_the_ones_you_create(project):
    import os

    project.config["variables"] = {
        "STUDIO_LUTS": {"value": "$PROJECT_ROOT/luts", "desc": "the grade"},
        "EMPTY": "",
    }
    settings = {"login": "a.rourke", "variables": {"MY_TOOLS": "/tools"}}
    env = variables.environment(project, settings, base={})
    assert env["ESCALE_FPS"] == "24" and env["ESCALE_PROJECT_ABBR"] == "ADP"
    assert env["ESCALE_RES_W"] == "3840" and env["ESCALE_USER"] == "a.rourke"
    assert env["STUDIO_LUTS"] == f"{project.root}/luts"      # its own name, $TOKENS replaced
    assert env["MY_TOOLS"] == "/tools"
    assert "EMPTY" not in env and "FPS" not in env           # never a bare $FPS or $USER
    assert not any(key in env for key in ("HOUDINI_PATH", "PROJECT", "USER"))
    assert env["ESC_PROJECT"] == project.root.as_posix() and env["ESC_PROJECT_LOCAL"] == ""
    assert "COMPUTERNAME" not in env                         # the system has its own


def test_a_created_variable_never_takes_over_what_the_system_needs(project):
    project.config["variables"] = {"PATH": "/evil", "HOME": "/x", "HFS": "/y",
                                   "ESCALE_ENTITY": "fake", "OCIO": "/cfg/config.ocio"}
    env = variables.environment(project, {}, base={"PATH": "/usr/bin"})
    assert "PATH" not in env and "HOME" not in env and "HFS" not in env
    assert "ESCALE_ENTITY" not in env                        # the context is ESCALE's to set
    assert env["OCIO"] == "/cfg/config.ocio"                 # a studio may set that one
    assert variables.env_state("PATH") == "reserved"
    assert variables.env_state("HOUDINI_OTLSCAN_PATH") == "added"
    assert variables.env_state("STUDIO_LUTS") == "sent"


def test_a_search_path_is_added_to_never_replaced(project):
    import os

    sep = os.pathsep
    project.config["variables"] = {"HOUDINI_OTLSCAN_PATH": "/proj/hda"}
    settings = {"variables": {"HOUDINI_OTLSCAN_PATH": "/my/hda", "PYTHONPATH": "/my/py"}}
    base = {"HOUDINI_OTLSCAN_PATH": f"/studio/hda{sep}&", "PYTHONPATH": "/site"}
    env = variables.environment(project, settings, base=base)
    assert env["HOUDINI_OTLSCAN_PATH"].split(sep) == ["/proj/hda", "/my/hda", "/studio/hda", "&"]
    assert env["PYTHONPATH"].split(sep) == ["/my/py", "/site"]
    # nothing set before: Houdini's own default places stay searched ("&")
    assert variables.add_to_path_list("HOUDINI_OTLSCAN_PATH", ["/a", "/a", "/b"]) \
        == sep.join(["/a", "/b", "&"])
    assert variables.add_to_path_list("PYTHONPATH", "/a", f"/x{sep}/a") == sep.join(["/a", "/x"])


def test_each_variable_says_its_name_in_a_software(project):
    project.config["variables"] = {"STUDIO_LUTS": "/luts", "PATH": "/evil",
                                   "HOUDINI_OTLSCAN_PATH": "/hda"}
    table = variables.collect(project, {"dept": "modeling"}, {"login": "me",
                                                               "dcc": {"houdini": "/opt/hfs"}})
    name = {key: variables.env_name(var) for key, var in table.items()}
    assert name["FPS"] == ("ESCALE_FPS", "builtin")
    assert name["PROJECT"] == ("ESCALE_PROJECT_NAME", "builtin")
    assert name["PROJECT_ROOT"] == ("ESCALE_PROJECT", "builtin")
    assert name["DEPT"] == ("ESCALE_DEPARTMENT", "builtin")
    assert name["STUDIO_LUTS"] == ("STUDIO_LUTS", "sent")
    assert name["HOUDINI_OTLSCAN_PATH"] == ("HOUDINI_OTLSCAN_PATH", "added")
    assert name["PATH"] == ("", "reserved")
    assert name["HOUDINI_PATH"] == ("", "no")                # where Houdini is installed: ESCALE's own
    assert name["ESC_PROJECT"] == ("ESC_PROJECT", "builtin")  # the short names: as they are typed
    assert name["ESC_PROJECT_LOCAL"] == ("ESC_PROJECT_LOCAL", "builtin")
    assert name["OCIO"] == ("OCIO", "builtin")
    assert name["COMPUTERNAME"] == ("", "no") and table["COMPUTERNAME"].value
    assert variables.env_state("ESC_SHOT") == "reserved"     # not a name to create by hand
    assert table["STUDIO_LUTS"].custom and not table["FPS"].custom
