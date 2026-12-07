# AZOTH's character and documents

Two things here are read by the model at the start of every chat:

- `SOUL.md` — who AZOTH is: its character, its way of answering. The text
  in place is a short stand-in, meant to be replaced once by the studio's
  own.
- `knowledge/` — the documents AZOTH ships with (Markdown or plain text,
  sub-folders allowed). It finds them with its `docs_search` tool and reads
  them with `docs_read`; their titles are listed in its starting
  instructions.

Both are part of the plugin: they are not edited from the panel, and they
are published with it. How AZOTH *works* (its tools, the rules of the
gate) is not written here — that part is in `app.py`.
