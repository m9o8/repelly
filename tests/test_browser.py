# repelly - https://github.com/m9o8/repelly
# Copyright (C) 2026 Moritz Peist
# SPDX-License-Identifier: GPL-3.0-or-later
# This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License, version 3 or later. See <https://www.gnu.org/licenses/>.

"""End-to-end tests: real figures, real Plotly, real label geometry in Chrome."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
import pytest
from plotly.offline import get_plotlyjs
from plotly.subplots import make_subplots

import repelly
from repelly import __version__, add_label_repel, add_text_repel, bake
from repelly._renderers import iframe_html
from repelly._runtime import runtime_js

pytestmark = pytest.mark.browser

GD = "document.querySelector('.js-plotly-plot')"

COUNT_OURS = f"""() => ({GD}.layout.annotations || [])
  .filter(a => (a.name || '').startsWith('repelly-')).length"""

SETTLED = f"""() => {{
  const gd = {GD};
  return gd && gd.__repelly && !gd.__repelly.applying && !gd.__repelly.timer && !!gd.__repelly.parts;
}}"""

BOXES = """() => Array.from(document.querySelectorAll('.annotation'))
  .filter(el => el.querySelector('.annotation-text'))
  .map(el => {
    const r = el.querySelector('.bg').getBoundingClientRect();
    return {left: r.left, right: r.right, top: r.top, bottom: r.bottom,
            text: el.querySelector('.annotation-text').textContent};
  })"""


def render(page, fig, tmp_path, **kwargs):
    target = tmp_path / "plot.html"
    fig.write_html(target, include_plotlyjs=True, **kwargs)
    page.goto(target.as_uri())
    wait_settled(page)


def wait_settled(page):
    page.wait_for_function(SETTLED, timeout=15000)
    page.wait_for_timeout(250)
    page.wait_for_function(SETTLED, timeout=15000)


def overlaps(boxes):
    pairs = []
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            if (
                a["left"] < b["right"] - 0.5
                and b["left"] < a["right"] - 0.5
                and a["top"] < b["bottom"] - 0.5
                and b["top"] < a["bottom"] - 0.5
            ):
                pairs.append((a["text"], b["text"]))
    return pairs


def dense_figure(n=30):
    xs = [1 + 0.02 * (i % 6) for i in range(n)]
    ys = [1 + 0.03 * (i // 6) for i in range(n)]
    names = [f"label-{i}" for i in range(n)]
    fig = go.Figure(go.Scatter(x=xs, y=ys, mode="markers"))
    return fig, xs, ys, names


def ours(page):
    return page.evaluate(
        f"() => {GD}.layout.annotations.filter(a => (a.name||'').startsWith('repelly-'))"
    )


def test_labels_render_without_overlap(page, tmp_path):
    fig, xs, ys, names = dense_figure()
    render(page, add_text_repel(fig, xs, ys, names, max_overlaps=None), tmp_path)
    boxes = page.evaluate(BOXES)
    assert len(boxes) == len(names)
    assert overlaps(boxes) == []
    assert page.console_errors == []


def test_measured_box_matches_solver_position(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers"))
    result = add_text_repel(fig, [1], [1], ["hello world"])
    render(page, result, tmp_path)
    data = page.evaluate(f"""() => {{
      const gd = {GD};
      const a = gd.layout.annotations[0];
      const xa = gd._fullLayout.xaxis, ya = gd._fullLayout.yaxis;
      const plot = gd.getBoundingClientRect();
      return {{ expectX: plot.left + xa._offset + xa.d2p(1) + a.ax,
                expectY: plot.top + ya._offset + ya.d2p(1) + a.ay }};
    }}""")
    box = page.evaluate(BOXES)[0]
    assert (box["left"] + box["right"]) / 2 == pytest.approx(data["expectX"], abs=1.5)
    assert (box["top"] + box["bottom"]) / 2 == pytest.approx(data["expectY"], abs=1.5)


def test_label_box_style_applies(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers"))
    result = add_label_repel(
        fig, [1], [1], ["boxed"], label={"bgcolor": "rgb(255, 0, 0)"}
    )
    render(page, result, tmp_path)
    assert ours(page)[0]["bgcolor"] == "rgb(255, 0, 0)"


def test_settles_without_relayout_loop(page, tmp_path):
    fig, xs, ys, names = dense_figure()
    render(page, add_text_repel(fig, xs, ys, names), tmp_path)
    page.evaluate(
        f"() => {{ window.__n = 0; {GD}.on('plotly_relayout', () => window.__n++); }}"
    )
    page.wait_for_timeout(800)
    assert page.evaluate("() => window.__n") == 0


def test_user_annotations_preserved(page, tmp_path):
    fig, xs, ys, names = dense_figure(5)
    fig.add_annotation(x=1, y=1, text="user note", showarrow=False)
    render(page, add_text_repel(fig, xs, ys, names), tmp_path)
    texts = page.evaluate(f"() => {GD}.layout.annotations.map(a => a.text)")
    assert "user note" in texts
    assert len(texts) == 6


def test_zoom_resolves_and_hides_points_out_of_view(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2, 3], y=[1, 2, 3], mode="markers"))
    render(page, add_text_repel(fig, [1, 2, 3], [1, 2, 3], list("abc")), tmp_path)
    assert page.evaluate(COUNT_OURS) == 3
    page.evaluate(
        f"() => Plotly.relayout({GD}, {{'xaxis.range': [0.5, 1.5], 'yaxis.range': [0.5, 1.5]}})"
    )
    page.wait_for_function(f"{COUNT_OURS} === 1")
    wait_settled(page)
    assert ours(page)[0]["text"] == "a"


def test_on_render_only_does_not_resolve_on_zoom(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2, 3], y=[1, 2, 3], mode="markers"))
    render(
        page,
        add_text_repel(fig, [1, 2, 3], [1, 2, 3], list("abc"), on="render"),
        tmp_path,
    )
    page.evaluate(f"() => Plotly.relayout({GD}, {{'xaxis.range': [0.5, 1.5]}})")
    page.wait_for_timeout(500)
    assert page.evaluate(COUNT_OURS) == 3


def test_resize_resolves(page, tmp_path):
    fig, xs, ys, names = dense_figure(12)
    render(page, add_text_repel(fig, xs, ys, names, max_overlaps=None), tmp_path)
    page.set_viewport_size({"width": 500, "height": 400})
    page.wait_for_timeout(600)
    wait_settled(page)
    assert overlaps(page.evaluate(BOXES)) == []


def test_autorange_axes_are_pinned_and_reset_works(page, tmp_path):
    fig, xs, ys, names = dense_figure(10)
    render(page, add_text_repel(fig, xs, ys, names), tmp_path)
    initial = page.evaluate(f"() => {GD}._fullLayout.xaxis.range.slice()")
    assert page.evaluate(f"() => {GD}._fullLayout.xaxis.autorange") is False
    page.evaluate(f"() => Plotly.relayout({GD}, {{'xaxis.range': [1.0, 1.02]}})")
    wait_settled(page)
    assert page.evaluate(f"() => {GD}._fullLayout.xaxis.range") == [1.0, 1.02]

    box = page.evaluate(f"""() => {{
      const r = {GD}.querySelector('.nsewdrag').getBoundingClientRect();
      return [r.left + r.width / 2, r.top + r.height / 2];
    }}""")
    page.mouse.dblclick(box[0], box[1])
    page.wait_for_function(f"() => {GD}._fullLayout.xaxis.range[1] !== 1.02")
    wait_settled(page)
    assert page.evaluate(f"() => {GD}._fullLayout.xaxis.range") == pytest.approx(
        initial, rel=1e-6
    )
    assert page.evaluate(COUNT_OURS) == 10


def test_notebook_iframe_renders_labels(page, tmp_path):
    fig, xs, ys, names = dense_figure(6)
    labelled = add_text_repel(fig, xs, ys, names, max_overlaps=None)
    target = tmp_path / "host.html"
    target.write_text(
        f"<!doctype html><body>{iframe_html(labelled, SimpleNamespace(include_plotlyjs=True))}</body>",
        encoding="utf-8",
    )
    page.goto(target.as_uri())
    inner = page.frame_locator("iframe").locator(".annotation-text")
    inner.first.wait_for(timeout=15000)
    page.wait_for_timeout(300)
    assert inner.count() == 6
    assert page.console_errors == []


def test_show_passes_runtime_to_browser_renderer(monkeypatch):
    opened = []
    monkeypatch.setattr(
        "plotly.io._base_renderers.open_html_in_browser",
        lambda html, *args, **kwargs: opened.append(html),
    )
    fig = go.Figure(go.Scatter(x=[1], y=[1], mode="markers"))
    labelled = add_text_repel(fig, [1], [1], ["a"])
    labelled.show(renderer="browser")
    pio.show(go.Figure(labelled), renderer="browser")
    assert len(opened) == 2
    assert all("window.repelly.attach" in html for html in opened)


def test_plain_figure_html_renders_labels(page, tmp_path):
    fig, xs, ys, names = dense_figure(8)
    plain = go.Figure(add_text_repel(fig, xs, ys, names, max_overlaps=None))
    target = tmp_path / "plot.html"
    repelly.write_html(plain, target, include_plotlyjs=True)
    page.goto(target.as_uri())
    wait_settled(page)
    assert page.evaluate(COUNT_OURS) == 8
    assert overlaps(page.evaluate(BOXES)) == []


def test_patched_plotly_export_renders_labels(page, tmp_path):
    fig, xs, ys, names = dense_figure(8)
    plain = go.Figure(add_text_repel(fig, xs, ys, names, max_overlaps=None))
    repelly.patch_plotly()
    try:
        render(page, plain, tmp_path)
    finally:
        repelly.patch_plotly(False)
    assert page.evaluate(COUNT_OURS) == 8


def test_graph_keeps_its_plotly_when_another_copy_loads(page, tmp_path):
    # The JupyterLab sequence: repelly's script runs first, the extension then
    # loads its Plotly, and Plotly's notebook renderer loads a second copy that
    # replaces window.Plotly. The extension keeps drawing with its own copy,
    # which is the only one that can edit its graphs.
    fig, xs, ys, names = dense_figure(6)
    labelled = add_text_repel(fig, xs, ys, names, max_overlaps=None)
    target = tmp_path / "two.html"
    target.write_text(
        "<!doctype html><body>"
        f"<script>{runtime_js()}\nwindow.repelly.autoAttach();</script>"
        '<div id="first"></div></body>',
        encoding="utf-8",
    )
    page.goto(target.as_uri())
    page.add_script_tag(content=get_plotlyjs())
    page.evaluate("() => { window.firstPlotly = window.Plotly; }")
    page.add_script_tag(content=get_plotlyjs())
    assert page.evaluate("() => window.Plotly !== window.firstPlotly")
    page.evaluate(
        f"() => {{ const fig = {labelled.to_json()};"
        "return firstPlotly.newPlot('first', fig.data, fig.layout); }"
    )
    wait_settled(page)
    assert page.evaluate(COUNT_OURS) == 6
    # A zoom that hides three points makes repelly redraw its labels through
    # Plotly rather than move them in place.
    page.evaluate(
        "() => firstPlotly.relayout(document.getElementById('first'), "
        "{'xaxis.range': [0.99, 1.05], 'yaxis.range': [0.98, 1.05]})"
    )
    page.wait_for_timeout(200)
    wait_settled(page)
    assert page.evaluate(COUNT_OURS) == 3
    assert page.console_errors == []


def test_native_script_attaches_to_a_chart_drawn_after_it(page, tmp_path):
    # JupyterLab: the runtime is displayed just before Plotly's own chart output,
    # so it must find a chart that appears later in the same page.
    fig, xs, ys, names = dense_figure(6)
    labelled = add_text_repel(fig, xs, ys, names, max_overlaps=None)
    target = tmp_path / "lab.html"
    target.write_text(
        "<!doctype html><body>"
        f"<script>{get_plotlyjs()}</script>"
        f"<script>{runtime_js()}\nwindow.repelly.autoAttach();</script>"
        '<div id="later"></div>'
        "<script>setTimeout(function () {"
        f"var fig = {labelled.to_json()};"
        "Plotly.newPlot('later', fig.data, fig.layout);"
        "}, 300);</script></body>",
        encoding="utf-8",
    )
    page.goto(target.as_uri())
    wait_settled(page)
    assert page.evaluate(COUNT_OURS) == 6
    assert page.console_errors == []


@pytest.mark.parametrize(
    ("x_values", "layout"),
    [
        ([1, 10, 100], {"xaxis_type": "log"}),
        (["2024-01-01", "2024-02-01", "2024-03-01"], {}),
        (["red", "green", "blue"], {}),
        ([1, 2, 3], {"xaxis_autorange": "reversed"}),
    ],
    ids=["log", "date", "category", "reversed"],
)
def test_axis_types_place_anchor_on_point(page, tmp_path, x_values, layout):
    fig = go.Figure(go.Scatter(x=x_values, y=[1, 2, 3], mode="markers"))
    fig.update_layout(**layout)
    render(page, add_text_repel(fig, x_values, [1, 2, 3], list("abc")), tmp_path)
    assert page.evaluate(COUNT_OURS) == 3
    assert page.evaluate(f"""() => {{
      const gd = {GD};
      const xa = gd._fullLayout.xaxis;
      const heads = Array.from(document.querySelectorAll('.annotation-arrow-g path'));
      const anns = gd._fullLayout.annotations;
      return anns.every((a, i) => {{
        const expected = xa.d2p({x_values!r}[i]) + xa._offset;
        return Math.abs(xa._offset + xa.r2p(a.x) - expected) < 1;
      }});
    }}""")


def test_subplots_solve_each_panel(page, tmp_path):
    fig = make_subplots(rows=1, cols=2)
    fig.add_scatter(x=[1, 2], y=[1, 2], mode="markers", row=1, col=1)
    fig.add_scatter(x=[1, 2], y=[1, 2], mode="markers", row=1, col=2)
    result = add_text_repel(fig, [1, 2], [1, 2], ["L1", "L2"], row=1, col=1)
    result = add_text_repel(result, [1, 2], [1, 2], ["R1", "R2"], row=1, col=2)
    render(page, result, tmp_path)
    data = ours(page)
    assert {a["xref"] for a in data} == {"x", "x2"}
    panels = page.evaluate(f"""() => ['xaxis', 'xaxis2'].map(n => {{
      const a = {GD}._fullLayout[n]; return [a._offset, a._length];
    }})""")
    plot_left = page.evaluate(f"() => {GD}.getBoundingClientRect().left")
    boxes = {b["text"]: b for b in page.evaluate(BOXES)}
    for name, (offset, length) in zip("LR", panels, strict=True):
        for suffix in "12":
            box = boxes[name + suffix]
            assert plot_left + offset - 1 <= box["left"]
            assert box["right"] <= plot_left + offset + length + 1


def test_px_facets(page, tmp_path):
    frame = pd.DataFrame(
        {
            "x": [1, 2, 3, 4],
            "y": [1, 2, 3, 4],
            "g": ["a", "a", "b", "b"],
            "n": list("pqrs"),
        }
    )
    fig = px.scatter(frame, x="x", y="y", facet_col="g", text="n")
    fig.update_traces(mode="markers")
    render(page, add_text_repel(fig), tmp_path)
    assert page.evaluate(COUNT_OURS) == 4


def test_legend_hidden_trace_hides_labels(page, tmp_path):
    fig = go.Figure()
    fig.add_scatter(x=[1, 2], y=[1, 2], text=["a", "b"], mode="markers", name="one")
    fig.add_scatter(x=[3, 4], y=[3, 4], text=["c", "d"], mode="markers", name="two")
    render(page, add_text_repel(fig), tmp_path)
    assert page.evaluate(COUNT_OURS) == 4
    page.evaluate(f"() => Plotly.restyle({GD}, {{visible: 'legendonly'}}, [1])")
    page.wait_for_function(f"{COUNT_OURS} === 2")
    assert sorted(a["text"] for a in ours(page)) == ["a", "b"]


def test_priority_and_max_labels(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2, 3], y=[1, 2, 3], mode="markers"))
    result = add_text_repel(
        fig, [1, 2, 3], [1, 2, 3], list("abc"), priority=[1, 3, 2], max_labels=2
    )
    render(page, result, tmp_path)
    assert sorted(a["text"] for a in ours(page)) == ["b", "c"]


def test_visibility_mask(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2, 3], y=[1, 2, 3], mode="markers"))
    result = add_text_repel(
        fig, [1, 2, 3], [1, 2, 3], list("abc"), visible=[True, False, True]
    )
    render(page, result, tmp_path)
    assert sorted(a["text"] for a in ours(page)) == ["a", "c"]


def test_animation_frames(page, tmp_path):
    frame = pd.DataFrame(
        {
            "x": [1, 2, 1, 2],
            "y": [1, 2, 2, 1],
            "t": ["one", "one", "two", "two"],
            "n": list("pqrs"),
        }
    )
    fig = px.scatter(frame, x="x", y="y", animation_frame="t", text="n")
    fig.update_traces(mode="markers")
    fig.update_xaxes(range=[0, 3])
    fig.update_yaxes(range=[0, 3])
    render(page, add_text_repel(fig), tmp_path, auto_play=False)
    assert sorted(a["text"] for a in ours(page)) == ["p", "q"]
    page.evaluate(
        f"() => Plotly.animate({GD}, ['two'], {{mode: 'immediate', frame: {{duration: 0}}, transition: {{duration: 0}}}})"
    )
    page.wait_for_function(
        f"""() => ({GD}.layout.annotations || []).some(a => a.text === 'r')"""
    )
    wait_settled(page)
    assert sorted(a["text"] for a in ours(page)) == ["r", "s"]
    assert page.console_errors == []


def test_scattergl_points_are_avoided(page, tmp_path):
    fig = go.Figure(
        go.Scattergl(x=[1, 1.01, 1.02], y=[1, 1, 1], mode="markers", marker_size=12)
    )
    render(page, add_text_repel(fig, [1.01], [1], ["gl"]), tmp_path)
    assert page.evaluate(COUNT_OURS) == 1
    assert page.console_errors == []


def test_line_end_labels_follow_the_readme(page, tmp_path):
    frame = px.data.stocks().melt(id_vars="date", var_name="ticker")
    frame["date"] = pd.to_datetime(frame["date"])
    fig = px.line(frame, x="date", y="value", color="ticker")
    last = frame["date"].max()
    fig.update_xaxes(range=[frame["date"].min(), last + pd.Timedelta(days=120)])
    labelled = add_text_repel(
        fig,
        text=lambda trace: [""] * (len(trace.x) - 1) + [trace.name],
        direction="y",
        nudge_x=30,
        xlim=(last, None),
        color="trace",
        max_overlaps=None,
    )
    render(page, labelled, tmp_path)
    found = page.evaluate(
        f"""() => {GD}.layout.annotations
          .filter(a => a.name.startsWith('repelly-'))
          .map(a => [a.text, a.font.color, a.ax])"""
    )
    colors = {trace.name: trace.line.color for trace in fig.data}
    assert sorted(text for text, _, _ in found) == sorted(colors)
    assert all(color == colors[text] for text, color, _ in found)
    assert all(ax > 0 for _, _, ax in found)
    assert page.console_errors == []


def test_align_reaches_the_drawn_label(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers"))
    labelled = add_label_repel(
        fig, [1, 2], [1, 2], ["short<br>much longer line", "b"], align="right"
    )
    render(page, labelled, tmp_path)
    aligns = page.evaluate(
        f"""() => {GD}._fullLayout.annotations
          .filter(a => a.name.startsWith('repelly-')).map(a => a.align)"""
    )
    assert aligns == ["right", "right"]
    assert page.console_errors == []


def test_many_labels_finish_quickly(page, tmp_path):
    n = 400
    xs = [i % 20 for i in range(n)]
    ys = [i // 20 for i in range(n)]
    names = [f"n{i}" for i in range(n)]
    fig = go.Figure(go.Scatter(x=xs, y=ys, mode="markers"))
    render(page, add_text_repel(fig, xs, ys, names), tmp_path)
    assert page.evaluate(COUNT_OURS) > 0
    assert page.console_errors == []


def test_bake_returns_plain_figure_with_positions(chrome_path):
    fig, xs, ys, names = dense_figure(12)
    baked = bake(
        add_text_repel(fig, xs, ys, names, max_overlaps=None), width=800, height=500
    )
    assert type(baked) is go.Figure
    assert len(baked.layout.annotations) == 12
    assert baked.layout.meta is None
    assert baked.layout.xaxis.range is not None
    assert all(a.axref == "pixel" for a in baked.layout.annotations)


def test_bake_is_deterministic(chrome_path):
    fig, xs, ys, names = dense_figure(12)
    labelled = add_text_repel(fig, xs, ys, names, max_overlaps=None)
    first = bake(labelled, width=800, height=500)
    second = bake(labelled, width=800, height=500)
    assert [(a.ax, a.ay) for a in first.layout.annotations] == [
        (a.ax, a.ay) for a in second.layout.annotations
    ]


def test_write_image_produces_png(chrome_path, tmp_path):
    fig, xs, ys, names = dense_figure(6)
    target = tmp_path / "plot.png"
    add_text_repel(fig, xs, ys, names).write_image(target, width=600, height=400)
    assert target.read_bytes().startswith(b"\x89PNG")


def test_bake_fixes_the_size_it_solved_for(chrome_path, monkeypatch):
    monkeypatch.setattr(pio.defaults, "default_width", 900)
    monkeypatch.setattr(pio.defaults, "default_height", 350)
    fig, xs, ys, names = dense_figure(6)
    baked = bake(add_text_repel(fig, xs, ys, names))
    assert (baked.layout.width, baked.layout.height) == (900, 350)


def test_bake_keeps_special_characters(chrome_path):
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers"))
    names = ["10 kg", "a & <b>b</b>"]
    baked = bake(add_text_repel(fig, [1, 2], [1, 2], names), width=600, height=400)
    assert sorted(a.text for a in baked.layout.annotations) == sorted(names)


def test_plain_figure_is_returned_by_bake_without_labels(chrome_path):
    fig = go.Figure(go.Scatter(x=[1], y=[1]))
    assert len(bake(fig).layout.annotations) == 0


def test_max_labels_applies_to_each_call(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2, 3, 4], y=[1, 2, 3, 4], mode="markers"))
    result = add_text_repel(fig, [1, 2], [1, 2], ["a", "b"], max_labels=1)
    result = add_text_repel(result, [3, 4], [3, 4], ["c", "d"])
    render(page, result, tmp_path)
    assert sorted(a["text"] for a in ours(page)) == ["a", "c", "d"]


def test_max_overlaps_applies_to_each_call(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers"))
    xs, ys = [1.5] * 3, [1.5] * 3
    result = add_text_repel(fig, xs, ys, ["k1", "k2", "k3"], max_overlaps=None)
    result = add_text_repel(result, xs, ys, ["d1", "d2", "d3"], max_overlaps=0)
    render(page, result, tmp_path)
    assert sorted(a["text"] for a in ours(page)) == ["k1", "k2", "k3"]


@pytest.mark.parametrize(
    ("template", "font"),
    [
        ("<b>WWWWWWWW{}</b>", {"size": 16}),
        ("<b>WWWW</b>WWWW{}", {"size": 16}),
        ("WWWWWWWW{}", {"size": 16, "weight": "bold"}),
        ("<i><b>WWWWWWWW{}</b></i>", {"size": 16}),
    ],
    ids=["bold-tag", "partly-bold", "font-weight", "bold-italic"],
)
def test_styled_text_is_measured_for_real(page, tmp_path, template, font):
    xs = [1.0 + 0.002 * i for i in range(5)]
    ys = [1.0] * 5
    fig = go.Figure(go.Scatter(x=[0, 2], y=[0, 2], mode="markers"))
    result = add_text_repel(
        fig,
        xs,
        ys,
        [template.format(i) for i in range(5)],
        direction="x",
        box_padding=0,
        avoid_points=False,
        max_overlaps=None,
        font=font,
    )
    render(page, result, tmp_path)
    boxes = page.evaluate(BOXES)
    assert len(boxes) == 5
    assert overlaps(boxes) == []


def test_multiline_and_entities_are_measured(page, tmp_path):
    xs = [1.0 + 0.002 * i for i in range(4)]
    names = [f"<b>first</b><br>A&amp;B WWWW{i}<sup>2</sup>" for i in range(4)]
    fig = go.Figure(go.Scatter(x=[0, 2], y=[0, 2], mode="markers"))
    result = add_text_repel(
        fig,
        xs,
        [1.0] * 4,
        names,
        direction="y",
        box_padding=0,
        avoid_points=False,
        max_overlaps=None,
        font={"size": 14},
    )
    render(page, result, tmp_path)
    boxes = page.evaluate(BOXES)
    assert len(boxes) == 4
    assert overlaps(boxes) == []


def test_color_per_label_reaches_the_page(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers"))
    result = add_text_repel(
        fig,
        [1, 2],
        [1, 2],
        ["a", "b"],
        color=["rgb(255, 0, 0)", "rgb(0, 0, 255)"],
        font={"size": 15},
    )
    render(page, result, tmp_path)
    fills = page.evaluate("""() => Object.fromEntries(
      Array.from(document.querySelectorAll('.annotation-text')).map(
        el => [el.textContent, el.style.fill]))""")
    assert fills == {"a": "rgb(255, 0, 0)", "b": "rgb(0, 0, 255)"}
    assert {a["font"]["size"] for a in ours(page)} == {15}


def test_color_trace_matches_px_group_colors(page, tmp_path):
    frame = pd.DataFrame(
        {"x": [1, 2, 3, 4], "y": [1, 2, 3, 4], "g": list("aabb"), "n": list("pqrs")}
    )
    fig = px.scatter(frame, x="x", y="y", color="g", text="n")
    fig.update_traces(mode="markers")
    render(page, add_text_repel(fig, color="trace"), tmp_path)
    colors = {a["text"]: a["font"]["color"] for a in ours(page)}
    assert colors["p"] == colors["q"] != colors["r"] == colors["s"]


def test_color_trace_uses_default_colorway(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], text=["a", "b"], mode="markers"))
    render(page, add_text_repel(fig, color="trace"), tmp_path)
    expected = page.evaluate(f"() => {GD}._fullData[0].marker.color")
    assert {a["font"]["color"] for a in ours(page)} == {expected}


def test_direction_per_label_constrains_each_label(page, tmp_path):
    xs = [1.0, 1.001, 1.002, 1.003]
    fig = go.Figure(go.Scatter(x=[0, 2], y=[0, 2], mode="markers"))
    result = add_text_repel(
        fig,
        xs,
        [1.0] * 4,
        list("abcd"),
        direction=["x", "y", "x", "y"],
        max_overlaps=None,
    )
    render(page, result, tmp_path)
    moved = {a["text"]: (a["ax"], a["ay"]) for a in ours(page)}
    assert moved["a"][1] == 0 and moved["c"][1] == 0
    assert moved["b"][0] == 0 and moved["d"][0] == 0


def plot_box(page, xaxis="xaxis", yaxis="yaxis"):
    return page.evaluate(f"""() => {{
      const gd = {GD};
      const rect = gd.getBoundingClientRect();
      const xa = gd._fullLayout.{xaxis}, ya = gd._fullLayout.{yaxis};
      return {{left: rect.left + xa._offset, top: rect.top + ya._offset,
               width: xa._length, height: ya._length}};
    }}""")


def test_nudge_moves_label_right_and_up(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[0, 2], y=[0, 2], mode="markers"))
    render(page, add_text_repel(fig, [1], [1], ["a"], nudge_x=90, nudge_y=60), tmp_path)
    annotation = ours(page)[0]
    assert annotation["ax"] == pytest.approx(90, abs=3)
    assert annotation["ay"] == pytest.approx(-60, abs=3)


def test_nudge_differs_per_label_and_labels_still_separate(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[0, 2], y=[0, 2], mode="markers"))
    xs = [1.0, 1.001, 1.002, 1.5]
    result = add_text_repel(
        fig, xs, [1.0] * 4, ["aaaa", "bbbb", "cccc", "dddd"], nudge_y=[50, 50, 50, -70]
    )
    render(page, result, tmp_path)
    moved = {a["text"]: a["ay"] for a in ours(page)}
    assert moved["dddd"] == pytest.approx(70, abs=3)
    assert all(moved[name] < 0 for name in ("aaaa", "bbbb", "cccc"))
    assert overlaps(page.evaluate(BOXES)) == []


def test_nudged_label_survives_zoom(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[0, 2], y=[0, 2], mode="markers"))
    render(page, add_text_repel(fig, [1], [1], ["a"], nudge_x=90), tmp_path)
    page.evaluate(f"() => Plotly.relayout({GD}, {{'xaxis.range': [0.5, 1.5]}})")
    page.wait_for_timeout(300)
    wait_settled(page)
    assert ours(page)[0]["ax"] == pytest.approx(90, abs=3)


@pytest.mark.parametrize(
    ("xs", "limit", "layout"),
    [
        ([1, 2, 3, 4], (2.5, None), {}),
        ([10, 100, 1000, 10000], (500, None), {"xaxis_type": "log"}),
        (
            ["2024-01-01", "2024-02-01", "2024-03-01", "2024-04-01"],
            ("2024-02-15", None),
            {},
        ),
        ([1, 2, 3, 4], (2.5, None), {"xaxis_autorange": "reversed"}),
    ],
    ids=["linear", "log", "date", "reversed"],
)
def test_xlim_keeps_labels_on_one_side(page, tmp_path, xs, limit, layout):
    fig = go.Figure(go.Scatter(x=xs, y=[1, 2, 3, 4], mode="markers"))
    fig.update_layout(**layout)
    render(
        page, add_text_repel(fig, xs, [1, 2, 3, 4], list("abcd"), xlim=limit), tmp_path
    )
    boundary = page.evaluate(f"""() => {{
      const gd = {GD};
      const xa = gd._fullLayout.xaxis;
      return gd.getBoundingClientRect().left + xa._offset + xa.d2p({limit[0]!r});
    }}""")
    reversed_axis = bool(layout.get("xaxis_autorange"))
    boxes = page.evaluate(BOXES)
    assert len(boxes) == 4
    for box in boxes:
        if reversed_axis:
            assert box["right"] <= boundary + 1
        else:
            assert box["left"] >= boundary - 1


def test_ylim_upper_bound_is_respected(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2, 3], y=[1, 2, 3], mode="markers"))
    render(
        page,
        add_text_repel(fig, [1, 2, 3], [1, 2, 3], list("abc"), ylim=(None, 1.5)),
        tmp_path,
    )
    boundary = page.evaluate(f"""() => {{
      const gd = {GD};
      const ya = gd._fullLayout.yaxis;
      return gd.getBoundingClientRect().top + ya._offset + ya.d2p(1.5);
    }}""")
    assert all(box["top"] >= boundary - 1 for box in page.evaluate(BOXES))


def test_limit_outside_the_view_does_not_lose_labels(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers"))
    result = add_text_repel(fig, [1, 2], [1, 2], ["a", "b"], xlim=(100, 200))
    render(page, result, tmp_path)
    assert page.evaluate(COUNT_OURS) == 2
    assert page.console_errors == []
    box = plot_box(page)
    for label in page.evaluate(BOXES):
        assert label["right"] <= box["left"] + box["width"] + 1


def test_limits_apply_to_each_call_only(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2, 3], y=[1, 2, 3], mode="markers"))
    result = add_text_repel(fig, [1], [1], ["free"])
    result = add_text_repel(result, [2], [2], ["held"], xlim=(2.5, None))
    render(page, result, tmp_path)
    boundary = page.evaluate(f"""() => {{
      const gd = {GD};
      const xa = gd._fullLayout.xaxis;
      return gd.getBoundingClientRect().left + xa._offset + xa.d2p(2.5);
    }}""")
    boxes = {b["text"]: b for b in page.evaluate(BOXES)}
    assert boxes["held"]["left"] >= boundary - 1
    assert boxes["free"]["left"] < boundary


def test_bake_keeps_nudges(chrome_path):
    fig = go.Figure(go.Scatter(x=[0, 2], y=[0, 2], mode="markers"))
    labelled = add_text_repel(fig, [1], [1], ["a"], nudge_x=90)
    baked = bake(labelled, width=800, height=500)
    assert baked.layout.annotations[0].ax == pytest.approx(90, abs=3)


CROWDED = {"x": [1.0] * 12, "y": [1.0] * 12, "text": [f"label-{i}" for i in range(12)]}


def collect_warnings(page):
    messages = []
    page.on(
        "console",
        lambda m: messages.append(m.text) if m.type == "warning" else None,
    )
    return messages


def test_dropped_labels_are_reported_in_the_console(page, tmp_path):
    messages = collect_warnings(page)
    fig = go.Figure(go.Scatter(x=[0, 2], y=[0, 2], mode="markers"))
    render(page, add_text_repel(fig, **CROWDED, max_overlaps=1), tmp_path)
    assert [m for m in messages if "10 labels hidden" in m and "max_overlaps" in m]


def test_no_warning_when_everything_fits(page, tmp_path):
    messages = collect_warnings(page)
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers"))
    render(page, add_text_repel(fig, [1, 2], [1, 2], ["a", "b"]), tmp_path)
    assert not [m for m in messages if "repelly" in m]


def test_repeated_solves_do_not_repeat_the_warning(page, tmp_path):
    messages = collect_warnings(page)
    fig = go.Figure(go.Scatter(x=[0, 2], y=[0, 2], mode="markers"))
    render(page, add_text_repel(fig, **CROWDED, max_overlaps=1), tmp_path)
    for upper in (1.9, 1.8, 1.7):
        page.evaluate(f"() => Plotly.relayout({GD}, {{'xaxis.range': [0, {upper}]}})")
        page.wait_for_timeout(250)
        wait_settled(page)
    assert len([m for m in messages if "labels hidden" in m]) == 1


def test_labels_that_cannot_separate_are_reported(page, tmp_path):
    messages = collect_warnings(page)
    n = 60
    fig = go.Figure(go.Scatter(x=[0, 2], y=[0, 2], mode="markers"))
    fig.update_layout(width=320, height=260)
    result = add_text_repel(
        fig, [1.0] * n, [1.0] * n, ["a-long-label"] * n, max_overlaps=None
    )
    render(page, result, tmp_path)
    assert [m for m in messages if "labels still overlap" in m]


def test_bake_warns_about_dropped_labels(chrome_path):
    fig = go.Figure(go.Scatter(x=[0, 2], y=[0, 2], mode="markers"))
    labelled = add_text_repel(fig, **CROWDED, max_overlaps=1)
    with pytest.warns(UserWarning, match="hid 10 labels"):
        bake(labelled, width=700, height=500)


def test_bake_is_quiet_when_everything_fits(chrome_path, recwarn):
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers"))
    bake(add_text_repel(fig, [1, 2], [1, 2], ["a", "b"]), width=700, height=500)
    assert not [w for w in recwarn if "repelly" in str(w.message)]


RECORD_SOLVER_BUDGETS = """(() => {
  let api;
  window.__budgets = [];
  Object.defineProperty(window, '__repellySolver', {
    configurable: true,
    get() { return api; },
    set(value) {
      const original = value.solve;
      value.solve = function (input) {
        window.__budgets.push(input.options.maxTimeMs);
        return original(input);
      };
      api = value;
    },
  });
})()"""


def budgets(page):
    return page.evaluate("() => window.__budgets")


def test_first_render_gets_the_longer_budget_and_zoom_the_short_one(page, tmp_path):
    page.add_init_script(RECORD_SOLVER_BUDGETS)
    fig = go.Figure(go.Scatter(x=[1, 2, 3], y=[1, 2, 3], mode="markers"))
    render(page, add_text_repel(fig, [1, 2, 3], [1, 2, 3], list("abc")), tmp_path)
    assert budgets(page)[0] == 250
    seen = len(budgets(page))
    page.evaluate(f"() => Plotly.relayout({GD}, {{'xaxis.range': [0.8, 2.6]}})")
    page.wait_for_timeout(300)
    wait_settled(page)
    assert len(budgets(page)) > seen
    assert set(budgets(page)[seen:]) == {40}


def test_custom_budgets_are_used(page, tmp_path):
    page.add_init_script(RECORD_SOLVER_BUDGETS)
    fig = go.Figure(go.Scatter(x=[1, 2, 3], y=[1, 2, 3], mode="markers"))
    result = add_text_repel(
        fig,
        [1, 2, 3],
        [1, 2, 3],
        list("abc"),
        initial_max_time_ms=123,
        max_time_ms=17,
    )
    render(page, result, tmp_path)
    assert budgets(page)[0] == 123
    seen = len(budgets(page))
    page.evaluate(f"() => Plotly.relayout({GD}, {{'xaxis.range': [0.8, 2.6]}})")
    page.wait_for_timeout(300)
    wait_settled(page)
    assert set(budgets(page)[seen:]) == {17}


def test_animation_frames_keep_the_short_budget(page, tmp_path):
    page.add_init_script(RECORD_SOLVER_BUDGETS)
    frame = pd.DataFrame(
        {
            "x": [1, 2, 1, 2],
            "y": [1, 2, 2, 1],
            "t": ["one", "one", "two", "two"],
            "n": list("pqrs"),
        }
    )
    fig = px.scatter(frame, x="x", y="y", animation_frame="t", text="n")
    fig.update_traces(mode="markers")
    fig.update_xaxes(range=[0, 3])
    fig.update_yaxes(range=[0, 3])
    render(page, add_text_repel(fig), tmp_path, auto_play=False)
    seen = len(budgets(page))
    page.evaluate(
        f"() => Plotly.animate({GD}, ['two'], "
        "{mode: 'immediate', frame: {duration: 0}, transition: {duration: 0}})"
    )
    page.wait_for_function(f"() => {GD}.layout.annotations.some(a => a.text === 'r')")
    wait_settled(page)
    assert budgets(page)[seen:] and set(budgets(page)[seen:]) == {40}


def test_dense_chart_is_fully_separated_on_first_render(page, tmp_path):
    n = 100
    xs = [1 + 0.01 * (i % 10) for i in range(n)]
    ys = [1 + 0.01 * (i // 10) for i in range(n)]
    fig = go.Figure(go.Scatter(x=xs, y=ys, mode="markers"))
    fig.update_layout(width=1000, height=650)
    result = add_text_repel(
        fig, xs, ys, [f"item-{i}" for i in range(n)], max_overlaps=None
    )
    render(page, result, tmp_path)
    assert overlaps(page.evaluate(BOXES)) == []


def marker_carpet():
    positions = [i / 25 for i in range(26)]
    xs = [x for x in positions for _ in positions]
    ys = [y for _ in positions for y in positions]
    fig = go.Figure(go.Scatter(x=xs, y=ys, mode="markers", marker_size=26))
    fig.update_layout(width=420, height=320)
    return fig


def test_label_on_a_data_point_is_not_called_an_overlap(page, tmp_path):
    messages = collect_warnings(page)
    render(page, add_text_repel(marker_carpet(), [0.5], [0.5], ["label"]), tmp_path)
    assert [
        m
        for m in messages
        if "1 labels still cover a point, line or other element" in m
    ]
    assert not [m for m in messages if "still overlap" in m]


def test_bake_reports_labels_on_data_points(chrome_path):
    with pytest.warns(UserWarning, match="still cover a point, line"):
        bake(add_text_repel(marker_carpet(), [0.5], [0.5], ["label"]))


def test_iframe_explains_when_plotly_cannot_load(page, tmp_path):
    page.context.route("https://cdn.plot.ly/**", lambda route: route.abort())
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers"))
    labelled = add_text_repel(fig, [1], [1], ["a"])
    target = tmp_path / "host.html"
    target.write_text(
        f"<!doctype html><body>{iframe_html(labelled, SimpleNamespace(include_plotlyjs='cdn'))}</body>",
        encoding="utf-8",
    )
    page.goto(target.as_uri())
    message = page.frame_locator("iframe").locator("body")
    message.get_by_text("Plotly could not be loaded").wait_for(timeout=10000)
    assert "include_plotlyjs=True" in message.inner_text()


def test_iframe_shows_no_message_when_plotly_loads(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers"))
    labelled = add_text_repel(fig, [1], [1], ["a"])
    target = tmp_path / "host.html"
    target.write_text(
        f"<!doctype html><body>{iframe_html(labelled, SimpleNamespace(include_plotlyjs=True))}</body>",
        encoding="utf-8",
    )
    page.goto(target.as_uri())
    body = page.frame_locator("iframe").locator("body")
    body.locator(".annotation-text").first.wait_for(timeout=15000)
    assert "could not be loaded" not in body.inner_text()


def test_missing_global_plotly_warns_instead_of_failing(page, tmp_path):
    # A page that draws with a Plotly it never makes global, such as an app
    # bundling its own copy, gives repelly nothing to place labels with.
    messages = collect_warnings(page)
    fig = go.Figure(go.Scatter(x=[1, 2, 3], y=[1, 2, 3], mode="markers"))
    labelled = add_text_repel(fig, [1, 2, 3], [1, 2, 3], list("abc"))
    target = tmp_path / "hidden.html"
    target.write_text(
        "<!doctype html><body>"
        f"<script>{get_plotlyjs()}</script>"
        "<script>window.hiddenPlotly = window.Plotly; delete window.Plotly;</script>"
        f"<script>{runtime_js()}\nwindow.repelly.autoAttach();</script>"
        '<div id="g"></div>'
        f"<script>var fig = {labelled.to_json()};"
        "hiddenPlotly.newPlot('g', fig.data, fig.layout);</script></body>",
        encoding="utf-8",
    )
    page.goto(target.as_uri())
    page.wait_for_timeout(600)
    assert [m for m in messages if "does not expose Plotly" in m]
    assert page.evaluate(COUNT_OURS) == 0
    assert page.console_errors == []


def test_graph_keeps_its_plotly_after_the_global_goes(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2, 3], y=[1, 2, 3], mode="markers"))
    render(page, add_text_repel(fig, [1, 2, 3], [1, 2, 3], list("abc")), tmp_path)
    page.evaluate(f"""() => {{
      const plotly = window.Plotly;
      delete window.Plotly;
      return plotly.relayout({GD}, {{'xaxis.range': [0.8, 2.6]}});
    }}""")
    page.wait_for_timeout(200)
    wait_settled(page)
    # Point 3 left the view; its label goes, through the graph's own Plotly.
    assert page.evaluate(COUNT_OURS) == 2
    assert page.console_errors == []


SPY_LABEL_RELAYOUTS = """() => {
  window.__labelRelayouts = 0;
  const relayout = Plotly.relayout;
  Plotly.relayout = function (gd, update) {
    if (update && typeof update === 'object' && 'annotations' in update) window.__labelRelayouts++;
    return relayout.apply(this, arguments);
  };
}"""

DRAWN = """() => Array.from(document.querySelectorAll('.annotation')).map(node => {
  const group = node.querySelector('.annotation-text-g');
  const path = node.querySelector('.annotation-arrow-g path');
  const style = path && getComputedStyle(path);
  return {
    index: node.getAttribute('data-index'),
    text: group.firstElementChild.getAttribute('transform'),
    rotate: group.getAttribute('transform'),
    d: path ? path.getAttribute('d') : null,
    dash: path ? path.style.strokeDasharray : null,
    look: path ? [path.parentNode.style.opacity, style.stroke, style.strokeWidth,
                  path.parentNode.children.length].join('|') : null,
  };
})"""


def zoom(page, factor):
    page.evaluate(f"""() => {{
      const gd = {GD};
      const scaled = name => {{
        const [a, b] = gd._fullLayout[name].range;
        const mid = (a + b) / 2;
        return [mid + (a - mid) * {factor}, mid + (b - mid) * {factor}];
      }};
      return Plotly.relayout(gd, {{'xaxis.range': scaled('xaxis'), 'yaxis.range': scaled('yaxis')}});
    }}""")
    page.wait_for_timeout(150)
    wait_settled(page)


def numbers(text):
    return [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?(?:e-?\d+)?", text or "")]


def assert_drawn_like_plotly(page):
    """Labels moved in place must match Plotly redrawing them from the layout."""
    moved = page.evaluate(DRAWN)
    page.evaluate(f"""() => {{
      const gd = {GD};
      gd.__repelly.applying = true;
      return Plotly.redraw(gd).then(() => {{ gd.__repelly.applying = false; }});
    }}""")
    native = page.evaluate(DRAWN)
    assert [m["index"] for m in moved] == [n["index"] for n in native]
    for mine, theirs in zip(moved, native, strict=True):
        assert mine["look"] == theirs["look"]
        for key in ("text", "rotate", "d", "dash"):
            assert numbers(mine[key]) == pytest.approx(
                numbers(theirs[key]), abs=0.01
            ), key


def crowded_figure(kind):
    # Labels here must move on zoom, to exercise moving them in place. Placed
    # beside their points, they would keep the same offsets at every zoom.
    free = {"prefer_sides": False}
    xs = [1 + 0.03 * (i % 7) + 0.004 * (i % 3) for i in range(35)]
    ys = [1 + 0.02 * (i // 7) + 0.003 * (i % 4) for i in range(35)]
    names = [f"gene-{i}" for i in range(35)]
    if kind == "log":
        xs = [10**x for x in xs]
    fig = go.Figure(go.Scatter(x=xs, y=ys, mode="markers"))
    if kind == "log":
        fig.update_xaxes(type="log")
    if kind == "boxed":
        return add_label_repel(
            fig,
            xs,
            ys,
            names,
            label={"bgcolor": "lightyellow", "borderwidth": 2},
            **free,
        )
    if kind == "interactive":
        return add_label_repel(
            fig,
            xs,
            ys,
            names,
            name="genes",
            hovertext=[f"about {n}" for n in names],
            clickable=True,
            **free,
        )
    return add_text_repel(fig, xs, ys, names, **free)


@pytest.mark.parametrize("kind", ["text", "boxed", "log", "interactive"])
def test_zoom_moves_labels_in_place_as_plotly_would_draw_them(page, tmp_path, kind):
    render(page, crowded_figure(kind), tmp_path)
    page.evaluate(SPY_LABEL_RELAYOUTS)
    before = {a["name"]: (a["ax"], a["ay"]) for a in ours(page)}
    for factor in (0.97, 1.04, 0.96):
        zoom(page, factor)
        assert_drawn_like_plotly(page)
    after = {a["name"]: (a["ax"], a["ay"]) for a in ours(page)}
    assert after.keys() == before.keys()
    assert after != before
    assert page.evaluate("() => window.__labelRelayouts") == 0
    assert overlaps(page.evaluate(BOXES)) == []


def test_editable_plots_still_relayout_labels(page, tmp_path):
    render(page, crowded_figure("text"), tmp_path, config={"editable": True})
    page.evaluate(SPY_LABEL_RELAYOUTS)
    before = {a["name"]: (a["ax"], a["ay"]) for a in ours(page)}
    zoom(page, 0.97)
    after = {a["name"]: (a["ax"], a["ay"]) for a in ours(page)}
    assert after != before
    assert page.evaluate("() => window.__labelRelayouts") >= 1


def runtime_as(version):
    """The runtime script, posing as another release, attached to the plot."""
    source = runtime_js().replace(
        f"var VERSION = '{__version__}'", f"var VERSION = '{version}'"
    )
    return f"{source}\nwindow.repelly.autoAttach();"


def render_with_runtimes(page, fig, tmp_path, scripts):
    target = tmp_path / "plot.html"
    go.Figure(fig).write_html(target, include_plotlyjs=True, post_script=scripts)
    page.goto(target.as_uri())
    wait_settled(page)


def test_newer_runtime_takes_over_from_an_older_one(page, tmp_path):
    fig, xs, ys, names = dense_figure(6)
    keep_old = f"window.__oldState = {GD}.__repelly;"
    render_with_runtimes(
        page,
        add_text_repel(fig, xs, ys, names),
        tmp_path,
        [runtime_as("0.0.1"), keep_old, runtime_as(__version__)],
    )
    assert page.evaluate("() => window.repelly.version") == __version__
    assert page.evaluate(f"() => {GD}.__repelly.version") == __version__
    assert page.evaluate("() => window.__repellyObserver.repellyVersion") == __version__
    old = page.evaluate("() => [window.__oldState.retired, window.__oldState.applying]")
    assert old == [True, True]
    # The retired state stays retired even when code assigns to it.
    page.evaluate("() => { window.__oldState.applying = false; }")
    assert page.evaluate("() => window.__oldState.applying") is True

    page.evaluate(f"() => Plotly.relayout({GD}, {{'xaxis.range': [0.95, 1.2]}})")
    wait_settled(page)
    assert page.evaluate(COUNT_OURS) > 0
    assert page.console_errors == []


def test_older_runtime_does_not_replace_a_newer_one(page, tmp_path):
    fig, xs, ys, names = dense_figure(6)
    render_with_runtimes(
        page,
        add_text_repel(fig, xs, ys, names),
        tmp_path,
        [runtime_as(__version__), runtime_as("0.0.1")],
    )
    assert page.evaluate("() => window.repelly.version") == __version__
    assert page.evaluate(f"() => {GD}.__repelly.version") == __version__
    assert page.console_errors == []


def test_labels_are_solved_again_when_fonts_load(page, tmp_path):
    fig, xs, ys, names = dense_figure(6)
    render(page, add_text_repel(fig, xs, ys, names), tmp_path)
    page.evaluate(
        """() => {
          const solver = window.__repellySolver;
          const solve = solver.solve;
          window.__solves = 0;
          solver.solve = (input) => { window.__solves++; return solve(input); };
          document.fonts.dispatchEvent(new Event('loadingdone'));
        }"""
    )
    page.wait_for_function("() => window.__solves > 0", timeout=5000)
    wait_settled(page)
    assert page.console_errors == []


def label_centre(page, text):
    box = next(b for b in page.evaluate(BOXES) if b["text"] == text)
    return (box["left"] + box["right"]) / 2, (box["top"] + box["bottom"]) / 2


def interactive_figure():
    fig = go.Figure(go.Scatter(x=[1, 2, 3], y=[1, 2, 3], mode="markers"))
    return add_label_repel(
        fig,
        [1, 2, 3],
        [1, 2, 3],
        ["alpha", "beta", "gamma"],
        name="genes",
        hovertext=["first gene", "", "third gene"],
        hoverlabel={"bgcolor": "rgb(255, 250, 205)"},
        clickable=True,
    )


def hover_text(page):
    return page.evaluate(
        "() => Array.from(document.querySelectorAll('.hoverlayer .hovertext'))"
        ".map(node => node.textContent).join('|')"
    )


def test_labels_show_their_hover_text(page, tmp_path):
    render(page, interactive_figure(), tmp_path)
    assert [a["name"] for a in ours(page)] == [
        "repelly-genes-0",
        "repelly-genes-1",
        "repelly-genes-2",
    ]
    page.mouse.move(*label_centre(page, "alpha"))
    page.wait_for_function(
        "() => document.querySelector('.hoverlayer .hovertext') !== null"
    )
    assert hover_text(page) == "first gene"
    background = page.evaluate(
        "() => document.querySelector('.hoverlayer .hovertext path').style.fill"
    )
    assert background == "rgb(255, 250, 205)"

    # An empty entry shows no hover text.
    page.mouse.move(5, 5)
    page.wait_for_timeout(200)
    page.mouse.move(*label_centre(page, "beta"))
    page.wait_for_timeout(300)
    assert hover_text(page) == ""
    assert page.console_errors == []


def test_hover_text_follows_labels_moved_in_place(page, tmp_path):
    render(page, crowded_figure("interactive"), tmp_path)
    page.evaluate(SPY_LABEL_RELAYOUTS)
    zoom(page, 0.97)
    assert page.evaluate("() => window.__labelRelayouts") == 0
    page.mouse.move(*label_centre(page, "gene-17"))
    page.wait_for_function(
        "() => document.querySelector('.hoverlayer .hovertext') !== null"
    )
    assert hover_text(page) == "about gene-17"


def test_clicking_a_label_fires_plotly_clickannotation(page, tmp_path):
    render(page, interactive_figure(), tmp_path)
    page.evaluate(
        f"() => {{ window.__clicks = [];"
        f"{GD}.on('plotly_clickannotation', e => window.__clicks.push(e.annotation.name)); }}"
    )
    page.mouse.click(*label_centre(page, "gamma"))
    page.mouse.click(*label_centre(page, "beta"))
    assert page.evaluate("() => window.__clicks") == [
        "repelly-genes-2",
        "repelly-genes-1",
    ]


def test_labels_without_clickable_capture_no_clicks(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2], y=[1, 2], mode="markers"))
    render(page, add_text_repel(fig, [1, 2], [1, 2], ["alpha", "beta"]), tmp_path)
    assert all("captureevents" not in a for a in ours(page))
    assert all("hovertext" not in a for a in ours(page))


# Lines, shapes, annotations and legends as obstacles

# Label boxes in screen pixels, from the annotations repelly drew.
LABEL_BOXES = f"""() => {{
  const gd = {GD};
  return Array.from(gd.querySelectorAll('g.annotation')).filter(node => {{
    const options = gd._fullLayout.annotations[Number(node.getAttribute('data-index'))];
    return options && (options.name || '').startsWith('repelly-');
  }}).map(node => {{
    const r = node.querySelector('rect.bg').getBoundingClientRect();
    return [r.left, r.top, r.right, r.bottom];
  }});
}}"""

# Points every 2 px along the drawn paths that match a selector.
PATH_POINTS = """(selector) => {
  const points = [];
  document.querySelectorAll(selector).forEach(path => {
    const m = path.getScreenCTM();
    const length = path.getTotalLength();
    for (let s = 0; s <= length; s += 2) {
      const p = path.getPointAtLength(s);
      points.push([m.a * p.x + m.c * p.y + m.e, m.b * p.x + m.d * p.y + m.f]);
    }
  });
  return points;
}"""

BOX_OF = """(selector) => Array.from(document.querySelectorAll(selector)).map(el => {
  const r = el.getBoundingClientRect();
  return [r.left, r.top, r.right, r.bottom];
})"""


def labels_on_paths(page, selector):
    """How many labels cover a point of a drawn path, by more than a pixel."""
    points = page.evaluate(PATH_POINTS, selector)
    return sum(
        any(b[0] + 1 < x < b[2] - 1 and b[1] + 1 < y < b[3] - 1 for x, y in points)
        for b in page.evaluate(LABEL_BOXES)
    )


def labels_on_boxes(page, selector):
    """How many labels overlap an element matching a selector."""
    boxes = page.evaluate(BOX_OF, selector)
    return sum(
        any(
            a[0] < b[2] - 1 and b[0] < a[2] - 1 and a[1] < b[3] - 1 and b[1] < a[3] - 1
            for b in boxes
        )
        for a in page.evaluate(LABEL_BOXES)
    )


def wave_lines(shape="linear", offset=2.5, **options):
    """Four waves, labelled at points of the second; ``offset`` spaces them."""
    import math

    xs = [i / 20 for i in range(201)]
    fig = go.Figure()
    for k in range(4):
        ys = [math.sin(x * (1 + 0.3 * k) + k) + k * offset for x in xs]
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line_shape=shape))
    fig.update_layout(width=800, height=500, showlegend=False)
    picks = list(range(5, 200, 16))
    return add_text_repel(
        fig,
        [xs[i] for i in picks],
        [math.sin(xs[i] * 1.3 + 1) + offset for i in picks],
        [f"peak {i}" for i in picks],
        max_overlaps=None,
        **options,
    )


def label_pairs_overlapping(page):
    return len(overlaps(page.evaluate(BOXES)))


@pytest.mark.parametrize("shape", ["linear", "hv", "spline"])
def test_labels_keep_off_lines(page, tmp_path, shape):
    render(page, wave_lines(shape), tmp_path)
    assert page.evaluate(COUNT_OURS) == 13
    assert labels_on_paths(page, ".scatterlayer .js-line") == 0
    assert label_pairs_overlapping(page) == 0
    assert page.console_errors == []


def test_avoid_lines_false_lets_labels_cover_lines(page, tmp_path):
    render(page, wave_lines(avoid_lines=False), tmp_path)
    assert labels_on_paths(page, ".scatterlayer .js-line") > 0


def test_crowded_lines_never_cost_label_overlaps(page, tmp_path):
    # Crossing waves leave gaps barely taller than a label. Labels that find no
    # gap cover a line rather than each other, without a warning.
    messages = collect_warnings(page)
    render(page, wave_lines(offset=0, avoid_lines=False), tmp_path)
    ignoring = labels_on_paths(page, ".scatterlayer .js-line")
    render(page, wave_lines(offset=0), tmp_path)
    avoiding = labels_on_paths(page, ".scatterlayer .js-line")
    assert label_pairs_overlapping(page) == 0
    assert avoiding <= ignoring // 2
    assert not [m for m in messages if "cover a point" in m]


def test_lines_with_gaps_and_scattergl(page, tmp_path):
    xs = list(range(40))
    ys = [None if i % 10 == 5 else (i % 7) for i in xs]
    fig = go.Figure(go.Scattergl(x=xs, y=ys, mode="lines+markers"))
    picks = [i for i in xs if ys[i] is not None][::4]
    render(
        page,
        add_text_repel(fig, picks, [ys[i] for i in picks], [f"p{i}" for i in picks]),
        tmp_path,
    )
    assert page.evaluate(COUNT_OURS) == len(picks)
    assert page.console_errors == []


def crowd_near(y_line):
    xs = [1 + 0.05 * i for i in range(20)]
    ys = [y_line + (0.02 if i % 2 else -0.02) for i in range(20)]
    fig = go.Figure(go.Scatter(x=xs, y=ys, mode="markers"))
    fig.update_layout(width=800, height=500, yaxis_range=[0, 2])
    return fig, xs, ys


def test_labels_keep_off_threshold_lines(page, tmp_path):
    fig, xs, ys = crowd_near(1)
    fig.add_hline(y=1, line_width=2, line_dash="dash")
    fig.add_vline(x=1.5, line_width=2)
    names = [f"g{i}" for i in range(20)]
    render(page, add_text_repel(fig, xs, ys, names, max_overlaps=None), tmp_path)
    assert labels_on_paths(page, ".shapelayer path") == 0


def test_filled_bands_do_not_move_labels(page, tmp_path):
    fig, xs, ys = crowd_near(1)
    names = [f"g{i}" for i in range(20)]
    render(page, add_text_repel(fig, xs, ys, names), tmp_path)
    plain = {a["name"]: (a["ax"], a["ay"]) for a in ours(page)}
    fig.add_vrect(x0=1.2, x1=1.6, fillcolor="orange", opacity=0.3, line_width=0)
    render(page, add_text_repel(fig, xs, ys, names), tmp_path)
    assert {a["name"]: (a["ax"], a["ay"]) for a in ours(page)} == plain


def annotated_crowd(**options):
    fig, xs, ys = crowd_near(1)
    fig.add_annotation(
        x=1.45,
        y=1.08,
        text="An important<br>region of interest",
        showarrow=True,
        ax=0,
        ay=-30,
        bgcolor="white",
        bordercolor="black",
        borderwidth=1,
    )
    names = [f"g{i}" for i in range(20)]
    return add_text_repel(fig, xs, ys, names, max_overlaps=None, **options)


USER_ANNOTATION_BG = "g.annotation[data-index='0'] rect.bg"


def test_labels_keep_off_the_users_annotations(page, tmp_path):
    render(page, annotated_crowd(), tmp_path)
    assert labels_on_boxes(page, USER_ANNOTATION_BG) == 0
    assert (
        labels_on_paths(page, "g.annotation[data-index='0'] .annotation-arrow-g path")
        == 0
    )


def test_avoid_layout_false_lets_labels_cover_annotations(page, tmp_path):
    render(page, annotated_crowd(avoid_layout=False), tmp_path)
    assert labels_on_boxes(page, USER_ANNOTATION_BG) > 0


def test_moving_an_annotation_solves_again(page, tmp_path):
    render(page, annotated_crowd(), tmp_path)
    page.evaluate(
        f"() => Plotly.relayout({GD}, {{'annotations[0].y': 0.9, 'annotations[0].ay': 40}})"
    )
    page.wait_for_timeout(200)
    wait_settled(page)
    assert labels_on_boxes(page, USER_ANNOTATION_BG) == 0


def test_labels_keep_off_a_legend_inside_the_plot(page, tmp_path):
    xs = [0.05 * i for i in range(20)]
    fig = go.Figure(
        [
            go.Scatter(
                x=xs,
                y=[1.9 - 0.01 * i for i in range(20)],
                mode="markers",
                name="upper series",
            ),
            go.Scatter(x=xs, y=[0.2] * 20, mode="markers", name="lower series"),
        ]
    )
    fig.update_layout(
        width=800,
        height=500,
        yaxis_range=[0, 2],
        showlegend=True,
        legend={
            "x": 0.01,
            "y": 0.99,
            "bgcolor": "white",
            "bordercolor": "black",
            "borderwidth": 1,
        },
    )
    names = [f"upper {i}" for i in range(20)]
    render(
        page,
        add_text_repel(
            fig, xs, [1.9 - 0.01 * i for i in range(20)], names, max_overlaps=None
        ),
        tmp_path,
    )
    assert labels_on_boxes(page, ".legend > rect.bg") == 0


def test_isolated_labels_sit_east_of_their_points(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2, 3], y=[1, 3, 2], mode="markers"))
    render(
        page, add_text_repel(fig, [1, 2, 3], [1, 3, 2], ["a", "bb", "ccc"]), tmp_path
    )
    for annotation in ours(page):
        assert annotation["ax"] > 0, annotation["text"]
        assert annotation["ay"] == 0, annotation["text"]


def test_prefer_sides_false_repels_freely(page, tmp_path):
    fig = go.Figure(go.Scatter(x=[1, 2, 3], y=[1, 3, 2], mode="markers"))
    labelled = add_text_repel(
        fig, [1, 2, 3], [1, 3, 2], ["a", "bb", "ccc"], prefer_sides=False
    )
    render(page, labelled, tmp_path)
    assert any(a["ay"] != 0 for a in ours(page))
