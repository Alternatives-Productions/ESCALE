"""Houdini without Qt: find installs, create scenes with hython, open scenes.

Version-agnostic by construction — nothing here depends on a Houdini
version: installs are discovered from the usual locations (``$HFS``,
``/opt/hfs*``, ``C:\\Program Files\\Side Effects Software\\Houdini *``,
``/Applications/Houdini/Houdini*``) and from the path the user set in
Settings → Applications → Houdini; scenes are created by the *user's own*
``hython`` (see ``make_scene.py``), so the file is always native to the
Houdini that will open it. Preset scenes (``list_presets``) are plain
files copied from the project's ``presetScenes`` folder — no Houdini needed.
"""

from __future__ import annotations

import glob
import logging
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from escale.core import osutil
from escale.core.osutil import detached, no_window

log = logging.getLogger(__name__)

SCENE_EXTENSIONS = (".hip", ".hipnc", ".hiplc")
RELAY_WAIT = 10.0            # seconds given to the no-console helper to start Houdini
_VERSION_RE = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")
_MAKE_SCENE = Path(__file__).with_name("make_scene.py")

# executables, by preference: the plain launcher lets Houdini pick the license
_LAUNCHERS = ("houdini", "houdinifx", "houdinicore", "hindie", "happrentice")

# The Houdini to start (Settings -> User -> Applications): each product is
# its own executable in Houdini's bin folder, and each takes its own kind of
# license. "auto" is the plain ``houdini``: Houdini picks the license itself.
PRODUCT_SETTING = "houdini_product"      # user setting: one of PRODUCTS
AUTO = "auto"
PRODUCTS = {                             # id -> (what the artist reads, executables)
    AUTO: ("Automatic", _LAUNCHERS),
    "core": ("Houdini Core", ("houdinicore", "hescape")),
    "fx": ("Houdini FX", ("houdinifx", "hmaster")),
    "indie": ("Houdini Indie", ("hindie",)),
    "apprentice": ("Houdini Apprentice", ("happrentice",)),
}


def product_id(value) -> str:
    """A product id from what the settings hold: anything unknown or empty
    is ``auto`` (a settings file written by hand, an older ESCALE)."""
    text = str(value or "").strip().lower()
    return text if text in PRODUCTS else AUTO


def product_label(value) -> str:
    return PRODUCTS[product_id(value)][0]


@dataclass(frozen=True)
class Install:
    """One Houdini on this machine."""

    root: Path                       # the HFS folder
    version: tuple[int, ...]         # (21, 0, 512)
    source: str = "found"            # found | setting | env

    @property
    def label(self) -> str:
        return "Houdini " + ".".join(str(n) for n in self.version) if self.version \
            else f"Houdini ({self.root.name})"

    @property
    def bin(self) -> Path:
        return self.root / "bin"

    def exe(self, name: str) -> Path | None:
        """``bin/<name>`` (with ``.exe`` on Windows) if it exists."""
        for candidate in (self.bin / name, self.bin / f"{name}.exe"):
            if candidate.is_file():
                return candidate
        return None

    @property
    def houdini(self) -> Path | None:
        return self.launcher(AUTO)

    def launcher(self, product: str = AUTO) -> Path | None:
        """The executable that starts *product* (``core``, ``fx``…), or None
        when this Houdini does not have it. ``auto``: the plain ``houdini``,
        else the first one found."""
        for name in PRODUCTS[product_id(product)][1]:
            found = self.exe(name)
            if found is not None:
                return found
        return None

    @property
    def products(self) -> list[str]:
        """The products this Houdini can start, ``auto`` first."""
        return [key for key in PRODUCTS if self.launcher(key) is not None]

    @property
    def hython(self) -> Path | None:
        return self.exe("hython")

    @property
    def ok(self) -> bool:
        return self.houdini is not None


# -- discovery ------------------------------------------------------------

def parse_version(text: str) -> tuple[int, ...]:
    """``hfs21.0.512`` / ``Houdini 20.5.278`` / ``21.0`` -> (21, 0, 512)."""
    m = _VERSION_RE.search(text)
    if not m:
        return ()
    return tuple(int(g) for g in m.groups() if g is not None)


def _as_root(path: Path) -> Path | None:
    """The HFS root for a path that may be the root, its ``bin`` or an exe."""
    path = Path(path).expanduser()
    for candidate in (path, path.parent, path.parent.parent):
        if (candidate / "bin").is_dir() and any(
                (candidate / "bin" / n).exists() or (candidate / "bin" / f"{n}.exe").exists()
                for n in _LAUNCHERS + ("hython",)):
            return candidate
    return None


def _install(path: Path, source: str) -> Install | None:
    root = _as_root(path)
    if root is None:
        return None
    version = parse_version(root.name) or parse_version(str(root))
    return Install(root.resolve(), version, source)


def default_roots() -> list[str]:
    """Where Houdini usually lives, as glob patterns for this platform."""
    if sys.platform == "win32":
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        return [rf"{pf}\Side Effects Software\Houdini *"]
    if sys.platform == "darwin":
        return ["/Applications/Houdini/Houdini*/Frameworks/Houdini.framework/"
                "Versions/Current/Resources"]
    return ["/opt/hfs*", str(Path.home() / "hfs*")]


def find_installs(user_path: str = "", extra_roots: list[str] | None = None) -> list[Install]:
    """Every Houdini found, newest first; the user's own path (Settings →
    Applications) and ``$HFS`` come first when set and valid."""
    found: dict[Path, Install] = {}

    def add(path, source):
        inst = _install(Path(path), source)
        if inst is not None and inst.root not in found:
            found[inst.root] = inst

    if user_path:
        add(user_path, "setting")
    if os.environ.get("HFS"):
        add(os.environ["HFS"], "env")
    for pattern in (extra_roots if extra_roots is not None else default_roots()):
        for hit in sorted(glob.glob(pattern)):
            add(hit, "found")
    installs = list(found.values())
    installs.sort(key=lambda i: (i.source == "setting", i.source == "env", i.version),
                  reverse=True)
    return installs


def pick(installs: list[Install]) -> Install | None:
    """The Houdini to use: the user's setting, else ``$HFS``, else the newest."""
    return installs[0] if installs else None


# -- scenes ---------------------------------------------------------------

def is_scene(path: Path | str) -> bool:
    return Path(path).suffix.lower() in SCENE_EXTENSIONS


def create_empty_scene(install: Install, dest: Path, timeout: int = 120) -> Path:
    """Write an empty scene at *dest* with this Houdini's ``hython``.

    Returns the file actually written — Houdini may change the extension to
    the one its license allows (``.hipnc`` for Apprentice, ``.hiplc`` for
    Indie). Raises ``RuntimeError`` with hython's message on failure.
    """
    hython = install.hython
    if hython is None:
        raise RuntimeError(f"{install.label}: no hython in {install.bin}")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(hython), str(_MAKE_SCENE), str(dest)]
    log.info("creating scene with %s: %s", install.label, dest)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              env=_env(install), **no_window())
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"hython failed to start: {exc}") from exc
    written = _written(dest)
    if proc.returncode != 0 or written is None:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise RuntimeError(
            f"{install.label} could not create the scene"
            + (f": {detail[-1]}" if detail else "")
            + " (is a license available?)")
    log.info("scene written: %s", written)
    return written


def _written(dest: Path) -> Path | None:
    """*dest*, or the same stem with the extension Houdini chose."""
    if dest.is_file() and dest.stat().st_size > 0:
        return dest
    for ext in SCENE_EXTENSIONS:
        alt = dest.with_suffix(ext)
        if alt.is_file() and alt.stat().st_size > 0:
            return alt
    return None


def list_presets(root: Path | str) -> list[tuple[str, list[Path]]]:
    """The preset scenes under *root* (the project's ``presetScenes``
    folder), as ``[(category, [scene, ...]), ...]``.

    Scenes sitting directly in *root* come first under the category ``""``;
    every direct subfolder is a category listing only the scene files at
    its own root — nothing inside deeper folders (``backup/``…), nothing
    that is not a Houdini scene. Categories without a scene are left out;
    everything is sorted case-insensitively.
    """
    root = Path(root)
    if not root.is_dir():
        return []

    def scenes(folder: Path) -> list[Path]:
        return sorted((p for p in folder.iterdir()
                       if p.is_file() and is_scene(p) and not p.name.startswith(".")),
                      key=lambda p: p.name.lower())

    out: list[tuple[str, list[Path]]] = []
    top = scenes(root)
    if top:
        out.append(("", top))
    for sub in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if sub.is_dir() and not sub.name.startswith("."):
            found = scenes(sub)
            if found:
                out.append((sub.name, found))
    return out


def new_scene_in_temp(install: Install) -> Path:
    """An empty scene in a temp folder, ready to be saved as a version."""
    folder = Path(tempfile.mkdtemp(prefix="escale_houdini_"))
    return create_empty_scene(install, folder / "untitled.hip")


# -- HDA folders ---------------------------------------------------------------------
# Houdini looks for digital assets in the folders of HOUDINI_OTLSCAN_PATH. A
# Houdini started from ESCALE gets two more places ADDED to its own (never
# in their place): the project's <pipeline folder>/HDA, and the folders the
# user lists in Settings → User → Applications.

HDA_DIR = "HDA"                         # inside the project's pipeline folder
HDA_SETTING = "houdini_hda_dirs"        # user setting: a list of folders
OTL_SCAN = "HOUDINI_OTLSCAN_PATH"
HDA_EXTENSIONS = (".hda", ".hdanc", ".hdalc", ".otl", ".otlnc", ".otllc")


def hda_dirs(project=None, user_settings: dict | None = None) -> list[Path]:
    """The folders of digital assets to add: the project's own first, then
    the user's. Only folders that exist, each once."""
    found: list[Path] = []
    wanted = []
    if project is not None:
        try:
            wanted.append(Path(project.pipeline_dir) / HDA_DIR)
        except (AttributeError, KeyError, TypeError):
            pass
    listed = (user_settings or {}).get(HDA_SETTING) or []
    if isinstance(listed, str):
        listed = [listed]
    wanted += [Path(str(p).strip()).expanduser() for p in listed if str(p).strip()]
    for folder in wanted:
        try:
            if folder.is_dir() and folder not in found:
                found.append(folder)
        except OSError:
            continue
    return found


def otl_scan_path(folders, current: str = "") -> str:
    """Houdini's HDA search path with *folders* added in front of *current*
    (what the environment already holds): nothing already there is dropped,
    nothing is listed twice, and ``&`` — Houdini's word for "my own default
    folders" — closes the list, so the HDAs Houdini ships with and those of
    its preferences are still found."""
    parts: list[str] = []
    old = [p for p in str(current or "").split(os.pathsep) if p]
    for part in [Path(f).as_posix() for f in folders] + old:
        if part != "&" and part not in parts:
            parts.append(part)
    return os.pathsep.join(parts + ["&"])


def hda_files(folders) -> list[Path]:
    """Every digital asset file directly inside *folders*, in name order."""
    out: list[Path] = []
    for folder in folders:
        try:
            out += sorted(f for f in Path(folder).iterdir()
                          if f.is_file() and f.suffix.lower() in HDA_EXTENSIONS)
        except OSError:
            continue
    return out


def open_scene(install: Install, path: Path | str, extra_args: list[str] | None = None,
               env: dict | None = None, product: str = AUTO):
    """Launch Houdini on *path* (non-blocking). Returns the Popen. *env* adds
    variables for that Houdini (``ESCALE_PROJECT``); *product* is the Houdini
    to start (``core``, ``fx``… — see ``PRODUCTS``)."""
    return _start(install, [*(extra_args or []), str(path)], env, product,
                  cwd=Path(path).parent, what=str(path))


def start(install: Install, env: dict | None = None, product: str = AUTO,
          cwd: Path | str | None = None):
    """Launch Houdini with no scene (non-blocking): the same Houdini a scene
    opened from ESCALE gets — its variables, its HDA folders, its product —
    on an empty session. Returns the Popen."""
    return _start(install, [], env, product, cwd=cwd, what="an empty session")


def _start(install: Install, args: list[str], env, product: str, cwd, what: str):
    exe = install.launcher(product)
    if exe is None:
        if product_id(product) == AUTO:
            raise RuntimeError(f"{install.label}: no houdini executable in {install.bin}")
        # never another product in its place: that would take a license
        # the artist did not ask for
        raise RuntimeError(
            f"{install.label} has no {product_label(product)} "
            f"({PRODUCTS[product_id(product)][1][0]}) in {install.bin} - "
            "choose another one in Settings > User > Applications")
    cmd = [str(exe), *args]
    # ESCALE in a console window (its debug and dev launchers on Windows):
    # Houdini would take that console for its own and be closed with it.
    # It is then started through a helper that has none (an ESCALE older
    # than 0.6.21 has no such helper: started as before)
    apart = getattr(osutil, "apart", None)
    relayed = apart(cmd) if apart is not None else cmd
    log.info("opening in %s (%s): %s", install.label, exe.name, what)
    folder = Path(cwd) if cwd else Path.home()
    try:
        proc = subprocess.Popen(relayed, env={**_window_env(install), **(env or {})},
                                cwd=str(folder if folder.is_dir() else Path.home()),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                **detached())
    except OSError as exc:
        raise RuntimeError(f"cannot start {exe}: {exc}") from exc
    if relayed != cmd:                           # the helper leaves at once: did it start Houdini?
        try:
            failed = proc.wait(timeout=RELAY_WAIT) != 0
        except subprocess.TimeoutExpired:        # slow to start, not wrong
            failed = False
        if failed:
            raise RuntimeError(f"cannot start {exe}")
    return proc


def _env(install: Install) -> dict:
    env = dict(os.environ)
    env.setdefault("HFS", str(install.root))
    return env


# Houdini's own variable: "force the creation of a floating console" (Windows)
WINDOW_CONSOLE = "HOUDINI_WINDOW_CONSOLE"
_CONSOLE_CHOICES = (WINDOW_CONSOLE, "HOUDINI_DISABLE_CONSOLE", "HOUDINI_TEXT_CONSOLE")


def _window_env(install: Install) -> dict:
    """The variables of a Houdini with its interface. On Windows it is told
    to open its own console window for what it prints (Python errors, a
    shelf tool's messages): ESCALE starts it with its output sent nowhere,
    and a Houdini started that way opens none — everything it said was
    lost. Left alone when the computer already says how Houdini's console
    should be (one of Houdini's three console variables is set)."""
    env = _env(install)
    if osutil.is_windows() and not any(env.get(name) for name in _CONSOLE_CHOICES):
        env[WINDOW_CONSOLE] = "1"
    return env
