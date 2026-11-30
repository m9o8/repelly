// repelly - https://github.com/m9o8/repelly
// Copyright (C) 2026 Moritz Peist
// SPDX-License-Identifier: GPL-3.0-or-later
// This program comes with ABSOLUTELY NO WARRANTY. It is free software: you can
// redistribute it and/or modify it under the terms of the GNU General Public
// License, version 3 or later. See <https://www.gnu.org/licenses/>.

'use strict';

const test = require('node:test');
const assert = require('node:assert');
const path = require('node:path');

const SOLVER_PATH = path.join(__dirname, '..', '..', 'src', 'repelly', 'js', 'solver.js');
const { solve, createRandom } = require(SOLVER_PATH);

const BOUNDS = { x0: 0, y0: 0, x1: 800, y1: 600 };
const NO_LIMITS = { maxTimeMs: Infinity, maxOverlaps: null, seed: 7 };

function label(x, y, extra) {
  return { x, y, width: 50, height: 16, radius: 3, pointPadding: 2, ...extra };
}

function overlappingPairs(labels, result) {
  let pairs = 0;
  for (let i = 0; i < labels.length; i++) {
    if (!result.kept[i]) continue;
    for (let j = i + 1; j < labels.length; j++) {
      if (!result.kept[j]) continue;
      if (Math.abs(result.x[i] - result.x[j]) * 2 < labels[i].width + labels[j].width &&
          Math.abs(result.y[i] - result.y[j]) * 2 < labels[i].height + labels[j].height) {
        pairs++;
      }
    }
  }
  return pairs;
}

function cluster(n, cx, cy, spread) {
  const labels = [];
  for (let i = 0; i < n; i++) {
    const angle = i * 2.4;
    const radius = spread * Math.sqrt(i / n);
    labels.push(label(cx + Math.cos(angle) * radius, cy + Math.sin(angle) * radius));
  }
  return labels;
}

test('separates identical anchors', () => {
  const labels = Array.from({ length: 8 }, () => label(400, 300));
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.strictEqual(overlappingPairs(labels, result), 0);
});

test('separates a dense cluster without leaving the plot', () => {
  const labels = cluster(60, 400, 300, 40);
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.strictEqual(overlappingPairs(labels, result), 0);
  labels.forEach((l, i) => {
    assert.ok(result.x[i] - l.width / 2 >= BOUNDS.x0 - 1e-6);
    assert.ok(result.x[i] + l.width / 2 <= BOUNDS.x1 + 1e-6);
    assert.ok(result.y[i] - l.height / 2 >= BOUNDS.y0 - 1e-6);
    assert.ok(result.y[i] + l.height / 2 <= BOUNDS.y1 + 1e-6);
  });
});

test('handles labels in the plot corners', () => {
  const labels = [label(1, 1), label(799, 1), label(1, 599), label(799, 599), label(2, 2), label(798, 598)];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.strictEqual(overlappingPairs(labels, result), 0);
});

test('is deterministic for a given seed', () => {
  const labels = cluster(40, 300, 200, 30);
  const first = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  const second = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.deepStrictEqual(Array.from(first.x), Array.from(second.x));
  assert.deepStrictEqual(Array.from(first.y), Array.from(second.y));
});

test('different seeds can give different layouts', () => {
  const labels = Array.from({ length: 12 }, () => label(400, 300));
  const a = solve({ labels, bounds: BOUNDS, options: { ...NO_LIMITS, seed: 1 } });
  const b = solve({ labels, bounds: BOUNDS, options: { ...NO_LIMITS, seed: 2 } });
  assert.notDeepStrictEqual(Array.from(a.x), Array.from(b.x));
});

for (const axis of ['x', 'y']) {
  test(`direction ${axis} keeps labels on the other axis`, () => {
    const labels = cluster(10, 400, 300, 10).map((l) => ({ ...l, direction: axis }));
    const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
    const fixed = axis === 'x' ? 'y' : 'x';
    labels.forEach((l, i) => assert.ok(Math.abs(result[fixed][i] - l[fixed]) < 1e-9));
    assert.strictEqual(overlappingPairs(labels, result), 0);
  });
}

test('labels do not cover point obstacles', () => {
  const obstacles = { x: [], y: [], r: [] };
  for (let x = 340; x <= 460; x += 20) {
    for (let y = 270; y <= 330; y += 20) {
      obstacles.x.push(x);
      obstacles.y.push(y);
      obstacles.r.push(3);
    }
  }
  const labels = [label(400, 290), label(420, 310)];
  const result = solve({ labels, obstacles, bounds: BOUNDS, options: NO_LIMITS });
  assert.deepStrictEqual(Array.from(result.colliding), [0, 0]);
});

test('labels stay close when there is nothing to avoid', () => {
  const labels = [label(200, 200), label(600, 400)];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  labels.forEach((l, i) => assert.ok(Math.hypot(result.x[i] - l.x, result.y[i] - l.y) < 40));
});

test('maxOverlaps culls lower priority labels first', () => {
  const labels = Array.from({ length: 6 }, (_, i) => label(400, 300, { priority: i }));
  const result = solve({ labels, bounds: BOUNDS, options: { ...NO_LIMITS, maxOverlaps: 1 } });
  assert.deepStrictEqual(Array.from(result.kept), [0, 0, 0, 0, 1, 1]);
});

test('warm start stays put when already solved', () => {
  const labels = [label(200, 200)];
  const first = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  const warm = [{ ...labels[0], startDx: first.x[0] - 200, startDy: first.y[0] - 200 }];
  const second = solve({ labels: warm, bounds: BOUNDS, options: NO_LIMITS });
  assert.ok(Math.abs(second.x[0] - first.x[0]) < 3);
  assert.ok(Math.abs(second.y[0] - first.y[0]) < 3);
});

test('honours the time budget', () => {
  let now = 0;
  const clock = () => (now += 5);
  const labels = cluster(200, 400, 300, 20);
  const result = solve({ labels, bounds: BOUNDS, options: { ...NO_LIMITS, maxTimeMs: 20, clock } });
  assert.ok(result.sweeps < 60);
});

test('accepts an empty problem', () => {
  const result = solve({ labels: [], bounds: BOUNDS, options: NO_LIMITS });
  assert.strictEqual(result.x.length, 0);
});

test('solves 500 labels within a reasonable time', () => {
  const labels = cluster(500, 400, 300, 200);
  const result = solve({ labels, bounds: BOUNDS, options: { ...NO_LIMITS, maxTimeMs: 200 } });
  assert.ok(result.elapsedMs < 600, `took ${result.elapsedMs}ms`);
});

function scattered(n, width, height, seed) {
  const random = createRandom(seed);
  const labels = [];
  for (let i = 0; i < n; i++) {
    labels.push({
      x: random() * width,
      y: random() * height,
      width: 20 + random() * 120,
      height: 12 + random() * 20,
      priority: random()
    });
  }
  return labels;
}

test('stays close to the time budget with 20000 labels', () => {
  // Steps outside the budget used to compare every label with every other,
  // which took seconds here.
  const labels = scattered(20000, 3000, 2000, 5);
  const bounds = { x0: 0, y0: 0, x1: 3000, y1: 2000 };
  const result = solve({ labels, bounds, options: { maxTimeMs: 20, maxOverlaps: 10 } });
  assert.ok(result.elapsedMs < 1000, `took ${result.elapsedMs}ms`);
});

test('culls crowded labels exactly as a pairwise count would', () => {
  const labels = scattered(600, 800, 600, 11);
  const limit = 2;
  const result = solve({ labels, bounds: BOUNDS, options: { ...NO_LIMITS, maxOverlaps: limit } });
  const order = labels.map((_, i) => i).sort((a, b) => labels[b].priority - labels[a].priority || a - b);
  const placed = [];
  for (const i of order) {
    const hits = placed.filter((j) =>
      Math.abs(labels[i].x - labels[j].x) * 2 < labels[i].width + labels[j].width &&
      Math.abs(labels[i].y - labels[j].y) * 2 < labels[i].height + labels[j].height).length;
    const expected = hits <= limit ? 1 : 0;
    assert.strictEqual(result.kept[i], expected, `label ${i}`);
    if (expected) placed.push(i);
  }
});

test('reports exactly the labels that overlap another', () => {
  const labels = scattered(400, 800, 600, 3);
  const result = solve({ labels, bounds: BOUNDS, options: { ...NO_LIMITS, maxTimeMs: 5 } });
  for (let i = 0; i < labels.length; i++) {
    if (!result.kept[i]) continue;
    let overlaps = 0;
    for (let j = 0; j < labels.length; j++) {
      if (j === i || !result.kept[j]) continue;
      if (Math.abs(result.x[i] - result.x[j]) * 2 < labels[i].width + labels[j].width &&
          Math.abs(result.y[i] - result.y[j]) * 2 < labels[i].height + labels[j].height) overlaps = 1;
    }
    assert.strictEqual(result.overlapsLabel[i], overlaps, `label ${i}`);
  }
});

test('maxOverlaps can differ per label', () => {
  const labels = [
    label(400, 300, { priority: 3, maxOverlaps: Infinity }),
    label(400, 300, { priority: 2, maxOverlaps: 0 }),
    label(400, 300, { priority: 1, maxOverlaps: Infinity }),
  ];
  const result = solve({ labels, bounds: BOUNDS, options: { ...NO_LIMITS, maxOverlaps: 0 } });
  assert.deepStrictEqual(Array.from(result.kept), [1, 0, 1]);
});

function crossingPairs(labels, result) {
  const side = (ax, ay, bx, by, cx, cy) => (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
  let crossings = 0;
  for (let i = 0; i < labels.length; i++) {
    for (let j = i + 1; j < labels.length; j++) {
      const a = labels[i];
      const b = labels[j];
      if (side(a.x, a.y, result.x[i], result.y[i], b.x, b.y) *
          side(a.x, a.y, result.x[i], result.y[i], result.x[j], result.y[j]) < 0 &&
          side(b.x, b.y, result.x[j], result.y[j], a.x, a.y) *
          side(b.x, b.y, result.x[j], result.y[j], result.x[i], result.y[i]) < 0) {
        crossings++;
      }
    }
  }
  return crossings;
}

function scatteredClusters(n, seed) {
  let state = seed;
  const next = () => (state = (state * 1664525 + 1013904223) >>> 0) / 4294967296;
  const centres = [[250, 150], [520, 300], [620, 180]];
  return Array.from({ length: n }, (_, i) => {
    const [cx, cy] = centres[i % 3];
    return label(cx + (next() - 0.5) * 220, cy + (next() - 0.5) * 150, { width: 44 + next() * 40, height: 18 });
  });
}

test('leader lines rarely cross, without adding overlaps', () => {
  let crossings = 0;
  for (let seed = 1; seed <= 16; seed++) {
    const labels = scatteredClusters(60, seed * 101);
    const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
    crossings += crossingPairs(labels, result);
    assert.strictEqual(overlappingPairs(labels, result), 0);
  }
  assert.ok(crossings <= 20, `found ${crossings} crossings`);
});

test('labels constrained to one axis are never swapped', () => {
  const labels = [label(300, 300, { direction: 'x', startDx: 200, startDy: 0 }),
    label(500, 300, { direction: 'x', startDx: -200, startDy: 0 })];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.ok(Math.abs(result.y[0] - 300) < 1e-9 && Math.abs(result.y[1] - 300) < 1e-9);
});

test('direction can differ per label', () => {
  const labels = [label(400, 300, { direction: 'x' }), label(405, 300, { direction: 'y' }), label(410, 300)];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.ok(Math.abs(result.y[0] - 300) < 1e-9);
  assert.ok(Math.abs(result.x[1] - 405) < 1e-9);
  assert.strictEqual(overlappingPairs(labels, result), 0);
});

test('a nudged label settles at its target', () => {
  const labels = [label(400, 300, { nudgeX: 120, nudgeY: -80 })];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.ok(Math.abs(result.x[0] - 520) < 2);
  assert.ok(Math.abs(result.y[0] - 220) < 2);
});

test('nudged labels at one target still separate', () => {
  const labels = Array.from({ length: 6 }, () => label(400, 300, { nudgeY: -100 }));
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.strictEqual(overlappingPairs(labels, result), 0);
});

test('a single-axis label keeps its nudge on the fixed axis', () => {
  const labels = [label(400, 300, { direction: 'x', nudgeY: -60 }), label(402, 300, { direction: 'x', nudgeY: -60 })];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.ok(Math.abs(result.y[0] - 240) < 1e-9);
  assert.ok(Math.abs(result.y[1] - 240) < 1e-9);
});

test('per-label bounds confine a label inside the plot', () => {
  const area = { x0: 600, y0: 0, x1: 800, y1: 600 };
  const labels = [label(100, 300, { bounds: area }), label(100, 300)];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.ok(result.x[0] - labels[0].width / 2 >= 600 - 1e-6);
  assert.ok(result.x[1] < 600);
});

test('a warm start keeps single-axis nudged labels on target', () => {
  const labels = [label(400, 300, { direction: 'y', nudgeX: 50, startDx: 0, startDy: -30 })];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.ok(Math.abs(result.x[0] - 450) < 1e-9);
});

test('crowding is judged at the nudged position', () => {
  const labels = [
    label(400, 300, { priority: 2, maxOverlaps: 0 }),
    label(400, 300, { priority: 1, maxOverlaps: 0, nudgeY: -200 }),
  ];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.deepStrictEqual(Array.from(result.kept), [1, 1]);
});

test('the plot area wins over per-label bounds too small for the label', () => {
  const edge = { x0: 800, y0: 0, x1: 800, y1: 600 };
  const labels = [label(100, 300, { bounds: edge })];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.ok(result.x[0] + labels[0].width / 2 <= 800 + 1e-6);
  assert.ok(result.x[0] > 700);
});

test('reports separately whether a label hits a label or a point', () => {
  const obstacles = { x: [], y: [], r: [] };
  for (let x = 0; x <= 800; x += 10) {
    for (let y = 0; y <= 600; y += 10) {
      obstacles.x.push(x);
      obstacles.y.push(y);
      obstacles.r.push(6);
    }
  }
  const crowded = solve({ labels: [label(400, 300)], obstacles, bounds: BOUNDS, options: NO_LIMITS });
  assert.deepStrictEqual(Array.from(crowded.overlapsPoint), [1]);
  assert.deepStrictEqual(Array.from(crowded.overlapsLabel), [0]);

  const free = solve({ labels: [label(400, 300)], bounds: BOUNDS, options: NO_LIMITS });
  assert.deepStrictEqual(Array.from(free.overlapsPoint), [0]);
  assert.deepStrictEqual(Array.from(free.overlapsLabel), [0]);

  const tiny = { x0: 0, y0: 0, x1: 60, y1: 20 };
  const many = [label(30, 10), label(30, 10), label(30, 10)];
  const stacked = solve({ labels: many, bounds: tiny, options: { ...NO_LIMITS, maxIter: 20 } });
  assert.ok(Array.from(stacked.overlapsLabel).some(Boolean));
});

test('sparse layouts stop long before the iteration limit', () => {
  // Each label's own point is an obstacle. Some labels end up held against the
  // plot edge, where the bounds undo every push; the solver must notice that
  // nothing moves any more instead of sweeping until maxIter.
  for (let seed = 1; seed <= 10; seed++) {
    const random = createRandom(seed);
    const labels = Array.from({ length: 20 }, () =>
      label(20 + random() * 760, 20 + random() * 560, { width: 40 + random() * 40 }));
    const obstacles = { x: labels.map((l) => l.x), y: labels.map((l) => l.y), r: labels.map(() => 3) };
    const result = solve({ labels, bounds: BOUNDS, obstacles, options: NO_LIMITS });
    assert.strictEqual(overlappingPairs(labels, result), 0);
    assert.ok(result.sweeps < 200, `seed ${seed} took ${result.sweeps} sweeps`);
  }
});

test('obstacles are found wherever they lie', () => {
  const labels = [label(-500, -400), label(5000, 3000)];
  const obstacles = { x: [-500, 5000, -480, 4985], y: [-400, 3000, -400, 3000], r: [3, 3, 3, 3] };
  const bounds = { x0: -1000, y0: -1000, x1: 6000, y1: 4000 };
  const result = solve({ labels, bounds, obstacles, options: NO_LIMITS });
  assert.deepStrictEqual(Array.from(result.overlapsPoint), [0, 0]);
});

// A rescue looks a few rings beyond the first free spot for one whose leader
// crosses nothing, which keeps this to a handful across all 32 layouts.
test('rescued labels prefer spots whose leader lines cross nothing', () => {
  let crossings = 0;
  for (let seed = 1; seed <= 32; seed++) {
    const labels = scatteredClusters(60, seed * 37);
    const result = solve({ labels, bounds: BOUNDS, options: { ...NO_LIMITS, seed } });
    crossings += crossingPairs(labels, result);
    assert.strictEqual(overlappingPairs(labels, result), 0);
  }
  assert.ok(crossings <= 10, `found ${crossings} crossings`);
});

// A horizontal line of samples, as the runtime makes for a line trace.
function lineSamples(y, x0, x1, kind) {
  const obstacles = { x: [], y: [], r: [], kind: [] };
  for (let x = x0; x <= x1; x += 6) {
    obstacles.x.push(x);
    obstacles.y.push(y);
    obstacles.r.push(1.5);
    obstacles.kind.push(kind);
  }
  return obstacles;
}

function coversLine(label, x, y, lineY) {
  return Math.abs(y - lineY) < label.height / 2 + 1.5;
}

test('labels keep off line samples', () => {
  const labels = [label(400, 300), label(420, 300), label(380, 300)];
  const result = solve({ labels, bounds: BOUNDS, obstacles: lineSamples(300, 0, 800, 2), options: NO_LIMITS });
  for (let i = 0; i < labels.length; i++) {
    assert.ok(!coversLine(labels[i], result.x[i], result.y[i], 300), `label ${i} sits on the line`);
    assert.strictEqual(result.overlapsPoint[i], 0);
  }
});

test('a label ignores obstacle kinds it does not avoid', () => {
  const obstacles = lineSamples(300, 0, 800, 2);
  const avoidsPointsOnly = [label(400, 300, { avoid: 1 })];
  const result = solve({ labels: avoidsPointsOnly, bounds: BOUNDS, obstacles, options: NO_LIMITS });
  assert.strictEqual(result.overlapsPoint[0], 0);
  // Pulled to its own point, which the line passes through.
  assert.ok(coversLine(avoidsPointsOnly[0], result.x[0], result.y[0], 300));
});

test('obstacles without kinds count as points', () => {
  const obstacles = lineSamples(300, 0, 800, 1);
  delete obstacles.kind;
  const result = solve({ labels: [label(400, 300, { avoid: 1 })], bounds: BOUNDS, obstacles, options: NO_LIMITS });
  assert.ok(!coversLine(label(0, 0), result.x[0], result.y[0], 300));
});

test('labels are pushed out of boxes', () => {
  const rects = { x0: [300], y0: [250], x1: [500], y1: [350] };
  const labels = [label(400, 300), label(410, 290), label(390, 310)];
  const result = solve({ labels, bounds: BOUNDS, rects, options: NO_LIMITS });
  for (let i = 0; i < labels.length; i++) {
    const insideX = Math.abs(result.x[i] - 400) < 100 + labels[i].width / 2;
    const insideY = Math.abs(result.y[i] - 300) < 50 + labels[i].height / 2;
    assert.ok(!(insideX && insideY), `label ${i} overlaps the box`);
  }
  assert.strictEqual(overlappingPairs(labels, result), 0);
});

test('boxes are ignored by labels that do not avoid layout', () => {
  const rects = { x0: [300], y0: [250], x1: [500], y1: [350] };
  const result = solve({ labels: [label(400, 300, { avoid: 3 })], bounds: BOUNDS, rects, options: NO_LIMITS });
  assert.ok(Math.abs(result.x[0] - 400) < 60 && Math.abs(result.y[0] - 300) < 30);
});

test('a label with no room outside a box is reported as covering it', () => {
  // The box fills the plot, so the label cannot leave it.
  const rects = { x0: [-10], y0: [-10], x1: [810], y1: [610] };
  const result = solve({ labels: [label(400, 300)], bounds: BOUNDS, rects, options: NO_LIMITS });
  assert.strictEqual(result.overlapsPoint[0], 1);
  assert.strictEqual(result.overlapsLabel[0], 0);
});

test('a label that can only cover a line covers it rather than a label', () => {
  // A line across a plot just one label tall: no spot is clear of it.
  const bounds = { x0: 0, y0: 290, x1: 800, y1: 310 };
  const labels = [label(400, 300), label(400, 300), label(400, 300)];
  const result = solve({ labels, bounds, obstacles: lineSamples(300, 0, 800, 2), options: NO_LIMITS });
  assert.strictEqual(overlappingPairs(labels, result), 0);
  for (let i = 0; i < labels.length; i++) {
    assert.strictEqual(result.overlapsLabel[i], 0);
    assert.strictEqual(result.overlapsPoint[i], 0, 'a line is not reported as a point');
    assert.strictEqual(result.overlapsLine[i], 1);
  }
});

// A clump pressed against the left edge, with some labels much longer than
// the room beside their points, as long country names next to an axis are.
function edgeClump(seed) {
  const random = createRandom(seed);
  const labels = [];
  const obstacles = { x: [], y: [], r: [] };
  for (let i = 0; i < 14; i++) {
    const x = 15 + random() * 60;
    const y = 220 + random() * 160;
    labels.push({ x, y, width: i % 4 === 0 ? 150 : 40 + random() * 30, height: 15, radius: 4, pointPadding: 2 });
    obstacles.x.push(x);
    obstacles.y.push(y);
    obstacles.r.push(4);
  }
  return { labels, obstacles, bounds: { x0: 0, y0: 0, x1: 700, y1: 600 } };
}

function leaderLength(label, x, y) {
  return Math.hypot(
    Math.max(Math.abs(x - label.x) - label.width / 2, 0),
    Math.max(Math.abs(y - label.y) - label.height / 2, 0),
  );
}

test('long labels beside an edge are rescued close to their points', () => {
  // The rescue used to space its rings by the label's width, so a long label
  // jumped 60 px at a time, and dropped every spot past the plot edge.
  const longest = [];
  for (let seed = 1; seed <= 20; seed++) {
    const input = edgeClump(seed);
    const result = solve({ ...input, options: { ...NO_LIMITS, seed } });
    assert.strictEqual(overlappingPairs(input.labels, result), 0);
    longest.push(Math.max(...input.labels.map((l, i) => leaderLength(l, result.x[i], result.y[i]))));
  }
  assert.ok(Math.max(...longest) < 150, `longest leader ${Math.max(...longest).toFixed(0)} px`);
  const mean = longest.reduce((a, b) => a + b, 0) / longest.length;
  assert.ok(mean < 110, `mean longest leader ${mean.toFixed(0)} px`);
});

// Side-first placement

const AWAY = 3 + 2 + 2; // radius + pointPadding + 2, as label() sets them

test('an isolated label sits right beside its point, east first', () => {
  const labels = [label(400, 300)];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.strictEqual(result.x[0], 400 + 25 + AWAY);
  assert.strictEqual(result.y[0], 300);
  // One relaxation sweep finds nothing to do, and one polishing sweep agrees.
  assert.ok(result.sweeps <= 2, `took ${result.sweeps} sweeps`);
});

test('a label tries north when east is taken', () => {
  const obstacles = { x: [440], y: [300], r: [6] };
  const result = solve({ labels: [label(400, 300)], bounds: BOUNDS, obstacles, options: NO_LIMITS });
  assert.strictEqual(result.x[0], 400);
  assert.strictEqual(result.y[0], 300 - 8 - AWAY);
});

test('labels limited to one axis only try sides along it', () => {
  const up = solve({ labels: [label(400, 300, { direction: 'y' })], bounds: BOUNDS, options: NO_LIMITS });
  assert.deepStrictEqual([up.x[0], up.y[0]], [400, 300 - 8 - AWAY]);
  const across = solve({ labels: [label(400, 300, { direction: 'x' })], bounds: BOUNDS, options: NO_LIMITS });
  assert.deepStrictEqual([across.x[0], across.y[0]], [400 + 25 + AWAY, 300]);
});

test('the higher-priority label gets the first side', () => {
  // Two points 40 px apart: both would like the spot between them.
  const labels = [label(400, 300, { priority: 1 }), label(440, 300, { priority: 5 })];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.strictEqual(result.x[1], 440 + 25 + AWAY);
  assert.strictEqual(result.y[1], 300);
  assert.strictEqual(overlappingPairs(labels, result), 0);
});

test('a warm-started label keeps its side when it is still free', () => {
  const labels = [label(400, 300, { startDx: -(25 + AWAY), startDy: 0 })];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.deepStrictEqual([result.x[0], result.y[0]], [400 - 25 - AWAY, 300]);
});

test('a nudged label takes its target', () => {
  const labels = [label(400, 300, { nudgeX: 60, nudgeY: -20 })];
  const result = solve({ labels, bounds: BOUNDS, options: NO_LIMITS });
  assert.deepStrictEqual([result.x[0], result.y[0]], [460, 280]);
});

test('labels in a crowd are left to the relaxation', () => {
  const crowd = (sides) => cluster(12, 400, 300, 6).map((l) => ({ ...l, sides }));
  const tidy = solve({ labels: crowd(true), bounds: BOUNDS, options: NO_LIMITS });
  const free = solve({ labels: crowd(false), bounds: BOUNDS, options: NO_LIMITS });
  assert.deepStrictEqual(Array.from(tidy.x), Array.from(free.x));
  assert.deepStrictEqual(Array.from(tidy.y), Array.from(free.y));
});
