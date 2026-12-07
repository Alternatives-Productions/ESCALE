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
    """Validate and return the uppercased project abbreviation: letters only,
    at least 3 of them, no maximum (``ADP``, ``TRIAL``)."""
    upper = abbreviation.upper()
    if len(upper) < 3 or not upper.isascii() or not upper.isalpha():
        raise NamingError(
            f"Project abbreviation must be at least 3 letters (A-Z only), "
            f"got '{abbreviation}'"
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
# Asset sub-folders  assets/<category>/<folder>/<folder>/<asset>
# ---------------------------------------------------------------------------

_FOLDER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-]*$")
MAX_FOLDER_DEPTH = 6        # sub-folders under a category, at most


def validate_folder_name(name: str) -> tuple[bool, str]:
    """A sub-folder that groups assets inside a category (``crowd``,
    ``set_A``): letters, digits, ``_`` and ``-``. It must not read as an
    asset name (``ADP_char_hero``) — that is how the two are told apart on
    disk. Returns (is_valid, error_message)."""
    name = str(name or "")
    if not _FOLDER_RE.match(name):
        return False, (f"Invalid folder name '{name}': letters, digits, - and _ only, "
                       f"starting with a letter or a digit")
    if validate_asset_name(name)[0]:
        return False, f"'{name}' reads as an asset name: pick another folder name"
    return True, ""


def split_folder(path) -> list[str]:
    """``"crowd/elite"`` (or with ``\\``) -> ``["crowd", "elite"]``, each part
    validated. Raises :class:`NamingError`."""
    parts = [p.strip() for p in str(path or "").replace("\\", "/").split("/") if p.strip()]
    if len(parts) > MAX_FOLDER_DEPTH:
        raise NamingError(f"Too many sub-folders (at most {MAX_FOLDER_DEPTH})")
    for part in parts:
        ok, why = validate_folder_name(part)
        if not ok:
            raise NamingError(why)
    return parts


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
# Scene filenames  entityName_department_task_v01.001.ext
# ---------------------------------------------------------------------------

# Zero-padding of the two numbers in a version: ``v01.001``.
MAJOR_PAD = 2
MINOR_PAD = 3


class Version(tuple):
    """A scene-file version ``major.minor`` — written ``v01.001``.

    - **major** — a new take of the work (a restart, a different approach);
    - **minor** — the everyday save.

    Older files named ``v0003`` read as ``3.0`` (``v03.000``) and the early
    three-number names (``v2.0.1``) as ``2.0`` — the third number is dropped.
    Sorts and compares as a tuple; also equal to a bare int when minor is
    zero, so old code that says ``version == 3`` keeps working.
    """

    __slots__ = ()
    PARTS = ("major", "minor")

    def __new__(cls, major=1, minor=0):
        if isinstance(major, Version):
            return major
        if isinstance(major, (tuple, list)):
            major, minor = (list(major) + [0, 0])[:2]
        return super().__new__(cls, (int(major), int(minor)))

    @property
    def major(self) -> int:
        return self[0]

    @property
    def minor(self) -> int:
        return self[1]

    @property
    def text(self) -> str:
        """``v01.001`` — the one spelling, in filenames and on screen. (A
        project that writes its versions on other digits hands out
        :class:`PaddedVersion`, whose text follows them.)"""
        return f"v{self[0]:0{MAJOR_PAD}d}.{self[1]:0{MINOR_PAD}d}"

    @property
    def key(self) -> str:
        """``v01.001`` whatever digits a project writes: the name a version
        is **recorded** under (who saved it, when, why). It never changes,
        so the notes of a version survive a change of digits."""
        return f"v{self[0]:0{MAJOR_PAD}d}.{self[1]:0{MINOR_PAD}d}"

    def __str__(self) -> str:
        return self.text

    def __repr__(self) -> str:
        return f"Version({self[0]}, {self[1]})"

    def __eq__(self, other) -> bool:
        if isinstance(other, int) and not isinstance(other, bool):
            return tuple(self) == (other, 0)
        return tuple(self) == tuple(other) if isinstance(other, tuple) else NotImplemented

    def __ne__(self, other) -> bool:
        eq = self.__eq__(other)
        return eq if eq is NotImplemented else not eq

    def __hash__(self) -> int:
        return hash(tuple(self))

    def bump(self, part: str = "minor") -> "Version":
        """The next version: ``minor`` -> x.y+1, ``major`` -> x+1.001 (a new
        take starts at its first save)."""
        if part == "major":
            return Version(self[0] + 1, 1)
        if part == "minor":
            return Version(self[0], self[1] + 1)
        raise NamingError(f"Unknown version part '{part}', expected major/minor")

    @classmethod
    def parse(cls, text) -> "Version":
        """``"v01.001"``, ``"1.1"``, ``"v0003"``, ``3`` -> Version. An early
        three-number ``"v2.0.1"`` reads as ``2.0``."""
        if isinstance(text, Version):
            return text
        if isinstance(text, int):
            return cls(text)
        raw = str(text).strip().lstrip("vV")
        parts = raw.split(".")
        if not parts or not all(p.isdigit() for p in parts) or len(parts) > 3:
            raise NamingError(f"Cannot read version '{text}': expected v01.001 or v0002")
        return cls(*[int(p) for p in parts[:2]])


class PaddedVersion(Version):
    """A version of a project that writes its numbers on other digits than
    THE PROTOCOL's (``v001.0001``): the same two numbers — it compares,
    sorts and is recorded exactly as a :class:`Version` — but its ``text``
    is the project's spelling, in file names and on screen. Handed out by
    the project's naming convention (``core/convention.py``)."""

    def __new__(cls, major=1, minor=0, pads=(MAJOR_PAD, MINOR_PAD)):
        if isinstance(major, (tuple, list)):
            major, minor = (list(major) + [0, 0])[:2]
        self = tuple.__new__(cls, (int(major), int(minor)))
        self.pads = (int(pads[0]), int(pads[1]))
        return self

    @property
    def text(self) -> str:
        return f"v{self[0]:0{self.pads[0]}d}.{self[1]:0{self.pads[1]}d}"

    def bump(self, part: str = "minor") -> "PaddedVersion":
        nxt = Version(self[0], self[1]).bump(part)
        return PaddedVersion(nxt[0], nxt[1], self.pads)


FIRST_VERSION = Version(1, 1)

# ``_v01.001.ext`` (the older ``_v0002.ext`` and the early ``_v2.0.1.ext``
# too); the extension may be compound (``.bgeo.sc``).
_SCENE_VERSION_RE = re.compile(r"_v(\d+(?:\.\d+){0,2})((?:\.\w+)+)$")
_LOOSE_VERSION_RE = re.compile(
    r"(?:^|[_.\-\s])v(\d+(?:\.\d+){0,2})(?=[_.\-\s]|$)", re.IGNORECASE)


def guess_version(filename: str) -> Version | None:
    """Best-effort version from any filename (``foo_v003.blend``,
    ``shot-V12.ma``, ``x_v02.001.hip``): the last ``v…`` token, or ``None``."""
    found = _LOOSE_VERSION_RE.findall(filename)
    return Version.parse(found[-1]) if found else None


def build_scene_filename(
    entity_name: str,
    department: str,
    task: str,
    version,
    extension: str,
) -> str:
    """Build a scene filename: ``entityName_department_task_vMM.mmm.ext``.

    >>> build_scene_filename("ADP_char_spaceMarine", "modeling", "main", Version(2, 1), ".hip")
    'ADP_char_spaceMarine_modeling_main_v02.001.hip'
    >>> build_scene_filename("ADP_char_spaceMarine", "modeling", "main", 3, ".hip")
    'ADP_char_spaceMarine_modeling_main_v03.000.hip'
    """
    version = Version.parse(version)
    if version.major <= 0 and version.minor <= 0:
        raise NamingError("Version must be positive")
    dept = department.lower()
    tsk = task.lower()
    if not extension.startswith("."):
        extension = "." + extension
    ext = extension.lstrip(".")
    return f"{entity_name}_{dept}_{tsk}_{version.text}.{ext}"


def split_scene_version(filename: str) -> tuple:
    """Cut a scene file name at its version: ``(what comes before, the
    Version, the extension)`` — ``("hero_modeling_main", Version(2, 1),
    ".hip")``. The version always closes the name, whatever a project puts
    before it (``core/convention.py``)."""
    m = _SCENE_VERSION_RE.search(filename)
    if not m:
        raise NamingError(f"Cannot parse scene filename '{filename}': expected ..._v01.001.ext")
    if len(m.group(2)) > 12:   # "_v1.this.is.not.an.extension"
        raise NamingError(f"Cannot parse scene filename '{filename}': odd extension")
    return filename[: m.start()], Version.parse(m.group(1)), m.group(2)


def parse_scene_filename(filename: str) -> dict:
    """Parse a scene filename into its components.

    Returns dict with keys: entity_name, department, task, version
    (a :class:`Version`), extension. ``v01.001``, the old padded ``v0003``
    (read as ``3.0``) and the early three-number ``v2.0.1`` (``2.0``) are all
    accepted.

    >>> parse_scene_filename("ADP_char_spaceMarine_modeling_main_v02.001.hip")["version"]
    Version(2, 1)
    """
    prefix, version, extension = split_scene_version(filename)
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

# XXX_cat_name[_variant]_res_TYPE_colorSpace[.UDIM].ext — read left to right
# on fixed shapes, so a variant (``_1A``) or a mask (``ISO_eyes``) can never
# be mistaken for the resolution or the type.
# what follows the asset's name in a texture name: the same in every project
# (a project that changes its asset pattern changes the head, never this tail)
TEXTURE_TAIL = (
    r"_(?P<res>\d+K)"
    r"_(?P<type>ISO_[A-Za-z0-9]+|[A-Z][A-Z0-9]*)"
    r"_(?P<cs>[A-Za-z0-9][A-Za-z0-9_-]*?)"
    r"(?:\.(?P<udim>\d{4}))?"
    r"\.(?P<ext>tiff?|exr|tx|rat)"
)
_TEXTURE_RE = re.compile(
    r"^(?P<abbr>[A-Z]{3,})_(?P<cat>[a-z]+)_(?P<name>[a-z][a-zA-Z0-9]*)"
    r"(?:_(?P<variant>[0-4][A-Z]))?"
    + TEXTURE_TAIL + r"$"
)
TEXTURE_EXTENSIONS = (".tif", ".tiff", ".exr", ".tx", ".rat")
MAX_TEXTURE_RESOLUTION = 4            # in K: the convention's ceiling
HIGH_BIT_TEXTURE_TYPES = ("NRM", "BMP", "DISP")   # 32-bit; everything else 8-bit


# A map a project adds to the convention's own (``DIFF2``, ``DIRT``): capital
# letters and digits, a letter first, 2 to 8 characters. ``ISO…`` stays the
# mask's.
_CUSTOM_TEXTURE_TYPE_RE = re.compile(r"^(?!ISO)[A-Z][A-Z0-9]{1,7}$")


def is_custom_texture_type(token: str) -> bool:
    """Can *token* be a map a project adds — the right shape, and not
    already one of the convention's?"""
    token = token or ""
    return bool(_CUSTOM_TEXTURE_TYPE_RE.match(token)) and token not in TEXTURE_TYPES


def is_texture_type(token: str, extra=()) -> bool:
    """A map token: one of the convention's (``DIFF`` … ``TCK``),
    ``ISO_<name>``, or one of *extra* — the maps the project added."""
    return (token in TEXTURE_TYPES or token in (extra or ())
            or bool(re.fullmatch(r"ISO_[A-Za-z0-9]+", token or "")))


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
    if not is_texture_type(tex_type):
        raise NamingError(f"Invalid texture type '{tex_type}'")
    return f"{abbr}_{cat}_{asset_name}_{resolution}_{tex_type}_{color_space}.{udim}.tif"


def parse_texture_name(filename: str, extra=()) -> dict:
    """Parse a texture filename into its components.

    Returns a dict with keys: abbreviation, category, asset_name, variant
    (``"1A"`` or ``""``), resolution (``"4K"``), texture_type (``"DIFF"``,
    ``"ISO_eyes"``), color_space, udim (``1001``, or ``None`` for a map
    without UDIMs) and extension (``".tif"``).

    >>> parse_texture_name("ADP_char_spaceMarine_4K_DIFF_ACEScg.1001.tif")["texture_type"]
    'DIFF'
    """
    m = _TEXTURE_RE.match(filename)
    if not m:
        raise NamingError(f"Cannot parse texture name '{filename}'")
    if not is_texture_type(m.group("type"), extra):
        raise NamingError(f"Unknown texture type '{m.group('type')}' in '{filename}'")
    udim = m.group("udim")
    return {
        "abbreviation": m.group("abbr"),
        "category": m.group("cat"),
        "asset_name": m.group("name"),
        "variant": m.group("variant") or "",
        "resolution": m.group("res"),
        "texture_type": m.group("type"),
        "color_space": m.group("cs"),
        "udim": int(udim) if udim else None,
        "extension": "." + m.group("ext"),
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
    r"^([A-Z]{3,})_(sq\d{4})_(sh\d{4})_(\w+)_v(\d{4})_(\w+)\.\$F4\.exr$"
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
