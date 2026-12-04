"""What the ESC_assetPackage and ESC_shotPackage nodes do. Runs inside Houdini.

They are ESC_import with nothing to browse. Put one down and it reads **the
package** by itself:

- *which asset or shot* — the one chosen in its menu, else the one the
  scene belongs to (``$ESCALE_ENTITY``: the environment ESCALE opened the
  scene in);
- *which version* — the one tagged PUBLISH, else the latest; or the latest;
  or an exact version picked in the Version menu.

The version only moves when asked: on **Update**, when a parameter is
changed, and — if *Update when the scene is opened* is on — at scene load.

All the rules are in ``library.py`` (no Houdini there).
"""

from __future__ import annotations

import hou

from . import importer, library
from .writer import _cached, _menu


def kind_of(node) -> str:
    """``asset`` or ``shot``, from the node's type (ESC_shotPackage…)."""
    return "shot" if "shotpackage" in node.type().name().lower() else "asset"


def _product(node) -> str:
    return node.evalParm("product").strip() or library.PACKAGE_PRODUCTS[kind_of(node)]


def _entity(node, project):
    return library.package_entity(project, kind_of(node), node.evalParm("entity"),
                                  hou.hipFile.path())


def update(node, quiet: bool = False):
    """Ask the rule again and read what it points at. *quiet* (the node was
    just put down, a parameter changed, the scene opened): a problem is
    written on the node's *Imported* line instead of a dialog."""
    try:
        project = importer.project_for(node)
        before = node.evalParm("status")
        result = library.resolve_package(
            project, kind_of(node), node.evalParm("entity"), hou.hipFile.path(),
            _product(node), node.evalParm("version"), importer.extensions_for(node))
        with hou.undos.group(node.type().name()):
            importer.read(node, project, result)
    except library.LibraryError as exc:
        if quiet:
            importer._set(node, "status", str(exc))
        else:
            _message(node, str(exc))
        return None
    if not quiet and hou.isUIAvailable():
        same = before == result["label"]
        hou.ui.setStatusMessage(
            f"ESCALE: {'already on' if same else 'now reading'} {result['label']}")
    return result


def loaded(node):
    """The scene was opened: follow the rule again when the node asks for it."""
    try:
        if node.evalParm("autoupdate"):
            return update(node, quiet=True)
    except Exception:                       # opening a scene must never fail on us
        pass
    return None


def _message(node, text: str) -> None:
    title = node.type().name().split("::")[0]
    if hou.isUIAvailable():
        hou.ui.displayMessage(text, title=title, severity=hou.severityType.Error)
    else:
        print(f"{title}: {text}")


def entity_menu(node) -> list:
    """The Asset / Shot menu: every asset (or shot) of the project."""
    kind = kind_of(node)

    def make():
        try:
            project = importer.project_for(node)
        except library.LibraryError:
            return []
        pairs = [("", f"(the scene's own {kind})")]
        try:
            groups = library.entities(project, kind)
        except Exception:
            groups = []
        for group, members in groups:
            for entity in members:
                pairs.append((library.entity_id(entity), f"{group} / {entity.full_name}"))
        return _menu(pairs)
    return _cached(("package-entity", kind, hou.hipFile.path()), make)


def version_menu(node) -> list:
    """The Version menu: the two rules, then the package's own versions."""
    def make():
        pairs = [(library.RULE_PUBLISH, "publish - the PUBLISH tag, else the latest"),
                 (library.RULE_LATEST, "latest")]
        try:
            entity = _entity(node, importer.project_for(node))
            pairs += library.package_versions(entity, _product(node))
        except library.LibraryError:
            pass
        return _menu(pairs)
    return _cached(("package-version", kind_of(node), hou.hipFile.path(),
                    node.evalParm("entity"), _product(node)), make)
