"""Tests for the per-user settings store."""

from escale.core import user_settings


def _isolate(tmp_path, monkeypatch):
    path = tmp_path / "escale" / "settings.yaml"
    monkeypatch.setenv("ESCALE_USER_CONFIG", str(path))
    return path


def test_defaults_when_missing(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    settings = user_settings.load()
    assert settings["login"]
    assert settings["preferences"]["default_view"] == "list"
    assert settings["dcc"]["houdini"] == ""


def test_save_and_reload(tmp_path, monkeypatch):
    path = _isolate(tmp_path, monkeypatch)
    settings = user_settings.load()
    settings["display_name"] = "Aiden Rourke"
    settings["dcc"]["houdini"] = "/opt/hfs21.0/bin/houdini"
    assert user_settings.save(settings) == path
    again = user_settings.load()
    assert again["display_name"] == "Aiden Rourke"
    assert again["dcc"]["houdini"] == "/opt/hfs21.0/bin/houdini"
    # defaults still merged for untouched keys
    assert again["preferences"]["open_after_save"] == "stay"


def test_update_deep_merges(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    user_settings.update(preferences={"text_size": 15})
    settings = user_settings.load()
    assert settings["preferences"]["text_size"] == 15
    assert settings["preferences"]["default_view"] == "list"


def test_broken_file_falls_back(tmp_path, monkeypatch):
    path = _isolate(tmp_path, monkeypatch)
    path.parent.mkdir(parents=True)
    path.write_text("[not: a: mapping")
    settings = user_settings.load()
    assert settings["preferences"]["default_view"] == "list"
