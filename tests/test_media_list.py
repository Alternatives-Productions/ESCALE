"""Tests for media listing (Playblasts/ + Renders/ scanning)."""

import pytest

from escale.core import media
from escale.core.entity import Asset
from escale.core.project import Project


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


@pytest.fixture
def asset(project):
    return Asset.create(project, "char", "spaceMarine")


def test_empty(asset):
    assert media.list_media(asset) == []


def test_playblast_movie(asset):
    f = asset.playblasts_path() / "ADP_char_spaceMarine_model_main_v0003.mp4"
    f.write_bytes(b"x" * 100)
    (items,) = media.list_media(asset)
    assert items.type == "playblast"
    assert items.dept == "model"
    assert items.version == 3
    assert items.size == 100


def test_render_sequence_grouped(asset):
    aov_dir = asset.renders_path() / "light" / "v0004" / "beauty"
    aov_dir.mkdir(parents=True)
    for frame in (1001, 1002, 1003):
        (aov_dir / f"ADP_char_spaceMarine_beauty.{frame}.exr").write_bytes(b"e" * 10)
    (item,) = media.list_media(asset)
    assert item.type == "render"
    assert item.frames == (1001, 1003)
    assert item.file_count == 3
    assert item.size == 30
    assert item.dept == "light"
    assert item.aov == ["beauty"]


def test_single_image_is_still(asset):
    f = asset.playblasts_path() / "hero.png"
    f.write_bytes(b"p")
    (item,) = media.list_media(asset)
    assert item.type == "still"
    assert item.dept == "media"  # unparseable name lands in the pseudo-dept


def test_movie_in_renders_is_mov(asset):
    f = asset.renders_path() / "ADP_char_spaceMarine_comp_main_v0001.mov"
    f.write_bytes(b"m")
    (item,) = media.list_media(asset)
    assert item.type == "mov"
    assert item.dept == "comp"
