"""Department status and entity completion.

Each department of an entity is ``empty`` (no versions), ``wip`` (has
versions), or ``done`` (approved). Status is derived from disk, with an
optional explicit override stored in the entity's ``.escale.yaml`` sidecar
under ``dept_status`` — the override always wins, so a supervisor can
approve or reopen a department regardless of what is derivable.

Derivation of ``done``: a publish exists for a product belonging to that
department (publishing is the act that makes a department's output real).
"""

from __future__ import annotations

from escale.core.publish import list_publishes as _list_publishes
from escale.core.publish import products_for as _products_for
from escale.core.config import Config

STATUSES = ("empty", "wip", "done")

# Human labels + pill kind used by every UI surface.
STATUS_LABELS = {
    "done": ("Approved", "ok"),
    "wip": ("In progress", "warn"),
    "empty": ("Not started", "faint"),
}

_WEIGHT = {"done": 1.0, "wip": 0.5, "empty": 0.0}


def _published_departments(entity) -> set:
    """Departments (lowercased) that have at least one publish."""
    products = _products_for(entity)
    out = set()
    for info in _list_publishes(entity):
        spec = products.get(info.product_type)
        if spec and spec.get("dept"):
            out.add(str(spec["dept"]).lower())
    return out


def dept_statuses(entity, departments: list[str] | None = None) -> dict[str, str]:
    """Return ``{department: status}`` for *departments* (default: on disk +
    project config order)."""
    if departments is None:
        kind = "asset" if entity.__class__.__name__ == "Asset" else "shot"
        configured = entity.project.config.get("departments", {}).get(kind, [])
        on_disk = entity.list_departments()
        departments = list(configured) + [d for d in on_disk if d not in configured]

    meta = Config.get_entity_metadata(entity.path)
    overrides = meta.get("dept_status") if isinstance(meta, dict) else {}
    if not isinstance(overrides, dict):
        overrides = {}
    published = _published_departments(entity)

    out: dict[str, str] = {}
    for dept in departments:
        override = overrides.get(dept)
        if override in STATUSES:
            out[dept] = override
            continue
        tasks = entity.list_tasks(dept)
        has_versions = any(
            _has_files(entity.scenefiles_path(dept, task)) for task in tasks
        )
        if not has_versions:
            out[dept] = "empty"
        elif dept.lower() in published:
            out[dept] = "done"
        else:
            out[dept] = "wip"
    return out


def _has_files(directory) -> bool:
    if not directory.exists():
        return False
    return any(f.is_file() and not f.name.startswith(".") for f in directory.iterdir())


def set_dept_status(entity, dept: str, status: str | None) -> None:
    """Set (or clear, with ``None``) the explicit status override for *dept*."""
    if status is not None and status not in STATUSES:
        raise ValueError(f"Unknown status '{status}', expected one of {STATUSES}")
    meta = Config.get_entity_metadata(entity.path)
    overrides = meta.get("dept_status")
    if not isinstance(overrides, dict):
        overrides = {}
    if status is None:
        overrides.pop(dept, None)
    else:
        overrides[dept] = status
    Config.set_entity_metadata(entity.path, {"dept_status": overrides})


def completion(statuses: dict[str, str]) -> dict:
    """Aggregate ``{pct, done, active, total}`` from a status mapping.

    done = 1, wip = 0.5, empty = 0 — same weighting on every surface.
    """
    total = len(statuses) or 1
    weight = sum(_WEIGHT.get(s, 0.0) for s in statuses.values())
    done = sum(1 for s in statuses.values() if s == "done")
    active = sum(1 for s in statuses.values() if s != "empty")
    return {
        "pct": round(weight / total * 100),
        "done": done,
        "active": active,
        "total": len(statuses),
    }
