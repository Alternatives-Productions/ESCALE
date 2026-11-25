"""Paths in DERIVE: ``$ESCALE_PROJECT`` in the graph, relative paths in USD.

Two rules keep a package working on every machine (``/mnt/projects/...`` on
one, ``D:\\...`` on another):

- **In the graph** (Import and Write parameters, the graph's context) a path
  inside the project is stored as ``$ESCALE_PROJECT/03_production/...``
  and expanded against the project root of the machine that cooks it.
- **In the USD files** DERIVE writes, every path is relative to the file
  that contains it (``@../../usdModeling/v02/..._v003.usd@``). Plain USD,
  Houdini and Maya all resolve those without any setup.
"""

from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath

VARIABLE = "ESCALE_PROJECT"

# $ESCALE_PROJECT or ${ESCALE_PROJECT}, followed by a separator or the end
_TOKEN_RE = re.compile(r"^\$(?:ESCALE_PROJECT|\{ESCALE_PROJECT\})(?=[/\\]|$)")


def expand(text: str, root: Path | str) -> Path:
    """The real path of *text* on this machine: ``$ESCALE_PROJECT/...`` and
    bare relative paths are taken from the project *root*; an absolute path
    is kept as it is."""
    text = str(text or "").strip()
    if not text:
        raise ValueError("empty path")
    m = _TOKEN_RE.match(text)
    if m:
        rest = text[m.end():].lstrip("/\\")
        return Path(root) / rest if rest else Path(root)
    path = Path(text)
    return path if path.is_absolute() else Path(root) / path


def contract(path: Path | str, root: Path | str) -> str:
    """*path* as the graph stores it: ``$ESCALE_PROJECT/...`` when it lies
    inside the project, else the absolute path (forward slashes)."""
    full = os.path.abspath(str(path))
    base = os.path.abspath(str(root))
    try:
        rel = os.path.relpath(full, base)
    except ValueError:            # another drive on Windows
        return Path(full).as_posix()
    if rel == os.curdir:
        return f"${VARIABLE}"
    if rel.startswith(os.pardir):
        return Path(full).as_posix()
    return f"${VARIABLE}/{Path(rel).as_posix()}"


def relative_asset_path(target: Path | str, from_dir: Path | str) -> str | None:
    """How a USD file in *from_dir* should point at *target*: ``./x.usd`` or
    ``../../x.usd`` (forward slashes on every OS — USD's own spelling).
    ``None`` when no relative path exists (another drive on Windows)."""
    try:
        rel = os.path.relpath(os.path.abspath(str(target)), os.path.abspath(str(from_dir)))
    except ValueError:
        return None
    rel = PurePosixPath(Path(rel).as_posix()).as_posix()
    return rel if rel.startswith("../") else f"./{rel}"
