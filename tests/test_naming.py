"""Tests for PROTOCOL naming conventions."""

import pytest
from escale.core.naming import (
    validate_camel_case,
    build_asset_name,
    build_asset_variant_name,
    parse_asset_name,
    validate_asset_name,
    ASSET_CATEGORIES,
    build_shot_name,
    parse_shot_name,
    validate_shot_name,
    build_scene_filename,
    parse_scene_filename,
    build_texture_name,
    parse_texture_name,
    validate_texture_name,
    build_material_name,
    build_hda_name,
    build_render_name,
    parse_render_name,
    TEXTURE_TYPES,
)
from escale.core.exceptions import NamingError


# --- camelCase validation ---

class TestValidateCamelCase:
    def test_valid_single_word(self):
        assert validate_camel_case("spaceMarine") is True

    def test_valid_single_lowercase(self):
        assert validate_camel_case("gun") is True

    def test_valid_multiple_humps(self):
        assert validate_camel_case("spaceMarineHelmet") is True

    def test_invalid_starts_with_upper(self):
        assert validate_camel_case("SpaceMarine") is False

    def test_invalid_contains_space(self):
        assert validate_camel_case("space Marine") is False

    def test_invalid_contains_special_char(self):
        assert validate_camel_case("space-marine") is False

    def test_invalid_contains_underscore(self):
        assert validate_camel_case("space_marine") is False

    def test_invalid_empty(self):
        assert validate_camel_case("") is False

    def test_valid_with_numbers(self):
        assert validate_camel_case("tree01") is True

    def test_valid_all_lowercase(self):
        assert validate_camel_case("dreadnought") is True


# --- Asset categories constant ---

class TestAssetCategories:
    def test_all_categories_present(self):
        assert "char" in ASSET_CATEGORIES
        assert "prop" in ASSET_CATEGORIES
        assert "env" in ASSET_CATEGORIES
        assert "clus" in ASSET_CATEGORIES
        assert "lib" in ASSET_CATEGORIES

    def test_exactly_five_categories(self):
        assert len(ASSET_CATEGORIES) == 5


# --- build_asset_name ---

class TestBuildAssetName:
    def test_basic_character(self):
        result = build_asset_name("ADP", "char", "spaceMarine")
        assert result == "ADP_char_spaceMarine"

    def test_basic_prop(self):
        result = build_asset_name("ADP", "prop", "gun")
        assert result == "ADP_prop_gun"

    def test_basic_environment(self):
        result = build_asset_name("JRN", "env", "wheatFieldGround")
        assert result == "JRN_env_wheatFieldGround"

    def test_invalid_category_raises(self):
        with pytest.raises(NamingError, match="Invalid asset category"):
            build_asset_name("ADP", "invalid", "spaceMarine")

    def test_invalid_abbreviation_too_short(self):
        with pytest.raises(NamingError, match="abbreviation must be at least 3"):
            build_asset_name("AD", "char", "spaceMarine")

    def test_invalid_abbreviation_not_letters(self):
        with pytest.raises(NamingError, match="abbreviation must be at least 3"):
            build_asset_name("AD1", "char", "spaceMarine")

    def test_long_abbreviation_is_fine(self):
        """3 letters is the minimum, there is no maximum."""
        assert build_asset_name("ADPT", "char", "spaceMarine") == "ADPT_char_spaceMarine"
        assert build_asset_name("trial", "char", "joel") == "TRIAL_char_joel"

    def test_invalid_name_not_camel_case(self):
        with pytest.raises(NamingError, match="camelCase"):
            build_asset_name("ADP", "char", "Space Marine")

    def test_abbreviation_uppercased(self):
        result = build_asset_name("adp", "char", "spaceMarine")
        assert result == "ADP_char_spaceMarine"


# --- build_asset_variant_name ---

class TestBuildAssetVariantName:
    def test_lod0_variant_a(self):
        result = build_asset_variant_name("ADP", "prop", "gun", lod=0, geo_variant="A")
        assert result == "ADP_prop_gun_0A"

    def test_lod1_variant_b(self):
        result = build_asset_variant_name("ADP", "prop", "gun", lod=1, geo_variant="B")
        assert result == "ADP_prop_gun_1B"

    def test_lod_out_of_range_raises(self):
        with pytest.raises(NamingError, match="LOD must be between 0 and 4"):
            build_asset_variant_name("ADP", "prop", "gun", lod=5, geo_variant="A")

    def test_geo_variant_must_be_single_uppercase(self):
        with pytest.raises(NamingError, match="GEO variant must be a single uppercase letter"):
            build_asset_variant_name("ADP", "prop", "gun", lod=0, geo_variant="ab")


# --- parse_asset_name ---

class TestParseAssetName:
    def test_parse_basic(self):
        result = parse_asset_name("ADP_char_spaceMarine")
        assert result == {
            "abbreviation": "ADP",
            "category": "char",
            "name": "spaceMarine",
            "variant": None,
        }

    def test_parse_with_variant(self):
        result = parse_asset_name("ADP_prop_gun_0A")
        assert result == {
            "abbreviation": "ADP",
            "category": "prop",
            "name": "gun",
            "variant": {"lod": 0, "geo": "A"},
        }

    def test_parse_invalid_format_raises(self):
        with pytest.raises(NamingError):
            parse_asset_name("invalid_name")

    def test_parse_invalid_category_raises(self):
        with pytest.raises(NamingError, match="Invalid asset category"):
            parse_asset_name("ADP_xyz_spaceMarine")

    def test_parse_invalid_abbreviation_raises(self):
        with pytest.raises(NamingError):
            parse_asset_name("AD_char_spaceMarine")

    def test_parse_long_abbreviation(self):
        assert parse_asset_name("TOOLONG_char_spaceMarine")["abbreviation"] == "TOOLONG"

    def test_parse_non_camel_case_name_raises(self):
        with pytest.raises(NamingError, match="camelCase"):
            parse_asset_name("ADP_char_BadName")


# --- validate_asset_name ---

class TestValidateAssetName:
    def test_valid_name(self):
        valid, msg = validate_asset_name("ADP_char_spaceMarine")
        assert valid is True
        assert msg == ""

    def test_valid_variant_name(self):
        valid, msg = validate_asset_name("ADP_prop_gun_0A")
        assert valid is True
        assert msg == ""

    def test_invalid_name(self):
        valid, msg = validate_asset_name("bad")
        assert valid is False
        assert msg != ""


class TestBuildShotName:
    def test_basic(self):
        assert build_shot_name(10, 10) == "sq0010_sh0010"

    def test_second_shot(self):
        assert build_shot_name(10, 20) == "sq0010_sh0020"

    def test_inserted_shot(self):
        assert build_shot_name(10, 5) == "sq0010_sh0005"

    def test_large_numbers(self):
        assert build_shot_name(120, 350) == "sq0120_sh0350"

    def test_zero_raises(self):
        with pytest.raises(NamingError, match="must be positive"):
            build_shot_name(0, 10)


class TestParseShotName:
    def test_basic(self):
        assert parse_shot_name("sq0010_sh0010") == {"sequence": 10, "shot": 10}

    def test_large_numbers(self):
        assert parse_shot_name("sq0120_sh0350") == {"sequence": 120, "shot": 350}

    def test_invalid_format_raises(self):
        with pytest.raises(NamingError):
            parse_shot_name("shot010")


class TestValidateShotName:
    def test_valid(self):
        valid, msg = validate_shot_name("sq0010_sh0010")
        assert valid is True
        assert msg == ""

    def test_invalid(self):
        valid, msg = validate_shot_name("bad")
        assert valid is False
        assert msg != ""


class TestBuildSceneFilename:
    def test_asset_scene(self):
        assert build_scene_filename("ADP_char_spaceMarine", "modeling", "main", 3, ".hip") == "ADP_char_spaceMarine_modeling_main_v03.000.hip"

    def test_shot_scene(self):
        assert build_scene_filename("sq0010_sh0010", "animation", "main", 1, ".hip") == "sq0010_sh0010_animation_main_v01.000.hip"

    def test_maya_scene(self):
        assert build_scene_filename("ADP_prop_gun", "rigging", "main", 12, ".ma") == "ADP_prop_gun_rigging_main_v12.000.ma"

    def test_version_zero_raises(self):
        with pytest.raises(NamingError, match="must be positive"):
            build_scene_filename("ADP_char_spaceMarine", "modeling", "main", 0, ".hip")

    def test_extension_dot_added(self):
        assert build_scene_filename("ADP_char_spaceMarine", "modeling", "main", 1, "hip") == "ADP_char_spaceMarine_modeling_main_v01.000.hip"


class TestParseSceneFilename:
    def test_asset_scene(self):
        assert parse_scene_filename("ADP_char_spaceMarine_modeling_main_v0003.hip") == {
            "entity_name": "ADP_char_spaceMarine",
            "department": "modeling",
            "task": "main",
            "version": 3,
            "extension": ".hip",
        }

    def test_shot_scene(self):
        assert parse_scene_filename("sq0010_sh0010_animation_main_v0001.hip") == {
            "entity_name": "sq0010_sh0010",
            "department": "animation",
            "task": "main",
            "version": 1,
            "extension": ".hip",
        }

    def test_invalid_raises(self):
        with pytest.raises(NamingError):
            parse_scene_filename("random_file.hip")


class TestBuildTextureName:
    def test_basic(self):
        assert build_texture_name("ADP", "char", "spaceMarine", "4K", "DIFF", "ACEScg", 1001) == "ADP_char_spaceMarine_4K_DIFF_ACEScg.1001.tif"

    def test_different_type(self):
        assert build_texture_name("ADP", "env", "dreadnought", "2K", "SPCR", "raw", 1001) == "ADP_env_dreadnought_2K_SPCR_raw.1001.tif"

    def test_invalid_texture_type_raises(self):
        with pytest.raises(NamingError, match="Invalid texture type"):
            build_texture_name("ADP", "char", "spaceMarine", "4K", "INVALID", "ACEScg", 1001)


class TestParseTextureName:
    def test_basic(self):
        result = parse_texture_name("ADP_char_spaceMarine_4K_DIFF_ACEScg.1001.tif")
        assert result["abbreviation"] == "ADP"
        assert result["category"] == "char"
        assert result["asset_name"] == "spaceMarine"
        assert result["resolution"] == "4K"
        assert result["texture_type"] == "DIFF"
        assert result["color_space"] == "ACEScg"
        assert result["udim"] == 1001

    def test_invalid_raises(self):
        with pytest.raises(NamingError):
            parse_texture_name("bad_texture.tif")


class TestValidateTextureName:
    def test_valid(self):
        valid, _ = validate_texture_name("ADP_char_spaceMarine_4K_DIFF_ACEScg.1001.tif")
        assert valid is True

    def test_invalid(self):
        valid, _ = validate_texture_name("bad.tif")
        assert valid is False


class TestTextureTypes:
    def test_diff_present(self):
        assert "DIFF" in TEXTURE_TYPES

    def test_disp_present(self):
        assert "DISP" in TEXTURE_TYPES

    def test_has_22_base_types(self):
        assert len(TEXTURE_TYPES) == 22


class TestBuildMaterialName:
    def test_basic(self):
        assert build_material_name("spaceMarine", "metal", "blueArmor") == "spaceMarine_metal_blueArmor_MTL"

    def test_with_variant(self):
        assert build_material_name("spaceMarine", "metal", "blueArmor", variant="0AB") == "spaceMarine_metal_blueArmor_0AB_MTL"


class TestBuildHdaName:
    def test_basic(self):
        assert build_hda_name("JRN", "sop", "wheatTool", 1, 0) == "JRN_sop_wheatTool.1.0.hdanc"

    def test_major_version(self):
        assert build_hda_name("OSM", "lop", "folderGenerator", 2, 0) == "OSM_lop_folderGenerator.2.0.hdanc"


class TestBuildRenderName:
    def test_basic(self):
        assert build_render_name("ADP", "sq0010", "sh0010", "beauty", 1, "beauty") == "ADP_sq0010_sh0010_beauty_v0001_beauty.$F4.exr"

    def test_char_layer(self):
        assert build_render_name("ADP", "sq0010", "sh0010", "char01", 3, "beauty") == "ADP_sq0010_sh0010_char01_v0003_beauty.$F4.exr"


class TestParseRenderName:
    def test_basic(self):
        result = parse_render_name("ADP_sq0010_sh0010_beauty_v0001_beauty.$F4.exr")
        assert result["abbreviation"] == "ADP"
        assert result["sequence"] == "sq0010"
        assert result["shot"] == "sh0010"
        assert result["identifier"] == "beauty"
        assert result["version"] == 1
        assert result["render_type"] == "beauty"


def test_parse_scene_filename_dotted_legacy_and_compound_ext():
    from escale.core.naming import Version
    assert parse_scene_filename("ADP_prop_gun_fx_main_v3.bgeo.sc")["version"] == Version(3)
    assert parse_scene_filename("ADP_prop_gun_fx_main_v3.bgeo.sc")["extension"] == ".bgeo.sc"
    assert parse_scene_filename("ADP_prop_gun_modeling_main_v012.blend")["version"] == Version(12)
    p = parse_scene_filename("ADP_prop_gun_modeling_main_v02.013.hip")
    assert p["version"] == Version(2, 13) and p["extension"] == ".hip"
    p = parse_scene_filename("ADP_prop_gun_fx_main_v02.013.bgeo.sc")
    assert p["version"] == Version(2, 13) and p["extension"] == ".bgeo.sc"
    # files saved by early ESCALE's three-number scheme: the third number is dropped
    p = parse_scene_filename("ADP_prop_gun_modeling_main_v2.1.3.hip")
    assert p["version"] == Version(2, 1) and p["extension"] == ".hip"


def test_version_class():
    from escale.core.naming import Version
    v = Version(2, 1)
    assert (v.major, v.minor) == (2, 1)
    assert v.text == "v02.001" and str(v) == "v02.001"
    assert Version.parse("v02.001") == Version.parse("2.1") == v
    assert Version.parse("v0003") == Version(3, 0) == 3
    assert Version.parse("v2.0.1") == Version(2, 0)      # early three-number spelling
    assert Version(3, 0) == 3 and Version(3, 1) != 3
    assert Version(1, 2) < Version(1, 10) < Version(2, 1)
    assert Version(1, 10).text == "v01.010" and Version(12, 1000).text == "v12.1000"
    assert Version(v) is v and Version((2, 1)) == v and Version([2]) == Version(2, 0)
    assert v.bump("minor") == Version(2, 2)
    assert v.bump("major") == Version(3, 1)
    assert build_scene_filename("ADP_char_x", "modeling", "main", v, ".hip") == \
        "ADP_char_x_modeling_main_v02.001.hip"
    with pytest.raises(NamingError):
        v.bump("patch")
    with pytest.raises(NamingError):
        Version.parse("v2.x")


def test_guess_version():
    from escale.core.naming import Version, guess_version
    assert guess_version("joel_sculpt_v003.blend") == Version(3)
    assert guess_version("shot-V12.ma") == Version(12)
    assert guess_version("thing_v1_v2.hip") == Version(2)
    assert guess_version("x_v02.010.hip") == Version(2, 10)
    assert guess_version("x_v2.1.0.hip") == Version(2, 1)
    assert guess_version("vase.hip") is None          # "vase" is not a version
    assert guess_version("scan.ztl") is None
