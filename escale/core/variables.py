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

import re
from dataclasses import dataclass, field
from escale.core import naming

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
        Variable("PROJECT_ROOT", str(project.root), "project", "Root folder on disk"),
        Variable("ESCALE_PROJECT", str(project.root), "project",
                 "Project root on THIS machine — paths stored as $ESCALE_PROJECT/... "
                 "work on every computer (DERIVE graphs)", editable=False),
        Variable("FPS", str(cfg.get("fps", 24)), "project", "Frame rate"),
        Variable("RES_W", str(w), "project", "Output width"),
        Variable("RES_H", str(h), "project", "Output height"),
        Variable("COLORSPACE", str(cfg.get("colorspace", "ACEScg")), "project",
                 "Working color space"),
        Variable("START_FRAME", str(cfg.get("start_frame", 1001)), "project",
                 "Default first frame for shots"),
        Variable("VERSION_PADDING", str(pad), "project", "Digits in version numbers"),
        Variable("FRAME_PADDING", str(cfg.get("frame_padding", 4)), "project",
                 "Digits in frame numbers"),
    ]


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
    out = [Variable("USER", str(us.get("login", "")), "user", "Logged-in artist")]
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
                                str(spec.get("desc", ""))))
        else:
            out.append(Variable(str(key), str(spec), scope))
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
