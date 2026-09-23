"""Macro — placeholder page until the macro recorder is built."""

from escale.gui.plugin_page import PlaceholderPage


def create_page(window):
    return PlaceholderPage(
        window, "Macro", "macro",
        "Record and run repeatable pipeline actions — batch saves, "
        "publishes, renames — across many assets or shots at once.",
        ["Record a sequence of actions", "Run on a selection of entities",
         "Schedule or trigger from events"])
