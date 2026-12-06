"""Offscreen render harness for the v02 "Browser" GUI (visual QA only).

    QT_QPA_PLATFORM=offscreen python tools/screenshot_harness.py [out_dir]

Builds a demo project under /tmp, walks the main states (the pages, the
Plugins store, the dialogs, the landing), and saves PNGs.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEMO = Path(tempfile.gettempdir()) / "escale_demo_v02" / "ADEPT"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.gettempdir()) / "escale_shots"

# isolate user settings from the harness run
os.environ.setdefault(
    "ESCALE_USER_CONFIG",
    str(Path(tempfile.gettempdir()) / "escale_demo_v02" / "user.yaml"))


def pump(app, n: int = 40):
    for _ in range(n):
        app.processEvents()


def main() -> None:
    from qtpy.QtWidgets import QApplication

    import make_demo
    from escale.core import user_settings as core_user
    from escale.core.project import Project
    from escale.gui import theme
    from escale.gui.dialogs import CreateAssetDialog
    from escale.gui.main_window import MainWindow

    app = QApplication.instance() or QApplication(sys.argv)
    theme.apply(app, 14.5)       # exactly what the app does

    make_demo.build(DEMO)
    settings = core_user.load()
    settings.update(login="a.rourke", display_name="Aiden Rourke",
                    email="a.rourke@studio.tld", role="Lookdev / Lighting")
    # the Plugins page reads the repository's own catalog: no network
    settings["plugin_sources"] = [str(Path(__file__).resolve().parent.parent / "catalog")]
    core_user.save(settings)

    project = Project.load(DEMO)
    win = MainWindow(project, settings)
    win.resize(1500, 940)
    win.show()
    pump(app)
    OUT.mkdir(parents=True, exist_ok=True)

    def shot(name: str):
        pump(app)
        win.grab().save(str(OUT / f"v02_{name}.png"))

    # 1 — Production, departments level
    tank = next(a for a in win.pvm.assets if "battleTank" in a.full_name)
    win.select_entity(tank)
    shot("prod_departments")

    # 1b — a department expanded in place, then the task level
    win.browser._open_depts.add(f"{tank.id}/model")
    win.sel = {"type": "dept", "dept": "model"}
    win.render()
    shot("prod_departments_expanded")
    # 1c — everything in place: a department, its task, the software, its versions
    win.browser._open_tasks.add(f"{tank.id}/model/main")
    win.browser._open_groups.add(f"{tank.id}/model/main/houdini")
    win.render()
    shot("prod_tree_in_place")
    win.browser._open_depts.clear()
    win.browser._open_tasks.clear()
    win.browser._open_groups.clear()
    win.nav = {"dept": "model"}
    win.sel = None
    win.render()
    shot("prod_tasks")

    # 2 — Production, file list level
    win.nav = {"dept": "model", "task": "main"}
    win.sel = {"type": "file", "dept": "model", "task": "main",
               "version": tank.versions_for("model", "main")[-1].version}
    win.render()
    shot("prod_files_list")

    # 3 — grid view
    win.view = "grid"
    win.render()
    shot("prod_files_grid")
    win.view = "list"

    # 4 — inspector activity tab
    win.inspector.tab = "activity"
    win.render()
    shot("prod_activity")
    win.inspector.tab = "details"

    # 4b — messages: a status change offers Undo; a failure is red and stays
    win.nav, win.sel = {}, {"type": "dept", "dept": "model"}
    win.set_status("model", None, "review")
    shot("toast_undo")
    win._toast._act.click()                # Undo: back to what it was
    win.toast_error("Houdini could not get a license")
    shot("toast_error")
    win._toast.hide()

    # 5 — Media (a shot with renders): identifiers closed, then one opened
    sh10 = next(s for s in win.pvm.shots if s.full_name == "sq0010_sh0010")
    win.select_entity(sh10)
    win.set_page("media")
    shot("media")
    win.media_page.open_group(sh10.identifiers[0].name)
    win.media_page.render_content()
    shot("media_open")

    # 6 — Export: products closed (each says when it last moved), then one opened
    marine_x = next(a for a in win.pvm.assets if "spaceMarine" in a.full_name)
    win.select_entity(marine_x)
    win.set_page("export")
    shot("export")
    win.export_page.open_group(marine_x.products[0].name)
    win.export_page.render_content()
    shot("export_open")

    # 7 — Variables (a plugin page) and Protocol
    win.set_page("variables")
    shot("variables")
    if "protocol" in win.pages:            # hidden for now (sidebar.SHOW_PROTOCOL)
        win.set_page("protocol")
        shot("protocol")

    # 7b — the plugin popover (sidebar plug button); Houdini has no page
    win.show_plugin_menu()
    pump(app)
    win._plugin_popover.grab().save(str(OUT / "v02_plugin_popover.png"))
    win._plugin_popover.close()

    # 7c — the Plugins page: the store, then one plugin's details
    import time
    win.set_page("plugins")
    for _ in range(200):                   # the sources are read on a worker thread
        pump(app, 2)
        if win.plugins_page.results is not None:
            break
        time.sleep(0.02)
    shot("plugins")
    offered = [r.id for r in win.plugins_page.rows() if r.state == "available"]
    if offered:
        win.plugins_page.select(offered[0])
        shot("plugins_details")
        win.plugins_page.select(None)

    # 8 — Settings: project general
    win.set_page("settings")
    shot("settings_general")

    # 9 — Settings: folder structure / naming templates
    win.settings_page.cat = "project"
    win.settings_page.sub = "folders"
    win.settings_page.render()
    shot("settings_folders")

    # 10 — Settings: user profile
    win.settings_page.cat = "user"
    win.settings_page.sub = "profile"
    win.settings_page.render()
    shot("settings_profile")

    # 10b — Settings: the hotkeys, then the applications (with the HDA folders)
    win.settings_page.sub = "hotkeys"
    win.settings_page.render()
    shot("settings_hotkeys")
    win.settings_page.sub = "apps"
    win.settings_page._user["houdini_hda_dirs"] = [str(DEMO.parent)]
    win.settings_page.render()
    shot("settings_applications")
    win.settings_page._user["houdini_hda_dirs"] = []

    # 11 — DERIVE (needs USD): the demo graph on spaceMarine, the package
    # selected, then the texture node with the layer stack, then a shot
    # with no graph yet (the template buttons)
    if "derive" in win.pages:
        marine = next(a for a in win.pvm.assets if "spaceMarine" in a.full_name)
        win.select_entity(marine)
        win.set_page("derive")
        pump(app)
        page = win.pages["derive"]
        shot("derive")
        page.select("package")
        pump(app)
        shot("derive_package")
        page.select("textures")
        page.bottom.set_tab("layers")
        pump(app)
        shot("derive_layers")
        page.select("out")
        page.bottom.set_tab("msgs")
        pump(app)
        shot("derive_write")
        # a broken input: the error on its node, everything downstream waits
        page.select("lookdev")
        page.set_param("lookdev", "version", "v09.001")
        pump(app)
        shot("derive_error")
        page.undo()
        pump(app)
        page.bottom.set_tab("prims")
        win.select_entity(sh10)
        pump(app)
        shot("derive_empty")

    # 12 — create-asset dialog
    win.set_page("production")
    dlg = CreateAssetDialog(win, win.pvm)
    dlg.name.setText("battleDrone")
    dlg.show()
    pump(app)
    dlg.grab().save(str(OUT / "v02_dialog_new_asset.png"))
    dlg.reject()

    # 12b — the New Project dialog: the three questions, then the folder tree
    from escale.gui.dialogs import NewProjectDialog
    dlg = NewProjectDialog(win, str(DEMO.parent))
    dlg.name.setText("Nebula")
    dlg.abbr.setText("NBL")
    dlg.show()
    pump(app)
    dlg.grab().save(str(OUT / "v02_dialog_new_project.png"))
    dlg.set_folders_shown(True)
    pump(app)
    dlg.grab().save(str(OUT / "v02_dialog_new_project_folders.png"))
    dlg.reject()

    # 12c — the keyboard shortcuts (F1)
    from escale.gui import keys
    dlg = keys.shortcuts_dialog(win)
    dlg.show()
    pump(app)
    dlg.grab().save(str(OUT / "v02_dialog_shortcuts.png"))
    dlg.reject()

    # 13 — landing page (generative backdrop offscreen; video only live)
    from escale.gui.landing import Landing
    landing = Landing()
    landing._video = None   # deterministic backdrop for the screenshot
    landing.resize(1500, 940)
    landing.show()
    pump(app)
    landing.grab().save(str(OUT / "v02_landing.png"))
    landing.close()

    for f in sorted(OUT.glob("v02_*.png")):
        print(f, f.stat().st_size)


if __name__ == "__main__":
    main()
