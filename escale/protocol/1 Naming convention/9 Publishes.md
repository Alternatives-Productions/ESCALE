# Publishes

A **publish** is the official output of a department: a copy of the files
put where the next department picks them up, with its own version count.

**On disk:** `<entity>/export/<productType>/v####/`

The product type says *what* is published and in which format; it is also
what turns a department **Done** automatically.

**Asset products**

| Product | Format | Department | DCC |
| --- | --- | --- | --- |
| `usdModeling` | `.usd` | Modeling | Houdini |
| `abcModeling` | `.abc` | Modeling | Maya |
| `usdLookdev` | `.usd` | Lookdev | Houdini |
| `usdStaticFur` | `.usd` | Fur | Houdini |
| `usdStaticFurLookdev` | `.usd` | Fur | Houdini |
| `abcStaticFurGuide` | `.abc` | Fur | Houdini |
| `usdDynamicFur` | `.usd` | CFX | Houdini |
| `maRigging` | `.ma` | Rigging | Maya |

**Shot products**

| Product | Format | Department |
| --- | --- | --- |
| `abcLayout`, `abcMasterLayout`, `usdLayerMasterLayout` | `.abc` / `.usd` | Layout |
| `fbxCamera`, `abcCamera` | `.fbx` / `.abc` | Layout |
| `abcAnimation`, `usdAnimation` (+ character name) | `.abc` / `.usd` | Animation |
| `abcMattePainting` | `.abc` | MattePainting |
| `usdLayerMasterEnvironment`, `usdLayerEnvironment` | `.usd` | Environment |
| `usdLayerMasterLighting`, `usdLayerLighting` | `.usd` | Lighting |
| `bgeoFX`, `usdFX` (+ fx name) | `.bgeo.sc` / `.usd` | FX |
| `usdCFX` (+ type and character) | `.usd` | CFX |

Product types are configurable per project (`project_config.yaml`).
