"""DERIVE's exceptions — every one carries the node it is about, if any."""

from __future__ import annotations

from escale.core.exceptions import EscaleError


class DeriveError(EscaleError):
    """Base error. *node* is the name of the node at fault (or empty);
    *text* is the message without the node's name in front."""

    def __init__(self, message: str, node: str = ""):
        self.node = node
        self.text = message
        super().__init__(f"{node}: {message}" if node else message)


class GraphError(DeriveError):
    """The graph file or its wiring is invalid (unknown node, cycle…)."""


class CookError(DeriveError):
    """A node could not build its layer."""


class WriteError(DeriveError):
    """A layer could not be written or published."""
