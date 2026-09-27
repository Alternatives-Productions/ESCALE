"""Tests for the configurable folder layout (escale.core.layout + config roles)."""

import pytest

from escale.core import layout
from escale.core.config import DEFAULT_FOLDERS, Config, folder_name, normalize_layout
from escale.core.entity import Asset, Shot
from escale.core.project import Project


def _project(tmp_path, cfg=None):
    return Project.create(tmp_path / "proj", "Adept", "ADP", config=cfg)


# -- roles ----------------------------------------------------------------------

def test_default_layout_names_every_role():
    lay = layout.default_layout()
    assert lay["folders"] == DEFAULT_FOLDERS
    assert lay["folder_hierarchy"][0] == "00_pipeline"
    assert "03_production" in lay["folder_hierarchy"]
    assert lay["production_subfolders"] == ["assets", "shots"]
    assert set(lay["entity_subfolders"]) >= {"scenefiles", "export", "textures"}


def test_folder_name_falls_back_to_default():
    assert folder_name({}, "scenefiles") == "scenefiles"
    assert folder_name({"folders": {"scenefiles": "work"}}, "scenefiles") == "work"
    with pytest.raises(KeyError):
        folder_name({}, "nope")


def test_normalize_puts_role_folders_in_the_lists():
    cfg = {"folders": {"production": "prod"}, "folder_hierarchy": ["extra"]}
    normalize_layout(cfg)
    assert cfg["folders"]["production"] == "prod"
    assert cfg["folders"]["pipeline"] == "00_pipeline"
    assert cfg["folder_hierarchy"][:2] == ["00_pipeline", "prod"]
    assert "extra" in cfg["folder_hierarchy"]
    assert cfg["production_subfolders"] == ["assets", "shots"]
    assert "scenefiles" in cfg["entity_subfolders"]


def test_validate_catches_bad_and_duplicate_names():
    lay = layout.default_layout()
    assert layout.validate(lay) == []
    lay["folders"]["export"] = "renders"          # same as another entity folder
    lay["folder_hierarchy"].append("bad/name")
    lay["pipeline_subfolders"] += ["hooks"]        # duplicate
    problems = layout.validate(lay)
    assert any("share the same name" in p for p in problems)
    assert any("bad/name" in p for p in problems)
    assert any("duplicate" in p for p in problems)


# -- a project with its own names -----------------------------------------------

def test_custom_layout_scaffolds_and_loads(tmp_path):
    cfg = Config.get_default_config()
    cfg["folders"].update({"pipeline": "pipe", "production": "work",
                           "assets": "ASSETS", "scenefiles": "scenes"})
    cfg["folder_hierarchy"] = ["pipe", "work", "docs"]
    cfg["pipeline_subfolders"] = ["hooks"]
    cfg["entity_subfolders"] = ["export", "scenes", "playblasts", "renders", "textures", "notes"]
    p = _project(tmp_path, cfg)
    assert (p.root / "pipe" / "project_config.yaml").is_file()
    assert (p.root / "docs").is_dir()
    assert (p.root / "work" / "ASSETS" / "character").is_dir()
    assert (p.root / "work" / "shots").is_dir()
    assert p.assets_root == p.root / "work" / "ASSETS"

    loaded = Project.load(p.root)                   # found without knowing the name
    assert loaded.folder("pipeline") == "pipe"
    a = Asset.create(loaded, "char", "hero")
    assert a.scenefiles_path("modeling", "main") == a.path / "scenes" / "modeling" / "main"
    assert (a.path / "notes").is_dir() and (a.path / "textures").is_dir()
    s = Shot.create(loaded, "sq0010", "sh0010")
    assert (s.path / "scenes").is_dir()
    assert not (s.path / "textures").exists()      # shots never get textures


def test_old_project_without_folders_key_still_loads(tmp_path):
    p = _project(tmp_path)
    cfg = Config.load(p.root)
    del cfg["folders"]
    Config.save(p.root, cfg)
    loaded = Project.load(p.root)
    assert loaded.folder("scenefiles") == "scenefiles"
    assert loaded.config["folders"] == DEFAULT_FOLDERS


# -- applying a layout to an existing project -----------------------------------

def test_apply_renames_role_folders_everywhere(tmp_path):
    p = _project(tmp_path)
    a = Asset.create(p, "char", "hero")
    a.create_task("modeling", "main")
    (a.scenefiles_path("modeling", "main") / "x.hip").write_text("")
    s = Shot.create(p, "sq0010", "sh0010")
    lay = layout.layout_of(p.config)
    lay["folders"].update({"production": "work", "scenefiles": "scenes",
                           "pipeline": "pipe"})
    report = layout.apply(p, lay)
    assert report == []
    assert (p.root / "work" / "assets" / "character" / "ADP_char_hero" / "scenes"
            / "modeling" / "main" / "x.hip").is_file()
    assert (p.root / "work" / "shots" / "sq0010" / "sq0010_sh0010" / "scenes").is_dir()
    assert not (p.root / "03_production").exists()
    assert (p.root / "pipe" / "project_config.yaml").is_file()
    reloaded = Project.load(p.root)
    assert reloaded.folder("scenefiles") == "scenes"
    assert "work" in reloaded.config["folder_hierarchy"]
    assert "03_production" not in reloaded.config["folder_hierarchy"]
    assert Asset.from_path(reloaded, a.path.parent / "ADP_char_hero").list_tasks("modeling") == ["main"]


def test_apply_adds_and_removes_free_folders(tmp_path):
    p = _project(tmp_path)
    a = Asset.create(p, "char", "hero")
    (p.root / "02_preproduction" / "storyboard.txt").write_text("")
    lay = layout.layout_of(p.config)
    lay["folder_hierarchy"] = [n for n in lay["folder_hierarchy"]
                               if n not in ("02_preproduction", "06_environment")] + ["07_archive"]
    lay["pipeline_subfolders"] = ["hooks", "macros"]
    lay["entity_subfolders"] = lay["entity_subfolders"] + ["notes"]
    report = layout.apply(p, lay)
    assert (p.root / "07_archive").is_dir()
    assert not (p.root / "06_environment").exists()            # empty -> removed
    assert (p.root / "02_preproduction").is_dir()               # not empty -> kept
    assert any("02_preproduction" in r and "not empty" in r for r in report)
    assert "02_preproduction" in p.config["folder_hierarchy"]  # and kept in the config
    assert (p.root / "00_pipeline" / "macros").is_dir()
    assert not (p.root / "00_pipeline" / "plugin").exists()
    assert (a.path / "notes").is_dir()


def test_apply_refuses_rename_onto_existing_folder(tmp_path):
    p = _project(tmp_path)
    (p.root / "work").mkdir()
    lay = layout.layout_of(p.config)
    lay["folders"]["production"] = "work"
    report = layout.apply(p, lay)
    assert report and "already exists" in report[0]
    assert p.folder("production") == "03_production"         # unchanged
    assert (p.root / "03_production").is_dir()


def test_apply_rejects_invalid_layout(tmp_path):
    p = _project(tmp_path)
    lay = layout.layout_of(p.config)
    lay["folders"]["assets"] = "shots"
    with pytest.raises(ValueError):
        layout.apply(p, lay)


def test_apply_renames_category_folder(tmp_path):
    p = _project(tmp_path)
    a = Asset.create(p, "char", "hero")
    lay = layout.layout_of(p.config)
    lay["asset_category_folders"]["char"] = "chars"
    assert layout.apply(p, lay) == []
    assert (p.root / "03_production" / "assets" / "chars" / "ADP_char_hero").is_dir()
    assert Project.load(p.root).list_assets()[0].display_category == "chars"


def test_templates_follow_the_project_folder_names(tmp_path):
    from escale.core import templates
    cfg = Config.get_default_config()
    cfg["folders"].update({"production": "work", "scenefiles": "scenes", "export": "out"})
    cfg["asset_category_folders"]["char"] = "chars"
    p = _project(tmp_path, cfg)
    tpls = templates.get_templates(p)
    assert tpls["assetFolder"]["template"] == "work/assets/$CATEGORY_FOLDER/$ENTITY"
    assert tpls["deptFolder"]["template"] == "$ENTITY_FOLDER/scenes/$DEPT/$TASK"
    assert tpls["export"]["template"].startswith("out/")
    assert templates.example_for(p, "assetFolder") == "work/assets/chars/ADP_char_battleTank"
    templates.set_template(p, "deptFolder", "$ENTITY_FOLDER/scenes/$DEPT/$TASK")
    assert "naming_templates" not in p.config          # the default is not an override
