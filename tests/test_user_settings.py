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


def test_remember_project(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    user_settings.remember_project("ADEPT", "ADP", "/projects/ADEPT")
    user_settings.remember_project("Helix", "HLX", "/projects/Helix")
    # re-opening an existing project moves it to the front, no duplicate
    user_settings.remember_project("ADEPT", "ADP", "/projects/ADEPT")
    s = user_settings.load()
    roots = [r["root"] for r in s["recent_projects"]]
    assert roots == ["/projects/ADEPT", "/projects/Helix"]
    assert s["last_project"] == "/projects/ADEPT"


def test_remember_project_limit(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    for i in range(7):
        user_settings.remember_project(f"P{i}", "PPP", f"/p/{i}")
    s = user_settings.load()
    assert len(s["recent_projects"]) == 5
    assert s["recent_projects"][0]["root"] == "/p/6"


def test_broken_file_falls_back(tmp_path, monkeypatch):
    path = _isolate(tmp_path, monkeypatch)
    path.parent.mkdir(parents=True)
    path.write_text("[not: a: mapping")
    settings = user_settings.load()
    assert settings["preferences"]["default_view"] == "list"
