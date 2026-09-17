"""Tests for media helpers: get_thumbnail, playblast_path."""

import time

import pytest

from escale.core.project import Project
from escale.core.entity import Asset, Shot
from escale.core import media
from escale.core.media import get_thumbnail, playblast_path


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


@pytest.fixture
def asset(project):
    return Asset.create(project, "char", "hero")


@pytest.fixture
def shot(project):
    return Shot.create(project, "sq0010", "sh0010")


# --- get_thumbnail ---

def test_get_thumbnail_none_when_empty(asset):
    assert get_thumbnail(asset) is None


def test_get_thumbnail_delegates_to_entity(asset):
    img = asset.playblasts_path() / "thumb.png"
    img.write_text("")
    assert get_thumbnail(asset) == img
    assert get_thumbnail(asset) == asset.thumbnail()


def test_get_thumbnail_returns_newest(asset):
    import os
    a = asset.playblasts_path() / "a.png"
    b = asset.playblasts_path() / "b.png"
    a.write_text("")
    b.write_text("")
    os.utime(b, (time.time() + 100, time.time() + 100))
    assert get_thumbnail(asset) == b


# --- playblast_path ---

def test_playblast_path_asset(asset):
    p = playblast_path(asset, "Modeling", "main", 3)
    assert p == asset.playblasts_path() / "ADP_char_hero_Modeling_main_v0003.mp4"


def test_playblast_path_shot(shot):
    p = playblast_path(shot, "Animation", "main", 1)
    assert p == shot.playblasts_path() / "sq0010_sh0010_Animation_main_v0001.mp4"


def test_playblast_path_zero_padding(asset):
    p = playblast_path(asset, "Lookdev", "main", 42)
    assert p.name.endswith("v0042.mp4")
