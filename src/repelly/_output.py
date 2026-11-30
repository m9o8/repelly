# repelly - https://github.com/m9o8/repelly
# Copyright (C) 2026 Moritz Peist
# SPDX-License-Identifier: GPL-3.0-or-later
# This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License, version 3 or later. See <https://www.gnu.org/licenses/>.

"""Output functions that include repelling labels for any figure.

The label configuration lives in ``layout.meta``, so it survives any copy of a
figure. What a plain Plotly output path leaves out is the script that places the
labels, or for static images the solve itself. These functions add that, and
accept a ``go.Figure``, a ``RepelFigure`` or a figure dict alike.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any

import plotly.graph_objects as go
import plotly.io as pio

from repelly._runtime import merge_post_script

META_KEY = "repelly"

# Plotly's own output functions, kept before patch_plotly can replace them, so
# that repelly never calls itself through a patched name.
PLOTLY_IO: dict[str, Callable[..., Any]] = {
    name: getattr(pio, name)
    for name in ("to_html", "write_html", "to_image", "write_image")
}


def has_labels(fig: Any) -> bool:
    """Return whether ``fig``, a figure or figure dict, has repelly labels."""
    if isinstance(fig, dict):
        layout = fig.get("layout")
        meta = layout.get("meta") if isinstance(layout, dict) else None
    else:
        meta = getattr(getattr(fig, "layout", None), "meta", None)
    return isinstance(meta, dict) and META_KEY in meta


def show(fig: Any, renderer: str | None = None, validate: bool = True, **kwargs: Any):
    """Show ``fig`` with its labels, like ``plotly.io.show``.

    Importing repelly already makes ``plotly.io.show`` and ``Figure.show``
    render labels with Plotly's built-in renderers. This function also picks up
    renderers registered after repelly was imported.
    """
    from repelly._renderers import install, without_html_alternatives

    install()
    if has_labels(fig):
        renderer = without_html_alternatives(renderer)
    return pio.show(fig, renderer=renderer, validate=validate, **kwargs)


def to_html(fig: Any, *args: Any, **kwargs: Any) -> str:
    """Return HTML for ``fig`` that places its labels, like ``plotly.io.to_html``.

    Takes the same arguments as ``plotly.io.to_html``. A ``post_script`` you
    pass runs after repelly's own.
    """
    return _call_html("to_html", fig, args, kwargs)


def write_html(fig: Any, *args: Any, **kwargs: Any) -> Any:
    """Write HTML for ``fig`` that places its labels, like ``plotly.io.write_html``.

    Takes the same arguments as ``plotly.io.write_html``. A ``post_script`` you
    pass runs after repelly's own.
    """
    return _call_html("write_html", fig, args, kwargs)


def to_image(fig: Any, *args: Any, **kwargs: Any) -> bytes:
    """Return a static image of ``fig`` with its labels, like ``plotly.io.to_image``.

    Labels are solved in headless Chrome at the size the image is drawn. Takes
    the same arguments as ``plotly.io.to_image``.
    """
    return _call_image("to_image", fig, args, kwargs)


def write_image(fig: Any, *args: Any, **kwargs: Any) -> Any:
    """Write a static image of ``fig`` with its labels, like ``plotly.io.write_image``.

    Labels are solved in headless Chrome at the size the image is drawn. Takes
    the same arguments as ``plotly.io.write_image``.
    """
    return _call_image("write_image", fig, args, kwargs)


def patch_plotly(enable: bool = True) -> None:
    """Make Plotly's own HTML and image export include repelly labels.

    Importing repelly already makes display work for any figure. Plotly's HTML
    and image export do not go through its renderers, so for a plain
    ``go.Figure`` they still leave the labels out. After this call,
    ``plotly.io.to_html``, ``write_html``, ``to_image`` and ``write_image``, and
    the figure methods of the same names, include them. Figures without labels
    are exported exactly as before.

    Code that imported one of these functions by name before the call, as in
    ``from plotly.io import write_html``, keeps Plotly's original.

    Parameters
    ----------
    enable:
        ``False`` restores Plotly's original functions.
    """
    replacements = {
        "to_html": to_html,
        "write_html": write_html,
        "to_image": to_image,
        "write_image": write_image,
    }
    for name, original in PLOTLY_IO.items():
        setattr(pio, name, replacements[name] if enable else original)


def _bind(name: str, fig: Any, args: tuple[Any, ...], kwargs: dict[str, Any]):
    function = PLOTLY_IO[name]
    return function, inspect.signature(function).bind(fig, *args, **kwargs)


def _call_html(
    name: str, fig: Any, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> Any:
    function, bound = _bind(name, fig, args, kwargs)
    if has_labels(fig):
        bound.arguments["post_script"] = merge_post_script(
            bound.arguments.get("post_script")
        )
    return function(*bound.args, **bound.kwargs)


def _call_image(
    name: str, fig: Any, args: tuple[Any, ...], kwargs: dict[str, Any]
) -> Any:
    # Binding picks up a size passed by position, as in
    # ``to_image(fig, "png", 800, 600)``.
    function, bound = _bind(name, fig, args, kwargs)
    if has_labels(fig):
        from repelly._static import bake

        bound.arguments["fig"] = bake(
            figure_from(fig),
            width=bound.arguments.get("width"),
            height=bound.arguments.get("height"),
        )
    return function(*bound.args, **bound.kwargs)


def figure_from(fig: Any) -> go.Figure:
    """Return ``fig`` as a ``go.Figure``, dropping keys a figure dict may carry.

    Plotly's mimetype renderer adds a ``config`` entry to the dict it is given,
    which ``go.Figure`` would reject.
    """
    if isinstance(fig, go.Figure):
        return fig
    if isinstance(fig, dict):
        fig = {key: fig[key] for key in ("data", "layout", "frames") if key in fig}
    return go.Figure(fig)
