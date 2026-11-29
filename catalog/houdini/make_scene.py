"""Run by *hython* (never by ESCALE's own Python): save an empty scene.

    hython make_scene.py /path/to/scene.hip

Houdini picks the extension its license allows (Apprentice always writes
``.hipnc``, Indie ``.hiplc``), so the file that appears may not carry the
extension asked for — the caller looks for ``<stem>.hip*``.
"""

import sys

import hou  # noqa: E402  (only exists inside Houdini's Python)

hou.hipFile.clear(suppress_save_prompt=True)
hou.hipFile.save(sys.argv[1], save_to_recent_files=False)
print(hou.hipFile.path())
