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

Pure Python: no Qt, no USD. DERIVE's *Import textures* node writes the array
into USD; other tools can read it the same way.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from escale.core import naming
from escale.core.exceptions import EscaleError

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
    """The folder of texture *version* (``"latest"``, ``"v0003"``, ``3``)
    and its spelling. Raises :class:`TextureError`."""
    versions = texture_versions(asset)
    if not versions:
        raise TextureError(f"{asset.full_name} has no texture version "
                           f"(expected {asset.full_name}/textures/v0001/…)")
    if version in (None, "", "latest"):
        num, folder = versions[-1]
        return folder.name, folder
    try:
        wanted = int(str(version).lstrip("vV"))
    except ValueError:
        raise TextureError(f"Unreadable texture version {version!r} "
                           f"(latest, or v0003)") from None
    for num, folder in versions:
        if num == wanted:
            return folder.name, folder
    have = ", ".join(f.name for _, f in versions)
    raise TextureError(f"{asset.full_name} has no texture version {version} (has {have})")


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
            parsed = naming.parse_texture_name(f.name)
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
