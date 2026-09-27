# Asset folder

```
03_production/assets/character/ADP_char_spaceMarine/
├── .escale.yaml          created by / when, forced statuses
├── export/               publishes: <productType>/v####/
├── playblasts/           turntables and previews (newest = thumbnail)
├── renders/
├── scenefiles/
│   └── modeling/
│       └── main/
│           ├── ADP_char_spaceMarine_modeling_main_v1.0.0.hip
│           ├── ADP_char_spaceMarine_modeling_main_v1.0.1.hip
│           └── .escale.yaml   who / when / comment per version
└── textures/
    ├── v0001/
    └── v0002/
```

- `scenefiles/<department>/<task>/` is where work files live; every
  department starts with a `main` task. Departments are lowercase folders
  (`modeling`, `rigging`, `lookdev`…), the same word that appears in the
  file names.
- `export/` is where publishes go; a publish is what makes a department
  *Done*.
- The small `.escale.yaml` notes are the only metadata — the folders
  themselves are the database.
