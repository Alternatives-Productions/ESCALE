# ESCALE

Open-source pipeline manager for VFX and animation teams or to enhance your personal project organization: USD-first, fully customizable and developer friendly, with plugins for your DCCs (Houdini first).

![The Production page: an asset, its departments, their statuses and versions](.github/readme/production.png)

## What it does

- **Browse** a production: assets, shots, departments, tasks, versions.
- **Name things for you**: every file and folder comes from the project's in depth
  naming convention, which you can read and edit in the app.
- **Version and publish**: `v01.001` scene saves and publishes, `v0003` renders. Rename and save at the right place for you. Easy import.
- **Start your software in context**: Houdini today, with the project's variables, colours and nodes. Maya, Nuke and Resolve are planned.
- **Grow by plugins**: anything optional is a folder you switch on or off. It comes loaded with houdini plugins, allowing dedicated HDA for ESCALE, like an importer/exporter. FX ingester to solaris (wip), Lookdev to animation (wip), Custom render output, Live remote preview with Renderman (wip), AI agent integration in houdini.. and more to come !
- **A new way to work in USD**: From my years at top end studio like RodeoFX, MPC and WetaFX I worked and developed tools in USD. This software bring a really simple workflow to be able to have optimized and clean usd layering for Houdini Solaris. 
- **A Pipeline made for you**: It comes with a pipeline already made for you, the one we are using at Alternatives Productions. This pipeline was used by ARTFX Lille students during the 2 years. It is easy enough for personal project and complex enough for a Studio to grab on to it 

https://publish.obsidian.md/theprotocol/ESCALE+DOCUMENTATION/Start+here 

![Settings: the project's naming convention, every kind of name with its pattern and an example](.github/readme/naming-convention.png)


## Status

Version 0.6.24, public beta: before version 1, things still move. Linux first; Windows works from a folder with `ESCALE.exe` that you build once (see Install) and is less tested.

| Part | State |
|------|-------|
| Core (naming, folders, versions, publish) | stable, covered by about 730 automatic tests |
| Desktop app | working: Production, Export, Media, Settings, Plugins |
| Command line | working: create a project, assets and shots, list them, print the naming convention |
| Houdini | working: create and open scenes, the ESCALE menu, the `ESC_` nodes. Some of it is not yet tried in a real Houdini session |
| Maya, Nuke, Resolve | planned, not started |

Not tested yet: Houdini versions other than 21, the newest Houdini features in a real session, Windows at display scalings other than 100 %, macOS.

## Install

Needs Python 3.9 or newer.

**Linux**

```bash
git clone https://github.com/Alternatives-Productions/ESCALE.git
cd ESCALE
python -m pip install -e ".[gui]"
escale gui
```

**Windows**

Nothing to install first: the build brings its own Python.

1. Get the source: `git clone https://github.com/Alternatives-Productions/ESCALE.git`, or *Code > Download ZIP* on GitHub.
2. Double-click `tools\windows\build.bat` and wait a few minutes. It ends with `Done: ...\dist\ESCALE`.
3. Copy the `dist\ESCALE` folder where you like and double-click `ESCALE.exe`.

Something wrong? Start it with `escale gui -v` to see what the app does in
the terminal. On Windows, `ESCALE (debug).bat` does the same.

## Fully documented

This software is free and open source. Some part of the code were AI generated, with Claude and my own local AI built with Alternatives Pipeline in mind. All the code is fully documented, The plugin are not compiled and everything is explained to be able to make your owns, or modify the existing ones

[Read the documentation](https://publish.obsidian.md/theprotocol/ESCALE+DOCUMENTATION/Start+here)

## A Proposed pipeline for Houdini Solaris

ESCALE comes with THE PROTOCOL, the pipeline we use at Alternatives Productions. You can follow it as it is, or change any part of it per project.

- **One folder layout** for every project (`00_pipeline`, `03_production`, `04_ressources`...), which you can rename, extend or trim when you create a project or later.
- **Departments and tasks.** An asset goes through modeling, rigging, texturing, lookdev and fur. A shot goes through layout, environment, matte painting, CFX, FX, animation, lighting and compositing. Each one has its tasks, its versions and one of eight statuses.
- **Publishes.** A department hands its work over as a product (`usdModeling`, `abcAnimation`, `usdLookdev`...). The version tagged `PUBLISH` is the one the next department picks up.
- **USD packages.** The DERIVE plugin assembles the publishes into asset, animation, shot and sequence packages with a node graph: clean layers, paths that work on every machine, no code to write.
- **Inside Houdini.** The `ESC_import`, `ESC_assetPackage`, `ESC_shotPackage` and `ESC_write` nodes, in SOPs and in Solaris, read and write those publishes at the right place with the right name.
- **One naming convention** for assets, shots, scenes, textures, materials, HDAs, renders and publishes, on one page of the app (*Settings > Project > Naming convention*).

![The DERIVE plugin: a USD asset package built with nodes, its scene graph under it](.github/readme/derive.png)

## Plugins

| Plugin | What it adds | How you get it |
|--------|--------------|----------------|
| DERIVE | USD packages built with nodes: asset, animation, shot and sequence packages from the department publishes | bundled |
| Variables | The pipeline's `$TOKENS`: project and user variables as an editable table, handed to the software ESCALE starts | bundled |
| Houdini | Create and open scenes as versions, an ESCALE menu inside Houdini, the `ESC_` nodes (import, asset and shot packages, write), the project's colours (OCIO) | Plugins page |
| Library | Resources kept beside the work (HDRIs, texture packs, scans, references) per asset, shot, sequence or project | Plugins page |
| Macro | A placeholder for now: recording and replaying pipeline actions is planned | Plugins page |
| AZOTH | An assistant inside Houdini: reads the scene, proposes changes or makes them, works with Claude, OpenAI, Infomaniak or a model on your own machine | Plugins page |

Writing your own: see [escale/plugins/README.md](escale/plugins/README.md).
https://publish.obsidian.md/theprotocol/ESCALE+DOCUMENTATION/4+Writing+a+plugin/Writing+a+plugin

![The Library plugin: the texture sets of an asset, with the files the naming rule does not recognise](.github/readme/library.png)

## Command line

```bash
escale create-project --name ADEPT --abbr ADP --root ~/projects/ADEPT
escale create-asset   --project ~/projects/ADEPT --category char --name spaceMarine
escale create-shot    --project ~/projects/ADEPT --sequence 10 --shot 10
escale list-assets    --project ~/projects/ADEPT
escale list-shots     --project ~/projects/ADEPT
escale convention     --project ~/projects/ADEPT --html convention.html
escale gui            --project ~/projects/ADEPT
```

## For developers

have a look at this documentation to explain to you how to modify the software, create new plugins, make it your own: [the ESCALE documentation](https://publish.obsidian.md/theprotocol/ESCALE+DOCUMENTATION/Start+here)

It is sorted by need: using ESCALE, the plugins, making it your own (settings, folders, naming convention), writing a plugin, developing ESCALE (one page per source file), THE PROTOCOL's rules, and the roadmap.

To work on the code:

```bash
python -m pip install -e ".[dev,gui]"
python -m pytest -q
python tools/make_demo.py ~/ESCALEDemo/ADEPT    # a fake production to try things on
```

## What is next

Open work lives in the [issues](https://github.com/Alternatives-Productions/ESCALE/issues). Coming first: the asset pipeline working the same from DERIVE and from Houdini, a local project beside a master project, variants in DERIVE.

Found a bug or want something: open an issue, one subject per issue, with what you did, what you expected and what happened (the last lines of `escale gui -v` help a lot). Pull requests are welcome; before version 1, please open an issue first so we can agree on the change before you write it.

## Licence and credits

- Code: MIT, see [LICENSE](LICENSE).
- Fonts: IBM Plex Sans and Mono, SIL Open Font Licence, bundled with their
  licence files.
- Inspired by [Prism Pipeline](https://prism-pipeline.com) work, Years of experience in Studio, and tested by Students 
- Made by Thomas Spony, ALTE and AZOTH for Alternatives Productions. Parts of the code like the documentation per file, and some core features were written with Claude (Anthropic).
