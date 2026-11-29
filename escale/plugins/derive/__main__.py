"""DERIVE on the command line — no window, no Qt.

    python -m escale.plugins.derive nodes                    the node types and their help
    python -m escale.plugins.derive cook  GRAPH [--node N] [--prim /PATH]
                                       cook; print messages and the prim tree
                                       (--prim: that prim's details, as the page shows)
    python -m escale.plugins.derive write GRAPH [--node N] [--comment TEXT] [--dry-run]

GRAPH is a ``.derive`` file saved inside an ESCALE project (the project and
the graph's asset or shot are found from it; ``--project`` overrides).
Exit code 1 on any error, with the node at fault named.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _cooker(args):
    from escale.core.project import Project

    from .cook import Cooker
    from .graph import Graph

    graph = Graph.load(args.graph)
    project = Project.load(Path(args.project)) if args.project else None
    return Cooker(graph, project=project)


def _print_messages(cooker) -> None:
    for m in cooker.messages:
        print(m)


def cmd_nodes(args) -> int:
    from . import nodes  # noqa: F401
    from .registry import all_types

    for t in all_types():
        print(f"{t.category:8} {t.id:24} {t.label}")
        if args.verbose:
            print(f"         {t.doc}")
            for p in t.inputs:
                print(f"         in  {p.name}{' (several)' if p.multi else ''}"
                      f"{' (required)' if p.required else ''} — {p.doc}")
            for p in t.params:
                print(f"         par {p.name} = {p.default!r} — {p.doc}")
    return 0


def cmd_cook(args) -> int:
    from .scene import format_details, format_tree, prim_details, prim_rows

    cooker = _cooker(args)
    if args.node:
        stage = cooker.stage(args.node)
    else:
        cooker.cook_all()
        stage = None
    _print_messages(cooker)
    for name, plan in cooker.plans.items():
        print(f"{name}: would write {plan.target}")
    if stage is not None:
        print(f"\n-- scene graph at {args.node} --")
        print(format_tree(prim_rows(stage)) or "(empty)")
        if args.prim:
            details = prim_details(stage, args.prim)
            if details is None:
                print(f"error: no prim at {args.prim}", file=sys.stderr)
                return 1
            print(f"\n-- {args.prim} --")
            print(format_details(details))
    elif getattr(args, "prim", None):
        print("error: --prim needs --node", file=sys.stderr)
        return 1
    return 0


def cmd_write(args) -> int:
    from escale.core import user_settings

    from .write import execute

    cooker = _cooker(args)
    if args.comment is not None:
        for plan_node in (args.node or []):
            cooker.graph.node(plan_node).params["comment"] = args.comment
        if not args.node:
            for n in cooker.graph.nodes.values():
                if n.type == "write":
                    n.params["comment"] = args.comment
    settings = user_settings.load()
    user = str(settings.get("login") or "")
    results = execute(cooker, args.node or None, user=user, dry_run=args.dry_run)
    _print_messages(cooker)
    for r in results:
        head = f"{r.node}: {r.product} {r.version.text}" if r.version else f"{r.node}:"
        print(head + (" (dry run)" if args.dry_run else ""))
        for f in r.files:
            print(f"   {f}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="derive", description="DERIVE — USD packages from a graph")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("nodes", help="list the node types")
    p.add_argument("-v", "--verbose", action="store_true", help="with help, inputs and parameters")
    p.set_defaults(fn=cmd_nodes)
    for name, fn, helptext in (("cook", cmd_cook, "cook a graph, show the prim tree"),
                               ("write", cmd_write, "write (publish) a graph's Write nodes")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("graph", help="the .derive file")
        p.add_argument("--project", help="the project root (default: found from the graph)")
        p.add_argument("--node", action="append" if name == "write" else "store",
                       help="the node to show (cook) / the Write node(s) to save (write)")
        if name == "cook":
            p.add_argument("--prim", help="with --node: that prim's properties and metadata")
        if name == "write":
            p.add_argument("--comment", help="publish comment for the Write node(s)")
            p.add_argument("--dry-run", action="store_true", help="list the files, write nothing")
        p.set_defaults(fn=fn)
    args = parser.parse_args(argv)
    try:
        return args.fn(args)
    except ImportError as exc:
        if "pxr" in str(exc):
            print("DERIVE needs USD: pip install usd-core", file=sys.stderr)
            return 1
        raise
    except Exception as exc:
        from escale.core.exceptions import EscaleError
        if isinstance(exc, EscaleError):
            print(f"error: {exc}", file=sys.stderr)
            return 1
        raise


if __name__ == "__main__":
    sys.exit(main())
