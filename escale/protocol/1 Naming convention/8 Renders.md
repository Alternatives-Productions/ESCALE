# Renders

**Pattern:** `XXX_sq####_sh####_identifier_v####_type.$F4.exr`

- `identifier` names the render layer, `type` the AOV/pass (`rgba`,
  `depth`, `crypto`…), `$F4` the 4-digit frame number.

**3D identifiers**

| Category | Identifier | Notes |
| --- | --- | --- |
| Default | `beauty` | No render layers |
| Characters | `char01`, `char02`… | One per render layer |
| Environment | `env01` (FG), `env02` (MG), `env03` (BG) | One per render layer |
| FX | `fx01`, `fx02`… | One per render layer |
| Denoised | `denoise` | Post-denoise pass |

**2D identifiers (Nuke)**

`slapComp`, `wipComp`, `rotoPrep`, `roto`, `finalComp`

**Example**

- `ADP_sq0010_sh0010_beauty_v0003_rgba.1001.exr`

## On disk

`<shot>/renders/<identifier>/v####/` — the frames of one version together.
