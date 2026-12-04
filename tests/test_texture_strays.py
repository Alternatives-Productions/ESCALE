"""Texture files outside the naming rule (core/textures.py): found in a set,
read as well as a name allows, renamed to the convention without ever
overwriting."""

import pytest

from escale.core import textures
from escale.core.config import Config
from escale.core.entity import Asset
from escale.core.project import Project


@pytest.fixture
def hero(tmp_path):
    project = Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")
    asset = Asset.create(project, "char", "spaceMarine")
    folder = asset.textures_path() / "v0001"
    folder.mkdir(parents=True)
    return asset, folder


def _touch(folder, *names):
    for name in names:
        (folder / name).write_text("t")


def test_guess_reads_what_a_name_says():
    g = textures.guess_texture("_4K_DIFF2_ACEScg.1002.tif")
    assert (g.resolution, g.texture_type, g.said_type, g.color_space, g.udim, g.extension) == \
        ("4K", "DIFF", "DIFF2", "ACEScg", 1002, ".tif")
    # other softwares' words, pixel sizes, a tile written u_v
    g = textures.guess_texture("spaceMarine_BaseColor_4096.1001.exr")
    assert (g.resolution, g.texture_type, g.said_type, g.udim) == ("4K", "DIFF", "BaseColor", 1001)
    g = textures.guess_texture("marine_Specular_Roughness_2k_raw_u2_v1.tif")
    assert (g.resolution, g.texture_type, g.color_space, g.udim) == ("2K", "SPCR", "raw", 1002)
    assert textures.guess_texture("x_Normal.tif").texture_type == "NRM"
    assert textures.guess_texture("x_4K_ISO_eyes_raw.1001.tif").texture_type == "ISO_eyes"
    # read from the right: the asset's own name is not a map
    g = textures.guess_texture("ADP_prop_metalCrate_4K_Height_raw.tif", "ADP_prop_metalCrate")
    assert g.texture_type == "DISP"
    # nothing to read: nothing invented
    g = textures.guess_texture("ADP_char_spaceMarine_4K.1001.tif", "ADP_char_spaceMarine")
    assert (g.resolution, g.texture_type, g.said_type) == ("4K", "", "")
    assert textures.guess_texture("x_4K_WTF_raw.tif").said_type == "WTF"


def test_a_set_lists_what_the_array_skips(hero):
    asset, folder = hero
    good = "ADP_char_spaceMarine_4K_DIFF_ACEScg"
    _touch(folder, f"{good}.1001.tif", "_4K_DIFF2_ACEScg.1002.tif", "_4K_DIFF2_ACEScg.1003.tif",
           "spaceMarine_Roughness.1001.tif", "ADP_char_other_4K_NRM_raw.1001.tif",
           "reference.png", ".hidden")
    strays = {s.name: s for s in textures.stray_textures(asset, "v0001")}
    assert set(strays) == {"_4K_DIFF2_ACEScg.<UDIM>.tif", "spaceMarine_Roughness.<UDIM>.tif",
                           "ADP_char_other_4K_NRM_raw.<UDIM>.tif", "reference.png"}
    diff2 = strays["_4K_DIFF2_ACEScg.<UDIM>.tif"]
    assert diff2.udims == (1002, 1003) and len(diff2.files) == 2
    assert diff2.reason == ("does not start with ADP_char_spaceMarine · "
                            "DIFF2 is not a texture type (closest: DIFF)")
    assert diff2.proposed == f"{good}.<UDIM>.tif"
    rough = strays["spaceMarine_Roughness.<UDIM>.tif"]
    assert "no resolution" in rough.reason and rough.proposed == ""       # a part is missing
    assert textures.propose_name(asset, rough, resolution="2K") == \
        "ADP_char_spaceMarine_2K_SPCR_raw.<UDIM>.tif"                     # a data map: raw
    assert strays["ADP_char_other_4K_NRM_raw.<UDIM>.tif"].reason == \
        "named for ADP_char_other, not for ADP_char_spaceMarine"
    png = strays["reference.png"]
    assert not png.renamable and ".png is not a texture format" in png.reason and png.proposed == ""
    # a clean set has none; the array itself is unchanged
    assert list(textures.texture_array(asset, "v0001").maps) == ["DIFF"]
    for f in list(folder.iterdir()):
        if not f.name.startswith(good):
            f.unlink()
    assert textures.stray_textures(asset, "v0001") == []


def test_rename_puts_a_map_in_the_convention(hero):
    asset, folder = hero
    _touch(folder, "ADP_char_spaceMarine_4K_DIFF_ACEScg.1001.tif",
           "_4K_DIFF2_ACEScg.1002.tif", "_4K_DIFF2_ACEScg.1003.tif")
    stray = textures.stray_textures(asset, "v0001")[0]
    done = textures.rename_stray(asset, stray, user="tester")       # as proposed: the missing tiles
    assert [new.name for _old, new in done] == [
        "ADP_char_spaceMarine_4K_DIFF_ACEScg.1002.tif", "ADP_char_spaceMarine_4K_DIFF_ACEScg.1003.tif"]
    assert textures.texture_array(asset, "v0001")["DIFF"].udims == (1001, 1002, 1003)
    assert textures.stray_textures(asset, "v0001") == []
    note = Config.get_entity_metadata(folder)[textures.RENAMED_KEY]
    assert note["ADP_char_spaceMarine_4K_DIFF_ACEScg.1002.tif"]["from"] == "_4K_DIFF2_ACEScg.1002.tif"
    assert note["ADP_char_spaceMarine_4K_DIFF_ACEScg.1002.tif"]["user"] == "tester"


def test_rename_never_overwrites_and_can_be_told_the_map(hero):
    asset, folder = hero
    _touch(folder, "ADP_char_spaceMarine_4K_DIFF_ACEScg.1001.tif", "_4K_DIFF2_ACEScg.1001.tif",
           "marine_rough.1001.tif", "ADP_char_spaceMarine_4K_NRM_raw.1001.exr", "nrm_4K.1001.tif")
    strays = {s.name: s for s in textures.stray_textures(asset, "v0001")}
    with pytest.raises(textures.TextureError, match="Already there"):
        textures.rename_stray(asset, strays["_4K_DIFF2_ACEScg.<UDIM>.tif"])
    assert (folder / "_4K_DIFF2_ACEScg.1001.tif").exists()             # nothing moved
    # the user says what it is: a mask
    done = textures.rename_stray(asset, strays["_4K_DIFF2_ACEScg.<UDIM>.tif"], "ISO_dirt",
                                 color_space="raw")
    assert done[0][1].name == "ADP_char_spaceMarine_4K_ISO_dirt_raw.1001.tif"
    with pytest.raises(textures.TextureError, match="resolution must be like 4K"):
        textures.rename_stray(asset, strays["marine_rough.<UDIM>.tif"])
    textures.rename_stray(asset, strays["marine_rough.<UDIM>.tif"], resolution="2k")
    assert (folder / "ADP_char_spaceMarine_2K_SPCR_raw.1001.tif").exists()
    # the same map already there in another format: refused, not doubled
    with pytest.raises(textures.TextureError, match="NRM 4K is already in this set as raw.exr"):
        textures.rename_stray(asset, strays["nrm_4K.<UDIM>.tif"])
    with pytest.raises(textures.TextureError, match="not a texture type"):
        textures.rename_stray(asset, strays["nrm_4K.<UDIM>.tif"], "DIFF2")
    assert textures.texture_filename(asset, "4K", "DIFF", "ACEScg", None, ".exr") == \
        "ADP_char_spaceMarine_4K_DIFF_ACEScg.exr"


def test_nothing_of_a_set_disappears(hero):
    """Every file under a set is either a map of the array or listed as a
    stray — sub-folders included; only what the system leaves is ignored."""
    asset, folder = hero
    good = "ADP_char_spaceMarine_4K_DIFF_ACEScg"
    (folder / "wip").mkdir()
    (folder / ".cache").mkdir()
    _touch(folder, f"{good}.1001.tif", "spaceMarine_4K_DIFF3_ACEScg.1001.tif", "Thumbs.db",
           "desktop.ini", "wip/ADP_char_spaceMarine_4K_NRM_raw.1001.tif", "wip/notes.txt",
           ".cache/x.tif")
    strays = {s.name: s for s in textures.stray_textures(asset, "v0001")}
    assert set(strays) == {"spaceMarine_4K_DIFF3_ACEScg.<UDIM>.tif",
                           "wip/ADP_char_spaceMarine_4K_NRM_raw.<UDIM>.tif", "wip/notes.txt"}
    diff3 = strays["spaceMarine_4K_DIFF3_ACEScg.<UDIM>.tif"]
    assert "DIFF3 is not a texture type (closest: DIFF)" in diff3.reason
    deep = strays["wip/ADP_char_spaceMarine_4K_NRM_raw.<UDIM>.tif"]
    assert deep.reason == "in the sub-folder wip (a set's textures sit directly in v0001)"
    assert "in the sub-folder wip" in strays["wip/notes.txt"].reason
    assert textures.is_junk("Thumbs.db") and textures.is_junk(".DS_Store") \
        and not textures.is_junk("thumbs.tif")
    # renaming the well-named one brings it up into the set, where the array reads it
    done = textures.rename_stray(asset, deep)
    assert done[0][1] == folder / "ADP_char_spaceMarine_4K_NRM_raw.1001.tif"
    assert list(textures.texture_array(asset, "v0001").maps) == ["DIFF", "NRM"]


def test_a_project_can_add_its_own_map(hero):
    """DIFF2 is not in the convention: once added to the project, the rule
    reads it everywhere — the array, the guess, the rename."""
    asset, folder = hero
    project = asset.project
    good = "ADP_char_spaceMarine_4K_DIFF_ACEScg"
    _touch(folder, f"{good}.1001.tif", "_4K_DIFF2_ACEScg.1001.tif")
    stray = textures.stray_textures(asset, "v0001")[0]
    assert stray.guess.texture_type == "DIFF"                       # before: only the closest
    with pytest.raises(textures.TextureError, match="not a texture type"):
        textures.rename_stray(asset, stray, "DIFF2")

    for bad in ("diff2", "D", "2DIFF", "DIFF_2", "TOOLONGNAME", "ISOX"):
        with pytest.raises(textures.TextureError, match="cannot be a map name"):
            textures.add_texture_type(project, bad)
    assert textures.add_texture_type(project, "DIFF") is False      # the convention's own: nothing to add
    assert textures.add_texture_type(project, "DIFF2", "second base color") is True
    assert textures.add_texture_type(project, "DIFF2") is False     # once
    assert textures.project_texture_types(Project.load(project.root)) == \
        {"DIFF2": "second base color"}                              # saved with the project
    assert list(textures.texture_types(asset))[-1] == "DIFF2" and "DIFF" in textures.texture_types(asset)

    stray = textures.stray_textures(asset, "v0001")[0]
    assert (stray.guess.texture_type, stray.guess.said_type) == ("DIFF2", "DIFF2")   # read exactly now
    assert stray.reason == "does not start with ADP_char_spaceMarine"
    assert stray.proposed == "ADP_char_spaceMarine_4K_DIFF2_ACEScg.<UDIM>.tif"       # a colour map
    textures.rename_stray(asset, stray)
    assert textures.stray_textures(asset, "v0001") == []
    assert list(textures.texture_array(asset, "v0001").maps) == ["DIFF", "DIFF2"]    # own maps come last
    # another project does not know it
    from escale.core import naming
    assert naming.is_texture_type("DIFF2", ["DIFF2"]) and not naming.is_texture_type("DIFF2")
    with pytest.raises(naming.NamingError, match="Unknown texture type"):
        naming.parse_texture_name("ADP_char_spaceMarine_4K_DIFF2_ACEScg.1001.tif")
    assert naming.is_custom_texture_type("DIRT") and not naming.is_custom_texture_type("DIFF")
