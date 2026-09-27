# Project root

```
projectRoot/
├── 00_pipeline/          project_config.yaml + everything the pipeline needs
│   ├── plugin/           project-level plugins (loaded only with this project)
│   ├── hooks/            scripts run at pipeline events (save, publish, open…)
│   ├── presetScenes/     template scenes per DCC
│   ├── HDA/              Houdini digital assets for this project only
│   ├── commands/         one-off scripts the pipeline can run
│   └── thumbnails/       custom icons for the project (category icons, logo)
├── 02_preproduction/     everything made to build the film: design, storyboard, scenario
├── 03_production/        the work folder — the one ESCALE browses
│   ├── assets/
│   │   ├── character/
│   │   ├── prop/
│   │   ├── environment/
│   │   ├── cluster/
│   │   └── library/
│   └── shots/
│       └── sq0010/
│           └── sq0010_sh0010/
├── 04_ressources/        shared across the project: HDRIs, texture packs…
├── 05_deliverables/      iterations of what is presented: edits, presentation decks
└── 06_environment/       (temporary) variables and items shared from other projects
```

- **Folder names are lowercase** (camelCase when two words: `presetScenes`);
  the numbered top-level folders keep the same order in every file browser.
- `00_pipeline/project_config.yaml` holds the project's identity (name,
  abbreviation), image settings, departments, product types and naming
  templates — it is the file ESCALE reads and writes.
- The hierarchy is configurable per project: the folders above are the
  default scaffold, and the New Project dialog (or Settings → Folder
  structure, for an existing project) lets you rename any folder, add
  yours and remove the free ones. The nine folders ESCALE relies on
  (pipeline, production, assets, shots, scenefiles, export, playblasts,
  renders, textures) can be renamed but not removed. Nothing in ESCALE
  reads the pipeline subfolders yet — `plugin`, `hooks` and `presetScenes`
  are where those features will land.
