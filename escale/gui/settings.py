"""Small persistent app settings (last project, user name) via QSettings."""

from __future__ import annotations

import getpass

from qtpy.QtCore import QSettings

_ORG = "ESCALE"
_APP = "ESCALE"


def _settings() -> QSettings:
    return QSettings(_ORG, _APP)


def last_project() -> str | None:
    return _settings().value("last_project", None)


def set_last_project(path: str) -> None:
    _settings().setValue("last_project", str(path))


def recent_projects() -> list[str]:
    val = _settings().value("recent_projects", [])
    if isinstance(val, str):
        return [val]
    return list(val) if val else []


def add_recent_project(path: str) -> None:
    path = str(path)
    recents = [p for p in recent_projects() if p != path]
    recents.insert(0, path)
    _settings().setValue("recent_projects", recents[:8])


def user_name() -> str:
    val = _settings().value("user_name", None)
    if val:
        return str(val)
    try:
        return getpass.getuser()
    except Exception:
        return "artist"


def set_user_name(name: str) -> None:
    _settings().setValue("user_name", name)
