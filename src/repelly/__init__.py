# repelly - https://github.com/m9o8/repelly
# Copyright (C) 2026 Moritz Peist
# SPDX-License-Identifier: GPL-3.0-or-later
# This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License, version 3 or later. See <https://www.gnu.org/licenses/>.

"""Repelling, non-overlapping text labels for Plotly figures."""

from repelly._api import add_label_repel, add_text_repel, remove_repel
from repelly._events import ClickedLabel, clicked_label
from repelly._figure import RepelFigure, as_repel_figure
from repelly._output import (
    patch_plotly,
    show,
    to_html,
    to_image,
    write_html,
    write_image,
)
from repelly._renderers import install as _install_renderers
from repelly._static import ChromeNotFoundError, bake

__version__ = "0.5.0"

__all__ = [
    "ChromeNotFoundError",
    "ClickedLabel",
    "RepelFigure",
    "__version__",
    "add_label_repel",
    "add_text_repel",
    "as_repel_figure",
    "bake",
    "clicked_label",
    "patch_plotly",
    "remove_repel",
    "show",
    "to_html",
    "to_image",
    "write_html",
    "write_image",
]

# Plotly's renderers then show the labels of any figure, not only a
# RepelFigure. Figures without labels are rendered exactly as before.
_install_renderers()
