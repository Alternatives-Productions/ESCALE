# Shot folder

```
03_production/shots/sq0010/sq0010_sh0010/
├── .escale.yaml
├── export/               publishes: <productType>/v####/
├── playblasts/
├── renders/
│   └── beauty/
│       └── v0003/
│           └── ADP_sq0010_sh0010_beauty_v0003_rgba.1001.exr
└── scenefiles/
    └── animation/
        └── main/
            ├── sq0010_sh0010_animation_main_v1.0.0.hip
            └── ...
```

Same shape as an asset, minus `textures/`. Shots sit inside their sequence
folder so a sequence can be handled as a whole (archived, rendered, reviewed).
