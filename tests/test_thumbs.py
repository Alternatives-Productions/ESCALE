"""Tests for media previews: cache, tool choice, fallbacks (fake tools)."""

import os
import stat

import pytest

from escale.core import thumbs


@pytest.fixture
def env(tmp_path, monkeypatch):
    """An isolated cache and a PATH holding only our fake tools."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    monkeypatch.setenv("ESCALE_THUMB_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("PATH", str(bindir))
    return bindir


def _tool(bindir, name, body):
    f = bindir / name
    f.write_text("#!/bin/sh\n" + body)
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    return f


# the fake ffmpeg writes "thumb" to its last argument and counts its calls
_FAKE_FFMPEG = 'for a; do out="$a"; done\necho call >> "${0%/*}/calls"\nprintf thumb > "$out"\n'


def test_plain_images_are_their_own_preview(tmp_path):
    png = tmp_path / "still.png"
    png.write_bytes(b"p")
    assert thumbs.media_thumbnail(png) == png
    assert thumbs.cached_thumbnail(png) == png


def test_movie_is_converted_once_then_cached(env, tmp_path):
    _tool(env, "ffmpeg", _FAKE_FFMPEG)
    mov = tmp_path / "qc.mov"
    mov.write_bytes(b"m")
    assert thumbs.cached_thumbnail(mov) is None             # never converts
    out = thumbs.media_thumbnail(mov)
    assert out is not None and out.read_text() == "thumb"
    assert out.parent == tmp_path / "cache"
    assert thumbs.media_thumbnail(mov) == out
    assert thumbs.cached_thumbnail(mov) == out
    assert (env / "calls").read_text().count("call") == 1


def test_a_changed_file_gets_a_new_preview(env, tmp_path):
    _tool(env, "ffmpeg", _FAKE_FFMPEG)
    mov = tmp_path / "qc.mov"
    mov.write_bytes(b"m")
    first = thumbs.media_thumbnail(mov)
    mov.write_bytes(b"longer content")
    os.utime(mov, (1, 1))
    assert thumbs.media_thumbnail(mov) != first


def test_no_tool_means_no_preview(env, tmp_path):
    exr = tmp_path / "beauty.1001.exr"
    exr.write_bytes(b"e")
    assert thumbs.available_tool() is None
    assert thumbs.media_thumbnail(exr) is None


def test_a_failing_tool_leaves_no_cache(env, tmp_path):
    _tool(env, "ffmpeg", "exit 1\n")
    mov = tmp_path / "broken.mov"
    mov.write_bytes(b"m")
    assert thumbs.media_thumbnail(mov) is None
    assert not list((tmp_path / "cache").glob("*.jpg"))


def test_oiiotool_for_exr_but_not_movies(env, tmp_path):
    _tool(env, "oiiotool", _FAKE_FFMPEG)
    exr = tmp_path / "beauty.1001.exr"
    exr.write_bytes(b"e")
    mov = tmp_path / "qc.mov"
    mov.write_bytes(b"m")
    assert thumbs.media_thumbnail(exr) is not None
    assert thumbs.media_thumbnail(mov) is None


def test_exr_asks_ffmpeg_for_srgb():
    from pathlib import Path
    cmd = thumbs._ffmpeg_cmd(Path("a.1001.exr"), Path("o.jpg"))
    assert "-apply_trc" in cmd and "iec61966_2_1" in cmd
    assert "-ss" in thumbs._ffmpeg_cmd(Path("a.mov"), Path("o.jpg"))


def test_missing_file(tmp_path):
    assert thumbs.media_thumbnail(tmp_path / "ghost.mov") is None
