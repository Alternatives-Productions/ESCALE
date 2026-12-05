"""Base widgets for plugin pages.

A plugin's ``create_page(window)`` returns any ``QWidget`` with a ``render()``
method, but subclassing :class:`PluginPage` gives you the house layout for
free: path bar with breadcrumbs on top, a body, and an optional 340 px
inspector column on the right — the same shape as Media or Export.
"""

from __future__ import annotations

from qtpy.QtCore import Qt
from qtpy.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from escale.gui import theme
from escale.gui.widgets import EmptyState, PathBar, right_panels


class PluginPage(QWidget):
    """Path bar + body (+ inspector). Override :meth:`build` to add widgets
    and :meth:`refresh` to update them; the shell calls :meth:`render` on
    every state change."""

    def __init__(self, window, title: str, icon_name: str,
                 inspector: bool = False, parent=None):
        super().__init__(parent)
        self.win = window
        self.title = title
        self.icon_name = icon_name
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        main = QVBoxLayout()
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        self.pathbar = PathBar()
        self.pathbar.search.hide()
        main.addWidget(self.pathbar)
        self.body = QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(0)
        main.addLayout(self.body, 1)
        host = QWidget()
        host.setLayout(main)
        lay.addWidget(host, 1)
        self.side: QVBoxLayout | None = None
        if inspector:
            insp = QWidget()
            insp.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            insp.setObjectName("insp")
            insp.setStyleSheet(f"#insp {{ background: {theme.PANEL}; }}")
            self.side = QVBoxLayout(insp)
            self.side.setContentsMargins(0, 0, 0, 0)
            lay.addWidget(right_panels().grip_for(insp))    # its left edge: drag to resize
            lay.addWidget(insp)
        self.build()

    def build(self) -> None:
        """Create the page's widgets once (add them to ``self.body`` /
        ``self.side``)."""

    def refresh(self) -> None:
        """Update the widgets from ``self.win`` state (called by render)."""

    def crumbs(self) -> list[dict]:
        """Where the page is. The project is said by the left panel and the
        page by the tab bar: a plugin adds what it is showing (DERIVE: the
        asset or shot)."""
        return [{"label": self.title, "icon": self.icon_name}]

    def render(self) -> None:
        self.pathbar.set_crumbs(self.crumbs())
        self.refresh()


class PlaceholderPage(PluginPage):
    """Centered blurb + bullets + a 'Coming soon' pill, empty inspector."""

    def __init__(self, window, title: str, icon_name: str, blurb: str,
                 bullets: list[str], parent=None):
        self._blurb = blurb
        self._bullets = bullets
        super().__init__(window, title, icon_name, inspector=True, parent=parent)

    def build(self) -> None:
        self.body.addWidget(EmptyState(self.icon_name, self._blurb, title=self.title,
                                       bullets=self._bullets,
                                       pill_text="Coming soon"), 1)
        self.side.addWidget(EmptyState(
            self.icon_name, f"{self.title} details will appear here."))
