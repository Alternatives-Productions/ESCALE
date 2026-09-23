"""PROTOCOL naming conventions: build, parse, and validate names.

All naming uses camelCase. No spaces, no special characters except underscores
as field separators in structured names.
"""

from __future__ import annotations

import re

from escale.core.exceptions import NamingError


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ASSET_CATEGORIES: list[str] = ["char", "prop", "env", "clus", "lib"]

TEXTURE_TYPES: dict[str, str] = {
    "DIFF": "Base color",
    "AO": "Ambient occlusion",
    "CUR": "Curvature",
    "SPC": "Specular weight",
    "SPCC": "Specular color",
    "SPCR": "Specular roughness",
    "MTL": "Metalness",
    "NRM": "Normal map",
    "BMP": "Bump",
    "DISP": "Displacement",
    "OPA": "Opacity",
    "SSS": "Subsurface weight",
    "SSC": "Subsurface color",
    "SSR": "Subsurface radius",
    "TRA": "Transmission",
    "TRAC": "Transmission color",
    "TRL": "Translucency",
    "TRLC": "Translucency color",
    "EMI": "Emission weight",
    "EMIC": "Emission color",
    "POS": "Position",
    "TCK": "Thickness",
}

_CAMEL_CASE_RE = re.compile(r"^[a-z][a-zA-Z0-9]*$")
_VARIANT_RE = re.compile(r"^([0-4])([A-Z])$")


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def validate_camel_case(name: str) -> bool:
    """Return True if *name* is valid camelCase (starts lowercase, no spaces/special chars)."""
    if not name:
        return False
    return bool(_CAMEL_CASE_RE.match(name))


def _validate_abbreviation(abbreviation: str) -> str:
    """Validate and return uppercased 3-letter project abbreviation."""
    upper = abbreviation.upper()
    if len(upper) != 3 or not upper.isalpha():
        raise NamingError(
            f"Project abbreviation must be exactly 3 letters, got '{abbreviation}'"
        )
    return upper


def _validate_category(category: str) -> str:
    """Validate asset category."""
    if category not in ASSET_CATEGORIES:
        raise NamingError(
            f"Invalid asset category '{category}'. Must be one of: {ASSET_CATEGORIES}"
        )
    return category


# ---------------------------------------------------------------------------
# Asset names
# ---------------------------------------------------------------------------

def build_asset_name(abbreviation: str, category: str, name: str) -> str:
    """Build an asset name: ``XXX_category_assetName``.

    >>> build_asset_name("ADP", "char", "spaceMarine")
    'ADP_char_spaceMarine'
    """
    abbr = _validate_abbreviation(abbreviation)
    cat = _validate_category(category)
    if not validate_camel_case(name):
        raise NamingError(
            f"Asset name '{name}' must be camelCase (start lowercase, no spaces/special chars)"
        )
    return f"{abbr}_{cat}_{name}"


def build_asset_variant_name(
    abbreviation: str,
    category: str,
    name: str,
    lod: int,
    geo_variant: str,
) -> str:
    """Build an asset variant name: ``XXX_category_assetName_LODGeo``.

    >>> build_asset_variant_name("ADP", "prop", "gun", lod=0, geo_variant="A")
    'ADP_prop_gun_0A'
    """
    base = build_asset_name(abbreviation, category, name)
    if not (0 <= lod <= 4):
        raise NamingError(f"LOD must be between 0 and 4, got {lod}")
    if not (len(geo_variant) == 1 and geo_variant.isupper() and geo_variant.isalpha()):
        raise NamingError(
            f"GEO variant must be a single uppercase letter A-Z, got '{geo_variant}'"
        )
    return f"{base}_{lod}{geo_variant}"


def parse_asset_name(name: str) -> dict:
    """Parse an asset name into its components.

    Returns dict with keys: abbreviation, category, name, variant (or None).

    >>> parse_asset_name("ADP_char_spaceMarine")
    {'abbreviation': 'ADP', 'category': 'char', 'name': 'spaceMarine', 'variant': None}
    """
    parts = name.split("_")
    if len(parts) < 3:
        raise NamingError(f"Cannot parse asset name '{name}': expected at least XXX_category_name")

    abbreviation = parts[0]
    category = parts[1]
    _validate_abbreviation(abbreviation)
    _validate_category(category)

    # Check if last part is a variant (e.g., "0A")
    if len(parts) == 4 and _VARIANT_RE.match(parts[3]):
        asset_name = parts[2]
        match = _VARIANT_RE.match(parts[3])
        variant = {"lod": int(match.group(1)), "geo": match.group(2)}
    elif len(parts) == 3:
        asset_name = parts[2]
        variant = None
    else:
        raise NamingError(f"Cannot parse asset name '{name}': unexpected format")

    if not validate_camel_case(asset_name):
        raise NamingError(f"Asset name '{asset_name}' is not valid camelCase")

    return {
        "abbreviation": abbreviation,
        "category": category,
        "name": asset_name,
        "variant": variant,
    }


_DEPARTMENT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*$")


def validate_department_name(name: str) -> tuple[bool, str]:
    """A department folder name: letters and digits only, starting with a
    letter (``Modeling``, ``FX``, ``lookdev2``). Returns (is_valid, error)."""
    if not name:
        return False, "Department name is empty"
    if not _DEPARTMENT_RE.match(name):
        return False, (f"Department name '{name}' must be letters and digits only, "
                       f"starting with a letter (no spaces or symbols)")
    return True, ""


def validate_asset_name(name: str) -> tuple[bool, str]:
    """Validate a full asset name. Returns (is_valid, error_message)."""
    try:
        parse_asset_name(name)
        return True, ""
    except NamingError as e:
        return False, str(e)


# ---------------------------------------------------------------------------
# Shot names  sq{####}_sh{####}
# ---------------------------------------------------------------------------

_SHOT_RE = re.compile(r"^sq(\d{4})_sh(\d{4})$")


def build_shot_name(sequence_num: int, shot_num: int) -> str:
    """Build a shot name: ``sq{####}_sh{####}``.

    >>> build_shot_name(10, 10)
    'sq0010_sh0010'
    """
    if sequence_num <= 0 or shot_num <= 0:
        raise NamingError("Sequence and shot numbers must be positive")
    return f"sq{sequence_num:04d}_sh{shot_num:04d}"


def parse_shot_name(name: str) -> dict:
    """Parse a shot name into its components.

    Returns dict with keys: sequence, shot.

    >>> parse_shot_name("sq0010_sh0010")
    {'sequence': 10, 'shot': 10}
    """
    m = _SHOT_RE.match(name)
    if not m:
        raise NamingError(f"Cannot parse shot name '{name}': expected sq####_sh####")
    return {"sequence": int(m.group(1)), "shot": int(m.group(2))}


def validate_shot_name(name: str) -> tuple[bool, str]:
    """Validate a shot name. Returns (is_valid, error_message)."""
    try:
        parse_shot_name(name)
        return True, ""
    except NamingError as e:
        return False, str(e)


# ---------------------------------------------------------------------------
# Scene filenames  entityName_department_task_v####.ext
# ---------------------------------------------------------------------------

_SCENE_VERSION_RE = re.compile(r"_v(\d{4})(\.\w+)$")


def build_scene_filename(
    entity_name: str,
    department: str,
    task: str,
    version: int,
    extension: str,
) -> str:
    """Build a scene filename: ``entityName_department_task_v####.ext``.

    >>> build_scene_filename("ADP_char_spaceMarine", "modeling", "main", 3, ".hip")
    'ADP_char_spaceMarine_modeling_main_v0003.hip'
    """
    if version <= 0:
        raise NamingError("Version must be positive")
    dept = department.lower()
    tsk = task.lower()
    if not extension.startswith("."):
        extension = "." + extension
    ext = extension.lstrip(".")
    return f"{entity_name}_{dept}_{tsk}_v{version:04d}.{ext}"


def parse_scene_filename(filename: str) -> dict:
    """Parse a scene filename into its components.

    Returns dict with keys: entity_name, department, task, version, extension.

    >>> parse_scene_filename("ADP_char_spaceMarine_modeling_main_v0003.hip")
    {'entity_name': 'ADP_char_spaceMarine', 'department': 'modeling', 'task': 'main', 'version': 3, 'extension': '.hip'}
    """
    m = _SCENE_VERSION_RE.search(filename)
    if not m:
        raise NamingError(f"Cannot parse scene filename '{filename}': expected ..._v####.ext")
    version = int(m.group(1))
    extension = m.group(2)
    prefix = filename[: m.start()]  # everything before _v####
    parts = prefix.rsplit("_", 2)
    if len(parts) < 3:
        raise NamingError(f"Cannot parse scene filename '{filename}': too few components")
    task = parts[-1]
    department = parts[-2]
    entity_name = "_".join(parts[:-2])
    return {
        "entity_name": entity_name,
        "department": department,
        "task": task,
        "version": version,
        "extension": extension,
    }


# ---------------------------------------------------------------------------
# Texture names  XXX_cat_name_res_TYPE_colorSpace.UDIM.tif
# ---------------------------------------------------------------------------

_TEXTURE_RE = re.compile(
    r"^([A-Z]{3})_([a-z]+)_([a-zA-Z0-9]+)_(\w+)_(\w+)_([\w]+)\.(\d{4})\.tif$"
)


def build_texture_name(
    abbreviation: str,
    category: str,
    asset_name: str,
    resolution: str,
    tex_type: str,
    color_space: str,
    udim: int,
) -> str:
    """Build a texture name: ``XXX_cat_name_res_TYPE_colorSpace.UDIM.tif``.

    >>> build_texture_name("ADP", "char", "spaceMarine", "4K", "DIFF", "ACEScg", 1001)
    'ADP_char_spaceMarine_4K_DIFF_ACEScg.1001.tif'
    """
    abbr = _validate_abbreviation(abbreviation)
    cat = _validate_category(category)
    if tex_type not in TEXTURE_TYPES and not tex_type.startswith("ISO_"):
        raise NamingError(f"Invalid texture type '{tex_type}'")
    return f"{abbr}_{cat}_{asset_name}_{resolution}_{tex_type}_{color_space}.{udim}.tif"


def parse_texture_name(filename: str) -> dict:
    """Parse a texture filename into its components.

    Returns dict with keys: abbreviation, category, asset_name, resolution,
    texture_type, color_space, udim.
    """
    m = _TEXTURE_RE.match(filename)
    if not m:
        raise NamingError(f"Cannot parse texture name '{filename}'")
    return {
        "abbreviation": m.group(1),
        "category": m.group(2),
        "asset_name": m.group(3),
        "resolution": m.group(4),
        "texture_type": m.group(5),
        "color_space": m.group(6),
        "udim": int(m.group(7)),
    }


def validate_texture_name(name: str) -> tuple[bool, str]:
    """Validate a texture name. Returns (is_valid, error_message)."""
    try:
        parse_texture_name(name)
        return True, ""
    except NamingError as e:
        return False, str(e)


# ---------------------------------------------------------------------------
# Material names  assetName_matType_matName[_variant]_MTL
# ---------------------------------------------------------------------------

def build_material_name(
    asset_name: str,
    mat_type: str,
    mat_name: str,
    variant: str | None = None,
) -> str:
    """Build a material name: ``assetName_matType_matName[_variant]_MTL``.

    >>> build_material_name("spaceMarine", "metal", "blueArmor")
    'spaceMarine_metal_blueArmor_MTL'
    """
    parts = [asset_name, mat_type, mat_name]
    if variant is not None:
        parts.append(variant)
    parts.append("MTL")
    return "_".join(parts)


# ---------------------------------------------------------------------------
# HDA names  XXX_context_name.major.minor.hdanc
# ---------------------------------------------------------------------------

def build_hda_name(
    abbreviation: str,
    context: str,
    name: str,
    major: int,
    minor: int,
) -> str:
    """Build an HDA name: ``XXX_context_name.major.minor.hdanc``.

    >>> build_hda_name("JRN", "sop", "wheatTool", 1, 0)
    'JRN_sop_wheatTool.1.0.hdanc'
    """
    abbr = _validate_abbreviation(abbreviation)
    return f"{abbr}_{context}_{name}.{major}.{minor}.hdanc"


# ---------------------------------------------------------------------------
# Render names  XXX_sq_sh_identifier_v####_type.$F4.exr
# ---------------------------------------------------------------------------

_RENDER_RE = re.compile(
    r"^([A-Z]{3})_(sq\d{4})_(sh\d{4})_(\w+)_v(\d{4})_(\w+)\.\$F4\.exr$"
)


def build_render_name(
    abbreviation: str,
    sequence: str,
    shot: str,
    identifier: str,
    version: int,
    render_type: str,
) -> str:
    """Build a render name: ``XXX_sq_sh_identifier_v####_type.$F4.exr``.

    >>> build_render_name("ADP", "sq0010", "sh0010", "beauty", 1, "beauty")
    'ADP_sq0010_sh0010_beauty_v0001_beauty.$F4.exr'
    """
    abbr = _validate_abbreviation(abbreviation)
    return f"{abbr}_{sequence}_{shot}_{identifier}_v{version:04d}_{render_type}.$F4.exr"


def parse_render_name(filename: str) -> dict:
    """Parse a render filename into its components.

    Returns dict with keys: abbreviation, sequence, shot, identifier, version,
    render_type.
    """
    m = _RENDER_RE.match(filename)
    if not m:
        raise NamingError(f"Cannot parse render name '{filename}'")
    return {
        "abbreviation": m.group(1),
        "sequence": m.group(2),
        "shot": m.group(3),
        "identifier": m.group(4),
        "version": int(m.group(5)),
        "render_type": m.group(6),
    }
