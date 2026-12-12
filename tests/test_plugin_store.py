"""The plugin store (escale/core/plugin_store.py): sources, catalogs,
installing and uninstalling — all offline, on throwaway folders."""

import zipfile
from pathlib import Path

import pytest

from escale.core import plugin_store as store
from escale.core import plugins
from escale.core.exceptions import PluginError

REPO_CATALOG = Path(__file__).resolve().parent.parent / "catalog"


def _plugin(folder: Path, pid: str, version: str = "0.1.0", color: str = "#F08A4B") -> Path:
    folder.mkdir(parents=True)
    (folder / "plugin.yaml").write_text(
        f"id: {pid}\nname: {pid.title()}\nversion: {version}\nicon: flame\n"
        f"color: \"{color}\"\ndescription: test plugin\n")
    (folder / "plugin.py").write_text("def activate(window):\n    pass\n")
    return folder


@pytest.fixture
def user(tmp_path, monkeypatch):
    target = tmp_path / "user_plugins"
    monkeypatch.setattr(plugins, "user_dir", lambda: target)
    return target


def test_only_derive_and_variables_ship_inside(tmp_path):
    ids = {p.id for p in plugins.discover([plugins.builtin_dir()])}
    assert ids == {"derive", "variables"}
    derive = next(p for p in plugins.discover([plugins.builtin_dir()]) if p.id == "derive")
    assert derive.default_enabled and plugins.is_enabled(derive, {})    # on by default
    assert derive.color == "#A98BF5" and not derive.removable


def test_the_repo_catalog_offers_macro_and_houdini():
    res = store.read_source(str(REPO_CATALOG))
    assert not res.error and {o.id for o in res.offers} >= {"macro", "houdini"}
    assert all(o.folder is not None for o in res.offers)                 # copied as is


def test_default_sources_and_setting():
    assert store.default_sources()[-1] == store.GITHUB_CATALOG
    assert store.sources({}) == store.default_sources()
    assert store.sources({"plugin_sources": []}) == []                   # the user's choice
    assert store.sources({"plugin_sources": [" /mnt/x ", ""]}) == ["/mnt/x"]
    assert store.source_label(store.GITHUB_CATALOG) == "github.com"


def test_no_network_is_said_quietly_a_wrong_address_is_a_warning(monkeypatch, caplog):
    """A computer that is not connected read "source not reachable" as a
    warning at every start. No network is not a fault: it is said as plain
    information. A source that answers no (404) is still a warning, and the
    Plugins page shows the error in both cases."""
    import logging
    import urllib.error

    address = "https://example.org/escale-plugins.yaml"

    def fails_with(exc):
        def _get(url):
            raise exc
        monkeypatch.setattr(store, "_get", _get)
        caplog.clear()
        with caplog.at_level(logging.DEBUG, logger=store.__name__):
            return store.read_source(address)

    for exc in (urllib.error.URLError("no route"), TimeoutError("timed out"),
                ConnectionResetError("reset")):
        res = fails_with(exc)
        assert res.error and res.offline and not res.offers
        assert [r.levelname for r in caplog.records] == ["INFO"]
        assert "not reachable" in caplog.records[0].getMessage()
    res = fails_with(urllib.error.HTTPError(address, 404, "Not Found", None, None))
    assert "404" in res.error and not res.offline
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    res = fails_with(ValueError("bad"))                    # anything else: a warning too
    assert res.error and not res.offline and caplog.records[0].levelname == "WARNING"
    # a folder that is not there is never "no network"
    gone = store.read_source("/nowhere/at/all")
    assert gone.error == "folder not found" and not gone.offline


def test_the_catalog_of_a_release_is_built_by_itself():
    """A release without its catalog leaves the Plugins page with nothing
    online: GitHub builds and attaches it when a release is published."""
    import yaml

    root = Path(store.__file__).resolve().parents[2]
    text = (root / ".github" / "workflows" / "plugin-catalog.yml").read_text(encoding="utf-8")
    flow = yaml.safe_load(text)
    triggers = flow[True] if True in flow else flow["on"]       # YAML reads a bare "on" as true
    assert triggers["release"]["types"] == ["published"] and "workflow_dispatch" in triggers
    assert flow["permissions"] == {"contents": "write"}
    runs = " ".join(step.get("run", "") for step in flow["jobs"]["attach"]["steps"])
    assert "tools/build_catalog.py dist/catalog" in runs
    assert 'gh release upload "$TAG" dist/catalog/*' in runs
    # the address ESCALE reads is the latest release's file of that name
    assert store.GITHUB_CATALOG.endswith(f"/releases/latest/download/{store.CATALOG}")


def test_folder_source_install_update_uninstall(tmp_path, user):
    share = tmp_path / "share"
    _plugin(share / "houdini", "houdini", "0.1.0")
    (share / "notes").mkdir()                                           # not a plugin: ignored
    res = store.read_source(str(share))
    (offer,) = res.offers
    assert offer.version == "0.1.0" and offer.color == "#F08A4B"
    assert store.rows([], [res])[0].state == "available"
    dest = store.install(offer)
    assert dest == user / "houdini" and (dest / "plugin.py").is_file()
    installed = plugins.discover([user])
    assert installed[0].removable
    (row,) = store.rows(installed, [res])
    assert row.state == "installed"
    # a newer version on the share: an update
    (share / "houdini" / "plugin.yaml").write_text(
        (share / "houdini" / "plugin.yaml").read_text().replace("0.1.0", "0.10.0"))
    res = store.read_source(str(share))
    assert store.rows(installed, [res])[0].state == "update"
    store.install(res.offers[0])
    assert plugins.discover([user])[0].version == "0.10.0"
    assert not list(user.glob(".houdini.old"))                         # the backup is gone
    store.uninstall(plugins.discover([user])[0])
    assert not (user / "houdini").exists()
    with pytest.raises(PluginError, match="built into"):
        store.uninstall(next(p for p in plugins.discover([plugins.builtin_dir()])
                             if p.id == "derive"))


def test_built_catalog_installs_and_checks_sha(tmp_path, user):
    src = _plugin(tmp_path / "src" / "macro", "macro", "1.2.0")
    (src / "icon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
    out = tmp_path / "release"
    catalog = store.build_catalog([src], out)
    assert catalog.name == store.CATALOG and (out / "macro-1.2.0.zip").is_file()
    res = store.read_source(str(out))
    (offer,) = res.offers
    assert offer.sha256 and offer.icon_svg.startswith("<svg") and offer.archive.endswith(".zip")
    assert store.install(offer) == user / "macro"
    assert (user / "macro" / "icon.svg").is_file()
    offer.sha256 = "0" * 64
    with pytest.raises(PluginError, match="sha256"):
        store.install(offer)


def test_refuses_bad_downloads(tmp_path, user):
    bad = tmp_path / "evil.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../escape.py", "x")
    offer = store.Offer("evil", "Evil", "1", str(tmp_path), archive=str(bad))
    with pytest.raises(PluginError, match="unsafe"):
        store.install(offer)
    other = _plugin(tmp_path / "other", "other")
    with pytest.raises(PluginError, match="not 'wanted'"):
        store.install(store.Offer("wanted", "Wanted", "1", "x", folder=other))
    with pytest.raises(PluginError, match="https"):
        store._get("http://example.com/escale-plugins.yaml")
    url = store.Offer("x", "X", "1", "https://h", archive="https://h/x.zip")
    assert url.sha256 == ""
    assert not (user / "evil").exists() and not (user / "wanted").exists()


def test_a_broken_source_is_reported_not_raised(tmp_path):
    assert store.read_source(str(tmp_path / "nowhere")).error == "folder not found"
    (tmp_path / store.CATALOG).write_text("hello: world\n")
    assert "not an ESCALE plugin catalog" in store.read_source(str(tmp_path)).error


def test_version_order():
    assert store.version_key("1.10.0") > store.version_key("1.9.3") > store.version_key("1.9")
