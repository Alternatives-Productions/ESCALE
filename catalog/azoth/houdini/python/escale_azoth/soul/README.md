# AZOTH's character and documents

Two things here are read by the model at the start of every chat:

- `SOUL.md` — who AZOTH is: its character, its way of answering, how it
  chooses between VEX and Python, which sources it trusts for what. This is
  the studio's own text.
- `knowledge/` — the documents AZOTH ships with (Markdown or plain text,
  sub-folders allowed). It finds them with its `docs_search` tool and reads
  them with `docs_read`; their titles are listed in its starting
  instructions. `knowledge/sources/` holds maps of outside documentation
  (a subject, the address of its page): no text of those sites is copied,
  AZOTH reads the page on the web when it needs it. `knowledge/escale/`
  says what ESCALE is.

Both are part of the plugin: they are not edited from the panel, and they
are published with it. How AZOTH *works* (its tools, the rules of the
gate) is not written here — that part is in `app.py`.
