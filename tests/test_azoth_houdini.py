"""Tests for what AZOTH reads and changes in Houdini (catalog/azoth:
``scene.py``, ``actions.py``) and for its MCP door — with a stand-in ``hou``
written here: a few nodes, their wires and parameters, an undo list. It
only catches our own mistakes; the real Houdini is checked by hand."""

import json
import sys
import threading
import types
import urllib.error
import urllib.request

import pytest

from escale.core.plugin_store import repo_catalog

PLUGIN = repo_catalog() / "azoth"
sys.path.insert(0, str(PLUGIN / "houdini" / "python"))

from escale_azoth import agent as agent_mod  # noqa: E402
from escale_azoth import mcp_door, scene, tools  # noqa: E402
from escale_azoth.gate import Gate  # noqa: E402


# -- a stand-in Houdini ------------------------------------------------------------

class _Named:
    def __init__(self, name):
        self._name = name

    def name(self):
        return self._name


class _Template:
    def __init__(self, kind, label):
        self._kind, self._label = kind, label

    def type(self):
        return _Named(self._kind)

    def label(self):
        return self._label


class Parm:
    def __init__(self, node, name, value, default, kind):
        self.node, self._name, self.value, self.default = node, name, value, default
        self.kind, self.expr = kind, None

    def name(self):
        return self._name

    def eval(self):
        return self.value

    def set(self, value):
        self.value = value

    def expression(self):
        if self.expr is None:
            raise RuntimeError("no expression")
        return self.expr

    def setExpression(self, text, language=None):          # noqa: N802
        self.expr = text

    def parmTemplate(self):                                # noqa: N802
        return _Template(self.kind, self._name.title())


class ParmTuple(list):
    def __init__(self, name, parms, kind, label):
        super().__init__(parms)
        self._name, self.kind, self.label = name, kind, label

    def name(self):
        return self._name

    def isAtDefault(self):                                 # noqa: N802
        return all(p.value == p.default and p.expr is None for p in self)

    def parmTemplate(self):                                # noqa: N802
        return _Template(self.kind, self.label)

    def eval(self):
        return tuple(p.value for p in self)

    def set(self, values):
        for parm, value in zip(self, values):
            parm.value = value


class NodeType:
    def __init__(self, name, category, label="", hidden=False):
        self._name, self._category, self._label, self._hidden = name, category, label, hidden

    def name(self):
        return self._name

    def category(self):
        return self._category

    def description(self):
        return self._label or self._name.title()

    def definition(self):
        return None

    def hidden(self):
        return self._hidden

    def deprecated(self):
        return False


class Category:
    def __init__(self, name, types):
        self._name = name
        self._types = {t: NodeType(t, self, label) for t, label in types.items()}

    def name(self):
        return self._name

    def nodeTypes(self):                                   # noqa: N802
        return self._types


class Wire:
    def __init__(self, index, source):
        self.index, self.source = index, source

    def inputIndex(self):                                  # noqa: N802
        return self.index

    def inputNode(self):                                   # noqa: N802
        return self.source

    def outputIndex(self):                                 # noqa: N802
        return 0


class Node:
    def __init__(self, hou, parent, name, kind, child_category=None):
        self.hou, self.parent, self._name, self._type = hou, parent, name, kind
        self.child_category = child_category
        self.kids, self.ins, self.tuples = [], [], []
        self._errors, self._warnings, self._comment = (), (), ""
        self.display = self.render = self.bypassed = False
        if parent is not None:
            parent.kids.append(self)

    def add_parm(self, name, value, default=None, kind="Float", size=1):
        default = value if default is None else default
        if size == 1:
            parms = [Parm(self, name, value, default, kind)]
        else:
            parms = [Parm(self, name + axis, value[i], default[i], kind)
                     for i, axis in enumerate("xyz"[:size])]
        self.tuples.append(ParmTuple(name, parms, kind, name.title()))
        return self

    def path(self):
        return "/" if self.parent is None else self.parent.path().rstrip("/") + "/" + self._name

    def name(self):
        return self._name

    def type(self):
        return self._type

    def children(self):
        return tuple(self.kids)

    def allSubChildren(self):                              # noqa: N802
        out = []
        for kid in self.kids:
            out.append(kid)
            out += kid.allSubChildren()
        return out

    def childTypeCategory(self):                           # noqa: N802
        return self.child_category

    def inputs(self):
        return tuple(self.ins)

    def inputConnections(self):                            # noqa: N802
        return [Wire(i, s) for i, s in enumerate(self.ins) if s is not None]

    def inputLabels(self):                                 # noqa: N802
        return ("Geometry to Process", "Second Input")

    def outputs(self):
        return tuple(n for n in self.parent.kids if self in n.ins) if self.parent else ()

    def setInput(self, index, source, output=0):           # noqa: N802
        while len(self.ins) <= index:
            self.ins.append(None)
        self.ins[index] = source

    def parmTuples(self):                                  # noqa: N802
        return list(self.tuples)

    def parms(self):
        return [p for group in self.tuples for p in group]

    def parm(self, name):
        return next((p for p in self.parms() if p.name() == name), None)

    def parmTuple(self, name):                             # noqa: N802
        return next((g for g in self.tuples if g.name() == name), None)

    def errors(self):
        return self._errors

    def warnings(self):
        return self._warnings

    def comment(self):
        return self._comment

    def setComment(self, text):                            # noqa: N802
        self._comment = text

    def isDisplayFlagSet(self):                            # noqa: N802
        return self.display

    def isRenderFlagSet(self):                             # noqa: N802
        return self.render

    def isBypassed(self):                                  # noqa: N802
        return self.bypassed

    def setDisplayFlag(self, on):                          # noqa: N802
        self.display = on

    def setRenderFlag(self, on):                           # noqa: N802
        self.render = on

    def bypass(self, on):
        self.bypassed = on

    def createNode(self, kind, node_name=None):            # noqa: N802
        count = sum(1 for k in self.kids if k.type().name() == kind) + 1
        node = Node(self.hou, self, node_name or f"{kind}{count}",
                    self.child_category.nodeTypes()[kind])
        node.add_parm("npts", 1000, kind="Int").add_parm("seed", 1.0)
        return node

    def stickyNotes(self):                                 # noqa: N802
        return ()

    def networkBoxes(self):                                # noqa: N802
        return ()


class _Undos:
    def __init__(self):
        self.done = []
        self.undone = []

    def performUndo(self):                                 # noqa: N802
        self.undone.append(self.done.pop())

    def group(self, label):
        undos = self

        class _Group:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                undos.done.append(label)
                return False

        return _Group()


def make_hou():
    hou = types.ModuleType("hou")
    sop = Category("Sop", {"box": "Box", "scatter": "Scatter", "attribwrangle":
                           "Attribute Wrangle", "copytopoints": "Copy to Points"})
    obj = Category("Object", {"geo": "Geometry"})
    manager = Category("Manager", {"root": "Root", "obj": "Objects"})
    root = Node(hou, None, "", manager.nodeTypes()["root"], manager)
    objects = Node(hou, root, "obj", manager.nodeTypes()["obj"], obj)
    geo = Node(hou, objects, "geo1", obj.nodeTypes()["geo"], sop)
    box = Node(hou, geo, "box1", sop.nodeTypes()["box"])
    box.add_parm("size", [2.0, 1.0, 1.0], [1.0, 1.0, 1.0], size=3).add_parm("scale", 1.0)
    scatter = Node(hou, geo, "scatter1", sop.nodeTypes()["scatter"])
    scatter.add_parm("npts", 5000, 1000, kind="Int").add_parm("seed", 1.0)
    scatter.ins = [box]
    wrangle = Node(hou, geo, "wrangle1", sop.nodeTypes()["attribwrangle"])
    wrangle.add_parm("snippet", "@Cd = rand(@ptnum);\n" + "// pad\n" * 80, "", kind="String")
    wrangle.add_parm("class", 2, 2, kind="Menu")
    wrangle.ins = [scatter]
    wrangle._errors = ("Syntax error, unexpected end of file",)
    wrangle.display = True
    scatter.parm("seed").expr = "$F"
    hou.root = root
    hou.selected = [wrangle]
    hou.undos = _Undos()

    def node(path):
        here = root
        for part in [p for p in str(path).split("/") if p]:
            here = next((k for k in here.kids if k.name() == part), None)
            if here is None:
                return None
        return here

    hou.node = node
    hou.selectedNodes = lambda: tuple(hou.selected)
    hou.isUIAvailable = lambda: False
    hou.hipFile = types.SimpleNamespace(path=lambda: "/proj/shots/sq010/fx_v01.001.hip",
                                        hasUnsavedChanges=lambda: True)
    hou.applicationVersionString = lambda: "21.0.792"
    hou.licenseCategory = lambda: _Named("Commercial")
    hou.fps = lambda: 24.0
    hou.frame = lambda: 12.0
    hou.playbar = types.SimpleNamespace(frameRange=lambda: (1001.0, 1100.0))
    env = {"ESCALE_ENTITY": "sq010_sh020", "ESCALE_DEPARTMENT": "fx", "ESCALE_TASK": "dust"}
    hou.getenv = lambda name, default=None: env.get(name, default)
    hou.nodeTypeCategories = lambda: {"Sop": sop, "Object": obj}
    hou.exprLanguage = types.SimpleNamespace(Python="python", Hscript="hscript")
    hou.nodeFlag = types.SimpleNamespace(DisplayComment="displaycomment")
    return hou


@pytest.fixture
def hou(monkeypatch):
    fake = make_hou()
    monkeypatch.setitem(sys.modules, "hou", fake)
    return fake


def ctx_for(mode="act"):
    return agent_mod.Context({}, None, Gate(mode=lambda: mode))


def run(name, args, ctx=None):
    text, failed = tools.build_registry().run(name, args, ctx or ctx_for())
    return (text if failed else json.loads(text) if text[:1] in "{[" else text), failed


# -- reading ---------------------------------------------------------------------------

def test_scene_info_and_selection(hou):
    info, failed = run("houdini_scene_info", {})
    assert not failed and info["file"].endswith("fx_v01.001.hip") and info["unsaved_changes"]
    assert info["escale"] == {"entity": "sq010_sh020", "department": "fx", "task": "dust"}
    chosen, _ = run("houdini_selection", {})
    assert chosen["selected"][0]["path"] == "/obj/geo1/wrangle1"
    assert chosen["selected"][0]["errors"] == ["Syntax error, unexpected end of file"]


def test_network_lists_nodes_and_wires(hou):
    net, failed = run("houdini_network", {"path": "/obj/geo1"})
    assert not failed and net["context"] == "Sop"
    rows = {row["name"]: row for row in net["nodes"]}
    assert list(rows) == ["box1", "scatter1", "wrangle1"]
    assert rows["scatter1"]["inputs"] == [{"in": 0, "from": "box1"}]
    assert rows["wrangle1"]["flags"] == ["display"] and "inputs" not in rows["box1"]
    top, _ = run("houdini_network", {"path": "/obj", "depth": 2})
    assert [k["name"] for k in top["nodes"][0]["children"]] == ["box1", "scatter1", "wrangle1"]
    flat, _ = run("houdini_network", {"path": "/obj"})
    assert flat["nodes"][0]["children_count"] == 3


def test_node_info_lists_only_what_was_changed(hou):
    info, _ = run("houdini_node_info", {"path": "/obj/geo1/scatter1"})
    assert info["type"] == "scatter" and info["context"] == "Sop"
    assert info["type_label"] == "Scatter"
    parms = {row["name"]: row for row in info["parms"]}
    assert parms["npts"]["value"] == 5000
    assert parms["seed"]["expression"] == {"seed": "$F"}       # default value, but driven
    assert info["inputs"] == [{"in": 0, "from": "/obj/geo1/box1",
                               "label": "Geometry to Process"}]
    assert info["outputs"] == ["/obj/geo1/wrangle1"]
    box, _ = run("houdini_node_info", {"path": "/obj/geo1/box1"})
    assert box["parms"] == [{"name": "size", "value": [2.0, 1.0, 1.0]}]   # scale is default
    everything, _ = run("houdini_node_info", {"path": "/obj/geo1/box1", "all_parms": True})
    assert [row["name"] for row in everything["parms"]] == ["size", "scale"]
    code, _ = run("houdini_node_info", {"path": "/obj/geo1/wrangle1"})
    snippet = code["parms"][0]["value"]
    assert snippet.startswith("@Cd = rand(@ptnum);") and len(snippet) > 500   # code is kept
    text, failed = run("houdini_node_info", {"path": "/obj/nope"})
    assert failed and "No node at '/obj/nope'" in text


def test_upstream_walks_what_is_above(hou):
    up, _ = run("houdini_upstream", {"path": "/obj/geo1/wrangle1"})
    assert [(row["path"].rsplit("/", 1)[1], row["depth"]) for row in up["chain"]] == [
        ("wrangle1", 0), ("scatter1", 1), ("box1", 2)]
    assert up["chain"][1]["parms"]["npts"] == 5000
    assert up["chain"][1]["parms"]["seed"] == {"value": 1.0, "expression": {"seed": "$F"}}
    assert up["chain"][2]["parms"] == {"size": [2.0, 1.0, 1.0]}
    near, _ = run("houdini_upstream", {"path": "/obj/geo1/wrangle1", "depth": 1})
    assert len(near["chain"]) == 2 and near["chain"][1]["more_above"]


def test_cook_errors_and_node_types(hou):
    bad, _ = run("houdini_cook_errors", {})
    assert [row["path"] for row in bad["nodes"]] == ["/obj/geo1/wrangle1"]
    listed, _ = run("houdini_node_types", {})
    assert listed["contexts"] == ["Object", "Sop"]
    found, _ = run("houdini_node_types", {"context": "sop", "search": "copy points"})
    assert found["types"] == [{"name": "copytopoints", "label": "Copy to Points"}]
    text, failed = run("houdini_node_types", {"context": "Xop"})
    assert failed and "No context named" in text


def test_the_lines_sent_in_front_of_every_message(hou):
    header = scene.context_header("ask")
    assert header.splitlines() == [
        "[scene] file: /proj/shots/sq010/fx_v01.001.hip (unsaved changes) | frame 12 | "
        "changes: asked first",
        "[selected] /obj/geo1/wrangle1 (Sop attribwrangle, 1 error(s))",
        "[escale] entity: sq010_sh020 | department: fx | task: dust"]
    hou.selected = []
    assert "[selected] nothing" in scene.context_header("act")
    assert "applied at once" in scene.context_header("act")


# -- changing ----------------------------------------------------------------------------

def test_set_parms_in_act_mode_is_one_named_undo_step(hou):
    text, failed = run("houdini_set_parms", {
        "path": "/obj/geo1/scatter1", "values": {"npts": "250.0", "seed": 3},
        "expressions": {"npts": "ch('../box1/scale') * 100"}})
    assert not failed and text == "Applied: Set 3 parameters on /obj/geo1/scatter1."
    node = hou.node("/obj/geo1/scatter1")
    assert node.parm("npts").value == 250 and isinstance(node.parm("npts").value, int)
    assert node.parm("seed").value == 3.0 and node.parm("npts").expr.startswith("ch(")
    assert hou.undos.done == ["AZOTH: Set 3 parameters on /obj/geo1/scatter1"]
    run("houdini_set_parms", {"path": "/obj/geo1/box1", "values": {"size": [3, 3, 3]}})
    assert hou.node("/obj/geo1/box1").parmTuple("size").eval() == (3.0, 3.0, 3.0)


def test_a_build_is_one_card_and_one_undo_step(hou):
    """Several changes handed together: the artist approves once, and one
    Ctrl+Z takes it all back (a later step uses the node an earlier makes)."""
    ctx = ctx_for("ask")
    shown = []

    def present(proposal):
        shown.append(proposal)
        threading.Thread(target=lambda: ctx.gate.resolve(proposal.id, True)).start()

    ctx.gate.present = present
    text, failed = run("houdini_build", {"title": "Scatter on a box", "steps": [
        {"do": "create_node", "parent": "/obj/geo1", "type": "box", "name": "base"},
        {"do": "create_node", "parent": "/obj/geo1", "type": "scatter", "name": "pts",
         "input": "/obj/geo1/base", "values": {"npts": 300}, "display": True},
        {"do": "set_parms", "path": "/obj/geo1/pts", "values": {"seed": 4}},
        {"do": "set_flags", "path": "/obj/geo1/base", "comment": "the ground"},
    ]}, ctx)
    assert not failed and text.startswith("Applied: Scatter on a box (4 steps, one undo step).")
    assert "New nodes: /obj/geo1/base, /obj/geo1/pts." in text
    assert len(shown) == 1 and shown[0].title == "Scatter on a box"          # one card
    assert shown[0].lines[0] == "1. create box named base in /obj/geo1"
    assert "2. create scatter named pts in /obj/geo1, wired after /obj/geo1/base" in shown[0].lines
    assert "     npts = 300" in shown[0].lines and "3. set on /obj/geo1/pts" in shown[0].lines
    assert hou.undos.done == ["AZOTH: Scatter on a box"]                     # one undo step
    pts = hou.node("/obj/geo1/pts")
    assert pts.parm("npts").value == 300 and pts.parm("seed").value == 4.0
    assert pts.inputs()[0].path() == "/obj/geo1/base" and pts.display


def test_a_build_that_fails_is_taken_back_whole(hou):
    text, failed = run("houdini_build", {"title": "Two then a mistake", "steps": [
        {"do": "create_node", "parent": "/obj/geo1", "type": "box", "name": "a"},
        {"do": "set_parms", "path": "/obj/geo1/a", "values": {"nope": 1}},
        {"do": "create_node", "parent": "/obj/geo1", "type": "box", "name": "never"},
    ]})
    assert not failed and text.startswith("NOT APPLIED. step 2 (set_parms) failed")
    assert "taken back" in text and "no parameter 'nope'" in text
    assert hou.undos.done == [] and hou.undos.undone == ["AZOTH: Two then a mistake"]
    assert hou.node("/obj/geo1/never") is None                 # the third step never ran
    # what a build is made of is checked before anyone is asked
    for bad, why in (({"title": "x", "steps": []}, "steps is required"),
                     ({"title": "x", "steps": [{"do": "delete", "path": "/obj"}]},
                      "'do' must be one of"),
                     ({"title": "x", "steps": ["box"]}, "is not an object")):
        text, failed = run("houdini_build", bad)
        assert failed and why in text
    refused = ctx_for("ask")
    refused.gate.present = lambda p: threading.Thread(
        target=lambda: refused.gate.resolve(p.id, False)).start()
    text, _ = run("houdini_build", {"title": "No", "steps": [
        {"do": "create_node", "parent": "/obj/geo1", "type": "box", "name": "skipped"}]}, refused)
    assert text.startswith("NOT APPLIED") and hou.node("/obj/geo1/skipped") is None


def test_a_wrong_parameter_name_is_caught_before_asking(hou):
    text, failed = run("houdini_set_parms", {"path": "/obj/geo1/scatter1",
                                             "values": {"npt": 5}})
    assert failed and "no parameter 'npt'" in text and "npts" in text
    assert hou.undos.done == []


def test_ask_first_without_a_panel_changes_nothing(hou):
    text, failed = run("houdini_set_parms", {"path": "/obj/geo1/scatter1",
                                             "values": {"npts": 1}}, ctx_for("ask"))
    assert not failed and text.startswith("NOT APPLIED. Nobody can approve it")
    assert "open the AZOTH panel" in text
    assert hou.node("/obj/geo1/scatter1").parm("npts").value == 5000


def test_ask_first_shows_the_change_and_waits(hou):
    ctx = ctx_for("ask")
    shown = []

    def present(proposal):                    # the panel: press Apply as soon as it shows
        shown.append(proposal)
        threading.Thread(target=lambda: ctx.gate.resolve(proposal.id, True)).start()

    ctx.gate.present = present
    text, failed = run("houdini_set_parms", {"path": "/obj/geo1/scatter1",
                                             "values": {"npts": 77}}, ctx)
    assert text.startswith("Applied:") and shown[0].lines == ["npts: 5000 -> 77"]
    assert shown[0].title == "Set 1 parameter on /obj/geo1/scatter1"
    assert hou.node("/obj/geo1/scatter1").parm("npts").value == 77

    ctx.gate.present = lambda p: threading.Thread(
        target=lambda: ctx.gate.resolve(p.id, False)).start()
    text, _ = run("houdini_set_parms", {"path": "/obj/geo1/scatter1",
                                        "values": {"npts": 1}}, ctx)
    assert text == "NOT APPLIED. The user skipped this change."
    assert hou.node("/obj/geo1/scatter1").parm("npts").value == 77


def test_create_connect_and_flags(hou):
    text, failed = run("houdini_create_node", {
        "parent": "/obj/geo1", "type": "scatter", "name": "dust",
        "input": "/obj/geo1/box1", "values": {"npts": 12}, "display": True})
    assert not failed and text.endswith("The new node is /obj/geo1/dust")
    dust = hou.node("/obj/geo1/dust")
    assert dust.ins == [hou.node("/obj/geo1/box1")] and dust.parm("npts").value == 12
    assert dust.display and dust.render
    text, failed = run("houdini_create_node", {"parent": "/obj/geo1", "type": "scater"})
    assert failed and "No Sop operator named 'scater'" in text and "scatter" in text

    text, _ = run("houdini_connect", {"path": "/obj/geo1/wrangle1",
                                      "source": "/obj/geo1/dust"})
    assert text == "Applied: Wire /obj/geo1/dust into /obj/geo1/wrangle1."
    assert hou.node("/obj/geo1/wrangle1").ins[0] is dust
    run("houdini_connect", {"path": "/obj/geo1/wrangle1", "source": ""})
    assert hou.node("/obj/geo1/wrangle1").ins[0] is None

    run("houdini_set_flags", {"path": "/obj/geo1/box1", "bypass": True, "comment": "base"})
    box = hou.node("/obj/geo1/box1")
    assert box.bypassed and box.comment() == "base"
    text, failed = run("houdini_set_flags", {"path": "/obj/geo1/box1"})
    assert failed and "at least one" in text


def test_run_python_reads_back_and_reports_a_failure(hou):
    text, failed = run("houdini_run_python", {
        "title": "Count the nodes",
        "code": "nodes = hou.node('/obj/geo1').children()\nprint(len(nodes))\n"
                "result = [n.name() for n in nodes]"})
    assert not failed and "Printed:\n3" in text and "result = ['box1'" in text
    assert hou.undos.done[-1] == "AZOTH: Count the nodes"
    text, failed = run("houdini_run_python", {"title": "Break", "code": "1/0"})
    assert "IT FAILED part-way" in text and "ZeroDivisionError" in text
    text, failed = run("houdini_run_python", {"title": "Typo", "code": "def ("})
    assert failed and "SyntaxError" in text


# -- the MCP door -----------------------------------------------------------------------

def _post(door, body, token=None, origin=None, raw=None):
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token is not None:
        headers["Authorization"] = "Bearer " + token
    if origin:
        headers["Origin"] = origin
    data = raw if raw is not None else json.dumps(body).encode()
    request = urllib.request.Request(door.url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            text = answer.read().decode()
            return answer.status, json.loads(text) if text else None
    except urllib.error.HTTPError as exc:
        text = exc.read().decode()
        return exc.code, json.loads(text) if text else None


@pytest.fixture
def door(hou):
    ctx = agent_mod.Context({}, None, Gate(mode=lambda: "ask"), source="mcp")
    opened = mcp_door.Door(tools.build_registry(), ctx, "s3cret-token", port=0)
    opened.start()
    yield opened
    opened.stop()


def test_the_door_speaks_mcp(door):
    assert door.running and door.url.startswith("http://127.0.0.1:")
    status, hello = _post(door, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"}}}, "s3cret-token")
    assert status == 200 and hello["result"]["protocolVersion"] == "2025-06-18"
    assert hello["result"]["serverInfo"]["name"] == "azoth-houdini"
    assert hello["result"]["capabilities"] == {"tools": {"listChanged": False}}
    status, body = _post(door, {"jsonrpc": "2.0", "method": "notifications/initialized"},
                         "s3cret-token")
    assert status == 202 and body is None
    status, listed = _post(door, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                           "s3cret-token")
    names = {t["name"]: t for t in listed["result"]["tools"]}
    assert "houdini_upstream" in names and "memory" not in names and "web_fetch" not in names
    assert names["houdini_node_info"]["inputSchema"]["required"] == ["path"]
    assert names["houdini_node_info"]["annotations"] == {"readOnlyHint": True}
    assert names["houdini_run_python"]["annotations"] == {"readOnlyHint": False}

    status, called = _post(door, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
        "name": "houdini_node_info", "arguments": {"path": "/obj/geo1/scatter1"}}},
        "s3cret-token")
    result = called["result"]
    assert not result["isError"] and json.loads(result["content"][0]["text"])["type"] == "scatter"
    status, missing = _post(door, {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {
        "name": "houdini_node_info", "arguments": {"path": "/obj/none"}}}, "s3cret-token")
    assert missing["result"]["isError"] and "No node at" in missing["result"]["content"][0]["text"]
    status, ping = _post(door, {"jsonrpc": "2.0", "id": 5, "method": "ping"}, "s3cret-token")
    assert ping == {"jsonrpc": "2.0", "id": 5, "result": {}}
    status, unknown = _post(door, {"jsonrpc": "2.0", "id": 6, "method": "resources/list"},
                            "s3cret-token")
    assert unknown["error"]["code"] == -32601
    status, hidden = _post(door, {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {
        "name": "memory", "arguments": {"action": "add", "target": "memory", "content": "x"}}},
        "s3cret-token")
    assert hidden["error"]["code"] == -32602                  # not offered outside


def test_the_door_is_shut_to_strangers(door):
    hello = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    assert _post(door, hello)[0] == 401
    assert _post(door, hello, "wrong")[0] == 401
    assert _post(door, hello, "s3cret-token", origin="https://evil.example.com")[0] == 403
    assert _post(door, hello, "s3cret-token", origin="http://localhost:3000")[0] == 200
    assert _post(door, None, "s3cret-token", raw=b"{nope")[0] == 400
    request = urllib.request.Request(door.url, method="GET",
                                     headers={"Authorization": "Bearer s3cret-token"})
    with pytest.raises(urllib.error.HTTPError) as exc:
        urllib.request.urlopen(request, timeout=10)
    assert exc.value.code == 405
    assert "s3cret-token" in door.command() and "--transport http" in door.command()


def test_a_change_through_the_door_waits_at_the_same_gate(door, hou):
    call = {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {
        "name": "houdini_set_parms",
        "arguments": {"path": "/obj/geo1/scatter1", "values": {"npts": 9}}}}
    status, refused = _post(door, call, "s3cret-token")
    assert refused["result"]["content"][0]["text"].startswith("NOT APPLIED.")
    assert hou.node("/obj/geo1/scatter1").parm("npts").value == 5000
    shown = []

    def present(proposal):
        shown.append(proposal)
        threading.Thread(target=lambda: door.ctx.gate.resolve(proposal.id, True)).start()

    door.ctx.gate.present = present
    status, done = _post(door, call, "s3cret-token")
    assert done["result"]["content"][0]["text"].startswith("Applied:")
    assert shown[0].source == "mcp" and hou.node("/obj/geo1/scatter1").parm("npts").value == 9
