# repelly - https://github.com/m9o8/repelly
# Copyright (C) 2026 Moritz Peist
# SPDX-License-Identifier: GPL-3.0-or-later
# This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License, version 3 or later. See <https://www.gnu.org/licenses/>.

"""A Figure subclass whose output methods include the repelly runtime."""

from __future__ import annotations

from typing import Any

import plotly.graph_objects as go

from repelly import _output


class RepelFigure(go.Figure):
    """A ``go.Figure`` whose output methods always include its repelling labels.

    Display works for any figure once repelly is imported, so this class
    matters for ``to_html``, ``write_html``, ``to_image`` and ``write_image``,
    which Plotly does not route through its renderers.
    """

    def show(self, *args: Any, **kwargs: Any) -> None:
        return _output.show(self, *args, **kwargs)

    def to_html(self, *args: Any, **kwargs: Any) -> str:
        return _output.to_html(self, *args, **kwargs)

    def write_html(self, *args: Any, **kwargs: Any) -> Any:
        return _output.write_html(self, *args, **kwargs)

    def to_image(self, *args: Any, **kwargs: Any) -> bytes:
        return _output.to_image(self, *args, **kwargs)

    def write_image(self, *args: Any, **kwargs: Any) -> Any:
        return _output.write_image(self, *args, **kwargs)


def as_repel_figure(fig: go.Figure, *, copy: bool = False) -> RepelFigure:
    """Return ``fig`` as a :class:`RepelFigure`.

    Useful after operations that return a plain ``go.Figure``, such as
    ``go.Figure(repel_fig)``, when you want its ``write_html`` or
    ``write_image`` methods. The labels live in ``layout.meta``, so nothing is
    lost by the conversion.
    """
    if isinstance(fig, RepelFigure) and not copy:
        return fig
    return RepelFigure(fig)
