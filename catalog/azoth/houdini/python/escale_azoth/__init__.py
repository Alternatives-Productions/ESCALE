"""AZOTH inside Houdini — an assistant that reads the scene.

This folder is the half of the AZOTH plugin that Houdini itself runs. It
needs nothing but Python's own library and the Qt that Houdini ships: no
install, no ESCALE code — it also runs in a Houdini opened by hand.

- ``settings``  — the user's choices (which model, the keys, the doc sites),
  one file per user, outside any project.
- ``memory``    — the two small notebooks AZOTH keeps between sessions.
- ``gate``      — every change waits here: asked first, or applied at once.
- ``providers`` — how to talk to Claude, OpenAI, Infomaniak or a local model.
- ``agent``     — the loop: the model asks for a tool, the tool answers, again.
- ``scene``     — what AZOTH can read in Houdini (nodes, wires, errors…).
- ``actions``   — what AZOTH can change, always through the gate.
- ``docs``      — Houdini's own help, and the documents given to AZOTH.
- ``web``       — reading a page of a documentation site.
- ``tools``     — the list of tools, each with its description for the model.
- ``app``       — puts everything together; one session per Houdini.
- ``mcp_door``  — lets an outside application use the same tools (MCP).
- ``panel``     — the chat panel (Qt only).
- ``soul/``     — AZOTH's character and the documents it ships with.
"""

VERSION = "0.1.0"
NAME = "AZOTH"
