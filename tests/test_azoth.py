"""Tests for the AZOTH plugin's brain (catalog/azoth): settings, memory, the
gate, the two model wires and the tool loop. No Houdini, no Qt and no
network — the model is a pretend one."""

import json
import sys
import threading

import pytest

from escale.core.plugin_store import repo_catalog

PLUGIN = repo_catalog() / "azoth"
sys.path.insert(0, str(PLUGIN / "houdini" / "python"))

from escale_azoth import agent as agent_mod  # noqa: E402
from escale_azoth import app, docs, providers, tools, web  # noqa: E402
from escale_azoth import settings as settings_mod  # noqa: E402
from escale_azoth.gate import Gate, Proposal  # noqa: E402
from escale_azoth.memory import Memory, MemoryProblem, join_entries, parse_entries  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Every test gets its own settings folder."""
    monkeypatch.setenv(settings_mod.ENV_HOME, str(tmp_path / "azoth_home"))
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "INFOMANIAK_API_KEY",
                 "INFOMANIAK_PRODUCT_ID"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path / "azoth_home"


# -- settings ------------------------------------------------------------------

def test_settings_round_trip_and_owner_only_file(home):
    s = settings_mod.load()
    assert s["provider"] == "claude" and s["mode"] == "ask"
    s["providers"]["claude"]["api_key"] = "sk-test"
    path = settings_mod.save(s)
    assert path == home / "settings.json"
    if sys.platform != "win32":
        assert (path.stat().st_mode & 0o777) == 0o600
    assert settings_mod.load()["providers"]["claude"]["api_key"] == "sk-test"


def test_a_broken_settings_file_gives_the_defaults(home):
    home.mkdir(parents=True)
    (home / "settings.json").write_text("{not json")
    assert settings_mod.load()["provider"] == "claude"


def test_a_new_documentation_site_reaches_a_saved_file_once(home):
    """A saved file replaces the list of sites whole: a site a newer AZOTH
    adds would never arrive. It is added once, and a site the user took out
    does not come back."""
    import json

    assert {"lucascheller.github.io", "tokeru.com"} <= set(settings_mod.DEFAULT_SITES)
    assert settings_mod.load()["web"]["sites"] == settings_mod.DEFAULT_SITES   # no file
    home.mkdir(parents=True)
    old = {"web": {"sites": ["sidefx.com", "rmanwiki.pixar.com"]}}     # a file of AZOTH 0.1
    (home / "settings.json").write_text(json.dumps(old))
    loaded = settings_mod.load()
    assert loaded["web"]["sites"] == ["sidefx.com", "rmanwiki.pixar.com",
                                      "lucascheller.github.io", "tokeru.com"]
    assert "openusd.org" not in loaded["web"]["sites"]         # taken out before: stays out
    loaded["web"]["sites"].remove("tokeru.com")                 # the user takes one out
    # the settings window rebuilds this table whole, without "sites_offered":
    # saving must still remember what was offered (a removed site came back)
    loaded["web"] = {"fetch": True, "sites": loaded["web"]["sites"], "model_search": True}
    settings_mod.save(loaded)
    again = settings_mod.load()["web"]["sites"]
    assert "tokeru.com" not in again and "lucascheller.github.io" in again
    assert web.allowed("lucascheller.github.io", again) and not web.allowed("tokeru.com", again)


def test_resolve_names_what_is_missing():
    s = settings_mod.fresh()
    assert "no API key" in settings_mod.resolve(s, "claude", env={})["problem"]
    got = settings_mod.resolve(s, "claude", env={"ANTHROPIC_API_KEY": "k"})
    assert got["problem"] == "" and got["model"] == "claude-opus-5-5" and not got["local"]
    assert "product id" in settings_mod.resolve(s, "infomaniak", env={})["problem"]
    s["providers"]["infomaniak"].update(product_id="42", api_key="k", model="m")
    got = settings_mod.resolve(s, "infomaniak", env={})
    assert got["base_url"] == "https://api.infomaniak.com/2/ai/42/openai/v1"
    assert "no model" in settings_mod.resolve(s, "local", env={})["problem"]
    s["providers"]["local"]["model"] = "qwen"
    local = settings_mod.resolve(s, "local", env={})
    assert local["problem"] == "" and local["local"] and local["wire"] == "openai"


def test_the_door_token_is_made_once(home):
    s = settings_mod.load()
    token = settings_mod.mcp_token(s)
    assert len(token) > 20 and settings_mod.mcp_token(settings_mod.load()) == token


# -- memory ------------------------------------------------------------------------

def test_memory_is_hermes_format(tmp_path):
    assert parse_entries("one\n§\ntwo lines\nhere\n§\n") == ["one", "two lines\nhere"]
    assert join_entries(["a", "b"]) == "a\n§\nb\n"
    memory = Memory(tmp_path)
    plan = memory.plan("add", "memory", "Wrangles are named after what they do")
    memory.write("memory", plan["entries"])
    assert (tmp_path / "MEMORY.md").read_text() == "Wrangles are named after what they do\n"
    assert memory.plan("add", "memory", "wrangles are  named after what they do")["same"]
    plan = memory.plan("replace", "memory", "Wrangles: verb first", "named after")
    assert plan["preview"].startswith("- Wrangles are named") and plan["entries"] == [
        "Wrangles: verb first"]
    memory.write("memory", plan["entries"])
    assert memory.plan("remove", "memory", old_text="verb first")["entries"] == []
    assert "MEMORY (your own notes) [21/2200" in memory.block()
    assert "USER (who you work with) [0/1375" in memory.block()


def test_the_notebooks_start_with_a_set_given_once(tmp_path):
    """The starting entries shipped with AZOTH are given once: an entry
    that was rewritten or removed does not come back, and one added to the
    starting set later reaches everybody once."""
    from escale_azoth import memory as memory_mod

    start = tmp_path / "start"
    start.mkdir()
    (start / "USER.md").write_text("Ask what they do most.\n§\nAsk their renderer.\n")
    (start / "MEMORY.md").write_text("")
    memory = Memory(tmp_path / "mem")
    assert memory.start(start) == [("user", "Ask what they do most."),
                                   ("user", "Ask their renderer.")]
    assert memory.start(start) == []                               # once
    memory.write("user", ["Lookdev artist, Karma."])              # both rewritten away
    assert memory.start(start) == [] and memory.read("user") == ["Lookdev artist, Karma."]
    (start / "MEMORY.md").write_text("Scale is in metres.\n")     # the set grows later
    assert memory.start(start) == [("memory", "Scale is in metres.")]
    assert memory.read("user") == ["Lookdev artist, Karma."]
    # what does not fit is not forced in, and is not tried again at every start
    small = Memory(tmp_path / "small", {"user": 10})
    assert small.start(start) == [("memory", "Scale is in metres.")]
    assert small.read("user") == [] and small.start(start) == []
    # the set AZOTH really ships: one entry, about meeting the artist
    shipped = Memory(tmp_path / "shipped")
    (added,) = shipped.start()
    assert added[0] == "user" and "I do not know this artist yet" in added[1]
    assert len(added[1]) < 400 and memory_mod.starter_dir().name == "memory"


def test_the_artist_writes_in_the_notebooks(tmp_path):
    from escale_azoth import memory as memory_mod

    memory = Memory(tmp_path / "mem")
    memory.write("user", ["Works in Solaris.", "Two lines\n\nin one note."])
    assert memory.text("user") == "Works in Solaris.\n\nTwo lines\nin one note."
    kept = memory.set_text("user", "Lookdev, Karma.\n\n\nShort answers please.\n\nLookdev, karma.")
    assert kept == ["Lookdev, Karma.", "Short answers please."]     # the same note once
    assert (tmp_path / "mem" / "USER.md").read_text() == \
        "Lookdev, Karma.\n§\nShort answers please.\n"               # Hermes's format on disk
    assert memory.size("a\n\nb") == len("a\n§\nb\n")
    with pytest.raises(MemoryProblem, match="About you: .* the notebook holds 1375"):
        memory.set_text("user", "x" * 1400)
    assert memory.read("user") == kept                              # refused: nothing changed
    assert memory.set_text("memory", "  ") == [] and memory.read("memory") == []
    # the template: said to the model, and shown as hints where the artist writes
    assert "USER is for: the department" in memory_mod.guide()
    assert "MEMORY is for: a convention of the team" in memory_mod.guide()
    assert "- the softwares and the renderer in use" in memory_mod.hint("user")
    assert "- a trap of a tool" in memory_mod.hint("memory")


def test_memory_refuses_what_it_cannot_do(tmp_path):
    memory = Memory(tmp_path, {"memory_limit": 30})
    memory.write("memory", ["first entry", "second entry"])
    with pytest.raises(MemoryProblem, match="several"):
        memory.plan("remove", "memory", old_text="entry")
    with pytest.raises(MemoryProblem, match="No entry"):
        memory.plan("replace", "memory", "x", "nothing like it")
    with pytest.raises(MemoryProblem, match="Memory full"):
        memory.plan("add", "memory", "a third entry that does not fit")
    with pytest.raises(MemoryProblem, match="action must be"):
        memory.plan("delete", "memory", "x")


# -- the gate ------------------------------------------------------------------------

def test_gate_act_lets_scene_changes_through_but_still_asks_for_memory():
    gate = Gate(mode=lambda: "act")
    assert gate.request(Proposal("Set 1 parameter")) == (True, "")
    approved, reason = gate.request(Proposal("note", kind="memory"))
    assert not approved and "Nobody can approve" in reason     # no panel is open


def test_gate_ask_waits_for_apply_or_skip():
    gate = Gate(mode=lambda: "ask")
    shown = []
    gate.present = shown.append
    answers = []
    worker = threading.Thread(target=lambda: answers.append(gate.request(Proposal("Change A"))))
    worker.start()
    for _ in range(200):
        if shown:
            break
        threading.Event().wait(0.01)
    assert shown and shown[0].title == "Change A" and gate.waiting()
    assert gate.resolve(shown[0].id, True)
    worker.join(2)
    assert answers == [(True, "")]
    worker = threading.Thread(target=lambda: answers.append(gate.request(Proposal("Change B"))))
    worker.start()
    for _ in range(200):
        if len(shown) == 2:
            break
        threading.Event().wait(0.01)
    gate.resolve(shown[1].id, False)
    worker.join(2)
    assert answers[1] == (False, "The user skipped this change.")
    assert not gate.resolve(999, True) and gate.waiting() == []


# -- the wires -----------------------------------------------------------------------

class Net:
    """A pretend network: answers queued in advance, requests kept."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.sent = []

    def __call__(self, method, url, headers, body, timeout):
        self.sent.append({"method": method, "url": url, "headers": headers,
                          "body": json.loads(json.dumps(body)) if body is not None else None})
        status, data = self.answers.pop(0)
        return status, data, {}


SPECS = [{"name": "houdini_node_info", "description": "Read a node",
          "schema": {"type": "object", "properties": {"path": {"type": "string"}},
                     "required": ["path"]}}]
CLAUDE = {"id": "claude", "label": "Claude", "wire": "anthropic", "problem": "",
          "base_url": "https://api.anthropic.com", "model": "claude-opus-5-5",
          "api_key": "sk-secret", "local": False}
LOCAL = {"id": "local", "label": "Local", "wire": "openai", "problem": "",
         "base_url": "http://localhost:11434/v1", "model": "qwen", "api_key": "",
         "local": True}


def test_claude_wire_request_and_tool_round_trip():
    net = Net(
        (200, {"stop_reason": "tool_use", "content": [
            {"type": "thinking", "thinking": "", "signature": "sig"},
            {"type": "text", "text": "Let me read it."},
            {"type": "tool_use", "id": "toolu_1", "name": "houdini_node_info",
             "input": {"path": "/obj/geo1"}}]}),
        (200, {"stop_reason": "end_turn", "content": [{"type": "text", "text": "A geo."}]}))
    conv = providers.conversation(CLAUDE, SPECS, {"model_search": True, "effort": "high"}, net)
    conv.sleep = lambda s: None
    conv.user("What is this?")
    reply = conv.send("SYSTEM")
    first = net.sent[0]
    assert first["url"] == "https://api.anthropic.com/v1/messages"
    assert first["headers"]["x-api-key"] == "sk-secret"
    assert first["headers"]["anthropic-version"] == "2026-10-21"
    assert first["headers"]["anthropic-beta"] == "server-side-fallback-2026-07-01"
    body = first["body"]
    assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default"
    assert body["system"] == "SYSTEM" and body["output_config"] == {"effort": "high"}
    assert body["cache_control"] == {"type": "ephemeral"}
    assert "temperature" not in body and "thinking" not in body
    assert body["tools"][0] == {"name": "houdini_node_info", "description": "Read a node",
                                "input_schema": SPECS[0]["schema"]}
    assert body["tools"][1] == {"type": "web_search_20260318", "name": "web_search",
                                "max_uses": 5}
    assert reply.stop == "tools" and reply.text == "Let me read it."
    assert reply.calls[0].name == "houdini_node_info" and reply.calls[0].args == {
        "path": "/obj/geo1"}
    conv.results([(reply.calls[0], '{"type": "geo"}', False)])
    assert conv.send("SYSTEM").text == "A geo."
    sent = net.sent[1]["body"]["messages"]
    assert sent[1]["content"][0]["type"] == "thinking"       # handed back untouched
    assert sent[2] == {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "toolu_1", "content": '{"type": "geo"}'}]}
    assert conv.plain() == [("user", "What is this?"), ("assistant", "Let me read it."),
                            ("assistant", "A geo.")]


def test_claude_wire_pause_refusal_and_dropped_extras():
    net = Net(
        (400, {"error": {"message": "fallbacks: unknown field"}}),
        (400, {"error": {"message": "web_search is not enabled for this organization"}}),
        (200, {"stop_reason": "pause_turn", "content": [
            {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {}}]}),
        (200, {"stop_reason": "refusal", "content": [],
               "stop_details": {"type": "refusal", "category": "cyber",
                                "explanation": "not allowed"}}))
    conv = providers.conversation(CLAUDE, SPECS, {"model_search": True}, net)
    conv.user("hello")
    reply = conv.send("S")
    assert reply.stop == "refusal" and "declined" in reply.note and "web search is not" \
        in reply.note
    assert "fallbacks" not in net.sent[1]["body"]
    assert len(net.sent[2]["body"]["tools"]) == 1                 # the search tool is gone
    assert net.sent[3]["body"]["messages"][-1]["role"] == "assistant"   # the paused turn
    assert conv.messages[-1]["role"] == "assistant" and len(conv.messages) == 2


def test_claude_wire_errors_are_said_in_words_and_never_show_the_key():
    net = Net((401, {"error": {"type": "authentication_error", "message": "invalid x-api-key"}}))
    conv = providers.conversation(CLAUDE, SPECS, {}, net)
    conv.user("hi")
    with pytest.raises(providers.ProviderError) as exc:
        conv.send("S")
    assert "refused the API key" in str(exc.value) and "sk-secret" not in str(exc.value)
    busy = Net((529, {}), (529, {}), (529, {"error": {"message": "overloaded"}}))
    conv = providers.conversation(CLAUDE, SPECS, {}, busy)
    conv.sleep = lambda s: None
    conv.user("hi")
    with pytest.raises(providers.ProviderError, match="having trouble"):
        conv.send("S")
    assert len(busy.sent) == 3                                  # tried three times


def test_openai_wire_tools_and_a_model_without_tools():
    net = Net(
        (200, {"choices": [{"finish_reason": "tool_calls", "message": {
            "role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function", "function": {
                    "name": "houdini_node_info", "arguments": '{"path": "/obj"}'}},
                {"type": "function", "function": {"name": "houdini_node_info",
                                                  "arguments": "{broken"}}]}}]}),
        (200, {"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": "<think>hm</think>Done."}}]}))
    conv = providers.conversation(LOCAL, SPECS, {}, net)
    conv.user("look")
    reply = conv.send("SYS")
    body = net.sent[0]["body"]
    assert net.sent[0]["url"] == "http://localhost:11434/v1/chat/completions"
    assert "authorization" not in net.sent[0]["headers"]
    assert body["messages"][0] == {"role": "system", "content": "SYS"}
    assert body["tools"][0]["function"]["parameters"] == SPECS[0]["schema"]
    assert [c.args for c in reply.calls] == [{"path": "/obj"}, {}]
    assert reply.calls[1].bad and reply.calls[1].id == "call_2"
    conv.results([(reply.calls[0], "ok", False), (reply.calls[1], "bad", True)])
    assert conv.send("SYS").text == "Done."
    tail = net.sent[1]["body"]["messages"][-2:]
    assert tail == [{"role": "tool", "tool_call_id": "c1", "content": "ok"},
                    {"role": "tool", "tool_call_id": "call_2", "content": "ERROR: bad"}]

    net = Net((400, {"error": {"message": "qwen does not support tools"}}),
              (200, {"choices": [{"message": {"content": "plain answer"}}]}))
    conv = providers.conversation(LOCAL, SPECS, {}, net)
    conv.user("hi")
    reply = conv.send("SYS")
    assert reply.text == "plain answer" and "cannot use tools" in reply.note
    assert "tools" not in net.sent[1]["body"]


def test_a_provider_with_something_missing_says_so():
    with pytest.raises(providers.ProviderError, match="no API key"):
        providers.conversation({"problem": "Claude: no API key", "wire": "anthropic"})


def test_list_models():
    net = Net((200, {"data": [{"id": "b"}, {"id": "a"}]}))
    assert providers.list_models(LOCAL, net) == ["a", "b"]
    assert net.sent[0]["url"] == "http://localhost:11434/v1/models"


# -- the loop ------------------------------------------------------------------------

class Pretend:
    """A conversation whose replies are written in advance."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.said, self.handed, self.systems = [], [], []

    def user(self, text):
        self.said.append(text)

    def send(self, system):
        self.systems.append(system)
        return self.replies.pop(0)

    def results(self, results):
        self.handed.append([(c.name, text, failed) for c, text, failed in results])

    def plain(self):
        return [("user", t) for t in self.said]

    def load_plain(self, said):
        self.said = [t for _, t in said]


def _registry():
    return agent_mod.Registry([
        agent_mod.Tool("echo", "says it back", lambda a, c: {"said": a["text"]},
                       {"text": {"type": "string"}}, required=("text",)),
        agent_mod.Tool("boom", "fails", lambda a, c: 1 / 0)])


def test_the_loop_runs_tools_until_the_model_answers():
    call = providers.ToolCall
    pretend = Pretend([
        providers.Reply("Looking.", [call("1", "echo", {"text": "hi"}), call("2", "boom", {}),
                                     call("3", "nope", {}), call("4", "echo", {})], "tools"),
        providers.Reply("All read.")])
    events = []
    a = agent_mod.Agent(_registry(), lambda: pretend, lambda: "SYSTEM", agent_mod.Context(),
                        context=lambda: "[scene] file: x.hip",
                        on_event=lambda kind, **d: events.append((kind, d.get("name"))))
    assert a.ask("What is selected?") == "Looking.\n\nAll read."
    assert pretend.said == ["[scene] file: x.hip\n\nWhat is selected?"]
    assert pretend.systems == ["SYSTEM", "SYSTEM"]
    handed = pretend.handed[0]
    assert handed[0] == ("echo", '{"said": "hi"}', False)
    assert handed[1][2] and "ZeroDivisionError" in handed[1][1]
    assert handed[2][2] and "Unknown tool nope" in handed[2][1]
    assert handed[3][2] and "missing argument(s): text" in handed[3][1]
    assert ("tool_start", "echo") in events and ("text", None) in events


def test_the_loop_stops_at_its_limit_and_on_stop():
    call = providers.ToolCall
    forever = Pretend([providers.Reply("", [call(str(i), "echo", {"text": "x"})], "tools")
                       for i in range(10)])
    notes = []
    a = agent_mod.Agent(_registry(), lambda: forever, "S", agent_mod.Context(), max_rounds=3,
                        on_event=lambda kind, **d: notes.append(d.get("text"))
                        if kind == "note" else None)
    a.ask("go")
    assert len(forever.handed) == 3 and "Stopped after 3 rounds" in notes[-1]

    stopping = Pretend([providers.Reply("", [call("1", "echo", {"text": "x"}),
                                             call("2", "echo", {"text": "y"})], "tools")])
    a = agent_mod.Agent(_registry(), lambda: stopping, "S", agent_mod.Context())
    a.on_event = lambda kind, **d: a.stop() if kind == "tool_end" else None
    a.ask("go")
    # every call got an answer, so the conversation is still one the model accepts
    assert [r[1] for r in stopping.handed[0]] == ['{"said": "x"}', agent_mod.STOPPED]


def test_a_cut_reply_does_not_run_half_a_call():
    cut = Pretend([providers.Reply("", [providers.ToolCall("1", "echo", {"text": "x"})],
                                   "length"), providers.Reply("ok")])
    a = agent_mod.Agent(_registry(), lambda: cut, "S", agent_mod.Context())
    a.ask("go")
    assert cut.handed[0][0][2] and "cut short" in cut.handed[0][0][1]


def test_long_answers_are_cut_with_a_way_out():
    text = agent_mod.as_text("x" * (agent_mod.RESULT_MAX + 50))
    assert len(text) < agent_mod.RESULT_MAX + 200 and "ask for less" in text


def test_switching_model_keeps_the_words():
    first = Pretend([providers.Reply("Hello.")])
    a = agent_mod.Agent(_registry(), lambda: first, "S", agent_mod.Context())
    a.ask("hi")
    second = Pretend([])
    a.switch(lambda: second)
    assert a.conversation is second and second.said == ["hi"]


# -- memory tool, documents, web ---------------------------------------------------

def test_memory_tool_goes_through_the_gate(tmp_path):
    memory = Memory(tmp_path)
    gate = Gate(approve_memory=lambda: False)             # the user turned asking off
    ctx = agent_mod.Context({}, memory, gate)
    registry = tools.build_registry()
    text, failed = registry.run("memory", {"action": "add", "target": "user",
                                           "content": "Prefers VEX over VOPs"}, ctx)
    assert not failed and text.startswith("Saved (") and memory.read("user") == [
        "Prefers VEX over VOPs"]
    asking = agent_mod.Context({}, memory, Gate())        # asked, and nobody is there
    text, failed = registry.run("memory", {"action": "add", "target": "memory",
                                           "content": "x"}, asking)
    assert text.startswith("NOT SAVED.") and memory.read("memory") == []
    text, failed = registry.run("memory", {"action": "remove", "target": "user",
                                           "old_text": "nothing"}, ctx)
    assert failed and "No entry contains" in text


def test_every_tool_has_a_description_and_a_schema():
    registry = tools.build_registry()
    names = [t.name for t in registry.tools()]
    assert len(names) == len(set(names)) == 20
    for tool in registry.tools():
        assert len(tool.description) > 40 and tool.schema["type"] == "object"
        assert set(tool.schema["required"]) <= set(tool.schema["properties"])
    outside = {t.name for t in registry.tools(mcp_only=True)}
    assert "memory" not in outside and "web_fetch" not in outside
    assert "houdini_set_parms" in outside
    changing = {t.name for t in registry.tools() if t.changes}
    assert changing == {"memory", "houdini_set_parms", "houdini_create_node",
                        "houdini_connect", "houdini_set_flags", "houdini_run_python"}


def test_knowledge_search_and_read(tmp_path):
    notes = tmp_path / "notes"
    (notes / "usd").mkdir(parents=True)
    (notes / "usd" / "layers.md").write_text("# USD layers\n\nSublayers are ordered strongest "
                                             "first.\n")
    (notes / "naming.txt").write_text("Nodes are named in camelCase.\n")
    (notes / ".hidden.md").write_text("# secret layers\n")
    ctx = agent_mod.Context({"docs_dirs": [str(notes)]})
    found = docs.docs_search({"query": "sublayers order"}, ctx)
    assert "docs1:usd/layers.md - USD layers" in found and "hidden" not in found
    assert "strongest first" in docs.docs_read({"doc": "docs1:usd/layers.md"}, ctx)
    with pytest.raises(ValueError, match="No document"):
        docs.docs_read({"doc": "docs1:../../etc/passwd"}, ctx)
    assert "Nothing in the documents" in docs.docs_search({"query": "xylophone"}, ctx)
    assert "docs1:naming.txt - naming" in docs.knowledge_list({"docs_dirs": [str(notes)]})


def test_houdini_help_reads_the_manual_on_disk(tmp_path):
    import zipfile

    root = tmp_path / "help"
    root.mkdir()
    with zipfile.ZipFile(root / "nodes.zip", "w") as z:
        z.writestr("sop/scatter.txt",
                   "= Scatter =\n#icon: SOP/scatter\n\"\"\"Scatters points.\"\"\"\n")
        z.writestr("lop/scatter.txt", "= Scatter LOP =\n")
        z.writestr("sop/labs--edge_color-2.0.txt", "= Labs Edge Color =\n")
    with zipfile.ZipFile(root / "vex.zip", "w") as z:
        z.writestr("functions/noise.txt", "= noise =\nThere is noise.\n" + "x" * 13000)
    (root / "hom" / "hou").mkdir(parents=True)
    (root / "hom" / "hou" / "Node.txt").write_text("= hou.Node =\n")
    index = docs.help_index(root)
    assert {"nodes/sop/scatter", "vex/functions/noise", "hom/hou/node"} <= set(index)
    got = docs.houdini_help({"topic": "scatter", "context": "Sop", "_root": root})
    assert got.startswith("# nodes/sop/scatter") and "Scatters points" in got \
        and "#icon" not in got
    assert "Labs Edge Color" in docs.houdini_help(
        {"topic": "labs::edge_color::2.0", "context": "Sop", "_root": root})
    assert "hou.Node" in docs.houdini_help({"topic": "hou.Node.createNode", "_root": root})
    page = docs.houdini_help({"topic": "noise", "_root": root})
    assert "ask again with offset=12000" in page
    assert docs.houdini_help({"topic": "noise", "offset": 12000, "_root": root}).count("x") > 900
    several = docs.houdini_help({"topic": "scatter", "_root": root})
    assert "Several pages match" in several and "nodes/lop/scatter" in several
    with pytest.raises(ValueError, match="No help page"):
        docs.houdini_help({"topic": "zzz", "_root": root})


def test_web_reads_only_allowed_https_sites():
    sites = ["sidefx.com", "https://openusd.org/"]
    assert web.allowed("www.sidefx.com", sites) and web.allowed("openusd.org", sites)
    assert not web.allowed("evilsidefx.com", sites) and not web.allowed("sidefx.com.evil.io", sites)
    with pytest.raises(web.WebProblem, match="Only https"):
        web.check("http://www.sidefx.com/docs", sites)
    with pytest.raises(web.WebProblem, match="not one of the documentation sites"):
        web.check("https://example.com/", sites)
    with pytest.raises(web.WebProblem, match="Only https"):
        web.check("file:///etc/passwd", sites)

    html = ("<html><head><title>Scatter</title><style>p{}</style></head><body>"
            "<nav>menu</nav><h1>Scatter</h1><p>Scatters   points.</p>"
            "<ul><li>one</li><li>two</li></ul><pre>int a = 1;\n  a++;</pre>"
            "<script>alert(1)</script></body></html>").encode()
    asked = []

    def download(url, allowed_sites):
        asked.append(url)
        return "text/html; charset=utf-8", html, url

    ctx = agent_mod.Context({"web": {"fetch": True, "sites": sites}})
    text = web.web_fetch({"url": "https://www.sidefx.com/docs/houdini/nodes/sop/scatter.html",
                          "_download": download}, ctx)
    assert text.startswith("# Scatter\n(https://www.sidefx.com/docs")
    assert "Scatters points." in text and "- one" in text and "  a++;" in text
    assert "menu" not in text and "alert" not in text and "p{}" not in text

    def redirected(url, allowed_sites):
        return "text/html", b"<p>x</p>", "https://tracker.example.com/landing"

    with pytest.raises(web.WebProblem, match="not one of"):
        web.fetch("https://www.sidefx.com/x", sites, download=redirected)
    off = agent_mod.Context({"web": {"fetch": False, "sites": sites}})
    with pytest.raises(web.WebProblem, match="switched off"):
        web.web_fetch({"url": "https://www.sidefx.com/"}, off)


def test_the_maps_lead_to_the_page_of_a_source(home):
    """The three sources are not copied: a map says which page treats a
    subject, and the page is read on the web from an allowed site."""
    ctx = agent_mod.Context(settings_mod.load())
    found = docs.docs_search({"query": "quaternion orient"}, ctx)
    assert found.startswith("azoth:sources/joy-of-vex.md") and "JoyOfVex17.html" in found
    found = docs.docs_search({"query": "composition arcs"}, ctx)
    assert found.startswith("azoth:sources/usd-survival-guide.md")
    assert "pages/core/composition/arcs.html" in found
    found = docs.docs_search({"query": "selected nodes"}, ctx)
    assert "azoth:sources/tokeru-houdini-python.md" in found.splitlines()[0]
    page = docs.docs_read({"doc": "azoth:sources/joy-of-vex.md"}, ctx)
    assert page.count("https://tokeru.com/cgwiki/JoyOfVex") == 21     # the front page + 20
    # every address of a map is on a site AZOTH may read, over https
    import re

    sites = settings_mod.DEFAULT_SITES
    for ident, path in docs.knowledge_files(settings_mod.load()):
        if not ident.startswith("azoth:sources/"):
            continue
        addresses = re.findall(r"https?://[^\s)]+", path.read_text(encoding="utf-8"))
        assert len(addresses) >= 20, ident
        for address in addresses:
            assert web.check(address.rstrip(".,"), sites)


# -- the session -------------------------------------------------------------------

def test_the_starting_instructions_hold_soul_rules_and_memory(home):
    session = app.Session()
    # a new artist: the notebook starts with the entry about meeting them
    assert "I do not know this artist yet" in session.system_prompt()
    session.memory.write("user", ["Works in Solaris most days"])
    prompt = session.system_prompt()
    assert "I do not know this artist yet" not in prompt
    assert "I do not know this artist yet" not in app.Session().system_prompt()   # not back
    assert "USER is for: the department" in prompt and "## How you stand" in prompt
    for words in ("say so once, with the reason", "Propose without being asked",
                  "Direct is not\n  certain", "Disagreeing is not acting",
                  "The artist can write in them too"):
        assert words in prompt, words
    assert prompt.startswith("# AZOTH") and "# How you work in Houdini" in prompt
    assert "NOT APPLIED" in prompt and "Works in Solaris most days" in prompt
    # the studio's own character: where the work happens first, VEX or Python,
    # what to trust for what, and never an invented name
    for words in ("the assistant of ESCALE", "## Before you answer", "## VEX or Python",
                  "never assume `@P` exists in a LOP wrangle", "propose to make it an HDA",
                  "SideFX's documentation is the authority", "Never invent a VEX function"):
        assert words in prompt, words
    assert "Prism" not in prompt
    # what ESCALE is, in the rules the code owns
    for words in ("## ESCALE", "ESC_import", "ESC_write", "Save As in ESCALE",
                  "ESCALE_ENTITY_PATH", "the project's naming convention"):
        assert words in prompt, words
    # the documents it ships with are listed: the three maps and what ESCALE is
    for title in ("azoth:sources/usd-survival-guide.md - VFX USD Survival Guide",
                  "azoth:sources/joy-of-vex.md - Joy of VEX",
                  "azoth:sources/tokeru-houdini-python.md - Tokeru Houdini Python",
                  "azoth:escale/what-escale-is.md - What ESCALE is"):
        assert title in prompt, title
    assert len(prompt) < 14000                       # sent with every chat: kept short
    assert "USER (who you work with)" in prompt
    session.set_mode("act")
    assert settings_mod.load()["mode"] == "act" and session.gate.mode == "act"


def test_a_whole_exchange_through_the_session(home):
    net = Net(
        (200, {"stop_reason": "tool_use", "content": [
            {"type": "tool_use", "id": "t1", "name": "docs_search",
             "input": {"query": "naming"}}]}),
        (200, {"stop_reason": "end_turn", "content": [{"type": "text", "text": "No notes."}]}))
    session = app.Session(transport=net)
    session.settings["providers"]["claude"]["api_key"] = "k"
    session.agent.context = None                        # no Houdini in this test
    assert session.agent.ask("Do we have naming notes?") == "No notes."
    result = net.sent[1]["body"]["messages"][-1]["content"][0]
    # the documents it ships with are searched (the note on ESCALE speaks of naming)
    assert result["type"] == "tool_result" and "azoth:escale/what-escale-is.md" in \
        result["content"]
    names = [t["name"] for t in net.sent[0]["body"]["tools"]]
    assert "houdini_upstream" in names and names[-1] == "web_search"
