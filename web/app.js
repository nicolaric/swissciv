/* SwissCiv — Switzerland as a Civilization-style map, built from real public data.
   Vanilla JS + Canvas 2D. Data comes from data/*.json produced by pipeline/build_web.py. */
'use strict';

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const SQ3 = Math.sqrt(3);

const S = {           // global state
  meta: null, hex: null, lenses: [], munis: [], muniBy: new Map(), cantons: [], cantonBy: new Map(),
  features: [], wonders: [], lines: {}, sources: [], advisors: [],
  lens: 'terrain', hover: -1, selected: -1,
  cam: { E: 2660000, N: 1190000, scale: 0.0025 }, // px per metre
  hexIndex: new Map(),  // "q,r" -> i
  muniHexes: new Map(), // bfs_nr -> [i]
  tg: {}
};

const ICON = { food: '🌾', prod: '⚙️', gold: '💰', sci: '🧪', cult: '🎭', faith: '🙏', pop: '👥', jobs: '💼' };
const YCOL = { food: '#7cc455', prod: '#d98c3a', gold: '#f2c94c', sci: '#4fa8e8', cult: '#c77ddb', faith: '#e8e3c4' };

const TERRAIN = [
  { name: 'Grasland', col: '#5f8f3a' }, { name: 'Ebene', col: '#9a9a48' }, { name: 'Tundra', col: '#8c8a6a' },
  { name: 'Schnee', col: '#e6edf0' }, { name: 'See', col: '#2f6c9a' }, { name: 'Gletscher', col: '#cfe6f2' },
  { name: 'Gebirge', col: '#7b7266' }];
const FEATURE = ['', 'Wald', 'Sumpf'];
const RES = [
  { name: 'Weizen', ico: '🌾' }, { name: 'Rinder', ico: '🐄' }, { name: 'Wein', ico: '🍇' }, { name: 'Alpkäse', ico: '🧀' },
  { name: 'Stein', ico: '🪨' }, { name: 'Fisch', ico: '🐟' }, { name: 'Obst', ico: '🍎' }, { name: 'Holz', ico: '🪵' }];
const IMPROV = ['', 'Bauernhof', 'Weide', 'Rebberg', 'Obstgarten', 'Steinbruch', 'Alp', 'Wohnquartier', 'Industrieareal'];

// ---------- formatting ----------
function fmt(v, unit = '', digits) {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  if (typeof v === 'string') return v;
  const a = Math.abs(v);
  let s;
  if (unit === '%') s = (digits !== undefined ? v.toFixed(digits) : a < 10 ? v.toFixed(1) : v.toFixed(0)) + '%';
  else if (a >= 1e9) s = (v / 1e9).toFixed(1) + ' Mrd.';
  else if (a >= 1e6) s = (v / 1e6).toFixed(a >= 1e7 ? 1 : 2) + ' Mio.';
  else if (a >= 1e4) s = Math.round(v / 1e3) + ' Tsd.';
  else if (a >= 1000) s = Math.round(v).toLocaleString('de-CH');
  else if (a >= 100) s = v.toFixed(0);
  else if (a >= 10) s = v.toFixed(digits ?? 1);
  else s = v.toFixed(digits ?? (a < 1 && a > 0 ? 2 : 1));
  if (unit && unit !== '%') s += ' ' + unit;
  return s;
}
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

// ---------- colour ----------
const PAL = {
  viridis: ['#440154', '#3b528b', '#21918c', '#5ec962', '#fde725'],
  magma: ['#000004', '#51127c', '#b73779', '#fc8961', '#fcfdbf'],
  blues: ['#0b1d2e', '#174a7c', '#2f7fc1', '#78b9e6', '#d8eefc'],
  greens: ['#10220d', '#22551d', '#3e8e2f', '#86c46a', '#dcf3c9'],
  gold: ['#1d160a', '#5a4317', '#a7791f', '#e4b43a', '#fff1b0'],
  reds: ['#1f0a0a', '#5e1515', '#a92a1f', '#e8643a', '#ffd2a8'],
  purples: ['#160d22', '#3c2163', '#6d3fa5', '#a879d8', '#ead7ff'],
  diverge: ['#2166ac', '#67a9cf', '#f7f7f7', '#ef8a62', '#b2182b'],
  temp: ['#313695', '#4575b4', '#abd9e9', '#fee090', '#f46d43', '#a50026'],
  terrain: ['#1f5f3a', '#7fa65a', '#d8cf8a', '#a07c55', '#ffffff'],
};
function hex2rgb(h) { const n = parseInt(h.slice(1), 16); return [n >> 16 & 255, n >> 8 & 255, n & 255]; }
function ramp(pal, t) {
  const c = PAL[pal] || PAL.viridis; t = Math.max(0, Math.min(1, t));
  const x = t * (c.length - 1), i = Math.min(c.length - 2, Math.floor(x)), f = x - i;
  const a = hex2rgb(c[i]), b = hex2rgb(c[i + 1]);
  return `rgb(${a.map((v, k) => Math.round(v + (b[k] - v) * f)).join(',')})`;
}
function shade(hex, amt) { // amt -1..1
  const [r, g, b] = hex2rgb(hex);
  const f = v => Math.max(0, Math.min(255, Math.round(amt < 0 ? v * (1 + amt) : v + (255 - v) * amt)));
  return `rgb(${f(r)},${f(g)},${f(b)})`;
}

// ---------- geometry ----------
function hexCenter(q, r) { const { R, E0, N0 } = S.meta; return [E0 + R * SQ3 * (q + r / 2), N0 + R * 1.5 * r]; }
function w2s(E, N) { const c = S.cam; return [(E - c.E) * c.scale + S.W / 2, (c.N - N) * c.scale + S.H / 2]; }
function s2w(x, y) { const c = S.cam; return [c.E + (x - S.W / 2) / c.scale, c.N - (y - S.H / 2) / c.scale]; }
function worldToHex(E, N) {
  const { R, E0, N0 } = S.meta;
  const x = (E - E0) / R, y = (N - N0) / R;
  let q = SQ3 / 3 * x - y / 3, r = 2 / 3 * y, s = -q - r;
  let rq = Math.round(q), rr = Math.round(r), rs = Math.round(s);
  const dq = Math.abs(rq - q), dr = Math.abs(rr - r), ds = Math.abs(rs - s);
  if (dq > dr && dq > ds) rq = -rr - rs; else if (dr > ds) rr = -rq - rs;
  return S.hexIndex.get(rq + ',' + rr) ?? -1;
}
const DIRS = [[1, 0], [1, -1], [0, -1], [-1, 0], [-1, 1], [0, 1]];
// corners of pointy-top hex in screen space (y down). corner k at angle 30+60k (world, y up)
function corners(sx, sy, rad) {
  const out = [];
  for (let k = 0; k < 6; k++) { const a = Math.PI / 180 * (30 + 60 * k); out.push([sx + rad * Math.cos(a), sy - rad * Math.sin(a)]); }
  return out;
}
// direction d's neighbour lies at world angle: compute once
const DIR_ANGLE = DIRS.map(([dq, dr]) => { const x = SQ3 * (dq + dr / 2), y = 1.5 * dr; return Math.round(Math.atan2(y, x) * 180 / Math.PI); });
function edgeCorners(d) { // indices of corners bounding the edge towards dir d
  // corner k sits at world angle 30+60k; the edge facing angle a runs between the corners at a-30 and a+30
  const a = (DIR_ANGLE[d] + 360) % 360;
  return [Math.round((a - 60 + 360) % 360 / 60) % 6, Math.round(a / 60) % 6];
}
const EDGE = DIRS.map((_, d) => edgeCorners(d));

// ---------- loading ----------
async function getJSON(name) {
  const r = await fetch('data/' + name);
  if (!r.ok) throw new Error(name + ' ' + r.status);
  return r.json();
}
async function load() {
  const [meta, hex, lenses, munis, cantons, features, wonders, lines, sources, advisors] = await Promise.all(
    ['meta.json', 'hexes.json', 'lenses.json', 'munis.json', 'cantons.json', 'features.json', 'wonders.json', 'lines.json', 'sources.json', 'advisors.json']
      .map(n => getJSON(n).catch(e => { console.warn(e); return null; })));
  Object.assign(S, { meta, hex, lenses: lenses || [], cantons: cantons || [], features: features || [], wonders: wonders || [],
    lines: lines || {}, sources: sources || [], advisors: advisors || [] });
  S.munis = munis?.rows || []; S.muniFields = munis?.fields || [];
  S.munis.forEach(m => S.muniBy.set(m.bfs_nr, m));
  S.cantons.forEach(c => S.cantonBy.set(c.canton, c));
  const H = S.hex.cols; S.N = H.q.length;
  S.cx = new Float64Array(S.N); S.cy = new Float64Array(S.N);
  for (let i = 0; i < S.N; i++) {
    S.hexIndex.set(H.q[i] + ',' + H.r[i], i);
    const [E, N] = hexCenter(H.q[i], H.r[i]); S.cx[i] = E; S.cy[i] = N;
    const m = H.muni[i]; if (!S.muniHexes.has(m)) S.muniHexes.set(m, []); S.muniHexes.get(m).push(i);
  }
  S.nb = new Int32Array(S.N * 6).fill(-1);
  for (let i = 0; i < S.N; i++) for (let d = 0; d < 6; d++) {
    const j = S.hexIndex.get((H.q[i] + DIRS[d][0]) + ',' + (H.r[i] + DIRS[d][1])); if (j !== undefined) S.nb[i * 6 + d] = j;
  }
  // canton map for drawing borders: majority-smoothed so single stray hexes don't get their own ring
  S.bc = Int16Array.from(H.canton);
  for (let it = 0; it < 3; it++) {
    const nx = S.bc.slice();
    for (let i = 0; i < S.N; i++) {
      const cnt = new Map(); let own = 0, tot = 0;
      for (let d = 0; d < 6; d++) { const j = S.nb[i * 6 + d]; if (j < 0) continue; tot++; const c = S.bc[j]; if (c === S.bc[i]) own++; else cnt.set(c, (cnt.get(c) || 0) + 1); }
      if (own <= 1 && tot >= 3) { let best = -1, bn = 0; for (const [c, n] of cnt) if (n > bn) { bn = n; best = c; } if (bn >= 3) nx[i] = best; }
    }
    S.bc = nx;
  }
  // canton index -> code
  S.cantonCodes = S.hex.canton_codes;
  prepLenses();
  // cities: sorted by population for label priority
  S.cities = S.munis.filter(m => m.pop > 0).sort((a, b) => b.pop - a.pop);
  // per-hex variant hash, draw order (north to south), coastline hexes, city centre hexes
  S.hh = new Uint32Array(S.N); for (let i = 0; i < S.N; i++) S.hh[i] = hhash(i);
  S.order = Array.from({ length: S.N }, (_, i) => i).sort((a, b) => S.cy[b] - S.cy[a] || S.cx[a] - S.cx[b]);
  S.edgeHex = new Uint8Array(S.N); for (let i = 0; i < S.N; i++) for (let d = 0; d < 6; d++) if (S.nb[i * 6 + d] < 0) S.edgeHex[i] = 1;
  S.cityHex = new Map();
  for (const m of S.cities) { const i = worldToHex(m.E, m.N); if (i >= 0 && !S.cityHex.has(i)) S.cityHex.set(i, m); }
  // canton label anchor: population-weighted centre is too urban; use the mean of the canton's hexes
  const acc = new Map(); for (let i = 0; i < S.N; i++) { const c = S.cantonCodes[S.hex.cols.canton[i]]; if (!acc.has(c)) acc.set(c, [0, 0, 0]); const v = acc.get(c); v[0] += S.cx[i]; v[1] += S.cy[i]; v[2]++; }
  for (const c of S.cantons) { const v = acc.get(c.canton); if (v) { c.lblE = v[0] / v[2]; c.lblN = v[1] / v[2]; } }
  // ranks among municipalities for the City View
  S.rankOf = {};
  for (const k of ['pop', 'gdp_mchf', 'gdp_per_capita', 'net_income_per_taxpayer', 'pop_change_pct', 'jobs']) {
    const arr = S.munis.filter(m => m[k] != null).sort((a, b) => b[k] - a[k]); const mp = new Map(); arr.forEach((m, j) => mp.set(m.bfs_nr, j + 1)); S.rankOf[k] = { map: mp, n: arr.length };
  }
  for (const k of ['food', 'prod', 'gold', 'sci', 'cult', 'faith']) {
    const arr = S.munis.filter(m => m.yields).sort((a, b) => (b.yields[k] || 0) - (a.yields[k] || 0)); const mp = new Map(); arr.forEach((m, j) => mp.set(m.bfs_nr, j + 1)); S.rankOf['y_' + k] = { map: mp, n: arr.length };
  }
}

function prepLenses() {
  for (const L of S.lenses) {
    if (L.type !== 'num') continue;
    const v = S.hex.cols[L.key]; if (!v) continue;
    const vals = v.filter(x => x !== null && Number.isFinite(x)).sort((a, b) => a - b);
    if (!vals.length) continue;
    const q = p => vals[Math.min(vals.length - 1, Math.floor(p * vals.length))];
    L.lo = L.min ?? (L.log ? Math.max(q(0.02), L.floor ?? 1e-9) : q(0.02));
    L.hi = L.max ?? q(0.98);
    if (L.log) { L.lo = Math.max(L.lo, L.floor ?? 1e-3); }
  }
}
function lensT(L, v) {
  if (v === null || v === undefined || !Number.isFinite(v)) return null;
  if (L.log) { if (v <= 0) return L.zero === 'skip' ? null : 0; const a = Math.log(L.lo), b = Math.log(L.hi); return (Math.log(Math.max(v, L.lo)) - a) / (b - a || 1); }
  return (v - L.lo) / (L.hi - L.lo || 1);
}

// ---------- rendering ----------
const cv = $('#map'), mainCtx = cv.getContext('2d');
// Static layers are cached: base (terrain, borders) and top (labels, wonders). Only moving things are redrawn each frame.
const topCv = $('#map-top'), topCtx = topCv.getContext('2d');
let ctx = mainCtx;
function resize() {
  const dpr = Math.min(2, window.devicePixelRatio || 1); S.dpr = dpr;
  S.W = cv.clientWidth; S.H = cv.clientHeight;
  for (const [c, g] of [[cv, mainCtx], [topCv, topCtx]]) { c.width = S.W * dpr; c.height = S.H * dpr; g.setTransform(dpr, 0, 0, dpr, 0, 0); }
  if (S.tileDpr !== dpr) { for (const t of [...tiles.values()]) dropTile(t); S.tileDpr = dpr; }
  S.forceTop = true; draw();
}
function draw() { S.dirty = true; }            // labels/overlays need a refresh
function invalidate() { S.gen = (S.gen || 0) + 1; S.genSync = true; S.dirty = true; S.forceTop = true; } // map content changed

// ---------- tiles: world content is rendered once per zoom level into 512px tiles and reused while panning/zooming
const TILE = 256, tiles = new Map(), LV0 = 0.001;
const levelOf = sc => Math.max(0, Math.min(30, Math.ceil(Math.log(sc / LV0) / Math.LN2 * 2 - 1e-6)));
const levelScale = L => LV0 * Math.pow(2, L / 2);
function tileRange(L) {
  const sL = levelScale(L), [e0, n1] = s2w(0, 0), [e1, n0] = s2w(S.W, S.H);
  return [Math.floor(e0 * sL / TILE), Math.floor(-n1 * sL / TILE), Math.floor(e1 * sL / TILE), Math.floor(-n0 * sL / TILE)];
}
const EORG = 2600000, NORG = 1200000, BLEED = 2;
const tileRoot = $('#tiles'), levels = new Map();
function levelDiv(L) {
  let d = levels.get(L);
  if (!d) {
    const sL = levelScale(L);
    d = { el: document.createElement('div'), L, ox: Math.round(EORG * sL / TILE) * TILE, oy: Math.round(-NORG * sL / TILE) * TILE, shown: null };
    d.el.className = 'lvl'; tileRoot.appendChild(d.el); levels.set(L, d);
  }
  return d;
}
function renderTile(t) {
  const sL = levelScale(t.L), css = TILE + 2 * BLEED, px = Math.round(css * S.dpr);
  if (!t.cv) {
    const d = levelDiv(t.L), c = document.createElement('canvas'); c.width = c.height = px;
    c.style.cssText = `left:${t.tx * TILE - d.ox - BLEED}px;top:${t.ty * TILE - d.oy - BLEED}px;width:${css}px;height:${css}px`;
    t.cv = c; d.el.appendChild(c);
  }
  const g = t.cv.getContext('2d', { alpha: false }); g.setTransform(S.dpr, 0, 0, S.dpr, 0, 0);
  const save = [S.cam, S.W, S.H, S.vis, S.rad];
  S.cam = { E: (t.tx + 0.5) * TILE / sL, N: -(t.ty + 0.5) * TILE / sL, scale: sL }; S.W = S.H = css;
  ctx = g; g.fillStyle = SEA; g.fillRect(0, 0, css, css);
  try { renderBase(); } finally { [S.cam, S.W, S.H, S.vis, S.rad] = save; ctx = mainCtx; }
  t.gen = S.gen;
}
function dropTile(t) { if (t.cv) t.cv.remove(); t.cv = null; tiles.delete(t.key); }
// render missing tiles (time-budgeted) and position the level layers with CSS transforms; no per-frame pixel work
function drawTiles(now) {
  const c = S.cam;
  // while moving keep the current level (scaled by CSS) unless it drifts too far; sharpen once the camera rests
  const ideal = levelOf(c.scale), moving = S.zoomTo || S.inertia || now - (S.lastMove || 0) < 160;
  let L = S.curL ?? ideal;
  if (!moving) L = ideal; else { const k = c.scale / levelScale(L); if (k > 1.7 || k < 0.4) L = levelOf(S.zoomTo ? Math.min(S.zoomTo.target, c.scale * 2) : c.scale); }
  if (S.genSync) L = ideal;
  S.curL = L;
  const [x0, y0, x1, y1] = tileRange(L), cxT = (x0 + x1) / 2, cyT = (y0 + y1) / 2;
  const need = [], shown = [];
  for (let ty = y0 - 1; ty <= y1 + 1; ty++) for (let tx = x0 - 1; tx <= x1 + 1; tx++) {
    const key = L + '/' + tx + '/' + ty; let t = tiles.get(key);
    const inView = tx >= x0 && tx <= x1 && ty >= y0 && ty <= y1;
    if (!t) { t = { L, tx, ty, key }; tiles.set(key, t); }
    t.used = now;
    if (!t.cv || t.gen !== S.gen) need.push([(inView ? 0 : 1000) + Math.hypot(tx - cxT, ty - cyT) + (t.cv ? 0.5 : 0), t, inView]);
    if (inView) shown.push(t);
  }
  need.sort((a, b) => a[0] - b[0]);
  const t0 = performance.now(), sync = S.genSync, idle = now - (S.lastMove || 0) > 400 && !S.zoomTo;
  for (const [, t, inView] of need) {
    const el = performance.now() - t0;
    if (!inView && !idle) break;                       // prefetch neighbours only while the camera rests
    if (sync ? (!inView && el > 0) : el > (moving ? 0 : 8)) break; // one tile per frame while moving, more at rest, all visible ones after a content change
    if (moving && !sync && (S.fno = (S.fno || 0) + 1) % 2) break;
    renderTile(t);
  }
  S.genSync = false;
  const complete = shown.every(t => t.cv);
  // place each level: level pixel P maps to screen P*k + offset
  for (const d of levels.values()) {
    const vis = d.L === L || (!complete && Math.abs(d.L - L) <= 4);
    if (vis !== d.shown) { d.el.style.display = vis ? '' : 'none'; d.shown = vis; }
    if (!vis) continue;
    const sL = levelScale(d.L), k = c.scale / sL;
    const ox = S.W / 2 + (d.ox / sL - c.E) * c.scale, oy = S.H / 2 + (c.N + d.oy / sL) * c.scale;
    const tf = `translate(${ox.toFixed(2)}px,${oy.toFixed(2)}px) scale(${k.toFixed(5)})`;
    if (tf !== d.tf) { d.el.style.transform = tf; d.tf = tf; }
    const z = String(100 - Math.abs(d.L - L) * 2 - (d.L > L ? 1 : 0)); if (d.el.style.zIndex !== z) d.el.style.zIndex = z;
  }
  // evict least recently used tiles beyond a memory budget (~160 MB of pixels)
  const cap = Math.max(30, Math.min(140, Math.floor(160e6 / (4 * Math.pow((TILE + 4) * S.dpr, 2)))));
  if (tiles.size > cap) {
    const arr = [...tiles.values()].filter(t => t.used !== now).sort((a, b) => a.used - b.used);
    for (let k = 0; k < tiles.size - cap && k < arr.length; k++) dropTile(arr[k]);
  }
}

const TCOL = ['#7f9c4c', '#bba968', '#a49d82', '#e8edef', '#3b7aae', '#d4e8f2', '#9b907d'];
function hhash(i) { const H = S.hex.cols; let h = (H.q[i] * 73856093) ^ (H.r[i] * 19349663); h = Math.imul(h ^ (h >>> 13), 0x5bd1e995); return (h ^ (h >>> 15)) >>> 0; }
function terrainColor(i, plain) {
  const H = S.hex.cols; const t = H.t[i];
  let c = TCOL[t];
  if (H.feat[i] === 1 && t <= 2) c = t === 2 ? '#7d8a66' : '#5f8442';
  if (t !== 4 && t !== 5 && t !== 3 && t !== 6) { const e = H.elev[i]; if (e > 1300) c = mixHex(c, '#a39c84', Math.min(0.6, (e - 1300) / 1200)); }
  if (plain) return c;
  const j = ((S.hh[i] & 255) / 255 - 0.5) * 0.12;
  return shade(c.startsWith('#') ? c : rgb2hex(c), j);
}
function rgb2hex(s) { const m = s.match(/\d+/g).map(Number); return '#' + m.slice(0, 3).map(v => v.toString(16).padStart(2, '0')).join(''); }
function mixHex(a, b, t) { const x = hex2rgb(a), y = hex2rgb(b); return '#' + x.map((v, k) => Math.round(v + (y[k] - v) * t).toString(16).padStart(2, '0')).join(''); }
function hexFill(i) {
  const L = S.lensObj;
  if (!L || L.key === 'terrain') return terrainColor(i);
  const H = S.hex.cols, v = H[L.key]?.[i];
  if (L.type === 'cat') { const c = L.catMap.get(v); return c ? c.color : '#26323a'; }
  const t = lensT(L, v);
  if (t === null) return H.t[i] === 4 ? '#1c3a52' : '#2a3238';
  return ramp(L.palette, t);
}
function hexPathAt(x, y, rad) { const c = corners(x, y, rad); ctx.moveTo(c[0][0], c[0][1]); for (let k = 1; k < 6; k++) ctx.lineTo(c[k][0], c[k][1]); ctx.lineTo(c[0][0], c[0][1]); }
function townLevel(pop) { return pop >= 200000 ? 6 : pop >= 80000 ? 5 : pop >= 30000 ? 4 : pop >= 12000 ? 3 : pop >= 5000 ? 2 : pop >= 1500 ? 1 : 0; }

// hexes whose centre lies within the current view plus a margin of m hex radii (back-to-front order)
function visHexes(m) {
  const sc = S.cam.scale, pad = (S.meta.R * m + 0) , [e0, n1] = s2w(0, 0), [e1, n0] = s2w(S.W, S.H);
  const E0 = e0 - pad, E1 = e1 + pad, N0 = n0 - pad, N1 = n1 + pad, out = [];
  for (const i of S.order) { const E = S.cx[i], N = S.cy[i]; if (E >= E0 && E <= E1 && N >= N0 && N <= N1) out.push(i); }
  return out;
}
const SEA = '#132b44';
// world content (terrain, rivers, roads, borders, objects) for the current S.cam / S.W / S.H into ctx
function renderBase() {
  const H = S.hex.cols, sc = S.cam.scale, R = S.meta.R, rad = R * sc + 0.5;
  S.rad = rad;
  const vis = visHexes(4.5);
  S.vis = vis;
  const terrainMode = S.lens === 'terrain';
  // soft halo around the country
  for (const [f, a] of [[3.2, 0.05], [2.4, 0.07], [1.7, 0.09]]) { ctx.fillStyle = `rgba(150,190,215,${a})`; ctx.beginPath();
    for (const i of vis) if (S.edgeHex[i]) { const [x, y] = w2s(S.cx[i], S.cy[i]); ctx.moveTo(x + rad * f, y); ctx.arc(x, y, rad * f, 0, 6.3); }
    ctx.fill(); }
  // fills
  for (const i of vis) { const [x, y] = w2s(S.cx[i], S.cy[i]); ctx.beginPath(); hexPathAt(x, y, rad + 0.7); ctx.fillStyle = hexFill(i); ctx.fill(); }
  if (terrainMode && rad >= 3) {
    // painted ground textures
    for (const i of vis) {
      const t = H.t[i], im = H.imp[i], v = S.hh[i]; const [x, y] = w2s(S.cx[i], S.cy[i]);
      let s = null, a = 1;
      if (t === 5) s = ART.glacier[v % 4];
      else if (t === 3) s = ART.snow[v % 4];
      else if (t === 4) { if (rad > 6) s = ART.waves[v % 4]; }
      else if (im === 1) { s = ART.farm[v % 6]; a = 0.92; }
      else if (im === 3) s = ART.vine[v % 4];
      else if (im === 4) { s = ART.orchard[v % 4]; a = 0.85; }
      else if (im === 2 && rad > 5) { s = ART.pasture[v % 4]; a = 0.8; }
      else if (t === 1 && H.feat[i] !== 1) { s = ART.farm[(v >> 3) % 6]; a = 0.45; }
      if (s) { ctx.globalAlpha = a; ART.blit(ctx, s, x, y, rad); ctx.globalAlpha = 1; }
    }
    // paper grain
    if (!S.paperPat) S.paperPat = ctx.createPattern(ART.PAPER, 'repeat');
    const [ox, oy] = w2s(S.meta.E0, S.meta.N0); S.paperPat.setTransform(new DOMMatrix([1, 0, 0, 1, ox % 256, oy % 256]));
    ctx.save(); ctx.globalCompositeOperation = 'overlay'; ctx.globalAlpha = 0.28; ctx.fillStyle = S.paperPat;
    ctx.fillRect(0, 0, S.W, S.H); ctx.restore();
  }
  // hex grid
  if (terrainMode ? rad > 22 : rad > 6) {
    ctx.strokeStyle = terrainMode ? 'rgba(255,250,225,.06)' : 'rgba(0,0,0,.14)'; ctx.lineWidth = 1;
    ctx.beginPath(); for (const i of vis) { const [x, y] = w2s(S.cx[i], S.cy[i]); hexPathAt(x, y, rad - 0.5); } ctx.stroke();
  }
  if (S.tg.rivers) {
    const lst = S.lines.rivers.filter(l => (l.w || 1) >= (sc < 0.004 ? 3 : sc < 0.008 ? 2 : 1));
    const wf = w => Math.max(0.8, (w || 1) * Math.max(0.5, Math.min(2.4, sc * 190)));
    drawLines(lst, 'rgba(20,55,90,.55)', w => wf(w) + 1.6, 1);
    drawLines(lst, '#4f98d8', wf, 1);
  }
  if (S.tg.roads) { drawLines(S.lines.roads, 'rgba(70,50,25,.6)', () => Math.max(2, Math.min(5, sc * 900)), 1); drawLines(S.lines.roads, '#ecd59a', () => Math.max(1, Math.min(3, sc * 600)), 1); }
  if (S.tg.rail && rad > 5) {
    drawLines(S.lines.rail, 'rgba(60,45,25,.55)', () => Math.max(1.5, Math.min(4, sc * 700)), 0.9);
    drawLines(S.lines.rail, '#d8c597', () => Math.max(1, Math.min(2.6, sc * 450)), 0.95);
    if (rad > 12) drawLines(S.lines.rail, '#5b4a30', () => 1, 0.8, [1.5, 3.5]);
  }
  if (S.tg.borders) drawBorders(rad);
  // standing objects, back to front
  if (terrainMode) drawObjects(vis, rad);
  else if (S.tg.cities) for (const i of vis) { const c = S.cityHex.get(i); if (c && rad > 6) { const l = townLevel(c.pop); if (l) { const [x, y] = w2s(S.cx[i], S.cy[i]); ctx.globalAlpha = 0.85; ART.blit(ctx, ART.town[l - 1][S.hh[i] % 3], x, y, rad); ctx.globalAlpha = 1; } } }
}
// labels, banners, wonders: depend on the viewport (collision avoidance), drawn once the camera settles
function renderLabels() {
  if (!S.hex) return;
  const rad = S.meta.R * S.cam.scale + 0.5, terrainMode = S.lens === 'terrain';
  S.rad = rad; const vis = visHexes(3); S.vis = vis;
  ctx = topCtx; ctx.clearRect(0, 0, S.W, S.H);
  if (rad < 16 && S.tg.borders) drawCantonNames(rad);
  if (S.tg.yields && rad > 16) for (const i of vis) drawYields(i, rad);
  if (S.tg.res && rad > 14 && terrainMode) for (const i of vis) drawResource(i, rad);
  if (S.tg.wonders) drawWonders(rad);
  if (S.tg.cities) drawCities(rad);
  ctx = mainCtx;
  S.miniDirty = true;
}

function drawObjects(vis, rad) {
  const H = S.hex.cols;
  for (const i of vis) {
    const t = H.t[i], v = S.hh[i], f = H.feat[i], im = H.imp[i], e = H.elev[i]; const [x, y] = w2s(S.cx[i], S.cy[i]);
    const city = S.tg.cities ? S.cityHex.get(i) : null, lvl = city ? townLevel(city.pop) : 0;
    if (t === 6) { ART.blit(ctx, ART.mtn[e > 2300 ? 1 : 0][e > 3000 ? 1 : 0][v % 4], x, y, rad, 1.3); continue; }
    if (t === 4 || t === 5) continue;
    if (lvl && rad > 3.5) { ART.blit(ctx, ART.town[lvl - 1][v % 3], x, y, rad); continue; }
    if (f === 1) { ART.blit(ctx, ART.forest[e > 1100 ? 0 : e < 650 ? 1 : 2][v % 4], x, y, rad, 1.08); continue; }
    if (S.tg.improv && rad > 4) {
      if (im === 7) { ART.blit(ctx, ART.town[(H.urban[i] || 0) > 0.45 ? 1 : 0][v % 3], x, y, rad); continue; }
      if (im === 8) { ART.blit(ctx, ART.industry[v % 3], x, y, rad); continue; }
      if (im === 5) ART.blit(ctx, ART.quarry[0], x, y, rad);
      if (im === 6 && rad > 7) ART.blit(ctx, ART.alp[v % 4], x, y, rad);
    }
    if (H.hill[i]) { ART.blit(ctx, ART.hills[v % 4], x, y, rad); continue; }
    if (f === 2) { ART.blit(ctx, ART.marsh[v % 2], x, y, rad); continue; }
    if (rad > 7) { if (t === 0 && im !== 1) ART.blit(ctx, ART.tufts[v % 4], x, y, rad); else if (t === 2) ART.blit(ctx, ART.shrubs[v % 4], x, y, rad); }
  }
}

function drawLines(list, col, widthFn, alpha, dash) {
  if (!list) return;
  ctx.save(); ctx.globalAlpha = alpha; ctx.strokeStyle = col; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
  if (dash) ctx.setLineDash(dash);
  const [e0, n1] = s2w(-50, -50), [e1, n0] = s2w(S.W + 50, S.H + 50);
  for (const ln of list) {
    const b = ln.b; if (b && (b[2] < e0 || b[0] > e1 || b[3] < n0 || b[1] > n1)) continue;
    ctx.lineWidth = widthFn(ln.w);
    ctx.beginPath(); const p = ln.p;
    for (let k = 0; k < p.length; k += 2) { const [x, y] = w2s(p[k], p[k + 1]); k ? ctx.lineTo(x, y) : ctx.moveTo(x, y); }
    ctx.stroke();
  }
  ctx.restore();
}

function drawBorders(rad) {
  const H = S.hex.cols;
  ctx.lineCap = 'round';
  const band = [], line = [], nat = [], muni = [];
  for (const i of S.vis) {
    const [x, y] = w2s(S.cx[i], S.cy[i]);
    const ca = S.bc[i];
    for (let d = 0; d < 6; d++) {
      const j = S.nb[i * 6 + d]; const [k0, k1] = EDGE[d];
      if (j < 0) nat.push([x, y, k0, k1]);
      if (j >= 0 && S.bc[j] !== ca) { band.push([x, y, k0, k1, ca]); line.push([x, y, k0, k1, ca]); }
      else if (rad > 18 && H.muni[j] !== H.muni[i]) muni.push([x, y, k0, k1]);
    }
  }
  const seg = (arr, r, style, width, dash) => {
    const by = new Map(); for (const s of arr) { const k = style(s); if (!by.has(k)) by.set(k, []); by.get(k).push(s); }
    for (const [col, ss] of by) { ctx.strokeStyle = col; ctx.lineWidth = width; ctx.setLineDash(dash || []); ctx.beginPath();
      for (const [x, y, k0, k1] of ss) { const c = corners(x, y, r); ctx.moveTo(c[k0][0], c[k0][1]); ctx.lineTo(c[k1][0], c[k1][1]); } ctx.stroke(); }
    ctx.setLineDash([]);
  };
  const civCol = ca => S.cantonBy.get(S.cantonCodes[ca])?.color || '#fff';
  // canton borders: one neutral, light dashed line (canton colours live on the city banners)
  seg(line, rad, () => 'rgba(20,16,10,.22)', rad > 10 ? 2.2 : 1.4, rad > 10 ? [5, 4] : [3, 3]);
  seg(line, rad, () => 'rgba(255,248,225,.5)', rad > 10 ? 1.1 : 0.7, rad > 10 ? [5, 4] : [3, 3]);
  seg(muni, rad, () => 'rgba(255,250,230,.25)', 1, [2, 3]);
  // no national border line: the coastline of hexes against the sea already reads as the outline
}
function outlineMuni(bfs, rad, light) {
  const H = S.hex.cols, p = new Path2D();
  for (const i of S.muniHexes.get(bfs)) {
    const [x, y] = w2s(S.cx[i], S.cy[i]); const c = corners(x, y, rad);
    for (let d = 0; d < 6; d++) { const j = S.nb[i * 6 + d]; if (j >= 0 && H.muni[j] === bfs) continue; const [k0, k1] = EDGE[d]; p.moveTo(c[k0][0], c[k0][1]); p.lineTo(c[k1][0], c[k1][1]); }
  }
  ctx.save(); ctx.lineJoin = ctx.lineCap = 'round';
  if (light) { ctx.fillStyle = 'rgba(255,255,255,.13)'; ctx.fill(p); }
  ctx.strokeStyle = 'rgba(10,12,16,.4)'; ctx.lineWidth = light ? 3.5 : 4.5; ctx.stroke(p);
  ctx.strokeStyle = light ? 'rgba(255,255,255,.92)' : '#fff'; ctx.lineWidth = light ? 2 : 2.4; ctx.stroke(p); ctx.restore();
}
function drawCantonNames(rad) {
  if (rad < 2.5) return;
  const fs = Math.max(12, Math.min(26, rad * 2.3));
  ctx.save(); ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.font = `small-caps 600 ${fs}px Georgia, 'Times New Roman', serif`; ctx.letterSpacing = `${Math.round(fs * 0.35)}px`;
  for (const c of S.cantons) {
    if (!c.E) continue; const [x, y] = w2s(c.lblE ?? c.E, c.lblN ?? c.N);
    if (x < -100 || y < -30 || x > S.W + 100 || y > S.H + 30) continue;
    const txt = (rad < 6 ? c.canton : c.name).toUpperCase();
    ctx.lineWidth = 4; ctx.lineJoin = 'round'; ctx.strokeStyle = 'rgba(255,246,220,.5)'; ctx.strokeText(txt, x, y);
    ctx.fillStyle = 'rgba(45,30,14,.78)'; ctx.fillText(txt, x, y);
  }
  ctx.restore();
}
function drawYields(i, rad) {
  const H = S.hex.cols; const [x, y] = w2s(S.cx[i], S.cy[i]);
  const ys = ['food', 'prod', 'gold', 'sci', 'cult', 'faith'].map(k => [k, H[k][i]]).filter(([, v]) => v > 0);
  const n = ys.length; if (!n) return;
  const s = Math.min(9, rad * 0.2); let k = 0;
  ctx.font = `bold ${Math.round(s * 1.3)}px sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  for (const [key, v] of ys) {
    const ox = x + (k - (n - 1) / 2) * s * 2.3, oy = y + rad * 0.45;
    ctx.fillStyle = 'rgba(0,0,0,.5)'; ctx.beginPath(); ctx.arc(ox + 1, oy + 1, s, 0, 7); ctx.fill();
    ctx.fillStyle = YCOL[key]; ctx.beginPath(); ctx.arc(ox, oy, s, 0, 7); ctx.fill();
    ctx.fillStyle = '#111'; ctx.fillText(v, ox, oy + 0.5); k++;
  }
}
function drawResource(i, rad) {
  const H = S.hex.cols; const r = H.res[i]; if (r < 0 || r === undefined || r === null) return;
  const [x, y] = w2s(S.cx[i], S.cy[i]);
  const s = Math.min(11, rad * 0.19), cx = x + rad * .5, cy = y - rad * .42;
  ctx.fillStyle = 'rgba(0,0,0,.35)'; ctx.beginPath(); ctx.arc(cx + 1, cy + 1.5, s, 0, 7); ctx.fill();
  const g = ctx.createRadialGradient(cx - s * .3, cy - s * .3, 1, cx, cy, s); g.addColorStop(0, '#2b3d52'); g.addColorStop(1, '#121c28');
  ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, s, 0, 7); ctx.fill();
  ctx.strokeStyle = '#d9bd72'; ctx.lineWidth = 1.5; ctx.stroke();
  ctx.font = `${Math.round(s * 1.1)}px serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(RES[r].ico, cx, cy + 1);
}
function drawWonders(rad) {
  S.wonderPts = [];
  const minRank = rad > 14 ? 999 : rad > 7 ? 30 : 14;
  for (const w of S.wonders) {
    if (w.rank > minRank) continue;
    const [x, y] = w2s(w.E, w.N); if (x < -30 || y < -30 || x > S.W + 30 || y > S.H + 30) continue;
    const s = Math.max(9, Math.min(17, rad * 0.5));
    S.wonderPts.push([w, x, y, s + 2]);
    ctx.save(); ctx.translate(x, y);
    ctx.fillStyle = 'rgba(0,0,0,.4)'; ctx.beginPath(); ctx.arc(1.5, 2, s + 2, 0, 7); ctx.fill();
    const ring = ctx.createLinearGradient(0, -s, 0, s); ring.addColorStop(0, '#f6e3a4'); ring.addColorStop(1, '#a37b2c');
    ctx.fillStyle = ring; ctx.beginPath(); ctx.arc(0, 0, s + 2, 0, 7); ctx.fill();
    const inner = ctx.createRadialGradient(-s * .3, -s * .3, 1, 0, 0, s); inner.addColorStop(0, w.kind === 'natural' ? '#2f6e53' : '#6e4d1e'); inner.addColorStop(1, w.kind === 'natural' ? '#173a2b' : '#3a2810');
    ctx.fillStyle = inner; ctx.beginPath(); ctx.arc(0, 0, s, 0, 7); ctx.fill();
    ctx.font = `${Math.round(s * 1.05)}px serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(w.icon || '★', 0, 1);
    if (rad > 10) {
      ctx.font = 'small-caps 600 11px Georgia, serif'; ctx.letterSpacing = '0.5px';
      const tw = ctx.measureText(w.name).width + 12;
      ctx.fillStyle = 'rgba(14,20,30,.82)'; roundRect(-tw / 2, s + 4, tw, 15, 3); ctx.fill();
      ctx.strokeStyle = 'rgba(217,189,114,.6)'; ctx.lineWidth = 1; ctx.stroke();
      ctx.fillStyle = '#f2e3b3'; ctx.fillText(w.name, 0, s + 12); ctx.letterSpacing = '0px';
    }
    ctx.restore();
  }
}
function citySize(pop) { return Math.max(1, Math.round(3 * Math.log10(Math.max(pop, 100) / 100))); }
function popShort(p) { return p >= 1e6 ? (p / 1e6).toFixed(1) + 'M' : p >= 1e4 ? Math.round(p / 1e3) + 'k' : p >= 1e3 ? (p / 1e3).toFixed(1) + 'k' : String(Math.round(p)); }
function lighten(hex, a) { return shade(hex.startsWith('#') ? hex : rgb2hex(hex), a); }
function drawCities(rad) {
  const placed = []; S.cityBoxes = [];
  const area = S.W * S.H, maxN = rad > 40 ? area / 15000 : rad > 25 ? area / 24000 : rad > 12 ? area / 30000 : rad > 8 ? 34 : rad > 5.5 ? 26 : 18;
  const minPop = rad > 40 ? 0 : rad > 25 ? 1500 : rad > 12 ? 4000 : 6000;
  const showY = rad > 28;
  let n = 0;
  for (const m of S.cities) {
    if (n >= maxN) break;
    if (m.pop < minPop && !m.capital) continue;
    const [x, y0] = w2s(m.E, m.N); if (x < -120 || y0 < -40 || x > S.W + 120 || y0 > S.H + 40) continue;
    const big = m.pop >= 20000 || rad > 20;
    const fs = big ? 13 : 12, H = big ? 22 : 19;
    ctx.font = `small-caps 600 ${fs}px Georgia, serif`; ctx.letterSpacing = '0.6px';
    const nameW = ctx.measureText(m.name).width;
    ctx.font = `bold ${fs - 2}px Inter, system-ui, sans-serif`; ctx.letterSpacing = '0px';
    const ptxt = popShort(m.pop), pW = ctx.measureText(ptxt).width + 12;
    const iconW = H - 4, W = pW + nameW + iconW + 18;
    const y = y0 - H - 10 - Math.min(10, rad * 0.25);
    const yl = showY && m.pop >= 15000 && m.yields;
    const box = [x - W / 2, y, x + W / 2, y + H + (yl ? 17 : 0)];
    if (placed.some(b => !(box[2] < b[0] - 10 || box[0] > b[2] + 10 || box[3] < b[1] - 8 || box[1] > b[3] + 8))) continue;
    placed.push(box); n++; S.cityBoxes.push([...box, m, x, y0]);
    const civ = S.cantonBy.get(m.canton) || { color: '#888', color2: '#fff' };
    const bx = box[0];
    // pointer
    ctx.fillStyle = 'rgba(16,24,36,.92)'; ctx.beginPath(); ctx.moveTo(x - 5, y + H - 1); ctx.lineTo(x + 5, y + H - 1); ctx.lineTo(x, y + H + 6); ctx.closePath(); ctx.fill();
    // plate
    ctx.save(); ctx.shadowColor = 'rgba(0,0,0,.55)'; ctx.shadowBlur = 6; ctx.shadowOffsetY = 2;
    const pg = ctx.createLinearGradient(0, y, 0, y + H); pg.addColorStop(0, '#26374f'); pg.addColorStop(1, '#111b2a');
    ctx.fillStyle = pg; roundRect(bx, y, W, H, 4); ctx.fill(); ctx.restore();
    ctx.strokeStyle = 'rgba(226,204,150,.55)'; ctx.lineWidth = 1; roundRect(bx + 0.5, y + 0.5, W - 1, H - 1, 4); ctx.stroke();
    // population pill in civ colour
    const cg = ctx.createLinearGradient(0, y, 0, y + H); cg.addColorStop(0, lighten(civ.color, 0.25)); cg.addColorStop(1, lighten(civ.color, -0.2));
    ctx.fillStyle = cg; roundRect(bx + 2, y + 2, pW + 4, H - 4, 3); ctx.fill();
    ctx.beginPath(); ctx.moveTo(bx + pW + 6, y + 2); ctx.lineTo(bx + pW + 11, y + H / 2); ctx.lineTo(bx + pW + 6, y + H - 2); ctx.closePath(); ctx.fill();
    ctx.fillStyle = '#fff'; ctx.textBaseline = 'middle'; ctx.textAlign = 'center'; ctx.font = `bold ${fs - 2}px Inter, system-ui, sans-serif`;
    ctx.shadowColor = 'rgba(0,0,0,.6)'; ctx.shadowBlur = 2; ctx.fillText(ptxt, bx + 4 + pW / 2, y + H / 2 + 0.5); ctx.shadowBlur = 0;
    // name
    ctx.font = `small-caps 600 ${fs}px Georgia, serif`; ctx.letterSpacing = '0.6px'; ctx.fillStyle = '#f3ead2'; ctx.textAlign = 'left';
    ctx.fillText(m.name, bx + pW + 15, y + H / 2 + 0.5); ctx.letterSpacing = '0px';
    // emblem: capital star or the defining district
    const ix = bx + W - iconW / 2 - 3, iy = y + H / 2, ir = iconW / 2 - 1;
    ctx.fillStyle = '#0c131d'; ctx.beginPath(); ctx.arc(ix, iy, ir, 0, 7); ctx.fill(); ctx.strokeStyle = 'rgba(226,204,150,.7)'; ctx.lineWidth = 1; ctx.stroke();
    ctx.textAlign = 'center';
    if (m.capital) { ctx.fillStyle = '#f2d98d'; ctx.font = `${Math.round(ir * 1.5)}px serif`; ctx.fillText(m.capital === 'federal' ? '★' : '✦', ix, iy + 1); }
    else { ctx.font = `${Math.round(ir * 1.25)}px serif`; ctx.fillText(m.districts?.[0]?.icon || '🏠', ix, iy + 1); }
    if (yl) {
      const ks = ['food', 'prod', 'gold', 'sci', 'cult'], ic = ['🌾', '⚙️', '💰', '🧪', '🎭'];
      ctx.font = 'bold 10px Inter, system-ui, sans-serif';
      const parts = ks.map((k, j) => [ic[j], String(m.yields[k] ?? 0), YCOL[k]]);
      const pw = parts.reduce((a, p) => a + ctx.measureText(p[1]).width + 19, 0) + 6;
      const yx = x - pw / 2, yy = y + H + 1;
      ctx.fillStyle = 'rgba(10,16,26,.86)'; roundRect(yx, yy, pw, 15, 3); ctx.fill(); ctx.strokeStyle = 'rgba(226,204,150,.3)'; ctx.stroke();
      let cx = yx + 5; ctx.textAlign = 'left';
      for (const [e, v, col] of parts) { ctx.font = '9px serif'; ctx.fillText(e, cx, yy + 8); cx += 12; ctx.font = 'bold 10px Inter, system-ui, sans-serif'; ctx.fillStyle = col; ctx.fillText(v, cx, yy + 8); cx += ctx.measureText(v).width + 7; ctx.fillStyle = '#fff'; }
    }
  }
}

function drawHover(rad) {
  const hm = S.hoverMuni ?? (S.hover >= 0 ? S.hex.cols.muni[S.hover] : null);
  const muniHover = hm && S.muniHexes.has(hm);
  if (muniHover && hm !== S.selMuni) outlineMuni(hm, rad, true);
  for (const [i, col, w] of [[muniHover ? -1 : S.hover, 'rgba(255,255,255,.9)', 2], [S.selected, '#f2d98d', 3]]) {
    if (i < 0) continue; const [x, y] = w2s(S.cx[i], S.cy[i]); const c = corners(x, y, rad - 1);
    ctx.beginPath(); ctx.moveTo(c[0][0], c[0][1]); for (let k = 1; k < 6; k++) ctx.lineTo(c[k][0], c[k][1]); ctx.closePath();
    ctx.strokeStyle = col; ctx.lineWidth = w; ctx.stroke();
  }
  if (S.selMuni && S.muniHexes.has(S.selMuni)) outlineMuni(S.selMuni, rad);
}

function roundRect(x, y, w, h, r) { ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r); ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath(); }

// ---------- interaction ----------
let drag = null;
cv.addEventListener('mousedown', e => { drag = { x: e.clientX, y: e.clientY, E: S.cam.E, N: S.cam.N, moved: false, lx: e.clientX, ly: e.clientY, lt: performance.now(), vx: 0, vy: 0 }; S.inertia = null; S.zoomTo = null; cv.classList.add('dragging'); });
window.addEventListener('mouseup', e => {
  cv.classList.remove('dragging');
  if (drag && !drag.moved && e.target === cv) clickAt(e.clientX, e.clientY);
  if (drag && drag.moved && performance.now() - drag.lt < 80 && Math.hypot(drag.vx, drag.vy) > 0.05) S.inertia = { vx: drag.vx, vy: drag.vy };
  drag = null;
});
cv.addEventListener('mousemove', e => {
  if (drag) {
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
    const now = performance.now(), dt = Math.max(1, now - drag.lt);
    drag.vx = 0.6 * drag.vx + 0.4 * (e.clientX - drag.lx) / dt; drag.vy = 0.6 * drag.vy + 0.4 * (e.clientY - drag.ly) / dt;
    drag.lx = e.clientX; drag.ly = e.clientY; drag.lt = now;
    S.cam.E = drag.E - dx / S.cam.scale; S.cam.N = drag.N + dy / S.cam.scale; hideTip(); draw(); return;
  }
  const [E, N] = s2w(e.offsetX, e.offsetY); const i = worldToHex(E, N);
  const nt = nearestThing(e.offsetX, e.offsetY);
  cv.style.cursor = nt ? 'pointer' : ''; S.hoverMuni = nt?.city ? nt.city.bfs_nr : null;
  if (i !== S.hover) S.hover = i;
  showTip(i, e.clientX, e.clientY, E, N);
});
cv.addEventListener('mouseleave', () => { S.hover = -1; S.hoverMuni = null; hideTip(); });
cv.addEventListener('wheel', e => {
  e.preventDefault();
  // Firefox reports wheel steps in lines (deltaMode 1) or pages (2), Chromium in pixels
  const dy = e.deltaY * (e.deltaMode === 1 ? 33 : e.deltaMode === 2 ? 800 : 1);
  const f = Math.exp(-Math.max(-300, Math.min(300, dy)) * (e.ctrlKey ? 0.006 : 0.0015));
  const cur = S.zoomTo ? S.zoomTo.target : S.cam.scale;
  S.zoomTo = { target: Math.max(0.0007, Math.min(0.06, cur * f)), x: e.offsetX, y: e.offsetY };
  S.inertia = null;
}, { passive: false });
// touch: one finger pans (with inertia), two fingers pinch-zoom around their midpoint, tap opens, double-tap zooms in
let pinch = null, tapT = null, lastTap = null;
const tpts = e => [...e.touches].map(t => [t.clientX, t.clientY]);
function startPinch(p) {
  const mx = (p[0][0] + p[1][0]) / 2, my = (p[0][1] + p[1][1]) / 2, [E, N] = s2w(mx, my);
  pinch = { d: Math.max(10, Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1])), s: S.cam.scale, E, N }; drag = null;
}
function startDrag(x, y, moved) { drag = { x, y, E: S.cam.E, N: S.cam.N, moved, lx: x, ly: y, lt: performance.now(), vx: 0, vy: 0 }; }
cv.addEventListener('touchstart', e => {
  e.preventDefault(); S.inertia = null; S.zoomTo = null; hideTip(); document.body.classList.remove('menu-open');
  const p = tpts(e);
  if (p.length === 1) startDrag(p[0][0], p[0][1], false);
  else if (p.length >= 2) { clearTimeout(tapT); tapT = null; startPinch(p); }
}, { passive: false });
cv.addEventListener('touchmove', e => {
  e.preventDefault();
  const p = tpts(e);
  if (pinch && p.length >= 2) {
    const d = Math.hypot(p[0][0] - p[1][0], p[0][1] - p[1][1]), mx = (p[0][0] + p[1][0]) / 2, my = (p[0][1] + p[1][1]) / 2;
    const sc = S.cam.scale = Math.max(0.0007, Math.min(0.06, pinch.s * d / pinch.d));
    S.cam.E = pinch.E - (mx - S.W / 2) / sc; S.cam.N = pinch.N + (my - S.H / 2) / sc; draw();
  } else if (drag && p.length === 1) {
    const [x, y] = p[0], dx = x - drag.x, dy = y - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 8) drag.moved = true;
    const now = performance.now(), dt = Math.max(1, now - drag.lt);
    drag.vx = 0.6 * drag.vx + 0.4 * (x - drag.lx) / dt; drag.vy = 0.6 * drag.vy + 0.4 * (y - drag.ly) / dt;
    drag.lx = x; drag.ly = y; drag.lt = now;
    S.cam.E = drag.E - dx / S.cam.scale; S.cam.N = drag.N + dy / S.cam.scale; draw();
  }
}, { passive: false });
cv.addEventListener('touchend', e => {
  e.preventDefault();
  const p = tpts(e);
  if (pinch) { pinch = null; if (p.length === 1) startDrag(p[0][0], p[0][1], true); return; }   // lifting one finger keeps panning, never taps
  if (!drag || p.length) return;
  const d = drag; drag = null;
  if (d.moved) { if (performance.now() - d.lt < 80 && Math.hypot(d.vx, d.vy) > 0.05) S.inertia = { vx: d.vx, vy: d.vy }; return; }
  const now = performance.now();
  if (lastTap && now - lastTap.t < 300 && Math.hypot(d.x - lastTap.x, d.y - lastTap.y) < 30) {
    clearTimeout(tapT); tapT = null; lastTap = null;
    S.zoomTo = { target: Math.min(0.06, S.cam.scale * 2.2), x: d.x, y: d.y }; return;
  }
  lastTap = { t: now, x: d.x, y: d.y };
  clearTimeout(tapT); tapT = setTimeout(() => { tapT = null; clickAt(d.x, d.y); }, 260);
}, { passive: false });
cv.addEventListener('touchcancel', () => { drag = null; pinch = null; });

function nearestThing(x, y) {
  // cities / wonders under cursor take precedence
  // banners first (they sit on top), then wonder medallions that are actually drawn, then city markers
  for (const b of S.cityBoxes || []) if (x >= b[0] - 2 && x <= b[2] + 2 && y >= b[1] - 2 && y <= b[3] + 8) return { city: b[4] };
  for (const [w, wx, wy, r] of S.wonderPts || []) if (Math.hypot(wx - x, wy - y) < r + 3) return { wonder: w };
  for (const b of S.cityBoxes || []) if (Math.hypot(b[5] - x, b[6] - y) < 8) return { city: b[4] };
  return null;
}
function clickAt(x, y) {
  const near = nearestThing(x, y);
  if (near?.wonder) { openWonder(near.wonder); return; }
  if (near?.city) { openCity(near.city.bfs_nr); return; }
  const [E, N] = s2w(x, y); const i = worldToHex(E, N);
  // a click inside a municipality opens its city view; hex details stay in the hover tooltip
  const m = i >= 0 ? S.hex.cols.muni[i] : null;
  if (m && S.muniBy.has(m)) { S.selected = -1; $('#tile-panel').classList.add('hidden'); openCity(m); return; }
  S.selected = i; draw();
  if (i >= 0) showTilePanel(i);
}

function hideTip() { $('#tooltip').style.display = 'none'; }
function showTip(i, cx, cy) {
  const tt = $('#tooltip');
  if (i < 0) { hideTip(); return; }
  const H = S.hex.cols, m = S.muniBy.get(H.muni[i]);
  const L = S.lensObj; let lensLine = '';
  if (L && L.key !== 'terrain') {
    const v = H[L.key]?.[i];
    lensLine = `<div><b>${esc(L.name)}:</b> ${L.type === 'cat' ? esc(L.catMap.get(v)?.label ?? '—') : fmt(v, L.unit)}</div>`;
  }
  const terr = TERRAIN[H.t[i]].name + (H.hill[i] && H.t[i] !== 6 ? ', Hügel' : '') + (H.feat[i] ? ', ' + FEATURE[H.feat[i]] : '');
  const res = H.res[i] >= 0 ? ` · ${RES[H.res[i]].ico} ${RES[H.res[i]].name}` : '';
  tt.innerHTML = `<div class="tt-title">${esc(m?.name ?? '—')} <span class="tt-sub">${esc(m?.canton ?? '')}</span></div>
    <div class="tt-sub">${terr}${res} · ${fmt(H.elev[i], 'm')}</div>${lensLine}
    <div>${['food', 'prod', 'gold', 'sci', 'cult', 'faith'].map(k => `${ICON[k]}${H[k][i]}`).join(' ')}</div>
    <div class="tt-sub">👥 ${fmt(H.pop[i])} Einwohner · 💼 ${fmt(H.jobs[i])} Arbeitsplätze auf diesem Feld</div>`;
  tt.style.display = 'block';
  tt.style.left = Math.min(cx + 16, window.innerWidth - 330) + 'px'; tt.style.top = Math.min(cy + 16, window.innerHeight - 140) + 'px';
}

function flyTo(E, N, scale) {
  const c = S.cam, s0 = { ...c }, s1 = { E, N, scale: scale ?? Math.max(c.scale, 0.012) }; const t0 = performance.now();
  const step = t => { const f = Math.min(1, (t - t0) / 700), e = f < .5 ? 2 * f * f : 1 - Math.pow(-2 * f + 2, 2) / 2;
    c.E = s0.E + (s1.E - s0.E) * e; c.N = s0.N + (s1.N - s0.N) * e; c.scale = Math.exp(Math.log(s0.scale) + (Math.log(s1.scale) - Math.log(s0.scale)) * e); S.dirty = true; if (f < 1) requestAnimationFrame(step); };
  S.zoomTo = null; S.inertia = null;
  requestAnimationFrame(step);
}

// ---------- tile panel ----------
function showTilePanel(i) {
  const H = S.hex.cols, m = S.muniBy.get(H.muni[i]); const p = $('#tile-panel'); p.classList.remove('hidden');
  const civ = S.cantonBy.get(m?.canton);
  const terr = TERRAIN[H.t[i]].name + (H.hill[i] && H.t[i] !== 6 ? ' (Hügel)' : '') + (H.feat[i] ? ' · ' + FEATURE[H.feat[i]] : '');
  const lc = H.lc?.[i];
  const why = S.hex.why?.[i] || '';
  p.innerHTML = `<div class="panel-title">${terr}</div>
    <div class="sub">Feld ${H.q[i]},${H.r[i]} · ${fmt(H.elev[i], 'm')} ü. M. · ${(S.meta.hex_km2).toFixed(1)} km²</div>
    <div class="yrow">${['food', 'prod', 'gold', 'sci', 'cult', 'faith'].map(k => `<span class="ychip" style="color:${YCOL[k]}">${ICON[k]} ${H[k][i]}</span>`).join('')}</div>
    ${H.res[i] >= 0 ? `<div>Ressource: ${RES[H.res[i]].ico} <b>${RES[H.res[i]].name}</b></div>` : ''}
    ${H.imp[i] ? `<div>Modernisierung: <b>${IMPROV[H.imp[i]]}</b></div>` : ''}
    ${why ? `<div class="why" style="margin-top:6px">${esc(why)}</div>` : ''}
    <h3 style="color:var(--gold);margin:10px 0 4px">Bodenbedeckung</h3>
    ${landCoverBars(i)}
    <div class="kv" style="margin-top:8px">
      <div>Einwohner</div><div>${fmt(H.pop[i])}</div><div>Arbeitsplätze</div><div>${fmt(H.jobs[i])}</div>
      ${S.lenses.filter(L => L.type === 'num' && L.tile !== false && H[L.key]).slice(0, 40).map(L => `<div>${esc(L.name)}</div><div>${fmt(H[L.key][i], L.unit)}</div>`).join('')}
    </div>
    ${m ? `<div style="margin-top:10px"><button id="open-city">🏛 ${esc(m.name)} öffnen (${esc(civ?.name ?? m.canton)})</button></div>` : ''}`;
  if (m) $('#open-city').onclick = () => openCity(m.bfs_nr);
}
function landCoverBars(i) {
  const lc = S.hex.cols.lcmix?.[i]; if (!lc) return '';
  const names = S.hex.lc_names; const cols = S.hex.lc_colors;
  return lc.map((v, k) => v > 0.01 ? `<div class="bar-row" style="grid-template-columns:110px 1fr 40px"><span>${names[k]}</span><div class="bar-bg"><div class="bar-fg" style="width:${v * 100}%;background:${cols[k]}"></div></div><span>${Math.round(v * 100)}%</span></div>` : '').join('');
}

// ---------- lenses UI ----------
function buildLensUI() {
  const all = [{ key: 'terrain', name: 'Gelände', group: 'Karte', type: 'terrain', desc: 'Gelände im Civ-Stil, abgeleitet aus den Höhendaten swissALTIregio und der Arealstatistik des BFS (4,1 Mio. Stichprobenpunkte).' }, ...S.lenses];
  S.allLenses = all;
  for (const L of all) if (L.type === 'cat') L.catMap = new Map(L.cats.map(c => [c.v, c]));
  const groups = [...new Set(all.map(L => L.group))];
  S.openGroups ||= new Set(groups.filter(g => !/^(Popular votes|Volksabstimmungen|Explorer)$/i.test(g)));
  $('#lens-list').innerHTML = groups.map(g => `<div class="lens-group" data-g="${esc(g)}">${S.openGroups.has(g) ? '▾' : '▸'} ${esc(g)} <span class="sub">(${all.filter(L => L.group === g).length})</span></div><div class="lens-items" ${S.openGroups.has(g) ? '' : 'style="display:none"'}>` + all.filter(L => L.group === g).map(L => `<button class="lens${L.key === S.lens ? ' active' : ''}" data-k="${L.key}" title="${esc(L.desc || '')}">${esc(L.icon ? L.icon + ' ' : '')}${esc(L.name)}</button>`).join('') + '</div>').join('');
  $$('.lens').forEach(b => b.onclick = () => setLens(b.dataset.k));
  $$('.lens-group').forEach(h => h.onclick = () => { const g = h.dataset.g; if (S.openGroups.has(g)) S.openGroups.delete(g); else S.openGroups.add(g); buildLensUI(); });
}
function setLens(k) {
  S.lens = k; S.lensObj = S.allLenses.find(L => L.key === k); document.body.classList.toggle('lens-terrain', k === 'terrain');
  $$('.lens').forEach(b => b.classList.toggle('active', b.dataset.k === k));
  if (matchMedia('(max-width: 760px)').matches) $('#lenses').classList.add('hidden');   // the list covers the map on phones
  renderLegend(); invalidate(); if ($('#dock').innerHTML) buildDock();
  const url = new URL(location); url.searchParams.set('lens', k); history.replaceState(null, '', url);
}
function renderLegend() {
  const L = S.lensObj, el = $('#legend');
  if (!L || L.key === 'terrain') {
    el.innerHTML = `<div class="ltitle">Gelände</div><div class="cats">${TERRAIN.map(t => `<span class="cat"><span class="sw" style="background:${t.col}"></span>${t.name}</span>`).join('')}
      <span class="cat">🌲 Wald</span><span class="cat">⛰ Hügel (schattiert)</span></div>
      <div class="cats" style="margin-top:4px">${RES.map(r => `<span class="cat">${r.ico} ${r.name}</span>`).join('')}</div>
      <div class="ldesc">${esc(S.allLenses[0].desc)} Feld anklicken für Details, Stadt anklicken für die Stadtansicht. Mausrad zum Zoomen.</div>`;
    return;
  }
  if (L.type === 'cat') {
    el.innerHTML = `<div class="ltitle">${esc(L.name)}</div><div class="cats">${L.cats.map(c => `<span class="cat"><span class="sw" style="background:${c.color}"></span>${esc(c.label)}</span>`).join('')}</div><div class="ldesc">${esc(L.desc || '')}${L.source ? ` <span class="src">Quelle: ${esc(L.source)}</span>` : ''}</div>`;
    return;
  }
  const stops = (PAL[L.palette] || PAL.viridis).join(',');
  const inv = t => L.log ? Math.exp(Math.log(L.lo) + t * (Math.log(L.hi) - Math.log(L.lo))) : L.lo + t * (L.hi - L.lo);
  el.innerHTML = `<div class="ltitle">${esc(L.name)}${L.unit ? ` <span class="sub">(${esc(L.unit)})</span>` : ''}</div>
    <div class="bar" style="background:linear-gradient(90deg,${stops})"></div>
    <div class="ticks">${[0, .25, .5, .75, 1].map(t => `<span>${fmt(inv(t), L.unit === '%' ? '%' : '')}</span>`).join('')}</div>
    <div class="ldesc">${esc(L.desc || '')}${L.source ? ` <span class="src">Quelle: ${esc(L.source)}</span>` : ''}</div>`;
}

// ---------- search ----------
function buildSearch() {
  const idx = [];
  for (const m of S.munis) idx.push({ label: m.name, sub: `${m.canton} · ${fmt(m.pop)} Einwohner`, E: m.E, N: m.N, muni: m.bfs_nr, w: m.pop });
  for (const w of S.wonders) idx.push({ label: w.name, sub: (w.kind === 'natural' ? 'Naturwunder' : 'Weltwunder') + ' · ' + w.rule, E: w.E, N: w.N, wonder: w, w: 1e7 });
  for (const f of S.features) if (f.n && f.search) idx.push({ label: f.n, sub: f.cat, E: f.E, N: f.N, w: f.w || 0 });
  for (const c of S.cantons) idx.push({ label: c.name, sub: 'Kanton (Zivilisation)', E: c.E, N: c.N, w: 1e8, scale: 0.004 });
  const inp = $('#search'), res = $('#search-results');
  const norm = s => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  idx.forEach(o => o.k = norm(o.label));
  inp.oninput = () => {
    const q = norm(inp.value.trim()); if (!q) { res.innerHTML = ''; return; }
    const hits = idx.filter(o => o.k.includes(q)).sort((a, b) => (b.k.startsWith(q) - a.k.startsWith(q)) || (b.w - a.w)).slice(0, 12);
    res.innerHTML = hits.map((h, k) => `<div data-k="${k}">${esc(h.label)} <small>${esc(h.sub)}</small></div>`).join('');
    $$('div', res).forEach(d => d.onclick = () => {
      const h = hits[+d.dataset.k]; res.innerHTML = ''; inp.value = h.label;
      flyTo(h.E, h.N, h.scale);
      if (h.muni) { S.selMuni = h.muni; setTimeout(() => openCity(h.muni), 750); }
      if (h.wonder) setTimeout(() => openWonder(h.wonder), 750);
    });
  };
}

// ---------- modal helpers ----------
function modal(html) { $('#modal-content').innerHTML = html; $('#modal').classList.remove('hidden'); $('#modal-box').scrollTop = 0; }
$('#modal-close').onclick = () => $('#modal').classList.add('hidden');
$('#modal').addEventListener('click', e => { if (e.target.id === 'modal') $('#modal').classList.add('hidden'); });
window.addEventListener('keydown', e => {
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName)) return;
  if (e.key === '+' || e.key === '=' || e.key === '-') { const cur = S.zoomTo ? S.zoomTo.target : S.cam.scale; S.zoomTo = { target: Math.max(0.0007, Math.min(0.06, cur * (e.key === '-' ? 1 / 1.5 : 1.5))), x: S.W / 2, y: S.H / 2 }; S.inertia = null; }
});
window.addEventListener('keydown', e => { if (e.key === 'Escape') { if (!$('#modal').classList.contains('hidden')) $('#modal').classList.add('hidden'); else if (!$('#city-dock').classList.contains('hidden')) closeCity(); $('#tile-panel').classList.add('hidden'); } });
function srcLink(id) { const s = S.sources.find(x => x.id === id); return s ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.publisher || s.title)}</a>` : esc(id); }
function bars(rows, opts = {}) { // rows: [{label, v, nat, color, txt}]
  const max = opts.max ?? Math.max(...rows.map(r => Math.max(r.v || 0, r.nat || 0)), 1e-9);
  return rows.map(r => `<div class="bar-row" style="${opts.cols ? 'grid-template-columns:' + opts.cols : ''}"><span title="${esc(r.title || '')}">${esc(r.label)}</span>
    <div class="bar-bg"><div class="bar-fg" style="width:${100 * (r.v || 0) / max}%;background:${r.color || 'var(--gold)'}"></div>${r.nat !== undefined ? `<div class="bar-nat" style="left:${100 * r.nat / max}%" title="Schweizer Durchschnitt"></div>` : ''}</div>
    <span class="n">${r.txt ?? fmt(r.v, opts.unit)}</span></div>`).join('');
}

// ---------- City View (docked side panel) ----------
const PERSON = (col, up) => `<svg class="fig${up ? ' up' : ''}" viewBox="0 0 16 26" width="15" height="25" aria-hidden="true"><circle cx="8" cy="5" r="3.6" fill="${col}"/><path d="M2.2 24v-8.2C2.2 12 4.8 10 8 10s5.8 2 5.8 5.8V24Z" fill="${col}"/><path d="M8 10c-1.4 0-2.6.4-3.6 1.1L8 16l3.6-4.9C10.6 10.4 9.4 10 8 10Z" fill="rgba(255,255,255,.28)"/></svg>`;
function largestRemainder(shares, total) {
  const raw = shares.map(s => s * total), fl = raw.map(Math.floor); let rest = total - fl.reduce((a, b) => a + b, 0);
  raw.map((v, k) => [v - fl[k], k]).sort((a, b) => b[0] - a[0]).forEach(([, k]) => { if (rest > 0) { fl[k]++; rest--; } });
  return fl;
}
function meter(label, val, nat, unit, opts = {}) {
  const max = opts.max ?? (Math.max(val || 0, nat || 0) * 1.35 || 1);
  const good = opts.goodHigh === undefined ? '' : ((val > nat) === opts.goodHigh ? 'good' : 'bad');
  return `<div class="cv-stat"><div class="cv-stat-top"><span class="sl">${opts.icon ? opts.icon + ' ' : ''}${esc(label)}</span><span class="sv"><b>${fmt(val, unit)}</b>${nat != null ? `<small>CH ${fmt(nat, unit)}</small>` : ''}</span></div>
    <div class="cv-meter ${good}"><i style="width:${Math.min(100, 100 * (val || 0) / max)}%"></i>${nat != null ? `<b class="ch" style="left:${Math.min(100, 100 * nat / max)}%" title="Schweiz"></b>` : ''}</div></div>`;
}
function rankBadge(key, bfs, label, inv) {
  const R = S.rankOf[key]; if (!R || !R.map.has(bfs)) return '';
  const r = R.map.get(bfs), p = r / R.n, cls = p <= 0.02 ? 'gold' : p <= 0.15 ? 'silver' : 'bronze';
  return `<div class="cv-rank ${cls}" title="${esc(label)}: Rang ${r} von ${R.n} Gemeinden (1 = ${inv || 'höchster Wert'})"><span class="cv-medal">#${r}</span><span class="cv-rank-l">${esc(label)}</span></div>`;
}
function figRow(title, sub, parts, total, note) { // parts: [{label, share, nat, color}]
  const n = largestRemainder(parts.map(p => p.share), total);
  const figs = parts.map((p, k) => Array.from({ length: n[k] }, () => `<span title="${esc(p.label)}: ${fmt(p.share * 100, '%')}${p.nat != null ? ` (CH ${fmt(p.nat * 100, '%')})` : ''}">${PERSON(p.color, p.nat && p.share > 1.5 * p.nat)}</span>`).join('')).join('');
  const natBar = parts.some(p => p.nat != null) ? `<div class="cv-cz-ch"><span>CH</span><div>${parts.map(p => `<i style="flex:${p.nat || 0};background:${p.color}" title="${esc(p.label)}: ${fmt((p.nat || 0) * 100, '%')} in der Schweiz"></i>`).join('')}</div></div>` : '';
  const legend = parts.map(p => { const up = p.nat && p.share >= 1.5 * p.nat, dn = p.nat && p.share <= 0.67 * p.nat;
    return `<span class="cv-cz-k${p.share < 0.5 / total ? ' zero' : ''}" title="${esc(p.label)}: ${fmt(p.share * 100, '%')}${p.nat != null ? ` (CH ${fmt(p.nat * 100, '%')})` : ''}"><i style="background:${p.color}"></i>${esc(p.short || p.label)} <small>${Math.round(p.share * 100)}%</small>${up ? '<em class="up">▲</em>' : dn ? '<em class="down">▼</em>' : ''}</span>`; }).join('');
  return `<div class="cv-cz-row"><div class="cv-cz-h"><b>${esc(title)}</b><span>${esc(sub)}</span></div><div class="cv-figs">${figs}</div>${natBar}<div class="cv-cz-out">${esc(note)}</div><div class="cv-cz-legend">${legend}</div></div>`;
}
function openCity(bfs, tab) {
  const m = S.muniBy.get(bfs); if (!m) return;
  S.selMuni = bfs; draw();
  $('#modal').classList.add('hidden'); $('#tile-panel').classList.add('hidden');
  const civ = S.cantonBy.get(m.canton) || {};
  const F = k => S.muniFields.find(f => f.key === k) || {};
  const nat = k => F(k).nat;
  const y = m.yields || {};
  const cdef = S.meta.citizens || [];
  const top = m.districts?.[0];
  const natPopTot = S.meta.national?.pop || 1, natGdp = S.meta.national?.gdp_mchf || 1;
  const growth = m.pop_change_pct;
  // ---- header
  const head = `<header class="cv-head" style="--sc:${civ.color}">
    <div class="cv-ribbon"></div>
    <button class="cv-close" title="Zurück zur Karte (Esc)" aria-label="Stadtansicht schliessen">✕</button>
    <div class="cv-kind">Stadtansicht · ${m.capital === 'federal' ? 'Bundesstadt' : m.capital ? 'Kantonshauptort' : 'Gemeinde'}</div>
    <div class="cv-title">
      <div class="cv-crest" style="--sc:${civ.color};--sc2:${civ.color2 || '#fff'}"><span>${popShort(m.pop)}</span></div>
      <div class="cv-tt"><h2 class="cv-name">${esc(m.name)}</h2>
        <div class="cv-full">${[m.district_name ? 'Bezirk ' + esc(m.district_name) : '', esc(m.lang_label || ''), fmt(m.area_km2, 'km²')].filter(Boolean).join(' · ')}</div>
        ${top ? `<span class="cv-type" title="${esc(top.why)}">${top.icon} ${esc(top.name)}</span>` : '<span class="cv-type plain">Gemischte Wirtschaft</span>'}
        <div class="chips"><button class="chip" data-civ="${m.canton}" style="--cc:${civ.color}" title="${esc(civ.name || '')}">${m.canton} · ${esc(civ.name || '')}</button></div>
      </div>
    </div>
    <div class="cv-headline">
      <div class="cv-big"><span class="lbl">👥 Einwohner</span><b>${Math.round(m.pop).toLocaleString('de-CH')}</b>${growth != null ? `<span class="cv-growth ${growth >= 0 ? 'good' : 'bad'}" title="Bevölkerungsentwicklung 2010–2019 (Regionalporträt). Schweiz: ${fmt(nat('pop_change_pct'), '%')}">${growth >= 0 ? '▲' : '▼'} ${fmt(Math.abs(growth), '%')} <small>seit 2010</small></span>` : ''}</div>
      <div class="cv-big"><span class="lbl">💰 BIP (geschätzt)</span><b>${m.gdp_mchf ? fmt(m.gdp_mchf * 1e6) : '—'}</b><span class="cv-sub">${m.gdp_per_capita ? fmt(m.gdp_per_capita) + ' CHF pro Kopf' : ''}</span></div>
    </div>
    <div class="cv-ranks">${rankBadge('pop', bfs, 'Einwohner')}${rankBadge('gdp_mchf', bfs, 'BIP')}${rankBadge('net_income_per_taxpayer', bfs, 'Einkommen')}${rankBadge('pop_change_pct', bfs, 'Wachstum', 'schnellstes Wachstum')}</div>
  </header>`;
  const tabs = [['citizens', '👥', 'Bürger'], ['districts', '🏙', 'Bezirke'], ['economy', '💰', 'Wirtschaft'], ['politics', '🗳', 'Politik'], ['buildings', '🏛', 'Gebäude'], ['compare', '⚖', 'Vergleich']];
  // ---- citizens
  const jobs = m.jobs || 0;
  const cit = (m.cit || []).map((sh, k) => ({ ...cdef[k], share: sh })).filter(c => c.name);
  const wf = cit.length ? figRow('Arbeitswelt', 'Arbeitsplätze nach Branche', cit.map(c => ({ label: c.icon + ' ' + c.name, short: c.name, share: c.share, nat: c.nat, color: c.color })), 20, `Jede Figur ≈ ${fmt(jobs / 20)} Arbeitsplätze · ${fmt(jobs)} insgesamt (STATENT 2024)`) : '';
  const a019 = (m.age_0_19_pct_2025 || 0) / 100, a65 = (m.age_65p_pct_2025 || 0) / 100;
  const n019 = (nat('age_0_19_pct_2025') || 0) / 100, n65 = (nat('age_65p_pct_2025') || 0) / 100;
  const gen = m.age_0_19_pct_2025 != null ? figRow('Generationen', 'nach Alter', [{ label: 'Kinder und Jugendliche (0–19)', short: '0–19', share: a019, nat: n019, color: '#7cc4e8' }, { label: 'Erwerbsalter (20–64)', short: '20–64', share: Math.max(0, 1 - a019 - a65), nat: Math.max(0, 1 - n019 - n65), color: '#c08a4a' }, { label: 'Senioren (65+)', short: '65+', share: a65, nat: n65, color: '#a8a4b8' }], 10, `Jede Figur ≈ ${fmt(m.pop / 10)} Einwohner · STATPOP 2025`) : '';
  const ba = (m.born_abroad_pct ?? m.foreign_pct_2025);
  const orig = ba != null ? figRow('Herkunft', 'Geburtsort der Einwohner', [{ label: 'In der Schweiz geboren', short: 'Schweiz', share: 1 - ba / 100, nat: 1 - (nat('born_abroad_pct') || 0) / 100, color: '#c9a45c' }, { label: 'Im Ausland geboren', short: 'Ausland', share: ba / 100, nat: (nat('born_abroad_pct') || 0) / 100, color: '#c45a7a' }], 10, `Jede Figur ≈ ${fmt(m.pop / 10)} Einwohner · STATPOP 2025`) : '';
  const chips = [['foreign_pct_2025', 'Ausländer'], ['single_households_pct', 'Einpersonenhaushalte'], ['tertiary_pct_district', 'Tertiärabschluss (Bez.)']].filter(([k]) => m[k] != null)
    .map(([k, l]) => `<div class="cv-cz-chip"><b>${fmt(m[k], '%')}</b><span>${l}</span>${nat(k) != null ? `<small>CH ${fmt(nat(k), '%')}</small>` : ''}</div>`).join('');
  const standout = cit.filter(c => c.nat > 0.005).map(c => ({ ...c, lq: c.share / c.nat })).sort((a, b) => b.lq - a.lq)[0];
  const great = standout && standout.lq >= 1.4 ? `<div class="cv-great" style="--fc:${standout.color}"><span class="cv-great-fig">${PERSON(standout.color)}</span><div><small>Herausragende Bürger</small><b>${standout.icon} ${esc(standout.name)}</b><span>${fmt(standout.share * 100, '%')} der Arbeitsplätze hier, ${fmt(standout.nat * 100, '%')} landesweit: das ${standout.lq.toFixed(1)}-Fache.</span></div></div>` : '';
  const popStats = [['pop_density', 'Bevölkerungsdichte', '/km²'], ['birth_rate_permille', 'Geburtenrate', '‰'], ['social_assistance_rate_pct', 'Sozialhilfequote', '%'], ['jobs_per_resident', 'Arbeitsplätze pro Einwohner', '']]
    .filter(([k]) => m[k] != null).map(([k, l, u]) => meter(l, m[k], nat(k), u)).join('');
  const secCit = `<div class="cv-cz-top">${chips}</div>${great}<div class="cv-cz">${wf}${gen}${orig}</div><div class="cv-stats">${popStats}</div>
    <p class="cv-note">Figuren nach dem Verfahren der grössten Reste gerundet, damit jede Zeile aufgeht. ▲▼ = mindestens 1.5× bzw. höchstens 0.67× des Schweizer Anteils. Darüberfahren zeigt den genauen Anteil.</p>`;
  // ---- districts
  const LVL = { 'Legendär': 'hi', 'Bedeutend': 'mid', 'Beachtlich': 'lo' };
  const dists = (m.districts || []).map(d => `<div class="cv-dc"><div class="cv-dc-h"><span class="cv-dc-hex">${d.icon}</span><div class="cv-dc-t"><b>${esc(d.name)}</b><small>${esc(d.level || '')}</small></div>${d.lq ? `<span class="cv-lq ${LVL[d.level] || 'mid'}" title="Standortquotient: Anteil der Arbeitsplätze in dieser Branche im Vergleich zum Schweizer Anteil">×${d.lq.toFixed(1)}</span>` : ''}</div>
    <div class="cv-dc-f">${d.jobs ? `<div><span>Arbeitsplätze</span><b>${fmt(d.jobs)}</b><small>${jobs ? fmt(100 * d.jobs / jobs, '%') + ' der Gemeinde' : ''}</small></div>` : ''}${d.lq ? `<div><span>Über der Norm</span><b>${fmt(Math.max(0, d.jobs - d.jobs / d.lq))}</b><small>Arbeitsplätze</small></div>` : ''}</div>
    <p class="cv-dc-sub">${esc(d.why)}</p></div>`).join('');
  const secDist = `<p class="cv-lead">${top ? `<b class="cv-type-l">${top.icon} ${esc(top.name)}</b> · ` : ''}${fmt(jobs)} Arbeitsplätze in ${esc(m.name)} (STATENT 2024).</p>
    <div class="cv-dcs">${dists || '<p class="cv-lead">Kein spezialisierter Bezirk: Die Arbeitsplätze entsprechen dem Schweizer Mix oder sind zu wenige für eine Aussage.</p>'}</div>
    <details class="cv-more"><summary>Wie Bezirke entstehen</summary><p>${esc((S.meta.rules || []).find(r => /Bezirk/.test(r.title))?.text || '')}</p></details>`;
  // ---- economy
  const yl = ['food', 'prod', 'gold', 'sci', 'cult', 'faith'], yn = { food: 'Nahrung', prod: 'Produktion', gold: 'Gold', sci: 'Wissenschaft', cult: 'Kultur', faith: 'Glaube' };
  const yields = yl.map(k => { const R = S.rankOf['y_' + k], r = R?.map.get(bfs); return `<div class="cv-yield" style="--yc:${YCOL[k]}" title="${esc(S.meta.yield_desc?.[k] || '')}"><div class="ico">${ICON[k]}</div><div class="val">${y[k] ?? 0}</div><div class="lbl">${yn[k]}</div>${r ? `<div class="rk">#${r} <small>von ${R.n}</small></div>` : ''}</div>`; }).join('');
  const econ = [['net_income_per_taxpayer', 'Reineinkommen pro Steuerpflichtigen', 'CHF', true, '💵'], ['millionaire_share_pct', 'Einkommensmillionäre', '%', true, '💎'], ['fed_tax_per_capita', 'Direkte Bundessteuer pro Kopf', 'CHF', true, '🏛'], ['vacancy_rate_pct', 'Leerwohnungsziffer', '%', undefined, '🏠'], ['unemployment_canton_pct', 'Arbeitslosigkeit (Kanton)', '%', false, '📉']]
    .filter(([k]) => m[k] != null).map(([k, l, u, g, i]) => meter(l, m[k], nat(k), u, { goodHigh: g, icon: i })).join('');
  const kv = (keys) => keys.filter(k => m[k] != null).map(k => `<div>${esc(F(k).label || k)}</div><div>${fmt(m[k], F(k).unit)}</div>`).join('');
  const tour = kv(['hotel_overnight_stays', 'hotel_beds', 'hotel_bed_occupancy_pct']), agri = kv(['farms', 'agri_area_ha', 'cattle', 'pigs', 'sheep', 'goats', 'organic_share_pct']), energy = kv(['power_total_kw', 'power_hydro_kw', 'power_solar_kw', 'power_n_solar']), traffic = kv(['rail_pax_daily', 'pt_stops']);
  const secEco = `<div class="cv-gdp"><div><span class="lbl">BIP (geschätzt)</span><b>${m.gdp_mchf ? fmt(m.gdp_mchf * 1e6) : '—'}</b><small>${S.rankOf.gdp_mchf.map.get(bfs) ? '#' + S.rankOf.gdp_mchf.map.get(bfs) + ' von ' + S.rankOf.gdp_mchf.n : ''}</small></div>
      <div><span class="lbl">BIP pro Kopf</span><b>${m.gdp_per_capita ? fmt(m.gdp_per_capita) : '—'}</b><small class="${(m.gdp_per_capita || 0) > (nat('gdp_per_capita') || 0) ? 'good' : ''}">CH ${fmt(nat('gdp_per_capita'))}</small></div>
      <div><span class="lbl">Anteil am Schweizer BIP</span><b>${m.gdp_mchf ? fmt(100 * m.gdp_mchf / natGdp, '%', 2) : '—'}</b><small>${fmt(100 * m.pop / natPopTot, '%', 2)} der Einwohner</small></div></div>
    <h4 class="cv-h4">Erträge <span class="muted">Rang unter den Gemeinden</span></h4><div class="cv-yields">${yields}</div>
    <h4 class="cv-h4">Einkommen & Arbeit</h4><div class="cv-stats">${econ}</div>
    ${tour || agri || energy || traffic ? `<div class="cv-kvs">${tour ? `<div class="cv-card"><div class="cv-card-h">🏨 Tourismus</div><div class="kv">${tour}</div></div>` : ''}${agri ? `<div class="cv-card"><div class="cv-card-h">🐄 Landwirtschaft</div><div class="kv">${agri}</div></div>` : ''}${energy ? `<div class="cv-card"><div class="cv-card-h">⚡ Energie</div><div class="kv">${energy}</div></div>` : ''}${traffic ? `<div class="cv-card"><div class="cv-card-h">🚆 Verkehr</div><div class="kv">${traffic}</div></div>` : ''}</div>` : ''}
    <p class="cv-note">BIP pro Gemeinde wird nicht publiziert: hier das kantonale BIP 2024, nach Vollzeitäquivalenten verteilt. Einkommen: ESTV 2023. Erträge: ${esc(S.meta.yield_rule || '')}</p>`;
  // ---- politics
  const parties = (S.meta.parties || []).filter(p => m[p.key] != null);
  const pmax = Math.max(40, ...parties.map(p => Math.max(m[p.key], p.nat || 0))) * 1.1;
  const pol = parties.map(p => `<div class="cv-ind"><span class="cv-ind-ic" style="--bg:${p.color}"></span><span class="cv-ind-n">${esc(p.name)}</span><span class="cv-ind-v">${fmt(m[p.key], '%')} <small>CH ${fmt(p.nat, '%')}</small></span><div class="cv-bar"><i style="width:${100 * m[p.key] / pmax}%;background:${p.color}"></i><b style="left:${100 * (p.nat || 0) / pmax}%" title="Schweiz"></b></div></div>`).join('');
  const votes = (S.meta.votes || []).filter(v => m[v.key] != null).map(v => `<div class="cv-ind"><span class="cv-ind-ic" style="--bg:${m[v.key] >= 50 ? '#3f8f4a' : '#a83a2c'}">${m[v.key] >= 50 ? '✓' : '✗'}</span><span class="cv-ind-n" title="${esc(v.title)}">${esc(v.title)}</span><span class="cv-ind-v">${fmt(m[v.key], '%')} <small>CH ${fmt(v.nat, '%')}</small></span><div class="cv-bar"><i style="width:${m[v.key]}%;background:${m[v.key] >= 50 ? '#5fae6a' : '#c0503a'}"></i><b style="left:${v.nat}%" title="Schweiz"></b><b class="half" style="left:50%"></b></div></div>`).join('');
  const secPol = `${m.nr23_turnout != null ? meter('Stimmbeteiligung Nationalrat 2023', m.nr23_turnout, nat('nr23_turnout'), '%', { icon: '🗳', max: 100 }) : ''}
    <h4 class="cv-h4">Nationalrat 2023 <span class="muted">Strich = Schweiz</span></h4><div class="cv-inds">${pol || '<p class="cv-lead">Keine Wahldaten.</p>'}</div>
    <h4 class="cv-h4">Volksabstimmungen <span class="muted">Ja-Anteil</span></h4><div class="cv-inds">${votes}</div>
    <p class="cv-note">Bundeskanzlei / BFS voteinfo OGD. Grün = angenommen in ${esc(m.name)}.</p>`;
  // ---- buildings & wonders
  const blds = (m.buildings || []).map(b => `<div class="cv-bld"><span class="cv-med">${b.icon}</span><div class="cv-bld-t"><span class="cv-bld-n">${esc(b.name)}</span><small>${esc(b.why)}</small></div></div>`).join('');
  const wonders = S.wonders.filter(w => w.bfs_nr === bfs).map(w => `<button class="cv-site" data-w="${esc(w.name)}"><span class="cv-med wonder">${w.icon}</span><span class="cv-site-t"><b>${esc(w.name)}</b><small>${esc(w.rule)}</small></span><span class="cv-site-v">›</span></button>`).join('');
  const culture = kv(['kgs_a', 'kgs_b', 'kgs_faith', 'kgs_castles', 'kgs_museums', 'students']);
  const secBld = `${wonders ? `<h4 class="cv-h4">Weltwunder</h4><div class="cv-sites">${wonders}</div>` : ''}
    <h4 class="cv-h4">Gebäude <span class="muted">reale Institutionen</span></h4><div class="cv-blds">${blds || '<p class="cv-lead">Keine besonderen Gebäude.</p>'}</div>
    ${culture ? `<h4 class="cv-h4">Kultur & Bildung</h4><div class="cv-card"><div class="kv">${culture}</div></div>` : ''}`;
  // ---- compare
  const peers = S.munis.filter(x => x.bfs_nr !== bfs && x.pop > 0).sort((a, b) => Math.abs(Math.log(a.pop / m.pop)) - Math.abs(Math.log(b.pop / m.pop))).slice(0, 5);
  const rows = [m, ...peers];
  const cols = [['pop', 'Einwohner', ''], ['gdp_per_capita', 'BIP/Kopf', ''], ['net_income_per_taxpayer', 'Einkommen', ''], ['pop_change_pct', 'Wachstum', '%']];
  const mx = Object.fromEntries(cols.map(([k]) => [k, Math.max(...rows.map(r => Math.abs(r[k] || 0)), 1e-9)]));
  const cmp = `<div class="cv-cmp"><div class="cv-cmp-r cv-cmp-h"><span>Gemeinde</span>${cols.map(c => `<span>${c[1]}</span>`).join('')}</div>
    ${rows.map((r, j) => `<div class="cv-cmp-r${j ? '' : ' me'}"><span>${j ? `<button class="cv-cmp-n" data-peer="${r.bfs_nr}">${esc(r.name)}</button>` : `<b class="cv-cmp-n">${esc(r.name)}</b>`}<small>${r.canton}</small></span>
      ${cols.map(([k, , u]) => `<span><em>${r[k] != null ? fmt(r[k], u) : '—'}</em><div class="cv-bar"><i style="width:${100 * Math.abs(r[k] || 0) / mx[k]}%;background:${j ? '#8fa6bd' : '#ecd08e'}"></i></div></span>`).join('')}</div>`).join('')}</div>`;
  const secCmp = `<p class="cv-lead">Die 5 Gemeinden mit der ähnlichsten Einwohnerzahl. Anklicken zum Öffnen.</p>${cmp}`;
  const secs = { citizens: secCit, districts: secDist, economy: secEco, politics: secPol, buildings: secBld, compare: secCmp };
  const cur = tab || S.cvTab || 'citizens';
  const dock = $('#city-dock');
  dock.style.setProperty('--sc', civ.color);
  dock.innerHTML = head + `<nav class="cv-tabs">${tabs.map(([k, i, l]) => `<button data-tab="${k}" class="${k === cur ? 'on' : ''}"><span>${i}</span><span>${l}</span></button>`).join('')}</nav>
    ${Object.entries(secs).map(([k, h]) => `<section class="cv-sec${k === cur ? '' : ' hidden'}" data-sec="${k}"><h3>${tabs.find(t => t[0] === k)[1]} ${tabs.find(t => t[0] === k)[2]}</h3>${h}</section>`).join('')}
    <div class="cv-foot">Quellen: BFS STATPOP 2025, STATENT 2024, Regionalporträts; ESTV 2023; BFS voteinfo; BABS KGS; BFE. Ränge unter allen ${S.munis.length.toLocaleString('de-CH')} Gemeinden. <a href="#" data-help>Alle Quellen ›</a></div>`;
  dock.classList.remove('hidden'); document.body.classList.add('cv-open'); dock.scrollTop = 0;
  if (isSheet()) {
    const m = S.muniBy.get(bfs), vis = S.H - dock.offsetHeight, [x, y] = w2s(m.E, m.N);
    if (y > vis - 30 || y < 70 || x < 20 || x > S.W - 20) flyTo(m.E, m.N + ((vis + 46) / 2 - S.H / 2) / S.cam.scale, S.cam.scale);
  }
  $$('.cv-tabs button', dock).forEach(b => b.onclick = () => { S.cvTab = b.dataset.tab; $$('.cv-tabs button', dock).forEach(x => x.classList.toggle('on', x === b)); $$('.cv-sec', dock).forEach(s => s.classList.toggle('hidden', s.dataset.sec !== b.dataset.tab)); dock.scrollTop = 0; });
  $('.cv-close', dock).onclick = closeCity;
  $$('[data-w]', dock).forEach(el => el.onclick = () => openWonder(S.wonders.find(w => w.name === el.dataset.w)));
  $$('[data-peer]', dock).forEach(el => el.onclick = () => { const p = S.muniBy.get(+el.dataset.peer); flyTo(p.E, p.N, Math.max(S.cam.scale, 0.01)); openCity(p.bfs_nr); });
  $$('[data-civ]', dock).forEach(el => el.onclick = () => { closeCity(); openCivs(); });
  $('[data-help]', dock).onclick = e => { e.preventDefault(); openHelp(); };
  const url = new URL(location); url.searchParams.set('city', bfs); history.replaceState(null, '', url);
}
const isSheet = () => matchMedia('(max-width: 760px) and (orientation: portrait)').matches;
function closeCity() {
  $('#city-dock').classList.add('hidden'); document.body.classList.remove('cv-open'); S.selMuni = null; draw();
  const url = new URL(location); url.searchParams.delete('city'); history.replaceState(null, '', url);
}

function openWonder(w) {
  if (!w) return;
  modal(`<h1>${w.icon} ${esc(w.name)}</h1><div class="sub">${w.kind === 'natural' ? 'Naturwunder' : 'Weltwunder'} · ${esc(S.muniBy.get(w.bfs_nr)?.name || '')}</div>
    <div class="quote">${esc(w.rule)}</div>
    ${w.desc ? `<p>${esc(w.desc)}</p>` : ''}
    ${w.stats ? `<div class="kv">${Object.entries(w.stats).map(([k, v]) => `<div>${esc(k)}</div><div>${esc(v)}</div>`).join('')}</div>` : ''}
    ${w.effect ? `<h3>Wirkung</h3><p>${esc(w.effect)}</p>` : ''}
    <p class="src">Quelle: ${w.url ? `<a href="${esc(w.url)}" target="_blank" rel="noopener">${esc(w.source || w.url)}</a>` : esc(w.source || '')}</p>
    <button id="goto-w">Auf Karte zeigen</button> ${w.bfs_nr ? `<button id="goto-c">Stadtansicht</button>` : ''}`);
  $('#goto-w').onclick = () => { $('#modal').classList.add('hidden'); flyTo(w.E, w.N, 0.02); };
  if (w.bfs_nr) $('#goto-c').onclick = () => openCity(w.bfs_nr);
}

// ---------- Civilizations ----------
function openCivs() {
  const rows = [...S.cantons].sort((a, b) => b.pop - a.pop);
  modal(`<h1>Die 26 Zivilisationen</h1><div class="sub">Jeder Kanton ist eine Zivilisation: mit eigenen Farben (aus dem Wappen), Hauptort, Sprache und Wirtschaft.</div>
  <div class="tablewrap" style="max-height:none"><table class="t"><thead><tr><th></th><th>Zivilisation</th><th>Hauptort</th><th>Sprache</th><th>Einw.</th><th>Fläche</th><th>BIP</th><th>BIP/Kopf</th><th>Stärkster Bezirk</th><th>Weltwunder</th></tr></thead><tbody>
  ${rows.map(c => `<tr class="clk" data-c="${c.canton}"><td><span class="sw" style="display:inline-block;width:14px;height:14px;background:${c.color};border:2px solid ${c.color2}"></span></td><td><b>${esc(c.name)}</b> <span class="sub">${c.canton}</span></td><td>${esc(c.capital_name || '')}</td><td>${esc(c.lang || '')}</td><td class="n">${fmt(c.pop)}</td><td class="n">${fmt(c.area_km2, 'km²')}</td><td class="n">${c.gdp_mchf ? fmt(c.gdp_mchf * 1e6) : '—'}</td><td class="n">${c.gdp_pc ? fmt(c.gdp_pc) : '—'}</td><td>${esc(c.top_district || '')}</td><td class="n">${c.n_wonders || 0}</td></tr>`).join('')}
  </tbody></table></div>
  ${S.cantons[0]?.agenda ? '' : ''}<div class="grid3" style="margin-top:14px">${rows.map(c => `<div class="card"><div class="ctitle"><span class="sw" style="display:inline-block;width:12px;height:12px;background:${c.color}"></span>${esc(c.name)}</div><div class="why">${esc(c.agenda || '')}</div></div>`).join('')}</div>`);
  $$('tr[data-c]').forEach(tr => tr.onclick = () => { const c = S.cantonBy.get(tr.dataset.c); $('#modal').classList.add('hidden'); flyTo(c.E, c.N, 0.005); });
}

// ---------- Advisors ----------
function openAdvisors(id) {
  const adv = S.advisors; if (!adv.length) { modal('<h1>Berater</h1><p>Keine Beraterdaten vorhanden.</p>'); return; }
  const a = adv.find(x => x.id === id) || adv[0];
  const sec = s => {
    let body = '';
    if (s.text) body += `<p>${esc(s.text)}</p>`;
    if (s.bars) body += bars(s.bars.map(b => ({ label: b.label, v: b.v, nat: b.nat, color: b.color || a.color, txt: b.txt })), { unit: s.unit });
    if (s.table) body += `<div class="tablewrap" style="max-height:340px"><table class="t"><thead><tr>${s.table.cols.map(c => `<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>${s.table.rows.map(r => `<tr ${r.go ? `class="clk" data-go="${r.go}"` : ''}>${r.c.map(v => `<td class="${typeof v === 'number' ? 'n' : ''}">${typeof v === 'number' ? fmt(v) : esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
    return `<div class="card"><div class="ctitle">${esc(s.title)}</div>${body}${s.source ? `<div class="src">Quelle: ${esc(s.source)}</div>` : ''}</div>`;
  };
  modal(`<h1>Berater</h1><div class="adv-tabs">${adv.map(x => `<button class="${x.id === a.id ? 'active' : ''}" data-a="${x.id}">${x.icon} ${esc(x.name)}</button>`).join('')}</div>
    <h2>${a.icon} ${esc(a.name)}</h2><div class="quote">“${esc(a.quote)}”</div>
    ${a.lens ? `<button id="adv-lens">Ansicht «${esc(a.lens_name || 'Ansicht')}» auf Karte zeigen</button>` : ''}
    <div class="grid2" style="margin-top:10px">${a.sections.map(sec).join('')}</div>`);
  $$('[data-a]').forEach(b => b.onclick = () => openAdvisors(b.dataset.a));
  $$('[data-go]').forEach(tr => tr.onclick = () => { const go = tr.dataset.go; if (/^\d+$/.test(go)) openCity(+go); });
  if (a.lens) $('#adv-lens').onclick = () => { $('#modal').classList.add('hidden'); setLens(a.lens); };
}

// ---------- Explorer ----------
function openExplorer() {
  const fields = S.muniFields.filter(f => f.num);
  const opt = (sel) => fields.map(f => `<option value="${f.key}" ${f.key === sel ? 'selected' : ''}>${esc(f.group)} · ${esc(f.label)}</option>`).join('');
  const st = S.exp ||= { x: fields.find(f => f.key === 'pop_density')?.key || fields[0].key, y: fields.find(f => f.key === 'net_income_per_taxpayer')?.key || fields[1].key, c: 'canton', logx: true, logy: false, canton: '', sort: 'pop', desc: true, q: '' };
  modal(`<h1>Explorer</h1><div class="sub">Jede Statistik für alle ${S.munis.length.toLocaleString('de-CH')} Gemeinden. Punkt oder Zeile anklicken, um die Stadtansicht zu öffnen. Felder: ${fields.length}.</div>
  <div class="explorer-controls">
    <label>X <select id="ex-x">${opt(st.x)}</select></label><label><input type="checkbox" id="ex-lx" ${st.logx ? 'checked' : ''}> log.</label>
    <label>Y <select id="ex-y">${opt(st.y)}</select></label><label><input type="checkbox" id="ex-ly" ${st.logy ? 'checked' : ''}> log.</label>
    <label>Farbe <select id="ex-c"><option value="canton">Kanton</option><option value="lang" ${st.c === 'lang' ? 'selected' : ''}>Sprache</option></select></label>
    <label>Kanton <select id="ex-k"><option value="">Alle</option>${S.cantons.map(c => `<option ${st.canton === c.canton ? 'selected' : ''}>${c.canton}</option>`).join('')}</select></label>
    <input id="ex-q" placeholder="Name filtern…" value="${esc(st.q)}">
    <button id="ex-lens">X-Feld auf Karte zeigen</button> <button id="ex-csv">CSV herunterladen</button>
  </div>
  <canvas id="scatter"></canvas><div id="ex-stats" class="sub"></div>
  <div class="tablewrap"><table class="t" id="ex-table"></table></div>`);
  const upd = () => { Object.assign(st, { x: $('#ex-x').value, y: $('#ex-y').value, logx: $('#ex-lx').checked, logy: $('#ex-ly').checked, c: $('#ex-c').value, canton: $('#ex-k').value, q: $('#ex-q').value.toLowerCase() }); drawScatter(st); drawTable(st); };
  $$('#ex-x,#ex-y,#ex-lx,#ex-ly,#ex-c,#ex-k').forEach(el => el.onchange = upd); $('#ex-q').oninput = upd;
  $('#ex-lens').onclick = () => { const key = 'M_' + st.x; mapMuniField(st.x); $('#modal').classList.add('hidden'); };
  $('#ex-csv').onclick = () => downloadCSV();
  upd();
}
function exRows(st) { return S.munis.filter(m => (!st.canton || m.canton === st.canton) && (!st.q || m.name.toLowerCase().includes(st.q))); }
const LANGCOL = { de: '#e0a040', fr: '#4f8fe0', it: '#4caf50', rm: '#c0392b' };
function drawScatter(st) {
  const c = $('#scatter'); const dpr = devicePixelRatio || 1; c.width = c.clientWidth * dpr; c.height = c.clientHeight * dpr;
  const g = c.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); const W = c.clientWidth, Hh = c.clientHeight, pad = 46;
  const rows = exRows(st).filter(m => Number.isFinite(m[st.x]) && Number.isFinite(m[st.y]) && (!st.logx || m[st.x] > 0) && (!st.logy || m[st.y] > 0));
  const tx = v => st.logx ? Math.log10(v) : v, ty = v => st.logy ? Math.log10(v) : v;
  const xs = rows.map(m => tx(m[st.x])), ys = rows.map(m => ty(m[st.y]));
  const q = (a, p) => { const s = [...a].sort((u, v) => u - v); return s[Math.floor(p * (s.length - 1))]; };
  let x0 = q(xs, 0.005), x1 = q(xs, 0.995), y0 = q(ys, 0.005), y1 = q(ys, 0.995);
  if (x0 === x1) { x0 -= 1; x1 += 1; } if (y0 === y1) { y0 -= 1; y1 += 1; }
  const X = v => pad + (v - x0) / (x1 - x0) * (W - pad - 12), Y = v => Hh - pad + (-(v - y0) / (y1 - y0)) * (Hh - pad - 12);
  g.fillStyle = '#0d1418'; g.fillRect(0, 0, W, Hh);
  g.strokeStyle = 'rgba(255,255,255,.12)'; g.fillStyle = '#9aa5ab'; g.font = '10px sans-serif';
  for (let k = 0; k <= 4; k++) { const vx = x0 + (x1 - x0) * k / 4, vy = y0 + (y1 - y0) * k / 4;
    g.beginPath(); g.moveTo(X(vx), 12); g.lineTo(X(vx), Hh - pad); g.moveTo(pad, Y(vy)); g.lineTo(W - 12, Y(vy)); g.stroke();
    g.textAlign = 'center'; g.fillText(fmt(st.logx ? 10 ** vx : vx), X(vx), Hh - pad + 14); g.textAlign = 'right'; g.fillText(fmt(st.logy ? 10 ** vy : vy), pad - 4, Y(vy) + 3); }
  const fx = S.muniFields.find(f => f.key === st.x), fy = S.muniFields.find(f => f.key === st.y);
  g.fillStyle = '#d9b55b'; g.textAlign = 'center'; g.font = '12px sans-serif'; g.fillText(`${fx.label}${fx.unit ? ' (' + fx.unit + ')' : ''}`, W / 2, Hh - 10);
  g.save(); g.translate(12, Hh / 2); g.rotate(-Math.PI / 2); g.fillText(`${fy.label}${fy.unit ? ' (' + fy.unit + ')' : ''}`, 0, 0); g.restore();
  const pts = [];
  for (let k = 0; k < rows.length; k++) {
    const m = rows[k]; const px = X(xs[k]), py = Y(ys[k]);
    const col = st.c === 'lang' ? (LANGCOL[m.lang] || '#999') : (S.cantonBy.get(m.canton)?.color || '#999');
    const r = Math.max(2, Math.min(9, Math.sqrt(m.pop) / 40));
    g.globalAlpha = 0.75; g.fillStyle = col; g.beginPath(); g.arc(px, py, r, 0, 7); g.fill(); pts.push([px, py, m]);
  }
  g.globalAlpha = 1;
  // label largest
  g.fillStyle = '#fff'; g.font = '10px sans-serif'; g.textAlign = 'left';
  [...pts].sort((a, b) => b[2].pop - a[2].pop).slice(0, 12).forEach(([px, py, m]) => g.fillText(m.name, px + 5, py - 3));
  // correlation
  const n = xs.length, mx = xs.reduce((a, b) => a + b, 0) / n, my = ys.reduce((a, b) => a + b, 0) / n;
  let sxy = 0, sxx = 0, syy = 0; for (let k = 0; k < n; k++) { sxy += (xs[k] - mx) * (ys[k] - my); sxx += (xs[k] - mx) ** 2; syy += (ys[k] - my) ** 2; }
  $('#ex-stats').textContent = `${n.toLocaleString('de-CH')} Gemeinden · Pearson r = ${(sxy / Math.sqrt(sxx * syy)).toFixed(2)}${st.logx || st.logy ? ' (wo angekreuzt auf logarithmischer Skala)' : ''}`;
  c.onclick = e => { const r = c.getBoundingClientRect(); const x = e.clientX - r.left, y = e.clientY - r.top; let best = null, bd = 12; for (const p of pts) { const d = Math.hypot(p[0] - x, p[1] - y); if (d < bd) { bd = d; best = p[2]; } } if (best) openCity(best.bfs_nr); };
  c.onmousemove = e => { const r = c.getBoundingClientRect(); const x = e.clientX - r.left, y = e.clientY - r.top; let best = null, bd = 10; for (const p of pts) { const d = Math.hypot(p[0] - x, p[1] - y); if (d < bd) { bd = d; best = p[2]; } } c.title = best ? `${best.name} (${best.canton}): ${fmt(best[st.x], fx.unit)} / ${fmt(best[st.y], fy.unit)}` : ''; };
}
function drawTable(st) {
  const cols = ['name', 'canton', 'pop', st.x, st.y].filter((v, i, a) => a.indexOf(v) === i);
  const rows = exRows(st).sort((a, b) => { const va = a[st.sort], vb = b[st.sort]; const r = typeof va === 'string' ? String(va).localeCompare(vb) : (va ?? -Infinity) - (vb ?? -Infinity); return st.desc ? -r : r; }).slice(0, 400);
  const lab = k => k === 'name' ? 'Gemeinde' : k === 'canton' ? 'Kanton' : (S.muniFields.find(f => f.key === k)?.label || k);
  $('#ex-table').innerHTML = `<thead><tr>${cols.map(k => `<th data-s="${k}">${esc(lab(k))}${st.sort === k ? (st.desc ? ' ▼' : ' ▲') : ''}</th>`).join('')}</tr></thead><tbody>${rows.map(m => `<tr class="clk" data-b="${m.bfs_nr}">${cols.map(k => `<td class="${typeof m[k] === 'number' ? 'n' : ''}">${typeof m[k] === 'number' ? fmt(m[k], S.muniFields.find(f => f.key === k)?.unit) : esc(m[k])}</td>`).join('')}</tr>`).join('')}</tbody>`;
  $$('#ex-table th').forEach(th => th.onclick = () => { if (st.sort === th.dataset.s) st.desc = !st.desc; else { st.sort = th.dataset.s; st.desc = true; } drawTable(st); });
  $$('#ex-table tr[data-b]').forEach(tr => tr.onclick = () => openCity(+tr.dataset.b));
}
function downloadCSV() {
  const f = S.muniFields; const head = ['bfs_nr', 'name', 'canton', ...f.map(x => x.key)];
  const lines = [head.join(',')].concat(S.munis.map(m => head.map(k => { const v = m[k]; return typeof v === 'string' ? '"' + v.replace(/"/g, '""') + '"' : (v ?? ''); }).join(',')));
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([lines.join('\n')], { type: 'text/csv' })); a.download = 'swissciv_gemeinden.csv'; a.click();
}
// map an arbitrary municipality field as a lens
function mapMuniField(key) {
  const f = S.muniFields.find(x => x.key === key); const lk = 'M_' + key;
  if (!S.hex.cols[lk]) {
    const arr = new Array(S.N); for (let i = 0; i < S.N; i++) { const m = S.muniBy.get(S.hex.cols.muni[i]); arr[i] = m ? m[key] ?? null : null; }
    S.hex.cols[lk] = arr;
    const L = { key: lk, name: f.label, group: 'Explorer', type: 'num', unit: f.unit, palette: 'viridis', desc: (f.desc || '') + ' (Gemeindewert auf jedem ihrer Felder)', log: false };
    const vals = arr.filter(Number.isFinite); const pos = vals.filter(v => v > 0);
    const sk = vals.length ? skew(vals) : 0; if (sk > 2 && pos.length > vals.length * 0.9) { L.log = true; L.floor = Math.min(...pos); }
    S.lenses.push(L); prepLenses(); buildLensUI();
  }
  setLens(lk);
}
function skew(a) { const n = a.length, m = a.reduce((x, y) => x + y, 0) / n; let s2 = 0, s3 = 0; for (const v of a) { s2 += (v - m) ** 2; s3 += (v - m) ** 3; } return (s3 / n) / Math.pow(s2 / n, 1.5); }

// ---------- help / sources ----------
function openHelp() {
  modal(`<h1>SwissCiv</h1><div class="sub">Die Schweiz als Civilization-Karte, gebaut aus ${S.sources.length} öffentlichen Datensätzen, alle auf einem Raster aus ${S.N.toLocaleString('de-CH')} Hexfeldern (je ${S.meta.hex_km2.toFixed(1)} km²).</div>
  <h2>Wie aus echten Daten Civ-Sprache wird</h2>
  <div class="grid2">${(S.meta.rules || []).map(r => `<div class="card"><div class="ctitle">${esc(r.title)}</div><div class="why">${esc(r.text)}</div></div>`).join('')}</div>
  <h2>Datenquellen</h2>
  <table class="t"><thead><tr><th>Datensatz</th><th>Herausgeber</th><th>Jahr</th><th>Einheit</th><th>Lizenz</th></tr></thead><tbody>
  ${S.sources.map(s => `<tr><td><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a></td><td>${esc(s.publisher)}</td><td>${esc(s.year ?? '')}</td><td>${esc(s.unit ?? '')}</td><td class="sub">${esc(s.license ?? '')}</td></tr>`).join('')}</tbody></table>
  <h2>Die lebendige Karte</h2><p class="sub">Der Verkehr folgt den realen Netzen: Züge auf dem Bahnnetz des Bundes (mehr Züge auf Strecken, deren Bahnhöfe mehr SBB-Fahrgäste zählen), Trams in Zürich, Basel, Bern und Genf, Schiffe auf den ${A.data?.boats.length ?? 0} Seeverbindungen zwischen den Schiffstationen des öffentlichen Verkehrs, Gondeln an ${A.data?.cables.length ?? 0} vom Bund konzessionierten Seilbahnen und Flugzeuge ab Zürich, Genf und Basel (eines pro sechs Flüge, skaliert auf die Passagierzahlen 2025). Wolken ziehen von West nach Ost und sind dichter, wo mehr Niederschlag fällt; über den Kühltürmen von Gösgen und Leibstadt steigt Dampf auf; nachts leuchten bewohnte Felder je nach Bevölkerung. ${Object.values(A.data?.notes || {}).join(' ')} Zeitraffer: 1 Tag = ${DAY_SECONDS} s bei 1×; die Fahrzeuggeschwindigkeiten sind filmisch, nicht in Echtzeit.</p>
  <h2>Einschränkungen</h2><ul>${(S.meta.caveats || []).map(c => `<li>${esc(c)}</li>`).join('')}</ul>
  <p class="sub">Erstellt ${esc(S.meta.generated)}. Tastatur: Esc schliesst Fenster. Die URL merkt sich die Ansicht (?lens=…).</p>`);
}

// ---------- top bar ----------
function renderTop() {
  const n = S.meta.national || {};
  $('#yields').innerHTML = [
    ['pop', fmt(n.pop), 'Einwohner (STATPOP)'], ['jobs', fmt(n.jobs), 'Arbeitsplätze (STATENT)'], ['gold', n.gdp_mchf ? fmt(n.gdp_mchf * 1e6) + ' CHF' : '—', 'BIP'],
    ['food', fmt(n.food), 'Nahrung gesamt'], ['prod', fmt(n.prod), 'Produktion gesamt'], ['sci', fmt(n.sci), 'Wissenschaft gesamt'], ['cult', fmt(n.cult), 'Kultur gesamt'], ['faith', fmt(n.faith), 'Glaube gesamt']]
    .map(([k, v, t]) => `<span class="y" title="${t}" style="color:${YCOL[k] || 'inherit'}">${ICON[k]} <b>${v}</b></span>`).join('');
}


// ---------- animation: traffic, water, weather, day & night ----------
const A = {
  on: !window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  hour: new Date().getHours() + new Date().getMinutes() / 60, speed: 1, t: 0, last: 0,
  vehicles: [], boats: [], cables: [], planes: [], puffs: [], clouds: [], data: null, lit: [],
};
const DAY_SECONDS = 180;          // real seconds per simulated day at 1x
const KMH = 55;                   // world metres per real second per km/h (cinematic, not real time)
const smooth = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
function inHours(h, a, b) { return a <= b ? h >= a && h < b : h >= a || h < b; }
// 0 at night, 1 at full day; sunrise ~6:30, sunset ~19:30
function daylight(h) { return Math.min(smooth(5.6, 7.4, h), 1 - smooth(18.6, 20.4, h)); }

function makeSprite(size, stops) {
  const c = document.createElement('canvas'); c.width = c.height = size; const g = c.getContext('2d');
  const gr = g.createRadialGradient(size / 2, size / 2, 0, size / 2, size / 2, size / 2);
  for (const [o, col] of stops) gr.addColorStop(o, col);
  g.fillStyle = gr; g.fillRect(0, 0, size, size); return c;
}
const GLOW = makeSprite(64, [[0, 'rgba(255,214,140,1)'], [0.25, 'rgba(255,180,90,.55)'], [1, 'rgba(255,150,60,0)']]);
const PUFF = makeSprite(64, [[0, 'rgba(255,255,255,.95)'], [0.6, 'rgba(255,255,255,.55)'], [1, 'rgba(255,255,255,0)']]);
const SHADOW = makeSprite(64, [[0, 'rgba(0,0,0,.5)'], [1, 'rgba(0,0,0,0)']]);

function polyPrep(p) { // flat [x,y,...] -> cumulative lengths
  const n = p.length / 2, cum = new Float64Array(n);
  for (let k = 1; k < n; k++) cum[k] = cum[k - 1] + Math.hypot(p[2 * k] - p[2 * k - 2], p[2 * k + 1] - p[2 * k - 1]);
  return cum;
}
function polyAt(p, cum, s) { // point and unit tangent at distance s
  let lo = 0, hi = cum.length - 1; s = Math.max(0, Math.min(cum[hi], s));
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (cum[m] <= s) lo = m; else hi = m; }
  const seg = cum[hi] - cum[lo] || 1, f = (s - cum[lo]) / seg;
  const x0 = p[2 * lo], y0 = p[2 * lo + 1], x1 = p[2 * hi], y1 = p[2 * hi + 1];
  return [x0 + (x1 - x0) * f, y0 + (y1 - y0) * f, (x1 - x0) / seg, (y1 - y0) / seg];
}
const SPEED = { train: 110, narrow: 55, tram: 22 };
const VCOL = { train: '#e2231a', narrow: '#b5121b', tram: '#2f7fd6' };

function initAnim(d) {
  A.data = d; if (!d) return;
  for (const r of d.routes) {
    r.cum = polyPrep(r.p); r.L = r.cum[r.cum.length - 1];
    r.bb = [Infinity, Infinity, -Infinity, -Infinity];
    for (let k = 0; k < r.p.length; k += 2) { r.bb[0] = Math.min(r.bb[0], r.p[k]); r.bb[1] = Math.min(r.bb[1], r.p[k + 1]); r.bb[2] = Math.max(r.bb[2], r.p[k]); r.bb[3] = Math.max(r.bb[3], r.p[k + 1]); }
    for (let k = 0; k < r.n; k++) A.vehicles.push({ r, s: r.L * (k + Math.random() * 0.8) / r.n, dir: k % 2 ? 1 : -1, v: SPEED[r.k] * (0.85 + Math.random() * 0.3) });
  }
  A.boats = d.boats.map(b => ({ p: b, f: Math.random(), dir: Math.random() < 0.5 ? 1 : -1, L: Math.hypot(b[2] - b[0], b[3] - b[1]) }));
  A.cables = d.cables.map(c => ({ ...c, f: Math.random(), dir: 1, L: Math.hypot(c.p[2] - c.p[0], c.p[3] - c.p[1]) }));
  for (const a of d.airports) a.acc = Math.random();
  // clouds: random positions, density follows the precipitation lens
  for (let k = 0; k < 34; k++) A.clouds.push(newCloud(2440000 + Math.random() * 420000));
  // night lights: inhabited tiles
  const H = S.hex.cols; for (let i = 0; i < S.N; i++) if (H.pop[i] >= 120) A.lit.push(i);
}
function newCloud(E) {
  const blobs = []; const n = 4 + Math.floor(Math.random() * 5), size = 5000 + Math.random() * 11000;
  for (let k = 0; k < n; k++) blobs.push([(Math.random() - 0.5) * size * 1.6, (Math.random() - 0.5) * size * 0.6, size * (0.45 + Math.random() * 0.5)]);
  return { E, N: 1060000 + Math.random() * 250000, blobs, v: 0.7 + Math.random() * 0.6 };
}

function stepAnim(dt) { // dt in seconds (real)
  if (!A.on || !A.data) return;
  const sp = A.speed; if (!sp) return;
  A.t += dt * sp;
  A.hour = (A.hour + dt * sp * 24 / DAY_SECONDS) % 24;
  const sc = S.cam.scale, damp = Math.max(0.3, Math.min(1, Math.sqrt(0.006 / sc)));
  for (const v of A.vehicles) {
    v.s += v.dir * v.v * KMH * damp * dt * sp;
    if (v.s > v.r.L) { v.s = v.r.L; v.dir = -1; } else if (v.s < 0) { v.s = 0; v.dir = 1; }
  }
  for (const b of A.boats) { b.f += b.dir * 25 * KMH * damp * dt * sp / Math.max(b.L, 1); if (b.f > 1) { b.f = 1; b.dir = -1; } else if (b.f < 0) { b.f = 0; b.dir = 1; } }
  for (const c of A.cables) { c.f += c.dir * dt * sp / 9; if (c.f > 1) { c.f = 1; c.dir = -1; } else if (c.f < 0) { c.f = 0; c.dir = 1; } }
  // flights: one plane drawn per 6 movements; departures and arrivals
  for (const a of A.data.airports) {
    if (inHours(A.hour, 23, 6)) continue;
    a.acc += a.per_h * 2 / 6 * dt * sp * 24 / DAY_SECONDS;
    while (a.acc >= 1) {
      a.acc -= 1; const hd = Math.random() * Math.PI * 2, arr = Math.random() < 0.5;
      A.planes.push({ a, hd, arr, d: arr ? 70000 : 0 });
    }
  }
  for (const pl of A.planes) pl.d += (pl.arr ? -1 : 1) * 260 * KMH * dt * sp;
  A.planes = A.planes.filter(pl => pl.d >= 0 && pl.d <= 70000);
  // steam from cooling towers
  for (const st of A.data.steam) { st.acc = (st.acc || 0) + dt * sp * 6; while (st.acc >= 1) { st.acc -= 1; A.puffs.push({ E: st.E + (Math.random() - 0.5) * 120, N: st.N, age: 0 }); } }
  for (const pf of A.puffs) { pf.age += dt * sp; pf.E += 160 * dt * sp; pf.N += 120 * dt * sp; }
  A.puffs = A.puffs.filter(pf => pf.age < 5);
  for (const c of A.clouds) { c.E += c.v * 900 * dt * sp; if (c.E > 2880000) Object.assign(c, newCloud(2430000)); }
}

function visibleBB(pad = 60) { const [e0, n1] = s2w(-pad, -pad), [e1, n0] = s2w(S.W + pad, S.H + pad); return [e0, n0, e1, n1]; }
const PLANE = new Path2D('M10 0 L7 -1.3 L1.5 -1.3 L-3 -9 L-5.5 -9 L-2.5 -1.3 L-7.5 -1.3 L-9.5 -4.5 L-11 -4.5 L-10 0 L-11 4.5 L-9.5 4.5 L-7.5 1.3 L-2.5 1.3 L-5.5 9 L-3 9 L1.5 1.3 L7 1.3 Z');
function drawAnim() {
  const g = mainCtx, rad = S.rad || 5, sc = S.cam.scale, terrain = S.lens === 'terrain', h = A.hour;
  const day = daylight(h), night = 1 - day;
  const [e0, n0, e1, n1] = visibleBB();
  const onScreen = (E, N) => E > e0 && E < e1 && N > n0 && N < n1;
  // water shimmer & sun glints
  if (terrain && rad > 4) {
    const H = S.hex.cols;
    g.lineWidth = 1;
    for (const i of S.vis || []) {
      if (H.t[i] !== 4) continue;
      const [x, y] = w2s(S.cx[i], S.cy[i]), ph = A.t * 1.6 + S.cx[i] * 0.0007 + S.cy[i] * 0.0011;
      g.strokeStyle = `rgba(220,240,255,${0.10 + 0.12 * day})`;
      for (let k = -1; k <= 1; k += 2) {
        const yy = y + k * rad * 0.28 + Math.sin(ph) * rad * 0.06, xx = x + Math.cos(ph * 0.7 + k) * rad * 0.15;
        g.beginPath(); g.moveTo(xx - rad * 0.3, yy); g.quadraticCurveTo(xx - rad * 0.15, yy - rad * 0.08, xx, yy); g.quadraticCurveTo(xx + rad * 0.15, yy + rad * 0.08, xx + rad * 0.3, yy); g.stroke();
      }
      const tw = Math.sin(A.t * 3 + i * 7.13);
      if (day > 0.3 && tw > 0.93) { g.fillStyle = `rgba(255,255,255,${(tw - 0.93) * 12 * day})`; g.beginPath(); g.arc(x + Math.sin(i) * rad * 0.4, y + Math.cos(i * 1.7) * rad * 0.35, Math.max(1, rad * 0.05), 0, 7); g.fill(); }
    }
  }
  // flowing rivers
  if (terrain && S.tg.rivers && S.lines.rivers) {
    g.save(); g.strokeStyle = 'rgba(225,242,255,.55)'; g.lineCap = 'round';
    const dash = Math.max(3, Math.min(10, sc * 900)); g.setLineDash([dash, dash * 3.5]); g.lineDashOffset = -A.t * 18;
    const minW = sc < 0.004 ? 3 : sc < 0.008 ? 2 : 1;
    for (const ln of S.lines.rivers) {
      if ((ln.w || 1) < minW) continue; const b = ln.b; if (b[2] < e0 || b[0] > e1 || b[3] < n0 || b[1] > n1) continue;
      g.lineWidth = Math.max(0.6, (ln.w || 1) * Math.max(0.5, Math.min(2.2, sc * 180)) * 0.45);
      g.beginPath(); const p = ln.p; for (let k = 0; k < p.length; k += 2) { const [x, y] = w2s(p[k], p[k + 1]); k ? g.lineTo(x, y) : g.moveTo(x, y); } g.stroke();
    }
    g.restore();
  }
  // wonder halos
  if (S.tg.wonders) {
    const minRank = rad > 14 ? 999 : rad > 7 ? 30 : 14, s = Math.max(14, Math.min(26, rad * 0.9));
    for (const w of S.wonders) {
      if (w.rank > minRank || !onScreen(w.E, w.N)) continue; const [x, y] = w2s(w.E, w.N);
      const pulse = (Math.sin(A.t * 2.2 + w.rank) + 1) / 2;
      g.strokeStyle = `rgba(242,217,141,${0.15 + 0.35 * pulse})`; g.lineWidth = 2; g.beginPath(); g.arc(x, y, s * (0.75 + 0.25 * pulse), 0, 7); g.stroke();
    }
  }
  if (A.data && S.tg.traffic) {
    // cable cars (08:00-17:30)
    if (rad > 9 && inHours(h, 8, 17.5)) {
      for (const c of A.cables) {
        const [x0, y0] = w2s(c.p[0], c.p[1]), [x1, y1] = w2s(c.p[2], c.p[3]);
        if (Math.max(x0, x1) < -20 || Math.min(x0, x1) > S.W + 20 || Math.max(y0, y1) < -20 || Math.min(y0, y1) > S.H + 20) continue;
        g.strokeStyle = c.f ? 'rgba(60,60,60,.7)' : 'rgba(40,40,40,.55)'; g.lineWidth = c.f ? 2 : 1; g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1); g.stroke();
        const cs = Math.max(2, Math.min(5, rad * 0.12));
        for (const f of c.f ? [c.f] : [c.f, 1 - c.f]) { const x = x0 + (x1 - x0) * f, y = y0 + (y1 - y0) * f; g.fillStyle = '#d52b1e'; g.fillRect(x - cs / 2, y - cs / 2 + (c.f ? 0 : cs * 0.6), cs, cs); }
      }
    }
    // trains & trams (no service 01:00-05:00)
    const trainsOn = !inHours(h, 1, 5);
    if (trainsOn) {
      const len = Math.max(3, Math.min(16, rad * 0.55)), wid = Math.max(1.6, Math.min(4.5, rad * 0.13));
      g.lineCap = 'round';
      // batched: one path for all shadows, one per vehicle kind, one for all heads (a few draw calls instead of ~3 per train)
      const shadow = new Path2D(), heads = new Path2D(), byKind = {}, glows = [];
      for (const v of A.vehicles) {
        const r = v.r; if (r.bb[2] < e0 || r.bb[0] > e1 || r.bb[3] < n0 || r.bb[1] > n1) continue;
        if (r.k === 'tram' && rad < 6) continue;
        const [E, N, tx, ty] = polyAt(r.p, r.cum, v.s); if (!onScreen(E, N)) continue;
        const [x, y] = w2s(E, N), lw = (r.k === 'tram' ? 0.5 : 1) * len / sc;
        const [xb, yb] = w2s(E - v.dir * tx * lw, N - v.dir * ty * lw);
        shadow.moveTo(xb, yb); shadow.lineTo(x, y);
        const pk = byKind[r.k] ||= new Path2D(); pk.moveTo(xb, yb); pk.lineTo(x, y);
        if (rad > 5) { heads.moveTo(x + wid * 0.42, y); heads.arc(x, y, wid * 0.42, 0, 6.3); }
        if (night > 0.3) glows.push(x, y);
      }
      g.strokeStyle = 'rgba(0,0,0,.35)'; g.lineWidth = wid + 1.5; g.stroke(shadow);
      g.lineWidth = wid; for (const k in byKind) { g.strokeStyle = VCOL[k]; g.stroke(byKind[k]); }
      if (rad > 5) { g.fillStyle = '#fff'; g.fill(heads); }
      if (glows.length) { g.globalAlpha = night * 0.8; for (let k = 0; k < glows.length; k += 2) g.drawImage(GLOW, glows[k] - wid * 3, glows[k + 1] - wid * 3, wid * 6, wid * 6); g.globalAlpha = 1; }
    }
    // boats (07:00-21:00)
    if (inHours(h, 7, 21) && rad > 6) {
      const bs = Math.max(2.5, Math.min(7, rad * 0.2));
      for (const b of A.boats) {
        const E = b.p[0] + (b.p[2] - b.p[0]) * b.f, N = b.p[1] + (b.p[3] - b.p[1]) * b.f; if (!onScreen(E, N)) continue;
        const [x, y] = w2s(E, N), ang = Math.atan2(-(b.p[3] - b.p[1]) * b.dir, (b.p[2] - b.p[0]) * b.dir);
        g.save(); g.translate(x, y); g.rotate(ang);
        g.strokeStyle = 'rgba(255,255,255,.28)'; g.lineWidth = 1; g.beginPath(); g.moveTo(-bs * 1.2, -bs * 0.6); g.lineTo(-bs * 3.2, -bs * 1.2); g.moveTo(-bs * 1.2, bs * 0.6); g.lineTo(-bs * 3.2, bs * 1.2); g.stroke();
        g.fillStyle = '#f5f1e6'; g.beginPath(); g.moveTo(bs * 1.4, 0); g.lineTo(-bs, -bs * 0.6); g.lineTo(-bs, bs * 0.6); g.closePath(); g.fill();
        g.restore();
      }
    }
  }
  // steam plumes
  if (terrain && A.data) for (const pf of A.puffs) {
    if (!onScreen(pf.E, pf.N)) continue; const [x, y] = w2s(pf.E, pf.N);
    const r = Math.max(3, (180 + pf.age * 420) * sc), a = 0.55 * (1 - pf.age / 5);
    g.globalAlpha = a; g.drawImage(PUFF, x - r, y - r - pf.age * 4, r * 2, r * 2); g.globalAlpha = 1;
  }
  // clouds with shadows, thicker where it rains more
  if (terrain && S.tg.weather && rad < 22) {
    const fade = 1 - smooth(12, 22, rad), H = S.hex.cols;
    for (const c of A.clouds) {
      const i = worldToHex(c.E, c.N); const pr = i >= 0 ? H.precip_mm?.[i] ?? 1100 : 900;
      const dens = Math.max(0.12, Math.min(0.55, 0.1 + (pr - 700) / 2400)) * fade;
      for (const [dx, dy, r] of c.blobs) {
        const E = c.E + dx, N = c.N + dy; if (!onScreen(E, N) && !onScreen(E + r, N + r)) continue;
        const [x, y] = w2s(E, N), rr = r * sc;
        g.globalAlpha = dens * 0.5 * (0.4 + 0.6 * day); g.drawImage(SHADOW, x - rr + rr * 0.35, y - rr + rr * 0.5, rr * 2, rr * 2);
      }
      for (const [dx, dy, r] of c.blobs) {
        const E = c.E + dx, N = c.N + dy; if (!onScreen(E, N) && !onScreen(E + r, N + r)) continue;
        const [x, y] = w2s(E, N), rr = r * sc;
        g.globalAlpha = dens * (0.35 + 0.65 * day); g.drawImage(PUFF, x - rr, y - rr, rr * 2, rr * 2);
      }
    }
    g.globalAlpha = 1;
  }
  // night: darken, dusk/dawn tint, then city lights
  if (terrain && S.tg.daynight) {
    if (night > 0.01) { g.fillStyle = `rgba(6,12,34,${0.62 * night})`; g.fillRect(0, 0, S.W, S.H); }
    const twi = Math.max(0, 1 - Math.abs(day - 0.45) / 0.45) * (day < 1 ? 1 : 0);
    if (twi > 0.02) { g.fillStyle = `rgba(255,120,40,${0.13 * twi})`; g.fillRect(0, 0, S.W, S.H); }
    if (night > 0.05) {
      const H = S.hex.cols; g.globalCompositeOperation = 'lighter';
      for (const i of A.lit) {
        const E = S.cx[i], N = S.cy[i]; if (!onScreen(E, N)) continue;
        const [x, y] = w2s(E, N), lp = Math.log10(H.pop[i]);
        const r = Math.max(3, rad * (0.35 + 0.3 * lp)), fl = 0.92 + 0.08 * Math.sin(A.t * 5 + i);
        g.globalAlpha = Math.min(1, night * (lp - 1.8) * 0.45) * fl; g.drawImage(GLOW, x - r, y - r, r * 2, r * 2);
      }
      g.globalAlpha = 1; g.globalCompositeOperation = 'source-over';
    }
  }
  // planes above the weather
  if (A.data && S.tg.traffic) for (const pl of A.planes) {
    const E = pl.a.E + Math.cos(pl.hd) * pl.d, N = pl.a.N + Math.sin(pl.hd) * pl.d; if (!onScreen(E, N)) continue;
    const [x, y] = w2s(E, N), alt = Math.min(1, pl.d / 25000), s = Math.max(7, Math.min(20, 7 + alt * 8 + rad * 0.15));
    const fadeA = Math.min(1, (70000 - pl.d) / 15000);
    // nose along the direction of travel (screen y points down, so the world heading flips sign)
    const ang = -pl.hd + (pl.arr ? Math.PI : 0), k = s / 20;
    for (const [dx, dy, col, a] of [[alt * 14, alt * 18, '#000', 0.3], [0, 0, '#fff', 1]]) {
      g.save(); g.globalAlpha = fadeA * a; g.translate(x + dx, y + dy); g.rotate(ang); g.scale(k, k);
      g.fillStyle = col; g.fill(PLANE); if (col === '#fff') { g.strokeStyle = 'rgba(40,50,60,.6)'; g.lineWidth = 1 / k; g.stroke(PLANE); }
      g.restore();
    }
    if (night > 0.3 && Math.sin(A.t * 9 + pl.hd * 10) > 0.6) { g.fillStyle = '#ff4040'; g.beginPath(); g.arc(x, y, 2, 0, 7); g.fill(); }
  }
}

function drawSelPulse() {
  if (!S.selMuni) return; const m = S.muniBy.get(S.selMuni); if (!m) return;
  const [x, y] = w2s(m.E, m.N), p = (Math.sin(A.t * 3 + performance.now() / 400) + 1) / 2;
  mainCtx.strokeStyle = `rgba(242,217,141,${0.4 + 0.5 * p})`; mainCtx.lineWidth = 2;
  mainCtx.beginPath(); mainCtx.arc(x, y, 10 + 6 * p, 0, 7); mainCtx.stroke();
}

function frame(now) {
  requestAnimationFrame(frame);   // schedule first, so an exception in one frame cannot stop the loop
  const dt = Math.min(0.1, (now - (A.last || now)) / 1000); A.last = now;
  // smooth zoom towards the wheel target, keeping the point under the cursor fixed
  if (S.zoomTo) {
    const z = S.zoomTo, [E, N] = s2w(z.x, z.y);
    const ls = Math.log(S.cam.scale), lt = Math.log(z.target), nl = ls + (lt - ls) * Math.min(1, dt * 14);
    S.cam.scale = Math.exp(nl); const [E2, N2] = s2w(z.x, z.y); S.cam.E += E - E2; S.cam.N += N - N2;
    if (Math.abs(lt - nl) < 0.002) S.zoomTo = null; S.dirty = true;
  }
  if (S.inertia) {
    const k = S.inertia, ms = dt * 1000; S.cam.E -= k.vx * ms / S.cam.scale; S.cam.N += k.vy * ms / S.cam.scale;
    const decay = Math.pow(0.9, ms / 16); k.vx *= decay; k.vy *= decay; S.dirty = true;
    if (Math.hypot(k.vx, k.vy) < 0.01) S.inertia = null;
  }
  if (S.hex) {
    if (A.on) stepAnim(dt);
    const c = S.cam, rc = S.rc, key = c.E + ',' + c.N + ',' + c.scale;
    if (key !== S.camKey) { S.camKey = key; S.lastMove = now; S.miniDirty = true; }
    S.rad = S.meta.R * c.scale + 0.5;
    const camOff = !rc || rc.E !== c.E || rc.N !== c.N || rc.scale !== c.scale;
    if ((S.dirty || camOff) && (S.forceTop || now - S.lastMove > 90)) { S.dirty = false; S.forceTop = false; renderLabels(); S.rc = { E: c.E, N: c.N, scale: c.scale }; }
    drawTiles(now);
    mainCtx.clearRect(0, 0, S.W, S.H);
    drawAnim();
    const r2 = S.rc, tkey = c.E + ',' + c.N + ',' + c.scale + '|' + r2.E + ',' + r2.N + ',' + r2.scale;
    if (tkey !== S.topKey) {
      S.topKey = tkey;
      if (r2.E === c.E && r2.N === c.N && r2.scale === c.scale) topCv.style.transform = '';
      else { const f = c.scale / r2.scale, ox = S.W / 2 * (1 - f) + (r2.E - c.E) * c.scale, oy = S.H / 2 * (1 - f) + (c.N - r2.N) * c.scale; topCv.style.transform = `translate(${ox}px,${oy}px) scale(${f})`; }
    }
    ctx = mainCtx; drawHover(S.rad || 5); drawSelPulse(); drawMinimap();
    updateClock();
  }
}
let clockShown = '';
function updateClock() {
  const h = Math.floor(A.hour), m = Math.floor((A.hour - h) * 60), txt = `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
  if (txt === clockShown) return; clockShown = txt;
  const d = daylight(A.hour);
  $('#ck-time').textContent = (d > 0.5 ? '☀️ ' : d > 0.02 ? '🌅 ' : '🌙 ') + txt;
  const sl = $('#ck-slider'); if (document.activeElement !== sl) sl.value = A.hour.toFixed(2);
}
function buildClock() {
  $('#ck-play').textContent = A.on ? '⏸' : '▶';
  $('#ck-play').title = A.on ? 'Animation anhalten' : 'Animation fortsetzen';
  $('#ck-play').onclick = () => { A.on = !A.on; $('#ck-play').textContent = A.on ? '⏸' : '▶'; $('#ck-play').title = A.on ? 'Animation anhalten' : 'Animation fortsetzen'; };
  $('#ck-slider').oninput = e => { A.hour = +e.target.value; clockShown = ''; };
  $('#ck-speed').onchange = e => { A.speed = +e.target.value; };
}

// ---------- minimap and dock ----------
const mini = { cv: null, base: null };
function buildMinimap() {
  const c = $('#minimap'); if (!c) return; const dpr = window.devicePixelRatio || 1;
  const W = c.clientWidth, Hh = c.clientHeight; c.width = W * dpr; c.height = Hh * dpr;
  let e0 = Infinity, e1 = -Infinity, n0 = Infinity, n1 = -Infinity;
  for (let i = 0; i < S.N; i++) { e0 = Math.min(e0, S.cx[i]); e1 = Math.max(e1, S.cx[i]); n0 = Math.min(n0, S.cy[i]); n1 = Math.max(n1, S.cy[i]); }
  const pad = 8, sc = Math.min((W - 2 * pad) / (e1 - e0), (Hh - 2 * pad) / (n1 - n0));
  mini.t = { sc, ox: W / 2 - (e0 + e1) / 2 * sc, oy: Hh / 2 + (n0 + n1) / 2 * sc, W, H: Hh, dpr };
  const b = document.createElement('canvas'); b.width = c.width; b.height = c.height; const g = b.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0);
  const bg = g.createRadialGradient(W / 2, Hh / 2, 10, W / 2, Hh / 2, W * 0.7); bg.addColorStop(0, '#1a3a5a'); bg.addColorStop(1, '#0b1a2b'); g.fillStyle = bg; g.fillRect(0, 0, W, Hh);
  const r = S.meta.R * sc + 0.35;
  for (let i = 0; i < S.N; i++) { const x = S.cx[i] * sc + mini.t.ox, y = mini.t.oy - S.cy[i] * sc; g.fillStyle = terrainColor(i, true); g.beginPath(); for (let k = 0; k < 6; k++) { const a = Math.PI / 180 * (30 + 60 * k); g.lineTo(x + r * Math.cos(a), y - r * Math.sin(a)); } g.fill(); }
  mini.base = b; mini.cv = c; mini.ctx = c.getContext('2d');
  const go = e => { const rc = c.getBoundingClientRect(), x = e.clientX - rc.left, y = e.clientY - rc.top; S.cam.E = (x - mini.t.ox) / mini.t.sc; S.cam.N = (mini.t.oy - y) / mini.t.sc; S.zoomTo = null; S.inertia = null; draw(); };
  if (!mini.bound) { mini.bound = true; let down = false; c.onmousedown = e => { down = true; go(e); }; window.addEventListener('mousemove', e => { if (down) go(e); }); window.addEventListener('mouseup', () => down = false); }
  S.miniDirty = true;
}
function drawMinimap() {
  if (!mini.cv || !S.miniDirty || !mini.base.width || !mini.base.height) return; S.miniDirty = false;   // hidden on small screens
  const g = mini.ctx, t = mini.t; g.setTransform(1, 0, 0, 1, 0, 0); g.drawImage(mini.base, 0, 0); g.setTransform(t.dpr, 0, 0, t.dpr, 0, 0);
  const [e0, n1] = s2w(0, 0), [e1, n0] = s2w(S.W, S.H);
  const x0 = e0 * t.sc + t.ox, x1 = e1 * t.sc + t.ox, y0 = t.oy - n1 * t.sc, y1 = t.oy - n0 * t.sc;
  const cx0 = Math.max(1, x0), cy0 = Math.max(1, y0), cx1 = Math.min(t.W - 1, x1), cy1 = Math.min(t.H - 1, y1);
  if (cx1 - cx0 < t.W - 4 || cy1 - cy0 < t.H - 4) { g.fillStyle = 'rgba(255,255,255,.1)'; g.fillRect(cx0, cy0, cx1 - cx0, cy1 - cy0); g.strokeStyle = '#f4e4b0'; g.lineWidth = 1.5; g.strokeRect(cx0, cy0, cx1 - cx0, cy1 - cy0); }
}
const QUICK = [['terrain', '⛰', 'Gelände'], ['pop_density', '👥', 'Bevölkerung'], ['income', '💵', 'Einkommen'], ['degrees', '🎓', 'Bildung'], ['lang', '🗣', 'Sprache']];
function buildDock() {
  const d = $('#dock');
  d.innerHTML = `<button id="dk-res" class="dk-ic${S.tg.res ? ' on' : ''}" title="Ressourcen ein/aus">💎</button>
    <button id="dk-map" class="dk-ic${$('#toggles').classList.contains('hidden') ? '' : ' on'}" title="Kartenebenen">🗺 <span class="dk-badge">${$$('#toggles input:checked').length}</span></button>
    ${QUICK.filter(([k]) => S.allLenses.some(L => L.key === k)).map(([k, i, l]) => `<button class="dk-lens${k === S.lens ? ' on' : ''}" data-k="${k}" title="${l}">${i}${k === 'terrain' ? ' ' + l : ''}</button>`).join('')}
    <button id="dk-lenses" class="${$('#lenses').classList.contains('hidden') ? '' : 'on'}" title="Alle ${S.allLenses.length} Ansichten">☰ Ansichten ▾</button>`;
  $('#dk-res').onclick = () => { const el = $('#tg-res'); el.checked = !el.checked; el.onchange(); };
  $('#dk-map').onclick = () => { $('#toggles').classList.toggle('hidden'); buildDock(); };
  $('#dk-lenses').onclick = () => { $('#lenses').classList.toggle('hidden'); buildDock(); };
  $$('.dk-lens', d).forEach(b => b.onclick = () => setLens(b.dataset.k));
}

// ---------- guided tour ----------
function startTour() {
  const stops = S.meta.tour || []; if (!stops.length) return;
  $('#modal').classList.add('hidden');
  let k = 0; const box = document.createElement('div'); box.id = 'tour';
  document.body.appendChild(box);
  const show = () => {
    const s = stops[k]; setLens(S.allLenses.some(L => L.key === s.lens) ? s.lens : 'terrain');
    if (s.scale) flyTo(s.E, s.N, s.scale); else flyTo(2660000, 1185000, Math.min(S.W / 370000, S.H / 235000) * 0.95);
    box.innerHTML = `<div class="tt-sub">${k + 1} / ${stops.length}</div><h3>${esc(s.title)}</h3><p>${esc(s.text)}</p>
      <div style="display:flex;gap:6px">${k ? '<button id="tour-prev">◀ Zurück</button>' : ''}${s.city ? '<button id="tour-city">Stadtansicht</button>' : ''}<button id="tour-next">${k < stops.length - 1 ? 'Weiter ▶' : 'Beenden'}</button><button id="tour-x" title="Rundgang schliessen" aria-label="Rundgang schliessen">✕</button></div>`;
    $('#tour-next').onclick = () => { if (k < stops.length - 1) { k++; show(); } else box.remove(); };
    if (k) $('#tour-prev').onclick = () => { k--; show(); };
    if (s.city) $('#tour-city').onclick = () => openCity(s.city);
    $('#tour-x').onclick = () => box.remove();
  };
  show();
}

// ---------- boot ----------
async function boot() {
  try { await load(); } catch (e) { $('#loading').textContent = 'Daten konnten nicht geladen werden: ' + e.message; throw e; }
  buildLensUI(); buildSearch(); renderTop();
  initAnim(await getJSON('anim.json').catch(() => null)); buildClock();
  for (const el of $$('#toggles input')) { S.tg[el.id.slice(3)] = el.checked; el.onchange = () => { S.tg[el.id.slice(3)] = el.checked; invalidate(); if ($('#dock').innerHTML) buildDock(); }; }
  $('#btn-advisors').onclick = () => openAdvisors();
  $('#btn-menu').onclick = e => { e.stopPropagation(); document.body.classList.toggle('menu-open'); };
  document.addEventListener('click', e => { if (!e.target.closest('#btn-menu')) document.body.classList.remove('menu-open'); });
  $('#btn-explorer').onclick = () => openExplorer();
  $('#btn-civs').onclick = () => openCivs();
  $('#btn-help').onclick = () => openHelp();
  $('#btn-tour').onclick = () => startTour();
  window.addEventListener('resize', resize);
  // fit Switzerland
  S.W = cv.clientWidth; S.H = cv.clientHeight;
  S.cam.scale = S.W < 600 && S.H > S.W ? S.W / 300000 : Math.min(S.W / 370000, S.H / 235000) * 0.95; S.cam.E = S.W < 600 && S.H > S.W ? 2662000 : 2660000; S.cam.N = 1185000;
  const p = new URLSearchParams(location.search);
  setLens(S.allLenses.some(L => L.key === p.get('lens')) ? p.get('lens') : 'terrain');
  resize(); buildMinimap(); buildDock();
  window.addEventListener('resize', () => buildMinimap());
  requestAnimationFrame(frame);
  $('#loading').remove();
  if (p.get('city')) openCity(+p.get('city'));
}
boot();
