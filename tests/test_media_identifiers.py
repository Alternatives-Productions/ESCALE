"""Tests for media identifiers and their versions: renders/<identifier>/v0003/."""

import pytest

from escale.core import media
from escale.core.config import Config
from escale.core.entity import Asset, Shot
from escale.core.exceptions import MediaError
from escale.core.project import Project


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


@pytest.fixture
def shot(project):
    return Shot.create(project, "sq0010", "sh0010")


@pytest.fixture
def asset(project):
    return Asset.create(project, "char", "hero")


@pytest.fixture
def movie(tmp_path):
    f = tmp_path / "review.mov"
    f.write_bytes(b"m" * 50)
    return f


# --- the catalog ---

def test_catalog_has_protocol_and_review_identifiers(project):
    cat = media.identifier_catalog(project)
    for name in ("beauty", "char01", "slapComp", "finalComp", "QC", "comp"):
        assert name in cat
    assert cat["beauty"] == "3D" and cat["slapComp"] == "2D" and cat["QC"] == "Review"


def test_valid_identifier_names():
    for good in ("QC", "comp", "slapComp", "char01", "lookdevTT"):
        assert media.is_valid_identifier(good)
    for bad in ("", "1st", "slap comp", "slap_comp", "qc-01"):
        assert not media.is_valid_identifier(bad)


def test_add_identifier_is_saved_per_project(project, shot):
    assert media.add_identifier(project, "turntable") == "turntable"
    assert media.identifier_catalog(project)["turntable"] == media.CUSTOM_FAMILY
    reloaded = Project.load(project.root)
    assert "turntable" in media.custom_identifiers(reloaded)
    assert "turntable" in media.identifier_names(shot)


def test_add_identifier_refuses_bad_or_known(project):
    with pytest.raises(MediaError, match="Invalid"):
        media.add_identifier(project, "slap comp")
    with pytest.raises(MediaError, match="already exists"):
        media.add_identifier(project, "QC")
    with pytest.raises(MediaError, match="already exists"):
        media.add_identifier(project, "qc")          # case-insensitive


def test_create_identifier_makes_the_empty_folder(shot):
    folder = media.create_identifier(shot, "QC")
    assert folder == shot.renders_path() / "QC" and folder.is_dir()
    assert media.list_identifiers(shot) == ["QC"]
    assert media.list_media_versions(shot) == []
    with pytest.raises(MediaError, match="already exists"):
        media.create_identifier(shot, "QC")


def test_identifier_names_includes_disk_only_folders(shot):
    (shot.renders_path() / "handMade").mkdir(parents=True)
    names = media.identifier_names(shot)
    assert names[: len(media.MEDIA_IDENTIFIERS)] == list(media.MEDIA_IDENTIFIERS)
    assert names[-1] == "handMade"


# --- publishing versions ---

def test_publish_versions_up_per_identifier(shot, movie):
    v1 = media.publish_media(shot, "QC", [movie], comment="first", user="a.rourke")
    v2 = media.publish_media(shot, "QC", [movie])
    other = media.publish_media(shot, "comp", [movie])
    assert (v1.version, v2.version, other.version) == (1, 2, 1)
    assert v1.text == "v0001" and v2.path == shot.renders_path() / "QC" / "v0002"
    assert (v2.path / "review.mov").read_bytes() == b"m" * 50
    listed = media.list_media_versions(shot)
    assert [(v.identifier, v.text) for v in listed] == [
        ("QC", "v0001"), ("QC", "v0002"), ("comp", "v0001")]
    assert listed[0].comment == "first" and listed[0].user == "a.rourke"
    meta = Config.get_entity_metadata(shot.renders_path() / "QC")
    assert meta["versions"]["v0001"]["sources"] == ["review.mov"]


def test_publish_keeps_a_sequence_and_folders(shot, tmp_path):
    seq = tmp_path / "frames"
    (seq / "rgba").mkdir(parents=True)
    for f in (1001, 1002, 1003):
        (seq / "rgba" / f"shot_beauty.{f}.exr").write_bytes(b"e")
    v = media.publish_media(shot, "beauty", [seq / "rgba"])
    (item,) = v.items
    assert item.type == "render" and item.frames == (1001, 1003)
    assert item.first.name == "shot_beauty.1001.exr" and item.first.exists()
    assert item.dept == "beauty" and item.version == 1
    assert v.file_count == 3


def test_publish_refuses_unknown_empty_missing_or_clashing(shot, movie, tmp_path):
    with pytest.raises(MediaError, match="Unknown identifier"):
        media.publish_media(shot, "notThere", [movie])
    with pytest.raises(MediaError, match="Nothing"):
        media.publish_media(shot, "QC", [])
    with pytest.raises(MediaError, match="Not found"):
        media.publish_media(shot, "QC", [tmp_path / "ghost.mov"])
    other = tmp_path / "x"
    other.mkdir()
    (other / "review.mov").write_bytes(b"n")
    with pytest.raises(MediaError, match="same name"):
        media.publish_media(shot, "QC", [movie, other / "review.mov"])
    assert media.list_media_versions(shot) == []


def test_publish_into_a_disk_only_identifier(asset, movie):
    media.create_identifier(asset, "handMade")
    v = media.publish_media(asset, "handMade", [movie])
    assert v.identifier == "handMade" and v.version == 1


def test_existing_protocol_render_layout_reads_as_versions(shot):
    # renders/beauty/v0003/ made by a render farm, no sidecar
    d = shot.renders_path() / "beauty" / "v0003"
    d.mkdir(parents=True)
    for f in (1001, 1002):
        (d / f"ADP_sq0010_sh0010_beauty_v0003_rgba.{f}.exr").write_bytes(b"e")
    (v,) = media.list_media_versions(shot)
    assert (v.identifier, v.version, v.comment) == ("beauty", 3, "")
    assert media.next_media_version(shot, "beauty") == 4


# --- loose media ---

def test_loose_media_is_everything_outside_identifier_versions(shot, movie):
    media.publish_media(shot, "QC", [movie])
    shot.playblasts_path().mkdir(parents=True, exist_ok=True)
    (shot.playblasts_path() / "anim_v0003.mp4").write_bytes(b"p")
    (shot.renders_path() / "stray.mov").write_bytes(b"s")
    names = sorted(i.name for i in media.loose_media(shot))
    assert names == ["anim_v0003", "stray"]
