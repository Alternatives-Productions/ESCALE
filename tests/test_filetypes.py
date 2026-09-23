"""Tests for DCC file-type detection (escale.core.filetypes)."""

from escale.core import filetypes


def test_detects_every_requested_dcc():
    expect = {
        "scene.blend": "Blender", "rig.ma": "Maya", "rig.MB": "Maya",
        "fx.hip": "Houdini", "fx.hipnc": "Houdini", "tool.hdanc": "Houdini",
        "paint.mri": "Mari", "tex.spp": "Substance Painter",
        "mat.sbs": "Substance Designer", "mat.sbsar": "Substance Designer",
        "comp.psd": "Photoshop", "comp.psb": "Photoshop",
        "mat.imat": "InstaMAT", "comp.nk": "Nuke", "comp.nknc": "Nuke",
        "grade.drp": "DaVinci Resolve", "scene.max": "3ds Max",
    }
    for name, label in expect.items():
        kind = filetypes.detect(name)
        assert kind.label == label, name
        assert kind.known


def test_only_the_studio_software_is_known():
    for name in ("notes.txt", "cache.bgeo.sc", "scan.ztl", "render.exr", "clip.mov",
                 "geo.usd", "geo.abc", "README"):
        kind = filetypes.detect(name)
        assert kind.id == "other" and not kind.known, name
    assert filetypes.detect("README").extension == ""
    assert filetypes.label("blender") == "Blender"
    assert filetypes.label("nope") == "Other"
    assert list(filetypes.DCC_TYPES) == [
        "houdini", "maya", "blender", "max", "mari", "painter", "designer",
        "instamat", "photoshop", "nuke", "resolve"]


def test_table_has_no_duplicate_extensions():
    seen = {}
    for dcc, (_label, exts) in filetypes.DCC_TYPES.items():
        for ext in exts:
            assert ext not in seen, f"{ext} in both {seen.get(ext)} and {dcc}"
            seen[ext] = dcc
