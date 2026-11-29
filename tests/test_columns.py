# repelly - https://github.com/m9o8/repelly
# Copyright (C) 2026 Moritz Peist
# SPDX-License-Identifier: GPL-3.0-or-later
# This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License, version 3 or later. See <https://www.gnu.org/licenses/>.

"""Column names with ``data``, and values from pandas, polars and pyarrow."""

from __future__ import annotations

import datetime as dt
import typing

import pandas as pd
import plotly.graph_objects as go
import polars as pl
import pyarrow as pa
import pytest

from repelly import add_label_repel, add_text_repel

ROWS = {
    "gx": [1.0, 2.0, 3.0],
    "gy": [4.0, 5.0, 6.0],
    "gene": ["TP53", "", "MYC"],
    "score": [3.0, 1.0, 2.0],
    "shown": [True, True, False],
    "tint": ["red", "green", "blue"],
    "info": ["tumour suppressor", "-", "oncogene"],
    "key": ["g1", "g2", "g3"],
    "dx": [5.0, 0.0, -5.0],
    "axis": ["x", "y", "both"],
}

FRAMES = {
    "pandas": pd.DataFrame,
    "polars": pl.DataFrame,
    "pyarrow": pa.table,
}


def layer(fig, index=0):
    return fig.layout.meta["repelly"]["layers"][index]


@pytest.fixture
def base():
    return go.Figure(go.Scatter(x=[1, 2, 3], y=[4, 5, 6], mode="markers"))


@pytest.fixture(params=list(FRAMES))
def frame(request):
    return FRAMES[request.param](ROWS)


def test_column_names_read_every_per_label_parameter(base, frame):
    fig = add_text_repel(
        base,
        "gx",
        "gy",
        "gene",
        data=frame,
        priority="score",
        visible="shown",
        color="tint",
        nudge_x="dx",
        direction="axis",
        hovertext="info",
        ids="key",
    )
    stored = layer(fig)
    # The empty label in the middle row is dropped, the rest stay aligned.
    assert stored["x"] == [1.0, 3.0]
    assert stored["y"] == [4.0, 6.0]
    assert stored["text"] == ["TP53", "MYC"]
    assert stored["priority"] == [3.0, 2.0]
    assert stored["visible"] == [True, False]
    assert stored["color"] == ["red", "blue"]
    assert stored["nudge_x"] == [5.0, -5.0]
    assert stored["solver"]["direction"] == ["x", "both"]
    assert stored["hovertext"] == ["tumour suppressor", "oncogene"]
    assert stored["ids"] == ["g1", "g3"]


def test_frames_give_the_same_layer(base):
    layers = [
        layer(add_text_repel(base, "gx", "gy", "gene", data=make(ROWS)))
        for make in FRAMES.values()
    ]
    assert layers[0] == layers[1] == layers[2]


def test_values_and_column_names_mix(base, frame):
    fig = add_text_repel(base, "gx", [7, 8, 9], "gene", data=frame)
    assert layer(fig)["y"] == [7, 9]


def test_label_repel_takes_data(base, frame):
    fig = add_label_repel(base, "gx", "gy", "gene", data=frame)
    assert layer(fig)["text"] == ["TP53", "MYC"]


def test_direction_values_win_over_columns(base):
    rows = pd.DataFrame({"x": [1, 2], "y": [3, 4], "t": ["a", "b"]})
    fig = add_text_repel(base, "x", "y", "t", data=rows, direction="x")
    assert layer(fig)["solver"]["direction"] == "x"


def test_color_columns_win_over_colours(base):
    rows = pd.DataFrame(
        {"x": [1, 2], "y": [3, 4], "t": ["a", "b"], "red": ["#111", "#222"]}
    )
    assert layer(add_text_repel(base, "x", "y", "t", data=rows, color="red"))[
        "color"
    ] == ["#111", "#222"]
    assert layer(add_text_repel(base, "x", "y", "t", data=rows, color="navy"))[
        "color"
    ] == ("navy")


def test_unknown_column_is_named_in_the_error(base, frame):
    with pytest.raises(ValueError, match=r"text='label' is not a column of data"):
        add_text_repel(base, "gx", "gy", "label", data=frame)


def test_data_needs_x_and_y(base, frame):
    with pytest.raises(ValueError, match="data needs x and y"):
        add_text_repel(base, data=frame)


def test_lazy_frames_are_refused_with_a_hint(base):
    with pytest.raises(TypeError, match=r"\.collect\(\)"):
        add_text_repel(base, "gx", "gy", "gene", data=pl.LazyFrame(ROWS))


def test_non_frames_are_refused(base):
    with pytest.raises(TypeError, match="data must be a data frame"):
        add_text_repel(base, "gx", "gy", "gene", data={"gx": [1]})


@pytest.mark.parametrize("parameter", ["x", "text", "ids", "hovertext", "nudge_x"])
def test_column_names_without_data_explain_themselves(base, parameter):
    values = {"x": [1], "y": [4], "text": ["a"], parameter: "column"}
    with pytest.raises(TypeError, match="pass data="):
        add_text_repel(base, **values)


@pytest.mark.parametrize(
    "make",
    [pl.Series, pa.array, lambda values: pa.chunked_array([values])],
    ids=["polars", "pyarrow-array", "pyarrow-chunked"],
)
def test_series_from_polars_and_pyarrow(base, make):
    fig = add_text_repel(base, make([1, 2]), make([4, 5]), make(["a", None]))
    assert layer(fig)["x"] == [1]
    assert layer(fig)["text"] == ["a"]


def test_dates_from_every_frame_become_iso_strings(base):
    days = [dt.date(2024, 1, 1), dt.date(2024, 2, 1)]
    stamps = [dt.datetime(2024, 1, 1, 12), dt.datetime(2024, 2, 1, 6)]
    for make in FRAMES.values():
        rows = make({"d": days, "t": stamps, "y": [1, 2], "s": ["a", "b"]})
        assert layer(add_text_repel(base, "d", "y", "s", data=rows))["x"] == [
            "2024-01-01",
            "2024-02-01",
        ]
        assert layer(add_text_repel(base, "t", "y", "s", data=rows))["x"] == [
            "2024-01-01T12:00:00",
            "2024-02-01T06:00:00",
        ]


def test_missing_values_from_frames_are_dropped(base):
    rows = pl.DataFrame({"x": [1.0, None, 3.0], "y": [4, 5, 6], "t": ["a", "b", "c"]})
    assert layer(add_text_repel(base, "x", "y", "t", data=rows))["text"] == ["a", "c"]


# Types of the public signature


def test_public_parameters_are_not_typed_any():
    for function in (add_text_repel, add_label_repel):
        hints = typing.get_type_hints(function)
        loose = sorted(name for name, hint in hints.items() if hint is typing.Any)
        assert loose == [], f"{function.__name__}: {loose}"
