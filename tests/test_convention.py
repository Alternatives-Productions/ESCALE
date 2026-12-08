"""The naming convention of a project (escale/core/convention.py): THE
PROTOCOL's names by default, what a project may change, and the three
rules that keep a change safe — a name written must be a name read back,
names are chosen once, nothing already saved is lost."""

import re

import pytest

from escale.core import convention, naming, textures
from escale.core.convention import Convention, ConventionError
from escale.core.entity import Asset, Shot
from escale.core.exceptions import NamingError
from escale.core.project import Project
from escale.core.versioning import get_next_version, list_files, list_versions, save_version


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


# -- by default: THE PROTOCOL, to the letter ----------------------------------------

def test_nothing_changed_is_the_protocol(project):
    conv = project.convention
    assert conv.is_protocol and convention.CONFIG_KEY not in project.config
    assert conv.asset_name("char", "spaceMarine") == "ADP_char_spaceMarine"
    assert conv.asset_name("prop", "gun", {"lod": 1, "geo": "B"}) == "ADP_prop_gun_1B"
    assert conv.parse_asset("ADP_prop_gun_1B") == naming.parse_asset_name("ADP_prop_gun_1B")
    assert conv.shot_name(10, 20) == "sq0010_sh0020" and conv.shot_words() == "sq####_sh####"
    assert conv.parse_shot("sq0010_sh0020") == {"sequence": 10, "shot": 20}
    assert conv.scene_filename("ADP_char_spaceMarine", "Modeling", "main",
                               naming.Version(2, 1), ".hip") == \
        "ADP_char_spaceMarine_modeling_main_v02.001.hip"
    assert conv.export_stem("ADP_char_spaceMarine", "usdModeling") == \
        "ADP_char_spaceMarine_usdModeling"
    assert conv.examples()["scene"] == "ADP_char_spaceMarine_modeling_main_v02.001.hip"
    assert convention.human(conv.asset_template) == "XXX_category_assetName[_LODGeo]"
    assert conv.scene_words() == "entityName_department_task_vMM.mmm.ext"
    assert project.convention is conv                      # kept until something changes
    with pytest.raises(NamingError, match="camelCase"):
        conv.asset_name("char", "Space Marine")
    with pytest.raises(NamingError, match="Invalid asset category"):
        conv.asset_name("vehicle", "tank")


def test_patterns_are_cut_into_words():
    parts = convention.tokenize("$PROJECT_ABBR-$NAME[_$VARIANT]", convention.ASSET_TOKENS)
    assert parts == [("tok", "PROJECT_ABBR"), ("lit", "-"), ("tok", "NAME"),
                     ("opt", [("lit", "_"), ("tok", "VARIANT")])]
    assert convention.render(parts, {"PROJECT_ABBR": "ADP", "NAME": "gun"}) == "ADP-gun"
    assert convention.render(parts, {"PROJECT_ABBR": "ADP", "NAME": "gun",
                                     "VARIANT": "1B"}) == "ADP-gun_1B"
    for bad, why in (("$ASSET_$NAME", "not a word"), ("$NAME[_$VARIANT", "never closed"),
                     ("$NAME]", "no \\["), ("$NAME [$VARIANT]", "letters, digits"),
                     ("$NAME/$CATEGORY", "letters, digits")):
        with pytest.raises(ConventionError, match=why):
            convention.tokenize(bad, convention.ASSET_TOKENS)


# -- what a project changes -------------------------------------------------------------

def test_a_changed_asset_pattern_changes_what_is_written_and_read(project):
    changed = convention.save(project, {"asset": {"template": "$CATEGORY-$NAME[-$VARIANT]"}})
    assert list(changed) == ["asset"]
    assert project.config[convention.CONFIG_KEY] == {
        "asset": {"template": "$CATEGORY-$NAME[-$VARIANT]"}}      # only what differs
    reopened = Project.load(project.root)
    hero = Asset.create(reopened, "char", "spaceMarine")
    assert hero.full_name == "char-spaceMarine" and hero.path.name == "char-spaceMarine"
    gun = Asset.create(reopened, "prop", "gun", {"lod": 1, "geo": "B"})
    assert gun.full_name == "prop-gun-1B"
    found = {a.full_name: a for a in reopened.list_assets()}
    assert set(found) == {"char-spaceMarine", "prop-gun-1B"}
    assert found["prop-gun-1B"].variant == {"lod": 1, "geo": "B"}
    assert Asset.from_path(reopened, hero.path).name == "spaceMarine"
    # a folder named like an asset of THIS project cannot be a sub-folder
    with pytest.raises(NamingError, match="reads as an asset name"):
        Asset.create(reopened, "char", "soldier", subfolder="char-crowd")


def test_free_names(project):
    convention.save(project, {"names": {"case": "free"}})
    hero = Asset.create(project, "char", "SpaceMarine")
    assert hero.full_name == "ADP_char_SpaceMarine"
    assert [a.name for a in project.list_assets()] == ["SpaceMarine"]
    hero.create_department("Modeling")
    hero.create_task("Modeling", "Review")
    with pytest.raises(NamingError, match="letters and digits"):
        hero.create_task("Modeling", "re view")
    # back to camelCase is refused while a name would no longer be read
    with pytest.raises(ConventionError, match="not camelCase"):
        convention.save(project, {"names": {"case": "camel"}})


def test_shots_named_another_way(project):
    convention.save(project, {"shot": {"sequence_prefix": "seq", "shot_prefix": "s",
                                       "padding": 3, "separator": "-", "step": 5}})
    conv = project.convention
    assert conv.shot_words() == "seq###-s###" and conv.step == 5
    shot = Shot.create(project, 10, 20)
    assert shot.full_name == "seq010-s020" and shot.sequence == "seq010"
    assert shot.path == project.shots_root / "seq010" / "seq010-s020"
    assert project.list_sequences() == ["seq010"]
    assert [s.full_name for s in project.list_shots()] == ["seq010-s020"]
    assert Shot(project, "seq010", "s020").full_name == "seq010-s020"
    with pytest.raises(NamingError, match="expected seq###-s###"):
        conv.parse_shot("sq0010_sh0020")
    plain = Convention({"shot": {"sequence_prefix": "", "shot_prefix": ""}})
    assert plain.shot_name(10, 20) == "0010_0020" and plain.is_sequence_name("0010")


def test_scene_files_follow_the_pattern_and_old_ones_are_still_read(project, tmp_path):
    hero = Asset.create(project, "char", "spaceMarine")
    hero.create_department("modeling")
    source = tmp_path / "work.hip"
    source.write_text("scene")
    first = save_version(hero, "modeling", "main", ".hip", source_path=source)
    assert first.name == "ADP_char_spaceMarine_modeling_main_v01.001.hip"

    convention.save(project, {"scene": {"template": "$ENTITY-$TASK"}})
    assert project.config[convention.HISTORY_KEY] == {"scene": ["$ENTITY_$DEPT_$TASK"]}
    assert get_next_version(hero, "modeling", "main") == naming.Version(1, 2)   # counted on
    second = save_version(hero, "modeling", "main", ".hip", source_path=source)
    assert second.name == "ADP_char_spaceMarine-main_v01.002.hip"
    assert [v.filename for v in list_versions(hero, "modeling", "main")] == [
        first.name, second.name]
    assert all(f.conforms for f in list_files(hero, "modeling", "main"))

    convention.save(project, {"scene": {"template": "wip_$ENTITY"}})
    third = save_version(hero, "modeling", "main", ".hip", source_path=source, bump="major")
    assert third.name == "wip_ADP_char_spaceMarine_v02.001.hip"
    assert project.config[convention.HISTORY_KEY]["scene"] == [
        "$ENTITY_$DEPT_$TASK", "$ENTITY-$TASK"]
    assert len(list_versions(hero, "modeling", "main")) == 3          # none is lost
    back = project.convention.parse_scene(second.name, hero.full_name)
    assert (back["entity_name"], back["department"], back["task"]) == (
        "ADP_char_spaceMarine", "", "main")


def test_a_published_file_takes_the_conventions_name(project, tmp_path):
    """The rule of the page is what a publish is called — for every file
    that enters the pipeline, not only those ESCALE writes itself."""
    from escale.core.config import Config
    from escale.core.publish import list_publishes, publish, published_names

    hero = Asset.create(project, "char", "hero")
    geo = tmp_path / "my model FINAL_v12.usd"
    geo.write_text("u")
    first = publish(hero, "usdModeling", [geo])
    assert [f.name for f in first.files] == ["ADP_char_hero_usdModeling_v001.usd"]

    # the rule is changed: the next publish follows it (what exists is not renamed)
    convention.save(project, {"export": {"template": "test_$ENTITY_$PRODUCT"}})
    second = publish(hero, "usdModeling", [geo])
    assert [f.name for f in second.files] == ["test_ADP_char_hero_usdModeling_v002.usd"]
    assert sorted(f.name for i in list_publishes(hero, "usdModeling") for f in i.files) == [
        "ADP_char_hero_usdModeling_v001.usd", "test_ADP_char_hero_usdModeling_v002.usd"]
    note = Config.get_entity_metadata(second.path)["publishes"]["v002"]
    assert note["sources"] == ["my model FINAL_v12.usd"]          # where it came from

    # a sequence is one thing: every frame takes the name, the frame stays last
    frames = [tmp_path / f"render.{n}.exr" for n in (1001, 1002)]
    assert published_names(hero, "usdModeling", frames, 3) == [
        "test_ADP_char_hero_usdModeling_v003.1001.exr",
        "test_ADP_char_hero_usdModeling_v003.1002.exr"]
    # several different files: the main one takes the name, the others keep theirs after it
    body, hair = tmp_path / "body.abc", tmp_path / "hair.abc"
    assert published_names(hero, "abcModeling", [body, hair], 1) == [
        "test_ADP_char_hero_abcModeling_body_v001.abc",
        "test_ADP_char_hero_abcModeling_hair_v001.abc"]
    assert published_names(hero, "abcModeling", [body, hair], 1, main=body) == [
        "test_ADP_char_hero_abcModeling_v001.abc",
        "test_ADP_char_hero_abcModeling_hair_v001.abc"]
    # what already carries the rule's name (the Houdini write node, DERIVE) is left as it is
    package = tmp_path / "test_ADP_char_hero_usdAssetPackage.usd"
    side = tmp_path / "test_ADP_char_hero_usdAssetPackage_textures.usd"
    assert published_names(hero, "usdAssetPackage", [package, side], 4) == [
        "test_ADP_char_hero_usdAssetPackage_v004.usd",
        "test_ADP_char_hero_usdAssetPackage_textures_v004.usd"]


def test_exports_made_by_escale_follow_the_pattern(project):
    convention.save(project, {"export": {"template": "$PRODUCT-$ENTITY"}})
    assert project.convention.export_stem("ADP_char_hero", "usdModeling") == \
        "usdModeling-ADP_char_hero"
    assert project.convention.export_words() == "productType-entityName_v###.ext"
    assert project.convention.examples()["export"].endswith("_v003.usd")


def test_textures_follow_the_asset_name(project):
    convention.save(project, {"asset": {"template": "$CATEGORY-$NAME[-$VARIANT]"}})
    hero = Asset.create(project, "char", "spaceMarine")
    parsed = textures._parse(hero, "char-spaceMarine_4K_DIFF_ACEScg.1001.tif")
    assert (parsed["category"], parsed["asset_name"], parsed["resolution"],
            parsed["texture_type"], parsed["color_space"], parsed["udim"]) == (
        "char", "spaceMarine", "4K", "DIFF", "ACEScg", 1001)
    masked = textures._parse(hero, "char-spaceMarine-1B_2K_ISO_eyes_raw.exr")
    assert masked["variant"] == "1B" and masked["texture_type"] == "ISO_eyes"
    with pytest.raises(NamingError):
        textures._parse(hero, "ADP_char_spaceMarine_4K_DIFF_ACEScg.1001.tif")   # not its name


# -- the three rules ------------------------------------------------------------------------

def test_a_pattern_that_could_not_be_read_back_is_refused(project):
    for data, rule, why in (
            ({"asset": {"template": "$PROJECT_ABBR_$NAME"}}, "asset", "CATEGORY is needed"),
            ({"asset": {"template": "$CATEGORY_$NAME_$NAME"}}, "asset", "written twice"),
            ({"asset": {"template": "$CATEGORY$NAME[$VARIANT]"}}, "asset", "something between"),
            ({"asset": {"template": "$CATEGORY_$NAME_$VARIANT"}}, "asset", "in \\[brackets\\]"),
            ({"asset": {"template": "$CATEGORY.$NAME"}}, "asset", "letters, digits"),
            ({"scene": {"template": "$DEPT_$TASK"}}, "scene", "ENTITY is needed"),
            ({"scene": {"template": "$ENTITY$TASK"}}, "scene", "not be read back"),
            ({"export": {"template": "published"}}, "export", "ENTITY or \\$PRODUCT"),
            ({"shot": {"padding": 9}}, "shot", "2 to 6 digits"),
            ({"shot": {"separator": "."}}, "shot", "_ or -"),
            ({"shot": {"sequence_prefix": "sq1"}}, "shot", "letters only"),
            ({"names": {"case": "shouting"}}, "names", "camelCase or free")):
        problems = convention.check(data, abbreviation="ADP")
        assert rule in problems, data
        assert re.search(why, problems[rule][0]), problems
        with pytest.raises(ConventionError):
            convention.save(project, data)
    assert convention.check({}) == {}
    assert convention.CONFIG_KEY not in project.config             # nothing was written


def test_names_are_chosen_once(project):
    assert convention.locks(project) == {}
    Asset.create(project, "char", "spaceMarine")
    Shot.create(project, 10, 10)
    locked = convention.locks(project)
    assert "1 asset already carries" in locked["asset"] and "already has shots" in locked["shot"]
    with pytest.raises(ConventionError, match="never renames"):
        convention.save(project, {"asset": {"template": "$CATEGORY-$NAME"}})
    with pytest.raises(ConventionError, match="never renames"):
        convention.save(project, {"shot": {"shot_prefix": "s"}})
    # what does not rename anything can still change
    convention.save(project, {"scene": {"template": "$ENTITY-$TASK"},
                              "names": {"case": "free"}})
    assert project.convention.scene_template == "$ENTITY-$TASK"
    assert [a.full_name for a in project.list_assets()] == ["ADP_char_spaceMarine"]
    assert convention.reset(project) and project.convention.is_protocol
    assert convention.CONFIG_KEY not in project.config


def test_a_prism_project_keeps_prisms_names(project):
    project.config["naming_style"] = "prism"
    assert set(convention.locks(project)) == set(convention.RULES)
    assert convention.of(project) is convention.PROTOCOL


# -- categories -----------------------------------------------------------------------------

def test_a_project_adds_and_removes_its_own_categories(project):
    assert convention.add_category(project, "veh", "vehicle") == "veh"
    assert (project.assets_root / "vehicle").is_dir()
    assert project.config["asset_categories"][-1] == "veh"
    tank = Asset.create(project, "veh", "tank")
    assert tank.full_name == "ADP_veh_tank" and tank.path.parent.name == "vehicle"
    assert [a.full_name for a in Project.load(project.root).list_assets()] == ["ADP_veh_tank"]
    for code, folder, why in (("veh", "", "already exists"), ("Vehicle", "", "lowercase"),
                              ("fx", "vehicle", "already belongs"), ("v", "", "2 to 8")):
        with pytest.raises(ConventionError, match=why):
            convention.add_category(project, code, folder)
    with pytest.raises(ConventionError, match="in use stays"):
        convention.remove_category(project, "veh")
    convention.remove_category(project, "lib")
    assert "lib" not in project.convention.categories
    assert not (project.assets_root / "library").exists()
    with pytest.raises(NamingError, match="Invalid asset category"):
        Asset.create(project, "lib", "rock")


# -- the studio's default: what new projects start with -------------------------------------

@pytest.fixture
def studio(tmp_path, monkeypatch):
    """A user with settings of their own and no studio file set."""
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(tmp_path / "user.yaml"))
    monkeypatch.delenv(convention.STUDIO_ENV, raising=False)
    return {"preferences": {}}


def _own_names(project):
    convention.save(project, {"asset": {"template": "$CATEGORY-$NAME[-$VARIANT]"},
                              "scene": {"template": "$ENTITY-$TASK"}})
    convention.add_category(project, "veh", "vehicle")
    convention.remove_category(project, "lib")
    return convention.snapshot(project)


def test_a_projects_names_become_what_new_projects_start_with(project, studio, tmp_path):
    from escale.core.config import Config

    assert convention.studio_default(studio) == {}
    assert convention.is_studio_default(project, studio)          # THE PROTOCOL, no default
    config = Config.get_default_config()
    assert convention.new_project_config(config, settings=studio) is False
    assert convention.CONFIG_KEY not in config

    snap = _own_names(project)
    assert not convention.is_studio_default(project, studio)
    assert convention.save_studio_default(snap, studio) == "this computer"
    assert convention.is_studio_default(project, studio)
    assert convention.studio_default() == convention.studio_default(studio)   # it was saved

    config = Config.get_default_config()
    assert convention.new_project_config(config, settings=studio) is True
    new = Project.create(tmp_path / "BETA", "Beta", "BET", config=config)
    assert new.convention.asset_template == "$CATEGORY-$NAME[-$VARIANT]"
    assert new.convention.scene_template == "$ENTITY-$TASK"
    assert new.convention.categories == ["char", "prop", "env", "clus", "veh"]
    assert sorted(p.name for p in new.assets_root.iterdir()) == [
        "character", "cluster", "environment", "prop", "vehicle"]       # no library folder
    assert Asset.create(new, "veh", "tank").path == new.assets_root / "vehicle" / "veh-tank"
    assert convention.locks(Project.load(new.root))["asset"]            # and now it is chosen

    # THE PROTOCOL's own names as the default = no default at all
    assert convention.save_studio_default(convention.snapshot(
        Project.create(tmp_path / "PLAIN", "Plain", "PLN")), studio) == "this computer"
    assert convention.studio_default(studio) == {}


def test_the_studio_file_is_shared_and_wins(project, studio, tmp_path, monkeypatch):
    snap = _own_names(project)
    shared = tmp_path / "share" / "pipeline" / "escale_convention.yaml"
    studio["preferences"][convention.STUDIO_PREF] = str(shared)
    assert convention.studio_file(studio) == shared and convention.studio_default(studio) == {}
    assert convention.save_studio_default(snap, studio) == str(shared)
    text = shared.read_text()
    assert text.startswith("# ESCALE - the studio's naming convention")
    assert "template: $ENTITY-$TASK" in text and "veh: vehicle" in text
    # another computer of the studio, pointed at the same file
    other = {"preferences": {convention.STUDIO_PREF: str(shared)}}
    assert convention.studio_default(other)[convention.CATEGORIES_KEY][-1] == "veh"
    assert convention.studio_place(other) == str(shared)
    # set once for everybody through the environment: it wins over the preference
    elsewhere = tmp_path / "it" / "names.yaml"
    monkeypatch.setenv(convention.STUDIO_ENV, str(elsewhere))
    assert convention.studio_file(other) == elsewhere and convention.studio_default(other) == {}
    monkeypatch.delenv(convention.STUDIO_ENV)
    # a file edited by hand into something that cannot work is ignored, not obeyed
    shared.write_text("convention:\n  scene:\n    template: $DEPT_$TASK\n")
    assert convention.studio_default(other) == {}
    shared.write_text("not: [yaml")
    assert convention.studio_default(other) == {}
    assert convention.save_studio_default(None, other) == str(shared) and not shared.exists()
    blocker = tmp_path / "a_file"                  # a file where a folder is needed
    blocker.write_text("x")
    studio["preferences"][convention.STUDIO_PREF] = str(blocker / "names.yaml")
    with pytest.raises(ConventionError, match="could not be written"):
        convention.save_studio_default(snap, studio)


def test_a_layouts_own_category_folder_is_kept(studio):
    from escale.core.config import Config

    config = Config.get_default_config()
    config["asset_category_folders"]["char"] = "characters"            # the user's layout
    default = {convention.CONFIG_KEY: {},
               convention.CATEGORIES_KEY: ["char", "veh"],
               convention.CATEGORY_FOLDERS_KEY: {"char": "character", "veh": "vehicle"}}
    assert convention.new_project_config(config, default) is True
    assert config["asset_categories"] == ["char", "veh"]
    assert config["asset_category_folders"] == {"char": "characters", "veh": "vehicle"}


# -- the version's digits and the render name (a project may change them too) -----------------

def test_a_project_writes_its_versions_on_other_digits(project, tmp_path):
    from escale.core import media
    from escale.core.publish import list_publishes, publish

    hero = Asset.create(project, "char", "hero")
    hero.create_department("modeling")
    source = tmp_path / "work.hip"
    source.write_text("scene")
    first = save_version(hero, "modeling", "main", ".hip", source_path=source,
                         comment="in THE PROTOCOL's digits")
    assert first.name == "ADP_char_hero_modeling_main_v01.001.hip"

    assert convention.locks(project).keys() == {"asset"}        # the version is never locked
    convention.save(project, {"version": {"major_digits": 3, "minor_digits": 4,
                                          "counter_digits": 3}})
    conv = project.convention
    assert conv.digits == (3, 4) and conv.version_words() == "vMMM.mmmm"
    assert conv.version_text(1, 1) == "v001.0001" and conv.counter_text(3) == "v003"
    assert conv.scene_words() == "entityName_department_task_vMMM.mmmm.ext"

    second = save_version(hero, "modeling", "main", ".hip", source_path=source, comment="new")
    assert second.name == "ADP_char_hero_modeling_main_v001.0002.hip"     # counted on
    listed = list_versions(hero, "modeling", "main")
    # the earlier file is still a version, shown the project's way, its note kept
    assert [(v.version.text, v.comment) for v in listed] == [
        ("v001.0001", "in THE PROTOCOL's digits"), ("v001.0002", "new")]
    assert listed[0].version == naming.Version(1, 1) and listed[0].version.key == "v01.001"
    assert get_next_version(hero, "modeling", "main", "major").text == "v002.0001"

    # publishes: the folder is the major, the end of the file the minor, on the same digits
    usd = tmp_path / "hero.usd"
    usd.write_text("u")
    info = publish(hero, "usdModeling", [usd])
    assert info.path.name == "v001" and [f.name for f in info.files] == ["ADP_char_hero_usdModeling_v0001.usd"]
    assert info.version.text == "v001.0001"
    again = publish(hero, "usdModeling", [second])            # a scene: its version is replaced
    assert [f.name for f in again.files] == ["ADP_char_hero_usdModeling_v0002.hip"]
    frames = [tmp_path / f"beauty.{n}.exr" for n in (1001, 1002)]
    for frame in frames:
        frame.write_text("e")
    take = publish(hero, "usdModeling", frames, bump="major")
    assert take.path.name == "v002"                           # the frame stays last
    assert sorted(f.name for f in take.files) == [
        "ADP_char_hero_usdModeling_v0001.1001.exr", "ADP_char_hero_usdModeling_v0001.1002.exr"]
    assert [i.version.text for i in list_publishes(hero, "usdModeling")] == [
        "v001.0001", "v001.0002", "v002.0001"]

    # renders and media: the counter's digits
    movie = tmp_path / "qc.mov"
    movie.write_text("m")
    done = media.publish_media(hero, "QC", [movie])
    assert done.path.name == "v001" and done.text == "v001"
    # back to THE PROTOCOL: every file above is still read
    convention.save(project, {})
    assert [v.version.text for v in list_versions(hero, "modeling", "main")] == [
        "v01.001", "v01.002"]
    assert media.publish_media(hero, "QC", [movie]).path.name == "v0002"
    assert [m.text for m in media.list_media_versions(hero, "QC")][-2:] in (
        ["v0002", "v001"], ["v001", "v0002"])


def test_version_digits_that_would_confuse_a_frame_are_refused(project):
    for data, why in (
            ({"version": {"major_digits": 3, "minor_digits": 3}}, "more digits than the major"),
            ({"version": {"major_digits": 2, "minor_digits": 2}}, "more digits than the major"),
            ({"version": {"minor_digits": 5}}, "2 to 4 digits"),
            ({"version": {"major_digits": 4, "minor_digits": 4}}, "1 to 3 digits"),
            ({"version": {"counter_digits": 2}}, "3 to 6 digits"),
            ({"version": {"major_digits": "many"}}, "must be numbers")):
        problems = convention.check(data)
        assert "version" in problems and re.search(why, " ".join(problems["version"])), data
        with pytest.raises(ConventionError):
            convention.save(project, data)
    assert convention.check({"version": {"major_digits": 1, "minor_digits": 2}}) == {}
    plain = naming.PaddedVersion(2, 7, (1, 2))
    assert plain.text == "v2.07" and plain.bump().text == "v2.08" and plain.key == "v02.007"
    assert plain.bump("major") == naming.Version(3, 1) and plain == (2, 7)


def test_the_render_name_is_a_rule(project, tmp_path):
    from escale.core import media

    conv = project.convention
    assert conv.render_words() == "[XXX_]entityName_identifier_v####[_type].$F4.exr"
    assert conv.render_name("sq0010_sh0010", "beauty", 3, "rgba", frame="1001") == \
        "ADP_sq0010_sh0010_beauty_v0003_rgba.1001.exr"                # THE PROTOCOL's
    assert conv.render_name("ADP_char_hero", "beauty", 3) == "ADP_char_hero_beauty_v0003.exr"
    shot = Shot.create(project, 10, 20)
    out = media.render_output(shot, "beauty", "rgba")
    assert out["version"] == 1 and out["name"] == "ADP_sq0010_sh0020_beauty_v0001_rgba.$F4.exr"
    assert out["folder"] == shot.path / "renders" / "beauty" / "v0001"
    assert out["path"] == out["folder"] / out["name"] and not out["folder"].exists()
    with pytest.raises(media.MediaError, match="not an identifier"):
        media.render_output(shot, "be auty")

    convention.save(project, {"render": {"template": "$IDENTIFIER-$ENTITY-$VERSION[-$TYPE]"},
                              "version": {"counter_digits": 3}})
    out = media.render_output(shot, "fx01", extension=".exr", frame="####")
    assert out["name"] == "fx01-sq0010_sh0020-v001.####.exr"
    assert project.convention.examples()["render"] == "beauty-sq0010_sh0020-v003-rgba.1001.exr"
    for data, why in (
            ({"render": {"template": "$ENTITY_$VERSION"}}, "IDENTIFIER is needed"),
            ({"render": {"template": "$ENTITY_$IDENTIFIER"}}, "VERSION is needed"),
            ({"render": {"template": "$ENTITY_$IDENTIFIER_$VERSION_$TYPE"}}, "in \\[brackets\\]"),
            ({"render": {"template": "$ENTITY.$IDENTIFIER.$VERSION"}}, "letters, digits"),
            ({"render": {"template": "$ENTITY_$IDENTIFIER_$VERSION_$FRAME"}}, "not a word")):
        problems = convention.check(data)
        assert "render" in problems and re.search(why, problems["render"][0]), problems


def test_the_studio_default_carries_the_new_rules(project, studio):
    convention.save(project, {"version": {"major_digits": 3, "minor_digits": 4},
                              "render": {"template": "$ENTITY_$IDENTIFIER_$VERSION"}})
    convention.save_studio_default(convention.snapshot(project), studio)
    from escale.core.config import Config

    config = Config.get_default_config()
    assert convention.new_project_config(config, settings=studio)
    assert config[convention.CONFIG_KEY]["version"] == {"major_digits": 3, "minor_digits": 4}
    assert config[convention.CONFIG_KEY]["render"] == {
        "template": "$ENTITY_$IDENTIFIER_$VERSION"}
