"""The few places where Windows and Linux differ, in one file.

Everything else in ESCALE is written once for every system; when a module
needs to know which one it runs on, it asks here instead of testing
``sys.platform`` itself:

- :func:`user_cache_dir` — throwaway files (thumbnails, logs):
  ``%LOCALAPPDATA%\\ESCALE`` on Windows, ``$XDG_CACHE_HOME/escale``
  (``~/.cache/escale``) elsewhere.
- :func:`no_window` — extra arguments for ``subprocess.run`` so a
  command-line tool (ffmpeg, hython) does not flash a black console window
  on Windows. Nothing elsewhere.
- :func:`detached` — extra arguments for ``subprocess.Popen`` so an
  application ESCALE opens (Houdini) keeps running on its own.

The Windows flags are written as numbers (the values of
``subprocess.CREATE_NO_WINDOW`` and friends) because those names only exist
in Python on Windows, and the tests run on Linux.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "ESCALE"        # folder name under %LOCALAPPDATA% / %APPDATA%

CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


def is_windows() -> bool:
    """True on Windows (read at call time, so tests can pretend)."""
    return sys.platform == "win32"


def user_cache_dir() -> Path:
    """Where this user's throwaway ESCALE files live on this machine."""
    if is_windows():
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / APP_DIR_NAME
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "escale"


def log_dir() -> Path:
    """Where the log file goes when there is no terminal to print to."""
    return user_cache_dir() / "logs"


def no_window() -> dict:
    """``subprocess.run(..., **no_window())``: hide the console window of a
    command-line tool on Windows."""
    return {"creationflags": CREATE_NO_WINDOW} if is_windows() else {}


def detached() -> dict:
    """``subprocess.Popen(..., **detached())``: start an application that
    lives on its own — closing ESCALE does not close it."""
    if is_windows():
        return {"creationflags": DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}
