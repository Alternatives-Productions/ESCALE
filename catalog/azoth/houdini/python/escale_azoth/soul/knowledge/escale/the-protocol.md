# THE PROTOCOL - the default naming, statuses and folders

These are THE PROTOCOL's own rules, as ESCALE applies them to a project that
changed nothing. A project may change its patterns, its folders and its
departments: when ESCALE can be reached, read the project's own rules with
`escale_convention` instead of this note. This note is written by ESCALE's
code, not by hand.

# Naming, statuses and folders

How everything is named, tracked and filed, from the first asset to the final render — so that any file can be understood, and found by a script, from its name and its place alone.

## At a glance

THE PROTOCOL's own rules (no project).
- Asset name: `XXX_category_assetName[_LODGeo]`  e.g. `ADP_char_spaceMarine`
- Shot name: `sq####_sh####`  e.g. `sq0010_sh0020`
- Scene file: `entityName_department_task_vMM.mmm.ext`  e.g. `ADP_char_spaceMarine_modeling_main_v02.001.hip`
- Version: `vMM.mmm`  e.g. `v02.001`
- Exported file: `entityName_productType_v###.ext`  e.g. `ADP_char_spaceMarine_usdModeling_v003.usd`
- Texture: `XXX_category_assetName[_LODGeo]_res_TYPE_colorSpace[.UDIM].ext`  e.g. `ADP_char_spaceMarine_4K_DIFF_ACEScg.1001.tif`
- Material: `assetName_matType_matName_MTL`  e.g. `spaceMarine_metal_blueArmor_MTL`
- Houdini digital asset: `XXX_context_nameOfHDA.major.minor.hdanc`  e.g. `ADP_sop_wheatTool.1.0.hdanc`
- Render: `[XXX_]entityName_identifier_v####[_type].$F4.exr`  e.g. `ADP_sq0010_sh0020_beauty_v0003_rgba.1001.exr`

# Naming convention

## 01 General rules

Every name follows the same handful of rules, from the first asset to the final render, so that any file can be understood — and found by a script — from its name alone.

Rule - Names typed by people (can be changed):
- pattern: `camelCase`
- example: `spaceMarine`

- **camelCase** for the names you type: `spaceMarine`, `cityBlock`, `blueArmor`. Start lowercase; no space, no accent, no special character.
- **The parts of a name are kept apart**, and nothing splits the words inside a part: `ADP_char_spaceMarine`, not `ADP_char_space_marine`.
- **The project abbreviation** is an uppercase code of 3 letters or more (`ADP`). Letters only: no digit, no accent.
- **Numbers are padded with zeros** where they sort as text: sequences and shots (`sq0010_sh0020`), frames (`.1001.`), versions (`v01.001`).
- **A version number is never typed by hand.** ESCALE and the software tools write it; you only say whether a save is a minor step or a new major take.
- **Names are chosen once.** Renaming an asset after work started means renaming every file that carries it: ESCALE never does it for you.

## 02 Assets

Rule - Asset name (can be changed):
- pattern: `XXX_category_assetName[_LODGeo]`
- example: `ADP_char_spaceMarine`
- `XXX`: the project's abbreviation
- `category`: the asset's category code
- `assetName`: the asset's own name
- `LODGeo`: LOD and geometry variant, when the asset has one

Categories:
| Code | Folder | Category | Meaning |
| --- | --- | --- | --- |
| `char` | `character` | Character | Intended for rigging and animation |
| `prop` | `prop` | Prop | An object intended for rigging and animation |
| `env` | `environment` | Environment | An object not intended for rigging or animation |
| `clus` | `cluster` | Cluster | A group of env assets kept together for convenience |
| `lib` | `library` | Library | Bank assets (scans, kits, plant libraries) |

- `ADP_char_spaceMarine` (an asset)
- `ADP_char_spaceMarine_1B` (the same asset, LOD 1, geometry B)

**Variants.** The first character, `0` to `4`, is the **LOD**: `0` high-poly, `1` clean, `2` reduced, `3` highly reduced, `4` most reduced. The letter, `A` to `Z`, is the **geometry** variant. Material variants also run `A` to `Z`.

**Sub-folders.** Assets can be filed in sub-folders of their category (`crowd/elite`), six levels at most. A sub-folder only places the asset on disk: the asset's name does not change, and stays unique in the project. A sub-folder cannot be named like an asset.

On disk: `03_production/assets/<category folder>/[sub-folders/]<asset name>/`

## 03 Shots

Rule - Shot name (can be changed):
- pattern: `sq####_sh####`
- example: `sq0010_sh0020`
- `####`: a number on 4 digits

- Sequences and shots are numbered **by 10s**, which leaves room to slip a shot between two others without renumbering.
- A shot name always carries its sequence, so it is unique in the whole project.

- `sq0010_sh0010` (first shot of the first sequence)
- `sq0010_sh0020` (second shot)
- `sq0020_sh0010` (first shot of the second sequence)

On disk: `03_production/shots/sq0010/sq0010_sh0010/`

Note: `sq0020` is the next sequence.

## 04 Scene files

Rule - Scene file (can be changed):
- pattern: `entityName_department_task_vMM.mmm.ext`
- example: `ADP_char_spaceMarine_modeling_main_v02.001.hip`
- `entityName`: the full name of the asset or shot
- `department`: the department, in lowercase
- `task`: the task, in lowercase
- `vMM.mmm`: the version, written by ESCALE
- `ext`: the software's own extension

- The asset's or shot's full name comes as it is; the department and the task are written in lowercase in the file name.
- The version always closes the name. It is written by ESCALE: see *Versions*.
- Every department starts with a `main` task; add others when the work really splits. A department's folder is created when the department is.

- `ADP_char_spaceMarine_modeling_main_v02.001.hip` (an asset's scene)
- `sq0010_sh0020_animation_main_v01.001.hip` (a shot's scene)

On disk: `<asset or shot>/scenefiles/<department>/<task>/`

**Software files.** A task folder holds work files only, of the softwares listed in the chapter *Software files*. **A scene file put there by hand is renamed by the rule**, as the next version of the task, the next time ESCALE reads the folder; the name it came with is kept in its comment.

## 05 Versions

Rule - Version (can be changed):
- pattern: `vMM.mmm`
- example: `v02.001`
- `MM`: major: a new take, on 2 digits
- `mmm`: minor: the everyday save, on 3 digits
- `v####`: renders and media: one counter, on 4 digits

| Part | Moves when | Example |
| --- | --- | --- |
| minor | the everyday save: you keep working on the same thing | `v01.001 → v01.002` |
| major | a new take: a restart, a different approach, a retake that changes the base | `v01.002 → v02.001` |

- The first save of a task is `v01.001`; a new major starts again at `.001`.
- **The version always closes the name**, whatever comes before it: it is how every tool finds it.
- Files numbered another way are still read: `v0003` as `v03.000`, the short-lived `v2.0.1` as `v02.000`. The next save continues from there.
- **Publishes use the same major.minor**, spread over the folder and the file: the folder is the major (`v02/`), the end of each file its minor (`_v003`). ESCALE shows it as `v02.003`. Publishes are counted apart from work files.
- **Renders and media keep one padded counter**, `v0003`: they sort as text in file managers and on a farm.
- A project chooses the digits; the minor always has more digits than the major, which is how a version is told from a file number followed by a frame.

## 06 Publishes

A **publish** is the official output of a department: a copy of the files put where the next department picks them up, with its own version count.

On disk: `<asset or shot>/export/<product type>/v02/<name>_v003.ext`

Rule - Exported file (can be changed):
- pattern: `entityName_productType_v###.ext`
- example: `ADP_char_spaceMarine_usdModeling_v003.usd`
- `entityName`: the full name of the asset or shot
- `productType`: the product type
- `v###`: the publish's minor number

- **Every file is renamed when it is published**: it takes this name, whatever it was called on your disk. That is what makes a publish readable by everybody, and by a script.
- Several different files in one publish cannot share one name: the main one takes it, each other keeps its own name after it (`ADP_char_spaceMarine_abcModeling_body_v003.abc`).
- The name a file came with is kept in the publish's note.
- A frame number or a UDIM tile **stays last**, after the version, the way every software reads a sequence: `beauty.1001.exr` becomes `beauty_v003.1001.exr`.

**LATEST and PUBLISH.** The highest version of a product is `LATEST`. `PUBLISH` is a tag set by hand on the version that is actually in use downstream — in a shot package or in the final USD package. Exporting does not set it; a person does, once the version is wired in.

Asset products:
| Product type | Format | Department |
| --- | --- | --- |
| `usdModeling` | `.usd` | modeling |
| `abcModeling` | `.abc` | modeling |
| `usdLookdev` | `.usd` | lookdev |
| `usdStaticFur` | `.usd` | fur |
| `usdStaticFurLookdev` | `.usd` | fur |
| `abcStaticFurGuide` | `.abc` | fur |
| `usdDynamicFur` | `.usd` | cfx |
| `maRigging` | `.ma` | rigging |
| `usdAssetPackage` | `.usd` | the whole asset or shot |

Shot products:
| Product type | Format | Department |
| --- | --- | --- |
| `abcLayout` | `.abc` | layout |
| `abcMasterLayout` | `.abc` | layout |
| `usdLayerMasterLayout` | `.usd` | layout |
| `fbxCamera` | `.fbx` | layout |
| `abcCamera` | `.abc` | layout |
| `usdCamera` | `.usd` | layout |
| `abcAnimation + charaName` | `.abc` | animation |
| `usdAnimation + charaName` | `.usd` | animation |
| `abcMattePainting` | `.abc` | mattepainting |
| `usdLayerMasterEnvironment` | `.usd` | environment |
| `usdLayerMasterLighting` | `.usd` | lighting |
| `bgeoFX + fxName` | `.bgeo.sc` | fx |
| `usdFX + fxName` | `.usd` | fx |
| `usdLayerEnvironment` | `.usd` | environment |
| `usdLayerLighting` | `.usd` | lighting |
| `usdCFX + type}{chara` | `.usd` | cfx |
| `usdShotPackage` | `.usd` | the whole asset or shot |

Note: A project adds its own product types on the Export page (New product › Custom): camelCase, the format first — `usdGroom`.

## 07 Textures

Rule - Texture (fixed in escale):
- pattern: `XXX_category_assetName[_LODGeo]_res_TYPE_colorSpace[.UDIM].ext`
- example: `ADP_char_spaceMarine_4K_DIFF_ACEScg.1001.tif`
- `res`: resolution: 4K, 2K, 1K
- `TYPE`: the map, from the list below
- `colorSpace`: ACEScg, raw, sRGB…
- `UDIM`: the tile, when there are tiles
- The start follows the asset name; the end is the same in every project

Maps:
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
| `ISO_<name>` | Mask map for lookdev |

- Default resolution **4K**, 4K at most; `2K`, `1K` where it does the job.
- Formats: `.tif` `.tiff` `.exr` `.tx` `.rat`. 8-bit by default, **32-bit for `NRM`, `BMP`, `DISP`**.
- **Convert for the render engine when you can.** A renderer reads its own texture format faster than a raw `.exr` or `.tif`: `.tex` for RenderMan, `.rat` for Karma. Keep the `.exr` or `.tif` as the source, and convert it when that is doable.
- The UDIM tile sits between dots before the extension: `…_ACEScg.1001.tif`. A map without tiles has none.
- The **color space is in the name** (`ACEScg`, `raw`, `sRGB`), so tools can set it without asking.
- An asset variant comes right after the asset's name: `…_gun_1B_4K_DIFF_…`.
- A project adds its own maps when it needs them (`DIFF2`, `DIRT`): capital letters and digits, a letter first, 2 to 8 characters.

- `ADP_char_spaceMarine_4K_DIFF_ACEScg.1001.tif` (base color, first tile)
- `ADP_char_spaceMarine_2K_SPCR_raw.1001.tif` (specular roughness)
- `ADP_char_spaceMarine_4K_ISO_eyes_raw.exr` (a mask, no tiles)

On disk: `<asset>/textures/v####/`

Note: A texture set is versioned as a whole. Files that are not named by the rule are listed apart in the Library, which can rename them.

**The set lookdev reads.** The sets also show on the Export page, as the product `textureSet`. They are not copied there: they stay in the textures folder. *Set as publish* on one of them tags it **PUBLISH**: lookdev then reads that set, whatever newer set is still being painted. With no tag, lookdev reads the latest.

## 08 Materials

Rule - Material (reference only):
- pattern: `assetName_matType_matName_MTL`
- example: `spaceMarine_metal_blueArmor_MTL`
- `matType`: what the material is: metal, organic, glass, fabric
- `matName`: what it is for: blueArmor, leaf
- `MTL`: tells a material from a piece of geometry
- Written in your software; ESCALE does not check it

- With variants: `assetName_matType_matName_variantObjectVariantTexture_MTL`.
- `matType` says what the material is, `matName` what it is for.
- The `_MTL` ending is what lets a script tell a material from a piece of geometry.

- `spaceMarine_metal_blueArmor_MTL`
- `tree01_organic_leaf_MTL`

## 09 HDAs

Rule - Houdini digital asset (reference only):
- pattern: `XXX_context_nameOfHDA.major.minor.hdanc`
- example: `ADP_sop_wheatTool.1.0.hdanc`
- `context`: the Houdini context: sop, lop, obj, dop, cop
- `major.minor`: Houdini's own versioning: 2.0 breaks, 1.1 adds
- Written in Houdini; ESCALE does not check it

- Versioning follows Houdini's own: `2.0` is a breaking change, `1.1` a minor one.
- Digital assets live in the project's `00_pipeline/HDA/` folder; ESCALE adds it to Houdini's search path, so every scene finds them.

- `ADP_sop_wheatTool.1.0.hdanc`
- `ADP_lop_folderGenerator.2.0.hdanc`

## 10 Renders and media

Rule - Render (can be changed):
- pattern: `[XXX_]entityName_identifier_v####[_type].$F4.exr`
- example: `ADP_sq0010_sh0020_beauty_v0003_rgba.1001.exr`
- `XXX`: the project's abbreviation
- `entityName`: the full name of the asset or shot
- `identifier`: the render layer or media identifier
- `v####`: the render's version, a counter
- `type`: the pass (rgba, depth…), when there is one
- `$F4`: the frame, written by the software that renders
- `exr`: the image format

- This is the name ESCALE gives when it is asked where a render goes (in Houdini: ESCALE › Copy Render Output Path). Frames you publish by hand on the Media page keep their own names.
- The project's abbreviation is not said twice: it is left out in front of an asset, whose name already carries it (`ADP_char_spaceMarine_beauty_v0003.1001.exr`).
- The frame number and the extension always close the name.

Identifiers:
| Family | Identifiers |
| --- | --- |
| 3D | `beauty` `char01` `char02` `env01` `env02` `env03` `fx01` `fx02` `denoise` |
| 2D | `slapComp` `wipComp` `rotoPrep` `roto` `finalComp` |
| Review | `QC` `comp` |

- `beauty` when there are no render layers; `char01`, `env01` (foreground), `env02` (middle), `env03` (background), `fx01`… one per layer; `denoise` for the denoised pass.
- A project adds its own identifiers on the Media page (New identifier › Custom): letters and digits, a letter first, no underscore.
- Each new publish under an identifier opens the next `v####` — one counter per identifier.

On disk: `<asset or shot>/renders/<identifier>/v####/`

Note: Movies `.mov .mp4 .avi .mkv .webm` and images `.exr .png .jpg .jpeg .tif .tiff` are listed; numbered frames are grouped as one render.

## 11 Software files

THE PROTOCOL is built on **11 softwares**. A task folder holds work files only, and ESCALE lists a file there only if it belongs to one of them; *All files* shows the rest.

The softwares THE PROTOCOL is built on:
| Software | Files | Used for |
| --- | --- | --- |
| Houdini | `.hip` `.hipnc` `.hiplc` `.hda` `.hdanc` `.hdalc` | Scene building (Solaris), FX, lookdev, rendering |
| Maya | `.ma` `.mb` | Modeling, rigging, animation |
| Blender | `.blend` | Modeling, sculpt, previs |
| 3ds Max | `.max` | Modeling |
| Mari | `.mri` | Texture painting |
| Substance Painter | `.spp` | Texture painting |
| Substance Designer | `.sbs` `.sbsar` | Procedural materials |
| InstaMAT | `.imat` `.instamat` `.imp` | Procedural materials |
| Photoshop | `.psd` `.psb` | Textures, matte painting, concept |
| Nuke | `.nk` `.nknc` `.nkind` | Compositing |
| DaVinci Resolve | `.drp` `.drt` `.dra` | Grading, conform, delivery |

- A work file named by the *Scene file* rule is a **version**: ESCALE saves the next one, publishes from it, and shows who saved it, when and why.
- A digital asset (`.hda`, `.sbsar`) is not a scene: it keeps its name and is listed without a version.
- Versions are never numbered by hand.

# Task statuses

## 12 Task statuses

One vocabulary for the state of a task — a department of an asset or a shot, or one task inside it — everywhere: in ESCALE, in reviews, in dailies. **8 statuses**, in the order the work goes through them.

The statuses:
| Status | Meaning | Counts for |
| --- | --- | --- |
| Todo | Not started | nothing |
| Ready | Ready to be picked up by someone | nothing |
| WIP | Actively working on it | half |
| Waiting For Approval | Uploaded and ready for supervisor review | three quarters |
| Retake | Changes requested — check the comment thread | half |
| Could Be Better | Approved, but can have a retake if we have budget and time | all of it |
| Done | Approved and complete | all of it |
| OMIT | We don't need this task anymore | left out of the count |

**How they flow.** Todo → Ready → WIP → Waiting For Approval → Done. A review answers with *Done*, *Retake* or *Could Be Better*: *Retake* sends the work back to *WIP*; *Could Be Better* is an approval — the work moves on, and the note stays as a retake to do if time allows. *OMIT* can be set from anywhere: the plan changed, the task is not needed any more.

- One status per task, never two.
- A status change is a message: a *Retake* without a comment is not a retake. Write what to change where the team reads it.
- Coordinators set *Ready* and *OMIT*.
- Artists set *WIP* and *Waiting For Approval*.
- Supervisors set *Retake*, *Could Be Better* and *Done*.
- ESCALE does not check who sets a status: anyone who opens the project can. The line above is the studio's habit.

**What ESCALE sets by itself.** A department with no version is *Todo*; with versions it is *WIP*; once one of its products is published it is *Done*. A status set by hand always wins over these. A task has the status of its department unless it is given its own.

- *Could Be Better* and *Done* mean **approved**: the scene files of that department read *Approved*.
- **Completion** of an asset or a shot: *Could Be Better* and *Done* count for all of it; *Waiting For Approval* counts for three quarters; *WIP* and *Retake* count for half; *Todo* and *Ready* count for nothing. *OMIT* departments are left out of the count.
- A status set by hand is kept in the asset's or shot's own `.escale.yaml`; *Automatic* in the status menu goes back to what ESCALE works out.

# Folder hierarchy

## 13 Project root

A project is one folder. Everything ESCALE needs is found from the folders below: **the folders are the database**, and the small `.escale.yaml` notes beside the files hold the rest (who, when, why, the statuses set by hand).

The project's folder:
- `00_pipeline/` - project_config.yaml, plugins, hooks, presets
  - `project_config.yaml` - the project's settings: names, folders, departments
  - `plugin/` - plugins for this project only (not read by ESCALE yet)
  - `hooks/` - small scripts to run at a save, a publish, an export (not read by ESCALE yet)
  - `presetScenes/` - template scenes, one subfolder per category; offered from a task folder's right-click menu
  - `HDA/` - Houdini digital assets for this project only; Houdini loads them when it is started from ESCALE
  - `customAssets/` - what the template scenes need to open complete (a light rig, a lookdev stage) (not read by ESCALE yet)
  - `commands/` - scripts to run by hand on the project (batch renames, batch exports) (not read by ESCALE yet)
  - `thumbnails/` - the project's own icons and logo (not read by ESCALE yet)
- `02_preproduction/` - what is made to build the film: design, storyboard, script
- `03_production/` - the folder ESCALE browses
  - `assets/` - one folder per asset category
    - `character/` - the `char` assets
    - `prop/` - the `prop` assets
    - `environment/` - the `env` assets
    - `cluster/` - the `clus` assets
    - `library/` - the `lib` assets
  - `shots/` - shots, grouped by sequence
    - `<sequence>/` - one folder per sequence
- `04_ressources/` - the project's Library: HDRIs, texture packs, references
- `05_deliverables/` - what is shown and delivered: edits, presentations, their updates
- `06_environment/` - variables and items shared with other projects

- `03_production` is the folder ESCALE browses; `00_pipeline` holds the project's settings.
- The folders ESCALE relies on are known by their **role**, not their name: a project may rename them (ESCALE › Settings › Project › Folder structure) and add its own. A folder is removed from there only when it is empty.

**Where resources go.** HDRIs, texture packs, scans, references: what the work leans on without being the work. They are kept at four levels, the closest to where they are used.

The Library's four levels:
| Level | Folder | For |
| --- | --- | --- |
| project | `04_ressources/<category>/` | everybody |
| sequence | `shots/<sequence>/_library/<category>/` | the shots of that sequence |
| shot | `<shot>/resources/<category>/` | that shot |
| asset | `<asset>/textures/<category>/` | that asset |

## 14 Asset folder

On disk: `03_production/assets/character/ADP_char_spaceMarine/`

Inside an asset:
- `.escale.yaml` - who made it and when, the statuses set by hand
- `export/` - publishes
  - `<product>/` - one folder per product
    - `v##/` - a major version; the files end with their minor
- `playblasts/` - previews and turntables (thumbnails)
- `renders/` - renders
  - `<identifier>/` - one folder per identifier
    - `v####/` - one folder per publish of that identifier
- `scenefiles/` - work files: <department>/<task>/
  - `modeling/` - a department
    - `main/` - a task
      - `ADP_char_spaceMarine_modeling_main_v02.001.hip` - a version
      - `.escale.yaml` - who saved each version, when, its comment
- `textures/` - textures — assets only
  - `v####/` - a texture set, versioned as a whole
  - `<category>/` - the asset's own resources (the Library)

- `scenefiles/<department>/<task>/` is where the work files are. Every department starts with a `main` task; departments are lowercase folders, the same word as in the file names.
- The departments of an asset in THE PROTOCOL: `modeling`, `rigging`, `texturing`, `lookdev`, `fur`.
- `export/` is where publishes go; a publish is what makes a department *Done*.
- An asset category may hold **sub-folders that group assets** (`crowd/elite/`), 6 levels at most. They never appear in a name: a folder named like an asset is an asset, anything else under a category is a sub-folder.

## 15 Shot folder

On disk: `03_production/shots/sq0010/sq0010_sh0020/`

Inside a shot:
- `.escale.yaml` - who made it and when, the statuses set by hand
- `export/` - publishes
  - `<product>/` - one folder per product
    - `v##/` - a major version; the files end with their minor
- `playblasts/` - previews and turntables (thumbnails)
- `renders/` - renders
  - `<identifier>/` - one folder per identifier
    - `v####/` - one folder per publish of that identifier
- `scenefiles/` - work files: <department>/<task>/
  - `animation/` - a department
    - `main/` - a task
      - `sq0010_sh0020_animation_main_v01.001.hip` - a version
      - `.escale.yaml` - who saved each version, when, its comment
- `resources/` - the shot's own resources (the Library)

- A shot is filed under its sequence. It has the same folders as an asset, **without `textures`**: a shot has no textures of its own.
- The departments of a shot in THE PROTOCOL: `layout`, `environment`, `mattepainting`, `cfx`, `fx`, `animation`, `lighting`, `compositing`.
- `_library/` beside the shots of a sequence holds the resources of that sequence (the underscore keeps it from being read as a shot).

## Changing the convention

The names on this page are not a description: they are what ESCALE writes and what it recognizes. Changing a rule changes the software's behaviour, for everyone who opens the project.

- New names only: From the change on, ESCALE writes the new names. It never renames what exists.
- Names are chosen once: The asset and shot patterns can change only while the project has no asset, no shot. After that they are locked.
- Nothing saved is lost: Scene files saved under an earlier pattern are still read and still count as versions.
- Read back or refused: A pattern is accepted only if ESCALE can read back the names it would write.
- Everyone, every tool: The convention is saved in the project: every artist, the Houdini nodes and DERIVE follow it at once.
- Scripts of your own: A script that reads names by itself does not follow: it has to be told.

Where: ESCALE › Settings › Project › Naming convention
