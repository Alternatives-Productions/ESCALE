"""USD Layering — placeholder page until the layer-stack view is built."""

from escale.gui.plugin_page import PlaceholderPage


def create_page(window):
    return PlaceholderPage(
        window, "USD Layering", "stack",
        "Inspect and arrange the USD layer stack for a shot or asset: "
        "which department publishes sit on top, what overrides what, "
        "and where a value comes from.",
        ["Layer stack per entity", "Opinion strength & overrides",
         "Compose a shot from department layers"])
