"""The AZOTH panel opened outside Houdini, and the package file that hands
AZOTH to Houdini. The panel part is skipped without Qt; the model is a
pretend one and Houdini a stand-in."""

import importlib.util
import json
import os
import sys
import time

import pytest

from escale.core import plugins
from escale.core.plugin_store import repo_catalog

PLUGIN = repo_catalog() / "azoth"
sys.path.insert(0, str(PLUGIN / "houdini" / "python"))


def _load(name):
    spec = importlib.util.spec_from_file_location(f"escale_catalog_azoth_{name}",
                                                  PLUGIN / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


package = _load("azoth_package")


# -- the package file -------------------------------------------------------------------

def test_the_manifest_reads_and_has_no_page():
    info = plugins.read_manifest(PLUGIN)
    assert info.ok and info.id == "azoth" and info.name == "AZOTH"
    assert "def create_page" not in (PLUGIN / "plugin.py").read_text()


def test_package_is_written_in_every_pref_folder_and_removed(tmp_path):
    prefs = tmp_path / "home"
    (prefs / "houdini21.0").mkdir(parents=True)
    (prefs / "houdini20.5" / "packages").mkdir(parents=True)
    (prefs / "houdini_notes").mkdir()
    generated = tmp_path / "cache" / "hpath"
    written = package.install(parent=prefs, env={}, generated=generated)
    assert sorted(p.parent.parent.name for p in written) == ["houdini20.5", "houdini21.0"]
    data = json.loads(written[0].read_text())
    env = {k: v for entry in data["env"] for k, v in entry.items()}
    assert env["ESCALE_AZOTH"] == (PLUGIN / "houdini").as_posix()
    assert env["HOUDINI_PATH"] == {"value": generated.as_posix(), "method": "append"}
    assert "$" not in written[0].read_text() and "\\" not in written[0].read_text()
    panel = (generated / "python_panels" / "azoth.pypanel").read_text()
    assert 'interface name="azoth"' in panel and "def onCreateInterface():" in panel
    menu = (generated / "MainMenuCommon.xml").read_text()
    assert '<subMenu id="azoth_menu">' in menu and "open_in_houdini('')" in menu
    assert "Explain the Selection" in menu
    import xml.dom.minidom

    xml.dom.minidom.parseString(panel)                  # both are well-formed
    xml.dom.minidom.parseString(menu)
    assert package.installed(parent=prefs, env={}) == written
    assert len(package.uninstall(parent=prefs, env={})) == 2
    assert package.installed(parent=prefs, env={}) == []


def test_someone_elses_package_file_is_left_alone(tmp_path):
    prefs = tmp_path / "home"
    target = prefs / "houdini21.0" / "packages" / package.PACKAGE_NAME
    target.parent.mkdir(parents=True)
    target.write_text('{"env": []}')
    assert package.install(parent=prefs, env={}, generated=tmp_path / "g") == []
    assert target.read_text() == '{"env": []}'
    assert package.uninstall(parent=prefs, env={}) == []


def test_the_scripts_houdini_runs_are_valid_python():
    compile(package._menu_script("Explain it's \"this\""), "<menu>", "exec")
    script = package.panel_xml().split("<![CDATA[")[1].split("]]>")[0]
    compile(script, "<panel>", "exec")


def test_switching_the_plugin_on_and_off_from_escale(tmp_path, monkeypatch):
    """The plugin loaded the way ESCALE loads it: On writes the package in
    Houdini's preferences, the popover line says so, Off removes it."""
    from escale_azoth import settings as settings_mod

    home = tmp_path / "home"
    (home / "houdini21.0").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "cache"))
    monkeypatch.delenv("HOUDINI_USER_PREF_DIR", raising=False)
    monkeypatch.setenv(settings_mod.ENV_HOME, str(tmp_path / "azoth_home"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    if sys.platform != "linux":
        pytest.skip("the preference folder is elsewhere on this system")
    module = plugins.load_module(plugins.read_manifest(PLUGIN))
    module.activate(None)
    target = home / "houdini21.0" / "packages" / "escale_azoth.json"
    assert target.is_file()
    assert (tmp_path / "cache" / "escale" / "azoth" / "hpath" / "python_panels"
            / "azoth.pypanel").is_file()
    line = module.status(None)
    assert "in 1 Houdini preference folder" in line and "Claude: no API key" in line
    module.deactivate(None)
    assert not target.exists()
    assert "no Houdini preference folder found" in module.status(None)


# -- the panel ------------------------------------------------------------------------------

@pytest.fixture
def qt():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def home(tmp_path, monkeypatch):
    from escale_azoth import settings as settings_mod

    monkeypatch.setenv(settings_mod.ENV_HOME, str(tmp_path / "azoth_home"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    return tmp_path / "azoth_home"


class Net:
    def __init__(self, *answers):
        self.answers, self.sent = list(answers), []

    def __call__(self, method, url, headers, body, timeout):
        self.sent.append(body)
        return (*self.answers.pop(0), {})


def _wait(qt, until, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end:
        qt.processEvents()
        if until():
            return True
        time.sleep(0.01)
    return False


def _texts(panel, name):
    from PySide6.QtWidgets import QLabel

    return [w.text() for w in panel.findChildren(QLabel) if w.objectName() == name]


def test_a_question_a_change_card_and_apply(qt, home, monkeypatch):
    from tests.test_azoth_houdini import make_hou

    hou = make_hou()
    monkeypatch.setitem(sys.modules, "hou", hou)
    from escale_azoth import app as azoth_app
    from escale_azoth import panel as panel_mod

    net = Net(
        (200, {"stop_reason": "tool_use", "content": [
            {"type": "text", "text": "I will lower the **point count**."},
            {"type": "tool_use", "id": "t1", "name": "houdini_set_parms",
             "input": {"path": "/obj/geo1/scatter1", "values": {"npts": 500}}}]}),
        (200, {"stop_reason": "end_turn", "content": [
            {"type": "text", "text": "Done: `npts` is now 500."}]}))
    session = azoth_app.Session(transport=net)
    bridge = panel_mod.Bridge()
    panel_mod.wire(session, bridge)
    panel = panel_mod.AzothPanel(session=session, bridge_=bridge)
    panel.resize(460, 680)
    panel.show()
    assert panel.model_btn.text() == "Claude  ·  claude-opus-5-5"
    assert panel.ask_btn.isChecked() and not panel.act_btn.isChecked()
    assert panel.chip.text() == "Selected: /obj/geo1/wrangle1"

    panel.input.setPlainText("Fewer points please")
    panel.send()
    assert panel.busy and panel.send_btn.text() == "Stop"
    assert _wait(qt, lambda: panel.findChildren(panel_mod.Card))
    card = panel.findChildren(panel_mod.Card)[0]
    assert card.proposal.lines == ["npts: 5000 -> 500"]
    assert hou.node("/obj/geo1/scatter1").parm("npts").value == 5000      # nothing yet
    card.apply.click()
    assert _wait(qt, lambda: not panel.busy)
    assert hou.node("/obj/geo1/scatter1").parm("npts").value == 500
    assert card.state.text() == "Applied" and panel.send_btn.text() == "Send"
    assert _texts(panel, "user") == ["Fewer points please"]
    assert _texts(panel, "assistant") == ["I will lower the **point count**.",
                                          "Done: `npts` is now 500."]
    assert _texts(panel, "tool") == ["-  Setting parameters on /obj/geo1/scatter1"]
    # the scene lines went in front of the message, not into the bubble
    first = net.sent[0]["messages"][0]["content"]
    assert first.startswith("[scene] file:") and first.endswith("Fewer points please")

    # a panel opened again shows the same conversation
    again = panel_mod.AzothPanel(session=session, bridge_=bridge)
    assert _texts(again, "user") == ["Fewer points please"]
    assert again.findChildren(panel_mod.Card)[0].state.text() == "Applied"

    panel.act_btn.click()
    assert session.settings["mode"] == "act" and session.gate.mode == "act"
    panel.new_chat()
    qt.processEvents()
    assert session.agent.conversation is None and bridge.log == []
    panel.close()
    again.close()


def test_a_refused_key_is_said_in_the_panel(qt, home):
    from escale_azoth import app as azoth_app
    from escale_azoth import panel as panel_mod

    session = azoth_app.Session(transport=Net((401, {"error": {"message": "invalid x-api-key"}})))
    session.agent.context = None
    bridge = panel_mod.Bridge()
    panel_mod.wire(session, bridge)
    panel = panel_mod.AzothPanel(session=session, bridge_=bridge)
    panel.send("hello")
    assert _wait(qt, lambda: not panel.busy)
    assert "refused the API key" in _texts(panel, "error")[0]
    panel.close()


def test_the_artist_writes_the_notebooks_in_the_settings_window(qt, home, monkeypatch):
    from escale_azoth import app as azoth_app
    from escale_azoth import panel as panel_mod

    session = azoth_app.Session()
    dialog = panel_mod.SettingsDialog(session)
    user, learned = dialog.notebooks["user"], dialog.notebooks["memory"]
    assert "I do not know this artist yet" in user.toPlainText()        # the starting entry
    assert "the department" in user.placeholderText()                # the template, greyed
    assert "a trap of a tool" in learned.placeholderText() and learned.toPlainText() == ""
    user.setPlainText("Lookdev, Karma.\n\nShort answers, in French.")
    assert dialog.counts["user"].text().startswith("44 / 1375 characters")
    learned.setPlainText("Our scenes are in metres.")
    dialog.accept()
    assert session.memory.read("user") == ["Lookdev, Karma.", "Short answers, in French."]
    assert session.memory.read("memory") == ["Our scenes are in metres."]
    prompt = azoth_app.Session().system_prompt()
    assert "Short answers, in French." in prompt and "I do not know this artist" not in prompt

    # too long: said, the window stays open, nothing is written
    said = []
    monkeypatch.setattr(panel_mod.QtWidgets.QMessageBox, "warning",
                        staticmethod(lambda *a: said.append(a[-1])))
    again = panel_mod.SettingsDialog(session)
    again.notebooks["user"].setPlainText("x" * 1500)
    assert "too long" in again.counts["user"].text()
    again.accept()
    assert said and "About you is too long" in said[0]
    assert again.result() != panel_mod.QtWidgets.QDialog.Accepted
    assert session.memory.read("user") == ["Lookdev, Karma.", "Short answers, in French."]


def test_settings_window_saves_what_was_typed(qt, home):
    from escale_azoth import app as azoth_app
    from escale_azoth import panel as panel_mod
    from escale_azoth import settings as settings_mod

    session = azoth_app.Session()
    dialog = panel_mod.SettingsDialog(session)
    dialog.provider.setCurrentIndex(settings_mod.ORDER.index("infomaniak"))
    assert not dialog.product.isHidden() and "sent to Infomaniak" in dialog.privacy.text()
    dialog.product.setText("1234")
    dialog.key.setText("ik-key")
    dialog.model.setEditText("mistral-small")
    dialog.provider.setCurrentIndex(settings_mod.ORDER.index("local"))
    assert dialog.product.isHidden() and "nothing AZOTH reads leaves it" in dialog.privacy.text()
    dialog.model.setEditText("qwen-coder")
    dialog.sites.setPlainText("sidefx.com\n\nrmanwiki.pixar.com\n")
    dialog.approve.setChecked(False)
    dialog.accept()
    saved = settings_mod.load()
    assert saved["provider"] == "local" and saved["providers"]["local"]["model"] == "qwen-coder"
    assert saved["providers"]["infomaniak"] == {"base_url": "", "model": "mistral-small",
                                                "api_key": "ik-key", "product_id": "1234"}
    assert saved["web"]["sites"] == ["sidefx.com", "rmanwiki.pixar.com"]
    assert saved["memory"]["approve"] is False
    assert session.resolved()["model"] == "qwen-coder"

    dialog = panel_mod.SettingsDialog(session)
    dialog.port.setValue(0 + 18910)
    dialog._toggle_door()
    try:
        assert session.door is not None and "claude mcp add" in dialog.command.text()
        assert dialog.door_btn.text() == "Close the door"
    finally:
        dialog._toggle_door()
    assert session.door is None and dialog.command.text() == ""
