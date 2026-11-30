# repelly - https://github.com/m9o8/repelly
# Copyright (C) 2026 Moritz Peist
# SPDX-License-Identifier: GPL-3.0-or-later
# This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License, version 3 or later. See <https://www.gnu.org/licenses/>.

"""Types of the public API's parameters."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Literal, TypeAlias

import plotly.graph_objects as go
from plotly.basedatatypes import BaseTraceType

if TYPE_CHECKING:
    from narwhals.typing import IntoDataFrame
else:
    IntoDataFrame = Any

#: Values, one per label: a list, tuple, numpy array, or a pandas, polars or
#: pyarrow series or array.
Values: TypeAlias = Iterable[Any]

#: Values, or the name of a column of ``data``.
Column: TypeAlias = str | Values

#: A function of a trace that returns one value per point, for labels made from
#: traces.
TraceFunction: TypeAlias = Callable[[BaseTraceType], Values]

#: A figure, or a figure dict such as a Dash callback receives.
FigureLike: TypeAlias = go.Figure | Mapping[str, Any]

#: Which traces to label, as for ``Figure.select_traces``.
Selector: TypeAlias = (
    Mapping[str, Any] | Callable[[BaseTraceType], bool] | int | str | None
)

Direction: TypeAlias = Literal["both", "x", "y"]
Alignment: TypeAlias = Literal["left", "center", "right"]
Event: TypeAlias = Literal["render", "zoom", "resize", "frame"]

#: ``(low, high)`` in data coordinates; ``None`` leaves a side open.
Limits: TypeAlias = Sequence[Any] | None

__all__ = [
    "Alignment",
    "Column",
    "Direction",
    "Event",
    "FigureLike",
    "IntoDataFrame",
    "Limits",
    "Selector",
    "TraceFunction",
    "Values",
]
