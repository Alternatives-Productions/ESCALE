# Project root

```
ProjectRoot/
├── 00_Pipeline/          project_config.yaml, HDAs, presets, hooks
├── 01_Management/        schedules, briefs, contracts
├── 02_Art/               concept art, references, boards
├── 03_Production/
│   ├── Assets/
│   │   ├── Character/
│   │   ├── Prop/
│   │   ├── Environment/
│   │   ├── Cluster/
│   │   └── Library/
│   └── Shots/
│       └── sq0010/
│           └── sq0010_sh0010/
├── 04_Ressources/        fonts, LUTs, shared libraries
└── 05_Tasks/             per-person working notes
```

- Numbered top-level folders keep the same order in every file browser.
- `00_Pipeline/project_config.yaml` holds the project's identity (name,
  abbreviation), image settings, departments, product types and naming
  templates — it is the file ESCALE reads and writes.
- The hierarchy is configurable per project; the numbered folders are the
  default scaffold ESCALE creates with a new project.
