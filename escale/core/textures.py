"""Texture sets on disk and the **Texture Array** built from them.

An asset's textures live in ``<asset>/textures/v####/`` — a texture set is
versioned as a whole (THE PROTOCOL note *5 Textures*). Every file is named
``XXX_cat_name[_var]_res_TYPE_colorSpace.$UDIM.tif`` (see
:func:`escale.core.naming.parse_texture_name`).

A Texture Array packs one version folder into **one entry per map token**
(``DIFF``, ``NRM``, ``ISO_eyes``…), so lookdev asks for ``[DIFF]`` instead of
a file path, and a new texture version changes the array, not the shaders.
Each entry knows its file pattern (``….<UDIM>.tif`` — USD's spelling of
the UDIM tile), its colour space (read from the name, so nobody has to ask
the texturing artist), its resolution and its UDIM tiles.

When a folder holds several resolutions of a map (LOD textures), the array
takes the one asked for, else the largest. Anything that does not follow the
convention is left out with a warning — never silently.

**A texture set on the Export page.** The sets stay where they are — the
asset's ``textures`` folder, which the Library also shows — and nothing is
copied. But a set is something lookdev *uses*, like a publish: so
:func:`texture_sets` hands them over shaped like publishes, for the Export
page to list them as the product ``textureSet`` (`PRODUCT`), and
:func:`set_published` puts the **PUBLISH** tag on the one in use. *Version
"publish"* (`version_folder`, `texture_array`) is that set — the newest
tagged one, else the latest: the same rule as every import of a publish.
The tag is kept in the set folder's own ``.escale.yaml``.

Pure Python: no Qt, no USD. DERIVE's *Import textures* node writes the array
into USD; other tools can read it the same way.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from escale.core import naming
from escale.core.config import Config
from escale.core.exceptions import EscaleError

log = logging.getLogger(__name__)

UDIM_TOKEN = "<UDIM>"                 # how USD (and Houdini, Maya) write a tile
_VERSION_DIR_RE = re.compile(r"^v(\d+)$")


class TextureError(EscaleError):
    """No texture folder, no such version, or nothing usable in it."""


@dataclass
class TextureMap:
    """One entry of the array: every tile of one map at one resolution."""
    token: str                        # DIFF, NRM, ISO_eyes…
    pattern: Path                     # the folder + name with <UDIM> (or the file)
    color_space: str
    resolution: str                   # "4K"
    udims: tuple = ()                 # (1001, 1002…); () for a map without tiles
    files: tuple = ()

    @property
    def label(self) -> str:
        return naming.TEXTURE_TYPES.get(self.token, "Mask map" if self.token.startswith("ISO_")
                                        else self.token)


@dataclass
class TextureArray:
    asset: str                        # the asset's full name
    version: str                      # "v0003"
    folder: Path
    maps: dict = field(default_factory=dict)       # token -> TextureMap, convention order
    warnings: list = field(default_factory=list)

    def __getitem__(self, token: str) -> TextureMap:
        return self.maps[token]

    def __contains__(self, token: str) -> bool:
        return token in self.maps

    @property
    def tokens(self) -> list[str]:
        return list(self.maps)


@dataclass
class TextureSet:
    """One texture set (``textures/v0003/``), shaped like a publish
    (``core.publish.PublishInfo``) so the Export page lists it as it lists
    any product."""
    version: int                      # 3 — shown as the folder is called
    name: str                         # "v0003"
    path: Path                        # the set's folder
    files: list                       # every file of the set (not the system's)
    date: datetime
    comment: str = ""
    user: str = ""
    published: bool = False           # the PUBLISH tag: the set lookdev reads
    product_type: str = "textureSet"
    main: Path | None = None

    @property
    def main_files(self) -> list:
        """What stands for the set when it is dragged out: its folder."""
        return [self.path]


PRODUCT = "textureSet"                # how an asset's texture sets are called on the Export page
PUBLISHED_KEY = "published"           # sidecar of a set folder: the PUBLISH tag
PUBLISHED_BY_KEY = "published_note"   # … and who set it, when: {"by", "date"}
_NOTES_KEY = "notes"                  # sidecar of the textures folder: {"v0003": note} (the Library's)
TYPES_KEY = "texture_types"           # project config: {"DIFF2": "second base color"}


def project_texture_types(project) -> dict:
    """The maps a project added to the convention's own: ``{token: what it
    is}`` (``{"DIFF2": "second base color"}``), from its configuration."""
    try:
        raw = project.config.get(TYPES_KEY)
    except AttributeError:
        return {}
    if isinstance(raw, dict):
        pairs = raw.items()
    elif isinstance(raw, (list, tuple)):
        pairs = ((token, "") for token in raw)
    else:
        return {}
    return {str(t): str(label or "") for t, label in pairs
            if naming.is_custom_texture_type(str(t))}


def texture_types(asset) -> dict:
    """Every map *asset*'s textures may be: the convention's, then the ones
    its project added (``{token: what it is}``)."""
    return {**naming.TEXTURE_TYPES, **project_texture_types(getattr(asset, "project", None))}


def add_texture_type(project, token: str, label: str = "") -> bool:
    """Add a map to *project* (``DIFF2``, ``DIRT``…) and save its
    configuration: from then on the naming rule reads it like one of its
    own, in every asset. Capital letters and digits, a letter first, 2 to 8
    characters. Returns False when the project already has it. Raises
    :class:`TextureError` for a name that cannot be a map."""
    token = str(token or "").strip()
    if token in naming.TEXTURE_TYPES:
        return False
    if not naming.is_custom_texture_type(token):
        raise TextureError(
            f"'{token}' cannot be a map name: capital letters and digits, a letter "
            f"first, 2 to 8 characters (DIFF2, DIRT) — or ISO_<name> for a mask")
    have = project_texture_types(project)
    if token in have and (not label or have[token] == label):
        return False
    have[token] = str(label or have.get(token, "")).strip()
    project.config[TYPES_KEY] = have
    project.save_config()
    log.info("texture type %s added to project %s", token, getattr(project, "name", ""))
    return True


def _parse(asset, filename: str) -> dict:
    """`naming.parse_texture_name`, knowing the maps the asset's project added."""
    from escale.core import convention

    return convention.of(asset).parse_texture(filename, project_texture_types(asset.project))


def _res_k(res: str) -> int:
    return int(res[:-1])


def texture_versions(asset) -> list[tuple[int, Path]]:
    """``[(3, <asset>/textures/v0003), …]``, oldest first. Empty when the
    asset has no textures folder (shots never do)."""
    if not getattr(asset, "has_textures", False):
        return []
    root = asset.textures_path()
    if not root.is_dir():
        return []
    found = []
    for d in root.iterdir():
        m = _VERSION_DIR_RE.match(d.name)
        if d.is_dir() and m:
            found.append((int(m.group(1)), d))
    return sorted(found)


def version_folder(asset, version="latest") -> tuple[str, Path]:
    """The folder of texture *version* (``"latest"``, ``"publish"``,
    ``"v0003"``, ``3``) and its spelling. ``"publish"`` is the set that
    carries the PUBLISH tag (the newest, when several do), else the latest —
    `published_name` tells which of the two it was. Raises
    :class:`TextureError`."""
    versions = texture_versions(asset)
    if not versions:
        raise TextureError(f"{asset.full_name} has no texture version "
                           f"(expected {asset.full_name}/textures/v0001/…)")
    if version in (None, "", "latest"):
        num, folder = versions[-1]
        return folder.name, folder
    if str(version).strip().lower() == "publish":
        tagged = [folder for _num, folder in versions if _tagged(folder)]
        folder = tagged[-1] if tagged else versions[-1][1]
        return folder.name, folder
    try:
        wanted = int(str(version).lstrip("vV"))
    except ValueError:
        raise TextureError(f"Unreadable texture version {version!r} "
                           f"(publish, latest, or v0003)") from None
    for num, folder in versions:
        if num == wanted:
            return folder.name, folder
    have = ", ".join(f.name for _, f in versions)
    raise TextureError(f"{asset.full_name} has no texture version {version} (has {have})")


def _sidecar(folder: Path) -> dict:
    try:
        meta = Config.get_entity_metadata(folder)
    except Exception:                         # an unreadable note hides nothing
        log.warning("unreadable note in %s", folder, exc_info=True)
        return {}
    return meta if isinstance(meta, dict) else {}


def _tagged(folder: Path) -> bool:
    return bool(_sidecar(folder).get(PUBLISHED_KEY, False))


def texture_sets(asset) -> list[TextureSet]:
    """Every texture set of *asset*, oldest first, with its files, its
    note (who, what — as the Library shows them) and its PUBLISH tag."""
    versions = texture_versions(asset)
    if not versions:
        return []
    notes = _sidecar(asset.textures_path()).get(_NOTES_KEY)
    notes = notes if isinstance(notes, dict) else {}
    out = []
    for num, folder in versions:
        files = [f for f in sorted(folder.rglob("*")) if f.is_file() and not is_junk(f)]
        stamps = []
        for f in files:
            try:
                stamps.append(f.stat().st_mtime)
            except OSError:
                pass
        meta = _sidecar(folder)
        comment = notes.get(folder.name) if folder.name in notes else meta.get("comment", "")
        out.append(TextureSet(
            version=num, name=folder.name, path=folder, files=files,
            date=datetime.fromtimestamp(max(stamps)) if stamps else datetime.now(),
            comment=str(comment or ""), user=str(meta.get("user", "") or ""),
            published=bool(meta.get(PUBLISHED_KEY, False))))
    return out


def find_set(asset, version) -> TextureSet:
    """The set *version* (``3``, ``"v0003"``, ``"latest"``, ``"publish"``).
    Raises :class:`TextureError`."""
    _name, folder = version_folder(asset, version)
    return next(s for s in texture_sets(asset) if s.path == folder)


def published_name(asset) -> str:
    """``"v0003"`` — the set that carries the PUBLISH tag (the newest when
    several do), or ``""`` when none does: lookdev then reads the latest.
    Reads the notes only, not the files."""
    tagged = [folder.name for _num, folder in texture_versions(asset) if _tagged(folder)]
    return tagged[-1] if tagged else ""


def set_published(asset, version, published: bool = True, user: str = "") -> TextureSet:
    """Set (or remove) the **PUBLISH** tag on one texture set: the set
    lookdev reads (*version "publish"*), whatever newer set is still being
    painted. Kept in the set folder's ``.escale.yaml`` with who set it and
    when; several sets may carry it (the newest is read). Nothing is moved
    or copied. Raises :class:`TextureError` when the set does not exist."""
    if str(version).strip().lower() in ("", "latest", "publish"):
        raise TextureError("Name the texture set to tag (v0003)")
    found = find_set(asset, version)
    # who and when in one table of their own: taking the tag off empties it
    # (the sidecar is merged key by key, a key cannot be removed)
    who = {"by": user, "date": datetime.now().isoformat()} if published else {}
    try:
        Config.set_entity_metadata(found.path, {PUBLISHED_KEY: bool(published),
                                                PUBLISHED_BY_KEY: who})
    except OSError as exc:
        raise TextureError(f"The tag could not be written in {found.path}: {exc}") from exc
    log.info("%s textures %s: published=%s", asset.full_name, found.name, bool(published))
    found.published = bool(published)
    return found


def _belongs(parsed: dict, asset) -> bool:
    """The file names this asset (abbreviation, category, name, variant)."""
    variant = ""
    if getattr(asset, "variant", None):
        variant = f"{asset.variant['lod']}{asset.variant['geo']}"
    return (parsed["abbreviation"] == asset.project.abbreviation
            and parsed["category"] == asset.category
            and parsed["asset_name"] == asset.name
            and parsed["variant"] == variant)


def _order(token: str) -> tuple:
    types = list(naming.TEXTURE_TYPES)
    return (types.index(token), "") if token in types else (len(types), token)


def texture_array(asset, version="latest", resolution: str = "") -> TextureArray:
    """The Texture Array of *asset*'s texture *version*.

    *resolution* (``"2K"``) picks that resolution of every map that has it;
    a map without it (or ``""``) takes its largest. Raises
    :class:`TextureError` when there is no such folder or no usable map.
    """
    name, folder = version_folder(asset, version)
    array = TextureArray(asset.full_name, name, folder)
    # (token, res) -> {(colour space, ext): [(udim, path)]}
    groups: dict[tuple, dict] = {}
    for f in sorted(folder.iterdir(), key=lambda p: p.name):
        if not f.is_file() or f.name.startswith("."):
            continue
        if f.suffix.lower() not in naming.TEXTURE_EXTENSIONS:
            continue
        try:
            parsed = _parse(asset, f.name)
        except naming.NamingError as exc:
            array.warnings.append(f"skipped {f.name}: {exc}")
            continue
        if not _belongs(parsed, asset):
            array.warnings.append(f"skipped {f.name}: named for another asset")
            continue
        if _res_k(parsed["resolution"]) > naming.MAX_TEXTURE_RESOLUTION:
            array.warnings.append(f"{f.name}: {parsed['resolution']} is above the "
                                  f"{naming.MAX_TEXTURE_RESOLUTION}K maximum")
        key = (parsed["texture_type"], parsed["resolution"])
        variant = (parsed["color_space"], parsed["extension"])
        groups.setdefault(key, {}).setdefault(variant, []).append((parsed["udim"], f))

    tokens = sorted({t for t, _ in groups}, key=_order)
    for token in tokens:
        resolutions = sorted((r for t, r in groups if t == token), key=_res_k, reverse=True)
        res = resolution if resolution in resolutions else resolutions[0]
        if resolution and resolution not in resolutions:
            array.warnings.append(f"{token}: no {resolution} version, using {res}")
        variants = groups[(token, res)]
        (cs, ext), tiles = sorted(variants.items())[0]
        if len(variants) > 1:
            others = ", ".join(f"{c}{e}" for c, e in sorted(variants)[1:])
            array.warnings.append(f"{token} {res}: several files ({cs}{ext}, {others}) — "
                                  f"using {cs}{ext}")
        udims = tuple(sorted(u for u, _ in tiles if u is not None))
        first = tiles[0][1]
        if udims:
            stem = first.name.split(".")[0]
            pattern = folder / f"{stem}.{UDIM_TOKEN}{ext}"
        else:
            pattern = first
        array.maps[token] = TextureMap(token, pattern, cs, res, udims,
                                       tuple(p for _, p in sorted(tiles, key=lambda t: t[0] or 0)))
    if not array.maps:
        raise TextureError(f"No texture following the naming convention in {folder}"
                           + (f" ({len(array.warnings)} file(s) skipped)" if array.warnings else ""))
    return array


# ---------------------------------------------------------------------------
# Files outside the naming rule: found, guessed, renamed
# ---------------------------------------------------------------------------

COLOR_SPACES = ("ACEScg", "raw", "sRGB")          # the convention's three words
# maps that hold a colour (they take the project's colour space; the others are data: raw)
COLOR_TYPES = ("DIFF", "SPCC", "SSC", "TRAC", "TRLC", "EMIC")
RENAMED_KEY = "renamed"                           # sidecar of a set: {new name: {from, user, date}}
# files the system leaves behind: never listed, never counted
JUNK_FILES = ("thumbs.db", "desktop.ini", "ehthumbs.db", ".ds_store")

_CS_WORDS = {"acescg": "ACEScg", "aces": "ACEScg", "srgb": "sRGB", "raw": "raw",
             "data": "raw", "noncolor": "raw", "utilityraw": "raw"}
# what other softwares call the maps (lowercase, no separator) -> the convention's token
_TYPE_WORDS = {
    "basecolor": "DIFF", "albedo": "DIFF", "diffuse": "DIFF", "color": "DIFF", "col": "DIFF",
    "ambientocclusion": "AO", "occlusion": "AO", "ao": "AO", "curvature": "CUR",
    "specular": "SPC", "spec": "SPC", "specularcolor": "SPCC", "speccolor": "SPCC",
    "roughness": "SPCR", "rough": "SPCR", "specularroughness": "SPCR",
    "metallic": "MTL", "metalness": "MTL", "metal": "MTL",
    "normal": "NRM", "nor": "NRM", "nrml": "NRM", "bump": "BMP",
    "height": "DISP", "displacement": "DISP", "disp": "DISP",
    "opacity": "OPA", "alpha": "OPA",
    "subsurface": "SSS", "scattering": "SSS", "subsurfacecolor": "SSC", "sssc": "SSC",
    "subsurfaceradius": "SSR", "transmission": "TRA", "transmissioncolor": "TRAC",
    "translucency": "TRL", "translucencycolor": "TRLC",
    "emission": "EMI", "emissive": "EMIC", "emissioncolor": "EMIC", "emissivecolor": "EMIC",
    "position": "POS", "thickness": "TCK",
}
_PIXELS = {1024: "1K", 2048: "2K", 4096: "4K", 8192: "8K"}
_UDIM_END_RE = re.compile(r"[._](1\d{3})$")
_UV_END_RE = re.compile(r"[._]u(\d{1,2})_v(\d{1,2})$", re.IGNORECASE)
_NUMBERED_TYPE_RE = re.compile(r"^([A-Za-z]+?)(\d+)$")
_CS_OK_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*$")


@dataclass
class TextureGuess:
    """What can be read in a file name that does not follow the rule."""
    resolution: str = ""              # "4K", or "" when the name does not say
    texture_type: str = ""            # the convention's token it most likely is, or ""
    said_type: str = ""               # the word the name really carries ("DIFF2", "BaseColor")
    color_space: str = ""             # "ACEScg" / "raw" / "sRGB", or ""
    udim: int | None = None
    extension: str = ""


def _split_ext(filename: str) -> tuple[str, str]:
    ext = Path(filename).suffix
    return (filename[: -len(ext)], ext.lower()) if ext else (filename, "")


def _tile_of(stem: str) -> tuple[str, int | None]:
    """``("name", 1002)`` from ``name.1002`` / ``name_1002`` / ``name_u2_v1``."""
    m = _UDIM_END_RE.search(stem)
    if m:
        return stem[: m.start()], int(m.group(1))
    m = _UV_END_RE.search(stem)
    if m:
        u, v = int(m.group(1)), int(m.group(2))
        base = 0 if (u == 0 or v == 0) else 1
        return stem[: m.start()], 1001 + (u - base) + 10 * (v - base)
    return stem, None


def _type_word(word: str, extra=()) -> tuple[str, str]:
    """``(token, said)`` for one word of a name: an exact token, another
    software's name for a map, or a token with a number stuck to it."""
    if word in naming.TEXTURE_TYPES or word in extra:
        return word, word                            # the convention's, or the project's own
    low = word.lower()
    if low in _TYPE_WORDS:
        return _TYPE_WORDS[low], word
    if word.isalpha() and len(word) >= 3 and word.upper() in naming.TEXTURE_TYPES:
        return word.upper(), word                    # "diff", "Nrm"
    m = _NUMBERED_TYPE_RE.match(word)
    if m:
        token, _said = _type_word(m.group(1), extra)
        if token:
            return token, word                       # "DIFF2": most likely a DIFF
    return "", ""


def guess_texture(filename: str, prefix: str = "", extra=()) -> TextureGuess:
    """Read what a wrongly named texture most likely is: its resolution,
    map, colour space and tile — tolerant of other softwares' words
    (``BaseColor``, ``Roughness``), of pixel sizes (``4096``) and of a number
    stuck to the map (``DIFF2``). The words are read **from the right**, so
    an asset called ``metalCrate`` is not taken for a metalness map;
    *prefix* (the asset's full name) is set aside when the name starts with it;
    *extra* are the maps the project added (read exactly, like the rule's own)."""
    stem, ext = _split_ext(Path(filename).name)
    stem, udim = _tile_of(stem)
    if prefix and stem.startswith(prefix + "_"):
        stem = stem[len(prefix) + 1:]
    guess = TextureGuess(udim=udim, extension=ext)
    words = [w for w in re.split(r"[_\-. ]+", stem) if w]
    used: set = set()
    for i in range(len(words) - 1, -1, -1):
        word, low = words[i], words[i].lower()
        if not guess.resolution:
            m = re.fullmatch(r"(\d+)[kK]", word)
            if m:
                guess.resolution = f"{int(m.group(1))}K"
                used.add(i)
                continue
            if word.isdigit() and int(word) in _PIXELS:
                guess.resolution = _PIXELS[int(word)]
                used.add(i)
                continue
        if not guess.color_space and low in _CS_WORDS:
            guess.color_space = _CS_WORDS[low]
            used.add(i)
            continue
    for i in range(len(words) - 1, -1, -1):
        if i in used:
            continue
        if i > 0 and words[i - 1] == "ISO" and re.fullmatch(r"[A-Za-z0-9]+", words[i]):
            guess.texture_type = guess.said_type = f"ISO_{words[i]}"
            break
        if i > 0 and (i - 1) not in used:            # "Base_Color", "Specular_Roughness"
            token, _said = _type_word(words[i - 1] + words[i], extra)
            if token and (words[i - 1] + words[i]).lower() in _TYPE_WORDS:
                guess.texture_type, guess.said_type = token, f"{words[i - 1]}_{words[i]}"
                break
        token, said = _type_word(words[i], extra)
        if token:
            guess.texture_type, guess.said_type = token, said
            break
    if not guess.said_type:                          # an all-caps word nobody knows: say it
        for i in range(len(words) - 1, -1, -1):
            if i not in used and re.fullmatch(r"[A-Z]{2,}\d*", words[i]):
                guess.said_type = words[i]
                break
    return guess


def default_color_space(asset, texture_type: str) -> str:
    """A colour map takes the project's colour space, a data map is ``raw``."""
    if str(texture_type or "").rstrip("0123456789") in COLOR_TYPES:      # DIFF2 is a colour too
        try:
            return str(asset.project.config.get("colorspace", "") or "ACEScg")
        except AttributeError:
            return "ACEScg"
    return "raw"


def texture_filename(asset, resolution: str, texture_type: str, color_space: str,
                     udim=None, extension: str = ".tif", allow=()) -> str:
    """The convention's name of one of *asset*'s textures:
    ``ADP_char_hero_4K_DIFF_ACEScg.1001.tif``. *udim* may be a tile number,
    a token (``"<UDIM>"``) or None (a map without tiles). *allow*: map
    names accepted on top of the project's (one about to be added). Raises
    :class:`TextureError` for a part the rule refuses."""
    resolution = str(resolution or "").strip().upper()
    texture_type = str(texture_type or "").strip()
    color_space = str(color_space or "").strip()
    extension = str(extension or "").lower()
    if not re.fullmatch(r"\d+K", resolution):
        raise TextureError(f"The resolution must be like 4K (got '{resolution}')")
    if not naming.is_texture_type(
            texture_type, [*project_texture_types(asset.project), *(allow or ())]):
        raise TextureError(f"'{texture_type}' is not a texture type "
                           f"(DIFF, SPCR, NRM… ISO_<name>, or a map added to the project)")
    if not _CS_OK_RE.match(color_space):
        raise TextureError(f"The colour space must be one word (got '{color_space}')")
    if extension not in naming.TEXTURE_EXTENSIONS:
        raise TextureError(f"{extension or 'no extension'} is not a texture format "
                           f"({', '.join(naming.TEXTURE_EXTENSIONS)})")
    tile = "" if udim in (None, "") else f".{udim}"
    return f"{asset.full_name}_{resolution}_{texture_type}_{color_space}{tile}{extension}"


@dataclass
class StrayTexture:
    """Files of a texture set that the Texture Array does not take: one map
    (every tile of it), why, and what it could be called."""
    name: str                         # as it is on disk; tiles as "<UDIM>"
    files: tuple = ()
    udims: tuple = ()                 # (1001, 1002…); () for a map without tiles
    reason: str = ""                  # "does not start with ADP_char_hero · DIFF2 is not a texture type"
    guess: TextureGuess = field(default_factory=TextureGuess)
    proposed: str = ""                # the convention's name for it ("…<UDIM>.tif"), "" if unsure
    renamable: bool = True            # False: a format the convention has no name for
    folder: Path | None = None        # the set's folder (the file may sit in a sub-folder of it)


def _why(asset, filename: str, guess: TextureGuess) -> str:
    try:
        parsed = _parse(asset, filename)
    except naming.NamingError:
        parsed = None
    if parsed is not None and _belongs(parsed, asset):
        return "named by the rule"
    if parsed is not None:                           # a good name… for another asset
        other = "_".join(p for p in (parsed["abbreviation"], parsed["category"],
                                     parsed["asset_name"], parsed["variant"]) if p)
        return f"named for {other}, not for {asset.full_name}"
    if guess.extension not in naming.TEXTURE_EXTENSIONS:
        return (f"{guess.extension or 'no extension'} is not a texture format "
                f"({', '.join(e.lstrip('.') for e in naming.TEXTURE_EXTENSIONS)})")
    why = []
    if not Path(filename).name.startswith(asset.full_name + "_"):
        why.append(f"does not start with {asset.full_name}")
    if not guess.resolution:
        why.append("no resolution (4K)")
    if not guess.said_type:
        why.append("no texture type (DIFF, SPCR…)")
    elif guess.said_type != guess.texture_type:
        why.append(f"{guess.said_type} is not a texture type"
                   + (f" (closest: {guess.texture_type})" if guess.texture_type else ""))
    if not guess.color_space:
        why.append("no colour space (ACEScg, raw, sRGB)")
    return " · ".join(why) or "not in the order the rule asks"


def propose_name(asset, stray: StrayTexture, texture_type: str = "", resolution: str = "",
                 color_space: str = "") -> str:
    """The convention's name for a stray map (tiles as ``<UDIM>``), from what
    its name says, completed by what is given. ``""`` when a part is still
    missing or the format has no name in the rule."""
    g = stray.guess
    texture_type = texture_type or g.texture_type
    resolution = resolution or g.resolution
    if not (texture_type and resolution and stray.renamable):
        return ""
    color_space = color_space or g.color_space or default_color_space(asset, texture_type)
    try:
        return texture_filename(asset, resolution, texture_type, color_space,
                                UDIM_TOKEN if stray.udims else None, g.extension)
    except TextureError:
        return ""


def is_junk(path) -> bool:
    """A file the system left there (``Thumbs.db``, ``.DS_Store``) or a
    hidden one: not a resource."""
    name = Path(path).name
    return name.startswith(".") or name.lower() in JUNK_FILES


def stray_textures(asset, version="latest") -> list[StrayTexture]:
    """Everything a texture set holds that the Texture Array skips — a name
    off the rule, a name for another asset, another file format, a file in
    a sub-folder of the set — one entry per map (its tiles together), with
    the reason and a proposed name. **Every file of the set is either in
    the array or here**: nothing disappears. Empty when the set is clean.
    Raises :class:`TextureError` when there is no such set."""
    _name, folder = version_folder(asset, version)
    groups: dict = {}
    for f in sorted(folder.rglob("*"), key=lambda p: str(p).lower()):
        if not f.is_file() or is_junk(f) or any(
                part.startswith(".") for part in f.relative_to(folder).parts[:-1]):
            continue
        deep = f.parent != folder
        if not deep:
            try:
                if _belongs(_parse(asset, f.name), asset):
                    continue                         # a texture of the array
            except naming.NamingError:
                pass
        stem, ext = _split_ext(f.name)
        base, udim = _tile_of(stem)
        groups.setdefault((f.parent, base, ext), []).append((udim, f))
    out: list[StrayTexture] = []
    for (parent, base, ext), members in groups.items():
        members.sort(key=lambda m: (m[0] or 0, m[1].name))
        udims = tuple(u for u, _f in members if u is not None)
        tiled = len(udims) == len(members)
        first = members[0][1]
        guess = guess_texture(first.name, asset.full_name, project_texture_types(asset.project))
        sub = "" if parent == folder else parent.relative_to(folder).as_posix() + "/"
        stray = StrayTexture(
            name=sub + (f"{base}.{UDIM_TOKEN}{ext}" if tiled else first.name),
            files=tuple(f for _u, f in members), udims=udims if tiled else (),
            guess=guess, renamable=ext in naming.TEXTURE_EXTENSIONS, folder=folder)
        stray.reason = _why(asset, first.name, guess)
        if sub:                                      # the array only reads the set's own folder
            where = (f"in the sub-folder {sub.rstrip('/')} (a set's textures sit "
                     f"directly in {folder.name})")
            stray.reason = where if stray.reason == "named by the rule" \
                else f"{where} · {stray.reason}"
        stray.proposed = propose_name(asset, stray)
        out.append(stray)
    return out


def rename_stray(asset, stray: StrayTexture, texture_type: str = "", resolution: str = "",
                 color_space: str = "", user: str = "") -> list[tuple[Path, Path]]:
    """Give a stray map its name in the convention — every tile of it, on
    disk. The parts not given are the ones its name says. **Nothing is ever
    overwritten**: a name already taken, or the same map already there in
    another colour space or format, is refused before anything moves; a
    rename that fails half-way is undone. What each file was called is kept
    in the set's sidecar. Returns ``[(old, new)]``."""
    g = stray.guess
    texture_type = texture_type or g.texture_type
    resolution = resolution or g.resolution
    color_space = color_space or g.color_space or default_color_space(asset, texture_type)
    if not stray.files:
        raise TextureError("Nothing to rename")
    folder = Path(stray.folder) if stray.folder else Path(stray.files[0]).parent
    tiles = list(stray.udims) if stray.udims else [None] * len(stray.files)
    if len(stray.files) > 1 and not stray.udims:
        raise TextureError(f"{stray.name}: several files and no tile number to tell them apart")
    pairs = [(Path(f), folder / texture_filename(asset, resolution, texture_type, color_space,
                                                 udim, g.extension))
             for f, udim in zip(stray.files, tiles)]
    taken = [new.name for _old, new in pairs if new.exists()]
    if taken:
        raise TextureError(f"Already there: {', '.join(taken[:3])}"
                           + ("…" if len(taken) > 3 else ""))
    mine = {new.name for _old, new in pairs}
    for other in folder.iterdir():                   # the same map, spelled another way
        if not other.is_file() or other.name in mine:
            continue
        try:
            parsed = _parse(asset, other.name)
        except naming.NamingError:
            continue
        if _belongs(parsed, asset) and parsed["texture_type"] == texture_type \
                and parsed["resolution"] == resolution.upper() \
                and (parsed["color_space"], parsed["extension"]) != (color_space, g.extension):
            raise TextureError(
                f"{texture_type} {resolution} is already in this set as "
                f"{parsed['color_space']}{parsed['extension']} ({other.name})")
    done: list[tuple[Path, Path]] = []
    try:
        for old, new in pairs:
            old.rename(new)
            done.append((old, new))
    except OSError as exc:
        for old, new in reversed(done):              # put everything back
            try:
                new.rename(old)
            except OSError:
                pass
        raise TextureError(f"Cannot rename {old.name}: {exc}") from exc
    try:
        meta = Config.get_entity_metadata(folder)
        table = meta.get(RENAMED_KEY) if isinstance(meta, dict) else None
        table = dict(table) if isinstance(table, dict) else {}
        stamp = datetime.now().isoformat(timespec="seconds")
        for old, new in done:
            table[new.name] = {"from": old.name, "user": user, "date": stamp}
        Config.set_entity_metadata(folder, {RENAMED_KEY: table})
    except Exception:                                # the note is a comfort, not a condition
        log.debug("could not note the renames in %s", folder, exc_info=True)
    log.info("renamed %d texture file(s) of %s to the convention", len(done), asset.full_name)
    return done

