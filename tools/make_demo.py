"""Build a realistic demo ESCALE project on disk (no Qt needed).

    py tools/make_demo.py "C:\\Users\\you\\ESCALEDemo\\ADEPT"

Recreates the target folder fresh each run. Used by Demo.bat for quick testing.
"""

from __future__ import annotations

import os
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import yaml  # noqa: E402

_COMMENTS = {
    "model": ["blockout pass", "highres sculpt", "retopo + uvs", "added wear detail", "silhouette fix", "final mesh lock"],
    "lookdev": ["base shaders", "metal + paint", "subsurface tuning", "wear masks", "lighting review", "approved"],
    "rig": ["skeleton draft", "skin weights", "facial controls", "ik/fk switch", "deformation fix", "rig publish"],
    "groom": ["guide curves", "density pass", "clump shaping", "noise variation", "sim cache test"],
    "texture": ["udim layout", "albedo pass", "roughness + metal", "displacement", "final 4k bake"],
    "layout": ["camera blocking", "set dressing", "lens + framing", "techvis", "layout publish"],
    "anim": ["blocking", "spline pass", "polish", "facial pass", "director notes", "final anim"],
    "fx": ["sim setup", "destruction R&D", "smoke + debris", "cache optimize", "fx publish"],
    "light": ["key + fill", "bounce + gi", "volumetrics", "comp ref", "final lighting"],
    "comp": ["precomp", "grade", "dof + grain", "cleanup", "final comp"],
}
_USERS = ["a.rourke", "m.okonkwo", "j.delacroix", "s.nakamura", "p.volkov", "l.ferraro"]


def _backdate(dirpath: Path, n: int):
    f = dirpath / ".escale.yaml"
    if not f.exists():
        return
    data = yaml.safe_load(f.read_text()) or {}
    versions = data.get("versions", data)
    if not isinstance(versions, dict):
        return
    base = datetime.now() - timedelta(days=4 + n * 5)
    for i, k in enumerate(sorted(versions.keys())):
        if isinstance(versions[k], dict):
            versions[k]["date"] = (base + timedelta(days=i * 4, hours=i * 5)).isoformat()
    f.write_text(yaml.safe_dump(data, sort_keys=False))


def build(root: Path) -> Path:
    from escale.core import Asset, Project, Shot, save_version
    from escale.core.config import Config

    root = Path(root)
    if root.exists():
        shutil.rmtree(root)

    cfg = Config.get_default_config()
    cfg["departments"]["asset"] = ["model", "lookdev", "rig", "groom", "texture"]
    cfg["departments"]["shot"] = ["layout", "anim", "fx", "light", "comp"]
    cfg["tasks"]["default"] = ["main", "review"]
    cfg["asset_category_folders"] = {"char": "Characters", "prop": "Props", "env": "Environments", "clus": "Clusters", "lib": "Library"}
    cfg["fps"] = 24
    cfg["resolution"] = "3840 × 2160"
    cfg["colorspace"] = "ACEScg"
    cfg["sequence_labels"] = {"sq0010": "EXT · Hangar Approach", "sq0020": "INT · Briefing", "sq0030": "EXT · Desert Drop"}
    p = Project.create(root, "ADEPT", "ADP", cfg)

    adepts = cfg["departments"]["asset"]
    assetdefs = [
        ("char", "battleTank", "1A", [12, 8, 6, 0, 5]),
        ("char", "spaceMarine", "", [9, 11, 7, 4, 8]),
        ("char", "reconDrone", "2B", [6, 5, 9, 0, 3]),
        ("char", "fieldMedic", "", [7, 6, 4, 2, 5]),
        ("prop", "plasmaRifle", "", [8, 6, 0, 0, 7]),
        ("prop", "ammoCrate", "", [4, 3, 0, 0, 4]),
        ("env", "hangarBay", "", [10, 7, 0, 3, 6]),
        ("env", "desertOutpost", "", [8, 9, 0, 0, 5]),
        ("clus", "debrisField", "", [5, 3, 7, 0, 0]),
        ("lib", "boltPattern", "", [3, 4, 0, 0, 6]),
    ]
    for cat, name, variant, sizes in assetdefs:
        vdict = {"lod": int(variant[0]), "geo": variant[1]} if variant else None
        a = Asset.create(p, cat, name, variant=vdict)
        status = {}
        for i, dep in enumerate(adepts):
            n = sizes[i]
            if n == 0:
                status[dep] = "empty"
                continue
            status[dep] = "done" if n >= 6 else "wip"
            pool = _COMMENTS[dep]
            for k in range(n):
                save_version(a, dep, "main", ".hip", comment=pool[min(k, len(pool) - 1)], user=_USERS[(k + i) % len(_USERS)])
            _backdate(a.scenefiles_path(dep, "main"), i)
        meta = Config.get_entity_metadata(a.path)
        meta["dept_status"] = status
        Config.set_entity_metadata(a.path, meta)

    sdepts = cfg["departments"]["shot"]
    seqdefs = {"sq0010": [10, 20, 30, 40], "sq0020": [10, 20, 30], "sq0030": [10, 20, 30, 40, 50]}
    for sq, shots in seqdefs.items():
        seqn = int(sq[2:])
        for shn in shots:
            sh = Shot.create(p, seqn, shn)
            status = {}
            for i, dep in enumerate(sdepts):
                n = [3, 6, 2, 4, 1][i]
                if n == 0:
                    status[dep] = "empty"
                    continue
                status[dep] = "done" if n >= 5 else "wip"
                pool = _COMMENTS[dep]
                for k in range(n):
                    save_version(sh, dep, "main", ".hip", comment=pool[min(k, len(pool) - 1)], user=_USERS[(k + i) % len(_USERS)])
                _backdate(sh.scenefiles_path(dep, "main"), i)
            meta = Config.get_entity_metadata(sh.path)
            meta["dept_status"] = status
            Config.set_entity_metadata(sh.path, meta)
    return root


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "ESCALEDemo" / "ADEPT"
    out = build(target)
    print(f"Demo project ready: {out}")
