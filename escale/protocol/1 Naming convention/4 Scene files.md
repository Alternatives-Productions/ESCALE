# Scene files

**Pattern:** `entityName_department_task_vMAJOR.MINOR.PATCH.ext`

- `entityName` is the full asset or shot name (`ADP_char_spaceMarine`,
  `sq0010_sh0010`).
- `department` and `task` are lowercase (`modeling`, `main`).
- The version has three numbers, `v2.0.1`, and is **auto-incremented** —
  never typed. Which number moves is the only choice you make when saving:
  - **major** — a new take (a restart, a different approach): `v3.0.0`;
  - **minor** — a step forward the next department should know about:
    `v2.1.0`;
  - **patch** — the everyday save: `v2.0.2`.
- The first save of a task is `v1.0.0`. Older files named `v0003` are read
  as `v3.0.0`.
- `.ext` is the DCC's own extension (`.hip`, `.ma`, `.blend`…).

**Examples**

- `ADP_char_spaceMarine_modeling_main_v2.0.1.hip`
- `sq0010_sh0010_animation_main_v1.0.0.hip`

## On disk

`<entity>/scenefiles/<department>/<task>/` — one folder per department, one
per task inside it. Every department starts with a `main` task; add others
(`review`, `layoutA`…) when the work really splits.

Saving a version copies the file into place and records who, when and a
comment in the folder's `.escale.yaml` note.
