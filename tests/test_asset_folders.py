"""Tests for asset sub-folders: assets filed in folders inside a category
(``assets/character/crowd/elite/ADP_char_soldier``) and folders made at will."""

import pytest

from escale.core import naming
from escale.core.entity import Asset
from escale.core.exceptions import EntityExistsError, NamingError
from escale.core.project import Project
from escale.core.publish import list_publishes, publish
from escale.core.versioning import list_versions, save_version


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


def test_an_asset_can_be_filed_in_sub_folders(project):
    hero = Asset.create(project, "char", "hero")
    soldier = Asset.create(project, "char", "soldier", subfolder="crowd/elite")
    assert soldier.full_name == "ADP_char_soldier"              # the name does not change
    assert soldier.path == project.assets_root / "character" / "crowd" / "elite" / "ADP_char_soldier"
    assert (soldier.subfolder, soldier.folder) == ("crowd/elite", "char/crowd/elite")
    assert (hero.subfolder, hero.folder) == ("", "char")
    assert (soldier.path / "scenefiles").is_dir()
    found = {a.full_name: a for a in project.list_assets()}
    assert set(found) == {"ADP_char_hero", "ADP_char_soldier"}
    assert found["ADP_char_soldier"].subfolder == "crowd/elite"
    assert found["ADP_char_soldier"].path == soldier.path
    assert [a.name for a in project.list_assets("char")] == ["hero", "soldier"]
    assert project.list_assets("prop") == []
    again = Asset.from_path(project, soldier.path)
    assert again.subfolder == "crowd/elite" and again.path == soldier.path


def test_work_and_publishes_follow_the_asset_into_its_folder(project, tmp_path):
    soldier = Asset.create(project, "char", "soldier", subfolder="crowd")
    path = save_version(soldier, "modeling", "main", ".hip")
    assert path.parent == soldier.path / "scenefiles" / "modeling" / "main"
    assert [v.version.text for v in list_versions(soldier, "modeling", "main")] == ["v01.001"]
    source = tmp_path / "soldier.usd"
    source.write_text("x")
    publish(soldier, "usdModeling", [source])
    listed = next(a for a in project.list_assets() if a.name == "soldier")
    assert [p.version.text for p in list_publishes(listed, "usdModeling")] == ["v01.001"]


def test_an_asset_name_stays_unique_across_folders(project):
    Asset.create(project, "char", "soldier", subfolder="crowd")
    with pytest.raises(EntityExistsError, match="char/crowd"):
        Asset.create(project, "char", "soldier")
    with pytest.raises(EntityExistsError):
        Asset.create(project, "char", "soldier", subfolder="other")


def test_folders_are_made_at_will_and_listed_even_empty(project):
    made = project.create_asset_folder("char/crowd")
    assert made == project.assets_root / "character" / "crowd" and made.is_dir()
    project.create_asset_folder("char/crowd/elite")
    project.create_asset_folder("prop/set_A")
    Asset.create(project, "char", "soldier", subfolder="crowd")
    assert project.list_asset_folders() == ["char/crowd", "char/crowd/elite", "prop/set_A"]
    assert project.asset_folder_path("char/crowd/elite") == made / "elite"
    assert project.asset_folder_path("char") == project.assets_root / "character"
    with pytest.raises(EntityExistsError):
        project.create_asset_folder("char/crowd")
    with pytest.raises(NamingError, match="inside a category"):
        project.create_asset_folder("crowd")


def test_folder_names_are_checked(project):
    assert naming.validate_folder_name("crowd")[0] and naming.validate_folder_name("set_A-01")[0]
    for bad in ("", "has space", "../up", ".hidden", "ADP_char_hero"):
        assert not naming.validate_folder_name(bad)[0], bad
    assert naming.split_folder("crowd\\elite/") == ["crowd", "elite"]
    with pytest.raises(NamingError, match="asset name"):
        project.create_asset_folder("char/ADP_char_hero")
    with pytest.raises(NamingError):
        Asset.create(project, "char", "x", subfolder="bad name")
    with pytest.raises(NamingError, match="Too many"):
        naming.split_folder("/".join("abcdefg"))


def test_a_stray_folder_inside_an_asset_is_not_a_sub_folder(project):
    hero = Asset.create(project, "char", "hero")
    (hero.path / "notes" / "ADP_char_ghost").mkdir(parents=True)   # inside an asset: ignored
    assert [a.full_name for a in project.list_assets()] == ["ADP_char_hero"]
    assert project.list_asset_folders() == []
