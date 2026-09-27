"""Naming templates — every automatic name is built from a $VARIABLE template.

Defaults mirror the built-in PROTOCOL naming (``naming.py``); projects can
override any template under the ``naming_templates`` key of
``project_config.yaml``. Templates are resolved with
:func:`escale.core.variables.resolve`.
"""

from __future__ import annotations

from escale.core import variables as _vars
from escale.core.config import (
    ASSETS_DIR,
    EXPORT_DIR,
    PLAYBLASTS_DIR,
    PRODUCTION_DIR,
    RENDERS_DIR,
    SCENEFILES_DIR,
    SHOTS_DIR,
)

# Ordered: the Settings page shows them in this order.
DEFAULT_TEMPLATES: dict[str, dict] = {
    "scene": {
        "label": "Scene file",
        "template": "$ENTITY_$DEPT_$TASK_$VERSION.$EXT",
    },
    "playblast": {
        "label": "Playblast",
        "template": f"{PLAYBLASTS_DIR}/$ENTITY_$DEPT_$TASK_$VERSION.$EXT",
    },
    "render": {
        "label": "Render",
        "template": f"{RENDERS_DIR}/$DEPT/$VERSION/$AOV/$ENTITY_$AOV.$FRAME.exr",
    },
    "export": {
        "label": "Export / publish",
        "template": f"{EXPORT_DIR}/$PRODUCT/$VERSION/$ENTITY_$PRODUCT.$EXT",
    },
    "assetFolder": {
        "label": "Asset folder",
        "template": f"{PRODUCTION_DIR}/{ASSETS_DIR}/$CATEGORY_FOLDER/$ENTITY",
    },
    "shotFolder": {
        "label": "Shot folder",
        "template": f"{PRODUCTION_DIR}/{SHOTS_DIR}/$SEQUENCE/$ENTITY",
    },
    "deptFolder": {
        "label": "Department folder",
        "template": f"$ENTITY_FOLDER/{SCENEFILES_DIR}/$DEPT/$TASK",
    },
    "assetName": {
        "label": "Asset name",
        "template": "$PROJECT_ABBR_$CATEGORY_$NAME[_$VARIANT]",
    },
    "shotName": {
        "label": "Shot name",
        "template": "sq$SEQ_sh$SHOT",
    },
}


def get_templates(project) -> dict[str, dict]:
    """Return the project's naming templates: defaults + config overrides.

    The result maps key -> {label, template}; overrides only replace the
    template string, never the label.
    """
    overrides = project.config.get("naming_templates", {}) if project else {}
    out: dict[str, dict] = {}
    for key, spec in DEFAULT_TEMPLATES.items():
        tpl = spec["template"]
        if isinstance(overrides, dict):
            raw = overrides.get(key)
            if isinstance(raw, str) and raw.strip():
                tpl = raw
            elif isinstance(raw, dict) and raw.get("template"):
                tpl = str(raw["template"])
        out[key] = {"label": spec["label"], "template": tpl}
    return out


def set_template(project, key: str, template: str) -> None:
    """Record a template override in the project config (in memory).

    Call ``project.save_config()`` to persist. Setting a template back to
    its default removes the override.
    """
    if key not in DEFAULT_TEMPLATES:
        raise KeyError(f"Unknown naming template '{key}'")
    overrides = project.config.setdefault("naming_templates", {})
    if template.strip() == DEFAULT_TEMPLATES[key]["template"]:
        overrides.pop(key, None)
        if not overrides:
            project.config.pop("naming_templates", None)
    else:
        overrides[key] = template.strip()


def example_context(project) -> dict:
    """A sample resolve context used for live template examples."""
    abbr = project.abbreviation if project else "ADP"
    entity = f"{abbr}_char_battleTank"
    return {
        "dept": "modeling",
        "task": "main",
        "version": (2, 0, 1),
        "padding": int(project.config.get("versioning", {}).get("padding", 4)) if project else 4,
        "category": "char",
        "category_folder": "character",
        "name": "battleTank",
        "variant": "1A",
        "sequence": "sq0010",
        "seq": "0010",
        "shot": "0020",
        "shotname": "sh0020",
        "entity": entity,
        "entity_folder": f"{PRODUCTION_DIR}/{ASSETS_DIR}/character/{entity}",
        "ext": "hip",
        "product": "usdModeling",
        "aov": "beauty",
        "frame": "1001",
    }


def example_for(project, key: str, template: str | None = None,
                user_settings: dict | None = None) -> str:
    """Resolve one template against the sample context for a live example."""
    templates = get_templates(project)
    tpl = template if template is not None else templates[key]["template"]
    values = _vars.collect(project, context=example_context(project),
                           user_settings=user_settings)
    # For examples, the derived ENTITY must resolve to the sample entity name,
    # not to its own template string.
    ctx = example_context(project)
    values = dict(values)
    values["ENTITY"] = _vars.Variable("ENTITY", ctx["entity"], "derived")
    return _vars.resolve(tpl, values)
