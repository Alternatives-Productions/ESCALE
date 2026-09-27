# ESCALE

Open-source VFX/animation pipeline manager following the **PROTOCOL** naming
conventions. USD-first, built for a Houdini/Solaris · Maya · NukeX · DaVinci
Resolve workflow with RenderMan.

ESCALE gives you a standalone desktop browser, a CLI, and (next) embedded
DCC panels for navigating project folders, creating correctly-named assets/shots,
and versioning + publishing scene files automatically.

## Status

| Layer | State |
|-------|-------|
| `core/` — naming, config, folders, project, entity, versioning, publish, media | ✅ done, 187 tests |
| `gui/` — standalone PySide6 project browser | ✅ done (this build) |
| `cli.py` — command line | ✅ done |
| `plugins/` — Houdini (create + open scenes) ✅ · Maya · Nuke · Resolve | ⏳ in progress |

## Install & run (Windows)

Python 3.9+ is required. From the repo root (`D:\SCRIPT\ESCALE`):

```bat
py -m pip install -e ".[gui]"
escale gui
```

Or without installing the package:

```bat
py -m pip install qtpy PySide6 pyyaml
py -m escale.gui
```

Add `-v` / `--verbose` (or set `ESCALE_VERBOSE=1`) to print what the app does
to the terminal, with full tracebacks — the first thing to run when something
misbehaves.

The GUI uses **qtpy**, so it runs on PySide6 standalone and will also embed inside
Houdini 21 / Maya 2026 (both ship PySide6) when the DCC plugins land.

## GUI quick tour

- **New Project / Open Project** on the landing page. New scaffolds the PROTOCOL
  hierarchy (`00_pipeline … 06_environment`, lowercase) — editable in the dialog:
  rename any folder, add or remove free ones, save your own default layout. The
  folders ESCALE relies on are *roles* (`config["folders"]`), so a project can name
  them as it likes; Settings → Folder structure changes an existing project on disk.
- **Left tree** — assets grouped by category, shots grouped by sequence.
- **Center grid** — entity cards with thumbnails (from each entity's `Playblasts/`).
- **Right panel** — pick a department + task, see version history, and:
  - **Save Version** — reserves the next `vMAJOR.MINOR.PATCH` scene file
    (`v2.0.1`; you pick patch / minor / major, ESCALE picks the number).
  - **Open / Open Folder** — open a version or the entity folder in your OS.
  - **Publish…** — copy files into `Export/<product>/v####` using the product
    types from the spec (`usdModeling`, `abcLayout`, …).
- **＋ Asset / ＋ Shot** — dialogs with live camelCase / PROTOCOL validation and a
  real-time name preview (e.g. `ADP_char_battleTank_1A`, `sq0020_sh0010`).

The last project you opened reopens automatically on next launch.

## Plugins

Optional features are plugins — a folder with a `plugin.yaml` manifest and a
`plugin.py` exposing `create_page(window)` (a page in the sidebar) and/or
`activate(window)` (hooks into the shell: claim file types, add right-click
entries to a task folder). Houdini (no page: right-click a task folder →
*Houdini → Create empty scene* with your own hython, double-click a `.hip`
to open — any Houdini version), Variables, Macro and USD Layering ship as built-ins under
`escale/plugins/`; your own go in `~/.config/escale/plugins/`
(created on first launch, with a README that walks through writing one) or
any folder listed in `$ESCALE_PLUGIN_PATH`. Switch them on and off in
**Settings → User → Plugins** or from the plug button at the bottom of the
sidebar (switches apply at once). See
[escale/plugins/README.md](escale/plugins/README.md).

## CLI

```bat
escale create-project --name ADEPT --abbr ADP --root D:\Projects\ADEPT
escale create-asset  --project D:\Projects\ADEPT --category char --name spaceMarine
escale create-shot   --project D:\Projects\ADEPT --sequence 10 --shot 10
escale list-assets   --project D:\Projects\ADEPT
escale gui           --project D:\Projects\ADEPT
```

## Develop / test

```bat
py -m pip install -e ".[dev,gui]"
py -m pytest -q
```

`tools/screenshot_harness.py` renders the GUI offscreen for headless visual QA.

## Naming conventions

The **Protocol** tab in the app is the reference — naming convention (assets,
shots, scene files, textures, materials, HDAs, renders, publishes), task
statuses and folder hierarchy — read like a small vault. The notes are plain
Markdown in [escale/protocol/](escale/protocol/); point the tab at your own
folder from Settings → Preferences → Protocol folder.
