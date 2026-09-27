# Software & file types

The software THE PROTOCOL is built on and the **work files** each one writes.
ESCALE lists a file in a task folder only if it is one of these types — badged
with its software whether or not its name follows the convention. Any other
file type (caches, images, text…) stays out of the Production browser: those
belong in `export/`, `renders/`, `playblasts/` or `textures/`, not in
`scenefiles/`.

| Software | Files ESCALE recognizes | Used for |
| --- | --- | --- |
| **Houdini** | `.hip` `.hipnc` `.hiplc` · HDAs `.hda` `.hdanc` `.hdalc` | Scene building (Solaris), FX, lookdev, rendering |
| **Maya** | `.ma` `.mb` | Modeling, rigging, animation |
| **Blender** | `.blend` | Modeling, sculpt, previs |
| **3ds Max** | `.max` | Modeling |
| **Mari** | `.mri` | Texture painting |
| **Substance Painter** | `.spp` | Texture painting |
| **Substance Designer** | `.sbs` `.sbsar` | Procedural materials |
| **InstaMAT** | `.imat` `.instamat` `.imp` | Procedural materials |
| **Photoshop** | `.psd` `.psb` | Textures, matte painting, concept |
| **Nuke** | `.nk` `.nknc` `.nkind` | Compositing |
| **DaVinci Resolve** | `.drp` `.drt` `.dra` | Grading, conform, DCP |

## Rules

1. **`scenefiles/<department>/<task>/` holds work files only** — one of the
   types above.
2. A work file named `entity_department_task_v2.0.1.ext` is a **version**:
   ESCALE can save the next one, publish from it, show who / when / comment.
   A file that does not follow the pattern is **listed but not versioned** —
   tick *All files* to see it; rename it or save a version from it to bring
   it into the flow.
3. Versions are never numbered by hand.
