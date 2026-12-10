"""Pipeline variables — $TOKENS usable in naming templates and scripts.

Variables come in four scopes:

- ``project``  — stored in ``project_config.yaml`` (name, fps, resolution…).
- ``context``  — supplied at resolve time (current dept, task, version…).
- ``derived``  — computed from other variables; read-only.
- ``user``     — from the per-user settings file (login, DCC paths…).

Templates reference variables as ``$NAME``. Optional segments are written in
``[brackets]`` and are dropped when any variable inside is missing or empty:

    $PROJECT_ABBR_$CATEGORY_$NAME[_$VARIANT]
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from escale.core import naming

log = logging.getLogger(__name__)

VARIABLE_SCOPES = ("project", "context", "derived", "user")

_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
_OPTIONAL_RE = re.compile(r"\[([^\[\]]*)\]")


@dataclass
class Variable:
    key: str
    value: str
    scope: str = "project"
    desc: str = ""
    editable: bool = True
    custom: bool = False          # created by the user (project or user variables)


def is_valid_key(key: str) -> bool:
    """Variable keys are UPPER_SNAKE, starting with a letter."""
    return bool(_KEY_RE.match(key))


# ---------------------------------------------------------------------------
# Resolution helpers (project config values)
# ---------------------------------------------------------------------------

def project_resolution(config: dict) -> tuple[int, int]:
    """Return (width, height) from config, accepting list or 'W × H' string."""
    raw = config.get("resolution", [3840, 2160])
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        try:
            return int(raw[0]), int(raw[1])
        except (TypeError, ValueError):
            pass
    if isinstance(raw, str):
        m = re.findall(r"\d+", raw)
        if len(m) >= 2:
            return int(m[0]), int(m[1])
    return 3840, 2160


# ---------------------------------------------------------------------------
# Collection
# ---------------------------------------------------------------------------

def builtin_project_variables(project) -> list[Variable]:
    """Project-scope variables read from the project's config."""
    cfg = project.config
    w, h = project_resolution(cfg)
    pad = int(cfg.get("versioning", {}).get("padding", 4))
    return [
        Variable("PROJECT", project.name, "project", "Project name"),
        Variable("PROJECT_ABBR", project.abbreviation, "project",
                 "Prefix used in every asset name"),
        Variable("PROJECT_ROOT", str(project.root), "project", "Root folder on disk",
                 editable=False),
        Variable("ESC_PROJECT", str(project.root), "project",
                 "The project's folder on THIS machine — type $ESC_PROJECT/... in a "
                 "path and it works on every computer, in every software",
                 editable=False),
        Variable("ESC_PROJECT_LOCAL", _local_root(project), "project",
                 "The local project's folder — empty as long as the project has "
                 "no local copy", editable=False),
        Variable("ESCALE_PROJECT", str(project.root), "project",
                 "The same folder as $ESC_PROJECT, under the name the paths already "
                 "stored in scenes and DERIVE graphs use", editable=False),
        Variable("OCIO", _ocio(project), "project",
                 "The colour configuration in use (Settings > Project > Colour) — "
                 "empty when each software keeps its own", editable=False),
        Variable("FPS", str(cfg.get("fps", 24)), "project", "Frame rate"),
        Variable("RES_W", str(w), "project", "Output width"),
        Variable("RES_H", str(h), "project", "Output height"),
        Variable("COLORSPACE", str(cfg.get("colorspace", "ACEScg")), "project",
                 "Working color space"),
        Variable("START_FRAME", str(cfg.get("start_frame", 1001)), "project",
                 "Default first frame for shots"),
        Variable("VERSION_PADDING", str(pad), "project", "Digits in version numbers"),
    ]


def _local_root(project) -> str:
    from escale.core import context as core_context

    return core_context.local_root(project)


def _ocio(project) -> str:
    """The colour configuration the project sends to a software (its file,
    or the name of a built-in one), empty when it sends none."""
    try:
        from escale.core import color as core_color

        return str(core_color.environment(project).get(core_color.ENV_CONFIG, ""))
    except Exception:                 # colour must never stop the variables
        log.debug("colour configuration not read", exc_info=True)
        return ""


def computer_name() -> str:
    """The name of this computer, as its system says it."""
    import os
    import socket

    return (os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME")
            or socket.gethostname() or "")


def derived_variables(project, templates: dict | None = None) -> list[Variable]:
    """Read-only variables computed from other variables/templates."""
    from escale.core import templates as _templates

    tpls = templates or _templates.get_templates(project)
    entity_tpl = tpls.get("assetName", {}).get("template", "$PROJECT_ABBR_$CATEGORY_$NAME")
    return [
        Variable("ENTITY", entity_tpl, "derived", "Full entity name (read-only)",
                 editable=False),
    ]


def context_variables(context: dict | None) -> list[Variable]:
    """Context-scope variables from a resolve-time context dict.

    Recognized keys (all optional): dept, task, version (int or str),
    padding, category, category_folder, name, variant, sequence, shot,
    seq, ext, product, aov, frame, entity, entity_folder.
    """
    ctx = context or {}
    out: list[Variable] = []

    def add(key: str, value, desc: str):
        if value is None or value == "":
            return
        out.append(Variable(key, str(value), "context", desc))

    version = ctx.get("version")
    if isinstance(version, tuple):            # a naming.Version -> "v01.001"
        version = naming.Version(version).text
    elif isinstance(version, int):            # legacy padded number
        pad = int(ctx.get("padding", 4))
        version = f"v{version:0{pad}d}"

    add("DEPT", ctx.get("dept"), "Current department")
    add("TASK", ctx.get("task"), "Current task")
    add("VERSION", version, "Current version (v01.001)")
    add("CATEGORY", ctx.get("category"), "Asset category code")
    add("CATEGORY_FOLDER", ctx.get("category_folder"), "Asset category folder")
    add("NAME", ctx.get("name"), "Entity short name")
    add("VARIANT", ctx.get("variant"), "Asset variant (LOD + geo)")
    add("SEQUENCE", ctx.get("sequence"), "Sequence (sqXXXX)")
    add("SEQ", ctx.get("seq"), "Sequence number (padded)")
    add("SHOT", ctx.get("shot"), "Shot number (padded)")
    add("SHOTNAME", ctx.get("shotname"), "Shot (shXXXX)")
    add("ESC_ASSET", ctx.get("asset_path"),
        "The folder of the open asset — empty in a shot's scene")
    add("ESC_SHOT", ctx.get("shot_path"),
        "The folder of the open shot — empty in an asset's scene")
    add("ENTITY", ctx.get("entity"), "Full entity name")
    add("ENTITY_FOLDER", ctx.get("entity_folder"), "Entity folder path")
    add("EXT", ctx.get("ext"), "File extension")
    add("PRODUCT", ctx.get("product"), "Publish product type")
    add("AOV", ctx.get("aov"), "Render pass")
    add("FRAME", ctx.get("frame"), "Frame number (padded)")
    return out


def user_variables(user_settings: dict | None) -> list[Variable]:
    """User-scope variables from the per-user settings mapping."""
    us = user_settings or {}
    out = [Variable("USER", str(us.get("login", "")), "user", "Logged-in artist"),
           Variable("COMPUTERNAME", computer_name(), "user", "Name of this computer",
                    editable=False)]
    dcc = us.get("dcc", {}) if isinstance(us.get("dcc"), dict) else {}
    labels = {
        "houdini": "HOUDINI_PATH",
        "maya": "MAYA_PATH",
        "nuke": "NUKE_PATH",
        "resolve": "RESOLVE_PATH",
    }
    for key, var in labels.items():
        path = dcc.get(key, "")
        if path:
            out.append(Variable(var, str(path), "user", f"DCC install on this machine"))
    return out


def custom_variables(mapping: dict | None, scope: str) -> list[Variable]:
    """User-defined variables from a ``{KEY: {value, desc}}`` config mapping."""
    out: list[Variable] = []
    for key, spec in (mapping or {}).items():
        if not is_valid_key(str(key)):
            continue
        if isinstance(spec, dict):
            out.append(Variable(str(key), str(spec.get("value", "")), scope,
                                str(spec.get("desc", "")), custom=True))
        else:
            out.append(Variable(str(key), str(spec), scope, custom=True))
    return out


def collect(project=None, context: dict | None = None,
            user_settings: dict | None = None) -> dict[str, Variable]:
    """Collect every variable visible in *project* as ``{key: Variable}``.

    Later scopes never overwrite earlier definitions of the same key —
    project config wins over context, context over user.
    """
    ordered: list[Variable] = []
    if project is not None:
        ordered += builtin_project_variables(project)
        ordered += custom_variables(project.config.get("variables"), "project")
        ordered += derived_variables(project)
    ordered += context_variables(context)
    ordered += user_variables(user_settings)
    if user_settings:
        ordered += custom_variables(user_settings.get("variables"), "user")

    out: dict[str, Variable] = {}
    for var in ordered:
        out.setdefault(var.key, var)
    return out


# ---------------------------------------------------------------------------
# Template resolution
# ---------------------------------------------------------------------------

def _token_regex(keys) -> re.Pattern | None:
    """Alternation regex over known keys, longest first (so $PROJECT_ABBR
    is matched before $PROJECT)."""
    names = sorted((k for k in keys if is_valid_key(k)), key=len, reverse=True)
    if not names:
        return None
    return re.compile(r"\$(" + "|".join(re.escape(n) for n in names) + r")")


def resolve_detailed(template: str, values: dict) -> tuple[str, set]:
    """Resolve ``$TOKENS`` in *template* against *values* (str or Variable).

    ``[optional]`` segments are dropped when any token inside is missing or
    empty. Returns ``(resolved, missing_keys)`` — unknown tokens outside
    optional segments are left as-is and reported in *missing_keys*.
    """
    vals = {k: (v.value if isinstance(v, Variable) else str(v))
            for k, v in values.items()}
    rx = _token_regex(vals.keys())
    missing: set = set()

    def sub_known(text: str) -> str:
        return rx.sub(lambda m: vals[m.group(1)], text) if rx else text

    def optional(m: re.Match) -> str:
        inner = m.group(1)
        resolved = sub_known(inner)
        # any $TOKEN left, or a referenced value that was empty -> drop
        if "$" in resolved:
            return ""
        if rx:
            for tok in rx.findall(inner):
                if not vals.get(tok):
                    return ""
        return resolved

    text = _OPTIONAL_RE.sub(optional, template)
    text = sub_known(text)
    for m in re.finditer(r"\$([A-Z][A-Z0-9_]*)", text):
        missing.add(m.group(1))
    return text, missing


def resolve(template: str, values: dict) -> str:
    """Resolve a template, ignoring unknown tokens (left verbatim)."""
    return resolve_detailed(template, values)[0]


def used_in(key: str, templates: dict, known_keys=None) -> list[str]:
    """Return the template keys whose template string references ``$key``.

    Tokenization matches :func:`resolve`: the longest known key wins, so
    ``$PROJECT`` inside ``$PROJECT_ABBR`` does not count as a use of
    PROJECT. Pass *known_keys* (all visible variable names) for exact
    boundaries; *key* itself is always included.
    """
    keys = set(known_keys or ()) | {key}
    rx = _token_regex(keys)
    if rx is None:
        return []
    out = []
    for tkey, spec in templates.items():
        tpl = spec.get("template", "") if isinstance(spec, dict) else str(spec)
        if key in rx.findall(tpl):
            out.append(tkey)
    return out


# ---------------------------------------------------------------------------
# For the software ESCALE starts (Houdini, Maya, Nuke…)
# ---------------------------------------------------------------------------
# A DCC plugin gives these to the software it launches, next to the scene's
# context (``ESCALE_PROJECT``, ``ESCALE_ENTITY``… — core/context.py):
#
# - the pipeline's own variables, under ``ESCALE_<KEY>`` — ``$ESCALE_FPS``,
#   ``$ESCALE_RES_W``, ``$ESCALE_PROJECT_ABBR``… A bare ``$FPS`` or ``$USER``
#   would fight the software's or the system's own;
# - the variables **you create** (project or user), under the name you gave
#   them — ``STUDIO_LUTS`` is ``$STUDIO_LUTS`` in Houdini — with any
#   ``$OTHER`` variable inside their value already replaced;
# - a created variable that bears the name of a software's **search path**
#   (``HOUDINI_OTLSCAN_PATH``, ``PYTHONPATH``…) is **added** to what the
#   software already has, never put in its place;
# - a created variable that bears a name the system or the software cannot
#   live without (``PATH``, ``HOME``, ``HFS``…) is not sent at all.

ENV_PREFIX = "ESCALE_"

# the built-in variables a software receives, as ESCALE_<KEY>. (The project's
# name and folder are already ESCALE_PROJECT_NAME / ESCALE_PROJECT.)
EXPORTED = ("PROJECT_ABBR", "FPS", "RES_W", "RES_H", "COLORSPACE", "START_FRAME",
            "VERSION_PADDING", "USER")

# search paths: a created variable of that name is ADDED to the software's
# own. The value is what stands for "the default places" in that software's
# syntax (Houdini: ``&``), kept at the end so they are still searched.
PATH_LISTS = {
    "HOUDINI_PATH": "&", "HOUDINI_OTLSCAN_PATH": "&", "HOUDINI_SCRIPT_PATH": "&",
    "HOUDINI_TOOLBAR_PATH": "&", "HOUDINI_VEX_PATH": "&", "HOUDINI_MENU_PATH": "&",
    "PYTHONPATH": "", "NUKE_PATH": "", "MAYA_MODULE_PATH": "", "MAYA_SCRIPT_PATH": "",
    "MAYA_PLUG_IN_PATH": "", "XBMLANGPATH": "", "OFX_PLUGIN_PATH": "",
    "PXR_PLUGINPATH_NAME": "",
}

# names a created variable may not take over in a software's environment
RESERVED_ENV = frozenset({
    "PATH", "HOME", "USER", "USERNAME", "USERPROFILE", "LOGNAME", "SHELL", "PWD", "LANG",
    "TEMP", "TMP", "TMPDIR", "DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR",
    "SYSTEMROOT", "WINDIR", "COMSPEC", "APPDATA", "LOCALAPPDATA", "PROGRAMFILES",
    "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "PYTHONHOME",
    "HFS", "HH", "HB", "HIP", "HIPNAME", "HIPFILE", "JOB",
    "MAYA_LOCATION", "NUKE_TEMP_DIR",
    "COMPUTERNAME", "HOSTNAME",
})

# the short names set by ESCALE under their own name (core/context.py)
SHORT_ENV = ("ESC_PROJECT", "ESC_PROJECT_LOCAL", "ESC_ASSET", "ESC_SHOT")


# the scene's context, as core/context.py names it in a software
_CONTEXT_ENV = {"DEPT": "DEPARTMENT", "TASK": "TASK", "VERSION": "VERSION",
                "CATEGORY": "CATEGORY", "SEQUENCE": "SEQUENCE", "ENTITY": "ENTITY"}


def env_state(key: str) -> str:
    """How a **created** variable named *key* reaches a software ESCALE
    starts: ``sent`` (under its own name), ``added`` (to the software's own
    search path of that name) or ``reserved`` (not sent: the system or the
    software needs that name for itself)."""
    key = str(key)
    if key in PATH_LISTS:
        return "added"
    if key in RESERVED_ENV or key.startswith(ENV_PREFIX) or key.startswith("ESC_"):
        return "reserved"
    return "sent"


def env_name(var: Variable) -> tuple[str, str]:
    """``(name, how)`` of *var* in a software ESCALE starts — the name is
    empty when it is not sent. *how* is ``builtin`` (``ESCALE_<KEY>``),
    ``sent``, ``added``, ``reserved`` or ``no`` (a variable that only means
    something inside ESCALE: a naming template, the path of a software)."""
    if var.custom:
        state = env_state(var.key)
        return ("" if state == "reserved" else var.key), state
    if var.scope in ("project", "user") and var.key in EXPORTED:
        return ENV_PREFIX + var.key, "builtin"
    if var.key in SHORT_ENV or (var.key == "OCIO" and var.scope == "project"):
        return var.key, "builtin"            # under its own name
    if var.key in ("PROJECT_ROOT", "ESCALE_PROJECT"):
        return ENV_PREFIX + "PROJECT", "builtin"
    if var.key == "PROJECT" and var.scope == "project":
        return ENV_PREFIX + "PROJECT_NAME", "builtin"
    if var.scope == "context" and var.key in _CONTEXT_ENV:      # core/context.py
        return ENV_PREFIX + _CONTEXT_ENV[var.key], "builtin"
    return "", "no"


def add_to_path_list(key: str, paths, current: str = "") -> str:
    """*current* (a search path as the software reads it: folders joined by
    the system's separator) with *paths* added in front — what is already
    there stays, nothing is listed twice, and the mark of "the default
    places" (Houdini's ``&``) is kept, or put, at the end."""
    import os

    sep = os.pathsep
    default = PATH_LISTS.get(key, "")
    old = [p for p in str(current or "").split(sep) if p]
    new = [str(p).strip() for p in (paths if not isinstance(paths, str)
                                    else str(paths).split(sep))]
    parts: list[str] = []
    for part in [p for p in new if p] + old:
        if part != default and part not in parts:
            parts.append(part)
    if default:
        parts.append(default)
    return sep.join(parts)


def environment(project=None, user_settings: dict | None = None, base=None) -> dict:
    """The variables of the Variables page as environment variables for a
    software ESCALE starts (see the rules above this function). *base* is
    the environment the software starts from (the current one by default):
    a search path is added to what *base* already holds."""
    import os

    base = os.environ if base is None else base
    table = collect(project, None, user_settings)
    values = {key: var.value for key, var in table.items()}
    out: dict[str, str] = {}
    # the project's colour configuration (OCIO and, when chosen, the display
    # and the view to open with): every software reads these by itself. A
    # variable created by hand under the same name, below, has the last word.
    try:
        from escale.core import color as core_color

        out.update(core_color.environment(project))
    except Exception:                         # colour must never stop a software starting
        log.debug("colour variables not built", exc_info=True)
    for key in EXPORTED:
        var = table.get(key)
        if var is not None and var.scope in ("project", "user") and var.value not in (None, ""):
            out[ENV_PREFIX + key] = str(var.value)
    if project is not None:
        # the project's folder under its short name — and the local one,
        # empty until a project has one (the asset's and the shot's come
        # with the scene: core/context.py)
        from pathlib import Path

        out["ESC_PROJECT"] = Path(project.root).as_posix()
        out["ESC_PROJECT_LOCAL"] = _local_root(project)
    created = []                              # the user's, then the project's (which wins)
    if user_settings:
        created += custom_variables(user_settings.get("variables"), "user")
    if project is not None:
        created += custom_variables(project.config.get("variables"), "project")
    for var in created:
        state = env_state(var.key)
        value = resolve(var.value, values).strip()
        if state == "reserved" or not value:
            continue
        if state == "added":
            out[var.key] = add_to_path_list(
                var.key, value, out.get(var.key) or base.get(var.key, ""))
        else:
            out[var.key] = value
    return out

