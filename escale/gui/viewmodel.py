"""Adapter: turn real core entities (Asset/Shot) into the view-model the v01
Production UI renders — department rows, tasks, scene-file rows, completion,
stat grid values and the history timeline.

Pure-ish (imports core + theme only, no widgets) so it can be unit-tested.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from escale.core import is_asset, list_versions
from escale.core.config import Config


def entity_hue(entity) -> str:
    from escale.gui.theme import category_color
    return category_color(entity.category) if is_asset(entity) else category_color("shot")


def entity_sub(entity) -> str:
    return entity.display_category if is_asset(entity) else entity.sequence


def _dept_status_map(entity) -> dict:
    """Optional per-department approval read from the entity sidecar
    (``dept_status: {model: done, ...}``). Absent → all non-empty depts are 'wip'."""
    try:
        meta = Config.get_entity_metadata(entity.path)
        return dict(meta.get("dept_status", {}))
    except Exception:
        return {}


@dataclass
class DeptRow:
    name: str
    status: str           # empty | wip | done
    versions: int


def departments(entity) -> list:
    """Return one DeptRow per configured department for the entity."""
    if is_asset(entity):
        depts = list(entity.project.asset_departments)
    else:
        depts = list(entity.project.shot_departments)
    # include any extra departments that exist on disk
    for d in entity.list_departments():
        if d not in depts:
            depts.append(d)
    approved = _dept_status_map(entity)
    rows = []
    for d in depts:
        n = _dept_version_count(entity, d)
        if n == 0:
            status = "empty"
        elif str(approved.get(d, "")).lower() == "done":
            status = "done"
        else:
            status = "wip"
        rows.append(DeptRow(name=d, status=status, versions=n))
    return rows


def _dept_version_count(entity, dept) -> int:
    total = 0
    for task in entity.list_tasks(dept):
        total += len(list_versions(entity, dept, task))
    return total


def tasks(entity, dept) -> list:
    """[(task_name, version_count)] for tasks that exist in the department,
    falling back to the project default tasks (0 versions) when none exist."""
    found = entity.list_tasks(dept)
    if not found:
        return [(t, 0) for t in entity.project.default_tasks]
    return [(t, len(list_versions(entity, dept, task=t))) for t in found]


@dataclass
class SceneRow:
    version: int
    filename: str
    user: str
    date: datetime
    size: int
    status: str           # ok | wip
    latest: bool


def scenefiles(entity, dept, task) -> list:
    vers = list_versions(entity, dept, task)
    if not vers:
        return []
    approved = str(_dept_status_map(entity).get(dept, "")).lower() == "done"
    top = max(v.version for v in vers)
    rows = []
    for v in vers:
        is_latest = v.version == top
        status = "ok" if (not is_latest or approved) else "wip"
        rows.append(SceneRow(v.version, v.filename, v.user or "", v.date,
                             v.size, status, is_latest))
    rows.sort(key=lambda r: r.version, reverse=True)
    return rows


_STATUS_WEIGHT = {"done": 1.0, "wip": 0.5, "empty": 0.0}


def completion(entity):
    """Return (percent:int, segments:list[str]) where each segment is a dept status."""
    rows = departments(entity)
    if not rows:
        return 0, []
    avg = sum(_STATUS_WEIGHT[r.status] for r in rows) / len(rows)
    return round(avg * 100), [r.status for r in rows]


def _all_versions(entity):
    out = []
    for r in departments(entity):
        for task in entity.list_tasks(r.name):
            out.extend(list_versions(entity, r.name, task))
    return out


def stats(entity) -> dict:
    from escale.gui.format_utils import relative_time
    rows = departments(entity)
    allv = _all_versions(entity)
    total = len(allv)
    done = sum(1 for r in rows if r.status == "done")
    newest = max((v.date for v in allv if v.date), default=None)
    latest_ver = max((v.version for v in allv), default=0)
    out = {
        "versions": str(total),
        "departments": f"{done}/{len(rows)}",
        "updated": relative_time(newest) if newest else "—",
        "latest": f"v{latest_ver:04d}" if latest_ver else "—",
    }
    if not is_asset(entity):
        out["frames"] = str(getattr(entity, "frames", "")) or "—"
    return out


@dataclass
class TimelineItem:
    version: int
    date: datetime
    user: str
    comment: str
    size: int
    status: str
    latest: bool


def timeline(entity, dept, task) -> list:
    rows = scenefiles(entity, dept, task)
    vers = {v.version: v for v in list_versions(entity, dept, task)}
    out = []
    for r in rows:
        v = vers.get(r.version)
        out.append(TimelineItem(r.version, r.date, r.user,
                                (v.comment if v else "") or "", r.size, r.status, r.latest))
    return out


def sparkline(entity, dept, task, bars: int = 16) -> list:
    """Return up to *bars* normalized heights (0..1) from version sizes (cadence)."""
    vers = sorted(list_versions(entity, dept, task), key=lambda v: v.version)
    if not vers:
        return []
    sizes = [max(v.size, 1) for v in vers][-bars:]
    hi = max(sizes)
    return [0.25 + 0.75 * (s / hi) for s in sizes]


def first_nonempty_department(entity):
    for r in departments(entity):
        if r.status != "empty":
            return r.name
    rows = departments(entity)
    return rows[0].name if rows else None
