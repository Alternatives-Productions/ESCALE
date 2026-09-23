# Textures

**Pattern:** `XXX_category_assetName_resolution_TYPE_colorSpace.$UDIM.tif`

| Code | Map |
| --- | --- |
| `DIFF` | Base color |
| `AO` | Ambient occlusion |
| `CUR` | Curvature |
| `SPC` | Specular weight |
| `SPCC` | Specular color |
| `SPCR` | Specular roughness |
| `MTL` | Metalness |
| `NRM` | Normal map |
| `BMP` | Bump |
| `DISP` | Displacement |
| `OPA` | Opacity |
| `SSS` | Subsurface weight |
| `SSC` | Subsurface color |
| `SSR` | Subsurface radius |
| `TRA` | Transmission |
| `TRAC` | Transmission color |
| `TRL` | Translucency |
| `TRLC` | Translucency color |
| `EMI` | Emission weight |
| `EMIC` | Emission color |
| `POS` | Position |
| `TCK` | Thickness |
| `ISO_[isoName]` | Mask map for lookdev |

**Rules**

- Default resolution **4K** (4K maximum); `2K`, `1K` where it does the job.
- Format `.tif` — 8-bit by default, **32-bit for `NRM`, `BMP`, `DISP`**.
- UDIM written `.$UDIM.` between dots: `…_ACEScg.1001.tif`.
- The **color space is in the name** (`ACEScg`, `raw`, `sRGB`) so tools can
  set it without asking.

**Examples**

- `ADP_char_spaceMarine_4K_DIFF_ACEScg.1001.tif`
- `ADP_env_dreadnought_2K_SPCR_raw.1001.tif`

## On disk

`<asset>/Textures/v####/` — a texture set is versioned as a whole.
