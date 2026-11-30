# repelly - https://github.com/m9o8/repelly
# Copyright (C) 2026 Moritz Peist
# SPDX-License-Identifier: GPL-3.0-or-later
# This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License, version 3 or later. See <https://www.gnu.org/licenses/>.

"""Turning a click on a label back into the label."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from repelly._output import META_KEY
from repelly._types import FigureLike

NAME_PREFIX = "repelly-"


@dataclass(frozen=True)
class ClickedLabel:
    """A label that was clicked, as returned by :func:`clicked_label`.

    Attributes
    ----------
    name:
        The ``name`` the labels were added under, or ``None``.
    layer:
        Position of the labels' ``add_text_repel`` call among the figure's
        calls, counting from 0.
    point:
        Position of the label's point: its row among the ``x`` and ``y`` given,
        or its point number in the trace when labelling traces.
    trace:
        Index of the labelled trace when labelling traces, else ``None``.
    id:
        The label's entry in ``ids``, or ``None`` when no ids were given.
    text:
        The label's text.
    x, y:
        The point the label belongs to, in data coordinates.
    """

    name: str | None
    layer: int
    point: int | None
    trace: int | None
    id: Any
    text: str
    x: Any
    y: Any


def clicked_label(
    fig: FigureLike, click: Mapping[str, Any] | None
) -> ClickedLabel | None:
    """Return the label a click event is about, or ``None``.

    Labels must have been added with ``clickable=True``.

    Parameters
    ----------
    fig:
        The figure the labels were added to, or its dict, such as a Dash
        graph's ``figure`` passed to a callback as ``State``.
    click:
        A Dash graph's ``clickAnnotationData``, the data of a Plotly
        ``plotly_clickannotation`` event, or the clicked annotation itself.
        ``None``, and clicks on annotations that are not repelly labels, give
        ``None``.
    """
    if not click:
        return None
    annotation = click.get("annotation", click)
    name = annotation.get("name") if isinstance(annotation, Mapping) else None
    if not isinstance(name, str) or not name.startswith(NAME_PREFIX):
        return None
    key, _, position = name[len(NAME_PREFIX) :].rpartition("-")
    if not position.isdigit():
        return None
    index = int(position)

    layers = _layers(fig)
    if key.isdigit():
        layer_index = int(key)
    else:
        names = [layer.get("name") for layer in layers]
        if key not in names:
            return None
        layer_index = names.index(key)
    if layer_index >= len(layers):
        return None
    layer = layers[layer_index]
    if index >= len(layer.get("text", ())):
        return None

    return ClickedLabel(
        name=layer.get("name"),
        layer=layer_index,
        point=_at(layer.get("point"), index),
        trace=_at(layer.get("trace"), index),
        id=_at(layer.get("ids"), index),
        text=_at(layer.get("text"), index),
        x=_at(layer.get("x"), index),
        y=_at(layer.get("y"), index),
    )


def _layers(fig: FigureLike) -> list[dict[str, Any]]:
    if isinstance(fig, Mapping):
        meta = (fig.get("layout") or {}).get("meta")
    else:
        meta = fig.layout.meta
    if not isinstance(meta, Mapping):
        return []
    return list((meta.get(META_KEY) or {}).get("layers", ()))


def _at(values: Any, index: int) -> Any:
    """The value for one label of a column stored as a list or a constant."""
    if isinstance(values, list):
        return values[index]
    return values
