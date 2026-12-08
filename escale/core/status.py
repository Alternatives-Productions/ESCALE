"""Department status and entity completion.

Every department of an entity carries one of THE PROTOCOL's task statuses
(``STATUSES`` below — the same vocabulary as the studio's Kitsu). Three of
them are derived from disk: ``todo`` (no versions), ``wip`` (versions) and
``done`` (a publish exists for a product of that department — publishing is
the act that makes a department's output real). Every status can also be set
by hand, stored in the entity's ``.escale.yaml`` sidecar under
``dept_status`` — the hand-set value always wins, so a supervisor can ask
for a retake, approve, or omit a department regardless of what is on disk.
"""

from __future__ import annotations

from escale.core.publish import list_publishes as _list_publishes
from escale.core.publish import products_for as _products_for
from escale.core.config import Config

# THE PROTOCOL task statuses, in workflow order.
STATUSES = ("todo", "ready", "wip", "review", "retake", "cbb", "done", "omit")

# Human label + pill kind (= the status key; colors live in gui/theme.py).
STATUS_LABELS = {
    "todo": ("Todo", "todo"),
    "ready": ("Ready", "ready"),
    "wip": ("WIP", "wip"),
    "review": ("Waiting For Approval", "review"),
    "retake": ("Retake", "retake"),
    "cbb": ("Could Be Better", "cbb"),
    "done": ("Done", "done"),
    "omit": ("OMIT", "omit"),
}

# One line each, shown as tooltips in the status menu.
STATUS_MEANING = {
    "todo": "Not started",
    "ready": "Ready to be picked up by someone",
    "wip": "Actively working on it",
    "review": "Uploaded and ready for supervisor review",
    "retake": "Changes requested — check the comment thread",
    "cbb": "Approved, but can have a retake if we have budget and time",
    "done": "Approved and complete",
    "omit": "We don't need this task anymore",
}

# Statuses that count as approved (scene files of such a department read
# "Approved"; the completion bar counts them as finished).
APPROVED = frozenset({"cbb", "done"})
# Statuses meaning "nobody is on it yet" — not counted as started.
INACTIVE = frozenset({"todo", "ready", "omit"})

# Completion weights. ``omit`` is left out of the total altogether.
_WEIGHT = {"todo": 0.0, "ready": 0.0, "wip": 0.5, "review": 0.75,
           "retake": 0.5, "cbb": 1.0, "done": 1.0}

WEIGHTS = _WEIGHT                  # read by the PROTOCOL page (core/protocol_doc.py)

# Values written by earlier versions of ESCALE.
_LEGACY = {"empty": "todo"}


def normalize(status) -> str | None:
    """A valid status key from a stored value (legacy spellings mapped),
    or ``None`` when it is not a status at all."""
    if status is None:
        return None
    key = _LEGACY.get(str(status), str(status))
    return key if key in STATUSES else None


def _published_departments(entity) -> set:
    """Departments (lowercased) that have at least one publish."""
    products = _products_for(entity)
    out = set()
    for info in _list_publishes(entity):
        spec = products.get(info.product_type)
        if spec and spec.get("dept"):
            out.add(str(spec["dept"]).lower())
    return out


def planned_departments(entity) -> list[str]:
    """The project's departments for this kind of entity (asset / shot), in
    the project's order — the *plan*, whether their folders exist or not."""
    from escale.core.entity import is_asset

    kind = "asset" if is_asset(entity) else "shot"
    return [str(d) for d in entity.project.config.get("departments", {}).get(kind, [])]


def existing_departments(entity) -> list[str]:
    """The departments an asset or shot really has — the folders under its
    scene files — in the project's order, then any other, alphabetically.
    A department of the plan that was never created is **not** listed: it
    appears once its folder exists (*Add department* proposes the plan)."""
    on_disk = entity.list_departments()
    planned = [d for d in planned_departments(entity) if d in on_disk]
    return planned + [d for d in on_disk if d not in planned]


def missing_departments(entity) -> list[str]:
    """The departments of the plan this entity does not have yet."""
    on_disk = set(entity.list_departments())
    return [d for d in planned_departments(entity) if d not in on_disk]


def dept_statuses(entity, departments: list[str] | None = None) -> dict[str, str]:
    """Return ``{department: status}`` for *departments* (default: the
    departments that exist in the entity's folder — :func:`existing_departments`)."""
    if departments is None:
        departments = existing_departments(entity)

    meta = Config.get_entity_metadata(entity.path)
    overrides = meta.get("dept_status") if isinstance(meta, dict) else {}
    if not isinstance(overrides, dict):
        overrides = {}
    published = _published_departments(entity)

    out: dict[str, str] = {}
    for dept in departments:
        override = normalize(overrides.get(dept))
        if override is not None:
            out[dept] = override
            continue
        tasks = entity.list_tasks(dept)
        has_versions = any(
            _has_files(entity.scenefiles_path(dept, task)) for task in tasks
        )
        if not has_versions:
            out[dept] = "todo"
        elif dept.lower() in published:
            out[dept] = "done"
        else:
            out[dept] = "wip"
    return out


def _has_files(directory) -> bool:
    if not directory.exists():
        return False
    return any(f.is_file() and not f.name.startswith(".") for f in directory.iterdir())


def dept_overrides(entity) -> dict[str, str]:
    """The hand-set statuses (``{department: status}``), empty if none."""
    meta = Config.get_entity_metadata(entity.path)
    overrides = meta.get("dept_status") if isinstance(meta, dict) else {}
    if not isinstance(overrides, dict):
        return {}
    out = {}
    for dept, value in overrides.items():
        key = normalize(value)
        if key is not None:
            out[str(dept)] = key
    return out


def set_dept_status(entity, dept: str, status: str | None) -> None:
    """Set (or clear, with ``None``) the explicit status override for *dept*."""
    if status is not None:
        key = normalize(status)
        if key is None:
            raise ValueError(f"Unknown status '{status}', expected one of {STATUSES}")
        status = key
    meta = Config.get_entity_metadata(entity.path)
    overrides = meta.get("dept_status")
    if not isinstance(overrides, dict):
        overrides = {}
    if status is None:
        overrides.pop(dept, None)
    else:
        overrides[dept] = status
    Config.set_entity_metadata(entity.path, {"dept_status": overrides})


# -- tasks -------------------------------------------------------------------
# A task inherits its department's status unless it has its own, stored in
# the same sidecar under ``task_status: {department: {task: status}}``. The
# department's status is never derived from its tasks — the two layers are
# independent by design.

def task_overrides(entity, dept: str | None = None) -> dict:
    """Hand-set task statuses: ``{dept: {task: status}}``, or just
    ``{task: status}`` for one *dept*."""
    meta = Config.get_entity_metadata(entity.path)
    raw = meta.get("task_status") if isinstance(meta, dict) else {}
    if not isinstance(raw, dict):
        raw = {}
    out: dict[str, dict[str, str]] = {}
    for d, tasks in raw.items():
        if not isinstance(tasks, dict):
            continue
        for task, value in tasks.items():
            key = normalize(value)
            if key is not None:
                out.setdefault(str(d), {})[str(task)] = key
    if dept is not None:
        return out.get(dept, {})
    return out


def task_statuses(entity, dept: str, dept_status: str | None = None) -> dict[str, str]:
    """``{task: status}`` for every task of *dept*: its own status when set,
    else the department's (*dept_status*, computed if not given)."""
    if dept_status is None:
        dept_status = dept_statuses(entity, [dept])[dept]
    own = task_overrides(entity, dept)
    return {task: own.get(task, dept_status) for task in entity.list_tasks(dept)}


def set_task_status(entity, dept: str, task: str, status: str | None) -> None:
    """Set (or clear, with ``None``) one task's own status."""
    if status is not None:
        key = normalize(status)
        if key is None:
            raise ValueError(f"Unknown status '{status}', expected one of {STATUSES}")
        status = key
    meta = Config.get_entity_metadata(entity.path)
    raw = meta.get("task_status")
    if not isinstance(raw, dict):
        raw = {}
    tasks = raw.get(dept)
    if not isinstance(tasks, dict):
        tasks = {}
    if status is None:
        tasks.pop(task, None)
    else:
        tasks[task] = status
    if tasks:
        raw[dept] = tasks
    else:
        raw.pop(dept, None)
    Config.set_entity_metadata(entity.path, {"task_status": raw})


def completion(statuses: dict[str, str]) -> dict:
    """Aggregate ``{pct, done, active, total}`` from a status mapping.

    Weights per status in ``_WEIGHT`` (done / could-be-better = 1, waiting
    for approval = 0.75, wip / retake = 0.5, todo / ready = 0). Omitted
    departments are dropped from the total — same math on every surface.
    """
    counted = {d: s for d, s in statuses.items() if s != "omit"}
    total = len(counted) or 1
    weight = sum(_WEIGHT.get(s, 0.0) for s in counted.values())
    done = sum(1 for s in counted.values() if s in APPROVED)
    active = sum(1 for s in counted.values() if s not in INACTIVE)
    return {
        "pct": round(weight / total * 100),
        "done": done,
        "active": active,
        "total": len(counted),
    }
