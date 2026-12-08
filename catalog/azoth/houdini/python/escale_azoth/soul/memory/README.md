# The starting set of AZOTH's notebooks

AZOTH keeps two small notebooks for each artist, on their own machine:
`USER.md` (who it works with) and `MEMORY.md` (what it learned). The two
files here are what a notebook **starts with**: entries separated by a line
holding only `§`, as in the notebooks themselves.

They are given once. An entry the artist, or AZOTH, rewrites or removes
never comes back, and an entry added here later is given once to everybody.
What each notebook is for is written in `memory.py` (`TEMPLATE`): the same
lines guide AZOTH and are shown, greyed, where the artist writes.

This folder ships with the plugin: nothing private to a studio or a person
goes in it.

## A studio's own starting set

This folder is public, so it stays neutral. To start artists with notes of
your own, copy `USER.md` and `MEMORY.md` to a folder **outside the plugin**,
write in them, and point AZOTH at that folder: *Starting set* in AZOTH's
settings (one machine), or the `ESCALE_AZOTH_STARTER` variable (a whole
studio). Your folder then takes the place of this one.
