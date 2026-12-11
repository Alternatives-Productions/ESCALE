"""ESCALE inside Houdini.

This folder is the half of the Houdini plugin that Houdini itself runs. It
reaches Houdini through the package file ESCALE writes when the plugin is
switched on (see ``houdini_package.py`` next to ``plugin.py``):

- ``library``  — what can be imported: the project's assets, shots and their
  publishes. No Houdini, no Qt: plain ESCALE core.
- ``browser``  — the ESCALE Browser window (Qt only).
- ``importer`` — what the buttons of the ESC_import node do.
- ``packages`` — what ESC_assetPackage / ESC_shotPackage do: read the
  package of the scene's own asset or shot, by itself.
- ``writer``   — what the ESC_write node does: write a publish at the right
  place, from the scene's context.
- ``menu``     — what the ESCALE menu of Houdini's menu bar does: where am I,
  save as in ESCALE, version up, reload the project's colours (the menu
  file itself is written by ``houdini_package.py``).
- ``place``    — the Save As window: asset or shot, department, task (Qt only).
- ``build``    — makes the ESCALE nodes (a small .hda) with the user's own
  Houdini, so they fit its version and its license.
- ``startup``  — run by Houdini when it starts: loads the nodes.
- ``color``    — puts Houdini on the project's colour configuration: the
  OpenColorIO variables, then Houdini reads its configuration again.
"""

NODE_VERSION = "1.0"          # the ::1.0 of ESC_import::1.0
BUILD = 5                     # raise it whenever build.py changes the nodes
