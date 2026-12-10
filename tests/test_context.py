"""Tests for the context of a file (core/context.py): the asset or shot,
department and task a scene lives in, and the ESCALE_* variables a DCC is
started with."""

import json

from escale.core import context, prism
from escale.core.entity import Asset, Shot
from escale.core.project import Project
from escale.core.versioning import save_version


def test_a_scene_knows_its_asset_department_and_task(tmp_path):
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    marine = Asset.create(project, "char", "spaceMarine")
    scene = save_version(marine, "modeling", "main", ".hip")
    save_version(marine, "modeling", "main", ".hip")
    ctx = context.context_of(scene)
    assert ctx.project.name == "ADEPT" and ctx.entity.full_name == "ADP_char_spaceMarine"
    assert (ctx.kind, ctx.department, ctx.task, ctx.version) == \
        ("asset", "modeling", "main", "v01.001")
    env = context.environment(scene)
    assert env == {
        "ESCALE_PROJECT": project.root.as_posix(),
        "ESCALE_PROJECT_NAME": "ADEPT",
        "ESCALE_KIND": "asset",
        "ESCALE_ENTITY": "ADP_char_spaceMarine",
        "ESCALE_ENTITY_ID": "03_production/assets/character/ADP_char_spaceMarine",
        "ESCALE_ENTITY_PATH": marine.path.as_posix(),
        "ESCALE_CATEGORY": "char",
        "ESCALE_DEPARTMENT": "modeling",
        "ESCALE_TASK": "main",
        "ESCALE_VERSION": "v01.001",
        # the short names, typed in a path
        "ESC_PROJECT": project.root.as_posix(),
        "ESC_PROJECT_LOCAL": "",                    # no local project yet
        "ESC_ASSET": marine.path.as_posix(),
        "ESC_SHOT": "",                             # an asset's scene: no shot
    }
    assert all("\\" not in v for v in env.values())


def test_a_shot_scene_and_what_is_not_in_an_entity(tmp_path):
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    shot = Shot.create(project, 10, 20)
    scene = save_version(shot, "lighting", "main", ".hip")
    env = context.environment(scene)
    assert (env["ESCALE_KIND"], env["ESCALE_ENTITY"], env["ESCALE_SEQUENCE"]) == \
        ("shot", "sq0010_sh0020", "sq0010")
    assert "ESCALE_CATEGORY" not in env
    # a task folder (no file yet) still gives department and task, no version
    folder_env = context.environment(scene.parent)
    assert folder_env["ESCALE_TASK"] == "main" and "ESCALE_VERSION" not in folder_env
    # the entity's folder: no department
    assert "ESCALE_DEPARTMENT" not in context.environment(shot.path)
    # in the project but in no asset or shot: the project only
    loose = project.root / "04_ressources" / "sky.hdr"
    assert {k for k, v in context.environment(loose).items() if v} == \
        {"ESCALE_PROJECT", "ESCALE_PROJECT_NAME", "ESC_PROJECT"}
    # a shot's scene: its folder under $ESC_SHOT, nothing under $ESC_ASSET
    assert env["ESC_SHOT"] == shot.path.as_posix() and env["ESC_ASSET"] == ""
    # outside any project: nothing
    assert context.environment(tmp_path / "elsewhere.hip") == {}
    assert context.context_of(tmp_path / "elsewhere.hip") is None
    assert set(context.cleared()) >= {"ESCALE_ENTITY", "ESCALE_TASK", "ESCALE_VERSION"}
    assert set(context.cleared().values()) == {""}
    assert set(context.cleared()) >= {"ESC_PROJECT", "ESC_PROJECT_LOCAL", "ESC_ASSET", "ESC_SHOT"}


def test_an_asset_filed_in_sub_folders_is_found(tmp_path):
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    soldier = Asset.create(project, "char", "soldier", subfolder="crowd/elite")
    scene = save_version(soldier, "rigging", "main", ".ma")
    ctx = context.context_of(scene)
    assert ctx.entity.full_name == "ADP_char_soldier" and ctx.entity.subfolder == "crowd/elite"
    assert context.environment(scene)["ESCALE_ENTITY_ID"].endswith(
        "character/crowd/elite/ADP_char_soldier")
    assert context.entity_at(project, project.assets_root / "character" / "crowd") is None


def test_a_prism_scene_has_its_context_too(tmp_path):
    root = tmp_path / "Show"
    (root / "00_Pipeline").mkdir(parents=True)
    (root / "00_Pipeline" / "pipeline.json").write_text(json.dumps({}))
    task = root / "03_Production/Assets/LOOKDEV/Stylized/toonShader/Scenefiles/surf/Shading"
    task.mkdir(parents=True)
    scene = task / "toonShader_Shading_v0007.hip"
    scene.write_text("x")
    shot_task = root / "03_Production/Shots/sq01/sh010/Scenefiles/anm/Animation"
    shot_task.mkdir(parents=True)
    prism.adopt(root)
    env = context.environment(scene)
    assert (env["ESCALE_ENTITY"], env["ESCALE_DEPARTMENT"], env["ESCALE_TASK"],
            env["ESCALE_VERSION"]) == ("toonShader", "surf", "Shading", "v0007")
    assert env["ESCALE_CATEGORY"] == "LOOKDEV/Stylized"
    shot_env = context.environment(shot_task)
    assert (shot_env["ESCALE_ENTITY"], shot_env["ESCALE_SEQUENCE"]) == ("sq01-sh010", "sq01")


def test_every_software_gets_the_same_variables(tmp_path):
    """One place builds what a software started on a scene receives —
    Houdini's plugin and the softwares the system starts read the same."""
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    marine = Asset.create(project, "char", "spaceMarine")
    scene = save_version(marine, "modeling", "main", ".hip")
    project.config["variables"] = {"STUDIO_LUTS": "$ESC_PROJECT/luts"}
    env = context.software_environment(scene, project, {"login": "me"}, base={})
    assert env["ESC_PROJECT"] == project.root.as_posix()
    assert env["ESC_ASSET"] == marine.path.as_posix() and env["ESC_SHOT"] == ""
    assert env["ESC_PROJECT_LOCAL"] == ""
    assert env["ESCALE_ENTITY"] == "ADP_char_spaceMarine"      # what the ESCALE nodes read
    assert env["ESCALE_FPS"] == "24" and env["ESCALE_USER"] == "me"
    assert env["STUDIO_LUTS"] == f"{project.root}/luts"         # $ESC_PROJECT works in a value
    assert "COMPUTERNAME" not in env                            # the system's own, not sent
    # no scene: the project's alone
    bare = context.software_environment(None, project, {}, base={})
    assert bare["ESC_PROJECT"] == project.root.as_posix()
    assert bare["ESC_ASSET"] == "" and bare["ESC_SHOT"] == ""
