"""Texture sets as something lookdev uses (core/textures.py): listed like
publishes for the Export page, tagged PUBLISH where they are, and read by
*version "publish"* — the tagged set first, else the latest."""

import pytest

from escale.core import textures
from escale.core.config import Config
from escale.core.entity import Asset, Shot
from escale.core.project import Project

MAPS = ("ADP_char_hero_4K_DIFF_ACEScg.1001.tif", "ADP_char_hero_4K_DIFF_ACEScg.1002.tif",
        "ADP_char_hero_4K_NRM_raw.1001.exr")


@pytest.fixture
def hero(tmp_path):
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    asset = Asset.create(project, "char", "hero")
    for number in (1, 2, 3):
        folder = asset.textures_path() / f"v{number:04d}"
        folder.mkdir(parents=True)
        for name in MAPS:
            (folder / name).write_text("t")
    return asset


def test_the_sets_are_listed_like_publishes(hero):
    root = hero.textures_path()
    (root / "v0002" / "Thumbs.db").write_text("x")              # the system's: not a file of the set
    (root / "references").mkdir()                                # a Library category: not a set
    Config.set_entity_metadata(root / "v0002", {"user": "ann", "comment": "first pass"})
    Config.set_entity_metadata(root, {"notes": {"v0003": "eyes repainted"}})

    sets = textures.texture_sets(hero)
    assert [(s.version, s.name, s.product_type) for s in sets] == [
        (1, "v0001", "textureSet"), (2, "v0002", "textureSet"), (3, "v0003", "textureSet")]
    second, third = sets[1], sets[2]
    assert (second.user, second.comment, second.published) == ("ann", "first pass", False)
    assert sorted(f.name for f in second.files) == sorted(MAPS)
    assert third.comment == "eyes repainted"                    # a note edited in the Library wins
    assert second.path == root / "v0002" and second.main_files == [root / "v0002"]
    assert textures.PRODUCT == "textureSet"


def test_the_publish_tag_is_set_where_the_set_is(hero):
    root = hero.textures_path()
    before = sorted(p.name for p in (root / "v0002").iterdir())
    done = textures.set_published(hero, 2, user="ann")
    assert done.published and done.name == "v0002"
    # nothing moved, nothing copied: one small note in the set's own folder
    assert sorted(p.name for p in (root / "v0002").iterdir()) == sorted(before + [".escale.yaml"])
    note = Config.get_entity_metadata(root / "v0002")
    assert note["published"] is True and note["published_note"]["by"] == "ann"
    assert [s.published for s in textures.texture_sets(hero)] == [False, True, False]
    assert textures.published_name(hero) == "v0002"
    # the note is not taken for a texture that does not follow the rule
    assert textures.stray_textures(hero, "v0002") == []

    textures.set_published(hero, "v0002", False)
    note = Config.get_entity_metadata(root / "v0002")
    assert note["published"] is False and note["published_note"] == {}
    assert textures.published_name(hero) == ""


def test_version_publish_is_the_tagged_set_else_the_latest(hero):
    assert textures.version_folder(hero, "publish")[0] == "v0003"          # no tag: the latest
    assert textures.texture_array(hero, "publish").version == "v0003"
    textures.set_published(hero, 1)
    assert textures.version_folder(hero, "publish")[0] == "v0001"
    assert textures.texture_array(hero, "publish").version == "v0001"
    assert textures.texture_array(hero, "Publish").version == "v0001"
    assert textures.version_folder(hero, "latest")[0] == "v0003"           # latest is unrelated
    textures.set_published(hero, 2)
    assert textures.version_folder(hero, "publish")[0] == "v0002"          # several: the newest
    assert textures.find_set(hero, "publish").name == "v0002"


def test_what_cannot_be_tagged_says_why(hero, tmp_path):
    with pytest.raises(textures.TextureError, match="no texture version"):
        textures.set_published(hero, 9)
    with pytest.raises(textures.TextureError, match="Name the texture set"):
        textures.set_published(hero, "latest")
    shot = Shot.create(hero.project, "sq0010", "sh0010")
    assert textures.texture_sets(shot) == [] and textures.published_name(shot) == ""
    bare = Asset.create(hero.project, "prop", "gun")
    assert textures.texture_sets(bare) == []
