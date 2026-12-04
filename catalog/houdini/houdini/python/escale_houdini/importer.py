"""What the ESC_import node's buttons do. Runs inside Houdini.

- **Browse ESCALE…** opens the browser window; the pick is written into the
  node's plain parameters (Entity, Product, Version) and the file is read.
- **Update** looks again for the version the rule points at and reads it.

The node keeps the *rule* (``publish`` / ``latest`` / ``v02.003``), not only
the file: that is what lets Update follow a new PUBLISH tag.
"""

from __future__ import annotations

import hou

from . import library

_windows = {}                  # keep the browser alive (one per node)


def extensions_for(node):
    """What this node can read — geometry in SOPs, USD in Solaris."""
    if node.type().category() == hou.lopNodeTypeCategory():
        return library.LOP_EXTENSIONS
    return library.SOP_EXTENSIONS


def project_for(node=None):
    project = library.find_project(hou.hipFile.path())
    if project is None:
        raise library.LibraryError(
            "No ESCALE project found. Open the scene from ESCALE, save it "
            "inside a project, or open a project in ESCALE once.")
    return project


def _use_project(project) -> None:
    value = str(project.root).replace("\\", "/")
    if hou.getenv(library.VARIABLE) != value:
        hou.putenv(library.VARIABLE, value)


def _set(node, name, value) -> None:
    parm = node.parm(name)
    if parm is not None:
        parm.set(value)


def _message(text: str, error: bool = False) -> None:
    if hou.isUIAvailable():
        hou.ui.displayMessage(
            text, title="ESC_import",
            severity=hou.severityType.Error if error else hou.severityType.Message)
    else:
        print(f"ESC_import: {text}")


def read(node, project, result: dict) -> dict:
    """Make the node read what a rule resolved to: the file, the line saying
    what it is, and the primitive path the first time."""
    _use_project(project)
    _set(node, "file", result["file"])
    _set(node, "status", result["label"])
    prim = node.parm("primpath")
    if prim is not None and prim.unexpandedString() in ("", "/$OS"):
        prim.set("/" + result["entity"].name)
    return result


def apply(node, project, entity_id: str, product: str, rule: str) -> dict:
    """Write a pick into the node and read its file."""
    result = library.resolve(project, entity_id, product, rule, extensions_for(node))
    with hou.undos.group("ESC_import"):
        _set(node, "entity", entity_id)
        _set(node, "product", product)
        _set(node, "version", rule)
        read(node, project, result)
    return result


def update(node, quiet: bool = False):
    """Re-read the rule: the Update button."""
    try:
        project = project_for(node)
        before = node.evalParm("status")
        result = apply(node, project, node.evalParm("entity"),
                       node.evalParm("product"), node.evalParm("version"))
    except library.LibraryError as exc:
        _message(str(exc), error=True)
        return None
    if not quiet and hou.isUIAvailable():
        same = before == result["label"]
        hou.ui.setStatusMessage(
            f"ESCALE: {'already on' if same else 'now reading'} {result['label']}")
    return result


def browse(node) -> None:
    """Open the browser window for this node: the Browse button."""
    try:
        project = project_for(node)
    except library.LibraryError as exc:
        _message(str(exc), error=True)
        return
    from . import browser

    def picked(pick: dict) -> None:
        try:
            apply(node, pick.get("project") or project, pick["entity"],
                  pick["product"], pick["rule"])
        except library.LibraryError as exc:
            _message(str(exc), error=True)
        except hou.ObjectWasDeleted:
            _message("The node was deleted.", error=True)

    window = browser.Browser(
        project, extensions=extensions_for(node), on_pick=picked,
        current={"entity": node.evalParm("entity"),
                 "product": node.evalParm("product"),
                 "rule": node.evalParm("version")},
        title=f"ESCALE Browser - {node.path()}",
        parent=hou.qt.mainWindow())
    key = node.path()
    old = _windows.pop(key, None)
    if old is not None:
        try:
            old.close()
        except Exception:
            pass
    _windows[key] = window
    window.show()
    window.raise_()
