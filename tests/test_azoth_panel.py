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
    # the pane is filed under an ESCALE group of New Pane Tab Type, the way
    # Houdini documents it (PaneTabTypeMenu.xml, "pythonpanel::<name>")
    menu = (generated / "PaneTabTypeMenu.xml").read_text()
    assert "<menuDocument>" in menu and '<subMenu id="escale_panes">' in menu
    assert "<label>ESCALE</label>" in menu and '<actionItem id="pythonpanel::azoth">' in menu
    import xml.dom.minidom

    xml.dom.minidom.parseString(panel)                  # all three are well-formed
    xml.dom.minidom.parseString(menu)
    # in the menu bar: one line, AZOTH, inside the ESCALE menu — the menu the
    # Houdini plugin makes, named the same here so the line joins it (and has
    # a menu to sit in when that plugin is off). No AZOTH menu of its own.
    bar = (generated / "MainMenuCommon.xml").read_text()
    tree = xml.dom.minidom.parseString(bar)
    menus = tree.getElementsByTagName("subMenu")
    assert [m.getAttribute("id") for m in menus] == ["escale_menu"]
    assert menus[0].getElementsByTagName("label")[0].firstChild.data == "ESCALE"
    items = menus[0].getElementsByTagName("scriptItem")
    assert [i.getAttribute("id") for i in items] == ["escale_azoth_open"]
    assert items[0].getElementsByTagName("label")[0].firstChild.data == "AZOTH"
    assert "open_in_houdini()" in bar and "azoth_menu" not in bar
    # the same menu as the Houdini plugin's, spelled in both (neither needs the other)
    theirs = (PLUGIN.parent / "houdini" / "houdini_package.py").read_text()
    assert f'<subMenu id="{package.ESCALE_MENU}">' in theirs
    assert f'MENU_LABEL = "{package.ESCALE_LABEL}"' in theirs
    # the whole AZOTH menu an older plugin left in that folder is written over
    old = generated / "MainMenuCommon.xml"
    old.write_text(f'<!-- {package.MARKER} --><mainMenu><menuBar><subMenu id="azoth_menu"/>'
                   "</menuBar></mainMenu>")
    package.write_generated(generated)
    assert "azoth_menu" not in old.read_text() and "escale_azoth_open" in old.read_text()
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
    # the whole name shows: the button is never narrower than its words
    assert panel.model_btn.minimumWidth() > panel.model_btn.fontMetrics().horizontalAdvance(
        panel.model_btn.text())
    assert panel.model_btn.menu() is panel.model_menu and len(panel.model_menu.actions()) == 5
    # the look hangs on a frame inside the pane, whatever Houdini calls the pane itself
    assert panel.body.objectName() == "azoth" and panel.objectName() != "azoth"
    panel.setObjectName("renamed_by_houdini")
    assert panel.model_btn.parent().parent() is panel.body or panel.body.isAncestorOf(
        panel.model_btn)
    assert panel._setup is None                       # a key is there: no setup form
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


def test_a_new_artist_sets_the_key_in_the_pane(qt, tmp_path, monkeypatch):
    """No key yet: the pane shows a small form (service, key, Save and
    test). The key is saved in the owner-only file, tested against the
    service, and never left on screen."""
    from escale_azoth import app as azoth_app
    from escale_azoth import panel as panel_mod
    from escale_azoth import settings as settings_mod

    monkeypatch.setenv(settings_mod.ENV_HOME, str(tmp_path / "azoth_home"))
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "INFOMANIAK_API_KEY",
                 "INFOMANIAK_PRODUCT_ID"):
        monkeypatch.delenv(name, raising=False)
    net = Net((401, {"error": {"message": "invalid x-api-key"}}),
              (200, {"data": [{"id": "claude-opus-5-5"}, {"id": "claude-haiku-5-5"}]}))
    session = azoth_app.Session(transport=net)
    bridge = panel_mod.Bridge()
    panel_mod.wire(session, bridge)
    panel = panel_mod.AzothPanel(session=session, bridge_=bridge)
    panel.show()
    card = panel._setup
    assert card is not None and card.current() == "claude"
    assert card.key.echoMode() == panel_mod.QtWidgets.QLineEdit.Password
    assert card.key.placeholderText() == "paste the key here" and card.product.isHidden()
    assert "only you can read" in card.safe.text() and "never in a scene" in card.safe.text()

    card.save_and_test()                              # nothing typed: said, nothing asked
    assert "no API key" in card.state.text() and net.sent == []

    card.key.setText("sk-wrong-0000")
    card.save_and_test()
    assert card.key.text() == ""                      # the key does not stay on screen
    assert _wait(qt, lambda: card.go.isEnabled() and "refused" in card.state.text())
    assert panel._setup is card                       # still to set up

    card.key.setText("sk-good-9876")
    card.save_and_test()
    assert _wait(qt, lambda: panel._setup is None)
    assert any("Claude answers (2 models)" in t for t in _texts(panel, "note"))
    saved = settings_mod.load()
    assert saved["providers"]["claude"]["api_key"] == "sk-good-9876"
    path = settings_mod.settings_path()
    if sys.platform != "win32":
        assert (path.stat().st_mode & 0o777) == 0o600
    # the saved key is told by its last four characters only, never shown back
    assert panel_mod.key_hint("sk-good-9876", settings_mod.PRESETS["claude"], {}) == \
        "saved (ends with 9876) - type a new one to replace it"
    dialog = panel_mod.SettingsDialog(session)
    assert dialog.key.text() == "" and "ends with 9876" in dialog.key.placeholderText()
    assert not dialog.forget.isHidden()
    dialog.accept()                                   # saving with an empty field keeps the key
    assert settings_mod.load()["providers"]["claude"]["api_key"] == "sk-good-9876"
    dialog = panel_mod.SettingsDialog(session)
    dialog._forget_key()
    dialog.accept()
    assert settings_mod.load()["providers"]["claude"]["api_key"] == ""
    panel.offer_setup()
    assert panel._setup is not None                   # no key again: the form is back
    panel.pick_provider("infomaniak")                 # choosing a service in the bar
    assert panel._setup.current() == "infomaniak" and not panel._setup.product.isHidden()
    panel.close()


def test_an_answer_grows_in_the_pane_and_stop_cuts_it(qt, home):
    from escale_azoth import app as azoth_app
    from escale_azoth import panel as panel_mod
    from escale_azoth import providers

    session = azoth_app.Session(transport=Net())
    session.agent.context = None
    bridge = panel_mod.Bridge()
    panel_mod.wire(session, bridge)
    panel = panel_mod.AzothPanel(session=session, bridge_=bridge)
    panel.show()
    # the pieces of an answer make one label that grows; the whole text replaces it
    bridge.emit_event("delta", text="Two ")
    bridge.emit_event("delta", text="nodes")
    assert _wait(qt, lambda: panel._writing is not None and panel._written == "Two nodes")
    assert panel._writing.text() == "Two nodes"
    bridge.emit_event("text", text="Two nodes feed it.")
    assert _wait(qt, lambda: panel._writing is None)
    assert _texts(panel, "assistant")[-1].strip().startswith("Two nodes feed it.") or \
        "Two nodes feed it." in _texts(panel, "assistant")[-1]
    assert ("delta", {"text": "Two "}) not in bridge.log             # pieces are not kept
    # Stop (the button, or Esc in the field) cuts the answer under way
    stopped = []
    session.agent.stop = lambda: stopped.append(True)
    panel.stop_answer()
    assert stopped == []                                              # nothing running
    panel.set_busy(True)
    assert panel.send_btn.text() == "Stop" and "Esc" in panel.send_btn.toolTip()
    panel.input.stop.emit()
    assert stopped == [True]
    panel.set_busy(False)
    panel.close()


def test_an_earlier_chat_is_taken_up_from_the_pane(qt, home):
    from escale_azoth import app as azoth_app
    from escale_azoth import panel as panel_mod

    net = Net(
        (200, {"stop_reason": "end_turn", "content": [{"type": "text", "text": "A box."}]}),
        (200, {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Other."}]}))
    session = azoth_app.Session(transport=net)
    session.agent.context = None
    bridge = panel_mod.Bridge()
    panel_mod.wire(session, bridge)
    panel = panel_mod.AzothPanel(session=session, bridge_=bridge)
    panel.show()
    panel.send("What is box1?")
    assert _wait(qt, lambda: not panel.busy)
    panel.new_chat()
    panel.send("Something else")
    assert _wait(qt, lambda: not panel.busy)

    panel.fill_chats()
    labels = [a.text() for a in panel.chats_menu.actions() if a.text()]
    assert any("Something else" in t for t in labels) and any("What is box1?" in t for t in labels)
    assert "Open the chats folder" in labels
    where = next(r["where"] for r in session.chats.rows() if r["title"] == "What is box1?")
    panel.resume_chat(where)
    assert _wait(qt, lambda: any("taken up again" in t for t in _texts(panel, "note")))
    from PySide6.QtWidgets import QLabel

    def shown(name):                 # the lines still in the pane (not the ones cleared)
        return [w.text() for w in panel.findChildren(QLabel)
                if w.objectName() == name and not w.isHidden()]

    assert shown("user") == ["What is box1?"]
    assert len(shown("assistant")) == 1 and "A box." in shown("assistant")[0]
    assert session.chat["title"] == "What is box1?"
    panel.resume_chat("2026-01/nothing.json")                          # said, not thrown
    assert "could not be opened" in _texts(panel, "error")[-1]
    panel.close()


def test_settings_open_as_a_window_and_a_failure_is_said(qt, home, monkeypatch):
    from escale_azoth import app as azoth_app
    from escale_azoth import panel as panel_mod

    session = azoth_app.Session()
    bridge = panel_mod.Bridge()
    panel_mod.wire(session, bridge)
    panel = panel_mod.AzothPanel(session=session, bridge_=bridge)
    panel.show()
    panel.open_settings()                             # not a blocking window: it returns
    dialog = panel._settings
    assert dialog is not None and dialog.isVisible() and dialog.isWindow()
    panel.open_settings()                             # again: the same window, brought up
    assert panel._settings is dialog
    dialog.reject()
    assert panel._settings is None
    # whatever goes wrong is written in the pane, never swallowed
    def broken(*_args, **_kwargs):
        raise TypeError("a Qt of another kind")

    monkeypatch.setattr(panel_mod, "SettingsDialog", broken)
    panel.open_settings()
    assert "The settings window could not open - TypeError: a Qt of another kind" in \
        _texts(panel, "error")[-1]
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


def test_the_projects_notebook_and_another_machines_notes_in_settings(qt, home, tmp_path,
                                                                      monkeypatch):
    from escale_azoth import app as azoth_app
    from escale_azoth import panel as panel_mod

    session = azoth_app.Session()
    dialog = panel_mod.SettingsDialog(session)
    assert list(dialog.notebooks) == ["user", "memory"]              # no project here
    session.memory.project_folder = tmp_path / "ADEPT" / "00_pipeline" / "azoth"
    dialog = panel_mod.SettingsDialog(session)
    assert list(dialog.notebooks) == ["user", "memory", "project"]
    assert "a convention of this project" in dialog.notebooks["project"].placeholderText()
    dialog.notebooks["project"].setPlainText("ADP_char_hero has two UV sets")
    dialog.notebooks["user"].setPlainText("Lookdev artist")
    dialog.accept()
    assert (tmp_path / "ADEPT" / "00_pipeline" / "azoth" / "PROJECT.md").read_text() == \
        "ADP_char_hero has two UV sets\n"

    # notes of another machine: shown one by one, the ticked ones kept, nothing replaced
    other = tmp_path / "other_machine"
    other.mkdir()
    (other / "USER.md").write_text("Lookdev artist\n§\nAlso animates on Fridays\n")
    (other / "MEMORY.md").write_text("Karma: half resolution previews\n")
    dialog = panel_mod.SettingsDialog(session)
    seen = []

    def choose(found):
        seen.extend(found)
        return [found[0]]

    result = dialog.bring_in(other, choose=choose)
    assert seen == [("memory", "Karma: half resolution previews"),
                    ("user", "Also animates on Fridays")]
    assert result["added"] == [("memory", "Karma: half resolution previews")]
    assert dialog.notebooks["memory"].toPlainText() == "Karma: half resolution previews"
    assert session.memory.read("user") == ["Lookdev artist"]
    merge = panel_mod.MergeDialog(seen)
    assert [t.text() for t, _k, _e in merge.ticks] == [
        "What AZOTH learned:  Karma: half resolution previews",
        "About you:  Also animates on Fridays"]
    merge.ticks[0][0].setChecked(False)
    assert merge.kept() == [("user", "Also animates on Fridays")]
    said = []
    monkeypatch.setattr(panel_mod.QtWidgets.QMessageBox, "information",
                        staticmethod(lambda *a: said.append(a[-1])))
    assert dialog.bring_in(tmp_path / "nothing_there") is None and "Nothing new" in said[0]


def test_the_starting_set_is_chosen_and_tried_from_settings(qt, home, tmp_path):
    from escale_azoth import app as azoth_app
    from escale_azoth import panel as panel_mod
    from escale_azoth import settings as settings_mod

    private = tmp_path / "studio_starter"
    private.mkdir()
    (private / "USER.md").write_text("")
    (private / "MEMORY.md").write_text("Scenes are in metres.\n")
    session = azoth_app.Session()
    dialog = panel_mod.SettingsDialog(session)
    assert dialog.starter.text() == "" and "shipped with AZOTH" in dialog.starter.placeholderText()
    dialog.starter.setText(str(private))
    assert dialog.give_again() == [("memory", "Scenes are in metres.")]
    assert dialog.notebooks["memory"].toPlainText() == "Scenes are in metres."
    assert "your own starting set" in dialog.counts["user"].text()
    dialog.accept()
    assert settings_mod.load()["memory"]["starter"] == str(private)
    # a folder that is not there: the shipped set is used, and it says so
    dialog = panel_mod.SettingsDialog(azoth_app.Session())
    dialog.starter.setText(str(tmp_path / "nowhere"))
    dialog.give_again()
    assert "your folder was not found" in dialog.counts["user"].text()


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


def test_a_look_changes_without_touching_the_style_object(qt):
    """The settings window could not open in Houdini: "Internal C++ object
    (QProxyStyle) already deleted". The pane asked a widget for its style
    object to draw it again — inside Houdini that object is Houdini's, and
    Python can be left holding a dead one. `restyle` never asks for it."""
    import inspect

    from escale_azoth import panel as panel_mod
    from qtpy import QtGui, QtWidgets

    source = inspect.getsource(panel_mod)
    assert ".style()" not in source.replace("widget.style()", "")     # only named in the note
    host = QtWidgets.QWidget()
    host.setStyleSheet("QLabel#hint { background: #00ff00; } QLabel#error { background: #ff0000; }")
    lay = QtWidgets.QVBoxLayout(host)
    label = QtWidgets.QLabel("12 / 10 characters")
    label.setObjectName("hint")
    lay.addWidget(label)
    host.resize(200, 60)
    host.show()
    QtWidgets.QApplication.processEvents()

    def colour():
        image = label.grab().toImage()
        return QtGui.QColor(image.pixel(2, 2)).name()

    assert colour() == "#00ff00"
    label.setObjectName("error")
    panel_mod.restyle(label)                          # the look follows the new name
    QtWidgets.QApplication.processEvents()
    assert colour() == "#ff0000"
    host.close()


def test_the_windows_say_which_plugin_is_running(qt, home):
    """A copy of the plugin in Houdini that is not the one last downloaded
    looked like fixes that had gone away: the version is on screen."""
    import escale_azoth

    manifest = (PLUGIN / "plugin.yaml").read_text()
    assert f"version: {escale_azoth.VERSION}" in manifest and escale_azoth.VERSION != "unknown"
