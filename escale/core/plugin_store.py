"""The plugin store: where plugins can be downloaded from, and installing them.

ESCALE ships with only its core plugins (DERIVE, Variables). Every other
plugin is downloaded by the user from the Plugins page, like Prism's plugin
manager. This module is the Qt-free half of that page.

**Sources.** The user setting ``plugin_sources`` lists where to look; each
entry is one of:

- an **online catalog**: the ``https://`` address of a catalog file
  (:data:`CATALOG`). The file lists the plugins; each one is a ``.zip``
  next to it (or at its own address), checked against its ``sha256``.
- a **folder** (a studio share, a USB stick…) holding either a catalog
  file and its zips, or simply plugin folders (each with its
  ``plugin.yaml``), which are copied as they are.

Without the setting, :func:`default_sources` gives ESCALE's own catalog
(the ``catalog/`` folder of a source checkout, and the latest GitHub
release). ``tools/build_catalog.py`` turns plugin folders into a catalog
file + zips, for a release or a share.

**Installing** copies the plugin into the user's plugins folder
(:func:`escale.core.plugins.user_dir`), where discovery finds it. A copy
there with the id of a built-in overrides the built-in (an update);
uninstalling it brings the built-in back. A plugin is code: install only
from sources you trust. Nothing here runs plugin code.

**Updates.** A catalog may also say which ESCALE it was published with
(``escale: {version, url}`` — ``build_catalog`` writes it). `find_updates`
compares that, and the offers, with what is running: the application says
at start when a newer ESCALE is out, or when a plugin that is switched on
has a newer version.

A catalog file::

    format: 1
    escale:                    # optional: the ESCALE this catalog came with
      version: 0.3.0
      url: https://…/releases/latest
    plugins:
      - id: houdini
        name: Houdini
        version: 0.1.0
        author: Alternatives Productions
        description: ...
        icon: flame            # a built-in glyph, or icon_svg: "<svg …>"
        color: "#F08A4B"
        archive: houdini-0.1.0.zip
        sha256: 3f5c…
"""

from __future__ import annotations

import hashlib
import logging
import re
import shutil
import tempfile
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from escale.core import plugins as core_plugins
from escale.core.exceptions import PluginError

log = logging.getLogger(__name__)

CATALOG = "escale-plugins.yaml"
FORMAT = 1
SETTING = "plugin_sources"
# the public catalog: the newest GitHub release of ESCALE carries the
# catalog file and one zip per plugin (built by tools/build_catalog.py)
GITHUB_CATALOG = ("https://github.com/Alternatives-Productions/ESCALE/"
                  f"releases/latest/download/{CATALOG}")
# where a newer ESCALE is fetched from (a catalog may give its own address)
RELEASES_URL = "https://github.com/Alternatives-Productions/ESCALE/releases/latest"
TIMEOUT = 15                       # seconds, per download
USER_AGENT = "ESCALE-plugin-manager"
_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")


# -- sources -------------------------------------------------------------------

def repo_catalog() -> Path:
    """The ``catalog/`` folder of a source checkout (next to the package)."""
    return Path(__file__).resolve().parent.parent.parent / "catalog"


def default_sources() -> list[str]:
    """Where ESCALE looks when the user set nothing: its own catalog folder
    (when running from a checkout) and the public GitHub catalog."""
    out = []
    if repo_catalog().is_dir():
        out.append(str(repo_catalog()))
    out.append(GITHUB_CATALOG)
    return out


def sources(settings: dict) -> list[str]:
    """The sources the user set (an empty list = none), else the defaults."""
    value = settings.get(SETTING)
    if value is None:
        return default_sources()
    return [str(s).strip() for s in value if str(s).strip()]


def is_url(location: str) -> bool:
    return location.startswith(("https://", "http://"))


def source_label(location: str) -> str:
    """A short name for a source: the host for an address, the folder name."""
    if is_url(location):
        host = urllib.parse.urlparse(location).netloc
        return host.removeprefix("www.") or location
    return Path(location).name or location


# -- what a source offers --------------------------------------------------------

@dataclass
class Offer:
    """One plugin a source offers."""
    id: str
    name: str
    version: str
    source: str                       # the source location it came from
    description: str = ""
    author: str = ""
    icon: str = "cube"
    color: str = ""
    icon_svg: str = ""                # inline SVG, or "" (a folder offer has icon_file)
    icon_file: Path | None = None
    archive: str = ""                 # a zip: an address or a path
    folder: Path | None = None        # or a plugin folder to copy
    sha256: str = ""
    size: int = 0


@dataclass
class SourceResult:
    location: str
    offers: list = field(default_factory=list)
    error: str = ""
    offline: bool = False             # the error is "no network", not a fault of the source
    app_version: str = ""             # the ESCALE its catalog was published with, or ""
    app_url: str = ""                 # where to get it


def _get(url: str) -> bytes:
    if not url.startswith("https://"):
        raise PluginError(f"refusing a plain-http download ({url}): use https")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:   # noqa: S310 (https only)
        return resp.read()


def _offers_from_catalog(text: str, location: str, base: str) -> list[Offer]:
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict) or not isinstance(data.get("plugins"), list):
        raise PluginError("not an ESCALE plugin catalog (no 'plugins' list)")
    if int(data.get("format", FORMAT)) > FORMAT:
        raise PluginError("made for a newer ESCALE: update ESCALE to read it")
    offers = []
    for entry in data["plugins"]:
        if not isinstance(entry, dict):
            continue
        pid = str(entry.get("id", "")).strip()
        archive = str(entry.get("archive", "")).strip()
        if not _ID_RE.match(pid) or not archive:
            log.warning("catalog %s: skipped an entry without a valid id/archive", location)
            continue
        if is_url(base):
            archive = urllib.parse.urljoin(base, archive)
        elif not Path(archive).is_absolute():
            archive = str(Path(base) / archive)
        offers.append(Offer(
            id=pid, name=str(entry.get("name", pid)), version=str(entry.get("version", "0")),
            source=location, description=str(entry.get("description", "")).strip(),
            author=str(entry.get("author", "")), icon=str(entry.get("icon", "cube")),
            color=str(entry.get("color", "") or ""), icon_svg=str(entry.get("icon_svg", "") or ""),
            archive=archive, sha256=str(entry.get("sha256", "")).lower(),
            size=int(entry.get("size", 0) or 0)))
    return offers


def _app_from_catalog(text: str) -> tuple[str, str]:
    """``(version, url)`` of the ESCALE a catalog says it came with — two
    empty strings when it does not say (or says it badly)."""
    try:
        data = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return "", ""
    app = data.get("escale") if isinstance(data, dict) else None
    if not isinstance(app, dict):
        return "", ""
    version = str(app.get("version", "") or "").strip()
    url = str(app.get("url", "") or "").strip()
    if not re.match(r"^\d+(\.\d+)*", version):
        return "", ""
    return version, url if url.startswith("https://") else ""


def _read_catalog(result: SourceResult, text: str, base: str) -> None:
    result.offers = _offers_from_catalog(text, result.location, base)
    result.app_version, result.app_url = _app_from_catalog(text)


def read_source(location: str) -> SourceResult:
    """What *location* offers. Never raises: a problem is the result's
    ``error`` (the page shows it on the source)."""
    result = SourceResult(location)
    try:
        if is_url(location):
            # the catalog file's address, or the folder address it sits in
            if location.endswith((".yaml", ".yml")):
                catalog = location
            else:
                catalog = location.rstrip("/") + "/" + CATALOG
            base = catalog.rsplit("/", 1)[0] + "/"       # zips sit beside it
            _read_catalog(result, _get(catalog).decode("utf-8"), base)
            return result
        folder = Path(location).expanduser()
        if folder.is_file():                       # a catalog file given directly
            _read_catalog(result, folder.read_text(encoding="utf-8"), str(folder.parent))
            return result
        if not folder.is_dir():
            result.error = "folder not found"
            return result
        if (folder / CATALOG).is_file():
            _read_catalog(result, (folder / CATALOG).read_text(encoding="utf-8"), str(folder))
            return result
        for info in core_plugins.discover([folder]):    # plain plugin folders
            if not info.ok:
                continue
            result.offers.append(Offer(
                id=info.id, name=info.name, version=info.version, source=location,
                description=info.description, author=info.author, icon=info.icon,
                color=info.color, icon_file=info.icon_file, folder=info.path))
    except PluginError as exc:
        result.error = str(exc)
    except Exception as exc:                       # offline, 404, bad YAML…
        result.error = f"{type(exc).__name__}: {exc}"
        result.offline = _no_network(location, exc)
    if result.offline:
        # no network is not a fault of the source: said, but not as a warning
        # at every start of a computer that is simply not connected
        log.info("plugin source %s: not reachable (%s)", location, result.error)
    elif result.error:
        log.warning("plugin source %s: %s", location, result.error)
    return result


def _no_network(location: str, exc: Exception) -> bool:
    """True when an online source could not be reached at all — no network,
    no answer in time. An answer that says no (``404``: a wrong address, a
    release without its catalog) is the source's fault, not the network's."""
    import urllib.error

    return is_url(location) and isinstance(exc, OSError) \
        and not isinstance(exc, urllib.error.HTTPError)


def read_all(locations) -> list[SourceResult]:
    return [read_source(loc) for loc in locations]


# -- what the page lists ------------------------------------------------------------

def version_key(text: str) -> tuple:
    """``1.10.2`` sorts after ``1.9`` (numbers compared as numbers)."""
    parts = re.findall(r"\d+", str(text or ""))
    return tuple(int(p) for p in parts) or (0,)


@dataclass
class Row:
    """One plugin on the Plugins page: what is installed, and the best
    (newest) offer from the sources."""
    id: str
    installed: object = None          # core_plugins.PluginInfo, or None
    offer: Offer | None = None

    @property
    def name(self) -> str:
        return (self.installed.name if self.installed else self.offer.name)

    @property
    def state(self) -> str:
        """``update`` · ``builtin`` · ``installed`` · ``available``."""
        if self.installed is None:
            return "available"
        if self.offer is not None and version_key(self.offer.version) > \
                version_key(self.installed.version):
            return "update"
        return "builtin" if self.installed.builtin else "installed"


def rows(installed, results) -> list[Row]:
    """Merge what is installed with what the sources offer: one row per
    plugin id, the newest offer kept. Installed first (by name), then
    the rest."""
    by_id: dict[str, Row] = {p.id: Row(p.id, installed=p) for p in installed}
    for res in results:
        for offer in res.offers:
            row = by_id.setdefault(offer.id, Row(offer.id))
            if row.offer is None or version_key(offer.version) > version_key(row.offer.version):
                row.offer = offer
    return sorted(by_id.values(),
                  key=lambda r: (r.installed is None, r.name.lower()))


# -- what is new ------------------------------------------------------------------------

@dataclass
class Updates:
    """What the sources publish that is newer than what is running."""
    app_version: str = ""             # a newer ESCALE, or ""
    app_url: str = ""                 # its release page
    current: str = ""                 # the ESCALE that is running
    plugins: list = field(default_factory=list)      # the Rows to update

    def __bool__(self) -> bool:
        return bool(self.app_version or self.plugins)

    def message(self) -> str:
        """One line for the message shown at start."""
        parts = []
        if self.app_version:
            parts.append(f"ESCALE {self.app_version} is available")
        if self.plugins:
            shown = [f"{r.name} {r.offer.version}" for r in self.plugins[:3]]
            more = len(self.plugins) - len(shown)
            names = ", ".join(shown) + (f" and {more} more" if more > 0 else "")
            parts.append(("Plugin update: " if len(self.plugins) == 1
                          else "Plugin updates: ") + names)
        return " · ".join(parts)


def find_updates(installed, results, current_version: str, using=None) -> Updates:
    """Compare what the sources publish (*results*, from `read_all`) with
    what is running: the newest ESCALE a catalog names, when it is newer
    than *current_version*, and the installed plugins a source has a newer
    version of — only those in *using* (the ids switched on) when given: a
    plugin that is off is not worth a message."""
    out = Updates(current=str(current_version or ""))
    for res in results:
        if res.app_version and version_key(res.app_version) > version_key(
                out.app_version or current_version):
            out.app_version, out.app_url = res.app_version, res.app_url or RELEASES_URL
    for row in rows(installed, results):
        if row.state == "update" and (using is None or row.id in using):
            out.plugins.append(row)
    return out


# -- installing ------------------------------------------------------------------------

def _safe_extract(archive: Path, into: Path) -> None:
    with zipfile.ZipFile(archive) as zf:
        for member in zf.infolist():
            name = member.filename
            if name.startswith(("/", "\\")) or ".." in Path(name).parts or ":" in name:
                raise PluginError(f"unsafe path in the archive: {name}")
        zf.extractall(into)


def _plugin_root(folder: Path) -> Path:
    """The folder holding ``plugin.yaml``: *folder* itself, or its one
    sub-folder (zips made by build_catalog hold ``<id>/…``)."""
    if (folder / core_plugins.MANIFEST).is_file():
        return folder
    subs = [p for p in folder.iterdir() if p.is_dir() and not p.name.startswith((".", "__"))]
    if len(subs) == 1 and (subs[0] / core_plugins.MANIFEST).is_file():
        return subs[0]
    raise PluginError(f"no {core_plugins.MANIFEST} in the download")


def _fetch_archive(offer: Offer, tmp: Path) -> Path:
    if is_url(offer.archive):
        data = _get(offer.archive)
        if not offer.sha256:
            raise PluginError("the catalog gives no sha256 for it: refusing an unchecked download")
    else:
        data = Path(offer.archive).read_bytes()
    if offer.sha256 and hashlib.sha256(data).hexdigest() != offer.sha256:
        raise PluginError("the download does not match the catalog's sha256 "
                          "(corrupted, or changed since the catalog was made)")
    out = tmp / "plugin.zip"
    out.write_bytes(data)
    return out


def install(offer: Offer, target_dir: Path | None = None) -> Path:
    """Download or copy *offer* into the user's plugins folder (replacing
    an older copy). Checks the manifest's id against the offer. Returns
    the installed folder. Raises :class:`PluginError`."""
    target_dir = Path(target_dir) if target_dir else core_plugins.ensure_user_dir()
    if target_dir is None:
        raise PluginError("cannot create the user plugins folder")
    with tempfile.TemporaryDirectory(prefix="escale_plugin_") as tmp_name:
        tmp = Path(tmp_name)
        staged = tmp / "staged"
        try:
            if offer.folder is not None:
                shutil.copytree(offer.folder, staged,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".*"))
                root = staged
            else:
                _safe_extract(_fetch_archive(offer, tmp), staged)
                root = _plugin_root(staged)
        except PluginError:
            raise
        except Exception as exc:
            raise PluginError(f"{offer.name}: {type(exc).__name__}: {exc}") from exc
        info = core_plugins.read_manifest(root)
        if info.error:
            raise PluginError(f"{offer.name}: {info.error}")
        if info.id != offer.id:
            raise PluginError(f"{offer.name}: the download is plugin {info.id!r}, "
                              f"not {offer.id!r}")
        dest = target_dir / offer.id
        old = None
        if dest.exists():
            old = target_dir / f".{offer.id}.old"
            shutil.rmtree(old, ignore_errors=True)
            dest.rename(old)
        try:
            shutil.move(str(root), str(dest))
        except Exception:
            if old is not None:
                old.rename(dest)                 # put the previous version back
            raise
        if old is not None:
            shutil.rmtree(old, ignore_errors=True)
    log.info("plugin %s %s installed from %s into %s", offer.id, offer.version,
             offer.source, dest)
    return dest


def uninstall(info) -> None:
    """Remove a plugin installed in the user's plugins folder."""
    if not info.removable:
        raise PluginError(f"{info.name} is built into ESCALE (or comes from "
                          f"$ESCALE_PLUGIN_PATH): switch it off instead")
    shutil.rmtree(info.path)
    log.info("plugin %s uninstalled (%s)", info.id, info.path)


# -- making a catalog ----------------------------------------------------------------

def build_catalog(plugin_dirs, out_dir: Path, app_version: str | None = None) -> Path:
    """Zip each plugin folder into *out_dir* and write the catalog file
    beside the zips — for a GitHub release or a studio share. An
    ``icon.svg`` is copied into the catalog (``icon_svg``) so the page can
    show it before download. The catalog also names the ESCALE it is
    published with (*app_version*, by default the one running this), which
    is how an older ESCALE learns a newer one is out. Returns the catalog
    file."""
    if app_version is None:
        from escale import __version__ as app_version
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    for folder in plugin_dirs:
        info = core_plugins.read_manifest(Path(folder))
        if info.error:
            raise PluginError(f"{folder}: {info.error}")
        name = f"{info.id}-{info.version}.zip"
        zpath = out_dir / name
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(Path(folder).rglob("*")):
                rel = f.relative_to(folder)
                if f.is_dir() or "__pycache__" in rel.parts or f.suffix == ".pyc" \
                        or any(part.startswith(".") for part in rel.parts):
                    continue
                zf.write(f, Path(info.id) / rel)
        data = zpath.read_bytes()
        entry = {"id": info.id, "name": info.name, "version": info.version,
                 "author": info.author, "description": info.description,
                 "icon": info.icon, "color": info.color, "archive": name,
                 "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
        if info.icon_file is not None:
            entry["icon_svg"] = info.icon_file.read_text(encoding="utf-8")
        entries.append({k: v for k, v in entry.items() if v not in ("", None)})
    catalog = out_dir / CATALOG
    catalog.write_text("# ESCALE plugin catalog (tools/build_catalog.py)\n" +
                       yaml.safe_dump({"format": FORMAT,
                                       "escale": {"version": str(app_version),
                                                  "url": RELEASES_URL},
                                       "plugins": entries},
                                      sort_keys=False, allow_unicode=True), encoding="utf-8")
    return catalog
