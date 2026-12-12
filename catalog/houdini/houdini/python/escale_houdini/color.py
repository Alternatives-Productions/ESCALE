"""The project's colour configuration, forced on Houdini. Runs inside Houdini.

ESCALE sends a project's colour configuration through OpenColorIO's own
variables (``OCIO``, ``OCIO_ACTIVE_DISPLAYS``, ``OCIO_ACTIVE_VIEWS`` — see
``escale/core/color.py``). Sending them is not enough for Houdini:

- Houdini reads them **once, when it starts**. A scene opened by hand, or a
  Houdini started outside ESCALE, never sees the project's;
- Houdini's own packages can put their configuration in ``OCIO`` after
  ESCALE did (the *OCIO Editor* writes such a package when it saves);
- a configuration built into OpenColorIO is a name (``ocio://…``), not a
  file, and Houdini is only sure to take a file.

So `apply` does it from the inside, at start-up and after every scene load
(``startup.sync_project``): it puts the three variables in Houdini's
environment and asks Houdini to **read its colour configuration again**
(``hou.Color.reloadOCIO()``) — only when something differs, so a Houdini
already on the right configuration is left alone. The project has the last
word: what the OCIO Editor saved is replaced by the project's choice.

A built-in configuration is first **written as a file** by this Houdini's
own OpenColorIO (`as_file`, in ESCALE's cache folder), and Houdini is given
that file. A Houdini without ``PyOpenColorIO`` is given the name as it is.

A project that keeps *the software's own* colours asks for nothing: Houdini
then goes back to what it had when it started.

`line` says, for *Where am I?*, which configuration Houdini is really on.
No Qt here.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

CONFIG = "OCIO"
VARIABLES = (CONFIG, "OCIO_ACTIVE_DISPLAYS", "OCIO_ACTIVE_VIEWS")
BUILTIN = "ocio://"
CACHE_DIR = ("houdini", "ocio")        # inside ESCALE's cache folder

LABEL = "  Colour      "               # as the other lines of Where am I?

_state = {"before": None}              # the three variables as Houdini started with them


def asked_by(variables: dict | None) -> dict:
    """The three colour variables out of *variables* (what a software
    receives from ESCALE), empty ones left out."""
    return {name: str(variables[name]) for name in VARIABLES
            if variables and variables.get(name)}


# -- a built-in configuration, as a file ---------------------------------------------

def cache_dir() -> Path:
    from escale.core.osutil import user_cache_dir

    return user_cache_dir().joinpath(*CACHE_DIR)


def as_file(value: str) -> str:
    """*value* as something Houdini is sure to read: a built-in
    configuration (``ocio://name``) is written as a ``.ocio`` file by this
    Houdini's own OpenColorIO and that file is returned. Anything else, and
    a built-in one this Houdini cannot write, comes back as it is."""
    value = str(value or "")
    if not value.startswith(BUILTIN):
        return value
    name = value[len(BUILTIN):]
    try:
        import PyOpenColorIO as ocio

        try:
            config = ocio.Config.CreateFromFile(value)           # knows "…-latest" too
        except Exception:
            config = ocio.Config.CreateFromBuiltinConfig(name)
        text = str(config.serialize())
        real = str(config.getName() or "") or name               # "latest" -> the real one
    except Exception:
        return value
    if not text.strip():
        return value
    path = cache_dir() / (re.sub(r"[^A-Za-z0-9._-]+", "_", real) + ".ocio")
    try:
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            fresh = path.with_name(path.name + ".new")
            fresh.write_text(text, encoding="utf-8")
            os.replace(fresh, path)                              # never a half-written file
    except OSError:
        return value
    return path.as_posix()


# -- what Houdini is on ------------------------------------------------------------

def loaded() -> str:
    """The configuration Houdini says it is using (``""`` when it cannot say)."""
    try:
        import hou

        return str(hou.Color.ocio_configPath() or "")
    except Exception:
        return ""


def same(one: str, other: str) -> bool:
    """Two ways of writing the same configuration (Windows gives short
    ``PROGRA~1`` names, either slash, any case)."""
    one, other = str(one or ""), str(other or "")
    if not one or not other:
        return one == other
    if one == other:
        return True
    try:
        if os.path.samefile(one, other):
            return True
    except (OSError, ValueError):
        pass
    return os.path.normcase(os.path.normpath(one)) == os.path.normcase(os.path.normpath(other))


def _now(name: str) -> tuple:
    """*name* as Houdini has it and as OpenColorIO reads it: the two can
    differ (a package read after Python started), and both must be right."""
    try:
        import hou

        shown = str(hou.getenv(name) or "")
    except Exception:
        shown = os.environ.get(name) or ""
    return shown, os.environ.get(name) or ""


def _put(name: str, value: str) -> None:
    """*name* in Houdini's environment — both the one Houdini shows
    (``$OCIO``) and the one OpenColorIO reads; taken out when empty."""
    import hou

    if value:
        hou.putenv(name, value)
        os.environ[name] = value
        return
    os.environ.pop(name, None)
    try:
        hou.unsetenv(name)
    except Exception:
        try:
            hou.putenv(name, "")
        except Exception:
            pass


def target(asked: dict | None) -> dict:
    """The three variables Houdini must end with: what the project asks (a
    built-in configuration as its file), or what Houdini started with when
    the project asks for nothing."""
    if _state["before"] is None:
        _state["before"] = {name: _now(name)[1] or _now(name)[0] for name in VARIABLES}
    want = {name: str((asked or {}).get(name) or "") for name in VARIABLES}
    if not want[CONFIG]:
        return dict(_state["before"])
    want[CONFIG] = as_file(want[CONFIG])
    return want


def apply(asked: dict | None, force: bool = False, guard=None) -> str:
    """Make Houdini use the colour configuration *asked* (the three
    variables, as ESCALE sends them; empty = the software's own) **now**.
    Returns one line saying what happened, ``""`` when nothing had to
    change. *force* reads the configuration again even so. *guard* is
    called with the name of the step just before Houdini reads its
    configuration, and with ``""`` once it has (``startup._mark``: a
    Houdini that died there says so at its next start)."""
    import hou

    want = target(asked)
    own = not (asked or {}).get(CONFIG)          # the project asks for none
    changed = [name for name in VARIABLES if _now(name) != (want[name], want[name])]
    if not changed and not force:
        return ""
    for name in changed:
        _put(name, want[name])
    reload = getattr(hou.Color, "reloadOCIO", None)
    if not callable(reload):
        return ("colour configuration: this Houdini cannot change it while it runs - "
                "start Houdini from ESCALE to get the project's")
    if callable(guard):
        guard("reading the project's colour configuration")
    try:
        reload()
    finally:
        if callable(guard):
            guard("")
    config = want[CONFIG]
    now = loaded()
    if own:
        return ("colour configuration: Houdini's own (the project asks for none)"
                + (f" - {now or config}" if now or config else ""))
    if config.startswith(BUILTIN):
        # no PyOpenColorIO to write it as a file: the name was given as it is
        return (f"colour configuration asked by its name: {config}"
                + (f" - Houdini is on {now}" if now else ""))
    if now and not same(now, config):
        return (f"colour configuration NOT taken by Houdini: the project asks for {config}, "
                f"Houdini is on {now}")
    return f"colour configuration: {config}"


def line(asked: dict | None) -> str:
    """For *Where am I?*: the configuration Houdini is on, and whether it
    is the project's. Changes nothing in Houdini."""
    now = loaded() or os.environ.get(CONFIG, "") or "none"
    want = {name: str((asked or {}).get(name) or "") for name in VARIABLES}
    if not want[CONFIG]:
        return f"{LABEL}{now} (Houdini's own - the project asks for none)"
    config = as_file(want[CONFIG])
    by_name = config.startswith(BUILTIN) and os.environ.get(CONFIG, "") == config
    if same(now, config) or by_name:
        return f"{LABEL}{now} (the project's)"
    return (f"{LABEL}{now} - NOT the project's ({config}): "
            "ESCALE > Reload Project Colours")
