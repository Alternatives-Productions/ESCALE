"""ESCALE command-line interface.

Examples
--------
    escale gui [--project PATH]
    escale create-project --name ADEPT --abbr ADP --root D:/Projects/ADEPT [--protocol-names]
    escale create-asset  --project PATH --category char --name spaceMarine
    escale create-shot   --project PATH --sequence 10 --shot 10
    escale list-assets   --project PATH [--category char]
    escale list-shots    --project PATH [--sequence sq0010]
    escale convention    [--project PATH] [--html FILE]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from escale import __version__
from escale.core import Asset, Project, Shot
from escale.core.exceptions import EscaleError


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="escale",
        description="ESCALE — open-source VFX pipeline manager (PROTOCOL conventions).",
    )
    parser.add_argument("--version", action="version", version=f"ESCALE {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    g = sub.add_parser("gui", help="Launch the standalone GUI")
    g.add_argument("--project", default=None, help="Project root to open on launch")
    g.add_argument("-v", "--verbose", action="store_true",
                   help="Print what the app does to the terminal")

    cp = sub.add_parser("create-project", help="Scaffold a new project on disk")
    cp.add_argument("--name", required=True)
    cp.add_argument("--abbr", required=True, help="project abbreviation (3 letters or more, e.g. ADP)")
    cp.add_argument("--root", required=True, help="Project root folder to create")
    cp.add_argument("--protocol-names", action="store_true",
                    help="THE PROTOCOL's own names, even when the studio has a default "
                         "naming convention")

    ca = sub.add_parser("create-asset", help="Create an asset")
    ca.add_argument("--project", required=True)
    ca.add_argument("--category", required=True, help="char | prop | env | clus | lib")
    ca.add_argument("--name", required=True, help="camelCase asset name")

    cs = sub.add_parser("create-shot", help="Create a shot")
    cs.add_argument("--project", required=True)
    cs.add_argument("--sequence", required=True, type=int, help="Sequence number, e.g. 10")
    cs.add_argument("--shot", required=True, type=int, help="Shot number, e.g. 10")

    la = sub.add_parser("list-assets", help="List assets")
    la.add_argument("--project", required=True)
    la.add_argument("--category", default=None)

    lsh = sub.add_parser("list-shots", help="List shots")
    lsh.add_argument("--project", required=True)
    lsh.add_argument("--sequence", default=None)

    cv = sub.add_parser(
        "convention", help="Show the naming convention, or write it as a web page")
    cv.add_argument("--project", default=None,
                    help="A project folder (THE PROTOCOL's own names without one)")
    cv.add_argument("--html", default=None, metavar="FILE",
                    help="Write the whole convention as one HTML page")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return 1

    try:
        if args.command == "gui":
            from escale.gui.app import launch
            return launch(args.project, verbose=args.verbose or None)

        if args.command == "create-project":
            from escale.core import convention
            from escale.core.config import Config

            config = Config.get_default_config()
            studio = False if args.protocol_names else convention.new_project_config(config)
            project = Project.create(Path(args.root), args.name, args.abbr, config=config)
            print(f"Created project '{project.name}' [{project.abbreviation}] at {project.root}")
            if studio:
                print(f"  names: the studio's convention ({convention.studio_place()})")
            return 0

        if args.command == "create-asset":
            project = Project.load(Path(args.project))
            asset = Asset.create(project, args.category, args.name)
            print(f"Created asset {asset.full_name}\n  → {asset.path}")
            return 0

        if args.command == "create-shot":
            project = Project.load(Path(args.project))
            shot = Shot.create(project, args.sequence, args.shot)
            print(f"Created shot {shot.full_name}\n  → {shot.path}")
            return 0

        if args.command == "list-assets":
            project = Project.load(Path(args.project))
            assets = project.list_assets(args.category)
            if not assets:
                print("(no assets)")
            for a in assets:
                print(f"{a.full_name:<40} {a.display_category}")
            return 0

        if args.command == "list-shots":
            project = Project.load(Path(args.project))
            shots = project.list_shots(args.sequence)
            if not shots:
                print("(no shots)")
            for s in shots:
                print(s.full_name)
            return 0

        if args.command == "convention":
            from escale.core import convention_doc, convention_html

            project = Project.load(Path(args.project)) if args.project else None
            if args.html:
                print(convention_html.write(project, Path(args.html)))
            else:
                print(convention_doc.summary(project))
            return 0

    except EscaleError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    parser.print_help()
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
