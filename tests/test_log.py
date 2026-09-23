"""Tests for the terminal logging switch (escale.log)."""

import logging

from escale import log as escale_log


def test_wanted_reads_env(monkeypatch):
    monkeypatch.delenv(escale_log.ENV_VERBOSE, raising=False)
    assert escale_log.wanted() is False
    for on in ("1", "true", "yes", "anything"):
        monkeypatch.setenv(escale_log.ENV_VERBOSE, on)
        assert escale_log.wanted() is True
    for off in ("", "0", "false", "no"):
        monkeypatch.setenv(escale_log.ENV_VERBOSE, off)
        assert escale_log.wanted() is False
    # an explicit flag beats the environment
    assert escale_log.wanted(True) is True
    monkeypatch.setenv(escale_log.ENV_VERBOSE, "1")
    assert escale_log.wanted(False) is False


def test_setup_sets_root_level(monkeypatch):
    monkeypatch.delenv(escale_log.ENV_VERBOSE, raising=False)
    assert escale_log.setup(True) is True
    assert logging.getLogger().level == logging.DEBUG
    assert escale_log.setup(False) is False
    assert logging.getLogger().level == logging.WARNING
    # configuring twice never stacks handlers
    before = len(logging.getLogger().handlers)
    escale_log.setup(True)
    assert len(logging.getLogger().handlers) == before
