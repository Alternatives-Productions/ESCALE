"""Tests for naming templates: defaults, overrides, live examples."""

import pytest

from escale.core import templates
from escale.core.project import Project


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


def test_defaults_present(project):
    tpls = templates.get_templates(project)
    assert set(tpls) == set(templates.DEFAULT_TEMPLATES)
    assert tpls["scene"]["template"] == "$ENTITY_$DEPT_$TASK_$VERSION.$EXT"
    assert tpls["scene"]["label"] == "Scene file"


def test_override_and_reset(project):
    templates.set_template(project, "scene", "$ENTITY__$VERSION.$EXT")
    assert templates.get_templates(project)["scene"]["template"] == "$ENTITY__$VERSION.$EXT"
    assert project.config["naming_templates"]["scene"] == "$ENTITY__$VERSION.$EXT"
    # setting back to the default removes the override entirely
    templates.set_template(project, "scene", templates.DEFAULT_TEMPLATES["scene"]["template"])
    assert "naming_templates" not in project.config


def test_override_unknown_key_raises(project):
    with pytest.raises(KeyError):
        templates.set_template(project, "nope", "$ENTITY")


def test_examples_resolve_fully(project):
    for key in templates.DEFAULT_TEMPLATES:
        ex = templates.example_for(project, key)
        assert "$" not in ex, f"{key} example left tokens: {ex}"


def test_example_scene(project):
    assert templates.example_for(project, "scene") == \
        "ADP_char_battleTank_modeling_main_v02.001.hip"


def test_example_asset_name_with_variant(project):
    assert templates.example_for(project, "assetName") == "ADP_char_battleTank_1A"


def test_example_follows_live_edit(project):
    ex = templates.example_for(project, "scene", template="$ENTITY.$EXT")
    assert ex == "ADP_char_battleTank.hip"
