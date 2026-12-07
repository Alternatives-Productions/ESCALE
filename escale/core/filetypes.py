"""Which software a file belongs to, from its extension.

One table, ``DCC_TYPES``: id -> (label, extensions) — the studio's software
and nothing else; the Production browser lists only these files. ``detect``
returns ``other`` for anything else. Extensions are matched on the full
compound suffix first then the last one, case-insensitively.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# id: (label, extensions) — THE PROTOCOL's software list (shown on the naming
# convention page, chapter "Scene files"). Order = display order.
DCC_TYPES: dict[str, tuple[str, tuple[str, ...]]] = {
    "houdini": ("Houdini", (".hip", ".hipnc", ".hiplc", ".hda", ".hdanc", ".hdalc")),
    "maya": ("Maya", (".ma", ".mb")),
    "blender": ("Blender", (".blend",)),
    "max": ("3ds Max", (".max",)),
    "mari": ("Mari", (".mri",)),
    "painter": ("Substance Painter", (".spp",)),
    "designer": ("Substance Designer", (".sbs", ".sbsar")),
    "instamat": ("InstaMAT", (".imat", ".instamat", ".imp")),
    "photoshop": ("Photoshop", (".psd", ".psb")),
    "nuke": ("Nuke", (".nk", ".nknc", ".nkind")),
    "resolve": ("DaVinci Resolve", (".drp", ".drt", ".dra")),
}

OTHER = ("other", "Other")

_BY_EXT: dict[str, str] = {
    ext: dcc for dcc, (_label, exts) in DCC_TYPES.items() for ext in exts
}


@dataclass(frozen=True)
class FileType:
    id: str
    label: str
    extension: str

    @property
    def known(self) -> bool:
        return self.id != OTHER[0]


def detect(path: Path | str) -> FileType:
    """The DCC/type of *path* from its extension (``other`` if unknown)."""
    name = Path(path).name.lower()
    suffixes = Path(name).suffixes
    # compound first (.bgeo.sc), then the plain last suffix
    for count in (2, 1):
        if len(suffixes) >= count:
            ext = "".join(suffixes[-count:])
            dcc = _BY_EXT.get(ext)
            if dcc is not None:
                return FileType(dcc, DCC_TYPES[dcc][0], ext)
    return FileType(OTHER[0], OTHER[1], suffixes[-1] if suffixes else "")


def label(dcc_id: str) -> str:
    return DCC_TYPES[dcc_id][0] if dcc_id in DCC_TYPES else OTHER[1]
