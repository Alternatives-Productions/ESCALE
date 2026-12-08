"""AZOTH and the project's own rules (catalog/azoth ``pipeline.py``, with
``core/convention_text.py`` and ``core/name_check.py``): the naming
convention of the project the scene is in, read from ESCALE when ESCALE can
be reached, THE PROTOCOL's shipped note when it cannot. No Houdini, no
network."""

import importlib.util
import os
import subprocess
import sys

import pytest

from escale.core import convention, convention_doc, convention_html, convention_text, name_check
from escale.core.entity import Asset, Shot
from escale.core.plugin_store import repo_catalog
from escale.core.project import Project
from escale.core.versioning import save_version

PLUGIN = repo_catalog() / "azoth"
sys.path.insert(0, str(PLUGIN / "houdini" / "python"))

from escale_azoth import agent as agent_mod  # noqa: E402
from escale_azoth import app, pipeline, tools  # noqa: E402
from escale_azoth import settings as settings_mod  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv(settings_mod.ENV_HOME, str(tmp_path / "azoth_home"))
    pipeline.forget()
    yield
    pipeline.forget()


@pytest.fixture
def project(tmp_path):
    return Project.create(tmp_path / "ADEPT", "ADEPT", "ADP")


@pytest.fixture
def scene(project):
    """A scene file of an asset of the project, and where it is."""
    hero = Asset.create(project, "char", "hero")
    hero.create_department("modeling")
    path = save_version(hero, "modeling", "main", ".hip")
    return {"file": str(path), "project": ""}


@pytest.fixture
def no_escale(monkeypatch):
    """ESCALE's code cannot be reached from this Houdini."""
    def gone():
        raise ImportError("No module named 'escale'")

    monkeypatch.setattr(pipeline, "_load", gone)
    for name in pipeline.ENV_ROOTS:
        monkeypatch.delenv(name, raising=False)
    pipeline.forget()


# -- ESCALE's side: the page as text, a name checked ---------------------------------------

def test_the_three_readers_draw_every_kind_of_block(project):
    """One document, three readers (the web page, the app page, the text):
    a kind of block added to the document must be drawn by all three."""
    doc = convention_doc.build(project)
    kinds = {kind for chapter in doc["chapters"] for kind, _value in chapter["blocks"]}
    assert kinds == set(convention_text.BLOCKS)
    for chapter in doc["chapters"]:
        for kind, value in chapter["blocks"]:
            assert convention_text.block_text(kind, value).strip(), (chapter["id"], kind)
            assert convention_html._block(kind, value).strip(), (chapter["id"], kind)
    section = (repo_catalog().parent / "escale" / "gui" / "convention_section.py").read_text()
    for kind in kinds:
        assert f'if kind == "{kind}":' in section, kind


def test_the_page_as_text(project):
    doc = convention_doc.build(project)
    short = convention_text.short(doc)
    assert short.startswith("Project ADEPT (ADP): THE PROTOCOL's rules, unchanged.")
    assert "- Scene file: `entityName_department_task_vMM.mmm.ext`" in short
    assert len(short.splitlines()) == 1 + len(doc["glance"])
    assert convention_text.find_chapter(doc, "textures")[1]["id"] == "textures"
    assert convention_text.find_chapter(doc, "7")[1]["id"] == "textures"
    assert convention_text.find_chapter(doc, "asset folder")[1]["id"] == "assetfolder"
    assert convention_text.find_chapter(doc, "status")[1]["id"] == "statuses"
    assert convention_text.find_chapter(doc, "nothing like it") == (0, None)
    number, chapter = convention_text.find_chapter(doc, "root")
    text = convention_text.chapter_text(chapter, number)
    assert text.startswith("## 13 Project root") and "  - `character/` - the `char` assets" in text
    whole = convention_text.for_project(project)
    for title in [c["title"] for c in doc["chapters"]] + ["At a glance", "Changing the convention"]:
        assert f" {title}\n" in whole or f"## {title}\n" in whole, title
    assert "| Status | Meaning | Counts for |" in whole and "Rule - Scene file (can be changed):" in whole


def test_a_name_is_checked_by_the_convention_itself(project):
    assert name_check.read(project, "ADP_char_hero")["kind"] == "asset"
    assert name_check.read(project, "sq0010_sh0020")["reads"] == {"sequence": "sq0010",
                                                                 "shot": "sh0020"}
    assert name_check.read(project, "sq0010")["kind"] == "sequence"
    scene = name_check.read(project, "ADP_char_hero_modeling_main_v01.003.hip")
    assert scene["valid"] and scene["kind"] == "scene"
    assert scene["reads"] == {"entity": "ADP_char_hero", "department": "modeling", "task": "main",
                              "version": "v01.003", "extension": ".hip", "software": "Houdini"}
    texture = name_check.read(project, "ADP_char_hero_4K_DIFF_ACEScg.1001.tif")
    assert texture["kind"] == "texture" and texture["reads"]["texture_type"] == "DIFF"

    wrong = name_check.read(project, "hero_final.hip")
    assert not wrong["valid"] and set(wrong["why"]) == set(name_check.KINDS)
    assert "expected" in wrong["why"]["scene"]
    assert "not a category" in name_check.read(project, "ADP_veh_tank")["why"]["asset"] \
        or "category" in name_check.read(project, "ADP_veh_tank")["why"]["asset"]
    only = name_check.read(project, "ADP_char_hero", kind="shot")
    assert not only["valid"] and list(only["why"]) == ["shot"]
    assert "is a valid asset name here" in name_check.report(project, "ADP_char_hero")
    assert "- not an asset name:" in name_check.report(project, "hello")

    # a project that changed its scene pattern: its own names, and the older
    # ones still read but said to be written differently today
    convention.save(project, {"scene": {"template": "$ENTITY-$TASK"}})
    project = Project.load(project.root)
    assert name_check.read(project, "ADP_char_hero-main_v01.003.hip")["valid"]
    older = name_check.read(project, "ADP_char_hero_modeling_main_v01.003.hip")
    assert older["valid"] and older["reads"]["written today as"] == \
        "ADP_char_hero-main_v01.003.hip"
    # no project: THE PROTOCOL's rules
    assert name_check.read(None, "XYZ_prop_gun")["kind"] == "asset"


# -- AZOTH with ESCALE in reach -------------------------------------------------------------

def test_azoth_gets_the_rules_of_the_scenes_project(project, scene):
    convention.save(project, {"scene": {"template": "$ENTITY-$TASK"}})
    block = pipeline.block(scene)
    assert block.startswith("# The names of this project (read from ESCALE")
    assert "Project ADEPT (ADP): THE PROTOCOL's rules, with its own for: Scene file." in block
    assert "- Scene file: `entityName-task_vMM.mmm.ext`" in block        # its own pattern
    assert "escale_convention" in block and "escale_check_name" in block

    listed = pipeline.convention_tool({}, place=scene)
    assert "entityName-task_vMM.mmm.ext" in listed and "- 07 textures - Textures" in listed
    chapter = pipeline.convention_tool({"chapter": "scenes"}, place=scene)
    assert "## 04 Scene files" in chapter and "entityName-task_vMM.mmm.ext" in chapter
    assert "Project ADEPT" in chapter
    folders = pipeline.convention_tool({"chapter": "assetfolder"}, place=scene)
    assert "03_production/assets/character/" in folders and "- `scenefiles/`" in folders
    assert "No chapter 'zzz'" in pipeline.convention_tool({"chapter": "zzz"}, place=scene)

    good = pipeline.check_name_tool({"name": "ADP_char_hero-main_v01.002.hip"}, place=scene)
    assert good.startswith("In project ADEPT:") and "is a valid scene file here" in good
    bad = pipeline.check_name_tool({"name": "hero_final.hip"}, place=scene)
    assert "is not a valid name here" in bad and "not a scene file" in bad
    with pytest.raises(ValueError, match="name is required"):
        pipeline.check_name_tool({}, place=scene)


def test_the_project_is_found_from_the_variable_or_not_at_all(project, tmp_path):
    # Houdini opened from ESCALE with an unsaved scene: $ESCALE_PROJECT says which project
    opened = {"file": "untitled.hip", "project": str(project.root)}
    assert "Project ADEPT (ADP)" in pipeline.block(opened)
    # a scene in no project: said, and THE PROTOCOL's own rules
    loose = tmp_path / "elsewhere" / "test.hip"
    loose.parent.mkdir()
    loose.write_text("x")
    outside = {"file": str(loose), "project": ""}
    block = pipeline.block(outside)
    assert block.startswith("# Names\nThe open scene is in no ESCALE project")
    assert "THE PROTOCOL's own rules (no project)." in block
    checked = pipeline.check_name_tool({"name": "XYZ_prop_gun"}, place=outside)
    assert checked.startswith("The open scene is in no ESCALE project") and "valid asset name" \
        in checked
    assert pipeline.convention_tool({}, place=outside).startswith(
        "The open scene is in no ESCALE project")


def test_escales_code_is_found_through_the_folder_escale_gave(monkeypatch, tmp_path):
    """The package file says where ESCALE's code is; AZOTH adds that folder
    to Python's path only when it needs it, and only if ESCALE is there."""
    from escale_azoth import pipeline as mod

    calls = {"n": 0}
    real = mod._load

    def first_fails():
        calls["n"] += 1
        if calls["n"] == 1:
            raise ImportError("not on the path yet")
        return real()

    monkeypatch.setattr(mod, "_load", first_fails)
    root = tmp_path / "escale_here"
    (root / "escale").mkdir(parents=True)
    empty = tmp_path / "nothing"
    empty.mkdir()
    mod.forget()
    assert mod.core({"ESCALE_AZOTH_ESCALE": str(empty)}) is None       # no escale folder in it
    assert str(empty) not in sys.path
    calls["n"] = 0
    try:
        assert mod.core({"ESCALE_AZOTH_ESCALE": str(root)}) is not None
        assert str(root) in sys.path
    finally:
        if str(root) in sys.path:
            sys.path.remove(str(root))
    spec = importlib.util.spec_from_file_location("azoth_package_t", PLUGIN / "azoth_package.py")
    package = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(package)
    env = {k: v for entry in package.package_data()["env"] for k, v in entry.items()}
    assert os.path.isdir(os.path.join(env["ESCALE_AZOTH_ESCALE"], "escale"))


def test_the_projects_notebook_and_names_are_found(project, scene, tmp_path, no_escale_later=None):
    """Where the project's notes are kept (its pipeline folder, whatever it
    is called) and what a personal notebook must refuse."""
    assert pipeline.notes_folder(scene) == project.pipeline_dir / "azoth"
    assert pipeline.notes_folder({"file": "untitled.hip", "project": str(project.root)}) == \
        project.pipeline_dir / "azoth"
    loose = tmp_path / "elsewhere" / "test.hip"
    loose.parent.mkdir()
    loose.write_text("x")
    assert pipeline.notes_folder({"file": str(loose), "project": ""}) is None
    place = dict(scene, name="ADEPT", abbr="ADP", entity="ADP_char_hero", sequence="")
    names, looks_like = pipeline.project_names(place)
    assert names == ["ADEPT", "ADP", "ADP_char_hero"]
    assert looks_like("ADP_prop_gun") and looks_like("sq0010_sh0020")
    assert not looks_like("attrib_wrangle")


def test_the_projects_notebook_is_found_without_escale(no_escale, project, scene):
    """Houdini on a machine without ESCALE's code: the pipeline folder is
    the one, under the project's root, that holds the project's settings."""
    assert pipeline.core() is None
    assert pipeline.notes_folder(scene) == project.pipeline_dir / "azoth"
    assert pipeline.notes_folder({"file": "", "project": str(project.root)}) == \
        project.pipeline_dir / "azoth"
    assert pipeline.notes_folder({"file": "", "project": ""}) is None
    names, looks_like = pipeline.project_names({"name": "ADEPT", "abbr": "ADP"})
    assert names == ["ADEPT", "ADP"] and looks_like is None


# -- AZOTH without ESCALE --------------------------------------------------------------------

def test_without_escale_azoth_says_so_and_gives_the_protocol(no_escale, scene):
    block = pipeline.block(scene)
    assert block.startswith("# Names\nESCALE's code cannot be reached from this Houdini")
    assert "a project may have changed them" in block
    assert "- Scene file: `entityName_department_task_vMM.mmm.ext`" in block
    assert pipeline.NOTE_ID in block
    listed = pipeline.convention_tool({}, place=scene)
    assert "cannot be reached" in listed and "Chapters: At a glance; 01 General rules" in listed
    chapter = pipeline.convention_tool({"chapter": "textures"}, place=scene)
    assert "## 07 Textures" in chapter and "# Task statuses" not in chapter
    assert "## 12 Task statuses" in pipeline.convention_tool({"chapter": "12"}, place=scene)
    checked = pipeline.check_name_tool({"name": "ADP_char_hero"}, place=scene)
    assert "a name cannot be checked here" in checked and "Asset name:" in checked


def test_the_shipped_protocol_note_is_what_the_code_writes_today():
    """THE PROTOCOL's note among AZOTH's documents is written by ESCALE's
    code (catalog/azoth/protocol_note.py). When this fails, the page
    changed: run ``PYTHONPATH=. python3 catalog/azoth/protocol_note.py``."""
    spec = importlib.util.spec_from_file_location("azoth_protocol_note_t",
                                                  PLUGIN / "protocol_note.py")
    note = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(note)
    assert note.NOTE == pipeline.NOTE
    assert note.NOTE.read_text(encoding="utf-8") == note.text()
    assert pipeline.note_text().startswith("# THE PROTOCOL - the default naming")
    assert len(pipeline._note_chapters()) == 17            # at a glance, 15 chapters, changing


def test_the_houdini_half_starts_with_no_escale_at_all(tmp_path):
    """AZOTH's Houdini half must import, write its starting instructions and
    answer its two pipeline tools on a machine where ESCALE does not exist."""
    code = (
        "import sys\n"
        "sys.modules['escale'] = None\n"                    # importing it now fails
        "from escale_azoth import app, pipeline, tools\n"
        "s = app.Session()\n"
        "p = s.system_prompt()\n"
        "assert '# Names' in p and 'cannot be reached' in p, p[-900:]\n"
        "assert 'escale_convention' in [t['name'] for t in s.registry.specs()]\n"
        "print(pipeline.convention_tool({'chapter': 'shots'}, place={})[:40])\n")
    env = {"PYTHONPATH": str(PLUGIN / "houdini" / "python"),
           settings_mod.ENV_HOME: str(tmp_path / "home"), "PATH": os.environ.get("PATH", "")}
    done = subprocess.run([sys.executable, "-c", code], env=env, cwd=str(tmp_path),
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-1500:]
    assert "ESCALE's code cannot be reached" in done.stdout


# -- the session ---------------------------------------------------------------------------------

def test_the_starting_instructions_carry_the_projects_names(project, scene, monkeypatch):
    from escale_azoth import scene as scene_mod

    monkeypatch.setattr(scene_mod, "pipeline_place", lambda: scene)
    session = app.Session()
    prompt = session.system_prompt()
    assert "# The names of this project (read from ESCALE" in prompt
    assert "Project ADEPT (ADP)" in prompt and "e.g. `ADP_char_spaceMarine`" in prompt
    assert prompt.index("## ESCALE") < prompt.index("# The names of this project") \
        < prompt.index("# Documents you can read")
    assert "azoth:escale/the-protocol.md - THE PROTOCOL - the default naming" in prompt
    names = {t["name"] for t in session.registry.specs()}
    assert {"escale_convention", "escale_check_name"} <= names
    # both are reading tools: no gate, offered through the MCP door too
    registry = tools.build_registry()
    for name in ("escale_convention", "escale_check_name"):
        tool = registry.get(name)
        assert tool.main and not tool.changes and tool.mcp
    ctx = agent_mod.Context(settings_mod.load())
    text, failed = registry.run("escale_check_name", {"name": "sq0010_sh0020"}, ctx)
    assert not failed and "valid shot name" in text and "In project ADEPT" in text
