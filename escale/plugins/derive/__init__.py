"""DERIVE — ESCALE's USD plugin: a node graph that builds USD packages.

The modules here are Qt-free (``plugin.py`` aside) so the same graph cooks in
the app, on the command line (``python -m escale.plugins.derive``) and, later,
inside a DCC. USD comes from the ``usd-core`` package; everything that needs
it imports ``pxr`` itself, so the plugin still loads without it.
"""
