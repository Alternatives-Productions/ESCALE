"""Files and the naming convention, once they are in the pipeline: a loose
scene file is renamed as soon as its task is read
(``versioning.adopt_files``), and what already exists is renamed to the
rules of today only by an action a person launches (``core/rename.py``)."""

import os
import time

import pytest

from escale.core import convention, rename, versioning
from escale.core.config import Config
from escale.core.entity import Asset, Shot
from escale.core.project import Project
from escale.core.publish import list_publishes, publish


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


@pytest.fixture
def hero(project, tmp_path):
    asset = Asset.create(project, "char", "hero")
    asset.create_department("modeling")
    source = tmp_path / "work.hip"
    source.write_text("scene")
    versioning.save_version(asset, "modeling", "main", ".hip", source_path=source,
                            comment="first")
    return asset


def _aged(folder, seconds=60):
    """Make the files of *folder* look as if they were written a while ago."""
    old = time.time() - seconds
    for f in folder.iterdir():
        os.utime(f, (old, old))


# -- a loose scene file is brought in by itself ------------------------------------------

def test_a_loose_scene_file_becomes_the_next_version(hero):
    task = hero.scenefiles_path("modeling", "main")
    (task / "blockout final.hip").write_text("loose")
    (task / "ADP_prop_gun_modeling_main_v03.002.hip").write_text("another asset's")
    (task / "wheatTool.hda").write_text("a digital asset: another rule")
    (task / "notes.txt").write_text("not a software file")
    _aged(task)
    os.utime(task / "ADP_prop_gun_modeling_main_v03.002.hip", (time.time() - 30,) * 2)
    (task / "still copying.hip").write_text("written a second ago")

    done = versioning.adopt_files(hero, "modeling", "main", user="ann")
    assert done == [
        ("blockout final.hip", "ADP_char_hero_modeling_main_v01.002.hip"),      # oldest first
        ("ADP_prop_gun_modeling_main_v03.002.hip", "ADP_char_hero_modeling_main_v01.003.hip")]
    names = sorted(f.name for f in task.iterdir() if not f.name.startswith("."))
    assert names == ["ADP_char_hero_modeling_main_v01.001.hip",
                     "ADP_char_hero_modeling_main_v01.002.hip",
                     "ADP_char_hero_modeling_main_v01.003.hip",
                     "notes.txt", "still copying.hip", "wheatTool.hda"]
    listed = versioning.list_versions(hero, "modeling", "main")
    assert [(v.version.text, v.comment, v.user) for v in listed] == [
        ("v01.001", "first", ""),
        ("v01.002", "renamed from blockout final.hip", "ann"),
        ("v01.003", "renamed from ADP_prop_gun_modeling_main_v03.002.hip", "ann")]
    assert (task / "ADP_char_hero_modeling_main_v01.002.hip").read_text() == "loose"
    assert versioning.adopt_files(hero, "modeling", "main") == []        # nothing left to do
    # the copy has settled: the next look takes it
    assert versioning.adopt_files(hero, "modeling", "main", now=time.time() + 60) == [
        ("still copying.hip", "ADP_char_hero_modeling_main_v01.004.hip")]


def test_a_loose_file_is_named_by_the_projects_own_rule(project, hero):
    convention.save(project, {"scene": {"template": "$ENTITY-$TASK"},
                              "version": {"major_digits": 3, "minor_digits": 4}})
    task = hero.scenefiles_path("modeling", "main")
    (task / "wip.hipnc").write_text("loose")
    _aged(task)
    assert versioning.adopt_files(hero, "modeling", "main") == [
        ("wip.hipnc", "ADP_char_hero-main_v001.0002.hipnc")]
    # the file saved under the earlier rule is still a version: it is not "loose"
    assert (task / "ADP_char_hero_modeling_main_v01.001.hip").is_file()


def test_a_prism_project_is_left_alone(project, hero):
    task = hero.scenefiles_path("modeling", "main")
    (task / "anything.hip").write_text("x")
    _aged(task)
    project.config["naming_style"] = "prism"
    assert versioning.adopt_files(hero, "modeling", "main") == []
    assert (task / "anything.hip").is_file()


# -- what exists is renamed only when asked -----------------------------------------------

def test_nothing_to_rename_while_the_rules_did_not_change(project, hero, tmp_path):
    geo = tmp_path / "geo.usd"
    geo.write_text("u")
    publish(hero, "usdModeling", [geo])
    assert rename.plan(project) == []


def test_existing_files_are_renamed_to_the_rules_of_today(project, hero, tmp_path):
    geo = tmp_path / "geo.usd"
    geo.write_text("u")
    publish(hero, "usdModeling", [geo], comment="the model")
    publish(hero, "usdModeling", [geo])
    package = tmp_path / "ADP_char_hero_usdAssetPackage.usd"
    layer = tmp_path / "ADP_char_hero_usdAssetPackage_textures.usd"
    for f in (package, layer):
        f.write_text("#usda 1.0")
    publish(hero, "usdAssetPackage", [package, layer], main=package)
    shot = Shot.create(project, 10, 10)
    shot.create_department("animation")
    versioning.save_version(shot, "animation", "main", ".ma", comment="blocking")

    convention.save(project, {"export": {"template": "test_$ENTITY_$PRODUCT"},
                              "scene": {"template": "$ENTITY-$TASK"},
                              "version": {"major_digits": 3, "minor_digits": 4}})
    # changing the rules renamed nothing
    task = hero.scenefiles_path("modeling", "main")
    assert (task / "ADP_char_hero_modeling_main_v01.001.hip").is_file()

    items = rename.plan(project)
    todo = {i.old_name: i.new_name for i in items if not i.skip}
    assert todo == {
        "ADP_char_hero_modeling_main_v01.001.hip": "ADP_char_hero-main_v001.0001.hip",
        "sq0010_sh0010_animation_main_v01.001.ma": "sq0010_sh0010-main_v001.0001.ma",
        "ADP_char_hero_usdModeling_v001.usd": "test_ADP_char_hero_usdModeling_v0001.usd",
        "ADP_char_hero_usdModeling_v002.usd": "test_ADP_char_hero_usdModeling_v0002.usd"}
    # a package and the layers it points at are shown, and left alone
    left = [i for i in items if i.skip]
    assert sorted(i.old_name for i in left) == [
        "ADP_char_hero_usdAssetPackage_textures_v001.usd",
        "ADP_char_hero_usdAssetPackage_v001.usd"]
    assert all("cut their links" in i.skip for i in left)
    assert {i.kind for i in items} == {rename.SCENE, rename.PUBLISH}

    result = rename.apply(project, items)
    assert len(result["renamed"]) == 4 and result["failed"] == []
    # the versions, their notes and their place did not move: only the names
    listed = versioning.list_versions(hero, "modeling", "main")
    assert [(v.filename, v.version.text, v.comment) for v in listed] == [
        ("ADP_char_hero-main_v001.0001.hip", "v001.0001", "first")]
    assert versioning.list_versions(shot, "animation", "main")[0].comment == "blocking"
    infos = list_publishes(hero, "usdModeling")
    assert [f.name for i in infos for f in i.files] == [
        "test_ADP_char_hero_usdModeling_v0001.usd", "test_ADP_char_hero_usdModeling_v0002.usd"]
    assert infos[0].comment == "the model"
    note = Config.get_entity_metadata(infos[0].path)["publishes"]
    assert note["v001"]["files"] == ["test_ADP_char_hero_usdModeling_v0001.usd"]
    assert note["v001"]["sources"] == ["geo.usd"]                  # where it came from: kept
    kept = list_publishes(hero, "usdAssetPackage")[0]
    assert kept.main.name == "ADP_char_hero_usdAssetPackage_v001.usd"      # untouched
    # done once, nothing more to do (the package stays listed as left alone)
    assert [i for i in rename.plan(project) if not i.skip] == []


def test_a_name_already_taken_is_never_overwritten(project, hero):
    convention.save(project, {"scene": {"template": "$ENTITY-$TASK"}})
    task = hero.scenefiles_path("modeling", "main")
    (task / "ADP_char_hero-main_v01.001.hip").write_text("someone's file")
    items = rename.plan(project)
    assert [i.skip for i in items] == ["a file already has that name"]
    assert rename.apply(project, items) == {"renamed": [], "failed": []}
    assert (task / "ADP_char_hero-main_v01.001.hip").read_text() == "someone's file"
    assert (task / "ADP_char_hero_modeling_main_v01.001.hip").is_file()


def test_a_prism_project_has_nothing_to_rename(project, hero):
    project.config["naming_style"] = "prism"
    assert rename.plan(project) == []
