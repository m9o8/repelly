# repelly - https://github.com/m9o8/repelly
# Copyright (C) 2026 Moritz Peist
# SPDX-License-Identifier: GPL-3.0-or-later
# This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License, version 3 or later. See <https://www.gnu.org/licenses/>.

"""Write repelly example charts to ./gallery_output as HTML files.

python examples/gallery.py                  # the gallery
python examples/gallery.py --readme-images  # docs/images/volcano*.png
"""

from __future__ import annotations

import argparse
import html
import math
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from repelly import add_label_repel, add_text_repel

# Well-known gene symbols, given to the strongest hits of the simulated data.
GENE_SYMBOLS = """TP53 MYC EGFR KRAS BRCA1 PTEN CDKN2A VEGFA IL6 TNF STAT3 CCND1 ERBB2
MKI67 FOXP3 CD8A GZMB PDCD1 CXCL10 IFNG SOX2 NOTCH1 HIF1A MMP9 SPP1 COL1A1 ACTA2
FN1""".split()

FONT = "Inter, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"
DOWN = "#2a78d6"
UP = "#eb6834"


def simulated_expression(seed: int = 19, n: int = 5000):
    """Fold changes and -log10 p-values with the usual volcano shape."""
    rng = np.random.default_rng(seed)
    changed = rng.random(n) < 0.05
    effect = rng.normal(0, 0.32, n)
    effect[changed] += rng.choice([-1, 1], changed.sum()) * rng.gamma(
        3.2, 0.5, changed.sum()
    )
    se = rng.uniform(0.3, 0.62, n)
    p = np.array([math.erfc(z / math.sqrt(2)) for z in np.abs(effect / se)])
    return effect, -np.log10(np.clip(p, 1e-300, None))


def volcano(dark: bool = False) -> go.Figure:
    """Differential expression, with the strongest hits labelled."""
    effect, significance = simulated_expression()
    cutoff = -math.log10(0.05)
    up = (effect > 1) & (significance > cutoff)
    down = (effect < -1) & (significance > cutoff)

    ink, subtle, paper, grid, muted = (
        ("#ecebe7", "#a3a29b", "#16171a", "#2a2b2f", "#4a4b50")
        if dark
        else ("#2f2e2b", "#76756f", "#ffffff", "#efeeea", "#cfcec8")
    )
    fig = go.Figure()
    for mask, name, color, size in (
        (~(up | down), "Not significant", muted, 5),
        (down, f"Down ({down.sum()})", DOWN, 7),
        (up, f"Up ({up.sum()})", UP, 7),
    ):
        fig.add_scatter(
            x=effect[mask],
            y=significance[mask],
            mode="markers",
            name=name,
            hoverinfo="skip",
            marker={
                "size": size,
                "color": color,
                "opacity": 0.9 if size > 5 else 0.7,
                "line": {"width": 0.6 if size > 5 else 0, "color": paper},
            },
        )
    threshold = {"line_dash": "dot", "line_width": 1.2, "line_color": subtle}
    fig.add_hline(y=cutoff, **threshold)
    fig.add_vline(x=-1, **threshold)
    fig.add_vline(x=1, **threshold)

    # Symmetric, and wide enough for every point: a point outside the x range
    # would still stretch the y range.
    reach = math.ceil(np.abs(effect).max() * 1.06 * 2) / 2
    axis = {"gridcolor": grid, "zeroline": False, "showline": False, "ticks": ""}
    fig.update_layout(
        width=1100,
        height=700,
        font={"family": FONT, "size": 14, "color": ink},
        title={
            "text": "<b>Hypoxia response, treated vs control</b>",
            "subtitle": {
                "text": "The 28 strongest hits, labelled clear of each other, the "
                "points, the threshold lines and the legend",
                "font": {"color": subtle, "size": 14},
            },
            "x": 0.055,
            "y": 0.955,
        },
        paper_bgcolor=paper,
        plot_bgcolor=paper,
        margin={"l": 70, "r": 30, "t": 100, "b": 64},
        xaxis={
            "title": "log<sub>2</sub> fold change",
            "range": [-reach, reach],
            **axis,
        },
        yaxis={"title": "−log<sub>10</sub> p-value", "rangemode": "tozero", **axis},
        legend={
            "orientation": "h",
            "x": 0.5,
            "xanchor": "center",
            "y": 0.99,
            "yanchor": "top",
            "bgcolor": paper,
            "font": {"size": 13, "color": subtle},
            "itemsizing": "constant",
        },
    )

    hits = np.flatnonzero(up | down)
    ranked = hits[np.argsort(-(significance[hits] * np.abs(effect[hits])))]
    names = dict(zip(ranked, GENE_SYMBOLS, strict=False))
    top, others = ranked[:6], ranked[6 : len(GENE_SYMBOLS)]

    def colors(rows):
        return [UP if effect[i] > 0 else DOWN for i in rows]

    fig = add_text_repel(
        fig,
        effect[others],
        significance[others],
        [names[i] for i in others],
        name="genes",
        color=colors(others),
        max_overlaps=None,
        font={"size": 12, "family": FONT},
        segment={"color": subtle, "width": 0.8},
    )
    return add_label_repel(
        fig,
        effect[top],
        significance[top],
        [f"<b>{names[i]}</b>" for i in top],
        name="top",
        color=colors(top),
        label={
            "bgcolor": paper,
            "bordercolor": subtle,
            "borderwidth": 1,
            "borderpad": 4,
        },
        font={"size": 13, "family": FONT},
        segment={"color": subtle, "width": 1},
    )


def cars() -> go.Figure:
    """Boxed labels on a small scatter plot."""
    frame = pd.DataFrame(
        {
            "weight": [
                2.62,
                2.875,
                2.32,
                3.215,
                3.44,
                3.46,
                3.57,
                3.19,
                3.15,
                3.44,
                3.44,
                4.07,
            ],
            "mpg": [21, 21, 22.8, 21.4, 18.7, 18.1, 14.3, 24.4, 22.8, 19.2, 17.8, 16.4],
            "name": [
                "Mazda RX4",
                "Mazda Wag",
                "Datsun 710",
                "Hornet 4",
                "Hornet Sport",
                "Valiant",
                "Duster 360",
                "Merc 240D",
                "Merc 230",
                "Merc 280",
                "Merc 280C",
                "Merc 450SE",
            ],
        }
    )
    fig = px.scatter(
        frame, x="weight", y="mpg", template="simple_white", title="Boxed labels"
    )
    fig.update_traces(marker_size=9)
    return add_label_repel(fig, frame.weight, frame.mpg, frame.name, max_overlaps=None)


def facets() -> go.Figure:
    """Faceted plotly.express figure, labelled from its traces."""
    frame = px.data.gapminder().query(
        "year == 2007 and continent in ['Europe', 'Asia']"
    )
    fig = px.scatter(
        frame,
        x="gdpPercap",
        y="lifeExp",
        facet_col="continent",
        log_x=True,
        hover_name="country",
        template="simple_white",
        title="Facets on a log axis",
    )
    return add_text_repel(fig, font={"size": 9}, max_labels=25)


def animation() -> go.Figure:
    """Animated figure: every frame gets its own labels."""
    frame = px.data.gapminder().query(
        "continent == 'Oceania' or country in ['Japan', 'Chile', 'Kenya']"
    )
    fig = px.scatter(
        frame,
        x="gdpPercap",
        y="lifeExp",
        animation_frame="year",
        hover_name="country",
        log_x=True,
        range_x=[1000, 60000],
        range_y=[40, 90],
        template="simple_white",
        title="Animation",
    )
    return add_text_repel(fig, on=("render", "frame"))


SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4"]
INK = "#52514e"
MUTED = "#c9c8c2"


def style(fig, title, subtitle, **layout):
    fig.update_layout(
        title={"text": title, "subtitle": {"text": subtitle}},
        template="simple_white",
        paper_bgcolor="#fcfcfb",
        plot_bgcolor="#fcfcfb",
        margin={"t": 90},
        **layout,
    )
    return fig


def color_by_group():
    frame = px.data.gapminder().query(
        "year == 2007 and continent in ['Asia', 'Europe', 'Americas']"
    )
    fig = px.scatter(
        frame,
        x="gdpPercap",
        y="lifeExp",
        color="continent",
        color_discrete_sequence=SERIES,
        hover_name="country",
        log_x=True,
        labels={
            "gdpPercap": "GDP per capita (US$)",
            "lifeExp": "Life expectancy (years)",
        },
    )
    fig.update_traces(marker_size=9)
    style(
        fig,
        "Each label takes the colour of its group",
        'color="trace" on a plotly.express colour grouping',
    )
    return add_text_repel(
        fig,
        color="trace",
        priority=lambda trace: np.log(
            frame.loc[frame.country.isin(trace.hovertext), "pop"]
        ),
        max_labels=45,
        font={"size": 10},
    )


def bold_text():
    rng = np.random.default_rng(5)
    n = 22
    x = rng.normal(0, 1, n)
    y = rng.normal(0, 1, n)
    names = [
        f"<b>Sample {i}</b>" if i % 3 == 0 else f"Sample {i}<sup>{i % 4 + 1}</sup>"
        for i in range(n)
    ]
    fig = go.Figure(
        go.Scatter(x=x, y=y, mode="markers", marker={"size": 9, "color": SERIES[0]})
    )
    style(
        fig,
        "Bold and superscript labels no longer collide",
        "Widths now follow &lt;b&gt;, &lt;i&gt;, &lt;sup&gt; and font weight",
        xaxis_title="Component 1",
        yaxis_title="Component 2",
    )
    return add_text_repel(fig, x, y, names, max_overlaps=None, font={"size": 14})


def line_end_labels():
    rng = np.random.default_rng(12)
    dates = pd.date_range("2024-01-01", periods=60, freq="W")
    names = ["North", "South", "East", "West", "Central"]
    fig = go.Figure()
    ends = []
    for name, color, drift in zip(
        names, SERIES, [0.42, 0.40, 0.38, 0.37, 0.35], strict=True
    ):
        values = 100 + np.cumsum(rng.normal(drift, 1.1, len(dates)))
        fig.add_scatter(
            x=dates,
            y=values,
            mode="lines",
            name=name,
            line={"color": color, "width": 2},
        )
        ends.append(values[-1])
    limit = dates[-1] + pd.Timedelta(days=6)
    fig.update_xaxes(range=[dates[0], dates[-1] + pd.Timedelta(days=90)])
    style(
        fig,
        "Line-end labels held in a right-hand gutter",
        "nudge_x sets the offset, xlim sets the gutter, direction='y' stacks them",
        yaxis_title="Index (simulated)",
    )
    return add_text_repel(
        fig,
        [dates[-1]] * len(names),
        ends,
        [f"{name} {end:.0f}" for name, end in zip(names, ends, strict=True)],
        nudge_x=70,
        direction="y",
        xlim=(limit, None),
        max_overlaps=None,
        min_segment_length=0,
        font={"size": 12},
    )


def direction_per_label():
    bottom_x = np.linspace(0.8, 3.2, 12) + 2
    left_y = np.linspace(0.8, 3.2, 12) + 2
    x = np.concatenate([bottom_x, np.full(12, 1.0)])
    y = np.concatenate([np.full(12, 1.0), left_y])
    names = [f"bottom-{i}" for i in range(12)] + [f"left-{i}" for i in range(12)]
    directions = ["y"] * 12 + ["x"] * 12
    fig = go.Figure(
        go.Scatter(x=x, y=y, mode="markers", marker={"size": 9, "color": SERIES[0]})
    )
    fig.update_xaxes(range=[-1.2, 6])
    fig.update_yaxes(range=[-1, 6])
    style(
        fig,
        "Each label can have its own direction",
        "Bottom row moves only vertically, left column only horizontally",
        xaxis_title="x",
        yaxis_title="y",
    )
    return add_label_repel(
        fig, x, y, names, direction=directions, max_overlaps=None, font={"size": 11}
    )


def calls_with_their_own_settings():
    rng = np.random.default_rng(3)
    n = 1500
    effect = rng.normal(0, 1.1, n)
    significance = np.abs(effect) ** 1.6 * rng.uniform(0.4, 1.6, n)
    genes = np.array([f"GENE{i}" for i in range(n)])
    left = (effect < -2.2) & (significance > 3)
    right = (effect > 2.2) & (significance > 3)
    colors = np.where(left, SERIES[0], np.where(right, SERIES[1], MUTED))
    fig = go.Figure(
        go.Scatter(
            x=effect,
            y=significance,
            mode="markers",
            marker={"size": 5, "color": colors},
        )
    )
    fig.update_xaxes(range=[-6, 6])
    style(
        fig,
        "Two calls, one chart, separate settings",
        "Left: top 8 labels kept left of -3.  Right: every label, kept right of 3",
        xaxis_title="log2 fold change",
        yaxis_title="-log10 p",
    )
    fig = add_text_repel(
        fig,
        effect[left],
        significance[left],
        genes[left],
        priority=-effect[left],
        max_labels=8,
        xlim=(None, -3),
        font={"size": 11},
    )
    return add_text_repel(
        fig,
        effect[right],
        significance[right],
        genes[right],
        xlim=(3, None),
        max_overlaps=None,
        font={"size": 11},
    )


def dense_first_render():
    rng = np.random.default_rng(9)
    n = 150
    centres = np.array([[-2.2, -1.0], [0.4, 1.2], [2.4, -0.6]])
    groups = np.arange(n) % 3
    x = centres[groups, 0] + rng.normal(0, 0.75, n)
    y = centres[groups, 1] + rng.normal(0, 0.55, n)
    fig = go.Figure(
        go.Scatter(x=x, y=y, mode="markers", marker={"size": 6, "color": SERIES[0]})
    )
    fig.update_layout(height=720)
    style(
        fig,
        "150 labels, separated on first render",
        "A longer first solve, with crossing connectors untangled along the way",
        xaxis_title="x",
        yaxis_title="y",
    )
    return add_text_repel(
        fig, x, y, [f"item {i}" for i in range(n)], max_overlaps=None, font={"size": 10}
    )


def hidden_label_warning():
    rng = np.random.default_rng(2)
    n = 40
    x = rng.normal(0, 0.08, n)
    y = rng.normal(0, 0.08, n)
    fig = go.Figure(
        go.Scatter(x=x, y=y, mode="markers", marker={"size": 9, "color": SERIES[0]})
    )
    fig.update_xaxes(range=[-1, 1])
    fig.update_yaxes(range=[-1, 1])
    style(
        fig,
        "Hidden labels are now reported",
        "max_overlaps=3 hides most of these. Open the browser console (F12) to see the warning",
        xaxis_title="x",
        yaxis_title="y",
    )
    return add_text_repel(fig, x, y, [f"point {i}" for i in range(n)], max_overlaps=3)


def labels_off_lines():
    rng = np.random.default_rng(21)
    dates = pd.date_range("2025-01-06", periods=104, freq="W")
    fig = go.Figure()
    series = {}
    for name, color, level in zip(
        ["Web", "App", "Store", "Partners"], SERIES, [120, 100, 85, 70], strict=False
    ):
        values = level + np.cumsum(rng.normal(0.25, 2.6, len(dates)))
        series[name] = values
        fig.add_scatter(
            x=dates,
            y=values,
            mode="lines",
            name=name,
            line={"color": color, "width": 2.2},
        )
    events = {
        8: "Spring sale",
        21: "App redesign",
        33: "Outage",
        47: "Holiday peak",
        60: "Price change",
        74: "New market",
        88: "Campaign",
        99: "Year end",
    }
    style(
        fig,
        "Event labels keep clear of every line",
        "avoid_lines: labels stay off all four series, not just the one they mark",
        yaxis_title="Orders (thousands, simulated)",
    )
    return add_label_repel(
        fig,
        [dates[i] for i in events],
        [series["App"][i] for i in events],
        list(events.values()),
        max_overlaps=None,
        font={"size": 12},
        label={"bgcolor": "#fcfcfb", "bordercolor": SERIES[1], "borderwidth": 1},
    )


def labels_off_layout():
    rng = np.random.default_rng(4)
    n = 60
    x = rng.normal(0, 1.2, n)
    y = 0.6 * x + rng.normal(0, 0.8, n)
    fig = go.Figure(
        [
            go.Scatter(
                x=x[: n // 2],
                y=y[: n // 2],
                mode="markers",
                name="Cohort A",
                marker={"size": 9, "color": SERIES[0]},
            ),
            go.Scatter(
                x=x[n // 2 :],
                y=y[n // 2 :],
                mode="markers",
                name="Cohort B",
                marker={"size": 9, "color": SERIES[2]},
            ),
        ]
    )
    fig.add_hline(y=0, line_dash="dash", line_color=INK, line_width=1.2)
    fig.add_vline(x=1, line_dash="dash", line_color=INK, line_width=1.2)
    fig.add_vrect(x0=-1, x1=1, fillcolor=MUTED, opacity=0.25, line_width=0)
    best = int(np.argmax(x + y))
    fig.add_annotation(
        x=x[best],
        y=y[best],
        ax=50,
        ay=-40,
        text="Responders",
        showarrow=True,
        bgcolor="#ffffff",
        bordercolor=INK,
        borderwidth=1,
        font={"size": 13},
    )
    style(
        fig,
        "Labels avoid your annotations, threshold lines and legend",
        "avoid_layout: the shaded band has no outline, so labels may sit on it",
        legend={
            "x": 0.02,
            "y": 0.98,
            "bgcolor": "#ffffff",
            "bordercolor": MUTED,
            "borderwidth": 1,
        },
        xaxis_title="Dose response",
        yaxis_title="Change from baseline",
    )
    return add_text_repel(
        fig, x, y, [f"P{i:02d}" for i in range(n)], max_overlaps=None, font={"size": 11}
    )


def data_frame_and_hover():
    frame = px.data.gapminder().query("year == 2007 and continent == 'Europe'")
    frame = frame.assign(
        about=[
            f"{c}<br>population {p / 1e6:.1f} M<br>life expectancy {e:.1f}"
            for c, p, e in zip(frame.country, frame["pop"], frame.lifeExp, strict=True)
        ]
    )
    fig = px.scatter(
        frame,
        x="gdpPercap",
        y="lifeExp",
        color_discrete_sequence=[SERIES[0]],
        hover_name="country",
    )
    fig.update_traces(marker_size=9)
    style(
        fig,
        "Column names with data=, and hover text on the labels",
        "Hover a label to see its details; this works in saved HTML files too",
        xaxis_title="GDP per capita (US$)",
        yaxis_title="Life expectancy (years)",
    )
    return add_text_repel(
        fig,
        "gdpPercap",
        "lifeExp",
        "country",
        data=frame,
        priority="pop",
        hovertext="about",
        hoverlabel={"bgcolor": "#ffffff", "font": {"size": 12}},
        max_overlaps=None,
        name="countries",
        font={"size": 11},
    )


ORIGINAL_CHARTS = {
    "volcano": (volcano, "Volcano plot of a simulated experiment, as in the README."),
    "cars": (cars, "Boxed labels on a small scatter plot."),
    "facets": (facets, "plotly.express facets on a log axis."),
    "animation": (animation, "Animated figure with labels per frame."),
}

FEATURE_CHARTS = {
    "new_labels_off_lines": (
        labels_off_lines,
        "Event labels kept clear of every line of a time series.",
    ),
    "new_labels_off_layout": (
        labels_off_layout,
        "Labels clear of threshold lines, an annotation and an in-plot legend.",
    ),
    "new_data_frame_and_hover": (
        data_frame_and_hover,
        "Column names with data=, and hover text on every label.",
    ),
    "new_dense_first_render": (
        dense_first_render,
        "150 labels separated on first render, with crossings untangled.",
    ),
    "new_bold_text": (
        bold_text,
        "Bold and superscript text measured at its real width.",
    ),
    "new_color_by_group": (
        color_by_group,
        'Labels matching their group with color="trace".',
    ),
    "new_direction_per_label": (
        direction_per_label,
        "A different movement direction per label, on boxed labels.",
    ),
    "new_line_end_labels": (
        line_end_labels,
        "Line-end labels using nudge_x, xlim and direction on a date axis.",
    ),
    "new_calls_with_own_settings": (
        calls_with_their_own_settings,
        "Two calls in one chart, each with its own max_labels and xlim.",
    ),
    "new_hidden_label_warning": (
        hidden_label_warning,
        "Open the browser console (F12) to see the hidden-label warning.",
    ),
}


def index_page() -> str:
    def rows(charts: dict) -> str:
        return "".join(
            f'<li><a href="{name}.html">{name}</a><span>{html.escape(text)}</span></li>'
            for name, (_, text) in charts.items()
        )

    return f"""<!doctype html>
<meta charset="utf-8">
<title>repelly gallery</title>
<style>
:root {{ --bg:#fcfcfb; --ink:#0b0b0b; --muted:#52514e; --link:#2a78d6; --line:#e4e3de; }}
@media (prefers-color-scheme: dark) {{
  :root {{ --bg:#1a1a19; --ink:#f0efec; --muted:#c3c2b7; --link:#3987e5; --line:#383835; }}
}}
body {{ background:var(--bg); color:var(--ink); font:16px/1.5 system-ui,sans-serif;
       max-width:760px; margin:40px auto; padding:0 16px; }}
h1 {{ font-size:26px; margin:0 0 4px; }} h2 {{ font-size:18px; margin:32px 0 8px; }}
p {{ color:var(--muted); margin:0; }} ul {{ list-style:none; padding:0; margin:0; }}
li {{ display:flex; flex-wrap:wrap; gap:2px 16px; padding:10px 0;
     border-bottom:1px solid var(--line); }}
a {{ color:var(--link); font-weight:600; min-width:250px; }}
span {{ color:var(--muted); flex:1 1 280px; }}
</style>
<h1>repelly gallery</h1>
<p>Every chart shares the local plotly.min.js, so the gallery works offline.</p>
<h2>Features</h2><ul>{rows(FEATURE_CHARTS)}</ul>
<h2>Original examples</h2><ul>{rows(ORIGINAL_CHARTS)}</ul>
"""


def before_after() -> go.Figure:
    """Plotly's own text labels next to repelly's, on the same points."""
    from plotly.subplots import make_subplots

    frame = px.data.gapminder().query("year == 2007 and continent == 'Europe'")
    fig = make_subplots(
        rows=1,
        cols=2,
        horizontal_spacing=0.06,
        subplot_titles=(
            "Plotly text labels",
            "<b>repelly</b>",
        ),
    )
    marker = {"size": 8, "color": SERIES[0]}
    fig.add_scatter(
        x=frame.gdpPercap,
        y=frame.lifeExp,
        text=frame.country,
        mode="markers+text",
        textposition="top center",
        textfont={"size": 11, "color": INK},
        marker=marker,
        row=1,
        col=1,
    )
    fig.add_scatter(
        x=frame.gdpPercap, y=frame.lifeExp, mode="markers", marker=marker, row=1, col=2
    )
    fig.update_layout(
        width=1300,
        height=640,
        showlegend=False,
        template="simple_white",
        font={"family": FONT, "size": 13, "color": INK},
        paper_bgcolor="#ffffff",
        margin={"l": 70, "r": 20, "t": 50, "b": 60},
    )
    fig.update_annotations(font={"size": 16})
    fig.update_xaxes(type="log", title_text="GDP per capita (US$, log scale)")
    fig.update_yaxes(title_text="Life expectancy (years)", col=1)
    return add_text_repel(
        fig,
        frame.gdpPercap,
        frame.lifeExp,
        frame.country,
        row=1,
        col=2,
        max_overlaps=None,
        font={"size": 11, "color": INK},
    )


# Gallery charts shown as thumbnails in the README. They are laid out at the
# size they have in the gallery and scaled down, so the labels are placed as
# they are interactively.
README_THUMBNAILS = {
    "labels-off-lines.png": labels_off_lines,
    "line-end-labels.png": line_end_labels,
    "labels-off-layout.png": labels_off_layout,
}


def readme_images(folder: Path = Path("docs/images")) -> None:
    """Write the README's images: the volcano plot, a comparison, thumbnails."""
    folder.mkdir(parents=True, exist_ok=True)
    for dark, name in ((False, "volcano.png"), (True, "volcano-dark.png")):
        volcano(dark=dark).write_image(folder / name, scale=2)
        print(f"wrote {folder / name}")
    before_after().write_image(folder / "before-after.png", scale=2)
    print(f"wrote {folder / 'before-after.png'}")
    for name, build in README_THUMBNAILS.items():
        build().write_image(folder / name, width=1200, height=760, scale=0.75)
        print(f"wrote {folder / name}")


def main(argv: Sequence[str] = ()) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--readme-images",
        action="store_true",
        help="write the README images to docs/images instead of the gallery",
    )
    if parser.parse_args(list(argv)).readme_images:
        readme_images()
        return
    output = Path("gallery_output")
    output.mkdir(exist_ok=True)
    for name, (build, _) in {**ORIGINAL_CHARTS, **FEATURE_CHARTS}.items():
        path = output / f"{name}.html"
        build().write_html(path, include_plotlyjs="directory")
        print(f"wrote {path}")
    (output / "index.html").write_text(index_page(), encoding="utf-8")
    print(f"wrote {output / 'index.html'}")


if __name__ == "__main__":
    main(sys.argv[1:])
