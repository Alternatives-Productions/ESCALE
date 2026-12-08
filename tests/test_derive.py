"""DERIVE end to end: real USD publishes in a throwaway project, graphs
cooked and written, the files reopened and checked.

Skipped when USD (``pip install usd-core``) is not installed.
"""

from pathlib import Path

import pytest

pxr = pytest.importorskip("pxr")
from pxr import Sdf, Usd, UsdGeom  # noqa: E402

from escale.core.entity import Asset, Shot  # noqa: E402
from escale.core.project import Project  # noqa: E402
from escale.core.publish import list_publishes, publish, set_published  # noqa: E402
from escale.plugins.derive import paths, registry, session  # noqa: E402
from escale.plugins.derive.cook import Cooker  # noqa: E402
from escale.plugins.derive.errors import CookError  # noqa: E402
from escale.plugins.derive.graph import Graph  # noqa: E402
from escale.plugins.derive.scene import format_tree, prim_rows  # noqa: E402
from escale.plugins.derive.write import execute  # noqa: E402

HERO = "ADP_char_hero"


# -- a tiny production ----------------------------------------------------------

def _usd(path: Path, build) -> Path:
    layer = Sdf.Layer.CreateNew(str(path))
    stage = Usd.Stage.Open(layer)
    build(stage)
    layer.Save()
    return path


def _model(stage, root=HERO):
    UsdGeom.Xform.Define(stage, f"/{root}")
    UsdGeom.Xform.Define(stage, f"/{root}/geo")
    UsdGeom.Xform.Define(stage, f"/{root}/geo/render")
    UsdGeom.Mesh.Define(stage, f"/{root}/geo/render/body")
    stage.SetDefaultPrim(stage.GetPrimAtPath(f"/{root}"))


def _lookdev(stage):
    stage.OverridePrim(f"/{HERO}/geo/render/body").CreateAttribute(
        "primvars:lookdev", Sdf.ValueTypeNames.String).Set("skin")
    stage.DefinePrim(f"/{HERO}/mtl/skin", "Material")


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


@pytest.fixture
def hero(project, tmp_path):
    asset = Asset.create(project, "char", "hero")
    src = tmp_path / "src"
    src.mkdir()
    publish(asset, "usdModeling", [_usd(src / "hero_model.usd", _model)], comment="model")
    publish(asset, "usdLookdev", [_usd(src / "hero_lookdev.usd", _lookdev)], comment="lookdev")
    tex = asset.textures_path() / "v0002"
    tex.mkdir(parents=True)
    for name in ("ADP_char_hero_4K_DIFF_ACEScg.1001.tif", "ADP_char_hero_4K_DIFF_ACEScg.1002.tif",
                 "ADP_char_hero_2K_DIFF_ACEScg.1001.tif", "ADP_char_hero_4K_NRM_raw.1001.tif",
                 "ADP_char_hero_4K_ISO_eyes_raw.1001.tif", "ADP_char_villain_4K_AO_raw.1001.tif",
                 "notes.txt", "random.tif"):
        (tex / name).write_bytes(b"x")
    return asset


def _asset_graph(asset, write=True) -> Graph:
    g = Graph({"entity": paths.contract(asset.path, asset.project.root)})
    g.add_node("import_publish", "model", {"product": "usdModeling"})
    g.add_node("import_publish", "lookdev", {"product": "usdLookdev"})
    g.add_node("import_textures", "textures")
    g.add_node("asset_package", "package")
    g.connect("model", "package", "model")
    g.connect("lookdev", "package", "lookdev")
    g.connect("textures", "package", "textures")
    if write:
        g.add_node("write", "out", {"product": "usdAssetPackage", "comment": "first package"})
        g.connect("package", "out", "layer")
    return g


# -- textures in core -------------------------------------------------------------

def test_texture_array(hero):
    from escale.core.textures import texture_array

    arr = texture_array(hero)
    assert arr.version == "v0002"
    assert arr.tokens == ["DIFF", "NRM", "ISO_eyes"]        # convention order, masks last
    diff = arr["DIFF"]
    assert diff.resolution == "4K" and diff.udims == (1001, 1002)
    assert diff.pattern.name == "ADP_char_hero_4K_DIFF_ACEScg.<UDIM>.tif"
    assert diff.color_space == "ACEScg"
    assert any("villain" in w for w in arr.warnings)        # another asset's file: reported
    assert any("random.tif" in w for w in arr.warnings)
    assert texture_array(hero, resolution="2K")["DIFF"].resolution == "2K"
    low = texture_array(hero, resolution="2K")
    assert low["NRM"].resolution == "4K" and any("NRM: no 2K" in w for w in low.warnings)


def test_texture_name_parsing_variant_and_masks():
    from escale.core.naming import parse_texture_name

    p = parse_texture_name("ADP_char_hero_1A_2K_ISO_eyes_raw.1001.exr")
    assert (p["variant"], p["resolution"], p["texture_type"], p["color_space"],
            p["udim"], p["extension"]) == ("1A", "2K", "ISO_eyes", "raw", 1001, ".exr")
    assert parse_texture_name("ADP_env_dreadnought_2K_SPCR_raw.tif")["udim"] is None


# -- cooking ---------------------------------------------------------------------

def test_asset_package_composes(hero):
    cooker = Cooker(_asset_graph(hero, write=False), project=hero.project)
    stage = cooker.stage("package")
    root = stage.GetPrimAtPath(f"/{HERO}")
    assert root and Usd.ModelAPI(root).GetKind() == "component"
    assert stage.GetDefaultPrim().GetName() == HERO
    body = stage.GetPrimAtPath(f"/{HERO}/geo/render/body")
    assert body.GetAttribute("primvars:lookdev").Get() == "skin"     # lookdev over model
    tex = stage.GetPrimAtPath(f"/{HERO}/mtl/textures")
    diff = tex.GetAttribute("texture:DIFF")
    assert diff.Get().path.endswith("ADP_char_hero_4K_DIFF_ACEScg.<UDIM>.tif")
    assert diff.GetColorSpace() == "ACEScg"
    assert "ISO_eyes" in tex.GetCustomDataByKey("escale:textureTokens")
    assert any("no PUBLISH tag" in m.text for m in cooker.messages)  # fell back to latest
    rows = prim_rows(stage)
    assert [r.path for r in rows][:1] == [f"/{HERO}"]
    assert "[component]" in format_tree(rows)


def test_import_prefers_the_publish_tag(hero, tmp_path):
    publish(hero, "usdModeling", [_usd(tmp_path / "src" / "hero_model.usd", _model)],
            comment="second")
    first = list_publishes(hero, "usdModeling")[0]
    set_published(hero, "usdModeling", first.version, True)
    cooker = Cooker(_asset_graph(hero, write=False), project=hero.project)
    assert cooker.cook("model").file.name.endswith("_v001.usd")      # tagged, not latest
    g = _asset_graph(hero, write=False)
    g.node("model").params["version"] = "latest"
    assert Cooker(g, project=hero.project).cook("model").file.name.endswith("_v002.usd")


def test_import_textures_reads_the_tagged_set(hero):
    """The texture set tagged PUBLISH on the Export page is the one lookdev
    gets, whatever newer set is still being painted; with no tag, the latest
    (and the node says so)."""
    from escale.core import textures

    newer = hero.textures_path() / "v0003"
    newer.mkdir()
    (newer / "ADP_char_hero_4K_DIFF_ACEScg.1001.tif").write_bytes(b"x")
    g = _asset_graph(hero, write=False)
    cooker = Cooker(g, project=hero.project)
    assert cooker.cook("textures").sources[0]["textures"] == "v0003"
    assert any("no PUBLISH tag on a texture set" in m.text for m in cooker.messages)

    textures.set_published(hero, 2)
    cooker = Cooker(_asset_graph(hero, write=False), project=hero.project)
    assert cooker.cook("textures").sources[0]["textures"] == "v0002"
    assert not any("texture set" in m.text for m in cooker.messages)
    g = _asset_graph(hero, write=False)
    g.nodes["textures"].params["version"] = "latest"
    assert Cooker(g, project=hero.project).cook("textures").sources[0]["textures"] == "v0003"


def test_errors_name_their_node(hero):
    g = _asset_graph(hero, write=False)
    g.node("model").params["product"] = "usdNothing"
    with pytest.raises(CookError) as exc:
        Cooker(g, project=hero.project).cook("package")
    assert exc.value.node == "model" and "no publish of usdNothing" in str(exc.value)
    g = _asset_graph(hero, write=False)
    g.disconnect("model", "package", "model")
    with pytest.raises(CookError, match="'Model' is not connected"):
        Cooker(g, project=hero.project).cook("package")


def test_prim_nodes(hero):
    g = _asset_graph(hero, write=False)
    g.add_node("edit_prim", "edit", {"path": f"/{HERO}/geo/render", "purpose": "render"})
    g.add_node("create_prim", "proxy", {"path": f"/{HERO}/geo/proxy", "purpose": "proxy"})
    g.add_node("move_prim", "move", {"path": f"/{HERO}", "to": "/ADP_char_hero2"})
    g.connect("package", "edit", "stage")
    g.connect("edit", "proxy", "stage")
    g.connect("proxy", "move", "stage")
    cooker = Cooker(g, project=hero.project)
    stage = cooker.stage("proxy")
    assert UsdGeom.Imageable(stage.GetPrimAtPath(f"/{HERO}/geo/render")).GetPurposeAttr().Get() \
        == "render"
    assert UsdGeom.Imageable(stage.GetPrimAtPath(f"/{HERO}/geo/proxy")).GetPurposeAttr().Get() \
        == "proxy"
    moved = cooker.stage("move")
    assert not moved.GetPrimAtPath(f"/{HERO}").IsActive()
    new = moved.GetPrimAtPath("/ADP_char_hero2")
    assert new.IsActive() and new.GetPrimAtPath("geo/render/body")
    assert moved.GetDefaultPrim().GetName() == "ADP_char_hero2"
    # the imported publish itself was never modified
    model = Sdf.Layer.FindOrOpen(str(cooker.values["model"].file))
    assert not model.dirty


# -- writing ---------------------------------------------------------------------

def test_write_publishes_a_relative_package(hero):
    g = _asset_graph(hero)
    results = execute(Cooker(g, project=hero.project), user="ann")
    (res,) = results
    assert res.version.text == "v01.001" and res.product == "usdAssetPackage"
    main, sidecar = res.files
    assert main.name == f"{HERO}_usdAssetPackage_v001.usd"
    assert sidecar.name == f"{HERO}_usdAssetPackage_textures_v001.usd"   # the Texture Array
    layer = Sdf.Layer.FindOrOpen(str(main))
    subs = list(layer.subLayerPaths)
    assert all(s.startswith(("./", "../")) for s in subs), subs       # relative, no drive
    assert "./" + sidecar.name in subs
    assert layer.customLayerData["escaleName"] == HERO
    assert any("usdModeling v01.001" in s for s in layer.customLayerData["escaleSources"])
    tex = Sdf.Layer.FindOrOpen(str(sidecar))
    diff = tex.GetAttributeAtPath(f"/{HERO}/mtl/textures.texture:DIFF").default.path
    assert diff.startswith("../") and diff.endswith(".<UDIM>.tif")
    stage = Usd.Stage.Open(str(main))
    assert stage.GetPrimAtPath(f"/{HERO}/geo/render/body")
    assert UsdGeom.GetStageUpAxis(stage) == "Y"
    info = list_publishes(hero, "usdAssetPackage")[0]
    assert info.comment == "first package" and info.user == "ann"
    # the package is the publish's main file: the one dragged into Houdini
    assert info.main == main and info.main_files == [main]
    # a second run is the next minor
    assert execute(Cooker(_asset_graph(hero), project=hero.project))[0].version.text == "v01.002"


def test_package_survives_a_moved_project(hero, tmp_path):
    execute(Cooker(_asset_graph(hero), project=hero.project))
    moved = tmp_path / "elsewhere"
    hero.project.root.rename(moved)                    # another machine, another drive
    pkg = next(moved.rglob(f"{HERO}_usdAssetPackage_v001.usd"))
    stage = Usd.Stage.Open(str(pkg))
    assert stage.GetPrimAtPath(f"/{HERO}/geo/render/body")
    assert stage.GetPrimAtPath(f"/{HERO}/mtl/textures")


def test_dry_run_and_file_mode(hero, tmp_path):
    g = _asset_graph(hero)
    (res,) = execute(Cooker(g, project=hero.project), dry_run=True)
    assert not res.files[0].exists() and list_publishes(hero, "usdAssetPackage") == []
    g.node("out").params.update({"mode": "file", "file": str(tmp_path / "out" / "hero.usda")})
    execute(Cooker(g, project=hero.project))
    assert (tmp_path / "out" / "hero.usda").exists()
    assert (tmp_path / "out" / "hero_textures.usda").exists()
    # file mode replaces what is there: no Overwrite switch any more, and an
    # older graph that still stores one opens without a warning
    g.node("out").params["overwrite"] = False
    cooker = Cooker(g, project=hero.project)
    execute(cooker)
    assert not [m for m in cooker.messages if m.level == "warning" and m.node == "out"]


def test_shot_package_with_animation_and_abc(hero, project, tmp_path):
    shot = Shot.create(project, "sq0010", "sh0010")
    execute(Cooker(_asset_graph(hero), project=project))
    src = tmp_path / "src"

    def anim(stage):
        UsdGeom.Mesh.Define(stage, f"/{HERO}/geo/render/body").CreatePointsAttr().Set(
            [(0, 1, 0)], 1001)
    publish(shot, "usdLayerLighting", [_usd(src / "light.usd",
                                            lambda s: s.DefinePrim("/lights/key", "Xform"))])
    from escale.core.publish import create_product
    create_product(shot, "usdAnimationHero")
    publish(shot, "usdAnimationHero", [_usd(src / "anim.usd", anim)])
    create_product(shot, "abcAnimationVillain")
    (src / "villain.abc").write_bytes(b"not really alembic")
    publish(shot, "abcAnimationVillain", [src / "villain.abc"])

    asset_ref = paths.contract(hero.path, project.root)
    g = Graph({"entity": paths.contract(shot.path, project.root)})
    g.add_node("import_publish", "pkg", {"product": "usdAssetPackage", "entity": asset_ref})
    g.add_node("import_publish", "anim", {"product": "usdAnimationHero"})
    g.add_node("import_publish", "abc", {"product": "abcAnimationVillain"})
    g.add_node("import_publish", "light", {"product": "usdLayerLighting"})
    g.add_node("asset_animation_package", "hero_anim", {"name": "hero"})
    g.add_node("asset_animation_package", "villain_anim",
               {"name": "villain", "source_prim": "/villain_GRP"})
    g.add_node("shot_package", "shot")
    g.add_node("write", "out", {"product": "usdShotPackage"})
    for a, b, port in (("pkg", "hero_anim", "package"), ("anim", "hero_anim", "animation"),
                       ("pkg", "villain_anim", "package"), ("abc", "villain_anim", "animation"),
                       ("light", "shot", "lighting"), ("hero_anim", "shot", "assets"),
                       ("villain_anim", "shot", "assets"), ("shot", "out", "layer")):
        g.connect(a, b, port)
    cooker = Cooker(g, project=project)
    stage = cooker.stage("shot")
    body = stage.GetPrimAtPath(f"/assets/hero/geo/render/body")
    assert body.GetAttribute("points").Get(1001)[0][1] == 1          # animation won
    assert stage.GetPrimAtPath("/lights/key")
    assert cooker.values["abc"].opaque
    assert any("Alembic" in m.text for m in cooker.messages)
    (res,) = execute(cooker)
    main = res.files[0]
    text = Path(main).read_text()
    assert "@../../usdLayerLighting/" in text and '"assets"' in text, text
    # the anim packages nothing writes are saved next to the shot package
    names = sorted(Path(f).name for f in res.files)
    assert any("_hero_anim_" in n for n in names) and any("_villain_anim_" in n for n in names)
    villain = Sdf.Layer.FindOrOpen(str(next(f for f in res.files if "_villain_anim_" in str(f))))
    refs = villain.GetPrimAtPath(f"/{HERO}").referenceList.prependedItems
    assert refs[0].assetPath.endswith(".abc") and refs[0].primPath == "/villain_GRP"
    assert refs[0].assetPath.startswith("../")


def test_alembic_needs_a_source_prim(hero, project, tmp_path):
    shot = Shot.create(project, "sq0010", "sh0020")
    execute(Cooker(_asset_graph(hero), project=project))
    from escale.core.publish import create_product
    create_product(shot, "abcAnimationHero")
    (tmp_path / "a.abc").write_bytes(b"x")
    publish(shot, "abcAnimationHero", [tmp_path / "a.abc"])
    g = Graph({"entity": paths.contract(shot.path, project.root)})
    g.add_node("import_publish", "pkg", {"product": "usdAssetPackage",
                                         "entity": paths.contract(hero.path, project.root)})
    g.add_node("import_publish", "abc", {"product": "abcAnimationHero"})
    g.add_node("asset_animation_package", "anim")
    g.connect("pkg", "anim", "package")
    g.connect("abc", "anim", "animation")
    with pytest.raises(CookError, match="source prim"):
        Cooker(g, project=project).cook("anim")


def test_graph_file_round_trip(hero):
    g = _asset_graph(hero)
    path = hero.path / "derive" / "hero.derive"
    g.save(path)
    again = Graph.load(path)
    cooker = Cooker(again)                          # project + entity found from the file
    assert cooker.project.root == hero.project.root
    assert cooker.entity.full_name == HERO
    stage = cooker.stage("package")        # keep the stage: a prim dies with it
    assert stage.GetPrimAtPath(f"/{HERO}")


def test_cli(hero, capsys):
    from escale.plugins.derive.__main__ import main

    path = _asset_graph(hero).save(hero.path / "derive" / "hero.derive")
    assert main(["nodes"]) == 0
    assert "asset_package" in capsys.readouterr().out
    assert main(["cook", str(path), "--node", "package"]) == 0
    out = capsys.readouterr().out
    assert "scene graph at package" in out and "texture" in out.lower()
    assert main(["write", str(path), "--dry-run"]) == 0
    assert "usdAssetPackage v01.001 (dry run)" in capsys.readouterr().out
    assert main(["cook", str(hero.path / "nope.derive")]) == 1


# -- the page's session (Qt-free) ----------------------------------------------------

def test_session_new_graph_report_and_layer_stack(hero):
    from escale.plugins.derive import session

    g = session.new_graph(hero.project, hero, "asset")
    assert g.path == hero.path / session.GRAPH_FOLDER / f"{HERO}.derive"
    again = session.new_graph(hero.project, hero, "empty")      # never overwrites
    assert again.path.name == f"{HERO}_2.derive" and not again.nodes
    assert session.list_graphs(hero) == [g.path, again.path]
    assert session.templates_for(hero) == ["asset", "empty"]

    report = session.cook_graph(g, project=hero.project)
    assert report.ok
    # the fixture's texture folder holds a misnamed file: a warning, not an error
    assert report.status("textures") == "warning"
    assert {report.status(n) for n in g.nodes if n != "textures"} == {"ok"}
    assert session.summary(g, "package") == "model + lookdev + textures"
    assert session.summary(g, "model") == "usdModeling · publish"
    assert session.summary(g, "out") == "usdAssetPackage · minor"
    rows = session.layer_stack(report, "package")
    labels = [r.label for r in rows]
    assert labels[0] == "package"                               # the node's own layer
    assert any(lb.startswith("lookdev · usdLookdev v01.001") for lb in labels)
    assert any(lb.startswith("model · usdModeling v01.001") for lb in labels)
    assert all(r.depth == 1 for r in rows[1:]) and rows[0].detail == "in memory"
    out = session.layer_stack(report, "out")
    assert out[0].label == "out · will be usdAssetPackage v01.001"
    assert out[0].detail.startswith("$ESCALE_PROJECT/")


def test_cook_report_blocks_downstream_of_an_error(hero):
    from escale.plugins.derive import session

    g = _asset_graph(hero)
    g.node("lookdev").params["version"] = "v09.001"
    report = session.cook_graph(g, project=hero.project)
    assert set(report.errors) == {"lookdev"} and "v09.001" in report.errors["lookdev"]
    assert report.blocked == {"package": "lookdev", "out": "lookdev"}
    assert report.status("model") == "ok" and report.status("out") == "blocked"
    assert report.value("model") is not None and report.value("package") is None
    assert report.headline().startswith("lookdev: ")
    bad = session.cook_graph(Graph({"entity": "$ESCALE_PROJECT/nowhere"}), project=hero.project)
    assert "" in bad.errors and bad.cooker is None


def test_history_and_link_order(hero):
    from escale.plugins.derive import session

    g = Graph()
    g.add_node("import_file", "a", {"file": "/a.usd"})
    g.add_node("import_file", "b", {"file": "/b.usd"})
    g.add_node("sublayer", "stack")
    h = session.History(g)
    g.connect("a", "stack", "layers")
    g.connect("b", "stack", "layers")
    assert h.record(g) and not h.record(g)                     # nothing changed: no step
    g.move_link("b", "stack", "layers", -1)                     # b becomes the strongest
    assert g.inputs_of("stack")["layers"] == ["b", "a"]
    g.move_link("b", "stack", "layers", -1)                     # already first: no-op
    assert h.record(g)
    g = h.undo(g)
    assert g.inputs_of("stack")["layers"] == ["a", "b"]
    g = h.undo(g)
    assert g.links == [] and not h.can_undo()
    g = h.redo(h.redo(g))
    assert g.inputs_of("stack")["layers"] == ["b", "a"] and not h.can_redo()


def test_shot_template(project):
    from escale.plugins.derive import session

    shot = Shot.create(project, "sq0010", "sh0010")
    assert session.templates_for(shot) == ["shot", "empty"]
    g = session.new_graph(project, shot, "shot")
    report = session.cook_graph(g, project=project)
    # nothing published yet: the imports say so, the package waits on them
    assert set(report.errors) == {"lighting", "layout", "camera"}
    assert "has no publish of usdLayerLighting" in report.errors["lighting"]
    assert report.status("out") == "blocked"


def test_tab_search_matches_like_houdini():
    from escale.plugins.derive import session

    def labels(q):
        return [t.label for t in session.search_types(q)]

    assert len(labels("")) == len(labels("  ")) >= 13           # empty: every node
    assert labels("ip")[0] == "Import publish"                  # initials
    assert labels("imp pub") == ["Import publish"]              # word starts, in order
    assert labels("import") == ["Import file", "Import publish", "Import textures"]
    assert labels("pub") == ["Import publish"]
    assert labels("w")[0] == "Write"
    assert labels("ep")[0] == "Edit prim"
    assert labels("prim")[:3] == ["Create prim", "Edit prim", "Move prim"]
    assert labels("xyz") == []


# -- pickers, versions and dropped files (session) -----------------------------------

def test_import_versions_and_resolve(hero, tmp_path):
    publish(hero, "usdModeling", [_usd(tmp_path / "src" / "hero_model.usd", _model)],
            comment="second")
    infos = session.import_versions(hero, "usdModeling")
    assert [i.version.text for i in infos] == ["v01.002", "v01.001"]     # newest first
    assert session.resolve_version(infos, "publish").version.text == "v01.002"  # no tag: latest
    set_published(hero, "usdModeling", infos[1].version, True)
    infos = session.import_versions(hero, "usdModeling")
    assert session.resolve_version(infos, "publish").version.text == "v01.001"
    assert session.resolve_version(infos, "latest").version.text == "v01.002"
    assert session.resolve_version(infos, "v01.002").version.text == "v01.002"
    assert session.resolve_version(infos, "v09.001") is None
    assert session.import_versions(hero, "") == []
    # the node card shows what publish resolved to
    g = _asset_graph(hero)
    report = session.cook_graph(g, project=hero.project)
    assert session.summary(g, "model", report) == "usdModeling v01.001 · publish"
    assert session.summary(g, "out", report) == "usdAssetPackage · v01.001"


def test_product_rows_for_import_and_write(hero, project):
    rows = session.product_rows(hero)
    assert [r.name for r in rows] == ["usdLookdev", "usdModeling"]
    assert rows[1].latest.version.text == "v01.001" and rows[1].tagged is None
    write = session.product_rows(hero, for_write=True)
    assert write[0].name == "usdAssetPackage"                  # the default comes first
    assert write[0].next_version.text == "v01.001"
    assert all(r.name.startswith("usd") for r in write)
    model = next(r for r in write if r.name == "usdModeling")
    assert model.next_version.text == "v01.002"
    shot = Shot.create(project, "sq0010", "sh0010")
    ents = session.browse_entities(project, shot)
    assert ents[0] is shot and HERO in [e.full_name for e in ents]
    assert session.node_entity(project, shot, "") is shot
    assert session.node_entity(project, shot, paths.contract(hero.path, project.root)).full_name == HERO
    assert session.node_entity(project, shot, "$ESCALE_PROJECT/nowhere") is None


def test_write_product_defaults_to_the_package(hero, project):
    g = _asset_graph(hero)
    del g.node("out").params["product"]
    cooker = Cooker(g, project=hero.project)
    cooker.cook("out")
    assert cooker.plans["out"].product == "usdAssetPackage"
    shot = Shot.create(project, "sq0010", "sh0010")
    assert session.default_write_product(shot) == "usdShotPackage"


def test_dropped_files_become_import_nodes(hero, project, tmp_path):
    shot = Shot.create(project, "sq0010", "sh0010")
    model = list_publishes(hero, "usdModeling")[0].files[0]
    loose = _usd(tmp_path / "src" / "my set.v2.usda", _model)
    junk = tmp_path / "src" / "notes.txt"
    junk.write_text("x")
    assert session.publish_at(project, loose) is None
    ent, product, info = session.publish_at(project, model)
    assert ent.full_name == HERO and product == "usdModeling" and info.version.text == "v01.001"
    specs, skipped = session.drop_specs(project, shot, [model, loose, junk])
    assert skipped == ["notes.txt"]
    assert specs[0] == ("import_publish", "usdModeling",
                        {"product": "usdModeling", "version": "v01.001",
                         "entity": paths.contract(hero.path, project.root)})
    assert specs[1][0] == "import_file" and specs[1][1] == "my_set"
    assert specs[1][2]["file"] == loose.as_posix()                      # outside the project
    # dropped on its own asset's graph: no entity parameter
    (spec,), _ = session.drop_specs(project, hero, [model])
    assert "entity" not in spec[2]


# -- prim fields, sublayer files, scene graph details -----------------------------------

def test_sublayer_reads_files_like_houdini(hero, tmp_path):
    model = list_publishes(hero, "usdModeling")[0].files[0]
    look = list_publishes(hero, "usdLookdev")[0].files[0]
    g = Graph({"entity": paths.contract(hero.path, hero.project.root)})
    g.add_node("sublayer", "stack", {"files": [paths.contract(look, hero.project.root)]})
    report = session.cook_graph(g, project=hero.project)
    assert report.ok and session.summary(g, "stack") == "1 file, first wins"
    g.add_node("import_publish", "model", {"product": "usdModeling"})
    g.connect("model", "stack", "layers")
    cooker = Cooker(g, project=hero.project)
    layer = cooker.cook("stack").layer
    assert [Path(p).name for p in layer.subLayerPaths] == [look.name, model.name]
    g.node("stack").params["order"] = "inputs over files"
    layer = Cooker(g, project=hero.project).cook("stack").layer
    assert [Path(p).name for p in layer.subLayerPaths] == [model.name, look.name]
    stage = Cooker(g, project=hero.project).stage("stack")       # keep it: prims die with it
    assert stage.GetPrimAtPath(f"/{HERO}/mtl/skin")
    empty = Graph({"entity": paths.contract(hero.path, hero.project.root)})
    empty.add_node("sublayer", "stack")
    with pytest.raises(CookError, match="nothing to stack"):
        Cooker(empty, project=hero.project).cook("stack")
    empty.node("stack").params["files"] = [str(tmp_path / "missing.usd")]
    with pytest.raises(CookError, match="no such file"):
        Cooker(empty, project=hero.project).cook("stack")


def test_failed_prim_node_still_shows_its_input(hero):
    g = _asset_graph(hero, write=False)
    g.add_node("edit_prim", "edit")
    g.connect("package", "edit", "stage")
    report = session.cook_graph(g, project=hero.project)
    assert "Pick lists the prims" in report.errors["edit"]
    src, value = session.input_value(report, g, "edit")
    assert src == "package" and value is not None
    rows, why = session.prim_choices(report, g, "edit", "stage")
    assert f"/{HERO}/geo/render" in [r.path for r in rows] and not why
    g.add_node("edit_prim", "loose")
    assert session.prim_choices(report, g, "loose", "stage") == (None, "nothing is wired into it yet")
    assert registry.get("edit_prim").param("path").kind == "prim"


def test_prim_details_like_solaris(hero):
    from pxr import UsdShade

    from escale.plugins.derive.scene import format_details, prim_details

    stage = Usd.Stage.CreateInMemory()
    mesh = UsdGeom.Mesh.Define(stage, f"/{HERO}/geo/render/body")
    mesh.CreatePointsAttr([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1)])
    UsdGeom.PrimvarsAPI(mesh).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray,
                                            UsdGeom.Tokens.faceVarying).Set([(0, 0), (1, 1)])
    mesh.GetPrim().CreateAttribute("wobble", Sdf.ValueTypeNames.Float).Set(1.0, 1001)
    mesh.GetPrim().GetAttribute("wobble").Set(2.0, 1010)
    mat = UsdShade.Material.Define(stage, f"/{HERO}/mtl/skin")
    UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(mat)
    d = prim_details(stage, f"/{HERO}/geo/render/body")
    meta = dict(d.meta)
    assert meta["Type"] == "Mesh" and meta["API schemas"] == "MaterialBindingAPI"
    rows = {r.name: r for r in d.props}
    assert rows["points"].value.startswith("[5] (0, 0, 0), (1, 0, 0)") and rows["points"].authored
    assert rows["primvars:st"].group == "primvar" and rows["primvars:st"].info == "faceVarying"
    assert "animated · 2 samples 1001–1010" in rows["wobble"].info
    assert rows["material:binding"].value == f"/{HERO}/mtl/skin"
    assert not rows["doubleSided"].authored                    # the schema's fallback
    groups = [r.group for r in d.props]
    assert groups == sorted(groups, key=["attribute", "primvar", "relationship"].index)
    assert prim_details(stage, "/nothing") is None
    assert "primvars:st" in format_details(d)


# -- Houdini-like nodes: reference file, merge, move onto existing, stage manager ---------

def test_reference_reads_a_file(hero):
    model = list_publishes(hero, "usdModeling")[0].files[0]
    g = Graph({"entity": paths.contract(hero.path, hero.project.root)})
    g.add_node("reference", "ref", {"file": paths.contract(model, hero.project.root),
                                    "prim": "/set/hero"})
    stage = Cooker(g, project=hero.project).stage("ref")
    assert stage.GetPrimAtPath("/set/hero/geo/render/body")
    assert session.summary(g, "ref") == f"reference {model.name} at /set/hero"
    g.node("ref").params["file"] = ""
    with pytest.raises(CookError, match="nothing to bring in"):
        Cooker(g, project=hero.project).cook("ref")


def test_move_onto_an_existing_prim(hero):
    g = _asset_graph(hero, write=False)
    g.add_node("move_prim", "mv", {"path": f"/{HERO}/geo/render/body", "to": f"/{HERO}/geo"})
    g.connect("package", "mv", "stage")
    stage = Cooker(g, project=hero.project).stage("mv")
    assert stage.GetPrimAtPath(f"/{HERO}/geo/body").GetTypeName() == "Mesh"     # inside
    assert not stage.GetPrimAtPath(f"/{HERO}/geo/render/body").IsActive()
    g.node("mv").params.update({"to": f"/{HERO}/mtl", "exists": "merge"})
    stage = Cooker(g, project=hero.project).stage("mv")
    mtl = stage.GetPrimAtPath(f"/{HERO}/mtl")
    assert mtl.GetTypeName() == "Scope" and mtl.GetChild("skin")      # its own opinions win
    g.node("mv").params.update({"path": f"/{HERO}/geo/render", "to": f"/{HERO}/geo"})
    with pytest.raises(CookError, match="holds it"):
        Cooker(g, project=hero.project).cook("mv")


def test_create_from_nothing_then_merge(hero):
    g = _asset_graph(hero, write=False)
    g.add_node("create_prim", "lights", {"path": "/lights/key"})
    g.add_node("merge", "all")
    g.connect("package", "all", "layers")
    g.connect("lights", "all", "layers")
    assert registry.get("create_prim").standalone and not registry.get("edit_prim").standalone
    cooker = Cooker(g, project=hero.project)
    stage = cooker.stage("all")
    assert stage.GetPrimAtPath("/lights/key") and stage.GetPrimAtPath(f"/{HERO}/geo/render/body")
    assert len(cooker.cook("all").layer.subLayerPaths) == 2
    g.node("all").params["style"] = "flatten"
    cooker = Cooker(g, project=hero.project)
    flat = cooker.cook("all").layer
    stage = cooker.stage("all")
    assert not flat.subLayerPaths and stage.GetPrimAtPath("/lights/key") \
        and stage.GetPrimAtPath(f"/{HERO}/geo/render/body")
    assert session.summary(g, "all") == "2 inputs · flatten"


def test_stage_manager_edits(hero):
    g = _asset_graph(hero, write=False)
    g.add_node("stage_manager", "sm", {"edits": [
        {"op": "rename", "path": f"/{HERO}/geo/render", "to": "hi"},
        {"op": "remove", "path": f"/{HERO}/mtl"},
        {"op": "create", "path": f"/{HERO}/fx/smoke", "type": "Scope"},
        {"op": "move", "path": f"/{HERO}/fx", "to": "/"}]})
    g.connect("package", "sm", "stage")
    stage = Cooker(g, project=hero.project).stage("sm")
    assert stage.GetPrimAtPath(f"/{HERO}/geo/hi/body")
    assert not stage.GetPrimAtPath(f"/{HERO}/geo/render").IsActive()
    assert not stage.GetPrimAtPath(f"/{HERO}/mtl").IsActive()
    assert stage.GetPrimAtPath("/fx/smoke").GetTypeName() == "Scope"
    assert session.summary(g, "sm") == "4 edits"
    rows, note = session.node_prims(session.cook_graph(g, project=hero.project), g, "sm")
    assert "/fx/smoke" in [r.path for r in rows] and not note
    g.node("sm").params["edits"].append({"op": "rename", "path": "/fx", "to": "9bad"})
    with pytest.raises(CookError, match="edit 5"):
        Cooker(g, project=hero.project).cook("sm")
    alone = Graph()
    alone.add_node("stage_manager", "sm", {"edits": [{"op": "create", "path": "/a/b"}]})
    stage = Cooker(alone).stage("sm")                                 # from nothing
    assert stage.GetPrimAtPath("/a/b")
