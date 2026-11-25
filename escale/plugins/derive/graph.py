"""The DERIVE graph: nodes, links, and the ``.derive`` file that stores them.

A graph file is plain, readable JSON (it diffs, and a person can fix it by
hand)::

    {
      "format": "escale-derive",
      "version": 1,
      "context": {"entity": "$ESCALE_PROJECT/03_production/assets/character/ADP_char_joel"},
      "nodes": [
        {"name": "model", "type": "import_publish",
         "params": {"product": "usdModeling"}, "pos": [0, 0]},
        {"name": "package", "type": "asset_package", "params": {}, "pos": [240, 0]}
      ],
      "links": [{"from": "model", "to": "package.model"}]
    }

Every node has one output; a link goes from a node to one named input of
another (``"package.model"``). An input that takes several layers (the
Sublayer node's ``layers``) gets several links, strongest first, in file
order. Node *types* are stable ids looked up in the registry at cook time —
this module knows nothing about them, so a graph with a node type this
version does not know still loads (and fails to cook with a clear message).

``context.entity`` is the asset or shot the graph belongs to; Import and
Write nodes default to it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .errors import GraphError

FORMAT = "escale-derive"
FORMAT_VERSION = 1
EXTENSION = ".derive"

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def is_valid_name(name: str) -> bool:
    """Node names are identifiers: letters, digits, underscores."""
    return bool(_NAME_RE.match(name or ""))


@dataclass
class Node:
    name: str
    type: str
    params: dict = field(default_factory=dict)
    pos: tuple = (0.0, 0.0)


@dataclass
class Link:
    src: str          # the node whose output is used
    dst: str          # the node receiving it
    port: str         # the input it lands in

    @property
    def text(self) -> str:
        return f"{self.src} -> {self.dst}.{self.port}"


class Graph:
    """Nodes (by name, in creation order) and the links between them."""

    def __init__(self, context: dict | None = None):
        self.context: dict = dict(context or {})
        self.nodes: dict[str, Node] = {}
        self.links: list[Link] = []
        self.path: Path | None = None

    # -- editing -------------------------------------------------------------

    def add_node(self, type_id: str, name: str | None = None,
                 params: dict | None = None, pos=(0.0, 0.0)) -> Node:
        """Add a node; without *name* it is called after its type
        (``import_publish1``, ``import_publish2``…)."""
        if name is None:
            n = 1
            while f"{type_id}{n}" in self.nodes:
                n += 1
            name = f"{type_id}{n}"
        if not is_valid_name(name):
            raise GraphError(f"Invalid node name '{name}' (letters, digits, underscores)")
        if name in self.nodes:
            raise GraphError(f"A node named '{name}' already exists")
        node = Node(name, type_id, dict(params or {}), tuple(pos))
        self.nodes[name] = node
        return node

    def node(self, name: str) -> Node:
        try:
            return self.nodes[name]
        except KeyError:
            raise GraphError(f"No node named '{name}'") from None

    def remove_node(self, name: str) -> None:
        self.node(name)
        del self.nodes[name]
        self.links = [ln for ln in self.links if name not in (ln.src, ln.dst)]

    def rename_node(self, old: str, new: str) -> None:
        node = self.node(old)
        if not is_valid_name(new):
            raise GraphError(f"Invalid node name '{new}' (letters, digits, underscores)")
        if new in self.nodes:
            raise GraphError(f"A node named '{new}' already exists")
        self.nodes = {(new if k == old else k): v for k, v in self.nodes.items()}
        node.name = new
        for ln in self.links:
            if ln.src == old:
                ln.src = new
            if ln.dst == old:
                ln.dst = new

    def connect(self, src: str, dst: str, port: str) -> Link:
        """Link *src*'s output into input *port* of *dst*. Refuses a link
        that would make a loop."""
        self.node(src)
        self.node(dst)
        if src == dst or dst in self.upstream(src):
            raise GraphError(f"Linking {src} into {dst} would make a loop")
        link = Link(src, dst, port)
        self.links.append(link)
        return link

    def disconnect(self, src: str, dst: str, port: str) -> None:
        self.links = [ln for ln in self.links
                      if (ln.src, ln.dst, ln.port) != (src, dst, port)]

    def move_link(self, src: str, dst: str, port: str, step: int) -> None:
        """Move one link of a multi input up (*step* < 0: stronger) or down
        among the links into the same input — their order is their
        strength."""
        same = [i for i, ln in enumerate(self.links) if (ln.dst, ln.port) == (dst, port)]
        here = next((i for i in same if self.links[i].src == src), None)
        if here is None:
            raise GraphError(f"No link {src} -> {dst}.{port}")
        pos = same.index(here)
        new = max(0, min(len(same) - 1, pos + step))
        if new == pos:
            return
        other = same[new]
        self.links[here], self.links[other] = self.links[other], self.links[here]

    # -- reading -------------------------------------------------------------

    def inputs_of(self, name: str) -> dict[str, list[str]]:
        """``{port: [source node, ...]}`` for *name*, sources in link order."""
        out: dict[str, list[str]] = {}
        for ln in self.links:
            if ln.dst == name:
                out.setdefault(ln.port, []).append(ln.src)
        return out

    def upstream(self, name: str) -> set[str]:
        """Every node *name* depends on (not itself)."""
        seen: set[str] = set()
        todo = [name]
        while todo:
            cur = todo.pop()
            for ln in self.links:
                if ln.dst == cur and ln.src not in seen:
                    seen.add(ln.src)
                    todo.append(ln.src)
        return seen

    def downstream(self, name: str) -> set[str]:
        """Every node that depends on *name* (not itself)."""
        seen: set[str] = set()
        todo = [name]
        while todo:
            cur = todo.pop()
            for ln in self.links:
                if ln.src == cur and ln.dst not in seen:
                    seen.add(ln.dst)
                    todo.append(ln.dst)
        return seen

    def order(self, targets=None) -> list[str]:
        """Node names, each after everything it depends on (creation order
        among equals). With *targets*, only those nodes and their upstream.
        Raises :class:`GraphError` on a loop or a link to a missing node."""
        names = list(self.nodes)
        if targets is not None:
            keep = set()
            for t in targets:
                self.node(t)
                keep |= {t} | self.upstream(t)
            names = [n for n in names if n in keep]
        wanted = set(names)
        for ln in self.links:
            if ln.dst in wanted and ln.src not in self.nodes:
                raise GraphError(f"Link from unknown node '{ln.src}'", ln.dst)
        deps = {n: {ln.src for ln in self.links if ln.dst == n} & wanted for n in names}
        done: list[str] = []
        placed: set[str] = set()
        while len(done) < len(names):
            ready = [n for n in names if n not in placed and deps[n] <= placed]
            if not ready:
                stuck = sorted(n for n in names if n not in placed)
                raise GraphError(f"The graph has a loop through: {', '.join(stuck)}")
            for n in ready:
                done.append(n)
                placed.add(n)
        return done

    def leaves(self) -> list[str]:
        """Nodes nothing else reads from — usually the Write nodes."""
        used = {ln.src for ln in self.links}
        return [n for n in self.nodes if n not in used]

    # -- file ----------------------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "format": FORMAT,
            "version": FORMAT_VERSION,
            "context": dict(self.context),
            "nodes": [{"name": n.name, "type": n.type, "params": dict(n.params),
                       "pos": [float(n.pos[0]), float(n.pos[1])]}
                      for n in self.nodes.values()],
            "links": [{"from": ln.src, "to": f"{ln.dst}.{ln.port}"} for ln in self.links],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Graph":
        data = migrate(data)
        graph = cls(data.get("context") or {})
        for raw in data.get("nodes") or []:
            if not isinstance(raw, dict) or "name" not in raw or "type" not in raw:
                raise GraphError(f"Malformed node entry: {raw!r}")
            pos = raw.get("pos") or (0.0, 0.0)
            graph.add_node(str(raw["type"]), str(raw["name"]),
                           raw.get("params") or {}, (float(pos[0]), float(pos[1])))
        for raw in data.get("links") or []:
            try:
                src = str(raw["from"])
                dst, port = str(raw["to"]).split(".", 1)
            except (KeyError, TypeError, ValueError):
                raise GraphError(f"Malformed link entry: {raw!r}") from None
            graph.connect(src, dst, port)
        return graph

    def save(self, path: Path | str | None = None) -> Path:
        path = Path(path or self.path or "")
        if not str(path) or path == Path(""):
            raise GraphError("No file to save the graph to")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        tmp.write_text(json.dumps(self.to_dict(), indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
        self.path = path
        return path

    @classmethod
    def load(cls, path: Path | str) -> "Graph":
        path = Path(path)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise GraphError(f"Graph file not found: {path}") from None
        except json.JSONDecodeError as exc:
            raise GraphError(f"{path.name} is not a DERIVE graph (bad JSON: {exc})") from None
        graph = cls.from_dict(data)
        graph.path = path
        return graph


def migrate(data: dict) -> dict:
    """Bring an older graph file up to :data:`FORMAT_VERSION`. Version 1 is
    the first; each later version adds one step here, so an old file always
    opens — and a file from a NEWER DERIVE is refused rather than half-read."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise GraphError("Not a DERIVE graph (missing \"format\": \"escale-derive\")")
    version = data.get("version", 1)
    if not isinstance(version, int) or version < 1:
        raise GraphError(f"Unreadable graph version: {version!r}")
    if version > FORMAT_VERSION:
        raise GraphError(f"This graph was saved by a newer DERIVE (format {version}, "
                         f"this one reads up to {FORMAT_VERSION}) — update ESCALE")
    return data
