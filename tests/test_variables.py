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
