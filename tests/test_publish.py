"""Tests for publish: product tables, publish(), list_publishes()."""

import pytest

from escale.core.project import Project
from escale.core.entity import Asset, Shot
from escale.core import publish as pub
from escale.core.publish import (
    ASSET_PRODUCTS,
    SHOT_PRODUCTS,
    PublishInfo,
    list_publishes,
    products_for,
    publish,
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
    assert ASSET_PRODUCTS["usdModeling"] == {"ext": ".usd", "dept": "Modeling", "dcc": "houdini"}
    assert ASSET_PRODUCTS["maRigging"] == {"ext": ".ma", "dept": "Rigging", "dcc": "maya"}
    assert len(ASSET_PRODUCTS) == 8


def test_shot_products_contents():
    assert SHOT_PRODUCTS["abcLayout"] == {"ext": ".abc", "dept": "Layout"}
    assert SHOT_PRODUCTS["abcAnimation"] == {
        "ext": ".abc",
        "dept": "Animation",
        "suffix": "{charaName}",
    }
    assert SHOT_PRODUCTS["bgeoFX"]["ext"] == ".bgeo.sc"
    assert len(SHOT_PRODUCTS) == 15


def test_products_for_asset(asset):
    assert products_for(asset) is ASSET_PRODUCTS


def test_products_for_shot(shot):
    assert products_for(shot) is SHOT_PRODUCTS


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
