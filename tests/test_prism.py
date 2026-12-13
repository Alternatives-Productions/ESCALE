"""Tests for Prism compatibility (core/prism.py): adopting a Prism project
and working in it with Prism's own names. The trees are Prism-shaped folders
made here — no Prism install is involved."""

import json

import pytest

from escale.core import prism
from escale.core.config import CONFIG_FILENAME, Config
from escale.core.entity import Asset, Shot, is_asset, is_shot
from escale.core.exceptions import EntityExistsError, NamingError, ProjectNotFoundError
from escale.core.project import Project
from escale.core.publish import (create_product, find_publish, list_publishes, next_version,
                                 publish, set_published)
from escale.core.versioning import (get_next_version, list_files, list_versions,
                                    save_version)

PRISM2 = [
    "00_Pipeline/pipeline.json",
    "03_Production/Assets/Characters/hero/Scenefiles/mod/Modeling/hero_Modeling_v0001.hip",
    "03_Production/Assets/Characters/hero/Scenefiles/mod/Modeling/hero_Modeling_v0002.hip",
    "03_Production/Assets/Characters/hero/Scenefiles/mod/Modeling/hero_Modeling_v0002versioninfo.json",
    "03_Production/Assets/Characters/hero/Scenefiles/mod/Modeling/hero_Modeling_v0002preview.jpg",
    "03_Production/Assets/Characters/hero/Scenefiles/surf/",
    "03_Production/Assets/Characters/hero/Export/modelCache/v0001/hero_modelCache_v0001.abc",
    "03_Production/Assets/Characters/hero/Export/modelCache/v0002/hero_modelCache_v0002.abc",
    "03_Production/Assets/Characters/hero/Export/modelCache/v0002/versioninfo.json",
    "03_Production/Assets/Characters/hero/Export/modelCache/master/hero_modelCache_master.abc",
    "03_Production/Assets/Props/Weapons/sword/Scenefiles/mod/Modeling/sword_Modeling_v0001.blend",
    "03_Production/Assets/Props/EmptyCategory/",
    "03_Production/Shots/sq01/sh010/Scenefiles/anm/Animation/sq01-sh010_Animation_v0003.ma",
    "03_Production/Shots/sq01/sh010/Export/animCache/v0001/sq01-sh010_animCache_v0001.abc",
    "03_Production/Shots/sq01/sh020/Scenefiles/",
]


def _tree(root, files, info=None):
    for name in files:
        target = root / name
        if name.endswith("/"):
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if name.endswith("pipeline.json"):
            target.write_text(json.dumps({"globals": {"project_name": "My Show"}}))
        elif name.endswith("versioninfo.json"):
            target.write_text(json.dumps(info or {"comment": "from prism", "username": "tsp",
                                                  "date": "02.12.26 10:00:00"}))
        else:
            target.write_text("x")
    return root


@pytest.fixture
def show(tmp_path):
    root = _tree(tmp_path / "MyShow", PRISM2)
    return prism.adopt(root)


def test_a_prism_project_is_recognised_but_not_opened_as_is(tmp_path):
    root = _tree(tmp_path / "MyShow", PRISM2)
    assert prism.is_prism_project(root) and not prism.is_prism_project(tmp_path)
    with pytest.raises(ProjectNotFoundError):
        Project.load(root)
    found = prism.describe(root)                       # a preview: nothing written
    assert found["name"] == "My Show" and found["abbreviation"] == "MYS"
    assert found["folders"]["production"] == "03_Production"
    assert found["folders"]["scenefiles"] == "Scenefiles"
    assert (found["assets"], found["shots"]) == (2, 2)
    assert found["departments"] == {"asset": ["mod", "surf"], "shot": ["anm"]}
    assert Config.find(root) is None


def test_adopt_adds_one_file_and_nothing_else(tmp_path):
    root = _tree(tmp_path / "MyShow", PRISM2)
    before = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
    project = prism.adopt(root)
    after = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
    assert sorted(set(after) - set(before)) == [f"00_Pipeline/{CONFIG_FILENAME}"]
    assert project.is_prism and project.name == "My Show"
    assert Project.load(root).is_prism                  # opens like any project now
    assert not prism.is_prism_project(root)
    with pytest.raises(prism.PrismError, match="already"):
        prism.adopt(root)
    with pytest.raises(prism.PrismError, match="Not a Prism project"):
        prism.adopt(tmp_path)


def test_other_folder_names_are_found(tmp_path):
    """An older layout: 03_Workflow, flat shots, a Rendering folder."""
    root = _tree(tmp_path / "Old", [
        "00_Pipeline/pipeline.yml",
        "03_Workflow/Assets/tree/Scenefiles/mod/",
        "03_Workflow/Assets/tree/Rendering/",
        "03_Workflow/Shots/sq01-sh010/Scenefiles/anm/Animation/shot_sq01-sh010_anm_Animation_v0002_nocomment_tsp.ma",
        "03_Workflow/Shots/sh999/Scenefiles/",
    ])
    project = prism.adopt(root)
    assert project.folder("production") == "03_Workflow"
    assert project.folder("renders") == "Rendering"
    shots = project.list_shots()
    assert [(s.sequence, s.name, s.full_name) for s in shots] == [
        ("", "sh999", "sh999"), ("sq01", "sh010", "sq01-sh010")]
    assert shots[1].path == root / "03_Workflow/Shots/sq01-sh010"
    assert Shot.from_path(project, shots[1].path).full_name == "sq01-sh010"
    # the next save keeps the project's own pattern, comment and user tail included
    path = save_version(shots[1], "anm", "Animation", ".ma")
    assert path.name == "shot_sq01-sh010_anm_Animation_v0003_nocomment_tsp.ma"


def test_assets_and_shots_keep_their_prism_names(show):
    assets = show.list_assets()
    assert [(a.category, a.name) for a in assets] == [
        ("Characters", "hero"), ("Props/Weapons", "sword")]
    hero = assets[0]
    assert hero.full_name == "hero" and is_asset(hero) and not is_shot(hero)
    assert hero.path == show.assets_root / "Characters" / "hero"
    assert Asset.from_path(show, assets[1].path).category == "Props/Weapons"
    assert [a.name for a in show.list_assets("Characters")] == ["hero"]
    assert show.list_sequences() == ["sq01"]
    shots = show.list_shots()
    assert [s.full_name for s in shots] == ["sq01-sh010", "sq01-sh020"] and is_shot(shots[0])
    assert shots[0].path == show.shots_root / "sq01" / "sh010"
    assert hero.list_departments() == ["mod", "surf"] and hero.list_tasks("mod") == ["Modeling"]


def test_scene_files_read_as_versions(show):
    hero = show.list_assets()[0]
    versions = list_versions(hero, "mod", "Modeling")
    assert [v.version.text for v in versions] == ["v0001", "v0002"]
    assert versions[1].comment == "from prism" and versions[1].user == "tsp"
    assert versions[1].date.year == 2026
    files = list_files(hero, "mod", "Modeling", known_only=False)
    assert [f.filename for f in files] == ["hero_Modeling_v0001.hip", "hero_Modeling_v0002.hip"]
    assert all(f.conforms for f in files)              # Prism's side files left out


def test_saving_follows_the_neighbours(show, tmp_path):
    hero = show.list_assets()[0]
    assert get_next_version(hero, "mod", "Modeling").text == "v0003"
    assert get_next_version(hero, "mod", "Modeling", "major").text == "v0003"   # one number
    source = tmp_path / "work.hipnc"
    source.write_text("scene")
    path = save_version(hero, "mod", "Modeling", ".hipnc", source_path=source,
                        comment="from escale", user="a.rourke")
    assert path.name == "hero_Modeling_v0003.hipnc" and path.read_text() == "scene"
    last = list_versions(hero, "mod", "Modeling")[-1]
    assert (last.version.text, last.comment, last.user) == ("v0003", "from escale", "a.rourke")
    # an empty task copies the pattern of another task of the same asset
    hero.create_task("surf", "Look_Dev")
    assert save_version(hero, "surf", "Look_Dev", ".hip").name == "hero_Look_Dev_v0001.hip"
    # nothing to copy at all: Prism's default
    shot = show.list_shots()[1]
    shot.create_department("lgt")
    shot.create_task("lgt", "Lighting")
    assert save_version(shot, "lgt", "Lighting", "hip").name == "sq01-sh020_Lighting_v0001.hip"


def test_publishes_are_prism_version_folders(show, tmp_path):
    hero = show.list_assets()[0]
    found = list_publishes(hero, "modelCache")
    assert [p.version.text for p in found] == ["v0001", "v0002"]       # master is not a version
    assert found[1].comment == "from prism" and [f.name for f in found[1].files] == [
        "hero_modelCache_v0002.abc"]
    assert next_version(hero, "modelCache").text == "v0003"
    source = tmp_path / "hero_Modeling_v0003.abc"
    source.write_text("geo")
    info = publish(hero, "modelCache", [source], comment="third", user="a.rourke")
    assert info.version.text == "v0003" and info.path.name == "v0003"
    assert [f.name for f in info.files] == ["hero_modelCache_v0003.abc"]
    again = find_publish(hero, "modelCache", "v0003")
    assert (again.comment, again.user, again.published) == ("third", "a.rourke", False)
    set_published(hero, "modelCache", "v0002")
    assert [p.published for p in list_publishes(hero, "modelCache")] == [False, True, False]
    assert not (hero.export_path() / "modelCache" / "v03").exists()    # no PROTOCOL folder
    create_product(hero, "Rig_Export")                                  # free product names
    assert publish(hero, "Rig_Export", [source]).files[0].name == "hero_Rig_Export_v0001.abc"


def test_creating_with_free_names(show):
    sword = Asset.create(show, "Props/Weapons", "axe")
    assert sword.path == show.assets_root / "Props" / "Weapons" / "axe"
    assert (sword.path / "Scenefiles").is_dir() and (sword.path / "Export").is_dir()
    assert "axe" in [a.name for a in show.list_assets()]
    shot = Shot.create(show, "sq02", "sh010")
    assert shot.path == show.shots_root / "sq02" / "sh010" and show.list_sequences() == ["sq01", "sq02"]
    with pytest.raises(EntityExistsError):
        Asset.create(show, "Props/Weapons", "axe")
    with pytest.raises(NamingError):
        Asset.create(show, "Props", "../escape")


def test_protocol_projects_are_untouched(tmp_path):
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    assert not project.is_prism
    hero = Asset.create(project, "char", "hero")
    assert hero.full_name == "ADP_char_hero" and type(hero) is Asset
    assert save_version(hero, "modeling", "main", ".hip").name == \
        "ADP_char_hero_modeling_main_v01.001.hip"
    assert next_version(hero, "usdModeling").text == "v01.001"


def test_prism_version_behaves_like_a_version():
    v = prism.PrismVersion(3)
    assert v.text == "v0003" and v == 3 and v.bump().text == "v0004" and v.bump("major") == 4
    assert prism.version_in("hero_Modeling_v0012_note_tsp.hip") == 12
    assert prism.version_in("hero_final.hip") is None
    assert prism.with_version("a_v0001_x.hip", 7) == "a_v0007_x.hip"


def test_real_world_layouts_are_recognised(tmp_path):
    """Layouts the first version missed (found by reading Prism's source)."""
    # the oldest Prism: pipeline.ini
    ini = tmp_path / "Old"
    (ini / "00_Pipeline").mkdir(parents=True)
    (ini / "00_Pipeline" / "pipeline.ini").write_text("[globals]\nproject_name = Old Show\n")
    (ini / "03_Workflow" / "Assets" / "tree" / "Scenefiles").mkdir(parents=True)
    assert prism.is_prism_project(ini) and prism.describe(ini)["name"] == "Old Show"
    assert prism.adopt(ini).name == "Old Show"

    # Prism's config at the project root: ESCALE's goes in a pipeline folder
    flat = tmp_path / "Flat"
    (flat / "03_Production" / "Assets" / "a" / "Export").mkdir(parents=True)
    (flat / "pipeline.json").write_text(json.dumps({"globals": {"project_name": 240727}}))
    project = prism.adopt(flat)
    assert project.name == "Flat"                          # a number is not a name
    assert Config.find(flat) == flat / "00_Pipeline" / CONFIG_FILENAME
    assert [a.name for a in project.list_assets()] == ["a"]

    # a pipeline folder one level down
    deep = tmp_path / "Deep"
    (deep / "_pipe" / "00_Pipeline").mkdir(parents=True)
    (deep / "_pipe" / "00_Pipeline" / "pipeline.json").write_text("{}")
    (deep / "03_Production" / "Shots" / "sq01" / "sh010" / "Scenefiles").mkdir(parents=True)
    project = prism.adopt(deep)
    assert Config.find(deep) == deep / "_pipe" / CONFIG_FILENAME
    assert [s.full_name for s in project.list_shots()] == ["sq01-sh010"]

    # a config with a byte-order mark, as Windows editors write it
    bom = _tree(tmp_path / "240727_VisionGT", PRISM2)
    (bom / "00_Pipeline" / "pipeline.json").write_bytes(
        b"\xef\xbb\xbf" + json.dumps({"globals": {"project_name": "VisionGT"}}).encode())
    found = prism.describe(bom)
    assert (found["name"], found["abbreviation"]) == ("VisionGT", "VIS")


def test_picking_the_pipeline_folder_finds_the_project(tmp_path):
    root = _tree(tmp_path / "MyShow", PRISM2)
    assert prism.locate(root) == root
    assert prism.locate(root / "00_Pipeline") == root      # picked one folder too deep
    assert prism.locate(tmp_path) is None                  # the folder of projects
    assert prism.locate(root / "03_Production") is None
    prism.adopt(root)
    assert prism.locate(root) == root and not prism.is_prism_project(root)


def test_an_unreadable_folder_does_not_stop_the_search(tmp_path, monkeypatch):
    import pathlib

    root = _tree(tmp_path / "MyShow", PRISM2)
    (root / "$RECYCLE.BIN").mkdir()
    (root / "000_locked").mkdir()
    real = pathlib.Path.is_file

    def is_file(self):
        if "000_locked" in self.parts:
            raise PermissionError(13, "Access is denied", str(self))
        return real(self)

    monkeypatch.setattr(pathlib.Path, "is_file", is_file)
    assert Config.find(root) is None
    assert prism.is_prism_project(root)
    assert prism.adopt(root).is_prism


# -- pictures and media Prism already has ------------------------------------

MEDIA = PRISM2 + [
    "00_Pipeline/project.jpg",
    "00_Pipeline/Assetinfo/hero_preview.jpg",
    "00_Pipeline/Assetinfo/sword_preview.jpg",          # a nested asset: its bare name
    "00_Pipeline/Shotinfo/sq01-sh010_preview.jpg",
    "00_Pipeline/Shotinfo/seq_sq01_preview.jpg",
    "03_Production/Assets/Characters/hero/Scenefiles/mod/Modeling/hero_Modeling_v0001preview.jpg",
    # 3D renders: identifier / version / aov / frames (+ Prism's versioninfo in the version folder)
    "03_Production/Shots/sq01/sh010/Renders/3dRender/beauty/v0001/beauty/sq01-sh010_beauty_v0001_beauty.1001.exr",
    "03_Production/Shots/sq01/sh010/Renders/3dRender/beauty/v0002/beauty/sq01-sh010_beauty_v0002_beauty.1001.exr",
    "03_Production/Shots/sq01/sh010/Renders/3dRender/beauty/v0002/beauty/sq01-sh010_beauty_v0002_beauty.1002.exr",
    "03_Production/Shots/sq01/sh010/Renders/3dRender/beauty/v0002/depth/sq01-sh010_beauty_v0002_depth.1001.exr",
    "03_Production/Shots/sq01/sh010/Renders/3dRender/beauty/v0002/versioninfo.json",
    "03_Production/Shots/sq01/sh010/Renders/3dRender/beauty/master/beauty/sq01-sh010_beauty_master_beauty.1001.exr",
    # 2D renders: no aov folder; the same name as a 3D identifier
    "03_Production/Shots/sq01/sh010/Renders/2dRender/beauty/v0001/sq01-sh010_beauty_v0001.1001.exr",
    "03_Production/Shots/sq01/sh010/Renders/2dRender/comp/v0003/sq01-sh010_comp_v0003.mov",
    # playblasts: identifier / version
    "03_Production/Shots/sq01/sh010/Playblasts/anim/v0001/sq01-sh010_anim_v0001.mp4",
    "03_Production/Shots/sq01/sh010/Playblasts/anim/v0002/sq01-sh010_anim_v0002.mp4",
    "03_Production/Shots/sq01/sh010/Playblasts/stray_review.mp4",
]


@pytest.fixture
def media_show(tmp_path):
    root = _tree(tmp_path / "MyShow", MEDIA,
                 info={"comment": "second light", "user": "tsp", "date": 1796200000})
    return prism.adopt(root)


def test_prism_previews_become_the_thumbnails(media_show):
    project = media_show
    pipe = project.root / "00_Pipeline"
    hero, sword = project.list_assets()
    assert hero.thumbnail() == pipe / "Assetinfo" / "hero_preview.jpg"
    assert sword.thumbnail() == pipe / "Assetinfo" / "sword_preview.jpg"
    shot = project.list_shots()[0]
    assert shot.thumbnail() == pipe / "Shotinfo" / "sq01-sh010_preview.jpg"
    assert project.list_shots()[1].thumbnail() is None           # none saved: no picture
    assert prism.sequence_preview(project, "sq01") == pipe / "Shotinfo" / "seq_sq01_preview.jpg"
    assert prism.project_image(project) == pipe / "project.jpg"
    scenes = hero.scenefiles_path("mod", "Modeling")
    assert prism.scene_preview(scenes / "hero_Modeling_v0001.hip") == \
        scenes / "hero_Modeling_v0001preview.jpg"
    assert prism.scene_preview(scenes / "hero_Modeling_v0009.hip") is None


def test_prism_media_is_read_where_prism_files_it(media_show):
    from escale.core import media

    shot = media_show.list_shots()[0]
    families = media.identifier_families(shot)
    assert families == {"beauty": "3D", "beauty (2D)": "2D", "comp": "2D", "anim": "Playblast"}
    assert media.list_identifiers(shot) == ["anim", "beauty", "beauty (2D)", "comp"]
    versions = {(v.identifier, v.text): v for v in media.list_media_versions(shot)}
    assert sorted(versions) == [("anim", "v0001"), ("anim", "v0002"), ("beauty", "v0001"),
                                ("beauty", "v0002"), ("beauty (2D)", "v0001"), ("comp", "v0003")]
    second = versions[("beauty", "v0002")]                       # master is not a version
    assert (second.comment, second.user, second.date.year) == ("second light", "tsp", 2026)
    assert sorted((i.aov, i.frames, i.file_count) for i in second.items) == [
        (["beauty"], (1001, 1002), 2), (["depth"], (1001, 1001), 1)]
    assert versions[("comp", "v0003")].items[0].codec == "mov"
    assert media.next_media_version(shot, "beauty") == 3
    loose = media.loose_media(shot)                              # what is in no version folder
    names = sorted(i.name for i in loose)
    assert "stray_review" in names and "sq01-sh010_anim_v0001" not in names
    # a new identifier made from ESCALE goes with Prism's external media
    assert media._identifier_dir(shot, "plateRef") == \
        shot.renders_path() / "external" / "plateRef"


def test_thumbnail_tools_are_found_in_a_prism_install(tmp_path, monkeypatch):
    from escale.core import thumbs

    install = tmp_path / "Prism Pipeline"
    exe = install / "Tools" / "FFmpeg" / "bin" / thumbs._exe("ffmpeg")
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    deep = install / "x" / "y" / thumbs._exe("oiiotool")
    deep.parent.mkdir(parents=True)
    deep.write_text("")
    monkeypatch.setattr(thumbs.shutil, "which", lambda name: None)
    monkeypatch.setattr(thumbs, "_tool_roots", lambda: [tmp_path / "missing", install])
    monkeypatch.setattr(thumbs, "_TOOLS", {})
    monkeypatch.delenv("ESCALE_FFMPEG", raising=False)
    assert thumbs.tool_path("ffmpeg") == str(exe)                # the usual place
    assert thumbs.tool_path("oiiotool") == str(deep)             # found by the short walk
    assert thumbs.available_tool() == "ffmpeg"
    monkeypatch.setenv("ESCALE_FFMPEG", str(deep))               # an explicit choice wins
    assert thumbs.tool_path("ffmpeg") == str(deep)
