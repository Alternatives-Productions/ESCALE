"""What the ESC_write node does. Runs inside Houdini.

**Write to ESCALE** writes what comes into the node as the next version of
a product, in the export folder of the asset or shot the scene belongs to:

1. the context — which asset or shot — comes from the *Entity* parameter,
   else from where the scene file is (``$ESCALE_ENTITY``…: the environment
   ESCALE opened the scene in);
2. the inside node for the chosen format writes to a working folder;
3. ESCALE's own publish files it: ``export/<product>/v02/<name>_v003.ext``,
   with who, when and the comment — exactly what the Export page does.

All the rules are in ``library.py`` (no Houdini there); this file is the
part that talks to ``hou``.
"""

from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path

import hou

from . import build, library


def _is_lop(node) -> bool:
    return node.type().category() == hou.lopNodeTypeCategory()


def _message(text: str, error: bool = False) -> None:
    if hou.isUIAvailable():
        hou.ui.displayMessage(
            text, title="ESC_write",
            severity=hou.severityType.Error if error else hou.severityType.Message)
    else:
        print(f"ESC_write: {text}")


def _set(node, name: str, value) -> None:
    parm = node.parm(name)
    if parm is not None:
        parm.set(value)


def _project():
    project = library.find_project(hou.hipFile.path())
    if project is None:
        raise library.LibraryError(
            "No ESCALE project found. Open the scene from ESCALE, or save it "
            "inside a project.")
    return project


def _entity(node, project):
    return library.scene_entity(project, node.evalParm("entity"), hou.hipFile.path())


def _user() -> str:
    try:
        from escale.core import user_settings
        return str(user_settings.load().get("login", "") or "")
    except Exception:
        return ""


def refresh(node, quiet: bool = True):
    """Say on the node what it will write for, and as which version."""
    try:
        project = _project()
        entity = _entity(node, project)
        product = node.evalParm("product").strip()
        text = entity.full_name
        if product:
            version = library.next_write(entity, product, node.evalParmAsString("step"))
            text += f" · {product}" + (f" · next {version}" if version else "")
        else:
            text += " · pick a product"
        _set(node, "status", text)
        return entity
    except library.LibraryError as exc:
        _set(node, "status", str(exc))
        if not quiet:
            _message(str(exc), error=True)
        return None


def _why_nothing(inside) -> str:
    """Houdini's own words when the inside node wrote no file."""
    try:
        said = [str(m).strip() for m in inside.errors() if str(m).strip()]
    except Exception:
        said = []
    text = "Nothing was written. Is something connected to the node's input?"
    return text + ("\n\n" + "\n".join(said[:3]) if said else "")


_MENUS: dict = {}           # {(what, scene, entity): (when, list)} - menus are asked for often
_MENU_LIFE = 4.0            # seconds


def _cached(key, make) -> list:
    now = time.monotonic()
    hit = _MENUS.get(key)
    if hit and now - hit[0] < _MENU_LIFE:
        return hit[1]
    value = make()
    if len(_MENUS) > 32:
        _MENUS.clear()
    _MENUS[key] = (now, value)
    return value


def _menu(pairs) -> list:
    out: list = []
    for token, text in pairs:
        out += [token, text]
    return out


def product_menu(node) -> list:
    """The Product parameter's menu: the products of the entity."""
    def make():
        try:
            project = _project()
            return _menu((name, name) for name in library.write_products(_entity(node, project)))
        except Exception:
            return []
    return _cached(("product", hou.hipFile.path(), node.evalParm("entity")), make)


def entity_menu(node) -> list:
    """The Entity parameter's menu: every asset and shot of the project."""
    def make():
        try:
            project = _project()
        except Exception:
            return []
        pairs = [("", "(the scene's own asset or shot)")]
        for kind in ("asset", "shot"):
            try:
                groups = library.entities(project, kind)
            except Exception:
                continue
            for group, members in groups:
                for entity in members:
                    pairs.append((library.entity_id(entity),
                                  f"{group} / {entity.full_name}"))
        return _menu(pairs)
    return _cached(("entity", hou.hipFile.path(), ""), make)


def write(node):
    """The Write to ESCALE button."""
    work = None
    try:
        project = _project()
        entity = _entity(node, project)
        product = node.evalParm("product").strip()
        if not product:
            raise library.LibraryError("Pick a product (usdModeling, abcModeling…)")
        lop = _is_lop(node)
        ext = library.write_extension(product, node.evalParmAsString("format"), lop)
        ranged = node.evalParmAsString("trange") == "range"
        writers = build.LOP_WRITERS if lop else build.SOP_WRITERS
        inside = node.node(writers.get(ext, ""))
        if inside is None:
            raise library.LibraryError(
                f"This Houdini has no node to write .{ext} here.")
        button = inside.parm("execute")
        if button is None:
            raise library.LibraryError(f"The {inside.type().name()} node cannot be run")
        work = Path(tempfile.mkdtemp(prefix="escale_write_"))
        name = library.write_name(entity, product, ext, frames=ranged)
        _set(node, "outfile", (work / name).as_posix())
        try:
            button.pressButton()                  # Houdini shows its own progress, Esc stops it
        except hou.OperationInterrupted:
            raise library.LibraryError("Write cancelled") from None
        except hou.Error as exc:
            raise library.LibraryError(f"Houdini could not write the file: {exc}") from exc
        files = sorted(f for f in work.rglob("*") if f.is_file())
        if not files:
            raise library.LibraryError(_why_nothing(inside))
        result = library.publish_written(
            project, entity, product, files, comment=node.evalParm("comment"),
            user=_user(), step=node.evalParmAsString("step"),
            tag=bool(node.evalParm("tag")))
    except library.LibraryError as exc:
        _message(str(exc), error=True)
        return None
    finally:
        _set(node, "outfile", "")
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)
    _set(node, "result", result["file"])
    refresh(node)
    if hou.isUIAvailable():
        hou.ui.setStatusMessage(f"ESCALE: wrote {result['label']}")
    else:
        print(f"ESC_write: wrote {result['label']} -> {result['file']}")
    return result
