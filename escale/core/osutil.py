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
- :func:`has_console` and :func:`apart` — when ESCALE runs in a console
  window on Windows (its debug and dev launchers), an application is
  started through a helper that has no console, so the application cannot
  take ESCALE's console for its own and be closed with it.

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


def has_console() -> bool:
    """True when this ESCALE runs in a console window on Windows — started
    by its debug or dev launcher, or from a command prompt. False with the
    normal launcher (no console), and always elsewhere."""
    if not is_windows():
        return False
    try:
        import ctypes

        return bool(ctypes.windll.kernel32.GetConsoleWindow())
    except Exception:
        return False


# What the helper runs: start the command it was given, on its own, and leave.
_RELAY = ("import subprocess, sys; subprocess.Popen(sys.argv[1:], "
          "stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, "
          f"creationflags={DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP})")


def apart(cmd) -> list[str]:
    """The command that starts *cmd* with nothing tying it to ESCALE's
    console. Unchanged when ESCALE has no console.

    A Windows application that finds its parent in a console may take that
    console for its own messages (Houdini does); Windows then closes it with
    the console — closing ESCALE's window closed Houdini, unsaved work
    included. ``detached()`` does not prevent it: the application attaches
    by itself, after it has started. So the command goes through a helper —
    the Python ESCALE runs on, in its no-console form — which starts it and
    leaves: the application's parent has no console to take."""
    cmd = [str(part) for part in cmd]
    if not has_console():
        return cmd
    python = Path(sys.executable)
    windowless = python.with_name("pythonw.exe")
    return [str(windowless if windowless.is_file() else python), "-c", _RELAY, *cmd]
