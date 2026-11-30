# repelly - https://github.com/m9o8/repelly
# Copyright (C) 2026 Moritz Peist
# SPDX-License-Identifier: GPL-3.0-or-later
# This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License, version 3 or later. See <https://www.gnu.org/licenses/>.

"""Public functions that add repelling labels to a figure."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import numbers
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

import plotly.graph_objects as go

from repelly._figure import RepelFigure, as_repel_figure
from repelly._output import META_KEY
from repelly._renderers import install as _install_renderers
from repelly._types import (
    Alignment,
    Column,
    Direction,
    Event,
    FigureLike,
    IntoDataFrame,
    Limits,
    Selector,
    TraceFunction,
)

SCHEMA_VERSION = 1
EVENTS = ("render", "zoom", "resize", "frame")
SUPPORTED_TRACES = ("scatter", "scattergl")
DIRECTIONS = ("both", "x", "y")
ALIGNMENTS = ("left", "center", "right")
TRACE_COLOR = "trace"
NAME_PREFIX = "repelly-"
# Parameters that take one value per label, and so may name a column of data.
_COLUMN_PARAMETERS = (
    "x",
    "y",
    "text",
    "frame",
    "priority",
    "visible",
    "direction",
    "color",
    "nudge_x",
    "nudge_y",
    "hovertext",
    "ids",
)

_DEFAULT_SEGMENT = {"color": "rgba(90,90,90,0.7)", "width": 1}
_DEFAULT_LABEL = {
    "bgcolor": "rgba(255,255,255,0.9)",
    "bordercolor": "rgba(0,0,0,0.3)",
    "borderwidth": 1,
    "borderpad": 3,
}


def add_text_repel(
    fig: FigureLike,
    x: Column | None = None,
    y: Column | None = None,
    text: Column | TraceFunction | None = None,
    *,
    data: IntoDataFrame | None = None,
    name: str | None = None,
    row: int | None = None,
    col: int | None = None,
    secondary_y: bool | None = None,
    xref: str | None = None,
    yref: str | None = None,
    selector: Selector = None,
    frame: Column | None = None,
    priority: Column | TraceFunction | None = None,
    visible: Column | TraceFunction | None = None,
    force: float = 1.0,
    force_pull: float = 1.0,
    box_padding: float = 2.0,
    point_padding: float = 2.0,
    direction: Direction | Column | TraceFunction = "both",
    color: str | Column | TraceFunction | None = None,
    nudge_x: float | Column | TraceFunction = 0.0,
    nudge_y: float | Column | TraceFunction = 0.0,
    xlim: Limits = None,
    ylim: Limits = None,
    hovertext: Column | TraceFunction | None = None,
    hoverlabel: Mapping[str, Any] | None = None,
    clickable: bool = False,
    ids: Column | TraceFunction | None = None,
    max_iter: int = 400,
    max_time_ms: float = 40.0,
    initial_max_time_ms: float = 250.0,
    max_overlaps: int | None = 10,
    max_labels: int | None = None,
    seed: int = 42,
    min_segment_length: float = 6.0,
    prefer_sides: bool = True,
    avoid_points: bool = True,
    avoid_lines: bool = True,
    avoid_layout: bool = True,
    drop_unresolved: bool = False,
    font: Mapping[str, Any] | None = None,
    segment: Mapping[str, Any] | None = None,
    align: Alignment = "center",
    on: Event | Iterable[Event] | None = None,
) -> RepelFigure:
    """Return a copy of ``fig`` with repelling text labels added.

    Labels are positioned in the browser and re-solved as the viewport changes.
    The returned figure must be kept: the labels are stored in it.

    Coordinates come from one of two places:

    * Explicit: pass ``x``, ``y`` and ``text``, as values or, with ``data``, as
      column names. Use ``row``/``col`` or ``xref``/``yref`` to target a
      subplot.
    * From traces: omit ``x`` and ``y`` to label the points of existing scatter
      traces, which is what you want for ``plotly.express`` facets and
      animations. Labels hide along with their trace. ``text`` then defaults to
      each trace's ``text`` (or ``hovertext``), and may be a function of the
      trace. ``selector``, ``row`` and ``col`` narrow down the traces.

    Parameters
    ----------
    fig:
        The figure to label, or a figure dict such as a Dash callback receives.
        It is not modified.
    x, y:
        Label anchors in data coordinates.
    text:
        Label strings. Empty or missing entries get no label.
    data:
        A data frame, such as pandas, polars or pyarrow, whose column names may
        then be passed for ``x``, ``y``, ``text`` and the other parameters that
        take one value per label. ``direction`` and ``color`` read a column only
        when the string is not one of their own values: ``"x"`` is a direction
        and ``"red"`` a colour unless ``data`` has a column of that name, in
        which case ``color`` reads the column and ``direction`` does not.
    name:
        Name of this set of labels. Adding labels under a name that is already
        in the figure replaces those labels, which suits Dash callbacks that
        update one set; :func:`remove_repel` removes them by name. Names cannot
        consist of digits only.
    row, col, secondary_y, xref, yref:
        Target subplot. Defaults to the primary ``x``/``y`` axes.
    selector:
        Trace filter, as for ``Figure.select_traces``, in from-traces mode.
    frame:
        Animation frame name for each label, in explicit mode. From-traces mode
        reads ``fig.frames`` instead.
    priority:
        Higher values are kept first when labels are culled. A sequence, or in
        from-traces mode a function of the trace.
    visible:
        Boolean mask of labels to show. A hidden label's point still keeps
        other labels away if it is drawn as a marker (see ``avoid_points``). A
        sequence, or in from-traces mode a function of the trace.
    force:
        How strongly overlapping labels separate. Each overlapping pair uses
        the average of its two labels' values, limited to 0.05 to 1.
    force_pull:
        How strongly labels are drawn back towards their anchors.
    box_padding, point_padding:
        Gaps in pixels around each label box and around each point.
    direction:
        Axes labels may move along: ``"both"``, ``"x"`` or ``"y"``. One value, a
        sequence with one per label, or in from-traces mode a function of the
        trace.
    color:
        Text colour, overriding ``font["color"]``. One colour, a sequence with
        one per label, or in from-traces mode a function of the trace. In
        from-traces mode, ``"trace"`` uses each point's marker colour.
    nudge_x, nudge_y:
        Preferred offset of the label from its point, in pixels, with positive
        values moving right and up. One value, a sequence with one per label, or
        in from-traces mode a function of the trace.
    xlim, ylim:
        ``(low, high)`` data values the label must stay within, on top of the
        plot area. Use ``None`` for a side with no limit.
    hovertext:
        Text shown when the pointer is over a label, one per label; empty
        entries show none. A sequence, or in from-traces mode a function of the
        trace. Like label text, it may contain Plotly's HTML-like tags.
    hoverlabel:
        Style of that hover text: Plotly's annotation ``hoverlabel``, such as
        ``{"bgcolor": "white", "font": {"size": 12}}``.
    clickable:
        Make labels respond to clicks. Plotly then fires
        ``plotly_clickannotation``, which Dash reports as the graph's
        ``clickAnnotationData``; :func:`clicked_label` turns that into the
        clicked label.
    ids:
        A value per label that :func:`clicked_label` reports, such as a row
        key. A sequence, or in from-traces mode a function of the trace.
    max_iter, max_time_ms:
        Iteration and time limits for one solve, in milliseconds for the time.
        Calls sharing a subplot are solved together, using the largest limits
        among them.
    initial_max_time_ms:
        Time limit when labels are first placed. Later solves start from the
        previous positions and need less, so they use ``max_time_ms``.
    max_overlaps:
        Drop a label that starts on top of more than this many higher-priority
        labels. ``None`` keeps every label. Applies to this call's labels.
    max_labels:
        Show at most this many of this call's labels per subplot, by priority.
    seed:
        Random seed, which makes placement reproducible. Calls sharing a
        subplot use the seed of the first call.
    min_segment_length:
        Hide the connector when the label is closer than this many pixels.
    prefer_sides:
        Place each label right beside its point where there is room, trying
        east, north, west and south, then the diagonals. Labels in a crowd,
        and those with no room beside their point, are repelled as usual,
        then moved beside their point if the solve left room there. ``False`` repels every label, for the free-form
        look of ggrepel.
    avoid_points:
        Keep labels off every marker in the subplot, labelled or not.
    avoid_lines:
        Keep labels off the lines of line traces in the subplot, including the
        line through a label's own point.
    avoid_layout:
        Keep labels off the figure's own annotations, the outlines of its
        shapes, such as threshold lines, and a legend inside the plot. Filled
        shapes without an outline, such as shaded bands, may be covered.
    drop_unresolved:
        Hide labels that still overlap another label after solving.
    font:
        Plotly annotation font, for example ``{"size": 13, "color": "navy"}``.
    segment:
        Connector style: ``color``, ``width``, ``arrowhead``, ``arrowsize``.
    align:
        How the lines of a multi-line label line up: ``"left"``, ``"center"``
        or ``"right"``. Lines are separated with ``<br>`` in the text.
    on:
        Events that re-solve the labels: any of ``"render"``, ``"zoom"``,
        ``"resize"``, ``"frame"``. This applies to the whole figure, not just
        this call's labels. ``None`` keeps what an earlier call set, or all
        events on the first call; any other value replaces it. The first
        render is always solved.
    """
    return _add_layer(**locals(), label=None)


def add_label_repel(
    fig: FigureLike,
    x: Column | None = None,
    y: Column | None = None,
    text: Column | TraceFunction | None = None,
    *,
    label: Mapping[str, Any] | None = None,
    data: IntoDataFrame | None = None,
    name: str | None = None,
    row: int | None = None,
    col: int | None = None,
    secondary_y: bool | None = None,
    xref: str | None = None,
    yref: str | None = None,
    selector: Selector = None,
    frame: Column | None = None,
    priority: Column | TraceFunction | None = None,
    visible: Column | TraceFunction | None = None,
    force: float = 1.0,
    force_pull: float = 1.0,
    box_padding: float = 2.0,
    point_padding: float = 2.0,
    direction: Direction | Column | TraceFunction = "both",
    color: str | Column | TraceFunction | None = None,
    nudge_x: float | Column | TraceFunction = 0.0,
    nudge_y: float | Column | TraceFunction = 0.0,
    xlim: Limits = None,
    ylim: Limits = None,
    hovertext: Column | TraceFunction | None = None,
    hoverlabel: Mapping[str, Any] | None = None,
    clickable: bool = False,
    ids: Column | TraceFunction | None = None,
    max_iter: int = 400,
    max_time_ms: float = 40.0,
    initial_max_time_ms: float = 250.0,
    max_overlaps: int | None = 10,
    max_labels: int | None = None,
    seed: int = 42,
    min_segment_length: float = 6.0,
    prefer_sides: bool = True,
    avoid_points: bool = True,
    avoid_lines: bool = True,
    avoid_layout: bool = True,
    drop_unresolved: bool = False,
    font: Mapping[str, Any] | None = None,
    segment: Mapping[str, Any] | None = None,
    align: Alignment = "center",
    on: Event | Iterable[Event] | None = None,
) -> RepelFigure:
    """Like :func:`add_text_repel`, with labels drawn on a filled box.

    ``label`` overrides the box style with any of ``bgcolor``, ``bordercolor``,
    ``borderwidth`` and ``borderpad``. Every other parameter is as for
    :func:`add_text_repel`.
    """
    options = dict(locals())
    unknown = set(label or ()) - set(_DEFAULT_LABEL)
    if unknown:
        raise ValueError(f"unknown label style keys: {sorted(unknown)}")
    options["label"] = {**_DEFAULT_LABEL, **dict(label or {})}
    return _add_layer(**options)


# Parameters handed to the browser solver as they are, after validation.
_SOLVER_OPTIONS = (
    "force",
    "force_pull",
    "box_padding",
    "point_padding",
    "max_iter",
    "max_time_ms",
    "initial_max_time_ms",
    "max_overlaps",
    "max_labels",
    "seed",
    "min_segment_length",
    "prefer_sides",
    "avoid_points",
    "avoid_lines",
    "avoid_layout",
    "drop_unresolved",
)


def _add_layer(
    fig: FigureLike,
    x: Any,
    y: Any,
    text: Any,
    *,
    data: Any,
    name: str | None,
    label: Mapping[str, Any] | None,
    row: int | None,
    col: int | None,
    secondary_y: bool | None,
    xref: str | None,
    yref: str | None,
    selector: Any,
    frame: Any,
    priority: Any,
    visible: Any,
    direction: Any,
    color: Any,
    nudge_x: Any,
    nudge_y: Any,
    xlim: Any,
    ylim: Any,
    hovertext: Any,
    hoverlabel: Mapping[str, Any] | None,
    clickable: bool,
    ids: Any,
    font: Mapping[str, Any] | None,
    segment: Mapping[str, Any] | None,
    align: str,
    on: str | Iterable[str] | None,
    **solver: Any,
) -> RepelFigure:
    """Shared body of the public functions, which pass every parameter."""
    result = _as_repel_copy(fig)
    if (x is None) != (y is None):
        raise ValueError("pass both x and y, or neither to label existing traces")

    name = _validate_name(name)
    events = None if on is None else _validate_events(on)
    if align not in ALIGNMENTS:
        raise ValueError(f"align must be 'left', 'center' or 'right', got {align!r}")
    if not isinstance(clickable, bool):
        raise TypeError("clickable must be True or False")
    if hoverlabel is not None and not isinstance(hoverlabel, Mapping):
        raise TypeError("hoverlabel must be a dict of Plotly hoverlabel properties")
    solver = _validate_solver(solver)
    limits = {
        "xlim": _validate_limit(xlim, "xlim"),
        "ylim": _validate_limit(ylim, "ylim"),
    }

    per_label = {
        "x": x,
        "y": y,
        "text": text,
        "frame": frame,
        "priority": priority,
        "visible": visible,
        "direction": direction,
        "color": color,
        "nudge_x": nudge_x,
        "nudge_y": nudge_y,
        "hovertext": hovertext,
        "ids": ids,
    }
    if data is not None:
        if x is None:
            raise ValueError(
                "data needs x and y, as column names or values; to label "
                "existing traces, omit data"
            )
        per_label = _read_columns(data, per_label)
    elif x is not None:
        _reject_column_names(per_label)

    nudges = {"nudge_x": per_label["nudge_x"], "nudge_y": per_label["nudge_y"]}
    extras = {"hovertext": per_label["hovertext"], "ids": per_label["ids"]}
    if x is None:
        if frame is not None:
            raise ValueError("frame is read from fig.frames when labelling traces")
        if xref is not None or yref is not None or secondary_y is not None:
            raise ValueError("xref, yref and secondary_y need explicit x and y")
        columns = _columns_from_traces(
            result,
            text,
            priority,
            visible,
            direction,
            color,
            nudges,
            extras,
            selector,
            row,
            col,
        )
    else:
        if selector is not None:
            raise ValueError("selector only applies when x and y are omitted")
        if per_label["text"] is None:
            raise ValueError("text is required when x and y are given")
        refs = _resolve_refs(result, row, col, secondary_y, xref, yref)
        columns = _columns_from_arrays(
            per_label["x"],
            per_label["y"],
            per_label["text"],
            refs,
            per_label["frame"],
            per_label["priority"],
            per_label["visible"],
            per_label["direction"],
            per_label["color"],
            nudges,
            extras,
        )

    layer = _build_layer(_drop_unlabelled(columns), label, font, segment, solver)
    if align != "center":
        layer["align"] = align
    layer.update({key: value for key, value in limits.items() if value is not None})
    if hoverlabel:
        layer["hoverlabel"] = dict(hoverlabel)
    if clickable:
        layer["clickable"] = True
    else:
        layer.pop("point", None)
    if name is not None:
        layer["name"] = name
    _store_layer(result, layer, events)
    # Picks up renderers registered since the last call, so that showing the
    # figure works with them too.
    _install_renderers()
    return result


def _as_repel_copy(fig: FigureLike) -> RepelFigure:
    """Return a RepelFigure copy of a figure or figure dict."""
    if isinstance(fig, go.Figure):
        return as_repel_figure(fig, copy=True)
    if isinstance(fig, Mapping):
        return RepelFigure(dict(fig))
    raise TypeError(f"fig must be a plotly Figure or dict, got {type(fig).__name__}")


def _validate_name(name: Any) -> str | None:
    if name is None:
        return None
    if not isinstance(name, str) or not name:
        raise TypeError("name must be a non-empty string")
    if name.isdigit():
        raise ValueError(
            "name cannot consist of digits only; those identify unnamed labels"
        )
    return name


def _read_columns(data: Any, per_label: dict[str, Any]) -> dict[str, Any]:
    """Replace column names in ``per_label`` with that column's values."""
    import narwhals as nw

    try:
        frame = nw.from_native(data, eager_only=True)
    except TypeError as error:
        hint = (
            "; call .collect() on a lazy frame first"
            if hasattr(data, "collect")
            else ""
        )
        raise TypeError(
            f"data must be a data frame such as pandas, polars or pyarrow, "
            f"got {type(data).__name__}{hint}"
        ) from error
    columns = list(frame.columns)
    resolved = dict(per_label)
    for parameter, spec in per_label.items():
        if not isinstance(spec, str):
            continue
        if parameter == "direction" and spec in DIRECTIONS:
            continue
        if spec in columns:
            resolved[parameter] = frame[spec].to_list()
        elif parameter not in ("direction", "color"):
            raise ValueError(
                f"{parameter}={spec!r} is not a column of data; "
                f"its columns are {columns}"
            )
    return resolved


def _reject_column_names(per_label: dict[str, Any]) -> None:
    """Explain a column name passed without ``data``."""
    for parameter in ("x", "y", "text", "frame", "priority", "visible", "ids"):
        if isinstance(per_label[parameter], str):
            raise TypeError(
                f"{parameter} is the string {per_label[parameter]!r}; pass data= "
                "to use column names, or a sequence of values"
            )
    if isinstance(per_label["hovertext"], str):
        raise TypeError(
            "hovertext is a string; pass data= to use a column name, or one "
            "value per label"
        )
    for parameter in ("nudge_x", "nudge_y"):
        if isinstance(per_label[parameter], str):
            raise TypeError(
                f"{parameter} is a string; pass data= to use a column name, or a number"
            )


def _validate_events(on: str | Iterable[str]) -> list[str]:
    events = [on] if isinstance(on, str) else list(on)
    bad = [event for event in events if event not in EVENTS]
    if bad:
        raise ValueError(f"unknown events {bad}; choose from {list(EVENTS)}")
    return events


def _validate_solver(solver: dict[str, Any]) -> dict[str, Any]:
    if set(solver) != set(_SOLVER_OPTIONS):
        raise AssertionError(f"solver options out of sync: {sorted(solver)}")

    for name in (
        "force",
        "force_pull",
        "box_padding",
        "point_padding",
        "max_time_ms",
        "initial_max_time_ms",
        "min_segment_length",
    ):
        value = solver[name]
        if not _is_real(value) or value < 0:
            raise ValueError(f"{name} must be a non-negative number")
    if not isinstance(solver["max_iter"], numbers.Integral) or solver["max_iter"] < 1:
        raise ValueError("max_iter must be a positive integer")
    if not isinstance(solver["seed"], numbers.Integral):
        raise ValueError("seed must be an integer")
    for name in (
        "prefer_sides",
        "avoid_points",
        "avoid_lines",
        "avoid_layout",
        "drop_unresolved",
    ):
        if not isinstance(solver[name], bool):
            raise TypeError(f"{name} must be True or False")
    for name, minimum in (("max_overlaps", 0), ("max_labels", 1)):
        value = solver[name]
        if value is not None and (
            not isinstance(value, numbers.Integral) or value < minimum
        ):
            raise ValueError(f"{name} must be None or an integer >= {minimum}")
    return {key: _to_native(solver[key]) for key in _SOLVER_OPTIONS}


def _validate_limit(limit: Any, name: str) -> list[Any] | None:
    if limit is None:
        return None
    values = [_to_native(v) for v in _to_list(limit, name)]
    if len(values) != 2:
        raise ValueError(f"{name} must have two values, (low, high)")
    return None if values == [None, None] else values


def _is_real(value: Any) -> bool:
    return (
        isinstance(value, numbers.Real)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _resolve_refs(
    fig: go.Figure,
    row: int | None,
    col: int | None,
    secondary_y: bool | None,
    xref: str | None,
    yref: str | None,
) -> tuple[str, str]:
    if (row is None) != (col is None):
        raise ValueError("row and col must be given together")
    if row is not None:
        if xref is not None or yref is not None:
            raise ValueError("use either row/col or xref/yref, not both")
        subplot = fig.get_subplot(row, col, secondary_y=bool(secondary_y))
        if not hasattr(subplot, "xaxis") or not hasattr(subplot, "yaxis"):
            raise ValueError(f"subplot ({row}, {col}) is not a cartesian x/y subplot")
        return _axis_ref(subplot.xaxis.plotly_name), _axis_ref(
            subplot.yaxis.plotly_name
        )
    if secondary_y is not None:
        raise ValueError("secondary_y requires row and col")

    resolved = (xref or "x", yref or "y")
    for ref, letter in zip(resolved, "xy", strict=True):
        if not ref.startswith(letter) or not (ref[1:] == "" or ref[1:].isdigit()):
            raise ValueError(f"invalid {letter}ref {ref!r}")
    return resolved


def _axis_ref(plotly_name: str) -> str:
    return plotly_name.replace("axis", "")


def _to_list(values: Any, name: str) -> list[Any]:
    if isinstance(values, (str, bytes, Mapping)) or not isinstance(values, Iterable):
        raise TypeError(f"{name} must be a sequence, got {type(values).__name__}")
    if _is_numpy_datetime(values):
        return list(_numpy_datetime_to_iso(values))
    # numpy and pandas, then polars and narwhals, then pyarrow: each turns its
    # values into Python objects, which iterating would not do for pyarrow.
    for method in ("tolist", "to_list", "to_pylist"):
        if callable(getattr(values, method, None)):
            return list(getattr(values, method)())
    return list(values)


def _is_numpy_datetime(value: Any) -> bool:
    """Return whether ``value`` is a numpy datetime64 scalar or array."""
    return (
        type(value).__module__.startswith("numpy")
        and getattr(getattr(value, "dtype", None), "kind", "") == "M"
    )


def _numpy_datetime_to_iso(value: Any) -> Any:
    """Convert a numpy datetime64 scalar or array to ISO strings, NaT to None.

    This matches how Plotly serialises numpy datetimes. ``.item()`` is no
    substitute: it returns an int for nanosecond units, and for any unit once
    the year leaves 1-9999.
    """
    import numpy as np

    text = np.datetime_as_string(value, unit="auto")
    return np.where(np.isnat(value), None, text).tolist()


def _to_native(value: Any) -> Any:
    """Convert one value to something JSON can hold, or None if it is missing."""
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, dt.datetime):
        return None if value != value else value.isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    if _is_numpy_datetime(value):
        return _numpy_datetime_to_iso(value)
    if hasattr(value, "item") and callable(value.item):
        value = value.item()
        if isinstance(value, (dt.date, dt.datetime)):
            return value.isoformat()
    if isinstance(value, numbers.Integral):
        return int(value)
    if isinstance(value, numbers.Real):
        number = float(value)
        return number if math.isfinite(number) else None
    return None if value != value else value


def _to_text(value: Any) -> str:
    native = _to_native(value)
    if native is None:
        return ""
    if isinstance(native, float) and native.is_integer():
        return str(int(native))
    return str(native)


def _check_length(values: list[Any], name: str, expected: int) -> None:
    if len(values) != expected:
        raise ValueError(f"{name} has {len(values)} values, expected {expected}")


def _priority_value(value: Any) -> float:
    native = _to_native(value)
    if native is None:
        return 0.0
    if not _is_real(native):
        raise ValueError(f"priority values must be numeric, got {value!r}")
    return float(native)


def _visible_value(value: Any) -> bool:
    native = _to_native(value)
    return bool(native) if native is not None else False


def _direction_value(value: Any) -> str:
    native = _to_native(value)
    if native not in DIRECTIONS:
        raise ValueError(f"direction must be 'both', 'x' or 'y', got {value!r}")
    return native


def _nudge_value(value: Any, name: str) -> float:
    native = _to_native(value)
    if native is None:
        return 0.0
    if not _is_real(native):
        raise ValueError(f"{name} values must be numbers, got {value!r}")
    return float(native)


def _color_value(value: Any) -> str | None:
    native = _to_native(value)
    if native is not None and not isinstance(native, str):
        raise ValueError(f"color values must be strings, got {value!r}")
    return native


def _extra_value(name: str, value: Any) -> Any:
    """Convert one ``hovertext`` or ``ids`` value."""
    return _to_text(value) if name == "hovertext" else _to_native(value)


def _columns_from_arrays(
    x: Any,
    y: Any,
    text: Any,
    refs: tuple[str, str],
    frame: Any,
    priority: Any,
    visible: Any,
    direction: Any,
    color: Any,
    nudges: dict[str, Any],
    extras: dict[str, Any],
) -> dict[str, list[Any]]:
    xs = [_to_native(v) for v in _to_list(x, "x")]
    n = len(xs)
    ys = [_to_native(v) for v in _to_list(y, "y")]
    texts = [_to_text(v) for v in _to_list(text, "text")]
    _check_length(ys, "y", n)
    _check_length(texts, "text", n)

    columns: dict[str, list[Any]] = {
        "x": xs,
        "y": ys,
        "text": texts,
        "xref": [refs[0]] * n,
        "yref": [refs[1]] * n,
        "trace": [None] * n,
        "frame": [None] * n,
        "priority": [0.0] * n,
        "visible": [True] * n,
        "point": list(range(n)),
    }
    for name, spec in extras.items():
        if spec is not None:
            values = [_extra_value(name, v) for v in _to_list(spec, name)]
            _check_length(values, name, n)
            columns[name] = values
    if isinstance(direction, str):
        columns["direction"] = [_direction_value(direction)] * n
    else:
        directions = [_direction_value(v) for v in _to_list(direction, "direction")]
        _check_length(directions, "direction", n)
        columns["direction"] = directions
    if isinstance(color, str) and color == TRACE_COLOR:
        raise ValueError("color='trace' needs labels made from traces, without x and y")
    if color is None or isinstance(color, str):
        columns["color"] = [color] * n
    else:
        colors = [_color_value(v) for v in _to_list(color, "color")]
        _check_length(colors, "color", n)
        columns["color"] = colors
    for name, nudge in nudges.items():
        if isinstance(nudge, numbers.Real):
            columns[name] = [_nudge_value(nudge, name)] * n
        else:
            offsets = [_nudge_value(v, name) for v in _to_list(nudge, name)]
            _check_length(offsets, name, n)
            columns[name] = offsets
    if frame is not None:
        frames = [_to_text(v) or None for v in _to_list(frame, "frame")]
        _check_length(frames, "frame", n)
        columns["frame"] = frames
    if priority is not None:
        priorities = [_priority_value(v) for v in _to_list(priority, "priority")]
        _check_length(priorities, "priority", n)
        columns["priority"] = priorities
    if visible is not None:
        mask = [_visible_value(v) for v in _to_list(visible, "visible")]
        _check_length(mask, "visible", n)
        columns["visible"] = mask
    return columns


def _select_trace_indices(
    fig: go.Figure, selector: Any, row: int | None, col: int | None
) -> list[int]:
    if (row is None) != (col is None):
        raise ValueError("row and col must be given together")
    chosen = {id(t) for t in fig.select_traces(selector=selector, row=row, col=col)}
    indices = [i for i, trace in enumerate(fig.data) if id(trace) in chosen]
    if not indices:
        raise ValueError("no traces match; pass x and y, or adjust selector/row/col")
    for i in indices:
        if fig.data[i].type not in SUPPORTED_TRACES:
            raise TypeError(
                f"trace {i} has type {fig.data[i].type!r}; "
                f"repelly can only label {list(SUPPORTED_TRACES)} traces"
            )
    return indices


def _trace_coords(trace: Any, base: Any, axis: str) -> list[Any] | None:
    values = trace[axis] if trace[axis] is not None else base[axis]
    return None if values is None else _to_list(values, axis)


def _resolve_positions(trace: Any, base: Any) -> tuple[list[Any], list[Any]]:
    xs = _trace_coords(trace, base, "x")
    ys = _trace_coords(trace, base, "y")
    if xs is None and ys is None:
        raise ValueError("cannot label a trace without x or y data")
    if xs is None:
        x0, dx = base["x0"] or 0, base["dx"] or 1
        xs = [x0 + i * dx for i in range(len(ys))]
    if ys is None:
        y0, dy = base["y0"] or 0, base["dy"] or 1
        ys = [y0 + i * dy for i in range(len(xs))]
    return xs, ys


def _per_point(
    spec: Any, trace: Any, base: Any, name: str, n: int, default: Any
) -> list[Any]:
    if spec is None:
        return [default] * n
    values = spec(trace) if isinstance(spec, Callable) else spec
    resolved = _to_list(values, name)
    _check_length(resolved, name, n)
    return resolved


def _default_text(trace: Any, base: Any, n: int) -> list[Any]:
    for attribute in ("text", "hovertext"):
        for source in (trace, base):
            value = source[attribute]
            if value is None:
                continue
            if isinstance(value, str):
                return [value] * n
            return _to_list(value, attribute)
    raise ValueError(
        "these traces have no text or hovertext; pass text=, for example "
        "text=lambda trace: trace.customdata[:, 0]"
    )


def _trace_colors(trace: Any, base: Any, n: int) -> list[Any]:
    """Return per-point marker colours, or a marker for the browser to resolve."""
    for source in (trace, base):
        value = source.marker.color
        if isinstance(value, str):
            return [value] * n
        if value is not None:
            values = _to_list(value, "marker.color")
            if len(values) == n and all(isinstance(v, str) for v in values):
                return values
            break
    return [TRACE_COLOR] * n


def _columns_from_traces(
    fig: go.Figure,
    text: Any,
    priority: Any,
    visible: Any,
    direction: Any,
    color: Any,
    nudges: dict[str, Any],
    extras: dict[str, Any],
    selector: Any,
    row: int | None,
    col: int | None,
) -> dict[str, list[Any]]:
    for name, spec in (
        *extras.items(),
        ("text", text),
        ("priority", priority),
        ("visible", visible),
        ("direction", None if isinstance(direction, str) else direction),
        ("color", None if isinstance(color, str) else color),
        *(
            (name, None if isinstance(nudge, numbers.Real) else nudge)
            for name, nudge in nudges.items()
        ),
    ):
        if spec is not None and not callable(spec):
            raise TypeError(f"without x and y, {name} must be a function of the trace")

    indices = set(_select_trace_indices(fig, selector, row, col))
    sources: list[tuple[int, Any, str | None]] = []
    if fig.frames:
        for frame in fig.frames:
            positions = (
                frame.traces if frame.traces is not None else range(len(frame.data))
            )
            for position, trace in zip(positions, frame.data, strict=False):
                if position in indices:
                    sources.append((position, trace, frame.name))
    else:
        sources = [(i, fig.data[i], None) for i in sorted(indices)]

    columns: dict[str, list[Any]] = {
        key: []
        for key in (
            "x",
            "y",
            "text",
            "xref",
            "yref",
            "trace",
            "frame",
            "priority",
            "visible",
            "direction",
            "color",
            "point",
            *nudges,
            *(name for name, spec in extras.items() if spec is not None),
        )
    }
    for position, trace, frame_name in sources:
        base = fig.data[position]
        xs, ys = _resolve_positions(trace, base)
        n = min(len(xs), len(ys))
        texts = (
            _default_text(trace, base, n)
            if text is None
            else _per_point(text, trace, base, "text", n, "")
        )
        _check_length(texts, "text", n)
        columns["x"].extend(_to_native(v) for v in xs[:n])
        columns["y"].extend(_to_native(v) for v in ys[:n])
        columns["text"].extend(_to_text(v) for v in texts)
        columns["xref"].extend([base.xaxis or "x"] * n)
        columns["yref"].extend([base.yaxis or "y"] * n)
        columns["trace"].extend([position] * n)
        columns["frame"].extend([frame_name] * n)
        columns["point"].extend(range(n))
        for name, spec in extras.items():
            if spec is not None:
                columns[name].extend(
                    _extra_value(name, v)
                    for v in _per_point(spec, trace, base, name, n, None)
                )
        columns["priority"].extend(
            _priority_value(v)
            for v in _per_point(priority, trace, base, "priority", n, 0.0)
        )
        columns["visible"].extend(
            _visible_value(v)
            for v in _per_point(visible, trace, base, "visible", n, True)
        )
        columns["direction"].extend(
            _direction_value(v)
            for v in (
                [direction] * n
                if isinstance(direction, str)
                else _per_point(direction, trace, base, "direction", n, "both")
            )
        )
        if isinstance(color, str) and color == TRACE_COLOR:
            columns["color"].extend(_trace_colors(trace, base, n))
        else:
            columns["color"].extend(
                _color_value(v)
                for v in (
                    [color] * n
                    if isinstance(color, str)
                    else _per_point(color, trace, base, "color", n, None)
                )
            )
        for name, nudge in nudges.items():
            columns[name].extend(
                _nudge_value(v, name)
                for v in (
                    [nudge] * n
                    if isinstance(nudge, numbers.Real)
                    else _per_point(nudge, trace, base, name, n, 0.0)
                )
            )
    return columns


def _drop_unlabelled(columns: dict[str, list[Any]]) -> dict[str, list[Any]]:
    keep = [
        i
        for i in range(len(columns["x"]))
        if columns["x"][i] is not None
        and columns["y"][i] is not None
        and columns["text"][i] != ""
    ]
    if not keep:
        raise ValueError(
            "no labels to add: every point has an empty label or missing coordinate"
        )
    return {key: [values[i] for i in keep] for key, values in columns.items()}


def _compact(values: Sequence[Any]) -> Any:
    """Collapse a constant column to one value to keep the figure JSON small."""
    first = values[0]
    return first if all(value == first for value in values) else list(values)


def _build_layer(
    columns: dict[str, list[Any]],
    label: Mapping[str, Any] | None,
    font: Mapping[str, Any] | None,
    segment: Mapping[str, Any] | None,
    solver: dict[str, Any],
) -> dict[str, Any]:
    unknown = set(segment or ()) - {"color", "width", "arrowhead", "arrowsize"}
    if unknown:
        raise ValueError(f"unknown segment style keys: {sorted(unknown)}")

    layer: dict[str, Any] = {
        "x": columns["x"],
        "y": columns["y"],
        "text": columns["text"],
        **{
            key: _compact(columns[key])
            for key in ("xref", "yref", "trace", "frame", "priority", "visible")
        },
        "solver": {**solver, "direction": _compact(columns["direction"])},
        "segment": {**_DEFAULT_SEGMENT, **dict(segment or {})},
    }
    if any(value is not None for value in columns["color"]):
        layer["color"] = _compact(columns["color"])
    for name in ("nudge_x", "nudge_y"):
        if any(columns[name]):
            layer[name] = _compact(columns[name])
    if any(columns.get("hovertext") or ()):
        layer["hovertext"] = _compact(columns["hovertext"])
    if "ids" in columns:
        layer["ids"] = columns["ids"]
    layer["point"] = columns["point"]
    if font:
        layer["font"] = dict(font)
    if label:
        layer["label"] = dict(label)
    return layer


def _store_layer(
    fig: RepelFigure, layer: dict[str, Any], events: list[str] | None
) -> None:
    """Add ``layer`` to the figure's config; ``events`` None keeps the current.

    A layer with the name of one already stored replaces it in place.
    """
    meta = _meta_dict(fig)
    existing = meta.get(META_KEY) or {}
    layers = list(existing.get("layers", []))
    names = [stored.get("name") for stored in layers]
    if layer.get("name") is not None and layer["name"] in names:
        layers[names.index(layer["name"])] = layer
    else:
        layers.append(layer)
    if events is None:
        events = existing.get("on", list(EVENTS))
    _write_config(fig, meta, layers, events)


def _meta_dict(fig: go.Figure) -> dict[str, Any]:
    meta = fig.layout.meta
    if meta is None:
        return {}
    if not isinstance(meta, Mapping):
        raise ValueError(
            "layout.meta is already set to a non-dict value; repelly stores its "
            "configuration in layout.meta and needs it to be a dict"
        )
    return dict(meta)


def _write_config(
    fig: go.Figure,
    meta: dict[str, Any],
    layers: list[dict[str, Any]],
    events: list[str],
) -> None:
    """Store ``layers`` in ``fig``, or remove repelly's entry if there are none."""
    others = {key: value for key, value in meta.items() if key != META_KEY}
    if not layers:
        fig.layout.meta = others or None
        return
    config: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "layers": layers,
        "on": sorted(set(events)),
    }

    frames = [frame.name for frame in (fig.frames or ())]
    if frames:
        config["first_frame"] = frames[0]

    canonical = json.dumps(config, sort_keys=True, default=str).encode()
    config["hash"] = hashlib.sha1(canonical, usedforsecurity=False).hexdigest()
    fig.layout.meta = {**others, META_KEY: config}


def remove_repel(
    fig: FigureLike, name: str | Iterable[str] | None = None
) -> RepelFigure:
    """Return a copy of ``fig`` without repelling labels.

    Parameters
    ----------
    fig:
        A figure, or a figure dict such as a Dash callback receives as a
        graph's ``figure``. It is not modified.
    name:
        Remove only the labels added under this name, or under any of these
        names. ``None`` removes all of them.

    Labels already drawn into the figure's annotations, as a figure taken back
    from a Dash graph has them, are removed too.
    """
    result = _as_repel_copy(fig)
    meta = _meta_dict(result)
    existing = meta.get(META_KEY) or {}
    layers = list(existing.get("layers", []))
    if name is None:
        kept: list[dict[str, Any]] = []
        prefixes = (NAME_PREFIX,)
    else:
        wanted = {name} if isinstance(name, str) else set(name)
        present = {layer.get("name") for layer in layers}
        missing = sorted(wanted - present)
        if missing:
            raise ValueError(
                f"no labels named {missing}; the figure has "
                f"{sorted(n for n in present if n is not None)}"
            )
        kept = [layer for layer in layers if layer.get("name") not in wanted]
        prefixes = tuple(f"{NAME_PREFIX}{n}-" for n in wanted)
    if not kept:
        prefixes = (NAME_PREFIX,)

    _write_config(result, meta, kept, existing.get("on", list(EVENTS)))
    annotations = result.layout.annotations or ()
    result.layout.annotations = [
        annotation
        for annotation in annotations
        if not (annotation.name or "").startswith(prefixes)
    ]
    return result
