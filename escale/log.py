"""Terminal logging for ESCALE (``--verbose`` / ``ESCALE_VERBOSE=1``).

Every module logs through ``logging.getLogger("escale.<module>")``. By
default only warnings reach the terminal; verbose mode prints everything —
page changes, selections, versions saved, plugins mounted, Qt's own
messages — plus a full traceback for any error, and a C-level stack if the
process dies hard (``faulthandler``).
"""

from __future__ import annotations

import faulthandler
import logging
import os
import sys

ENV_VERBOSE = "ESCALE_VERBOSE"
_FORMAT = "%(asctime)s %(levelname)-5s %(name)s: %(message)s"
_DATE = "%H:%M:%S"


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
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter(_FORMAT, _DATE))
        root.addHandler(handler)
        root._escale_configured = True  # type: ignore[attr-defined]
    root.setLevel(logging.DEBUG if on else logging.WARNING)
    if on:
        try:
            faulthandler.enable()
        except (RuntimeError, AttributeError):  # pragma: no cover - odd stderr
            pass
        sys.excepthook = _excepthook
        logging.getLogger("escale").debug("verbose logging on (python %s)",
                                          sys.version.split()[0])
    return on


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
