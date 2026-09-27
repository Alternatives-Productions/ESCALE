# HDAs

**Pattern:** `XXX_context_nameOfHDA.major.minor.hdanc`

- `context` is the Houdini context the asset lives in: `sop`, `lop`, `obj`,
  `dop`, `cop`…
- Versioning follows Houdini's own convention: `2.0` is a major (breaking)
  change, `1.1` a minor one.
- Digital assets are stored in the project's `00_pipeline/HDA/` folder so every
  scene finds them.

**Examples**

- `JRN_sop_wheatTool.1.0.hdanc`
- `OSM_lop_folderGenerator.2.0.hdanc`
