"""Shared by every test file: what keeps the test run light.

- **Windows are freed after each test.** A test that opens the main window
  closed it and left it in memory: over a whole run the windows piled up
  (more than a gigabyte), and each one still answered every event, so the
  tests got slower as they went.
- **Two labels**, put on by themselves: ``gui`` on a test that opens the
  interface, ``slow`` on one that takes long (the list below).

      pytest -m "not gui"       the rules only: seconds
      pytest -m "not slow"      everything but the long ones
      pytest                    everything, before a push
"""

from __future__ import annotations

import gc
import inspect
import sys

import pytest

# a test that asks for one of these opens the interface
GUI_FIXTURES = {"app", "win", "empty", "page", "qt"}
# what in a test's own lines says it opens the interface
GUI_WORDS = ("QApplication", "qtpy", "PySide")

# the tests that take three seconds or more (measured 2026-12-10): they draw
# the whole naming convention page, some at several widths. Add a name here
# when `pytest --durations=10` shows a new one.
SLOW = {
    "test_categories_from_the_section",
    "test_no_text_is_cut_whatever_the_width",
    "test_make_it_the_studio_default_from_settings",
    "test_rename_existing_files_from_the_page",
    "test_changing_a_rule_from_its_dialog",
    "test_the_version_and_the_render_are_changed_from_their_dialogs",
    "test_settings_shows_the_whole_convention_in_place",
    "test_no_card_of_the_page_is_squeezed",
}


def pytest_collection_modifyitems(items) -> None:
    for item in items:
        names = set(getattr(item, "fixturenames", ()))
        try:
            source = inspect.getsource(item.function)
        except (OSError, TypeError, AttributeError):
            source = ""
        if names & GUI_FIXTURES or any(word in source for word in GUI_WORDS):
            item.add_marker(pytest.mark.gui)
        if item.name.split("[")[0] in SLOW:
            item.add_marker(pytest.mark.slow)


def free_windows() -> None:
    """Close and delete every window the test left behind — now, not at the
    end of the run. Does nothing when no test has started Qt."""
    widgets = sys.modules.get("PySide6.QtWidgets")
    core = sys.modules.get("PySide6.QtCore")
    if widgets is None or core is None:
        return
    app = widgets.QApplication.instance()
    if app is None:
        return
    for window in app.topLevelWidgets():
        try:
            window.close()
            window.deleteLater()
        except RuntimeError:                 # already gone
            pass
    # deleteLater waits for an event loop: none runs between two tests
    app.sendPostedEvents(None, core.QEvent.Type.DeferredDelete.value)
    app.processEvents()
    gc.collect()


@pytest.fixture(autouse=True)
def _free_windows():
    yield
    free_windows()
