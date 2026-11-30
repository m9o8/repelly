# repelly - https://github.com/m9o8/repelly
# Copyright (C) 2026 Moritz Peist
# SPDX-License-Identifier: GPL-3.0-or-later
# This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License, version 3 or later. See <https://www.gnu.org/licenses/>.

"""Output of labelled figures: display, HTML and image export, for any figure.

Display tests go through the real ``plotly.io.show`` and only capture what
IPython would display, so they exercise Plotly's renderer dispatch as well.
"""

from __future__ import annotations

import functools
import os

import plotly.graph_objects as go
import plotly.io as pio
import pytest
from plotly.io import base_renderers as br

import repelly
from repelly import RepelFigure, add_text_repel
from repelly._output import PLOTLY_IO
from repelly._renderers import _RepelRenderer, install

ATTACH = "window.repelly.attach"
AUTO = "window.repelly.autoAttach"
PLOTLY_JSON = "application/vnd.plotly.v1+json"


@pytest.fixture
def base():
    return go.Figure(go.Scatter(x=[1, 2, 3], y=[4, 5, 6], mode="markers"))


@pytest.fixture
def labelled(base):
    return add_text_repel(base, [1], [4], ["a"])


@pytest.fixture(params=["repel", "plain"])
def fig(request, labelled):
    """A labelled figure, as a RepelFigure and as a plain go.Figure."""
    return labelled if request.param == "repel" else go.Figure(labelled)


@pytest.fixture
def outside_vscode(monkeypatch):
    for name in list(os.environ):
        if name.startswith("VSCODE_") or name == "NTERACT_EXE":
            monkeypatch.delenv(name)


@pytest.fixture
def in_vscode(monkeypatch, outside_vscode):
    monkeypatch.setenv("VSCODE_PID", "1")


@pytest.fixture
def shown(monkeypatch):
    """Capture what IPython would display, from repelly and from Plotly."""
    outputs = []
    monkeypatch.setattr(
        "IPython.display.display", lambda data, **kwargs: outputs.append(data)
    )
    return outputs


def ours(outputs):
    """Drop the plotly.js loader that HTML renderers display when activated."""
    return [
        output
        for output in outputs
        if PLOTLY_JSON in output or "repelly" in output.get("text/html", "")
    ]


def show_styles():
    return {
        "pio.show": lambda fig, **kwargs: pio.show(fig, **kwargs),
        "fig.show": lambda fig, **kwargs: fig.show(**kwargs),
        "repelly.show": lambda fig, **kwargs: repelly.show(fig, **kwargs),
    }


@pytest.fixture(params=list(show_styles()))
def show(request):
    return show_styles()[request.param]


# Display through Plotly's renderers


def test_html_renderers_receive_the_runtime(fig, show, shown):
    show(fig, renderer="notebook_connected")
    (bundle,) = ours(shown)
    assert ATTACH in bundle["text/html"]


def test_html_renderers_keep_the_users_post_script(fig, shown):
    pio.show(fig, renderer="notebook_connected", post_script="console.log('mine')")
    html = ours(shown)[0]["text/html"]
    assert html.index(ATTACH) < html.index("console.log('mine')")


def test_browser_renderer_receives_the_runtime(fig, show, monkeypatch):
    opened = []
    monkeypatch.setattr(
        br.BrowserRenderer,
        "render",
        lambda self, fig_dict: opened.append(self.post_script),
    )
    show(fig, renderer="browser")
    assert any(ATTACH in script for script in opened[0])


def test_jupyterlab_draws_natively_beside_a_runtime_script(
    fig, show, shown, outside_vscode
):
    show(fig, renderer="plotly_mimetype")
    script, chart = ours(shown)
    assert script["text/html"].startswith("<script>")
    assert AUTO in script["text/html"]
    assert PLOTLY_JSON in chart


def test_native_script_is_small_offline_and_licensed(labelled, shown, outside_vscode):
    pio.show(go.Figure(labelled), renderer="jupyterlab")
    script = ours(shown)[0]["text/html"]
    assert len(script) < 100_000
    assert "cdn.plot.ly" not in script
    assert "GPL-3.0-or-later" in script


def test_native_combination_keeps_an_html_fallback(labelled, shown, outside_vscode):
    # nbconvert's HTML export uses the text/html alternative.
    pio.show(go.Figure(labelled), renderer="plotly_mimetype+notebook")
    script, chart = ours(shown)
    assert AUTO in script["text/html"]
    assert PLOTLY_JSON in chart
    assert ATTACH in chart["text/html"]


@pytest.mark.parametrize(
    "show_with",
    [lambda fig, r: fig.show(renderer=r), lambda fig, r: repelly.show(fig, r)],
    ids=["RepelFigure.show", "repelly.show"],
)
def test_repelly_show_skips_html_alternatives(
    labelled, shown, outside_vscode, show_with
):
    # Activating the notebook renderer would load a second plotly.js into
    # JupyterLab, replacing the one that draws the chart.
    show_with(labelled, "plotly_mimetype+notebook")
    assert len(shown) == 2
    script, chart = shown
    assert AUTO in script["text/html"]
    assert set(chart) == {PLOTLY_JSON}


@pytest.mark.parametrize(
    ("renderer", "expected"),
    [
        ("plotly_mimetype+notebook", "plotly_mimetype"),
        ("notebook+jupyterlab+png", "jupyterlab+png"),
        ("vscode+iframe_connected", "vscode"),
        ("notebook", "notebook"),
        ("plotly_mimetype+browser", "plotly_mimetype+browser"),
        ("plotly_mimetype+not_a_renderer", "plotly_mimetype+not_a_renderer"),
    ],
)
def test_html_alternatives_are_dropped_only_beside_plotly(renderer, expected):
    from repelly._renderers import without_html_alternatives

    assert without_html_alternatives(renderer) == expected


def test_html_alternatives_are_dropped_from_the_default(monkeypatch):
    from repelly._renderers import without_html_alternatives

    monkeypatch.setattr(pio.renderers, "default", "plotly_mimetype+notebook")
    assert without_html_alternatives(None) == "plotly_mimetype"
    monkeypatch.setattr(pio.renderers, "default", "notebook")
    assert without_html_alternatives(None) is None


@pytest.mark.parametrize("renderer", ["vscode", "plotly_mimetype", "nteract"])
def test_vscode_draws_an_iframe(fig, show, shown, in_vscode, renderer):
    show(fig, renderer=renderer)
    (bundle,) = ours(shown)
    assert PLOTLY_JSON not in bundle
    assert bundle["text/html"].startswith("<iframe srcdoc=")
    assert "window.repelly.attach" in bundle["text/html"]
    assert "cdn.plot.ly" in bundle["text/html"]


def test_nteract_draws_an_iframe(labelled, shown, outside_vscode, monkeypatch):
    monkeypatch.setenv("NTERACT_EXE", "nteract")
    pio.show(go.Figure(labelled), renderer="nteract")
    assert ours(shown)[0]["text/html"].startswith("<iframe srcdoc=")


@pytest.mark.parametrize("renderer", ["vscode+notebook", "notebook+vscode"])
def test_vscode_combination_draws_only_the_iframe(labelled, shown, in_vscode, renderer):
    pio.show(go.Figure(labelled), renderer=renderer)
    (bundle,) = ours(shown)
    assert bundle["text/html"].startswith("<iframe srcdoc=")


def test_vscode_iframe_honours_include_plotlyjs(labelled, shown, in_vscode):
    pio.show(go.Figure(labelled), renderer="vscode", include_plotlyjs=False)
    assert "cdn.plot.ly" not in ours(shown)[0]["text/html"]


def test_iframe_height_follows_the_figure(labelled, shown, in_vscode):
    tall = go.Figure(labelled).update_layout(height=730)
    pio.show(tall, renderer="vscode")
    assert 'height="750"' in ours(shown)[0]["text/html"]


def test_repr_mimebundle_of_a_plain_figure(labelled, monkeypatch, in_vscode):
    monkeypatch.setattr(pio.renderers, "default", "vscode")
    bundle = go.Figure(labelled)._repr_mimebundle_()
    assert bundle["text/html"].startswith("<iframe srcdoc=")


def test_auto_display_of_a_plain_figure(labelled, monkeypatch, shown, outside_vscode):
    monkeypatch.setattr(pio.renderers, "default", "plotly_mimetype")
    go.Figure(labelled)._ipython_display_()
    script, chart = ours(shown)
    assert AUTO in script["text/html"] and PLOTLY_JSON in chart


# Static images


@pytest.fixture
def capture_bake(monkeypatch):
    calls = []

    def fake_bake(fig, *, width=None, height=None):
        calls.append((type(fig), width, height))
        baked = go.Figure(fig)
        baked.layout.meta = None
        return baked

    monkeypatch.setattr("repelly._static.bake", fake_bake)
    return calls


@pytest.fixture
def drawn(monkeypatch):
    """Capture the figures Plotly's image export receives."""
    figures = []

    def faking(original):
        # Keeps the signature, which repelly binds arguments against.
        @functools.wraps(original)
        def fake_export(fig, *args, **kwargs):
            figures.append(fig)
            return b""

        return fake_export

    for name in ("to_image", "write_image"):
        monkeypatch.setitem(PLOTLY_IO, name, faking(PLOTLY_IO[name]))
    monkeypatch.setattr(
        "plotly.io._base_renderers.to_image", faking(PLOTLY_IO["to_image"])
    )
    return figures


def test_image_renderers_bake_at_their_size(fig, capture_bake, drawn, monkeypatch):
    monkeypatch.setattr(pio.renderers["png"], "width", 640)
    monkeypatch.setattr("IPython.display.display", lambda *a, **k: None)
    pio.show(fig, renderer="png", height=320)
    assert capture_bake == [(go.Figure, 640, 320)]
    assert not repelly._output.has_labels(drawn[0])


def test_export_size_given_by_position_reaches_bake(fig, capture_bake, drawn, tmp_path):
    repelly.to_image(fig, "png", 800, 600)
    repelly.write_image(fig, tmp_path / "plot.png", "png", 2, 900, 300)
    repelly.to_image(fig, format="png", height=400)
    assert [call[1:] for call in capture_bake] == [(800, 600), (900, 300), (None, 400)]
    assert all(not repelly._output.has_labels(figure) for figure in drawn)


def test_figure_methods_export_through_repelly(labelled, capture_bake, drawn, tmp_path):
    labelled.to_image("png", 800, 600)
    labelled.write_image(tmp_path / "plot.png", width=500, height=200)
    assert [call[1:] for call in capture_bake] == [(800, 600), (500, 200)]


def test_images_of_unlabelled_figures_skip_bake(base, capture_bake, drawn):
    repelly.to_image(base, "png")
    assert capture_bake == []
    assert drawn == [base]


# HTML export


def test_to_html_accepts_any_figure(fig):
    assert ATTACH in repelly.to_html(fig, include_plotlyjs=False)
    assert ATTACH in repelly.to_html(fig.to_dict(), include_plotlyjs=False)


def test_to_html_takes_post_script_by_position(labelled):
    html = repelly.to_html(labelled, None, True, False, False, "console.log('mine')")
    assert html.index(ATTACH) < html.index("console.log('mine')")


def test_write_html_accepts_any_figure(fig, tmp_path):
    target = tmp_path / "plot.html"
    repelly.write_html(fig, target, include_plotlyjs=False)
    assert ATTACH in target.read_text(encoding="utf-8")


def test_unlabelled_html_is_plotlys_own(base):
    options = {"include_plotlyjs": False, "div_id": "plot"}
    assert repelly.to_html(base, **options) == pio.to_html(base, **options)


# patch_plotly


@pytest.fixture
def patched():
    repelly.patch_plotly()
    yield
    repelly.patch_plotly(False)


def test_patch_makes_plotly_html_export_include_labels(labelled, patched, tmp_path):
    plain = go.Figure(labelled)
    assert pio.to_html(plain, include_plotlyjs=False).count(ATTACH) == 1
    assert plain.to_html(include_plotlyjs=False).count(ATTACH) == 1
    plain.write_html(tmp_path / "plot.html", include_plotlyjs=False)
    assert ATTACH in (tmp_path / "plot.html").read_text(encoding="utf-8")


def test_patch_keeps_repel_figure_output_single(labelled, patched):
    assert labelled.to_html(include_plotlyjs=False).count(ATTACH) == 1


def test_patch_makes_plotly_image_export_bake(
    labelled, patched, capture_bake, drawn, tmp_path
):
    plain = go.Figure(labelled)
    pio.to_image(plain, "png", 300, 200)
    plain.write_image(tmp_path / "plot.png", width=400, height=100)
    assert [call[1:] for call in capture_bake] == [(300, 200), (400, 100)]


def test_patch_leaves_unlabelled_figures_alone(base, patched):
    options = {"include_plotlyjs": False, "div_id": "plot"}
    assert pio.to_html(base, **options) == PLOTLY_IO["to_html"](base, **options)


def test_unpatch_restores_plotly(patched):
    repelly.patch_plotly(False)
    for name, original in PLOTLY_IO.items():
        assert getattr(pio, name) is original


def test_bake_adds_the_runtime_once_when_patched(labelled, patched, monkeypatch):
    pages = []

    def fake_headless(page, browser_path):
        pages.append(page)
        return {"annotations": [], "ranges": {}}

    monkeypatch.setattr("repelly._static._run_headless", fake_headless)
    repelly.bake(go.Figure(labelled), width=400, height=300)
    assert pages[0].count(ATTACH) == 1


# The renderer wrappers themselves


def plotly_class(renderer):
    """Return the Plotly class that repelly's subclass of it extends."""
    return next(
        cls for cls in type(renderer).__mro__ if not issubclass(cls, _RepelRenderer)
    )


def test_every_built_in_renderer_is_wrapped():
    for name in pio.renderers:
        assert isinstance(pio.renderers[name], _RepelRenderer), name


def test_wrapping_keeps_renderer_identity_and_type():
    assert pio.renderers["plotly_mimetype"] is pio.renderers["vscode"]
    assert isinstance(pio.renderers["notebook"], br.NotebookRenderer)
    assert isinstance(pio.renderers["png"], br.ImageRenderer)
    assert repr(pio.renderers["notebook"]).startswith("NotebookRenderer(")


@pytest.mark.parametrize("name", sorted(pio.renderers))
def test_unlabelled_figures_reach_plotly_unchanged(base, monkeypatch, name):
    renderer = pio.renderers[name]
    method = "render" if isinstance(renderer, br.ExternalRenderer) else "to_mimebundle"
    calls = []

    def spy(self, fig_dict):
        calls.append((fig_dict, getattr(self, "post_script", None)))
        return {}

    monkeypatch.setattr(plotly_class(renderer), method, spy)
    fig_dict = base.to_dict()
    before = getattr(renderer, "post_script", None)
    getattr(renderer, method)(fig_dict)
    assert calls == [(fig_dict, before)]


def test_labelled_call_leaves_the_registered_renderer_clean(labelled, monkeypatch):
    renderer = pio.renderers["notebook_connected"]
    monkeypatch.setattr(br.NotebookRenderer, "to_mimebundle", lambda self, d: {})
    renderer.to_mimebundle(labelled.to_dict())
    assert renderer.post_script is None


def test_renderers_registered_later_are_wrapped(base, monkeypatch):
    late = br.NotebookRenderer(connected=True)
    monkeypatch.setitem(pio.renderers._renderers, "late_test", late)
    assert not isinstance(late, _RepelRenderer)
    add_text_repel(base, [1], [4], ["a"])
    assert isinstance(late, _RepelRenderer)
    assert pio.renderers["late_test"] is late


def test_install_is_idempotent():
    classes = {name: type(pio.renderers[name]) for name in pio.renderers}
    install()
    install()
    assert classes == {name: type(pio.renderers[name]) for name in pio.renderers}


def test_repel_figure_is_still_returned(labelled):
    assert isinstance(labelled, RepelFigure)
