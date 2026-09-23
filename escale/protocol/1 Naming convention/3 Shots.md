# Shots

**Pattern:** `sq####_sh####`

- Sequences and shots are numbered **by tens** (`0010`, `0020`, `0030`…),
  which leaves room to insert a shot between two existing ones
  (`sh0015` between `sh0010` and `sh0020`) without renumbering.
- The shot name always carries its sequence: `sq0010_sh0010` is unique
  across the whole project.

**Examples**

- `sq0010_sh0010` — first shot of the first sequence
- `sq0010_sh0020` — second shot
- `sq0020_sh0010` — first shot of the second sequence

## On disk

`03_Production/Shots/<sq####>/<sq####_sh####>/` with the entity subfolders
(`Scenefiles`, `Export`, `Renders`, `Playblasts`).
