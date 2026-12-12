"""Build an ESCALE plugin catalog: one zip per plugin + the catalog file.

    python tools/build_catalog.py                      # catalog/* -> dist/catalog
    python tools/build_catalog.py OUT_DIR [PLUGIN_DIR ...]

Everything in the output folder goes on a GitHub release of ESCALE (the
default online source reads the *latest* release). GitHub does it by itself
each time a release is published (``.github/workflows/plugin-catalog.yml``);
by hand: ``gh release upload <tag> dist/catalog/* --clobber``. Or copy the
folder to a studio share and add it as a source on the Plugins page. A share
can also hold plain plugin folders instead: no build needed then.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from escale.core import plugin_store  # noqa: E402


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    out = Path(args.pop(0)) if args else ROOT / "dist" / "catalog"
    dirs = [Path(a) for a in args] or sorted(
        p for p in (ROOT / "catalog").iterdir() if (p / "plugin.yaml").is_file())
    catalog = plugin_store.build_catalog(dirs, out)
    print(f"{len(dirs)} plugin(s) -> {catalog}")
    for f in sorted(out.glob("*.zip")):
        print(f"  {f.name}  ({f.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
