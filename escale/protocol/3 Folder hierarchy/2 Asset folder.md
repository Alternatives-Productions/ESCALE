# Asset folder

```
03_Production/Assets/Character/ADP_char_spaceMarine/
├── .escale.yaml          created by / when, forced statuses
├── Export/               publishes: <productType>/v####/
├── Playblasts/           turntables and previews (newest = thumbnail)
├── Renders/
├── Scenefiles/
│   └── Modeling/
│       └── main/
│           ├── ADP_char_spaceMarine_modeling_main_v1.0.0.hip
│           ├── ADP_char_spaceMarine_modeling_main_v1.0.1.hip
│           └── .escale.yaml   who / when / comment per version
└── Textures/
    ├── v0001/
    └── v0002/
```

- `Scenefiles/<Department>/<task>/` is where work files live; every
  department starts with a `main` task.
- `Export/` is where publishes go; a publish is what makes a department
  *Done*.
- The small `.escale.yaml` notes are the only metadata — the folders
  themselves are the database.
