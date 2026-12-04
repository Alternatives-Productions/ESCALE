"""Preview images for media files Qt cannot show itself (movies, EXR).

:func:`media_thumbnail` returns an image file the GUI can draw for any
media file: a PNG/JPG/TIFF is its own preview; a movie or an EXR frame is
turned into a small JPEG by an external tool — **ffmpeg** first (movies and
EXR), else **oiiotool** (OpenImageIO, images only) — and cached in the
user's cache folder, keyed by the file's path, size and modification time,
so each file is converted once. No tool installed -> ``None`` and the GUI
keeps its generated placeholder.

The conversion runs a subprocess and can take a second: call
:func:`media_thumbnail` off the GUI thread (the Media page does), and use
:func:`cached_thumbnail` for the instant, never-converting lookup.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
from pathlib import Path

from escale.core.osutil import is_windows, no_window, user_cache_dir

log = logging.getLogger(__name__)

QT_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}   # drawn as is
MOVIE_EXT = {".mov", ".mp4", ".avi", ".mkv", ".webm", ".m4v", ".mxf"}
THUMB_WIDTH = 640
_TIMEOUT = 20          # seconds — a stuck decoder must not hold a worker forever


def cache_dir() -> Path:
    """``$ESCALE_THUMB_CACHE``, else ``thumbs/`` in the user cache folder
    (``~/.cache/escale/thumbs``, ``%LOCALAPPDATA%\\ESCALE\\thumbs`` on
    Windows — see :func:`escale.core.osutil.user_cache_dir`)."""
    override = os.environ.get("ESCALE_THUMB_CACHE")
    if override:
        return Path(override)
    return user_cache_dir() / "thumbs"


def _key(path: Path) -> str | None:
    try:
        st = path.stat()
    except OSError:
        return None
    raw = f"{path.resolve()}|{st.st_size}|{int(st.st_mtime)}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def cached_thumbnail(path) -> Path | None:
    """The preview if it needs no conversion or is already cached; never
    runs a tool (safe on the GUI thread)."""
    path = Path(path)
    if path.suffix.lower() in QT_IMAGE_EXT:
        return path if path.exists() else None
    key = _key(path)
    if key is None:
        return None
    out = cache_dir() / f"{key}.jpg"
    return out if out.exists() and out.stat().st_size > 0 else None


_TOOLS: dict[str, str | None] = {}      # name -> found inside other software (searched once)


def _exe(name: str) -> str:
    return f"{name}.exe" if is_windows() else name


def _tool_roots() -> list[Path]:
    """Folders of other software that ships these tools — Prism brings its
    own ffmpeg — so previews work without installing anything more."""
    home = Path.home()
    if is_windows():
        pf = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        return [pf / "Prism Pipeline", pf / "Prism2", pf / "Prism", Path(r"C:\Prism2"),
                Path(r"C:\Prism"), home / "Prism2", pf / "ffmpeg", Path(r"C:\ffmpeg")]
    return [home / "Prism2", home / "Prism", Path("/opt/Prism2"), Path("/opt/prism"),
            Path("/usr/local/Prism2")]


def _search(root: Path, exe: str, depth: int = 5) -> str | None:
    """*exe* somewhere under *root*, the usual places first, then a short
    walk (never deep: this runs on the artist's machine)."""
    for sub in ("Tools/FFmpeg/bin", "Tools/ffmpeg/bin", "Tools/FFmpeg", "bin", "Tools"):
        candidate = root / sub / exe
        if candidate.is_file():
            return str(candidate)
    frontier = [root]
    for _level in range(depth):
        nxt: list[Path] = []
        for folder in frontier:
            try:
                for child in folder.iterdir():
                    if child.name.lower() == exe.lower() and child.is_file():
                        return str(child)
                    if child.is_dir() and not child.name.startswith((".", "__")) \
                            and child.name.lower() not in ("pythonlibs", "plugins", "presets"):
                        nxt.append(child)
            except OSError:
                continue
        frontier = nxt
    return None


def tool_path(name: str) -> str | None:
    """Where ``ffmpeg`` / ``oiiotool`` is on this machine: ``$ESCALE_FFMPEG``
    / ``$ESCALE_OIIOTOOL`` when set, else the PATH, else inside a Prism
    install (that search is done once per session)."""
    override = os.environ.get(f"ESCALE_{name.upper()}", "")
    if override and Path(override).is_file():
        return override
    found = shutil.which(name)
    if found:
        return found
    if name not in _TOOLS:
        exe = _exe(name)
        hit = None
        for root in _tool_roots():
            try:
                if root.is_dir():
                    hit = _search(root, exe)
            except OSError:
                hit = None
            if hit:
                log.info("thumbnails: using %s", hit)
                break
        _TOOLS[name] = hit
    return _TOOLS[name]


def available_tool() -> str | None:
    """``ffmpeg`` or ``oiiotool`` when one is found (see :func:`tool_path`),
    else None."""
    for tool in ("ffmpeg", "oiiotool"):
        if tool_path(tool):
            return tool
    return None


def _ffmpeg_cmd(src: Path, out: Path) -> list[str]:
    cmd = [tool_path("ffmpeg") or "ffmpeg", "-nostdin", "-y", "-loglevel", "error"]
    if src.suffix.lower() == ".exr":
        # EXR is scene-linear: ask the decoder for sRGB, or it reads dark
        cmd += ["-apply_trc", "iec61966_2_1"]
    elif src.suffix.lower() in MOVIE_EXT:
        cmd += ["-ss", "0.5"]                 # past a black first frame
    cmd += ["-i", str(src), "-frames:v", "1",
            "-vf", f"scale={THUMB_WIDTH}:-2", "-q:v", "4", str(out)]
    return cmd


def _oiio_cmd(src: Path, out: Path) -> list[str] | None:
    if src.suffix.lower() in MOVIE_EXT:
        return None                           # oiiotool reads images only
    return [tool_path("oiiotool") or "oiiotool", str(src), "--resize", f"{THUMB_WIDTH}x0",
            "--colorconvert", "linear", "sRGB", "-o", str(out)]


def media_thumbnail(path) -> Path | None:
    """A drawable preview of *path* (see the module doc), converting and
    caching it if needed. ``None`` when the file is missing, no tool is
    installed, or the conversion fails."""
    path = Path(path)
    ready = cached_thumbnail(path)
    if ready is not None:
        return ready
    key = _key(path)
    if key is None:
        return None
    out = cache_dir() / f"{key}.jpg"
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log.warning("thumbnail cache unavailable (%s): %s", out.parent, exc)
        return None
    tmp = out.with_suffix(".part.jpg")
    for tool in ("ffmpeg", "oiiotool"):
        if not tool_path(tool):
            continue
        cmd = _ffmpeg_cmd(path, tmp) if tool == "ffmpeg" else _oiio_cmd(path, tmp)
        if cmd is None:
            continue
        try:
            subprocess.run(cmd, check=True, timeout=_TIMEOUT,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                           **no_window())
        except (OSError, subprocess.SubprocessError) as exc:
            log.debug("%s could not preview %s: %s", tool, path, exc)
            tmp.unlink(missing_ok=True)
            continue
        if tmp.exists() and tmp.stat().st_size > 0:
            tmp.replace(out)                  # atomic: never a half-written cache
            log.debug("thumbnail %s -> %s (%s)", path, out, tool)
            return out
        tmp.unlink(missing_ok=True)
    return None
