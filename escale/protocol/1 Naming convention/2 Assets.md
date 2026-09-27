# Assets

**Pattern:** `XXX_category_assetName`

| Category | Code | Meaning |
| --- | --- | --- |
| Character | `char` | Intended for rigging and animation |
| Prop | `prop` | Object intended for rigging and animation |
| Environment | `env` | Object **not** intended for rigging or animation |
| Cluster | `clus` | A group of `env` assets kept together for convenience |
| Library | `lib` | Bank assets (Megascans, Grasswald, …) |

**Examples**

- `ADP_char_spaceMarine`
- `ADP_prop_gun`
- `ADP_env_cityBlock`

## Variants

**Pattern:** `XXX_category_assetName_LODGeo`

- First digit `0`–`4` = **LOD**: `0` high-poly, `1` clean, `2` reduced,
  `3` highly reduced, `4` most reduced.
- Second letter `A`–`Z` = **geometry** variant.
- Material variants also run `A`–`Z`.

**Examples**

- `ADP_prop_gun_0A` — LOD 0, geometry A
- `ADP_prop_gun_1B` — LOD 1, geometry B

## On disk

`03_production/assets/<category>/<XXX_category_assetName>/` with the entity
subfolders (`scenefiles`, `export`, `textures`, `renders`, `playblasts`) —
see the *Folder hierarchy* chapter.
