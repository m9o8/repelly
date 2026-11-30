// repelly - https://github.com/m9o8/repelly
// Copyright (C) 2026 Moritz Peist
// SPDX-License-Identifier: GPL-3.0-or-later
// This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
// redistribute it and/or modify it under the terms of the GNU General Public
// License, version 3 or later. See <https://www.gnu.org/licenses/>.

// repelly browser runtime.
//
// Reads the label configuration stored in layout.meta.repelly, measures labels,
// runs the solver for each subplot panel, and writes the result back as native
// Plotly annotations. Labels therefore appear in the modebar's PNG download and
// keep following their points during a drag, before the next solve.
(function (root) {
  'use strict';

  var VERSION = '0.4.0';

  // Compares dotted release numbers; anything after them is ignored.
  function compareVersions(a, b) {
    var pa = String(a).split('.'), pb = String(b).split('.');
    for (var i = 0; i < 3; i++) {
      var diff = (parseInt(pa[i], 10) || 0) - (parseInt(pb[i], 10) || 0);
      if (diff) return diff;
    }
    return 0;
  }

  // A page can load the runtime more than once, for example from several
  // notebook outputs. Never replace the same or a newer version.
  if (root.repelly && compareVersions(root.repelly.version, VERSION) >= 0) return;

  var Solver = root.__repellySolver;
  var NAME_PREFIX = 'repelly-';
  var OWNER = '__repellyPlotly';
  var CLAIMED = '__repellyClaimed';
  var TRACE_COLOR = 'trace';
  var DEBOUNCE = { render: 0, frame: 0, zoom: 60, resize: 120 };
  var MAX_CHAINED_RUNS = 3;
  var LINE_HEIGHT = 1.3;
  var SCRIPT_SCALE = 0.7;
  var DEFAULT_RADIUS = 3;
  var DEDUPE_CELL = 3;
  // Line obstacles: spacing between samples, and padding beyond half the width.
  var LINE_SPACING = 6;
  var LINE_PAD = 0.5;
  // Obstacle kinds, as bits; the solver reads the same values.
  var KIND_POINT = 1;
  var KIND_LINE = 2;
  var KIND_LAYOUT = 4;
  var SVG_NS = 'http://www.w3.org/2000/svg';
  var ENTITIES = { '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#39;': "'" };

  function at(column, i) {
    return Array.isArray(column) ? column[i] : column;
  }

  function getConfig(gd) {
    var meta = gd.layout && gd.layout.meta;
    return meta && typeof meta === 'object' && meta.repelly ? meta.repelly : null;
  }

  function axisName(ref) {
    return ref.charAt(0) + 'axis' + ref.slice(1);
  }

  function isOurs(annotation) {
    return !!annotation && typeof annotation.name === 'string' &&
      annotation.name.indexOf(NAME_PREFIX) === 0;
  }

  function countOurs(gd) {
    return ((gd.layout && gd.layout.annotations) || []).filter(isOurs).length;
  }

  function traceHidden(gd, index) {
    var trace = gd.data && gd.data[index];
    return !!trace && trace.visible !== undefined && trace.visible !== true;
  }

  function activeFrame(gd, state, cfg) {
    if (state.frame != null) return state.frame;
    var current = gd._fullLayout && gd._fullLayout._currentFrame;
    if (current != null) return String(current);
    return cfg.first_frame != null ? String(cfg.first_frame) : null;
  }

  function touchedAxes(cfg) {
    var seen = {};
    cfg.layers.forEach(function (layer) {
      [layer.xref, layer.yref].forEach(function (column) {
        (Array.isArray(column) ? column : [column]).forEach(function (ref) {
          seen[ref] = true;
        });
      });
    });
    return Object.keys(seen).sort();
  }

  function captureParts(gd, state, cfg) {
    var full = gd._fullLayout;
    var ranges = [];
    var size = [];
    touchedAxes(cfg).forEach(function (ref) {
      var axis = full[axisName(ref)];
      if (!axis) return;
      ranges.push(ref + ':' + axis.range.map(function (v) {
        return typeof v === 'number' ? v.toPrecision(10) : String(v);
      }).join(','));
      size.push(Math.round(axis._length) + '@' + Math.round(axis._offset));
    });
    return {
      config: cfg.hash,
      count: countOurs(gd),
      traces: (gd.data || []).map(function (t) { return t.visible === undefined ? true : t.visible; }).join(),
      frame: String(activeFrame(gd, state, cfg)),
      size: size.join('|'),
      ranges: ranges.join('|'),
      layout: layoutSignature(gd)
    };
  }

  function measureContext() {
    if (!root.__repellyCanvas) root.__repellyCanvas = document.createElement('canvas');
    return root.__repellyCanvas.getContext('2d');
  }

  function decodeEntities(text) {
    return text.replace(/&(amp|lt|gt|quot|#39);/g, function (m) { return ENTITIES[m]; });
  }

  // Measures a line piece by piece, following Plotly's pseudo-HTML tags, because
  // bold and superscript runs have different widths from the surrounding text.
  function measureLine(ctx, line, font) {
    var depth = { b: 0, i: 0, em: 0, sub: 0, sup: 0 };
    var width = 0;
    var last = 0;
    var tag = /<(\/?)([a-z]+)\b[^>]*>/gi;

    function addText(text) {
      if (!text) return;
      var size = depth.sub || depth.sup ? font.size * SCRIPT_SCALE : font.size;
      ctx.font = [
        depth.i || depth.em ? 'italic' : font.style,
        depth.b ? 'bold' : font.weight,
        size + 'px',
        font.family
      ].join(' ');
      width += ctx.measureText(decodeEntities(text)).width;
    }

    for (var match = tag.exec(line); match; match = tag.exec(line)) {
      addText(line.slice(last, match.index));
      last = tag.lastIndex;
      var name = match[2].toLowerCase();
      if (name in depth) depth[name] = Math.max(0, depth[name] + (match[1] ? -1 : 1));
    }
    addText(line.slice(last));
    return width;
  }

  function measure(ctx, text, font) {
    var lines = String(text).split(/<br\s*\/?>/i);
    var width = 0;
    lines.forEach(function (line) {
      width = Math.max(width, measureLine(ctx, line, font));
    });
    return { width: width, height: lines.length * font.size * LINE_HEIGHT };
  }

  function markerRadius(marker, i) {
    var size = at(marker.size, i);
    if (!(size > 0)) return DEFAULT_RADIUS;
    var ref = marker.sizeref || 1;
    return marker.sizemode === 'area' ? Math.sqrt(size / 2 / ref) : size / 2 / ref;
  }

  function panelKey(xa, ya) {
    return [xa._offset, xa._length, ya._offset, ya._length].map(Math.round).join('/');
  }

  // Marker positions per panel, thinned to one entry per small pixel cell so
  // the obstacle count is bounded by the panel area rather than the data size.
  function collectObstacles(gd) {
    var panels = {};
    eachScatter(gd, function (trace, xa, ya, key) {
      if (String(trace.mode).indexOf('markers') === -1) return;
      var cells = panels[key] || (panels[key] = new Map());
      var n = trace._length || (trace.y ? trace.y.length : 0);
      var toX = pixelMapper(xa), toY = pixelMapper(ya);
      var x1 = xa._offset + xa._length, y1 = ya._offset + ya._length;
      for (var i = 0; i < n; i++) {
        var px = toX(traceValue(trace, 'x', i));
        var py = toY(traceValue(trace, 'y', i));
        if (!(px >= xa._offset && px <= x1 && py >= ya._offset && py <= y1)) continue;
        var radius = markerRadius(trace.marker || {}, i);
        var cell = Math.floor(px / DEDUPE_CELL) * 100000 + Math.floor(py / DEDUPE_CELL);
        var existing = cells.get(cell);
        if (!existing || existing[2] < radius) cells.set(cell, [px, py, radius]);
      }
    });
    return panels;
  }

  function eachScatter(gd, visit) {
    var full = gd._fullLayout;
    (gd._fullData || []).forEach(function (trace) {
      if (trace.visible !== true) return;
      if (trace.type !== 'scatter' && trace.type !== 'scattergl') return;
      var xa = full[axisName(trace.xaxis || 'x')];
      var ya = full[axisName(trace.yaxis || 'y')];
      if (!xa || !ya) return;
      visit(trace, xa, ya, panelKey(xa, ya));
    });
  }

  // Converts trace values to page pixels along an axis. Plotly's d2p checks
  // and rounds every value, which dominates on large traces, so numbers on
  // linear and log axes use the axis scale directly; anything else, such as
  // dates and categories, goes through d2p.
  function pixelMapper(axis) {
    var offset = axis._offset;
    var m = axis._m, b = axis._b;
    var slow = function (v) { return offset + axis.d2p(v); };
    if (!Number.isFinite(m) || !Number.isFinite(b)) return slow;
    if (axis.type === 'linear') {
      return function (v) { return typeof v === 'number' ? offset + b + m * v : slow(v); };
    }
    if (axis.type === 'log') {
      return function (v) {
        if (typeof v !== 'number') return slow(v);
        return v > 0 ? offset + b + m * Math.log10(v) : NaN;
      };
    }
    return slow;
  }

  function traceValue(trace, axis, i) {
    var values = trace[axis];
    return values ? values[i] : (trace[axis + '0'] || 0) + i * (trace['d' + axis] || 1);
  }

  // Points along the lines of line traces, LINE_SPACING apart and thinned to
  // one per cell of that size, so a dense series costs no more than a sparse
  // one. A label is taller than the gaps, so it cannot slip through a line.
  function collectLines(gd) {
    var panels = {};
    eachScatter(gd, function (trace, xa, ya, key) {
      if (String(trace.mode).indexOf('lines') === -1) return;
      var line = trace.line || {};
      var width = line.width == null ? 2 : line.width;
      if (!(width > 0)) return;
      var sink = panels[key] || (panels[key] = new Map());
      var sampler = new LineSampler(sink, width / 2 + LINE_PAD, {
        x0: xa._offset, x1: xa._offset + xa._length,
        y0: ya._offset, y1: ya._offset + ya._length
      });
      var shape = line.shape || 'linear';
      var n = trace._length || (trace.y ? trace.y.length : 0);
      var toX = pixelMapper(xa), toY = pixelMapper(ya);
      var xs = trace.x, ys = trace.y;
      var lastX = NaN, lastY = NaN;
      for (var i = 0; i < n; i++) {
        var x = toX(xs ? xs[i] : traceValue(trace, 'x', i));
        var y = toY(ys ? ys[i] : traceValue(trace, 'y', i));
        if (!Number.isFinite(x) || !Number.isFinite(y)) {
          if (!trace.connectgaps) {
            lastX = lastY = NaN;
            sampler.lastCell = NaN;
          }
          continue;
        }
        if (Number.isFinite(lastX)) stepTo(sampler, lastX, lastY, x, y, shape);
        lastX = x;
        lastY = y;
      }
    });
    return panels;
  }

  // Samples the path Plotly draws from one point to the next.
  function stepTo(sampler, ax, ay, bx, by, shape) {
    if (shape === 'hv') {
      sampler.segment(ax, ay, bx, ay);
      sampler.segment(bx, ay, bx, by);
    } else if (shape === 'vh') {
      sampler.segment(ax, ay, ax, by);
      sampler.segment(ax, by, bx, by);
    } else if (shape === 'hvh') {
      var mx = (ax + bx) / 2;
      sampler.segment(ax, ay, mx, ay);
      sampler.segment(mx, ay, mx, by);
      sampler.segment(mx, by, bx, by);
    } else if (shape === 'vhv') {
      var my = (ay + by) / 2;
      sampler.segment(ax, ay, ax, my);
      sampler.segment(ax, my, bx, my);
      sampler.segment(bx, my, bx, by);
    } else {
      // Splines are sampled along their chords.
      sampler.segment(ax, ay, bx, by);
    }
  }

  // Places samples along segments inside `box` into `sink`, one per cell. A
  // dense series has many segments per cell, so the cell of the last sample
  // is remembered and repeats skip the map.
  function LineSampler(sink, radius, box) {
    this.sink = sink;
    this.radius = radius;
    this.box = box;
    this.lastCell = NaN;
  }

  LineSampler.prototype.add = function (x, y) {
    var cell = Math.floor(x / LINE_SPACING) * 100000 + Math.floor(y / LINE_SPACING);
    if (cell === this.lastCell) return;
    this.lastCell = cell;
    var existing = this.sink.get(cell);
    if (!existing || existing[2] < this.radius) this.sink.set(cell, [x, y, this.radius]);
  };

  // Samples the part of a segment inside the box (Liang-Barsky clipping), so
  // a segment from far outside the view costs only its visible length.
  LineSampler.prototype.segment = function (ax, ay, bx, by) {
    var box = this.box;
    var dx = bx - ax, dy = by - ay;
    var inside = ax >= box.x0 && ax <= box.x1 && ay >= box.y0 && ay <= box.y1 &&
      bx >= box.x0 && bx <= box.x1 && by >= box.y0 && by <= box.y1;
    // Most segments of a dense series: inside, and shorter than the spacing.
    // Their start is the previous segment's end, already added, except after
    // a break in the line.
    if (inside && dx < LINE_SPACING && dx > -LINE_SPACING && dy < LINE_SPACING && dy > -LINE_SPACING) {
      if (this.lastCell !== this.lastCell) this.add(ax, ay);
      this.add(bx, by);
      return;
    }
    var t0 = 0, t1 = 1;
    if (!inside) {
      var range = clipRange(-dx, ax - box.x0, t0, t1);
      if (!range) return;
      range = clipRange(dx, box.x1 - ax, range[0], range[1]);
      if (!range) return;
      range = clipRange(-dy, ay - box.y0, range[0], range[1]);
      if (!range) return;
      range = clipRange(dy, box.y1 - ay, range[0], range[1]);
      if (!range) return;
      t0 = range[0];
      t1 = range[1];
    }
    var length = Math.sqrt(dx * dx + dy * dy) * (t1 - t0);
    var steps = Math.max(1, Math.ceil(length / LINE_SPACING));
    for (var s = 0; s <= steps; s++) {
      var f = t0 + (t1 - t0) * (s / steps);
      this.add(ax + dx * f, ay + dy * f);
    }
  };

  // One Liang-Barsky edge test: narrows [t0, t1], or returns null when the
  // segment lies wholly outside that edge. Only reached for segments that
  // leave the box, which are few.
  function clipRange(p, q, t0, t1) {
    if (p === 0) return q < 0 ? null : [t0, t1];
    var t = q / p;
    if (p < 0) {
      if (t > t1) return null;
      return [Math.max(t0, t), t1];
    }
    if (t < t0) return null;
    return [t0, Math.min(t1, t)];
  }

  function addSample(sink, x, y, radius) {
    var cell = Math.floor(x / LINE_SPACING) * 100000 + Math.floor(y / LINE_SPACING);
    var existing = sink.get(cell);
    if (!existing || existing[2] < radius) sink.set(cell, [x, y, radius]);
  }

  // The user's own annotations, shapes and legends, as Plotly drew them, so
  // every axis type and reference is already resolved. Outlines become line
  // samples; annotation boxes and legends become boxes. A filled shape without
  // an outline, such as a shaded band, is a backdrop that labels may cover.
  function collectLayout(gd) {
    var samples = new Map();
    var rects = [];
    var annotations = gd._fullLayout.annotations || [];
    var nodes = gd.querySelectorAll('.shapelayer path, g.annotation');
    for (var i = 0; i < nodes.length; i++) {
      var node = nodes[i];
      if (node.tagName.toLowerCase() === 'path') {
        sampleOutline(node, samples);
        continue;
      }
      var options = annotations[Number(node.getAttribute('data-index'))];
      if (!options || (options.name || '').indexOf(NAME_PREFIX) === 0) continue;
      var bg = node.querySelector('rect.bg');
      var rect = bg && boxOf(bg);
      if (rect) rects.push(rect);
      var arrow = node.querySelector('.annotation-arrow-g path');
      if (arrow) sampleOutline(arrow, samples);
    }
    var legends = gd.querySelectorAll('.legend > rect.bg');
    for (var l = 0; l < legends.length; l++) {
      var legend = boxOf(legends[l]);
      if (legend) rects.push(legend);
    }
    return { samples: Array.from(samples.values()), rects: rects };
  }

  // The bounding box of an SVG element in the coordinates labels are placed in.
  function boxOf(element) {
    if (typeof element.getBBox !== 'function') return null;
    var local = element.getBBox();
    if (!(local.width > 0 && local.height > 0)) return null;
    var matrix = element.getCTM();
    if (!matrix) return null;
    var xs = [], ys = [];
    [[local.x, local.y], [local.x + local.width, local.y],
     [local.x, local.y + local.height], [local.x + local.width, local.y + local.height]]
      .forEach(function (corner) {
        xs.push(matrix.a * corner[0] + matrix.c * corner[1] + matrix.e);
        ys.push(matrix.b * corner[0] + matrix.d * corner[1] + matrix.f);
      });
    return [Math.min.apply(null, xs), Math.min.apply(null, ys),
            Math.max.apply(null, xs), Math.max.apply(null, ys)];
  }

  function sampleOutline(path, sink) {
    var style = path.style || {};
    var width = parseFloat(style.strokeWidth);
    var opacity = style.strokeOpacity === '' ? 1 : parseFloat(style.strokeOpacity);
    if (!(width > 0) || !(opacity > 0) || !style.stroke || style.stroke === 'none' ||
        typeof path.getTotalLength !== 'function') return;
    var matrix = path.getCTM();
    if (!matrix) return;
    var length = path.getTotalLength();
    if (!(length > 0)) return;
    var steps = Math.ceil(length / LINE_SPACING);
    var radius = width / 2 + LINE_PAD;
    for (var s = 0; s <= steps; s++) {
      var point = path.getPointAtLength(length * s / steps);
      addSample(sink, matrix.a * point.x + matrix.c * point.y + matrix.e,
        matrix.b * point.x + matrix.d * point.y + matrix.f, radius);
    }
  }

  // Changes to the user's annotations, shapes or legend move the obstacles,
  // so they count as a change worth solving again for.
  function layoutSignature(gd) {
    var layout = gd.layout || {};
    var own = (layout.annotations || []).filter(function (a) { return !isOurs(a); });
    try {
      return JSON.stringify([own, layout.shapes || [], layout.showlegend, layout.legend || null]);
    } catch (error) {
      return '';
    }
  }

  function matchRadius(cells, x, y) {
    if (!cells) return DEFAULT_RADIUS;
    var cx = Math.floor(x / DEDUPE_CELL);
    var cy = Math.floor(y / DEDUPE_CELL);
    var best = 0;
    for (var ox = -1; ox <= 1; ox++) {
      for (var oy = -1; oy <= 1; oy++) {
        var hit = cells.get((cx + ox) * 100000 + (cy + oy));
        if (hit && Math.abs(hit[0] - x) < 2 && Math.abs(hit[1] - y) < 2 && hit[2] > best) best = hit[2];
      }
    }
    return best || DEFAULT_RADIUS;
  }

  function annotationCoord(axis, value) {
    return axis.type === 'log' ? Math.log10(value) : value;
  }

  function fontFor(layer, full) {
    var font = layer.font || {};
    var base = full.font || {};
    return {
      size: font.size || base.size || 12,
      family: font.family || base.family || 'sans-serif',
      weight: font.weight || base.weight || 'normal',
      style: font.style || base.style || 'normal'
    };
  }

  // Converts a [low, high] data limit to page pixels within the axis. A missing
  // side falls back to that edge of the visible axis.
  function axisLimits(limit, axis) {
    var start = axis._offset;
    var end = axis._offset + axis._length;
    if (!limit) return [start, end];

    var first = axis._offset + axis.r2p(axis.range[0]);
    var second = axis._offset + axis.r2p(axis.range[1]);
    var ascending = axis.r2l(axis.range[0]) <= axis.r2l(axis.range[1]);
    var low = limit[0] == null ? NaN : axis._offset + axis.d2p(limit[0]);
    var high = limit[1] == null ? NaN : axis._offset + axis.d2p(limit[1]);
    if (!Number.isFinite(low)) low = ascending ? first : second;
    if (!Number.isFinite(high)) high = ascending ? second : first;

    var lower = Math.max(start, Math.min(low, high));
    var upper = Math.min(end, Math.max(low, high));
    if (lower > upper) {
      var edge = Math.min(end, Math.max(start, low));
      return [edge, edge];
    }
    return [lower, upper];
  }

  function layerBounds(layer, xa, ya) {
    if (!layer.xlim && !layer.ylim) return undefined;
    var x = axisLimits(layer.xlim, xa);
    var y = axisLimits(layer.ylim, ya);
    return { x0: x[0], x1: x[1], y0: y[0], y1: y[1] };
  }

  function labelColor(gd, layer, i, trace) {
    var color = at(layer.color, i);
    if (color !== TRACE_COLOR) return color || undefined;
    var full = (gd._fullData || [])[trace] || {};
    var resolved = (full.marker && full.marker.color) || (full.line && full.line.color);
    return typeof resolved === 'string' ? resolved : undefined;
  }

  function collectLabels(gd, state, cfg) {
    var full = gd._fullLayout;
    var frame = activeFrame(gd, state, cfg);
    var ctx = measureContext();
    var obstacles = {};
    var wanted = 0;
    cfg.layers.forEach(function (l) { wanted |= avoidMask(l.solver); });
    var cells = wanted & KIND_POINT ? collectObstacles(gd) : {};
    var lines = wanted & KIND_LINE ? collectLines(gd) : {};
    var layout = wanted & KIND_LAYOUT ? collectLayout(gd) : { samples: [], rects: [] };
    var panels = {};

    cfg.layers.forEach(function (layer, layerIndex) {
      var font = fontFor(layer, full);
      var box = layer.label || {};
      var chrome = 2 * ((box.borderpad == null ? 1 : box.borderpad) +
                        (box.borderwidth == null ? 1 : box.borderwidth));
      var solver = layer.solver;

      for (var i = 0; i < layer.text.length; i++) {
        if (at(layer.visible, i) === false) continue;
        var labelFrame = at(layer.frame, i);
        if (labelFrame != null && frame != null && String(labelFrame) !== frame) continue;
        var trace = at(layer.trace, i);
        if (trace != null && traceHidden(gd, trace)) continue;

        var xref = at(layer.xref, i);
        var yref = at(layer.yref, i);
        var xa = full[axisName(xref)];
        var ya = full[axisName(yref)];
        if (!xa || !ya || !xa.d2p || !ya.d2p) continue;

        var xValue = at(layer.x, i);
        var yValue = at(layer.y, i);
        var relX = xa.d2p(xValue);
        var relY = ya.d2p(yValue);
        if (!(relX >= 0 && relX <= xa._length && relY >= 0 && relY <= ya._length)) continue;

        var key = panelKey(xa, ya);
        var panel = panels[key];
        if (!panel) {
          panel = panels[key] = {
            key: key,
            bounds: {
              x0: xa._offset,
              x1: xa._offset + xa._length,
              y0: ya._offset,
              y1: ya._offset + ya._length
            },
            entries: []
          };
        }

        var text = at(layer.text, i);
        var size = measure(ctx, text, font);
        var px = xa._offset + relX;
        var py = ya._offset + relY;
        // A named layer keeps its labels' names, and their warm starts, when
        // other layers are added or removed; clicked_label reads them back.
        var id = (layer.name != null ? layer.name : layerIndex) + '-' + i;
        var warm = state.previous[id];
        var radius = matchRadius(cells[key], px, py);

        panel.entries.push({
          id: id,
          index: i,
          layer: layer,
          text: text,
          xa: xa,
          ya: ya,
          xref: xref,
          yref: yref,
          xValue: xValue,
          yValue: yValue,
          halfBoxX: (size.width + chrome) / 2,
          halfBoxY: (size.height + chrome) / 2,
          color: labelColor(gd, layer, i, trace),
          spec: {
            x: px,
            y: py,
            width: size.width + chrome + 2 * solver.box_padding,
            height: size.height + chrome + 2 * solver.box_padding,
            priority: at(layer.priority, i),
            maxOverlaps: solver.max_overlaps == null ? Infinity : solver.max_overlaps,
            direction: at(solver.direction, i),
            nudgeX: at(layer.nudge_x, i) || 0,
            nudgeY: -(at(layer.nudge_y, i) || 0),
            bounds: layerBounds(layer, xa, ya),
            pull: solver.force_pull,
            push: solver.force,
            pointPadding: solver.point_padding,
            // Configurations stored before prefer_sides existed get its default.
            sides: solver.prefer_sides !== false,
            avoid: avoidMask(solver),
            radius: radius,
            startDx: warm ? warm[0] : undefined,
            startDy: warm ? warm[1] : undefined
          }
        });
      }
    });

    Object.keys(panels).forEach(function (key) {
      var b = panels[key].bounds;
      var x = [], y = [], r = [], kind = [];
      var add = function (list, type) {
        list.forEach(function (o) {
          if (o[0] < b.x0 || o[0] > b.x1 || o[1] < b.y0 || o[1] > b.y1) return;
          x.push(o[0]);
          y.push(o[1]);
          r.push(o[2]);
          kind.push(type);
        });
      };
      if (cells[key]) add(Array.from(cells[key].values()), KIND_POINT);
      if (lines[key]) add(Array.from(lines[key].values()), KIND_LINE);
      add(layout.samples, KIND_LAYOUT);
      var near = layout.rects.filter(function (q) {
        return q[2] > b.x0 && q[0] < b.x1 && q[3] > b.y0 && q[1] < b.y1;
      });
      obstacles[key] = {
        points: { x: x, y: y, r: r, kind: kind },
        rects: {
          x0: near.map(function (q) { return q[0]; }),
          y0: near.map(function (q) { return q[1]; }),
          x1: near.map(function (q) { return q[2]; }),
          y1: near.map(function (q) { return q[3]; })
        }
      };
    });
    return { panels: panels, obstacles: obstacles };
  }

  // What a call's labels keep clear of, as obstacle kind bits. Configurations
  // stored before a setting existed get its default, which is to avoid.
  function avoidMask(solver) {
    return (solver.avoid_points === false ? 0 : KIND_POINT) |
      (solver.avoid_lines === false ? 0 : KIND_LINE) |
      (solver.avoid_layout === false ? 0 : KIND_LAYOUT);
  }

  // Applies each call's max_labels to that call's labels in this panel.
  function limitPerLayer(entries) {
    var byLayer = new Map();
    entries.forEach(function (entry, index) {
      if (!byLayer.has(entry.layer)) byLayer.set(entry.layer, []);
      byLayer.get(entry.layer).push({ entry: entry, index: index });
    });

    var kept = [];
    byLayer.forEach(function (items, layer) {
      var limit = layer.solver.max_labels;
      if (limit == null || items.length <= limit) {
        kept = kept.concat(items);
        return;
      }
      kept = kept.concat(items.slice().sort(function (a, b) {
        var pa = Number.isFinite(a.entry.spec.priority) ? a.entry.spec.priority : 0;
        var pb = Number.isFinite(b.entry.spec.priority) ? b.entry.spec.priority : 0;
        return pb - pa || a.index - b.index;
      }).slice(0, limit));
    });
    return kept
      .sort(function (a, b) { return a.index - b.index; })
      .map(function (item) { return item.entry; });
  }

  // Calls sharing a panel are solved together, so these limits apply to the
  // whole solve: the most generous iteration and time limits win.
  function solveOptions(entries, exact, initial) {
    var iter = 0;
    var time = 0;
    var seed = null;
    entries.forEach(function (entry) {
      var solver = entry.layer.solver;
      iter = Math.max(iter, solver.max_iter);
      time = Math.max(time, initial ? solver.initial_max_time_ms : solver.max_time_ms);
      if (seed == null) seed = solver.seed;
    });
    return { maxIter: iter, maxTimeMs: exact ? Infinity : time, seed: seed };
  }

  // A panel solved from scratch has no earlier positions to build on, so it gets
  // the longer budget. Animation frames keep the short one to stay smooth.
  function isInitialSolve(entries, trigger) {
    return trigger === 'render' && entries.every(function (entry) {
      return entry.spec.startDx === undefined;
    });
  }

  function buildAnnotation(entry, x, y, radius) {
    var layer = entry.layer;
    var segment = layer.segment || {};
    var dx = x - entry.spec.x;
    var dy = y - entry.spec.y;
    var gapX = Math.abs(dx) - entry.halfBoxX;
    var gapY = Math.abs(dy) - entry.halfBoxY;
    var gap = Math.hypot(Math.max(gapX, 0), Math.max(gapY, 0));
    var showSegment = gap >= layer.solver.min_segment_length;

    var annotation = {
      name: NAME_PREFIX + entry.id,
      x: annotationCoord(entry.xa, entry.xValue),
      y: annotationCoord(entry.ya, entry.yValue),
      xref: entry.xref,
      yref: entry.yref,
      axref: 'pixel',
      ayref: 'pixel',
      ax: Math.round(dx * 10) / 10,
      ay: Math.round(dy * 10) / 10,
      text: entry.text,
      xanchor: 'center',
      yanchor: 'middle',
      showarrow: true,
      arrowhead: segment.arrowhead || 0,
      arrowsize: segment.arrowsize || 1,
      arrowwidth: segment.width == null ? 1 : segment.width,
      arrowcolor: showSegment ? (segment.color || 'rgba(90,90,90,0.7)') : 'rgba(0,0,0,0)',
      standoff: radius
    };
    if (layer.align) annotation.align = layer.align;
    var hovertext = layer.hovertext == null ? null : at(layer.hovertext, entry.index);
    if (hovertext) annotation.hovertext = hovertext;
    if (hovertext && layer.hoverlabel) annotation.hoverlabel = layer.hoverlabel;
    if (layer.clickable) annotation.captureevents = true;
    if (layer.font || entry.color) {
      annotation.font = Object.assign({}, layer.font, entry.color ? { color: entry.color } : null);
    }
    if (layer.label) {
      ['bgcolor', 'bordercolor', 'borderwidth', 'borderpad'].forEach(function (key) {
        if (layer.label[key] != null) annotation[key] = layer.label[key];
      });
    }
    return annotation;
  }

  function computeAnnotations(gd, state, cfg, exact) {
    var collected = collectLabels(gd, state, cfg);
    var annotations = [];
    var previous = {};
    var dropped = 0;
    var unresolved = 0;
    var onPoints = 0;

    Object.keys(collected.panels).sort().forEach(function (key) {
      var panel = collected.panels[key];
      var entries = limitPerLayer(panel.entries);
      if (!entries.length) return;

      var result = Solver.solve({
        labels: entries.map(function (e) { return e.spec; }),
        bounds: panel.bounds,
        obstacles: collected.obstacles[key].points,
        rects: collected.obstacles[key].rects,
        options: solveOptions(entries, exact, isInitialSolve(entries, state.trigger))
      });

      var hidden = new Uint8Array(entries.length);
      var dropping = entries.some(function (e) { return e.layer.solver.drop_unresolved; });
      if (dropping) markUnresolved(entries, result, hidden);

      entries.forEach(function (entry, i) {
        if (!result.kept[i]) dropped++;
        else if (result.overlapsLabel[i]) unresolved++;
        else if (result.overlapsPoint[i]) onPoints++;
        if (!result.kept[i] || hidden[i]) return;
        previous[entry.id] = [result.x[i] - entry.spec.x, result.y[i] - entry.spec.y];
        annotations.push(buildAnnotation(entry, result.x[i], result.y[i], entry.spec.radius));
      });
    });

    state.previous = previous;
    state.stats = { dropped: dropped, unresolved: unresolved, onPoints: onPoints };
    return annotations;
  }

  // Reports labels the solver could not show or separate. Only a count higher
  // than any already reported is logged, so zooming does not flood the console.
  function reportStats(state) {
    var stats = state.stats;
    if (stats.dropped > state.reported.dropped) {
      state.reported.dropped = stats.dropped;
      console.warn('repelly: ' + stats.dropped + ' labels hidden for too many overlaps. ' +
        'Consider increasing max_overlaps.');
    }
    if (stats.unresolved > state.reported.unresolved) {
      state.reported.unresolved = stats.unresolved;
      console.warn('repelly: ' + stats.unresolved + ' labels still overlap other labels. ' +
        'Consider increasing max_time_ms or max_iter, or showing fewer labels.');
    }
    if (stats.onPoints > state.reported.onPoints) {
      state.reported.onPoints = stats.onPoints;
      console.warn('repelly: ' + stats.onPoints + ' labels still cover a point, line or other element. ' +
        'There may be no free space nearby; consider showing fewer labels.');
    }
  }

  // Hides labels that still collide, keeping the highest priority of each clash.
  function markUnresolved(entries, result, hidden) {
    var order = entries
      .map(function (e, i) { return i; })
      .filter(function (i) { return result.kept[i]; })
      .sort(function (a, b) {
        var pa = entries[a].spec.priority || 0;
        var pb = entries[b].spec.priority || 0;
        return pb - pa || a - b;
      });
    var placed = [];
    order.forEach(function (i) {
      var e = entries[i];
      var clash = !e.layer.solver.drop_unresolved ? false : placed.some(function (j) {
        var o = entries[j];
        return Math.abs(result.x[i] - result.x[j]) * 2 < e.spec.width + o.spec.width &&
               Math.abs(result.y[i] - result.y[j]) * 2 < e.spec.height + o.spec.height;
      });
      if (clash) hidden[i] = 1;
      else placed.push(i);
    });
  }

  function signature(annotations) {
    return annotations.map(function (a) {
      return [a.name, a.ax, a.ay, a.x, a.y, a.arrowcolor].join(':');
    }).join(';');
  }

  // Annotations extend autoranged axes, and a changed range would invalidate
  // the solve that produced them. Freezing the current range breaks that loop.
  function pinnedRanges(gd, cfg) {
    var full = gd._fullLayout;
    var update = {};
    touchedAxes(cfg).forEach(function (ref) {
      var name = axisName(ref);
      var axis = full[name];
      if (axis && axis.autorange) update[name + '.range'] = axis.range.slice();
    });
    return update;
  }

  // The Plotly that drew a graph. A page can load a second copy that replaces
  // the global one, as Plotly's notebook renderer does inside JupyterLab, and
  // that copy cannot edit a graph it did not draw. Every copy assigned to
  // window.Plotly marks the graphs it draws (see claimPlotly); a graph drawn
  // before repelly could watch keeps the copy that was global when first seen.
  function plotlyFor(gd, state) {
    if (gd[OWNER]) return gd[OWNER];
    if (!state.plotly) state.plotly = root.Plotly || null;
    return state.plotly;
  }

  function apply(gd, state, cfg, annotations) {
    var kept = ((gd.layout && gd.layout.annotations) || []).filter(function (a) { return !isOurs(a); });
    var update = pinnedRanges(gd, cfg);
    update.annotations = kept.concat(annotations);
    return plotlyFor(gd, state).relayout(gd, update);
  }

  // Every field of an annotation except those a move may change: its offset
  // and its leader colour, which turns transparent for short leaders.
  function fixedPart(annotation) {
    var copy = Object.assign({}, annotation);
    delete copy.ax;
    delete copy.ay;
    delete copy.arrowcolor;
    return JSON.stringify(copy);
  }

  // Splits a CSS colour into an opaque rgb() string and its alpha, the way
  // Plotly styles a leader line. Returns null for a colour it cannot read.
  function splitColor(color) {
    var ctx = measureContext();
    ctx.fillStyle = '#010203';
    ctx.fillStyle = color;
    var value = ctx.fillStyle;
    var hex = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(value);
    if (hex) {
      if (value === '#010203') return null;
      return {
        rgb: 'rgb(' + parseInt(hex[1], 16) + ', ' + parseInt(hex[2], 16) + ', ' + parseInt(hex[3], 16) + ')',
        alpha: 1
      };
    }
    var rgba = /^rgba\((\d+), (\d+), (\d+), ([\d.]+)\)$/.exec(value);
    if (!rgba) return null;
    return { rgb: 'rgb(' + rgba[1] + ', ' + rgba[2] + ', ' + rgba[3] + ')', alpha: +rgba[4] };
  }

  // Plotly's segment intersection test, so that leader-line decisions match
  // its drawing exactly. Returns the crossing point or null.
  function segmentsIntersect(x1, y1, x2, y2, x3, y3, x4, y4) {
    var a = x2 - x1;
    var b = x3 - x1;
    var c = x4 - x3;
    var d = y2 - y1;
    var e = y3 - y1;
    var f = y4 - y3;
    var det = a * f - c * d;
    if (det === 0) return null;
    var t = (b * f - c * e) / det;
    var u = (b * d - a * e) / det;
    return u < 0 || u > 1 || t < 0 || t > 1 ? null : { x: x1 + a * t, y: y1 + d * t };
  }

  // Works out how to move one drawn annotation to a new offset, reproducing
  // the geometry of Plotly's own annotation drawing for a centred, unrotated
  // label with a plain leader line. Returns null, without touching anything,
  // whenever that geometry might not match.
  function planMove(gd, index, full, next) {
    if (full.textangle || full.arrowhead || full.startarrowhead || full.startstandoff ||
        full.xshift || full.yshift || full.arrowside !== 'end' ||
        full.axref !== 'pixel' || full.ayref !== 'pixel' ||
        full.xanchor !== 'center' || full.yanchor !== 'middle') {
      return null;
    }
    var fullLayout = gd._fullLayout;
    var xa = fullLayout[axisName(full.xref)];
    var ya = fullLayout[axisName(full.yref)];
    var node = gd.querySelector('.annotation[data-index="' + index + '"]');
    var textGroup = node && node.querySelector('.annotation-text-g');
    var inner = textGroup && textGroup.firstElementChild;
    var bg = inner && inner.querySelector('rect.bg');
    if (!xa || !ya || !bg) return null;

    var headX = xa._offset + xa.r2p(full.x);
    var headY = ya._offset + ya.r2p(full.y);
    // Plotly keeps a pixel-offset label inside the figure.
    var centreX = Math.min(fullLayout.width, Math.max(0, headX + next.ax));
    var centreY = Math.min(fullLayout.height, Math.max(0, headY + next.ay));
    var width = +bg.getAttribute('width');
    var height = +bg.getAttribute('height');
    var border = full.borderwidth || 0;
    if (!Number.isFinite(headX + headY + width + height)) return null;

    // No leader line is drawn when the point lies inside the label box,
    // decided as Plotly does: by the parity of box edges a diagonal ray from
    // the point crosses.
    var left = centreX - width / 2;
    var top = centreY - height / 2;
    var edges = [
      [left, top, left, top + height],
      [left, top + height, left + width, top + height],
      [left + width, top + height, left + width, top],
      [left + width, top, left, top]
    ];
    var inside = false;
    edges.forEach(function (e) {
      if (segmentsIntersect(headX, headY, headX + 1e6, headY + 1e6, e[0], e[1], e[2], e[3])) inside = !inside;
    });
    var arrowGroup = node.querySelector('.annotation-arrow-g');
    var path = arrowGroup && arrowGroup.querySelector('path');
    if (arrowGroup && (!path || arrowGroup.children.length !== 1)) return null;

    var plan = {
      layoutItem: gd.layout.annotations[index],
      full: full,
      next: next,
      node: node,
      inner: inner,
      textGroup: textGroup,
      translate: 'translate(' + Math.round(centreX - (width + border) / 2) + ',' +
        Math.round(centreY - (height + border) / 2) + ')',
      rotate: 'rotate(0,' + centreX + ',' + centreY + ')',
      arrowGroup: arrowGroup,
      path: path,
      removeArrow: inside && !!arrowGroup,
      addArrow: !inside && !arrowGroup
    };
    if (!inside) {
      // The line runs from where it leaves the label box to the point, and the
      // standoff is cut off its end with a dash pattern, as Plotly does.
      var tailX = centreX;
      var tailY = centreY;
      edges.forEach(function (e) {
        var hit = segmentsIntersect(tailX, tailY, headX, headY, e[0], e[1], e[2], e[3]);
        if (hit) {
          tailX = hit.x;
          tailY = hit.y;
        }
      });
      var length = Math.hypot(headX - tailX, headY - tailY);
      var standoff = full.standoff || 0;
      plan.d = 'M' + tailX + ',' + tailY + 'L' + headX + ',' + headY;
      plan.dash = length < standoff ? '0px,100px' :
        '0px,0px,' + (length - standoff) + 'px,' + length + 'px';
      if (plan.addArrow || next.arrowcolor !== full.arrowcolor) {
        plan.color = splitColor(next.arrowcolor);
        if (!plan.color) return null;
      }
    }
    return plan;
  }

  function applyMove(plan) {
    plan.inner.setAttribute('transform', plan.translate);
    plan.textGroup.setAttribute('transform', plan.rotate);
    if (plan.removeArrow) plan.arrowGroup.remove();
    if (plan.addArrow) {
      // The same structure Plotly draws for a leader line without arrowhead.
      plan.arrowGroup = document.createElementNS(SVG_NS, 'g');
      plan.arrowGroup.setAttribute('class', 'annotation-arrow-g');
      plan.path = document.createElementNS(SVG_NS, 'path');
      plan.path.style.strokeWidth = plan.full.arrowwidth + 'px';
      plan.arrowGroup.appendChild(plan.path);
      plan.node.appendChild(plan.arrowGroup);
    }
    if (plan.d) {
      plan.path.setAttribute('d', plan.d);
      plan.path.style.strokeDasharray = plan.dash;
    }
    if (plan.color) {
      plan.arrowGroup.style.opacity = plan.color.alpha;
      plan.path.style.stroke = plan.color.rgb;
      plan.path.style.strokeOpacity = 1;
    }
    plan.layoutItem.ax = plan.full.ax = plan.next.ax;
    plan.layoutItem.ay = plan.full.ay = plan.next.ay;
    plan.layoutItem.arrowcolor = plan.full.arrowcolor = plan.next.arrowcolor;
  }

  // Plotly treats any annotation edit as needing a full recalculation and
  // replot, which on a large figure costs far more than the solve. When only
  // label offsets changed, move the drawn annotations directly and write the
  // offsets into the layout, so later redraws and image export agree. Returns
  // false, having changed nothing, when a full relayout is needed instead.
  function moveInPlace(gd, cfg, annotations) {
    var context = gd._context || {};
    var edits = context.edits || {};
    if (context.editable || edits.annotationPosition || edits.annotationTail) return false;
    if (Object.keys(pinnedRanges(gd, cfg)).length) return false;

    var list = (gd.layout && gd.layout.annotations) || [];
    var fullList = gd._fullLayout.annotations || [];
    var slots = [];
    list.forEach(function (a, k) { if (isOurs(a)) slots.push(k); });
    if (slots.length !== annotations.length) return false;

    var plans = [];
    for (var n = 0; n < slots.length; n++) {
      var k = slots[n];
      var current = list[k];
      var next = annotations[n];
      var full = fullList[k];
      if (!full || full._input !== current || fixedPart(current) !== fixedPart(next)) return false;
      if (current.ax === next.ax && current.ay === next.ay && current.arrowcolor === next.arrowcolor) continue;
      var plan = planMove(gd, k, full, next);
      if (!plan) return false;
      plans.push(plan);
    }

    plans.forEach(applyMove);
    return true;
  }

  function settle(gd, state, runParts) {
    state.applying = false;
    var cfg = getConfig(gd);
    if (!cfg || !gd._fullLayout) return;
    var parts = captureParts(gd, state, cfg);
    var unchanged = runParts && parts.ranges === runParts.ranges &&
      parts.size === runParts.size && parts.frame === runParts.frame &&
      parts.traces === runParts.traces && parts.config === runParts.config;
    state.parts = parts;
    if (state.pending) {
      // A run was asked for while this one was being applied, for example
      // because a web font finished loading.
      state.pending = false;
      schedule(gd, state, 'render');
    } else if (!unchanged && state.chained < MAX_CHAINED_RUNS) {
      state.chained++;
      schedule(gd, state, 'render');
    }
  }

  function run(gd, state, exact) {
    if (state.retired) return Promise.resolve();
    if (state.applying) {
      state.pending = true;
      return state.promise;
    }
    if (!plotlyFor(gd, state)) {
      if (!state.warnedNoPlotly) {
        state.warnedNoPlotly = true;
        console.warn('repelly: cannot place labels because this page does not expose Plotly.');
      }
      return Promise.resolve();
    }
    var cfg = getConfig(gd);
    if (!cfg || !gd._fullLayout) return Promise.resolve();

    var runParts = captureParts(gd, state, cfg);
    var annotations;
    try {
      annotations = computeAnnotations(gd, state, cfg, exact);
    } catch (error) {
      console.error('repelly: failed to place labels', error);
      return Promise.resolve();
    }
    reportStats(state);

    var sig = signature(annotations);
    var current = countOurs(gd);
    if (sig === state.signature && current === annotations.length) {
      state.parts = runParts;
      return Promise.resolve();
    }

    state.signature = sig;
    var moved = false;
    try {
      moved = moveInPlace(gd, cfg, annotations);
    } catch (error) {
      moved = false;
    }
    if (moved) {
      state.parts = runParts;
      return Promise.resolve();
    }

    state.applying = true;
    state.promise = Promise.resolve(apply(gd, state, cfg, annotations)).then(
      function () { settle(gd, state, runParts); },
      function (error) {
        state.applying = false;
        console.error('repelly: failed to apply labels', error);
      }
    );
    return state.promise;
  }

  function schedule(gd, state, trigger) {
    if (state.timer) clearTimeout(state.timer);
    state.trigger = trigger;
    state.timer = setTimeout(function () {
      state.timer = null;
      run(gd, state, false);
    }, DEBOUNCE[trigger] || 0);
  }

  function removeLabels(gd, state) {
    state.parts = null;
    state.signature = null;
    state.previous = {};
    if (!countOurs(gd) || !plotlyFor(gd, state)) return;
    var kept = gd.layout.annotations.filter(function (a) { return !isOurs(a); });
    state.applying = true;
    Promise.resolve(plotlyFor(gd, state).relayout(gd, { annotations: kept })).then(
      function () { state.applying = false; },
      function () { state.applying = false; }
    );
  }

  function evaluate(gd, state) {
    if (state.retired || state.applying || !gd._fullLayout) return;
    var cfg = getConfig(gd);
    if (!cfg) {
      if (state.parts || countOurs(gd)) removeLabels(gd, state);
      return;
    }

    var parts = captureParts(gd, state, cfg);
    var prev = state.parts;
    var trigger = null;
    if (!prev || prev.config !== parts.config || prev.count !== parts.count || prev.traces !== parts.traces ||
        prev.layout !== parts.layout) {
      trigger = 'render';
      if (prev && prev.config !== parts.config) {
        state.previous = {};
        state.frame = null;
        state.reported = { dropped: 0, unresolved: 0, onPoints: 0 };
        parts.frame = String(activeFrame(gd, state, cfg));
      }
    } else if (prev.frame !== parts.frame) {
      trigger = 'frame';
    } else if (prev.size !== parts.size) {
      trigger = 'resize';
    } else if (prev.ranges !== parts.ranges) {
      trigger = 'zoom';
    }
    if (!trigger) return;

    state.chained = 0;
    if (trigger !== 'render' && (cfg.on || []).indexOf(trigger) === -1) {
      state.parts = parts;
      return;
    }
    schedule(gd, state, trigger);
  }

  // Stops a graph's state, and the event handlers that hold it, from doing
  // anything more. Older runtimes skip all work while `applying` is set and
  // clear it after a relayout, so it is pinned to true rather than assigned.
  function retire(state) {
    state.retired = true;
    if (state.timer) clearTimeout(state.timer);
    state.timer = null;
    Object.defineProperty(state, 'applying', { get: function () { return true; }, set: function () {} });
  }

  function attach(gd) {
    if (!gd || typeof gd.on !== 'function') return null;
    var existing = gd.__repelly;
    if (existing && existing.version === VERSION && existing.emitter === gd._ev) {
      evaluate(gd, existing);
      return existing;
    }
    // A notebook can hold output from an older repelly. Only one runtime may
    // manage a graph, and the one running here is the newest on the page.
    if (existing && existing.version !== VERSION) retire(existing);

    var state = {
      version: VERSION,
      retired: false,
      pending: false,
      emitter: gd._ev,
      plotly: root.Plotly || null,
      parts: null,
      signature: null,
      previous: {},
      applying: false,
      promise: Promise.resolve(),
      timer: null,
      chained: 0,
      frame: null,
      trigger: 'render',
      stats: { dropped: 0, unresolved: 0, onPoints: 0 },
      reported: { dropped: 0, unresolved: 0, onPoints: 0 }
    };
    gd.__repelly = state;

    var check = function () { evaluate(gd, state); };
    ['plotly_afterplot', 'plotly_relayout', 'plotly_restyle', 'plotly_update', 'plotly_redraw',
     'plotly_animated'].forEach(function (name) { gd.on(name, check); });
    gd.on('plotly_animatingframe', function (event) {
      if (event && event.name != null) state.frame = String(event.name);
      check();
    });

    evaluate(gd, state);
    return state;
  }

  // Solves immediately, without the time budget, and reports the outcome.
  // Static export uses this to read positions out of a headless browser.
  function solveNow(gd) {
    var state = attach(gd);
    if (state.timer) {
      clearTimeout(state.timer);
      state.timer = null;
    }
    return Promise.resolve(state.promise)
      .then(function () { return run(gd, state, true); })
      .then(function () { return state.promise; })
      .then(function () {
        var ranges = {};
        var cfg = getConfig(gd);
        if (cfg) {
          touchedAxes(cfg).forEach(function (ref) {
            var name = axisName(ref);
            if (gd._fullLayout[name]) ranges[name] = gd._fullLayout[name].range.slice();
          });
        }
        return {
          annotations: ((gd.layout && gd.layout.annotations) || []).filter(isOurs),
          ranges: ranges,
          stats: state.stats
        };
      });
  }

  function scanPage() {
    var plots = document.querySelectorAll('.js-plotly-plot');
    for (var i = 0; i < plots.length; i++) attach(plots[i]);
  }

  // Watches for Plotly graphs appearing on the page; used by Dash integration,
  // where graphs are created and replaced by callbacks at any time.
  function autoAttach() {
    var current = root.__repellyObserver;
    if (current && current.repellyVersion === VERSION) return;
    // An older runtime's observer would keep attaching its own code.
    if (current) current.disconnect();
    var pending = null;
    var observer = new MutationObserver(function () {
      if (pending) return;
      pending = setTimeout(function () {
        pending = null;
        scanPage();
      }, 50);
    });
    observer.repellyVersion = VERSION;
    root.__repellyObserver = observer;
    observer.observe(document.documentElement, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ['class']
    });
    scanPage();
  }

  // Labels are measured on a canvas, which uses a fallback font until a web
  // font has loaded. Plotly's own text starts such loads, so every graph is
  // solved again once a batch of fonts finishes loading.
  function watchFonts() {
    var fonts = root.document && root.document.fonts;
    if (!fonts || typeof fonts.addEventListener !== 'function') return;
    fonts.addEventListener('loadingdone', function () {
      var plots = document.querySelectorAll('.js-plotly-plot');
      for (var i = 0; i < plots.length; i++) {
        var state = plots[i].__repelly;
        if (state && state.version === VERSION && !state.retired) schedule(plots[i], state, 'render');
      }
    });
  }

  // Marks each graph with the Plotly copy that draws it, by wrapping the two
  // functions that create graphs. Shared by every repelly version on the page,
  // so a copy is wrapped once.
  function claimPlotly(plotly) {
    if (!plotly || typeof plotly !== 'object' || plotly[CLAIMED]) return;
    ['newPlot', 'react'].forEach(function (name) {
      var original = plotly[name];
      if (typeof original !== 'function') return;
      plotly[name] = function (gd) {
        var div = typeof gd === 'string' ? document.getElementById(gd) : gd;
        if (div && typeof div === 'object') div[OWNER] = plotly;
        return original.apply(this, arguments);
      };
    });
    try {
      Object.defineProperty(plotly, CLAIMED, { value: true });
    } catch (error) {
      // A frozen Plotly cannot be marked; its graphs use the fallback.
    }
  }

  // Claims the current global Plotly and any copy assigned to it later, such
  // as JupyterLab's, which loads only once the first chart is drawn.
  function watchGlobalPlotly() {
    claimPlotly(root.Plotly);
    var existing = Object.getOwnPropertyDescriptor(root, 'Plotly');
    if (existing && (existing.get || existing.set || !existing.configurable)) return;
    var current = root.Plotly;
    try {
      Object.defineProperty(root, 'Plotly', {
        configurable: true,
        enumerable: true,
        get: function () { return current; },
        set: function (value) {
          current = value;
          claimPlotly(value);
        }
      });
    } catch (error) {
      // Left as a plain property; graphs use the fallback.
    }
  }

  watchFonts();
  watchGlobalPlotly();

  root.repelly = {
    version: VERSION,
    attach: attach,
    autoAttach: autoAttach,
    solveNow: solveNow
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
