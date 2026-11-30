# repelly - https://github.com/m9o8/repelly
# Copyright (C) 2026 Moritz Peist
# SPDX-License-Identifier: GPL-3.0-or-later
# This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License, version 3 or later. See <https://www.gnu.org/licenses/>.

"""Named sets of labels, removing them, hover text and clicks."""

from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import pytest

from repelly import (
    ClickedLabel,
    RepelFigure,
    add_label_repel,
    add_text_repel,
    clicked_label,
    remove_repel,
)


def layers(fig):
    meta = fig.layout.meta
    return meta["repelly"]["layers"] if meta and "repelly" in meta else []


@pytest.fixture
def base():
    return go.Figure(go.Scatter(x=[1, 2, 3], y=[4, 5, 6], mode="markers"))


# Names


def test_name_is_stored(base):
    assert layers(add_text_repel(base, [1], [4], ["a"], name="genes"))[0]["name"] == (
        "genes"
    )


def test_same_name_replaces_in_place(base):
    fig = add_text_repel(base, [1], [4], ["a"], name="genes")
    fig = add_text_repel(fig, [2], [5], ["b"], name="other")
    fig = add_label_repel(fig, [3], [6], ["c"], name="genes")
    assert [(layer["name"], layer["text"]) for layer in layers(fig)] == [
        ("genes", ["c"]),
        ("other", ["b"]),
    ]
    assert "label" in layers(fig)[0]


def test_unnamed_calls_still_accumulate(base):
    fig = add_text_repel(add_text_repel(base, [1], [4], ["a"]), [2], [5], ["b"])
    assert len(layers(fig)) == 2


@pytest.mark.parametrize(
    ("name", "error"), [("", TypeError), (3, TypeError), ("12", ValueError)]
)
def test_invalid_names(base, name, error):
    with pytest.raises(error):
        add_text_repel(base, [1], [4], ["a"], name=name)


def test_replacing_changes_the_hash(base):
    first = add_text_repel(base, [1], [4], ["a"], name="genes")
    second = add_text_repel(first, [1], [4], ["b"], name="genes")
    assert first.layout.meta["repelly"]["hash"] != second.layout.meta["repelly"]["hash"]


def test_figure_dicts_are_accepted(base):
    # A Dash callback receives a graph's figure as a dict.
    fig = add_text_repel(base.to_dict(), [1], [4], ["a"], name="genes")
    assert isinstance(fig, RepelFigure)
    assert layers(fig)[0]["name"] == "genes"


# remove_repel


def test_remove_everything(base):
    fig = add_text_repel(base, [1], [4], ["a"], name="genes")
    fig.layout.meta["other"] = 1
    cleared = remove_repel(fig)
    assert cleared.layout.meta == {"other": 1}
    assert layers(fig)  # the input is left alone


def test_remove_everything_clears_meta_it_created(base):
    assert remove_repel(add_text_repel(base, [1], [4], ["a"])).layout.meta is None


def test_remove_by_name(base):
    fig = add_text_repel(base, [1], [4], ["a"], name="genes")
    fig = add_text_repel(fig, [2], [5], ["b"], name="other")
    fig = add_text_repel(fig, [3], [6], ["c"])
    kept = remove_repel(fig, "genes")
    assert [layer.get("name") for layer in layers(kept)] == ["other", None]
    assert layers(remove_repel(fig, ["genes", "other"]))[0]["text"] == ["c"]


def test_removing_the_last_named_layer_clears_the_config(base):
    fig = add_text_repel(base, [1], [4], ["a"], name="genes")
    assert remove_repel(fig, "genes").layout.meta is None


def test_unknown_name_is_reported(base):
    fig = add_text_repel(base, [1], [4], ["a"], name="genes")
    with pytest.raises(ValueError, match=r"no labels named \['nope'\]"):
        remove_repel(fig, "nope")


def test_remove_strips_drawn_labels_from_a_dash_figure(base):
    # A figure taken back from a Dash graph holds the labels the browser drew.
    fig = add_text_repel(base, [1], [4], ["a"], name="genes")
    fig = add_text_repel(fig, [2], [5], ["b"], name="other")
    fig.add_annotation(name="repelly-genes-0", text="a", x=1, y=4)
    fig.add_annotation(name="repelly-other-0", text="b", x=2, y=5)
    fig.add_annotation(name="mine", text="keep", x=3, y=6)
    state = fig.to_dict()

    partly = remove_repel(state, "genes")
    assert [a.name for a in partly.layout.annotations] == ["repelly-other-0", "mine"]
    assert [a.name for a in remove_repel(state).layout.annotations] == ["mine"]


def test_remove_from_a_figure_without_labels(base):
    assert remove_repel(base).layout.meta is None


# Hover text


def test_hovertext_is_stored_per_label(base):
    fig = add_text_repel(
        base,
        [1, 2],
        [4, 5],
        ["a", "b"],
        hovertext=["first", None],
        hoverlabel={"bgcolor": "white"},
    )
    stored = layers(fig)[0]
    assert stored["hovertext"] == ["first", ""]
    assert stored["hoverlabel"] == {"bgcolor": "white"}


def test_no_hovertext_stores_nothing(base):
    stored = layers(add_text_repel(base, [1], [4], ["a"]))[0]
    assert "hovertext" not in stored and "hoverlabel" not in stored


def test_hovertext_from_traces():
    fig = px.scatter(x=[1, 2], y=[3, 4], text=["a", "b"])
    fig = add_text_repel(fig, hovertext=lambda trace: [f"x={v}" for v in trace.x])
    assert layers(fig)[0]["hovertext"] == ["x=1", "x=2"]


def test_trace_mode_needs_functions_for_hovertext_and_ids():
    fig = px.scatter(x=[1, 2], y=[3, 4], text=["a", "b"])
    with pytest.raises(TypeError, match="hovertext must be a function"):
        add_text_repel(fig, hovertext=["a", "b"])


def test_hovertext_length_is_checked(base):
    with pytest.raises(ValueError, match="hovertext has 1 values, expected 2"):
        add_text_repel(base, [1, 2], [4, 5], ["a", "b"], hovertext=["only"])


def test_hoverlabel_must_be_a_dict(base):
    with pytest.raises(TypeError, match="hoverlabel"):
        add_text_repel(base, [1], [4], ["a"], hoverlabel="white")


# Clicks


def test_clickable_stores_points(base):
    stored = layers(
        add_text_repel(base, [1, 2, 3], [4, 5, 6], ["a", "", "c"], clickable=True)
    )[0]
    assert stored["clickable"] is True
    assert stored["point"] == [0, 2]


def test_points_are_only_stored_when_clickable(base):
    stored = layers(add_text_repel(base, [1], [4], ["a"], ids=["k"]))[0]
    assert "point" not in stored and "clickable" not in stored
    assert stored["ids"] == ["k"]


def test_clickable_must_be_a_bool(base):
    with pytest.raises(TypeError, match="clickable"):
        add_text_repel(base, [1], [4], ["a"], clickable="yes")


def dash_click(name, text="", index=0):
    """The clickAnnotationData a Dash graph reports."""
    return {"index": index, "annotation": {"name": name, "text": text}}


def test_clicked_label_of_a_named_layer(base):
    fig = add_text_repel(base, [1], [4], ["a"], name="other")
    fig = add_text_repel(
        fig,
        [1, 2, 3],
        [4, 5, 6],
        ["a", "", "c"],
        name="genes",
        ids=["g1", "g2", "g3"],
        clickable=True,
    )
    assert clicked_label(fig, dash_click("repelly-genes-1")) == ClickedLabel(
        name="genes", layer=1, point=2, trace=None, id="g3", text="c", x=3, y=6
    )


def test_clicked_label_of_an_unnamed_layer_from_a_figure_dict(base):
    fig = add_text_repel(base, [1, 2], [4, 5], ["a", "b"], clickable=True)
    label = clicked_label(fig.to_dict(), dash_click("repelly-0-1"))
    assert (label.name, label.layer, label.point, label.id) == (None, 0, 1, None)


def test_clicked_label_from_traces():
    fig = px.scatter(x=[1, 2], y=[3, 4], color=["p", "q"], text=["a", "b"])
    fig = add_text_repel(fig, clickable=True, name="pts")
    label = clicked_label(fig, dash_click("repelly-pts-1"))
    assert (label.trace, label.point, label.text) == (1, 0, "b")


def test_clicked_label_accepts_the_annotation_itself(base):
    fig = add_text_repel(base, [1], [4], ["a"], name="genes-v2", clickable=True)
    assert clicked_label(fig, {"name": "repelly-genes-v2-0"}).text == "a"


@pytest.mark.parametrize(
    "click",
    [
        None,
        {},
        dash_click("mine"),
        dash_click("repelly-nope-0"),
        dash_click("repelly-genes-9"),
        dash_click("repelly-5-0"),
        dash_click("repelly-genes-x"),
    ],
)
def test_clicks_that_are_not_on_a_label(base, click):
    fig = add_text_repel(base, [1], [4], ["a"], name="genes", clickable=True)
    assert clicked_label(fig, click) is None


# Side-first placement


def test_prefer_sides_is_stored_per_call(base):
    fig = add_text_repel(base, [1], [4], ["a"])
    fig = add_text_repel(fig, [2], [5], ["b"], prefer_sides=False)
    assert [layer["solver"]["prefer_sides"] for layer in layers(fig)] == [True, False]


def test_prefer_sides_must_be_a_bool(base):
    with pytest.raises(TypeError, match="prefer_sides"):
        add_text_repel(base, [1], [4], ["a"], prefer_sides="yes")
