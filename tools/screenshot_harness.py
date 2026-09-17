"""Offscreen render harness for the v01 Production redesign (visual QA only)."""

from __future__ import annotations

import os
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

import yaml

DEMO = Path("/tmp/opdemo/ADEPT")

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
    """Spread the version dates in a scenefiles sidecar back in time."""
    f = dirpath / ".escale.yaml"
    if not f.exists():
        return
    data = yaml.safe_load(f.read_text()) or {}
    versions = data.get("versions", data)
    if not isinstance(versions, dict):
        return
    keys = sorted(versions.keys())
    base = datetime.now() - timedelta(days=4 + n * 5)
    for i, k in enumerate(keys):
        if isinstance(versions[k], dict):
            versions[k]["date"] = (base + timedelta(days=i * 4, hours=i * 5)).isoformat()
    f.write_text(yaml.safe_dump(data, sort_keys=False))


def build_demo():
    from escale.core import Project, Asset, Shot, save_version
    from escale.core.config import Config
    if DEMO.parent.exists():
        shutil.rmtree(DEMO.parent)
    cfg = Config.get_default_config()
    cfg["departments"]["asset"] = ["model", "lookdev", "rig", "groom", "texture"]
    cfg["departments"]["shot"] = ["layout", "anim", "fx", "light", "comp"]
    cfg["tasks"]["default"] = ["main", "review"]
    cfg["asset_category_folders"] = {"char": "Characters", "prop": "Props", "env": "Environments", "clus": "Clusters", "lib": "Library"}
    cfg["fps"] = 24
    cfg["resolution"] = "3840 × 2160"
    cfg["colorspace"] = "ACEScg"
    cfg["sequence_labels"] = {"sq0010": "EXT · Hangar Approach", "sq0020": "INT · Briefing", "sq0030": "EXT · Desert Drop"}
    p = Project.create(DEMO, "ADEPT", "ADP", cfg)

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
            sizes = [3, 6, 2, 4, 1]
            status = {}
            for i, dep in enumerate(sdepts):
                n = sizes[i]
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
    return p


def pump(app, n=30):
    for _ in range(n):
        app.processEvents()


def main():
    from qtpy.QtWidgets import QApplication
    from qtpy.QtGui import QFont, QFontDatabase
    app = QApplication.instance() or QApplication(sys.argv)
    import matplotlib
    ttf = os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data/fonts/ttf")
    for f in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSansMono.ttf"):
        QFontDatabase.addApplicationFont(os.path.join(ttf, f))
    app.setFont(QFont("Geist", 10))

    from escale.gui.theme import register_fonts, stylesheet
    register_fonts()
    app.setStyleSheet(stylesheet())

    project = build_demo()
    from escale.core import Asset, Shot
    from escale.gui.main_window import MainWindow
    from escale.gui.dialogs.create_asset import CreateAssetDialog

    out = Path("/tmp/shots")
    out.mkdir(exist_ok=True)
    W, H = 1600, 940

    win = MainWindow(project)
    win.resize(W, H)
    win.show()
    pump(app)
    win.select_entity(Asset(project, "char", "spaceMarine"))
    pump(app)
    win.grab().save(str(out / "v01_production_asset.png"))

    # different department (lookdev) to show wip + history
    win.production._on_dept("lookdev")
    pump(app)
    win.grab().save(str(out / "v01_production_lookdev.png"))

    # a shot
    win.select_entity(Shot(project, 10, 20))
    pump(app)
    win.grab().save(str(out / "v01_production_shot.png"))

    # create asset dialog (existing, reskinned)
    dlg = CreateAssetDialog(project)
    dlg.resize(520, 360)
    dlg._name.setText("battleDrone")
    dlg.show()
    pump(app)
    dlg.grab().save(str(out / "v01_create_asset.png"))

    for f in sorted(out.glob("v01_*.png")):
        print(f, f.stat().st_size)


if __name__ == "__main__":
    main()
