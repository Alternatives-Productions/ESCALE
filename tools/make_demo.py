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
    # the newest a few hours or days ago, the others every few days before it
    # (never in the future: the interface says "3 days ago")
    keys = sorted(versions.keys())
    newest = datetime.now() - timedelta(days=n % 6, hours=2 + n % 7)
    for i, k in enumerate(keys):
        if isinstance(versions[k], dict):
            age = len(keys) - 1 - i
            versions[k]["date"] = (newest - timedelta(days=age * 4, hours=age * 5)).isoformat()
    f.write_text(yaml.safe_dump(data, sort_keys=False))


def _fill(path: Path, kb: int):
    """Give a demo file a plausible size (deterministic, cheap)."""
    path.write_bytes(b"ESCALE-demo\n" * max(1, kb * 1024 // 12))


def _publish_some(entity, dept_status: dict, rng, users):
    """Publish 1-2 products for departments the demo marks done."""
    from escale.core.publish import products_for, publish
    from escale.core.versioning import list_versions

    table = products_for(entity)
    dept_map = {}
    for ptype, spec in table.items():
        dept_map.setdefault(str(spec.get("dept", "")).lower(), []).append(ptype)
    alias = {"model": "modeling", "anim": "animation", "light": "lighting",
             "comp": "compositing", "fx": "fx", "layout": "layout",
             "lookdev": "lookdev", "rig": "rigging", "texture": "texturing"}
    for dept, st in dept_status.items():
        if st != "done":
            continue
        ptypes = dept_map.get(alias.get(dept, dept), [])
        if not ptypes:
            continue
        versions = list_versions(entity, dept, "main")
        if not versions:
            continue
        for i in range(rng.randint(1, 3)):
            publish(entity, ptypes[0], [versions[-1].path],
                    comment=f"published from {dept}/main {versions[-1].version.text}",
                    user=users[rng.randint(0, len(users) - 1)],
                    bump="major" if i and rng.random() < 0.4 else "minor")


def _media_for_asset(asset, rng):
    pb = asset.playblasts_path()
    pb.mkdir(parents=True, exist_ok=True)
    _fill(pb / f"{asset.full_name}_lookdev_main_v0004.mp4", 88)
    _fill(pb / f"{asset.full_name}_model_main_v0002.mp4", 26)
    _fill(pb / "beauty_hero.png", 41)


def _media_for_shot(shot, rng):
    """A playblast (Other media), plus identifiers with versions —
    renders/<identifier>/v####/ — published the way the Media page does."""
    import tempfile
    from escale.core.media import publish_media

    pb = shot.playblasts_path()
    pb.mkdir(parents=True, exist_ok=True)
    _fill(pb / f"{shot.full_name}_anim_main_v0003.mp4", 64)
    users = ["a.rourke", "m.okonkwo", "j.delacroix"]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for v in range(1, 3):                       # beauty v0001, v0002: frames
            seq = tmp / f"beauty{v}" / "rgba"
            seq.mkdir(parents=True)
            for frame in range(1001, 1006):
                _fill(seq / f"{shot.full_name}_beauty_v{v:04d}_rgba.{frame}.exr", 18)
            publish_media(shot, "beauty", [seq], comment=["first light", "key softer"][v - 1],
                          user=users[v % len(users)])
        for v, note in enumerate(["blocking QC", "notes addressed", "final check"], 1):
            mov = tmp / f"{shot.full_name}_QC_v{v:04d}.mov"
            _fill(mov, 120)
            publish_media(shot, "QC", [mov], comment=note, user=users[v % len(users)])
        comp = tmp / f"{shot.full_name}_slapComp_v0001.mov"
        _fill(comp, 90)
        publish_media(shot, "slapComp", [comp], comment="first slap", user=users[0])


def _derive_demo(project) -> None:
    """Real USD publishes + textures + a ready DERIVE graph on spaceMarine,
    so `python -m escale.plugins.derive cook/write` has something to chew
    on. Skipped (with a note) when USD is not installed."""
    try:
        from pxr import Sdf, Usd, UsdGeom
    except ImportError:
        print("  (no USD — pip install usd-core — skipping the DERIVE demo)")
        return
    import tempfile

    from escale.core import Asset
    from escale.core.publish import publish, set_published
    from escale.plugins.derive.session import new_graph

    asset = Asset.from_path(project, project.assets_root / "character" / "ADP_char_spaceMarine")
    root = asset.full_name
    tmp = Path(tempfile.mkdtemp(prefix="escale_demo_usd_"))

    def usd(name, build):
        layer = Sdf.Layer.CreateNew(str(tmp / name))
        stage = Usd.Stage.Open(layer)
        build(stage)
        layer.Save()
        return tmp / name

    def model(stage):
        for path in (f"/{root}", f"/{root}/geo", f"/{root}/geo/render", f"/{root}/geo/proxy"):
            UsdGeom.Xform.Define(stage, path)
        UsdGeom.Cube.Define(stage, f"/{root}/geo/render/body").CreateSizeAttr(2.0)
        UsdGeom.Cube.Define(stage, f"/{root}/geo/proxy/body")
        stage.SetDefaultPrim(stage.GetPrimAtPath(f"/{root}"))

    def lookdev(stage):
        stage.DefinePrim(f"/{root}/mtl/armor", "Material")
        stage.OverridePrim(f"/{root}/geo/render/body").CreateRelationship(
            "material:binding").SetTargets([f"/{root}/mtl/armor"])

    info = publish(asset, "usdModeling", [usd("spaceMarine_model.usda", model)],
                   comment="DERIVE demo model", user="a.rourke")
    set_published(asset, "usdModeling", info.version, True, user="a.rourke")
    publish(asset, "usdLookdev", [usd("spaceMarine_lookdev.usda", lookdev)],
            comment="DERIVE demo lookdev", user="m.okonkwo")
    shutil.rmtree(tmp, ignore_errors=True)

    tex = asset.textures_path() / "v0001"
    tex.mkdir(parents=True, exist_ok=True)
    for token, cs in (("DIFF", "ACEScg"), ("SPCR", "raw"), ("NRM", "raw"), ("ISO_visor", "raw")):
        for udim in (1001, 1002):
            (tex / f"{root}_4K_{token}_{cs}.{udim}.tif").write_bytes(b"demo")

    graph = new_graph(project, asset, "asset")
    graph.node("out").params["comment"] = "first package"
    out = graph.save()
    print(f"  DERIVE demo graph: {out}")


def build(root: Path) -> Path:
    import random

    from escale.core import Asset, Project, Shot, save_version
    from escale.core.config import Config

    rng = random.Random(7)

    root = Path(root)
    if root.exists():
        shutil.rmtree(root)

    cfg = Config.get_default_config()
    cfg["departments"]["asset"] = ["model", "lookdev", "rig", "groom", "texture"]
    cfg["departments"]["shot"] = ["layout", "anim", "fx", "light", "comp"]
    cfg["tasks"]["default"] = ["main", "review"]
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
                status[dep] = "todo"
                continue
            status[dep] = {6: "done", 5: "cbb", 4: "review", 3: "retake",
                           1: "ready"}.get(min(n, 6), "wip")
            pool = _COMMENTS[dep]
            for k in range(n):
                sf = save_version(a, dep, "main", ".hip", comment=pool[min(k, len(pool) - 1)], user=_USERS[(k + i) % len(_USERS)])
                _fill(sf, rng.randint(2, 60))
            _backdate(a.scenefiles_path(dep, "main"), i)
        meta = Config.get_entity_metadata(a.path)
        meta["dept_status"] = status
        Config.set_entity_metadata(a.path, meta)
        _publish_some(a, status, rng, _USERS)
        if name in ("battleTank", "spaceMarine", "hangarBay"):
            _media_for_asset(a, rng)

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
                    status[dep] = "todo"
                    continue
                status[dep] = {6: "done", 5: "done", 4: "review", 1: "omit"}.get(n, "wip")
                pool = _COMMENTS[dep]
                for k in range(n):
                    sf = save_version(sh, dep, "main", ".hip", comment=pool[min(k, len(pool) - 1)], user=_USERS[(k + i) % len(_USERS)])
                    _fill(sf, rng.randint(2, 60))
                _backdate(sh.scenefiles_path(dep, "main"), i)
            meta = Config.get_entity_metadata(sh.path)
            meta["dept_status"] = status
            meta["frames"] = rng.randint(48, 160)
            Config.set_entity_metadata(sh.path, meta)
            _publish_some(sh, status, rng, _USERS)
            if sq == "sq0010" and shn in (10, 20):
                _media_for_shot(sh, rng)
    _derive_demo(p)
    return root


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "ESCALEDemo" / "ADEPT"
    out = build(target)
    print(f"Demo project ready: {out}")
