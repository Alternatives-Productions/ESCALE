# General rules

All names follow **THE PROTOCOL**: the same handful of rules from the first
asset to the final render, so that any file can be understood — and found by
a script — from its name alone.

- **camelCase** everywhere: `spaceMarine`, `cityBlock`, `blueArmor`. Start
  lowercase, no spaces, no accents, no special characters.
- **Underscores separate the parts** of a name, never words inside a part:
  `ADP_char_spaceMarine`, not `ADP_char_space_marine`.
- **The project abbreviation** is an uppercase code of **3 letters or more**
  (`ADP` for ADEPT, `JRN`, `TRIAL`) and prefixes every asset, shot and file
  name. Letters only — no digits, no accents.
- **Numbers are zero-padded** where they sort as text: sequences `sq0010`,
  shots `sh0010`, frames `.1001.`, publishes `v0003`. Work-file versions are
  the exception: `v2.0.1` — **major.minor.patch**, no padding.
- **Never type a version number by hand** — ESCALE and the DCC tools
  increment them; you only say whether a save is a patch, a minor step or
  a new major take.
- Names are chosen once. Renaming an asset after work started means renaming
  every file that carries it: avoid it.

| Thing | Pattern | Example |
| --- | --- | --- |
| Asset | `XXX_category_assetName` | `ADP_char_spaceMarine` |
| Asset variant | `XXX_category_assetName_LODGeo` | `ADP_prop_gun_1B` |
| Shot | `sq####_sh####` | `sq0010_sh0020` |
| Scene file | `entityName_department_task_vM.m.p.ext` | `ADP_char_spaceMarine_modeling_main_v2.0.1.hip` |
| Texture | `XXX_category_assetName_res_TYPE_colorSpace.$UDIM.tif` | `ADP_char_spaceMarine_4K_DIFF_ACEScg.1001.tif` |
| Material | `assetName_matType_matName_MTL` | `spaceMarine_metal_blueArmor_MTL` |
| HDA | `XXX_context_nameOfHDA.major.minor.hdanc` | `JRN_sop_wheatTool.1.0.hdanc` |
| Render | `XXX_sq####_sh####_identifier_v####_type.$F4.exr` | `ADP_sq0010_sh0010_beauty_v0003_rgba.1001.exr` |

Each pattern has its own page in this chapter.
