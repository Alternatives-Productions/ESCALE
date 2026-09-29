"""Tests for publish: product tables, publish(), list_publishes()."""

import pytest

from escale.core.project import Project
from escale.core.entity import Asset, Shot
from escale.core import publish as pub
from escale.core.publish import (
    ASSET_PRODUCTS,
    SHOT_PRODUCTS,
    PublishInfo,
    add_product_type,
    create_product,
    list_products,
    list_publishes,
    product_names,
    products_for,
    publish,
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
    assert len(ASSET_PRODUCTS) == 8


def test_shot_products_contents():
    assert SHOT_PRODUCTS["abcLayout"] == {"ext": ".abc", "dept": "layout"}
    assert SHOT_PRODUCTS["abcAnimation"] == {
        "ext": ".abc",
        "dept": "animation",
        "suffix": "{charaName}",
    }
    assert SHOT_PRODUCTS["bgeoFX"]["ext"] == ".bgeo.sc"
    assert SHOT_PRODUCTS["usdCamera"] == {"ext": ".usd", "dept": "layout"}
    assert len(SHOT_PRODUCTS) == 16


def test_products_for_asset(asset):
    assert products_for(asset) == ASSET_PRODUCTS      # no custom type: the table as is


def test_products_for_shot(shot):
    assert products_for(shot) == SHOT_PRODUCTS


# --- custom product types + product folders ---

def test_add_product_type_is_saved_and_merged(project, asset, shot):
    spec = add_product_type(project, "asset", "usdGroom", "usd", "Fur")
    assert spec == {"ext": ".usd", "dept": "fur"}          # dot added, dept lowercased
    assert products_for(asset)["usdGroom"] == spec
    assert "usdGroom" not in products_for(shot)             # per kind
    assert "usdGroom" not in ASSET_PRODUCTS                 # the built-in table is untouched
    reloaded = Project.load(project.root)
    assert reloaded.config["product_types"]["asset"]["usdGroom"] == spec


def test_add_product_type_refuses_bad_or_known_names(project):
    for bad in ("Usd Groom", "3d", "", "usd_groom"):
        with pytest.raises(PublishError, match="camelCase"):
            add_product_type(project, "asset", bad, ".usd", "fur")
    with pytest.raises(PublishError, match="already exists"):
        add_product_type(project, "asset", "usdModeling", ".usd", "modeling")
    add_product_type(project, "shot", "usdCrowd", ".usd", "animation")
    with pytest.raises(PublishError, match="already exists"):
        add_product_type(project, "shot", "usdCrowd", ".usd", "animation")
    with pytest.raises(PublishError, match="kind"):
        add_product_type(project, "sequence", "usdCrowd", ".usd", "animation")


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
    assert info.path == asset.export_path() / "usdWhatever" / "v0001"
    assert [p.product_type for p in list_publishes(asset)] == ["usdWhatever"]


def test_product_names_merges_catalog_and_disk(asset, project):
    create_product(asset, "usdHandMade")
    add_product_type(project, "asset", "usdGroom", ".usd", "fur")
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
    add_product_type(project, "shot", "bgeoDebris", ".bgeo.sc", "fx")
    create_product(shot, "usdHandMade")                     # on disk, no ext known
    names = suggest_products(shot, ["/anywhere/debris.bgeo.sc"])
    assert names[:2] == ["bgeoDebris", "bgeoFX"]
    assert "usdHandMade" in names[2:]


def test_suggest_products_no_match_keeps_the_plain_order(asset):
    assert suggest_products(asset, ["notes.txt"]) == product_names(asset)


# --- publish ---

def test_publish_creates_version_dir(asset, source_file):
    info = publish(asset, "usdModeling", [source_file])
    assert isinstance(info, PublishInfo)
    assert info.version == 1
    assert info.path == asset.export_path() / "usdModeling" / "v0001"
    assert info.path.is_dir()


def test_publish_copies_files(asset, source_file):
    info = publish(asset, "usdModeling", [source_file])
    copied = info.path / "geo.usd"
    assert copied.is_file()
    assert copied.read_text() == "usd content"
    assert copied in info.files


def test_publish_auto_increments(asset, source_file):
    i1 = publish(asset, "usdModeling", [source_file])
    i2 = publish(asset, "usdModeling", [source_file])
    i3 = publish(asset, "usdModeling", [source_file])
    assert [i1.version, i2.version, i3.version] == [1, 2, 3]
    assert (asset.export_path() / "usdModeling" / "v0003").is_dir()


def test_publish_independent_versions_per_product(asset, source_file, tmp_path):
    abc = tmp_path / "geo.abc"
    abc.write_text("abc")
    publish(asset, "usdModeling", [source_file])
    info = publish(asset, "abcModeling", [abc])
    assert info.version == 1  # independent counter


def test_publish_stores_comment(asset, source_file):
    info = publish(asset, "usdModeling", [source_file], comment="first export")
    assert info.comment == "first export"
    listed = list_publishes(asset, "usdModeling")
    assert listed[0].comment == "first export"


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
    assert info.path == shot.export_path() / "abcLayout" / "v0001"
    assert (info.path / "layout.abc").is_file()


def test_publish_multiple_files(asset, tmp_path):
    a = tmp_path / "a.usd"
    b = tmp_path / "b.usd"
    a.write_text("a")
    b.write_text("b")
    info = publish(asset, "usdModeling", [a, b])
    assert len(info.files) == 2
    names = sorted(f.name for f in info.files)
    assert names == ["a.usd", "b.usd"]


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
    summary = [(p.product_type, p.version) for p in listed]
    assert summary == [("abcModeling", 1), ("usdModeling", 1), ("usdModeling", 2)]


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
    assert "geo.usd" in names


def test_publish_info_has_date(asset, source_file):
    from datetime import datetime
    info = publish(asset, "usdModeling", [source_file])
    assert isinstance(info.date, datetime)
