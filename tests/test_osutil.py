"""Tests for the Windows/Linux differences (escale.core.osutil) and the
log-file fallback used when there is no terminal (Windows exe)."""

import logging
import logging.handlers
import sys
from pathlib import Path

from escale import log as escale_log
from escale.core import osutil, thumbs


def test_cache_dir_linux(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert osutil.user_cache_dir() == tmp_path / "escale"
    assert osutil.log_dir() == tmp_path / "escale" / "logs"
    monkeypatch.delenv("XDG_CACHE_HOME")
    assert osutil.user_cache_dir() == Path.home() / ".cache" / "escale"


def test_cache_dir_windows(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert osutil.user_cache_dir() == tmp_path / "ESCALE"
    monkeypatch.delenv("LOCALAPPDATA")
    assert osutil.user_cache_dir() == Path.home() / "AppData" / "Local" / "ESCALE"


def test_thumb_cache_follows_user_cache(monkeypatch, tmp_path):
    monkeypatch.delenv("ESCALE_THUMB_CACHE", raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert thumbs.cache_dir() == tmp_path / "ESCALE" / "thumbs"
    monkeypatch.setenv("ESCALE_THUMB_CACHE", str(tmp_path / "x"))
    assert thumbs.cache_dir() == tmp_path / "x"


def test_subprocess_flags(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert osutil.no_window() == {}
    assert osutil.detached() == {"start_new_session": True}
    monkeypatch.setattr(sys, "platform", "win32")
    assert osutil.no_window() == {"creationflags": osutil.CREATE_NO_WINDOW}
    flags = osutil.detached()["creationflags"]
    assert flags & osutil.DETACHED_PROCESS and flags & osutil.CREATE_NEW_PROCESS_GROUP


def test_an_application_is_started_apart_from_escale_s_console(monkeypatch, tmp_path):
    """In a console window (the debug and dev launchers on Windows), Houdini
    took ESCALE's console for its own: closing it closed Houdini. The
    command then goes through a helper that has no console."""
    cmd = [tmp_path / "bin" / "houdinifx.exe", "scene.hip"]
    plain = [str(cmd[0]), "scene.hip"]
    monkeypatch.setattr(sys, "platform", "linux")
    assert not osutil.has_console() and osutil.apart(cmd) == plain       # never elsewhere
    monkeypatch.setattr(sys, "platform", "win32")
    assert not osutil.has_console()            # no console to ask (this is not Windows): none
    assert osutil.apart(cmd) == plain          # the normal launcher: started as before
    monkeypatch.setattr(osutil, "has_console", lambda: True)
    python = tmp_path / "python" / "python.exe"
    python.parent.mkdir()
    python.write_text("")
    monkeypatch.setattr(sys, "executable", str(python))
    assert osutil.apart(cmd) == [str(python), "-c", osutil._RELAY, *plain]
    python.with_name("pythonw.exe").write_text("")                       # the no-console Python
    relayed = osutil.apart(cmd)
    assert relayed[:2] == [str(python.with_name("pythonw.exe")), "-c"] and relayed[3:] == plain
    # what the helper runs: the command it was given, on its own, nothing to read or write
    compile(osutil._RELAY, "relay", "exec")
    assert "sys.argv[1:]" in osutil._RELAY and "creationflags=520" in osutil._RELAY
    assert osutil._RELAY.count("subprocess.DEVNULL") == 3


def test_no_terminal_logs_to_file(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "stderr", None)        # what pythonw gives you
    assert escale_log.has_terminal() is False
    handler = escale_log._handler()
    try:
        assert isinstance(handler, logging.handlers.RotatingFileHandler)
        assert Path(handler.baseFilename) == tmp_path / "escale" / "logs" / "escale.log"
    finally:
        handler.close()


def test_terminal_logs_to_stderr(monkeypatch):
    assert escale_log.has_terminal() is True
    handler = escale_log._handler()
    assert type(handler) is logging.StreamHandler
