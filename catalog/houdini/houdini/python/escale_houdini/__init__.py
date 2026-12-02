"""ESCALE inside Houdini.

This folder is the half of the Houdini plugin that Houdini itself runs. It
reaches Houdini through the package file ESCALE writes when the plugin is
switched on (see ``houdini_package.py`` next to ``plugin.py``):

- ``library``  — what can be imported: the project's assets, shots and their
  publishes. No Houdini, no Qt: plain ESCALE core.
- ``browser``  — the ESCALE Browser window (Qt only).
- ``importer`` — what the buttons of the ESCALE Importer node do.
- ``build``    — makes the ESCALE nodes (a small .hda) with the user's own
  Houdini, so they fit its version and its license.
- ``startup``  — run by Houdini when it starts: loads the nodes.
"""

NODE_VERSION = "1.0"          # the ::1.0 of escale::importer::1.0
BUILD = 3                     # raise it whenever build.py changes the nodes
