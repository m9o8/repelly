// repelly - https://github.com/m9o8/repelly
// Copyright (C) 2026 Moritz Peist
// SPDX-License-Identifier: GPL-3.0-or-later
// This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
// redistribute it and/or modify it under the terms of the GNU General Public
// License, version 3 or later. See <https://www.gnu.org/licenses/>.

// Measures placement quality on generated layouts: leader lengths, labels
// sent far from their points, label overlaps and leader crossings.
//
//   node benchmarks/quality.js [solver.js ...]
//
// Layouts are solved without a time limit, as static export does, so the
// numbers compare methods rather than machine speed. Compare a branch with
// main as for benchmarks/solver.js:
//
//   git show main:src/repelly/js/solver.js > /tmp/solver-main.js
//   node benchmarks/quality.js /tmp/solver-main.js src/repelly/js/solver.js

'use strict';
const path = require('node:path');
const DEFAULT = path.join(__dirname, '..', 'src', 'repelly', 'js', 'solver.js');
const files = process.argv.slice(2);
const solvers = (files.length ? files : [DEFAULT]).map((f) => [path.basename(f), require(path.resolve(f))]);

function make(createRandom, kind, n, seed) {
  const random = createRandom(seed);
  const width = 600 + random() * 400;
  const height = 400 + random() * 200;
  const labels = [];
  const obstacles = { x: [], y: [], r: [] };
  for (let i = 0; i < n; i++) {
    let x, y;
    if (kind === 'edge') {
      // A clump pressed against the left axis, the rest spread out.
      const inClump = i < n / 2;
      x = inClump ? 20 + random() * 70 : random() * width;
      y = inClump ? height * 0.4 + random() * height * 0.3 : random() * height;
    } else if (kind === 'clusters') {
      const c = i % 3;
      x = width * (0.2 + 0.3 * c) + (random() - 0.5) * 120;
      y = height * (0.3 + 0.2 * c) + (random() - 0.5) * 90;
    } else {
      x = random() * width;
      y = random() * height;
    }
    x = Math.min(width - 2, Math.max(2, x));
    y = Math.min(height - 2, Math.max(2, y));
    // Mostly short names, some very long ones.
    const long = random() < 0.15;
    labels.push({ x, y, width: long ? 130 + random() * 60 : 30 + random() * 50, height: 15, radius: 4, pointPadding: 2 });
    obstacles.x.push(x);
    obstacles.y.push(y);
    obstacles.r.push(4);
  }
  return { labels, obstacles, bounds: { x0: 0, y0: 0, x1: width, y1: height } };
}

function measure(input, result) {
  const { labels } = input;
  const gaps = [];
  let overlaps = 0, crossings = 0;
  for (let i = 0; i < labels.length; i++) {
    if (!result.kept[i]) continue;
    const l = labels[i];
    const dx = result.x[i] - l.x, dy = result.y[i] - l.y;
    gaps.push(Math.hypot(Math.max(Math.abs(dx) - l.width / 2, 0), Math.max(Math.abs(dy) - l.height / 2, 0)));
    overlaps += result.overlapsLabel[i];
    for (let j = i + 1; j < labels.length; j++) {
      if (!result.kept[j]) continue;
      const m = labels[j];
      const ax = l.x, ay = l.y, bx = result.x[i], by = result.y[i];
      const cx = m.x, cy = m.y, ex = result.x[j], ey = result.y[j];
      const d1 = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
      const d2 = (bx - ax) * (ey - ay) - (by - ay) * (ex - ax);
      const d3 = (ex - cx) * (ay - cy) - (ey - cy) * (ax - cx);
      const d4 = (ex - cx) * (by - cy) - (ey - cy) * (bx - cx);
      if (d1 * d2 < 0 && d3 * d4 < 0) crossings++;
    }
  }
  gaps.sort((a, b) => a - b);
  return {
    mean: gaps.reduce((a, b) => a + b, 0) / gaps.length,
    p95: gaps[Math.floor(gaps.length * 0.95)],
    max: gaps[gaps.length - 1],
    long: gaps.filter((g) => g > 60).length,
    overlaps,
    crossings,
  };
}

for (const kind of ['edge', 'clusters', 'spread']) {
  for (const n of [30, 80, 200]) {
    const rows = solvers.map(([name, solver]) => {
      const totals = { mean: 0, p95: 0, max: 0, long: 0, overlaps: 0, crossings: 0, ms: 0 };
      const runs = 12;
      for (let seed = 0; seed < runs; seed++) {
        const input = make(solver.createRandom, kind, n, 100 + seed);
        const started = process.hrtime.bigint();
        const result = solver.solve({ ...input, options: { maxTimeMs: Infinity, maxOverlaps: null, seed } });
        totals.ms += Number(process.hrtime.bigint() - started) / 1e6;
        const m = measure(input, result);
        for (const k of Object.keys(m)) totals[k] += m[k];
      }
      const avg = (k, digits = 1) => (totals[k] / runs).toFixed(digits);
      return `${name.padEnd(18)} leader mean ${avg('mean')} p95 ${avg('p95')} max ${avg('max', 0)} | >60px ${avg('long')} | overlaps ${avg('overlaps')} | crossings ${avg('crossings')} | ${avg('ms')} ms`;
    });
    console.log(`${kind} n=${n}`);
    for (const row of rows) console.log('  ' + row);
  }
}
