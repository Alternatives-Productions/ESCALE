"""Terminal logging for ESCALE (``--verbose`` / ``ESCALE_VERBOSE=1``).

Every module logs through ``logging.getLogger("escale.<module>")``. By
default only warnings reach the terminal; verbose mode prints everything —
page changes, selections, versions saved, plugins mounted, Qt's own
messages — plus a full traceback for any error, and a C-level stack if the
process dies hard (``faulthandler``).

When there is no terminal at all — ESCALE started from ``ESCALE.exe`` on
Windows, which runs the windowed ``pythonw`` — the same lines go to a log
file instead, ``escale.log`` in :func:`escale.core.osutil.log_dir`
(``%LOCALAPPDATA%\\ESCALE\\logs``), kept small by rotation.
"""

from __future__ import annotations

import faulthandler
import logging
import logging.handlers
import os
import sys

from escale.core import osutil

ENV_VERBOSE = "ESCALE_VERBOSE"
_FORMAT = "%(asctime)s %(levelname)-5s %(name)s: %(message)s"
_DATE = "%H:%M:%S"
LOG_FILENAME = "escale.log"
_LOG_BYTES = 1_000_000     # rotate at ~1 MB, keep 3 old files


def wanted(flag: bool | None = None) -> bool:
    """Verbose if asked explicitly, else if ``ESCALE_VERBOSE`` is set."""
    if flag is not None:
        return flag
    return os.environ.get(ENV_VERBOSE, "").strip().lower() not in ("", "0", "false", "no")


def setup(verbose: bool | None = None) -> bool:
    """Configure terminal logging once. Returns whether verbose is on."""
    on = wanted(verbose)
    root = logging.getLogger()
    if not getattr(root, "_escale_configured", False):
        handler = _handler()
        handler.setFormatter(logging.Formatter(_FORMAT, _DATE))
        root.addHandler(handler)
        root._escale_configured = True  # type: ignore[attr-defined]
        root._escale_handler = handler  # type: ignore[attr-defined]
    root.setLevel(logging.DEBUG if on else logging.WARNING)
    if on:
        stream = getattr(getattr(root, "_escale_handler", None), "stream", None)
        try:
            faulthandler.enable(file=stream or sys.stderr)
        except (RuntimeError, AttributeError, ValueError):  # pragma: no cover
            pass
        sys.excepthook = _excepthook
        logging.getLogger("escale").debug("verbose logging on (python %s)",
                                          sys.version.split()[0])
    return on


def has_terminal() -> bool:
    """False under the windowed ``pythonw`` (Windows exe), where
    ``sys.stderr`` is ``None`` and every print would be lost."""
    return sys.stderr is not None


def log_file():
    """The log file used when there is no terminal (it may not exist yet)."""
    return osutil.log_dir() / LOG_FILENAME


def _handler() -> logging.Handler:
    """The terminal when there is one, else the rotating log file; if even
    that cannot be created, a handler that drops everything."""
    if has_terminal():
        return logging.StreamHandler(sys.stderr)
    path = log_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        return logging.handlers.RotatingFileHandler(
            path, maxBytes=_LOG_BYTES, backupCount=3, encoding="utf-8")
    except OSError:
        return logging.NullHandler()


def _excepthook(exc_type, exc, tb) -> None:
    logging.getLogger("escale").critical("uncaught exception",
                                         exc_info=(exc_type, exc, tb))


def install_qt_handler() -> None:
    """Route Qt's own warnings (qWarning, QSS problems…) into logging."""
    try:
        from qtpy.QtCore import QtMsgType, qInstallMessageHandler
    except ImportError:  # pragma: no cover - no Qt at all
        return
    log = logging.getLogger("qt")
    levels = {
        QtMsgType.QtDebugMsg: logging.DEBUG,
        QtMsgType.QtInfoMsg: logging.INFO,
        QtMsgType.QtWarningMsg: logging.WARNING,
        QtMsgType.QtCriticalMsg: logging.ERROR,
        QtMsgType.QtFatalMsg: logging.CRITICAL,
    }

    def handler(kind, context, message):
        log.log(levels.get(kind, logging.WARNING), "%s", message)

    qInstallMessageHandler(handler)
