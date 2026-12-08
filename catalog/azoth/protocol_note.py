"""THE PROTOCOL's own rules, written out for AZOTH — by ESCALE's code.

AZOTH reads a project's naming convention from ESCALE when it can
(``escale_azoth/pipeline.py``). When it cannot — a Houdini opened by hand,
a machine without ESCALE — it falls back to THE PROTOCOL's default rules,
from a note shipped among its documents:
``houdini/python/escale_azoth/soul/knowledge/escale/the-protocol.md``.

That note is **not written by hand**: :func:`text` is the page of
``core/convention_doc.py`` as plain text (``core/convention_text.py``),
under a title of its own. :func:`write` puts it in place; the plugin does it
each time it is switched on (so the note is the one of the ESCALE that is
running), and a test fails when the copy in the repository is not what the
code writes today. Run it by hand after a change of the page::

    PYTHONPATH=. python3 catalog/azoth/protocol_note.py
"""

from __future__ import annotations

from pathlib import Path

NOTE = (Path(__file__).resolve().parent / "houdini" / "python" / "escale_azoth" / "soul"
        / "knowledge" / "escale" / "the-protocol.md")
HEAD = """\
# THE PROTOCOL - the default naming, statuses and folders

These are THE PROTOCOL's own rules, as ESCALE applies them to a project that
changed nothing. A project may change its patterns, its folders and its
departments: when ESCALE can be reached, read the project's own rules with
`escale_convention` instead of this note. This note is written by ESCALE's
code, not by hand.

"""


def text() -> str:
    from escale.core import convention_text

    return HEAD + convention_text.for_project(None)


def write(target: Path | None = None) -> Path:
    target = NOTE if target is None else Path(target)
    new = text()
    try:
        if target.read_text(encoding="utf-8") == new:
            return target                         # nothing to do: leave the file alone
    except OSError:
        pass
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(new, encoding="utf-8")
    return target


if __name__ == "__main__":
    print(write())
