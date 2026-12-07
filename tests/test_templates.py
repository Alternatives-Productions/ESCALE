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
    custom = "renders/$DEPT/$VERSION/$ENTITY.$FRAME.exr"
    templates.set_template(project, "render", custom)
    assert templates.get_templates(project)["render"]["template"] == custom
    assert project.config["naming_templates"]["render"] == custom
    # setting back to the default removes the override entirely
    templates.set_template(project, "render", templates.default_templates(project)["render"]["template"])
    assert "naming_templates" not in project.config


def test_the_four_names_follow_the_naming_convention(project):
    """Scene file, asset name, shot name and export name are decided by the
    project's naming convention (core/convention.py), not by this table."""
    from escale.core import convention

    project.config["naming_templates"] = {"scene": "$ENTITY__$VERSION.$EXT"}   # ignored
    assert templates.get_templates(project)["scene"]["template"] == \
        "$ENTITY_$DEPT_$TASK_$VERSION.$EXT"
    convention.save(project, {"scene": {"template": "$ENTITY-$TASK"},
                              "export": {"template": "$PRODUCT-$ENTITY"}})
    tpls = templates.get_templates(project)
    assert tpls["scene"]["template"] == "$ENTITY-$TASK_$VERSION.$EXT"
    assert tpls["export"]["template"].endswith("/$PRODUCT-$ENTITY.$EXT")
    assert templates.example_for(project, "scene") == "ADP_char_battleTank-main_v02.001.hip"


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
