"""Tests for the Library plugin's rules (catalog/library/library.py): the
four levels, what a level lists, importing by copy or by link, frame ranges,
tags. The plugin is not built in: its module is loaded from the catalog."""

import importlib.util
import sys

import pytest

from escale.core.config import Config
from escale.core.entity import Asset, Shot
from escale.core.plugin_store import repo_catalog
from escale.core.project import Project


def _load_library():
    path = repo_catalog() / "library" / "library.py"
    spec = importlib.util.spec_from_file_location("escale_catalog_library", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module          # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


library = _load_library()


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


@pytest.fixture
def outside(tmp_path):
    """Files somewhere else on disk, to import."""
    src = tmp_path / "downloads"
    (src / "scan_rock").mkdir(parents=True)
    for name in ("sunset.hdr", "ref_01.jpg", "notes.pdf", "scan_rock/rock.obj",
                 "scan_rock/rock_diff.png"):
        (src / name).write_text("x" * 10)
    for tile in (1001, 1002, 1003):
        (src / f"ground_diff.{tile}.exr").write_text("t")
    return src


def test_the_four_levels_and_their_folders(project):
    hero = Asset.create(project, "char", "hero")
    shot = Shot.create(project, 10, 20)
    assert library.project_level(project).root == project.root / "04_ressources"
    assert library.sequence_level(project, "sq0010").root == \
        project.shots_root / "sq0010" / "_library"
    assert library.entity_level(shot).root == shot.path / "resources"
    level = library.entity_level(hero)
    assert level.root == hero.textures_path() and level.textures and level.title == "Asset"
    assert [(lv.kind, lv.title) for lv in library.levels_for(project, shot)] == [
        ("entity", "Shot"), ("sequence", "Sequence"), ("project", "Project")]
    assert [lv.kind for lv in library.levels_for(project, hero)] == ["entity", "project"]
    assert [lv.kind for lv in library.levels_for(project)] == ["project"]
    # a sequence's _library is not a shot
    (project.shots_root / "sq0010" / "_library").mkdir()
    assert [s.full_name for s in project.list_shots()] == ["sq0010_sh0020"]


def test_a_renamed_library_folder_is_found(tmp_path):
    project = Project.create(tmp_path / "P", "P", "PPP")
    (project.root / "04_ressources").rename(project.root / "04_Resources")
    assert library.project_root(project) == project.root / "04_Resources"   # not a second folder
    project.config["folders"]["library"] = "library"
    (project.root / "04_Resources").rename(project.root / "library")
    assert library.project_root(project) == project.root / "library"


def test_import_copies_and_remembers_where_from(project, outside):
    level = library.project_level(project)
    done = library.import_items(level, [outside / "sunset.hdr", outside / "ref_01.jpg"],
                                category="HDRI", user="a.rourke", comment="sky pack")
    assert [p.relative_to(level.root).as_posix() for p in done] == [
        "HDRI/sunset.hdr", "HDRI/ref_01.jpg"]
    assert (outside / "sunset.hdr").exists()                       # a copy, not a move
    (category, items), = library.list_library(level)
    assert category == "HDRI" and [i.name for i in items] == ["ref_01.jpg", "sunset.hdr"]
    sunset = items[1]
    assert (sunset.kind, sunset.ext, sunset.user, sunset.comment) == \
        ("hdri", "hdr", "a.rourke", "sky pack")
    assert sunset.source == str(outside / "sunset.hdr") and not sunset.linked
    assert library.categories(level) == ["HDRI"] and library.count(level) == 2


def test_nothing_is_ever_overwritten(project, outside):
    level = library.project_level(project)
    library.import_items(level, [outside / "sunset.hdr"], category="HDRI")
    with pytest.raises(library.LibraryError, match="Already in this category"):
        library.import_items(level, [outside / "sunset.hdr", outside / "notes.pdf"],
                             category="HDRI")
    assert not (level.root / "HDRI" / "notes.pdf").exists()        # nothing half-done
    with pytest.raises(library.LibraryError, match="Not found"):
        library.import_items(level, [outside / "nope.png"])
    with pytest.raises(library.LibraryError, match="Nothing to import"):
        library.import_items(level, [])
    for bad in ("../up", "v0003", "bad:name"):
        with pytest.raises(library.LibraryError):
            library.import_items(level, [outside / "notes.pdf"], category=bad)


def test_frames_and_tiles_are_one_line_and_a_folder_is_a_category(project, outside):
    shot = Shot.create(project, 10, 10)
    level = library.entity_level(shot)
    tiles = sorted(outside.glob("ground_diff.*.exr"))
    library.import_items(level, tiles + [outside / "scan_rock"], category="scans")
    found = dict(library.list_library(level))
    assert sorted(found) == ["scans", "scans/scan_rock"]
    (ground,) = found["scans"]
    assert (ground.name, ground.kind, ground.count, ground.frames) == \
        ("ground_diff.<UDIM>.exr", "sequence", 3, (1001, 1003))
    assert len(ground.files) == 3 and ground.first.name == "ground_diff.1001.exr"
    assert [i.name for i in found["scans/scan_rock"]] == ["rock.obj", "rock_diff.png"]
    meta = Config.get_entity_metadata(level.root / "scans" / "scan_rock")
    assert meta["imported_from"]["source"] == str(outside / "scan_rock")


def test_a_link_copies_nothing(project, outside):
    level = library.sequence_level(project, "sq0010")
    library.import_items(level, [outside / "scan_rock", outside / "notes.pdf"],
                         category="refs", link=True, user="a.rourke")
    assert [p.name for p in (level.root / "refs").iterdir()] == [".escale.yaml"]
    (category, items), = library.list_library(level)
    by_name = {i.name: i for i in items}
    assert by_name["scan_rock"].linked and by_name["scan_rock"].count == 2
    assert by_name["scan_rock"].path == outside / "scan_rock" and not by_name["scan_rock"].missing
    (outside / "notes.pdf").unlink()                               # the source went away
    notes = {i.name: i for i in dict(library.list_library(level))["refs"]}["notes.pdf"]
    assert notes.missing and notes.first is None
    assert library.remove_link(level, "refs", "notes.pdf")
    assert not library.remove_link(level, "refs", "notes.pdf")
    assert [i.name for i in dict(library.list_library(level))["refs"]] == ["scan_rock"]


def test_an_asset_shows_its_texture_sets_then_its_resources(project, outside):
    hero = Asset.create(project, "char", "hero")
    for version in ("v0001", "v0002"):
        folder = hero.textures_path() / version
        folder.mkdir(parents=True)
        (folder / "ADP_char_hero_4K_DIFF_sRGB.1001.tif").write_text("t")
    level = library.entity_level(hero)
    library.import_items(level, [outside / "ref_01.jpg"], category="references")
    library.import_items(level, [outside / "notes.pdf"])           # loose, at the root
    listed = library.list_library(level)
    assert [c for c, _i in listed] == [library.TEXTURE_SETS, "", "references"]
    sets = listed[0][1]
    assert [i.name for i in sets] == ["v0002", "v0001"] and sets[0].kind == "texture_set"
    assert library.categories(level) == ["references"]             # v#### is not a category
    assert library.texture_summary(hero, sets[0])                  # readable, never raises
    # the PUBLISH tag of the Export page shows on the set; the note it is
    # kept in is not taken for a resource of the set
    from escale.core import textures

    assert [i.published for i in sets] == [False, False]
    textures.set_published(hero, 1, user="ann")
    sets = library.list_library(level)[0][1]
    assert [(i.name, i.published, i.count) for i in sets] == [("v0002", False, 1),
                                                              ("v0001", True, 1)]


def test_empty_categories_show_and_can_be_made(project):
    level = library.project_level(project)
    library.create_category(level, "HDRI")
    library.create_category(level, "refs/set")
    assert [c for c, _i in library.list_library(level)] == ["HDRI", "refs", "refs/set"]
    with pytest.raises(library.LibraryError, match="already exists"):
        library.create_category(level, "HDRI")
    assert library.list_library(library.sequence_level(project, "sq0090")) == []   # no folder yet


def test_frame_ranges_are_read_and_told_from_tiles(project, tmp_path):
    shot = Shot.create(project, 20, 10)
    level = library.entity_level(shot)
    plates = level.root / "plates"
    plates.mkdir(parents=True)
    for frame in list(range(1001, 1041)) + [1043, 1044]:          # 40 frames, then a hole
        (plates / f"plate_bg.{frame}.exr").write_text("f")
    for tile in (1001, 1002, 1011):                               # a short run: UDIM tiles
        (plates / f"ground_diff.{tile}.tif").write_text("t")
    for frame in (1, 2, 3):                                       # underscore + padding
        (plates / f"anim_{frame:04d}.png").write_text("p")
    (plates / "ref_01.jpg").write_text("r")                       # two digits: not a range
    (plates / "ref_02.jpg").write_text("r")
    items = {i.name: i for i in dict(library.list_library(level))["plates"]}
    plate = items["plate_bg.####.exr"]
    assert (plate.kind, plate.frames, plate.count, plate.udim) == \
        ("sequence", (1001, 1044), 42, False)
    assert plate.missing_frames == 2
    assert library.frames_text(plate) == "1001–1044 · 42 frames · 2 missing"
    assert plate.preview.name == "plate_bg.1022.exr"              # a middle frame, not the first
    samples = library.frame_samples(plate, 8)
    assert len(samples) == 8 and samples[0].name == "plate_bg.1001.exr" \
        and samples[-1].name == "plate_bg.1044.exr"
    tiles = items["ground_diff.<UDIM>.tif"]
    assert tiles.udim and library.frames_text(tiles) == "1001–1011 · 3 tiles"
    assert items["anim_####.png"].frames == (1, 3) and not items["anim_####.png"].udim
    assert "ref_01.jpg" in items and "ref_02.jpg" in items
    # in an asset's textures folder a run from 1001 is always tiles, however long
    hero = Asset.create(project, "char", "hero")
    folder = hero.textures_path() / "scan"
    folder.mkdir(parents=True)
    for tile in range(1001, 1031):
        (folder / f"skin_disp.{tile}.exr").write_text("t")
    (skin,) = dict(library.list_library(library.entity_level(hero)))["scan"]
    assert skin.udim and skin.name == "skin_disp.<UDIM>.exr"


def test_tags_and_notes_are_kept_beside_the_files(project, outside):
    level = library.project_level(project)
    library.import_items(level, [outside / "sunset.hdr", outside / "ref_01.jpg"],
                         category="HDRI", comment="from the shoot")

    def item(name):
        return next(i for i in dict(library.list_library(level))["HDRI"] if i.name == name)

    assert item("sunset.hdr").tags == ()
    assert library.set_tags(level, item("sunset.hdr"), ["sky", " golden  hour ", "Sky"]) == \
        ("sky", "golden hour")                                     # tidied, no double
    library.add_tags(level, item("ref_01.jpg"), ["sky"])
    assert item("sunset.hdr").tags == ("sky", "golden hour")
    assert library.all_tags(level) == {"sky": 2, "golden hour": 1}
    assert library.remove_tag(level, item("sunset.hdr"), "SKY") == ("golden hour",)
    library.set_tags(level, item("sunset.hdr"), [])
    assert item("sunset.hdr").tags == () and library.all_tags(level) == {"sky": 1}
    assert library.split_tags("sky, sunset; warm ,sky") == ["sky", "sunset", "warm"]
    for bad in ("a/b", ""):
        with pytest.raises(library.LibraryError):
            library.clean_tag(bad)
    assert item("sunset.hdr").comment == "from the shoot"
    library.set_note(level, item("sunset.hdr"), "use for sq0010")
    assert item("sunset.hdr").comment == "use for sq0010"
    hero = Asset.create(project, "char", "hero")                   # a texture set can be tagged too
    (hero.textures_path() / "v0001").mkdir(parents=True)
    (hero.textures_path() / "v0001" / "ADP_char_hero_4K_DIFF_sRGB.1001.tif").write_text("t")
    asset_level = library.entity_level(hero)
    (texture_set,) = dict(library.list_library(asset_level))[library.TEXTURE_SETS]
    library.set_tags(asset_level, texture_set, ["approved"])
    assert dict(library.list_library(asset_level))[library.TEXTURE_SETS][0].tags == ("approved",)


def test_udim_tiles_are_laid_out_as_in_the_uv_space(project, tmp_path):
    level = library.project_level(project)
    src = tmp_path / "tiles"
    src.mkdir()
    for tile in (1001, 1002, 1011):
        (src / f"ground_diff.{tile}.tif").write_text("t")
    for u, v in ((1, 1), (2, 1), (1, 2), (2, 2)):                 # Mudbox: from 1
        (src / f"rock_u{u}_v{v}.exr").write_text("t")
    for u, v in ((0, 0), (1, 0)):                                 # ZBrush: from 0
        (src / f"moss_u{u}_v{v}.exr").write_text("t")
    library.import_items(level, sorted(src.iterdir()), category="scans")
    items = {i.name: i for _c, group in library.list_library(level) for i in group}

    ground = items["ground_diff.<UDIM>.tif"]
    assert ground.numbers == (1001, 1002, 1011)
    tiles = library.tile_map(ground)
    assert (tiles.columns, tiles.rows) == (2, 2)
    assert tiles.grid() == [[1011, 1012], [1001, 1002]]           # top row first: V goes up
    assert tiles.empty == (1012,) and library.tiles_text(tiles) == "2 × 2 · 1012 empty"
    assert tiles.tiles[1011].name == "ground_diff.1011.tif"
    assert len(library.frame_samples(ground, 2)) == 3             # a tile is never skipped

    rock = items["rock_<UVTILE>.exr"]
    assert rock.udim and rock.numbers == (1001, 1002, 1011, 1012) and rock.frames == (1001, 1012)
    assert library.tiles_text(library.tile_map(rock)) == "2 × 2"
    assert items["moss_<UVTILE>.exr"].numbers == (1001, 1002)     # counted from 0, same tiles
    assert library.tile_uv(1001) == (0, 0) and library.tile_uv(1013) == (2, 1)
    assert library.tile_number(2, 1) == 1013
    # frames are not tiles: no map
    assert library.tile_map(library.LibraryItem("a.####.exr", "sequence", "", src)) is None


def test_a_texture_set_says_which_map_lacks_a_tile(project):
    hero = Asset.create(project, "char", "hero")
    folder = hero.textures_path() / "v0001"
    folder.mkdir(parents=True)
    stem = f"{project.abbreviation}_char_hero_4K"
    for token, cs, tiles in (("DIFF", "ACEScg", (1001, 1002, 1011)),
                             ("SPCR", "raw", (1001, 1011))):
        for tile in tiles:
            (folder / f"{stem}_{token}_{cs}.{tile}.tif").write_text("t")
    level = library.entity_level(hero)
    sets = [i for _c, group in library.list_library(level) for i in group
            if i.kind == "texture_set"]
    rows, tiles = library.texture_tiles(hero, sets[0])
    by = {r.token: r for r in rows}
    assert by["DIFF"].udims == (1001, 1002, 1011) and by["DIFF"].missing == ()
    assert by["SPCR"].missing == (1002,)
    assert tiles.partial == {1002: ("SPCR",)} and tiles.empty == (1012,)
    assert tiles.tiles[1002].name.endswith("DIFF_ACEScg.1002.tif")
    lines = library.texture_summary(hero, sets[0])
    assert any("SPCR" in line and "missing 1002" in line for line in lines)
    # a single tile in the textures folder is still a tile set
    (hero.textures_path() / "detail.1001.exr").write_text("t")
    loose = {i.name: i for _c, group in library.list_library(level) for i in group}
    assert loose["detail.<UDIM>.exr"].udim and loose["detail.<UDIM>.exr"].numbers == (1001,)


def test_a_texture_set_shows_the_files_the_rule_does_not_name(project, tmp_path):
    hero = Asset.create(project, "char", "hero")
    folder = hero.textures_path() / "v0001"
    folder.mkdir(parents=True)
    good = f"{hero.full_name}_4K_DIFF_ACEScg"
    for name in (f"{good}.1001.tif", "_4K_DIFF2_ACEScg.1002.tif", "_4K_DIFF2_ACEScg.1003.tif",
                 "hero_Roughness.1001.tif", "reference.png"):
        (folder / name).write_text("t")
    level = library.entity_level(hero)
    listed = library.list_library(level)
    assert [c for c, _i in listed] == [library.TEXTURE_SETS, "v0001"]     # right under the sets
    assert library.is_set_name("v0001") and not library.is_set_name("references")
    assert listed[0][1][0].strays == 3                                    # said on the set
    strays = {i.name: i for i in listed[1][1]}
    assert set(strays) == {"_4K_DIFF2_ACEScg.<UDIM>.tif", "hero_Roughness.<UDIM>.tif",
                           "reference.png"}
    diff2 = strays["_4K_DIFF2_ACEScg.<UDIM>.tif"]
    assert diff2.udim and diff2.numbers == (1002, 1003) and diff2.stray.proposed == \
        f"{good}.<UDIM>.tif"
    assert library.tile_map(diff2).numbers == [1002, 1003]                # read like any UDIM
    library.set_tags(level, diff2, ["skin"])                              # it can be tagged meanwhile

    # the proposed name: the missing tiles join the map
    done = library.rename_to_rule(level, diff2, user="tester")
    assert [new.name for _o, new in done] == [f"{good}.1002.tif", f"{good}.1003.tif"]
    # the user completes what the name does not say
    with pytest.raises(library.LibraryError, match="resolution"):
        library.rename_to_rule(level, strays["hero_Roughness.<UDIM>.tif"])
    library.rename_to_rule(level, strays["hero_Roughness.<UDIM>.tif"], resolution="2K")
    assert (folder / f"{hero.full_name}_2K_SPCR_raw.1001.tif").exists()
    # what is not a texture goes to a category
    with pytest.raises(library.LibraryError, match="not a texture format"):
        library.rename_to_rule(level, strays["reference.png"], "DIFF", "4K")
    with pytest.raises(library.LibraryError, match="texture-set version"):
        library.move_item(level, strays["reference.png"], "v0002")
    moved = library.move_item(level, strays["reference.png"], "references/skin")
    assert moved == [hero.textures_path() / "references" / "skin" / "reference.png"]
    listed = library.list_library(level)
    assert [c for c, _i in listed] == [library.TEXTURE_SETS, "references", "references/skin"]
    assert listed[0][1][0].strays == 0
    rows, _tiles = library.texture_tiles(hero, listed[0][1][0])
    assert {r.token: r.udims for r in rows} == {"DIFF": (1001, 1002, 1003), "SPCR": (1001,)}


def test_moving_a_resource_keeps_its_tags_and_never_overwrites(project, outside):
    level = library.project_level(project)
    library.import_items(level, [outside / "ref_01.jpg"], category="inbox")
    library.import_items(level, [outside / "ref_01.jpg"], category="references")
    item = dict(library.list_library(level))["inbox"][0]
    library.set_tags(level, item, ["hero"])
    with pytest.raises(library.LibraryError, match="Already in references"):
        library.move_item(level, item, "references")
    library.move_item(level, item, "refs/armor")
    there = dict(library.list_library(level))["refs/armor"][0]
    assert there.name == "ref_01.jpg" and there.tags == ("hero",)
    assert dict(library.list_library(level))["inbox"] == []
