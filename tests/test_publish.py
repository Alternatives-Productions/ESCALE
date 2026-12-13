"""Tests for publish: product tables, publish(), list_publishes() and the
major-folder / minor-file versioning (``v02/hero_v003.abc`` = ``v02.003``)."""

from pathlib import Path

import pytest

from escale.core.project import Project
from escale.core.entity import Asset, Shot
from escale.core import publish as pub
from escale.core.config import Config
from escale.core.naming import Version
from escale.core.publish import (
    ASSET_PRODUCTS,
    SHOT_PRODUCTS,
    PublishInfo,
    add_product_type,
    create_product,
    file_minor,
    find_publish,
    latest_version,
    list_products,
    list_publishes,
    next_version,
    version_dir,
    product_ext,
    product_names,
    products_for,
    publish,
    publish_filename,
    set_published,
    split_extension,
    suggest_products,
)
from escale.core.exceptions import PublishError


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


@pytest.fixture
def asset(project):
    return Asset.create(project, "char", "hero")


@pytest.fixture
def shot(project):
    return Shot.create(project, "sq0010", "sh0010")


@pytest.fixture
def source_file(tmp_path):
    f = tmp_path / "geo.usd"
    f.write_text("usd content")
    return f


# --- product tables (verbatim from spec) ---

def test_asset_products_contents():
    assert ASSET_PRODUCTS["usdModeling"] == {"ext": ".usd", "dept": "modeling", "dcc": "houdini"}
    assert ASSET_PRODUCTS["maRigging"] == {"ext": ".ma", "dept": "rigging", "dcc": "maya"}
    assert ASSET_PRODUCTS["usdAssetPackage"]["ext"] == ".usd"     # DERIVE's package
    assert len(ASSET_PRODUCTS) == 9


def test_shot_products_contents():
    assert SHOT_PRODUCTS["abcLayout"] == {"ext": ".abc", "dept": "layout"}
    assert SHOT_PRODUCTS["abcAnimation"] == {
        "ext": ".abc",
        "dept": "animation",
        "suffix": "{charaName}",
    }
    assert SHOT_PRODUCTS["bgeoFX"]["ext"] == ".bgeo.sc"
    assert SHOT_PRODUCTS["usdCamera"] == {"ext": ".usd", "dept": "layout"}
    assert SHOT_PRODUCTS["usdShotPackage"]["ext"] == ".usd"
    assert len(SHOT_PRODUCTS) == 17


def test_products_for_asset(asset):
    assert products_for(asset) == ASSET_PRODUCTS      # no custom type: the table as is


def test_products_for_shot(shot):
    assert products_for(shot) == SHOT_PRODUCTS


# --- custom product types + product folders ---

def test_product_ext_is_implicit_in_the_name():
    assert product_ext("usdModeling") == ".usd"
    assert product_ext("abcLayout") == ".abc"
    assert product_ext("fbxCamera") == ".fbx"
    assert product_ext("maRigging") == ".ma"
    assert product_ext("bgeoFX") == ".bgeo.sc"               # FORMAT_EXTENSIONS
    assert product_ext("usdLayerMasterLayout") == ".usd"
    assert product_ext("") == "" and product_ext("Usd") == ""
    assert product_ext("usdCache", {"ext": "usdc"}) == ".usdc"   # the catalog wins, dot added
    for name, spec in {**ASSET_PRODUCTS, **SHOT_PRODUCTS}.items():
        assert product_ext(name) == spec["ext"], name        # the whole catalog agrees


def test_add_product_type_is_saved_and_merged(project, asset, shot):
    spec = add_product_type(project, "asset", "usdGroom", "Fur")
    assert spec == {"dept": "fur"}                          # no ext: implicit, dept lowercased
    assert product_ext("usdGroom", spec) == ".usd"
    assert products_for(asset)["usdGroom"] == spec
    assert "usdGroom" not in products_for(shot)             # per kind
    assert "usdGroom" not in ASSET_PRODUCTS                 # the built-in table is untouched
    reloaded = Project.load(project.root)
    assert reloaded.config["product_types"]["asset"]["usdGroom"] == spec


def test_add_product_type_refuses_bad_or_known_names(project):
    for bad in ("Usd Groom", "3d", "", "usd_groom"):
        with pytest.raises(PublishError, match="camelCase"):
            add_product_type(project, "asset", bad, "fur")
    with pytest.raises(PublishError, match="already exists"):
        add_product_type(project, "asset", "usdModeling", "modeling")
    add_product_type(project, "shot", "usdCrowd", "animation")
    with pytest.raises(PublishError, match="already exists"):
        add_product_type(project, "shot", "usdCrowd", "animation")
    with pytest.raises(PublishError, match="kind"):
        add_product_type(project, "sequence", "usdCrowd", "animation")


def test_add_product_type_explicit_ext_override(project):
    spec = add_product_type(project, "asset", "usdCache", "fx", ext="usdc")
    assert spec == {"dept": "fx", "ext": ".usdc"}
    assert product_ext("usdCache", spec) == ".usdc"


def test_create_product_makes_the_empty_folder(asset):
    folder = create_product(asset, "usdLookdev")
    assert folder == asset.export_path() / "usdLookdev" and folder.is_dir()
    assert list_products(asset) == ["usdLookdev"]
    assert list_publishes(asset) == []                      # empty: no version yet
    with pytest.raises(PublishError, match="already exists"):
        create_product(asset, "usdLookdev")
    with pytest.raises(PublishError, match="camelCase"):
        create_product(asset, "Usd Lookdev")


def test_publish_accepts_a_product_folder_on_disk(asset, source_file):
    create_product(asset, "usdWhatever")                    # custom, not in any table
    info = publish(asset, "usdWhatever", [source_file])
    assert info.path == asset.export_path() / "usdWhatever" / "v01"
    assert [p.product_type for p in list_publishes(asset)] == ["usdWhatever"]


def test_product_names_merges_catalog_and_disk(asset, project):
    create_product(asset, "usdHandMade")
    add_product_type(project, "asset", "usdGroom", "fur")
    names = product_names(asset)
    assert set(ASSET_PRODUCTS) <= set(names)
    assert "usdHandMade" in names and "usdGroom" in names
    assert names == sorted(names)


def test_suggest_products_puts_matching_extension_first(asset, tmp_path):
    names = suggest_products(asset, [tmp_path / "hero_geo.abc"])
    abc = [n for n in ASSET_PRODUCTS if ASSET_PRODUCTS[n]["ext"] == ".abc"]
    assert names[:len(abc)] == sorted(abc)
    assert set(names) == set(product_names(asset))


def test_suggest_products_compound_extension_and_custom(shot, project, tmp_path):
    add_product_type(project, "shot", "bgeoDebris", "fx")   # .bgeo.sc from the name
    create_product(shot, "usdHandMade")                     # on disk only
    names = suggest_products(shot, ["/anywhere/debris.bgeo.sc"])
    assert names[:2] == ["bgeoDebris", "bgeoFX"]
    assert "usdHandMade" in names[2:]


def test_suggest_products_folder_on_disk_matches_by_its_name(asset):
    create_product(asset, "usdHandMade")                    # no catalog entry at all
    names = suggest_products(asset, ["hero.usd"])
    usd = sorted(n for n in product_names(asset) if n.startswith("usd"))
    assert names[:len(usd)] == usd and "usdHandMade" in names[:len(usd)]


def test_suggest_products_no_match_keeps_the_plain_order(asset):
    assert suggest_products(asset, ["notes.txt"]) == product_names(asset)


# --- names: the minor at the end of a published file ---

def test_split_extension():
    assert split_extension("hero_v0001.abc") == ("hero_v0001", ".abc")
    assert split_extension("debris.bgeo.sc") == ("debris", ".bgeo.sc")
    assert split_extension("beauty.1001.exr") == ("beauty.1001", ".exr")
    assert split_extension("noext") == ("noext", "")
    assert split_extension(".hidden") == (".hidden", "")


def test_publish_filename_replaces_any_version_token():
    assert publish_filename("Char_Joel_Modeling_v0001.abc", 3) == "Char_Joel_Modeling_v003.abc"
    assert publish_filename("hero_modeling_main_v01.004.hip", 1) == "hero_modeling_main_v001.hip"
    assert publish_filename("geo.usd", 12) == "geo_v012.usd"
    assert publish_filename("debris_v2.0.1.bgeo.sc", 2) == "debris_v002.bgeo.sc"
    # a frame or a UDIM tile stays last, after the version
    assert publish_filename("beauty.1001.exr", 1) == "beauty_v001.1001.exr"
    assert publish_filename("skin_diff.<UDIM>.tif", 2) == "skin_diff_v002.<UDIM>.tif"
    assert publish_filename("smoke.$F4.vdb", 2) == "smoke_v002.$F4.vdb"
    assert publish_filename("beauty_v003.1001.exr", 4) == "beauty_v004.1001.exr"   # published again
    assert publish_filename("hero_main_v01.004.hip", 3) == "hero_main_v003.hip"    # a scene version: no frame
    assert publish_filename("tool_v2.0.1.abc", 1) == "tool_v001.abc"
    from escale.core.publish import split_frame
    assert split_frame("beauty.1001") == ("beauty", ".1001") and split_frame("hero_02") == ("hero_02", "")
    assert file_minor("beauty_v003.1001.exr") == 3
    assert file_minor("beauty.1001_v003.exr") == 3            # the name written before 2026-12-02


def test_file_minor():
    assert file_minor("hero_v003.abc") == 3
    assert file_minor("hero_v0001.abc") == 1
    assert file_minor("debris_v002.bgeo.sc") == 2
    assert file_minor("hero_modeling_main_v01.003.hip") is None   # a scene version
    assert file_minor("geo.usd") is None


# --- publish ---

def test_publish_creates_major_dir_and_minor_file(asset, source_file):
    info = publish(asset, "usdModeling", [source_file])
    assert isinstance(info, PublishInfo)
    assert info.version == Version(1, 1)
    assert info.version.text == "v01.001"
    assert info.path == asset.export_path() / "usdModeling" / "v01"
    assert info.path.is_dir()
    assert [f.name for f in info.files] == ["ADP_char_hero_usdModeling_v001.usd"]


def test_publish_copies_files(asset, source_file):
    info = publish(asset, "usdModeling", [source_file])
    copied = info.path / "ADP_char_hero_usdModeling_v001.usd"
    assert copied.is_file()
    assert copied.read_text() == "usd content"
    assert copied in info.files


def test_publish_minor_stays_in_the_major_folder(asset, source_file):
    i1 = publish(asset, "usdModeling", [source_file])
    i2 = publish(asset, "usdModeling", [source_file])
    i3 = publish(asset, "usdModeling", [source_file])
    assert [i.version for i in (i1, i2, i3)] == [Version(1, 1), Version(1, 2), Version(1, 3)]
    assert i1.path == i2.path == i3.path
    names = sorted(f.name for f in i1.path.iterdir() if f.name != ".escale.yaml")
    assert names == ["ADP_char_hero_usdModeling_v001.usd", "ADP_char_hero_usdModeling_v002.usd", "ADP_char_hero_usdModeling_v003.usd"]


def test_publish_major_opens_a_new_folder_at_001(asset, source_file):
    publish(asset, "usdModeling", [source_file])
    publish(asset, "usdModeling", [source_file])
    info = publish(asset, "usdModeling", [source_file], bump="major")
    assert info.version == Version(2, 1)
    assert info.path == asset.export_path() / "usdModeling" / "v02"
    assert [f.name for f in info.files] == ["ADP_char_hero_usdModeling_v001.usd"]
    again = publish(asset, "usdModeling", [source_file])       # minor continues in v02
    assert again.version == Version(2, 2) and again.path == info.path
    assert (asset.export_path() / "usdModeling" / "v01" / "ADP_char_hero_usdModeling_v002.usd").is_file()


def test_publish_bad_bump_raises(asset, source_file):
    from escale.core.exceptions import NamingError
    publish(asset, "usdModeling", [source_file])
    with pytest.raises(NamingError):
        publish(asset, "usdModeling", [source_file], bump="patch")


def test_next_and_latest_version(asset, source_file):
    assert latest_version(asset, "usdModeling") is None
    assert next_version(asset, "usdModeling") == Version(1, 1)
    assert next_version(asset, "usdModeling", "major") == Version(1, 1)
    publish(asset, "usdModeling", [source_file])
    assert latest_version(asset, "usdModeling") == Version(1, 1)
    assert next_version(asset, "usdModeling") == Version(1, 2)
    assert next_version(asset, "usdModeling", "major") == Version(2, 1)


def test_version_dir_is_where_publish_puts_the_files(asset, source_file):
    planned = version_dir(asset, "usdModeling", next_version(asset, "usdModeling"))
    info = publish(asset, "usdModeling", [source_file])
    assert info.path == planned
    assert version_dir(asset, "usdModeling", "v03.001").name == "v03"
    legacy = asset.export_path() / "abcModeling" / "v0004"
    legacy.mkdir(parents=True)
    assert version_dir(asset, "abcModeling", (4, 2)) == legacy   # the existing folder


def test_publish_renames_the_file_to_the_convention(asset, tmp_path):
    """Whatever a file was called, once published it carries the name the
    project's naming convention gives — and its own version is gone."""
    src = tmp_path / "Char_Joel_Modeling_v0007.abc"
    src.write_text("abc")
    info = publish(asset, "abcModeling", [src])
    assert [f.name for f in info.files] == ["ADP_char_hero_abcModeling_v001.abc"]
    meta = Config.get_entity_metadata(info.path)
    assert meta["publishes"]["v001"]["sources"] == ["Char_Joel_Modeling_v0007.abc"]   # kept
    listed = list_publishes(asset, "abcModeling")
    assert [p.version for p in listed] == [Version(1, 1)]


def test_publish_refuses_colliding_names(asset, tmp_path):
    a = tmp_path / "geo_v0001.abc"
    b = tmp_path / "geo_v0002.abc"
    a.write_text("a")
    b.write_text("b")
    with pytest.raises(PublishError, match="same name"):
        publish(asset, "abcModeling", [a, b])
    assert list_publishes(asset) == []                      # nothing half-written


def test_publish_independent_versions_per_product(asset, source_file, tmp_path):
    abc = tmp_path / "geo.abc"
    abc.write_text("abc")
    publish(asset, "usdModeling", [source_file])
    info = publish(asset, "abcModeling", [abc])
    assert info.version == Version(1, 1)  # independent counter


def test_publish_stores_comment_per_minor(asset, source_file):
    publish(asset, "usdModeling", [source_file], comment="first export", user="a")
    info = publish(asset, "usdModeling", [source_file], comment="fixed normals", user="b")
    assert info.comment == "fixed normals"
    listed = list_publishes(asset, "usdModeling")
    assert [(p.comment, p.user) for p in listed] == [("first export", "a"), ("fixed normals", "b")]
    meta = Config.get_entity_metadata(info.path)
    assert meta["major"] == 1 and meta["product_type"] == "usdModeling"
    assert meta["publishes"]["v002"]["files"] == ["ADP_char_hero_usdModeling_v002.usd"]
    assert meta["publishes"]["v002"]["sources"] == ["geo.usd"]


def test_publish_unknown_product_raises(asset, source_file):
    with pytest.raises(PublishError):
        publish(asset, "notAProduct", [source_file])


def test_publish_no_files_raises(asset):
    with pytest.raises(PublishError):
        publish(asset, "usdModeling", [])


def test_publish_missing_source_raises(asset, tmp_path):
    with pytest.raises(PublishError):
        publish(asset, "usdModeling", [tmp_path / "ghost.usd"])


def test_publish_shot_product(shot, tmp_path):
    abc = tmp_path / "layout.abc"
    abc.write_text("layout")
    info = publish(shot, "abcLayout", [abc])
    assert info.path == shot.export_path() / "abcLayout" / "v01"
    assert (info.path / "sq0010_sh0010_abcLayout_v001.abc").is_file()


def test_publish_multiple_files_share_the_minor(asset, tmp_path):
    a = tmp_path / "a.usd"
    b = tmp_path / "b.bgeo.sc"
    a.write_text("a")
    b.write_text("b")
    info = publish(asset, "usdModeling", [a, b])
    assert len(info.files) == 2
    names = sorted(f.name for f in info.files)
    # two different files cannot share one name: each keeps its own after the rule's
    assert names == ["ADP_char_hero_usdModeling_a_v001.usd",
                     "ADP_char_hero_usdModeling_b_v001.bgeo.sc"]
    assert len(list_publishes(asset, "usdModeling")) == 1


# --- the PUBLISHED tag ---

def test_set_published_flags_one_version(asset, source_file):
    publish(asset, "usdModeling", [source_file])
    publish(asset, "usdModeling", [source_file])
    assert not any(p.published for p in list_publishes(asset))
    info = set_published(asset, "usdModeling", Version(1, 1), user="a.rourke")
    assert info.published is True
    listed = list_publishes(asset, "usdModeling")
    assert [(p.version.text, p.published) for p in listed] == [("v01.001", True), ("v01.002", False)]
    meta = Config.get_entity_metadata(info.path)["publishes"]["v001"]
    assert meta["published"] is True and meta["published_by"] == "a.rourke"
    assert meta["comment"] == "" and meta["files"] == ["ADP_char_hero_usdModeling_v001.usd"]   # the note kept
    assert find_publish(asset, "usdModeling", "v01.001").published


def test_set_published_is_not_exclusive_and_can_be_unset(asset, source_file):
    publish(asset, "usdModeling", [source_file])
    publish(asset, "usdModeling", [source_file])
    set_published(asset, "usdModeling", (1, 1))
    set_published(asset, "usdModeling", (1, 2))
    assert [p.published for p in list_publishes(asset)] == [True, True]
    set_published(asset, "usdModeling", (1, 1), published=False)
    assert [p.published for p in list_publishes(asset)] == [False, True]
    meta = Config.get_entity_metadata(asset.export_path() / "usdModeling" / "v01")
    assert "published_by" not in meta["publishes"]["v001"]


def test_set_published_unknown_version_raises(asset, source_file):
    publish(asset, "usdModeling", [source_file])
    with pytest.raises(PublishError, match="No publish v03.001"):
        set_published(asset, "usdModeling", "v03.001")
    with pytest.raises(PublishError):
        set_published(asset, "abcModeling", (1, 1))


def test_set_published_on_a_legacy_folder_keeps_its_note(asset):
    d = _legacy_publish(asset, "usdModeling", "v0003", ["old.usd"],
                        version=3, comment="old style", user="a.rourke")
    info = set_published(asset, "usdModeling", (3, 0))
    assert info.published and info.path == d
    listed = list_publishes(asset, "usdModeling")[0]
    assert listed.published and listed.comment == "old style" and listed.user == "a.rourke"


# --- older layouts on disk ---

def _legacy_publish(asset, ptype, folder, names, **meta):
    d = asset.export_path() / ptype / folder
    d.mkdir(parents=True)
    for n in names:
        (d / n).write_text("x")
    if meta:
        Config.set_entity_metadata(d, meta)
    return d


def test_legacy_v0003_folder_reads_as_major_zero_minor(asset):
    d = _legacy_publish(asset, "usdModeling", "v0003",
                        ["hero_modeling_main_v01.004.hip"],
                        version=3, comment="old style", user="a.rourke",
                        date="2026-09-01T10:00:00")
    listed = list_publishes(asset, "usdModeling")
    assert [p.version for p in listed] == [Version(3, 0)]
    assert listed[0].path == d and listed[0].comment == "old style"
    assert listed[0].user == "a.rourke" and listed[0].date.year == 2026
    assert [f.name for f in listed[0].files] == ["hero_modeling_main_v01.004.hip"]


def test_legacy_folder_with_minor_files_reads_each_minor(asset):
    # an older layout: export/abcModeling/v0002/Char_Joel_Modeling_v0001.abc
    _legacy_publish(asset, "abcModeling", "v0002",
                    ["Char_Joel_Modeling_v0001.abc", "Char_Joel_Modeling_v0002.abc"])
    listed = list_publishes(asset, "abcModeling")
    assert [p.version for p in listed] == [Version(2, 1), Version(2, 2)]
    assert [f.name for f in listed[1].files] == ["Char_Joel_Modeling_v0002.abc"]


def test_publish_after_legacy_continues_in_its_folder(asset, source_file):
    d = _legacy_publish(asset, "usdModeling", "v0003", ["old.usd"], version=3)
    info = publish(asset, "usdModeling", [source_file])            # minor
    assert info.version == Version(3, 1) and info.path == d          # v0003/ kept
    assert (d / "ADP_char_hero_usdModeling_v001.usd").is_file()
    info = publish(asset, "usdModeling", [source_file], bump="major")
    assert info.version == Version(4, 1)
    assert info.path == asset.export_path() / "usdModeling" / "v04"
    versions = [p.version for p in list_publishes(asset, "usdModeling")]
    assert versions == [Version(3, 0), Version(3, 1), Version(4, 1)]


# --- list_publishes ---

def test_list_publishes_empty(asset):
    assert list_publishes(asset) == []


def test_list_publishes_all(asset, source_file, tmp_path):
    abc = tmp_path / "geo.abc"
    abc.write_text("abc")
    publish(asset, "usdModeling", [source_file])
    publish(asset, "usdModeling", [source_file])
    publish(asset, "abcModeling", [abc])
    listed = list_publishes(asset)
    assert len(listed) == 3
    # sorted by product_type then version
    summary = [(p.product_type, p.version.text) for p in listed]
    assert summary == [("abcModeling", "v01.001"), ("usdModeling", "v01.001"),
                       ("usdModeling", "v01.002")]


def test_list_publishes_filtered(asset, source_file, tmp_path):
    abc = tmp_path / "geo.abc"
    abc.write_text("abc")
    publish(asset, "usdModeling", [source_file])
    publish(asset, "abcModeling", [abc])
    listed = list_publishes(asset, product_type="usdModeling")
    assert len(listed) == 1
    assert listed[0].product_type == "usdModeling"


def test_list_publishes_files_exclude_sidecar(asset, source_file):
    publish(asset, "usdModeling", [source_file])
    listed = list_publishes(asset, "usdModeling")
    names = [f.name for f in listed[0].files]
    assert ".escale.yaml" not in names
    assert names == ["ADP_char_hero_usdModeling_v001.usd"]


def test_publish_info_has_date(asset, source_file):
    from datetime import datetime
    info = publish(asset, "usdModeling", [source_file])
    assert isinstance(info.date, datetime)


# -- the main file of a multi-file publish --------------------------------------
# (``from escale.core import publish`` is the function, not the module: import
# the members directly)
from escale.core.publish import list_publishes as _list, main_files as _main_files  # noqa: E402
from escale.core.publish import publish as _publish  # noqa: E402

def test_main_file_is_recorded_and_listed(asset, tmp_path):
    pkg = tmp_path / "ADP_char_hero_usdAssetPackage.usd"            # as DERIVE hands them
    tex = tmp_path / "ADP_char_hero_usdAssetPackage_textures.usd"
    for f in (pkg, tex):
        f.write_text("#usda 1.0")
    info = _publish(asset, "usdAssetPackage", [pkg, tex], main=pkg)
    assert info.main.name == "ADP_char_hero_usdAssetPackage_v001.usd"
    assert "ADP_char_hero_usdAssetPackage_textures_v001.usd" in [
        f.name for f in info.files]                                 # already by the rule: kept
    listed = _list(asset, "usdAssetPackage")[0]
    assert listed.main == info.main and listed.main_files == [info.main]
    with pytest.raises(PublishError):
        _publish(asset, "usdAssetPackage", [tex], main=pkg)


def test_main_files_without_a_record():
    files = [Path("x/hero_usdAssetPackage_textures_v002.usd"),
             Path("x/hero_usdAssetPackage_v002.usd")]
    assert _main_files(files) == [files[1]]          # the others extend its name
    loose = [Path("x/body_v001.abc"), Path("x/cape_v001.abc")]
    assert _main_files(loose) == loose               # no main: every file
    assert _main_files(loose[:1]) == loose[:1]
