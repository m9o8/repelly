# repelly - https://github.com/m9o8/repelly
# Copyright (C) 2026 Moritz Peist
# SPDX-License-Identifier: GPL-3.0-or-later
# This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
# redistribute it and/or modify it under the terms of the GNU General Public
# License, version 3 or later. See <https://www.gnu.org/licenses/>.

"""Teach Plotly's renderers to include repelly labels, for any figure.

Every display path of a Plotly figure, from ``plotly.io.show`` and
``Figure.show`` to automatic notebook display, ends in a renderer object
registered in ``plotly.io.renderers``. ``install`` gives each of those objects a
subclass of its own class that adds the labels when a figure has them, and hands
every other figure to Plotly unchanged.

The class is swapped in place rather than the object replaced, because Plotly
keeps references to the default renderers, and because a renderer can be
registered under several names. Only the public ``plotly.io.base_renderers``
classes are relied on.
"""

from __future__ import annotations

import html
import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import plotly.io as pio
from plotly.io import base_renderers as br

from repelly._output import PLOTLY_IO, figure_from, has_labels
from repelly._runtime import merge_post_script, runtime_js

_DEFAULT_IFRAME_HEIGHT = 500
_IFRAME_MARGIN = 20
_PLOTLY_MISSING_SCRIPT = """<script>
if (!window.Plotly) {
  document.body.style.cssText =
    "margin:0;padding:16px;font:14px/1.5 sans-serif;color:#52514e;background:#fcfcfb";
  document.body.textContent =
    "Plotly could not be loaded, so this chart cannot be shown. VS Code notebooks " +
    "load Plotly from the internet. Reconnect and rerun the cell, or use " +
    "fig.show(include_plotlyjs=True) to embed Plotly in this output (about 5 MB).";
}
</script>"""

# The figure dict most recently drawn as an iframe by the Plotly mimetype
# renderer. In a combination such as "vscode+notebook" the HTML renderers offer
# a second drawing of the same output; Plotly passes every renderer the same
# dict, so they can recognise it and step aside.
_iframe_figure: dict[str, Any] | None = None


class _RepelRenderer:
    """Marker base of the classes ``install`` creates."""


class _RepelMimetype(_RepelRenderer):
    def to_mimebundle(self, fig_dict: dict[str, Any]) -> dict[str, Any]:
        global _iframe_figure
        if _iframe_figure is not fig_dict:
            _iframe_figure = None
        if not has_labels(fig_dict):
            return super().to_mimebundle(fig_dict)
        if isinstance(self, br.ImageRenderer):
            return super().to_mimebundle(_baked(fig_dict, self.width, self.height))
        if hasattr(self, "post_script"):
            if _iframe_figure is fig_dict:
                return {}
            with _runtime_added(self):
                return super().to_mimebundle(fig_dict)
        # Unknown renderers, and the JSON renderer, which passes the label
        # configuration on in layout.meta.
        return super().to_mimebundle(fig_dict)


class _RepelPlotly(_RepelRenderer):
    """The Plotly mimetype renderer: JupyterLab, VS Code, nteract.

    Plotly passes keyword arguments of ``show`` only to renderers that have a
    matching attribute, so these defaults make the iframe options reachable.
    """

    include_plotlyjs: Any = "cdn"
    post_script: Any = None
    default_width: Any = "100%"
    default_height: Any = "100%"

    def to_mimebundle(self, fig_dict: dict[str, Any]) -> dict[str, Any]:
        global _iframe_figure
        if not has_labels(fig_dict):
            return super().to_mimebundle(fig_dict)
        if _frontend_exposes_plotly():
            _display_runtime()
            return super().to_mimebundle(fig_dict)
        _iframe_figure = fig_dict
        return {"text/html": iframe_html(fig_dict, self)}


class _RepelExternal(_RepelRenderer):
    def render(self, fig_dict: dict[str, Any]) -> Any:
        if has_labels(fig_dict) and hasattr(self, "post_script"):
            with _runtime_added(self):
                return super().render(fig_dict)
        return super().render(fig_dict)


_SUBCLASSES: dict[type, type] = {}


def install() -> None:
    """Make every registered Plotly renderer include repelly labels.

    Safe to call repeatedly; it only changes renderers it has not seen yet, such
    as ones registered after repelly was imported.
    """
    seen: set[int] = set()
    for name in list(pio.renderers):
        renderer = pio.renderers[name]
        if id(renderer) in seen:
            continue
        seen.add(id(renderer))
        subclass = _subclass_for(type(renderer))
        if subclass is not None:
            renderer.__class__ = subclass


def _subclass_for(cls: type) -> type | None:
    if issubclass(cls, _RepelRenderer):
        return None
    if cls not in _SUBCLASSES:
        if issubclass(cls, br.PlotlyRenderer):
            mixin: type = _RepelPlotly
        elif issubclass(cls, br.MimetypeRenderer):
            mixin = _RepelMimetype
        elif issubclass(cls, br.ExternalRenderer):
            mixin = _RepelExternal
        else:
            return None
        # The original name keeps the renderer's repr as Plotly prints it.
        _SUBCLASSES[cls] = type(cls.__name__, (mixin, cls), {"__module__": __name__})
    return _SUBCLASSES[cls]


def without_html_alternatives(renderer: str | None) -> str | None:
    """Drop HTML renderers that sit beside the Plotly mimetype renderer.

    In a combination such as "plotly_mimetype+notebook", the HTML renderer only
    offers a second drawing of the same output, which notebook frontends do not
    show. Plotly still activates it, and in JupyterLab that loads a second
    plotly.js that replaces the global one. Returns the renderer string to use,
    which is ``renderer`` itself when nothing is dropped.
    """
    names = [
        name for name in (renderer or pio.renderers.default or "").split("+") if name
    ]
    known = {name: pio.renderers[name] for name in names if name in pio.renderers}
    if not any(isinstance(r, br.PlotlyRenderer) for r in known.values()):
        return renderer
    # Unknown names stay, so that Plotly reports them as it normally would.
    kept = [
        name
        for name in names
        if name not in known or not _is_html_alternative(known[name])
    ]
    return renderer if kept == names else "+".join(kept)


def _is_html_alternative(renderer: Any) -> bool:
    return (
        isinstance(renderer, br.MimetypeRenderer)
        and not isinstance(renderer, br.PlotlyRenderer)
        and hasattr(renderer, "post_script")
    )


@contextmanager
def _runtime_added(renderer: Any) -> Iterator[None]:
    """Prepend the runtime to the renderer's ``post_script`` for one call.

    Plotly hands each call a copy of the renderer, but restoring it keeps the
    registered renderer clean for anyone who calls it directly.
    """
    original = renderer.post_script
    renderer.post_script = merge_post_script(original)
    try:
        yield
    finally:
        renderer.post_script = original


def _baked(fig_dict: dict[str, Any], width: Any, height: Any) -> dict[str, Any]:
    from repelly._static import bake

    return bake(figure_from(fig_dict), width=width, height=height).to_dict()


def _frontend_exposes_plotly() -> bool:
    """Return whether the notebook frontend lets scripts reach its Plotly.

    JupyterLab draws the Plotly mimetype in the main page and exposes a global
    Plotly, so a script displayed beside the chart can place the labels. VS Code
    and nteract draw it out of reach of other outputs' scripts.
    """
    return not any(
        name.startswith("VSCODE_") or name == "NTERACT_EXE" for name in os.environ
    )


def _display_runtime() -> None:
    """Display the runtime as its own output, which then finds the chart.

    The chart's own output can only hold one mimetype that the frontend shows,
    and that is Plotly's, so the script needs an output of its own. Its
    observer attaches to the chart when it appears.
    """
    try:
        from IPython.display import display
    except ImportError:
        return
    script = f"<script>{runtime_js()}\nwindow.repelly.autoAttach();</script>"
    display({"text/html": script}, raw=True)


def iframe_html(fig: Any, options: Any = None) -> str:
    """Return a self-contained iframe, for frontends that hide Plotly from scripts.

    VS Code draws Plotly's mimetype without exposing Plotly, and may run inline
    scripts before a CDN script has loaded. An iframe document has its own,
    ordinary script loading. ``options`` supplies ``include_plotlyjs``,
    ``config``, ``post_script``, ``default_width`` and ``default_height``.
    """

    def option(name: str, default: Any) -> Any:
        value = getattr(options, name, None)
        return default if value is None else value

    page = PLOTLY_IO["to_html"](
        fig,
        full_html=True,
        include_plotlyjs=option("include_plotlyjs", "cdn"),
        config=option("config", None) or None,
        post_script=merge_post_script(option("post_script", None)),
        default_width=option("default_width", "100%"),
        default_height=option("default_height", "100%"),
        validate=False,
    )
    before, closing, after = page.rpartition("</body>")
    page = f"{before}{_PLOTLY_MISSING_SCRIPT}{closing}{after}"
    height = (_layout(fig).get("height") or _DEFAULT_IFRAME_HEIGHT) + _IFRAME_MARGIN
    return (
        f'<iframe srcdoc="{html.escape(page, quote=True)}" width="100%" '
        f'height="{height}" style="border:none" scrolling="no"></iframe>'
    )


def _layout(fig: Any) -> dict[str, Any]:
    if isinstance(fig, dict):
        return fig.get("layout") or {}
    return fig.layout.to_plotly_json()
