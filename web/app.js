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
  const a = (DIR_ANGLE[d] + 360) % 360; const k0 = ((a - 30 + 360) % 360) / 60, k1 = ((a + 30) % 360) / 60;
  return [Math.round(k0) % 6, Math.round(k1) % 6];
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
  // canton index -> code
  S.cantonCodes = S.hex.canton_codes;
  prepLenses();
  // cities: sorted by population for label priority
  S.cities = S.munis.filter(m => m.pop > 0).sort((a, b) => b.pop - a.pop);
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
const baseCv = document.createElement('canvas'), baseCtx = baseCv.getContext('2d');
const topCv = document.createElement('canvas'), topCtx = topCv.getContext('2d');
let ctx = mainCtx;
function resize() {
  const dpr = window.devicePixelRatio || 1; S.dpr = dpr;
  S.W = cv.clientWidth; S.H = cv.clientHeight;
  for (const [c, g] of [[cv, mainCtx], [baseCv, baseCtx], [topCv, topCtx]]) { c.width = S.W * dpr; c.height = S.H * dpr; g.setTransform(dpr, 0, 0, dpr, 0, 0); }
  draw();
}
function draw() { S.dirty = true; }

function terrainColor(i) {
  const H = S.hex.cols; const t = H.t[i];
  let base = TERRAIN[t].col;
  if (t !== 4 && t !== 5 && t !== 3) {
    // gentle tint by elevation for realism
    const e = H.elev[i]; if (e > 1400 && t !== 6) base = shade(base, Math.min(0.25, (e - 1400) / 4000));
  }
  return base;
}
function hexFill(i) {
  const L = S.lensObj;
  if (!L || L.key === 'terrain') return terrainColor(i);
  const H = S.hex.cols, v = H[L.key]?.[i];
  if (L.type === 'cat') { const c = L.catMap.get(v); return c ? c.color : '#26323a'; }
  const t = lensT(L, v);
  if (t === null) return H.t[i] === 4 ? '#1c3a52' : '#2a3238';
  return ramp(L.palette, t);
}

function renderStatic() {
  if (!S.hex) return;
  ctx = baseCtx;
  const H = S.hex.cols, sc = S.cam.scale, R = S.meta.R, rad = R * sc + 0.6;
  S.rad = rad;
  ctx.fillStyle = '#1a1d1f'; ctx.fillRect(0, 0, S.W, S.H);
  // ocean-ish background pattern
  const vis = [];
  for (let i = 0; i < S.N; i++) {
    const [x, y] = w2s(S.cx[i], S.cy[i]);
    if (x < -rad * 2 || y < -rad * 2 || x > S.W + rad * 2 || y > S.H + rad * 2) continue;
    vis.push(i);
  }
  S.vis = vis;
  const terrainMode = S.lens === 'terrain';
  const detail = rad > 9;
  // fills
  for (const i of vis) {
    const [x, y] = w2s(S.cx[i], S.cy[i]); const c = corners(x, y, rad);
    ctx.beginPath(); ctx.moveTo(c[0][0], c[0][1]); for (let k = 1; k < 6; k++) ctx.lineTo(c[k][0], c[k][1]); ctx.closePath();
    ctx.fillStyle = hexFill(i); ctx.fill();
  }
  // terrain decorations
  if (terrainMode) for (const i of vis) decorate(i, rad, detail);
  // hex grid lines
  if (rad > 7) {
    ctx.strokeStyle = 'rgba(0,0,0,0.18)'; ctx.lineWidth = 1;
    ctx.beginPath();
    for (const i of vis) { const [x, y] = w2s(S.cx[i], S.cy[i]); const c = corners(x, y, rad - 0.6); ctx.moveTo(c[0][0], c[0][1]); for (let k = 1; k < 6; k++) ctx.lineTo(c[k][0], c[k][1]); ctx.closePath(); }
    ctx.stroke();
  }
  if (S.tg.rivers) drawLines(S.lines.rivers.filter(l => (l.w || 1) >= (sc < 0.004 ? 3 : sc < 0.008 ? 2 : 1)), '#4a90d0', w => Math.max(0.8, (w || 1) * Math.max(0.5, Math.min(2.2, sc * 180))), 0.95);
  if (S.tg.roads) drawLines(S.lines.roads, '#e0a040', () => Math.max(1, Math.min(3, sc * 700)), 0.85);
  if (S.tg.rail) drawLines(S.lines.rail, '#ddd', () => Math.max(1, Math.min(2.5, sc * 600)), 0.75, [4, 3]);
  if (S.tg.borders) drawBorders(rad);
  ctx = topCtx; ctx.clearRect(0, 0, S.W, S.H);
  if (S.tg.yields && rad > 16) for (const i of vis) drawYields(i, rad);
  if (S.tg.res && rad > 10 && terrainMode) for (const i of vis) drawResource(i, rad);
  if (S.tg.wonders) drawWonders(rad);
  if (S.tg.cities) drawCities(rad);
  ctx = mainCtx;
}
function drawHover(rad) {
  for (const [i, col, w] of [[S.hover, 'rgba(255,255,255,.9)', 2], [S.selected, '#f2d98d', 3]]) {
    if (i < 0) continue; const [x, y] = w2s(S.cx[i], S.cy[i]); const c = corners(x, y, rad - 1);
    ctx.beginPath(); ctx.moveTo(c[0][0], c[0][1]); for (let k = 1; k < 6; k++) ctx.lineTo(c[k][0], c[k][1]); ctx.closePath();
    ctx.strokeStyle = col; ctx.lineWidth = w; ctx.stroke();
  }
  if (S.selMuni && S.muniHexes.has(S.selMuni)) outlineMuni(S.selMuni, rad);
}

function decorate(i, rad, detail) {
  const H = S.hex.cols; const [x, y] = w2s(S.cx[i], S.cy[i]); const t = H.t[i];
  // hills shading
  if (H.hill[i] && t !== 6) {
    ctx.fillStyle = 'rgba(60,40,20,0.22)';
    ctx.beginPath(); ctx.ellipse(x - rad * 0.25, y + rad * 0.2, rad * 0.42, rad * 0.22, 0, Math.PI, 0); ctx.fill();
    ctx.beginPath(); ctx.ellipse(x + rad * 0.3, y + rad * 0.35, rad * 0.32, rad * 0.17, 0, Math.PI, 0); ctx.fill();
  }
  if (t === 6) { // mountain glyph
    const h = rad * 0.85, w = rad * 0.75, snowy = H.elev[i] > 2300;
    ctx.fillStyle = '#5b5248'; ctx.beginPath(); ctx.moveTo(x - w, y + rad * 0.45); ctx.lineTo(x - w * 0.15, y - h * 0.6); ctx.lineTo(x + w * 0.55, y + rad * 0.45); ctx.fill();
    ctx.fillStyle = '#4a433b'; ctx.beginPath(); ctx.moveTo(x - w * 0.1, y + rad * 0.45); ctx.lineTo(x + w * 0.45, y - h * 0.35); ctx.lineTo(x + w, y + rad * 0.45); ctx.fill();
    if (snowy) { ctx.fillStyle = '#f4f7f8'; ctx.beginPath(); ctx.moveTo(x - w * 0.15, y - h * 0.6); ctx.lineTo(x - w * 0.42, y - h * 0.15); ctx.lineTo(x - w * 0.15, y - h * 0.25); ctx.lineTo(x + w * 0.1, y - h * 0.12); ctx.fill(); }
  }
  if (t === 4 && detail) { // waves
    ctx.strokeStyle = 'rgba(255,255,255,0.18)'; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x - rad * 0.4, y); ctx.quadraticCurveTo(x - rad * 0.2, y - rad * 0.12, x, y); ctx.quadraticCurveTo(x + rad * 0.2, y + rad * 0.12, x + rad * 0.4, y); ctx.stroke();
  }
  if (t === 5) { ctx.strokeStyle = 'rgba(120,170,200,0.6)'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x - rad * .4, y - rad * .1); ctx.lineTo(x + rad * .3, y + rad * .2); ctx.moveTo(x - rad * .2, y + rad * .3); ctx.lineTo(x + rad * .4, y - rad * .2); ctx.stroke(); }
  if (H.feat[i] === 1) { // woods
    const n = detail ? 3 : 1; ctx.fillStyle = H.elev[i] > 1000 ? '#1f4a2c' : '#2f6a2a';
    const offs = [[-0.35, 0.1], [0.3, 0.15], [0, -0.3]];
    for (let k = 0; k < n; k++) {
      const ox = x + offs[k][0] * rad, oy = y + offs[k][1] * rad, s = rad * 0.28;
      ctx.beginPath(); ctx.moveTo(ox, oy - s * 1.3); ctx.lineTo(ox - s * 0.8, oy + s * 0.6); ctx.lineTo(ox + s * 0.8, oy + s * 0.6); ctx.fill();
    }
  } else if (H.feat[i] === 2 && detail) {
    ctx.strokeStyle = '#3e7a6a'; ctx.lineWidth = 1; ctx.beginPath();
    for (let k = -1; k <= 1; k++) { ctx.moveTo(x + k * rad * 0.25, y + rad * 0.2); ctx.lineTo(x + k * rad * 0.25, y - rad * 0.15); }
    ctx.stroke();
  }
  if (S.tg.improv && detail) {
    const im = H.imp[i];
    if (im === 1) { ctx.strokeStyle = 'rgba(230,210,120,.55)'; ctx.lineWidth = 1; ctx.beginPath(); for (let k = -2; k <= 2; k++) { ctx.moveTo(x - rad * .45, y + k * rad * .12); ctx.lineTo(x + rad * .45, y + k * rad * .12); } ctx.stroke(); }
    else if (im === 3) { ctx.fillStyle = '#6b2a5c'; for (let k = -1; k <= 1; k++) for (let l = -1; l <= 1; l++) { ctx.beginPath(); ctx.arc(x + k * rad * .25, y + l * rad * .22, rad * .06, 0, 7); ctx.fill(); } }
    else if (im === 7 || im === 8) {
      ctx.fillStyle = im === 7 ? 'rgba(200,190,175,.9)' : 'rgba(150,140,140,.9)';
      const u = H.urban[i] || 0.3, nb = Math.max(1, Math.round(u * 6));
      for (let k = 0; k < nb; k++) { const a = k * 2.4, d = rad * 0.35 * Math.sqrt(k / nb); const bx = x + d * Math.cos(a), by = y + d * Math.sin(a); ctx.fillRect(bx - rad * .1, by - rad * .14, rad * .2, rad * .2); ctx.fillStyle = shade(im === 7 ? '#b84a32' : '#666', 0); ctx.fillRect(bx - rad * .11, by - rad * .2, rad * .22, rad * .07); ctx.fillStyle = im === 7 ? 'rgba(200,190,175,.9)' : 'rgba(150,140,140,.9)'; }
    } else if (im === 5) { ctx.fillStyle = '#8a7f73'; ctx.beginPath(); ctx.arc(x, y, rad * .2, 0, 7); ctx.fill(); }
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
  const showMuni = rad > 14;
  ctx.lineCap = 'round';
  for (const i of S.vis) {
    const [x, y] = w2s(S.cx[i], S.cy[i]); const c = corners(x, y, rad - 1.2);
    const ca = H.canton[i];
    for (let d = 0; d < 6; d++) {
      const j = S.nb[i * 6 + d]; const [k0, k1] = EDGE[d];
      if (j < 0 || H.canton[j] !== ca) {
        const civ = S.cantonBy.get(S.cantonCodes[ca]);
        ctx.strokeStyle = civ ? civ.color : '#fff'; ctx.lineWidth = Math.max(1.5, Math.min(4, rad * 0.16));
        ctx.beginPath(); ctx.moveTo(c[k0][0], c[k0][1]); ctx.lineTo(c[k1][0], c[k1][1]); ctx.stroke();
        if (j < 0) { // national border: red outer line
          const c2 = corners(x, y, rad + 0.2); ctx.strokeStyle = '#d52b1e'; ctx.lineWidth = Math.max(1.5, Math.min(3, rad * .1));
          ctx.beginPath(); ctx.moveTo(c2[k0][0], c2[k0][1]); ctx.lineTo(c2[k1][0], c2[k1][1]); ctx.stroke();
        }
      } else if (showMuni && H.muni[j] !== H.muni[i]) {
        ctx.strokeStyle = 'rgba(255,255,255,.22)'; ctx.lineWidth = 1; ctx.setLineDash([2, 3]);
        ctx.beginPath(); ctx.moveTo(c[k0][0], c[k0][1]); ctx.lineTo(c[k1][0], c[k1][1]); ctx.stroke(); ctx.setLineDash([]);
      }
    }
  }
}
function outlineMuni(bfs, rad) {
  const H = S.hex.cols; ctx.strokeStyle = '#fff'; ctx.lineWidth = 2.5;
  for (const i of S.muniHexes.get(bfs)) {
    const [x, y] = w2s(S.cx[i], S.cy[i]); const c = corners(x, y, rad - 0.5);
    for (let d = 0; d < 6; d++) { const j = S.nb[i * 6 + d]; if (j >= 0 && H.muni[j] === bfs) continue; const [k0, k1] = EDGE[d]; ctx.beginPath(); ctx.moveTo(c[k0][0], c[k0][1]); ctx.lineTo(c[k1][0], c[k1][1]); ctx.stroke(); }
  }
}
function drawYields(i, rad) {
  const H = S.hex.cols; const [x, y] = w2s(S.cx[i], S.cy[i]);
  const ys = ['food', 'prod', 'gold', 'sci', 'cult', 'faith'].map(k => [k, H[k][i]]).filter(([, v]) => v > 0);
  const n = ys.length; if (!n) return;
  const s = Math.min(9, rad * 0.2); let k = 0;
  ctx.font = `bold ${Math.round(s * 1.3)}px sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  for (const [key, v] of ys) {
    const ox = x + (k - (n - 1) / 2) * s * 2.3, oy = y + rad * 0.45;
    ctx.fillStyle = YCOL[key]; ctx.beginPath(); ctx.arc(ox, oy, s, 0, 7); ctx.fill();
    ctx.fillStyle = '#111'; ctx.fillText(v, ox, oy + 0.5); k++;
  }
}
function drawResource(i, rad) {
  const H = S.hex.cols; const r = H.res[i]; if (r < 0 || r === undefined || r === null) return;
  const [x, y] = w2s(S.cx[i], S.cy[i]);
  const s = Math.min(16, rad * 0.32);
  ctx.fillStyle = 'rgba(20,20,20,.55)'; ctx.beginPath(); ctx.arc(x + rad * .42, y - rad * .32, s * .75, 0, 7); ctx.fill();
  ctx.font = `${Math.round(s)}px serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(RES[r].ico, x + rad * .42, y - rad * .3);
}
function drawWonders(rad) {
  const minRank = rad > 14 ? 999 : rad > 7 ? 30 : 14;
  for (const w of S.wonders) {
    if (w.rank > minRank) continue;
    const [x, y] = w2s(w.E, w.N); if (x < -30 || y < -30 || x > S.W + 30 || y > S.H + 30) continue;
    const s = Math.max(14, Math.min(26, rad * 0.9));
    ctx.save(); ctx.translate(x, y);
    ctx.fillStyle = w.kind === 'natural' ? 'rgba(30,90,60,.92)' : 'rgba(110,80,20,.92)';
    ctx.strokeStyle = '#f2d98d'; ctx.lineWidth = 1.5;
    ctx.beginPath(); for (let k = 0; k < 6; k++) { const a = Math.PI / 3 * k; ctx.lineTo(s * .62 * Math.cos(a), s * .62 * Math.sin(a)); } ctx.closePath(); ctx.fill(); ctx.stroke();
    ctx.font = `${Math.round(s * .6)}px serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(w.icon || '★', 0, 1);
    if (rad > 10) { ctx.font = '600 11px Georgia, serif'; ctx.fillStyle = '#f2d98d'; ctx.strokeStyle = 'rgba(0,0,0,.8)'; ctx.lineWidth = 3; ctx.strokeText(w.name, 0, s * .62 + 9); ctx.fillText(w.name, 0, s * .62 + 9); }
    ctx.restore();
  }
}
function citySize(pop) { return Math.max(1, Math.round(3 * Math.log10(Math.max(pop, 100) / 100))); }
function drawCities(rad) {
  // label priority: population; thin by screen distance
  const placed = []; S.cityBoxes = [];
  const maxN = rad > 25 ? 2000 : rad > 12 ? 400 : rad > 8 ? 90 : rad > 5.5 ? 45 : 28;
  let n = 0;
  for (const m of S.cities) {
    if (n >= maxN) break;
    const [x, y] = w2s(m.E, m.N); if (x < -80 || y < -30 || x > S.W + 80 || y > S.H + 30) continue;
    const label = m.name; ctx.font = '600 12px Georgia, serif'; const tw = ctx.measureText(label).width + 34;
    const box = [x - tw / 2, y - 26, x + tw / 2, y - 8];
    if (placed.some(b => !(box[2] < b[0] || box[0] > b[2] || box[3] < b[1] || box[1] > b[3]))) continue;
    placed.push(box); n++; S.cityBoxes.push([...box, m, x, y]);
    const civ = S.cantonBy.get(m.canton) || { color: '#888', color2: '#fff' };
    // city centre marker
    ctx.fillStyle = civ.color; ctx.strokeStyle = civ.color2 || '#fff'; ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.arc(x, y, Math.max(3, Math.min(7, rad * .22)), 0, 7); ctx.fill(); ctx.stroke();
    if (m.capital) { ctx.fillStyle = '#f2d98d'; ctx.font = '11px serif'; ctx.textAlign = 'center'; ctx.fillText(m.capital === 'federal' ? '★' : '✦', x, y - 7 - Math.min(7, rad * .22)); }
    // banner
    ctx.fillStyle = 'rgba(10,14,18,.85)'; ctx.strokeStyle = civ.color; ctx.lineWidth = 2;
    roundRect(box[0], box[1] - 6, tw, 19, 4); ctx.fill(); ctx.stroke();
    ctx.fillStyle = civ.color; ctx.beginPath(); ctx.arc(box[0] + 10, box[1] + 3.5, 8, 0, 7); ctx.fill();
    ctx.fillStyle = civ.color2 || '#fff'; ctx.font = 'bold 10px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText(citySize(m.pop), box[0] + 10, box[1] + 4);
    ctx.fillStyle = '#f3ecd8'; ctx.font = '600 12px Georgia, serif'; ctx.textAlign = 'left';
    ctx.fillText(label, box[0] + 22, box[1] + 4);
  }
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
  if (i !== S.hover) S.hover = i;
  showTip(i, e.clientX, e.clientY, E, N);
});
cv.addEventListener('mouseleave', () => { S.hover = -1; hideTip(); });
cv.addEventListener('wheel', e => {
  e.preventDefault();
  const f = Math.exp(-e.deltaY * 0.0015);
  const cur = S.zoomTo ? S.zoomTo.target : S.cam.scale;
  S.zoomTo = { target: Math.max(0.0007, Math.min(0.06, cur * f)), x: e.offsetX, y: e.offsetY };
  S.inertia = null;
}, { passive: false });
// touch
let pinch = null;
cv.addEventListener('touchstart', e => {
  if (e.touches.length === 1) drag = { x: e.touches[0].clientX, y: e.touches[0].clientY, E: S.cam.E, N: S.cam.N, moved: false };
  else if (e.touches.length === 2) { pinch = { d: Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY), s: S.cam.scale }; drag = null; }
}, { passive: true });
cv.addEventListener('touchmove', e => {
  e.preventDefault();
  if (pinch && e.touches.length === 2) { const d = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY); S.cam.scale = Math.max(0.0007, Math.min(0.06, pinch.s * d / pinch.d)); draw(); }
  else if (drag) { const t = e.touches[0]; const dx = t.clientX - drag.x, dy = t.clientY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 5) drag.moved = true; S.cam.E = drag.E - dx / S.cam.scale; S.cam.N = drag.N + dy / S.cam.scale; draw(); }
}, { passive: false });
cv.addEventListener('touchend', e => { if (drag && !drag.moved) clickAt(drag.x, drag.y); drag = null; pinch = null; });

function nearestThing(x, y) {
  // cities / wonders under cursor take precedence
  for (const w of S.wonders) { const [wx, wy] = w2s(w.E, w.N); if (Math.hypot(wx - x, wy - y) < 13) return { wonder: w }; }
  for (const b of S.cityBoxes || []) if (x >= b[0] && x <= b[2] && y >= b[1] - 6 && y <= b[3] + 4) return { city: b[4] };
  for (const b of S.cityBoxes || []) if (Math.hypot(b[5] - x, b[6] - y) < 8) return { city: b[4] };
  return null;
}
function clickAt(x, y) {
  const near = nearestThing(x, y);
  if (near?.wonder) { openWonder(near.wonder); return; }
  if (near?.city) { openCity(near.city.bfs_nr); return; }
  const [E, N] = s2w(x, y); const i = worldToHex(E, N);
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
  S.lens = k; S.lensObj = S.allLenses.find(L => L.key === k);
  $$('.lens').forEach(b => b.classList.toggle('active', b.dataset.k === k));
  renderLegend(); draw();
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
window.addEventListener('keydown', e => { if (e.key === 'Escape') { $('#modal').classList.add('hidden'); $('#tile-panel').classList.add('hidden'); } });
function srcLink(id) { const s = S.sources.find(x => x.id === id); return s ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.publisher || s.title)}</a>` : esc(id); }
function bars(rows, opts = {}) { // rows: [{label, v, nat, color, txt}]
  const max = opts.max ?? Math.max(...rows.map(r => Math.max(r.v || 0, r.nat || 0)), 1e-9);
  return rows.map(r => `<div class="bar-row" style="${opts.cols ? 'grid-template-columns:' + opts.cols : ''}"><span title="${esc(r.title || '')}">${esc(r.label)}</span>
    <div class="bar-bg"><div class="bar-fg" style="width:${100 * (r.v || 0) / max}%;background:${r.color || 'var(--gold)'}"></div>${r.nat !== undefined ? `<div class="bar-nat" style="left:${100 * r.nat / max}%" title="Schweizer Durchschnitt"></div>` : ''}</div>
    <span class="n">${r.txt ?? fmt(r.v, opts.unit)}</span></div>`).join('');
}

// ---------- City View ----------
function openCity(bfs) {
  const m = S.muniBy.get(bfs); if (!m) return;
  S.selMuni = bfs; draw();
  const civ = S.cantonBy.get(m.canton) || {};
  const nat = S.meta.national || {};
  const y = m.yields || {};
  const dists = (m.districts || []).map(d => `<div class="card"><div class="ctitle"><span class="ico">${d.icon}</span>${esc(d.name)}${d.level ? ` <span class="pill">${esc(d.level)}</span>` : ''}</div><div class="why">${esc(d.why)}</div></div>`).join('') || '<div class="sub">Kein spezialisierter Bezirk: Die Arbeitsplätze entsprechen dem Schweizer Mix (oder sind zu wenige für eine Aussage).</div>';
  const cdef = S.meta.citizens || [];
  const per = Math.max(1, (m.jobs || 0) / 30);
  const cit = (m.cit || []).map((sh, k) => ({ ...cdef[k], share: sh, n: Math.round(sh * (m.jobs || 0) / per) }));
  m.cit_per = Math.round(per);
  m.parties = m.nr23_SVP != null ? (S.meta.parties || []).filter(p => m[p.key] != null && (m[p.key] > 0.5 || ['SVP', 'SP', 'FDP', 'Mitte'].includes(p.name))).map(p => ({ name: p.name, v: m[p.key], nat: p.nat, color: p.color })) : null;
  m.votes = (S.meta.votes || []).filter(v => m[v.key] != null).map(v => ({ t: v.title, v: m[v.key], nat: v.nat }));
  const citIcons = cit.map(c => Array.from({ length: c.n }, () => `<span class="citizen" style="background:${c.color}" title="${esc(c.name)}">${c.icon}</span>`).join('')).join('');
  const citBars = bars(cit.map(c => ({ label: c.icon + ' ' + c.name, v: c.share, nat: c.nat, color: c.color, txt: `${fmt(c.share * 100, '%')}`, title: c.desc })), { max: Math.max(...cit.map(c => Math.max(c.share, c.nat)), 0.01) });
  const highlights = (m.highlights || []).map(h => `<li>${esc(h)}</li>`).join('');
  const bld = (m.buildings || []).map(b => `<div class="card"><div class="ctitle"><span class="ico">${b.icon}</span>${esc(b.name)}</div><div class="why">${esc(b.why)}</div></div>`).join('');
  const wond = S.wonders.filter(w => w.bfs_nr === bfs).map(w => `<div class="card" style="cursor:pointer" data-w="${esc(w.name)}"><div class="ctitle"><span class="ico">${w.icon}</span>${esc(w.name)}</div><div class="why">${esc(w.rule)}</div></div>`).join('');
  const groups = {};
  for (const f of S.muniFields) { if (m[f.key] === undefined || m[f.key] === null || f.hidden) continue; (groups[f.group] ||= []).push(f); }
  const statsHtml = Object.entries(groups).map(([g, fs]) => `<div class="card"><div class="ctitle">${esc(g)}</div><div class="kv">${fs.map(f => `<div title="${esc(f.desc || '')}">${esc(f.label)}</div><div>${fmt(m[f.key], f.unit)}${f.nat !== undefined && f.nat !== null ? ` <span class="sub">(CH ${fmt(f.nat, f.unit)})</span>` : ''}</div>`).join('')}</div></div>`).join('');
  const party = m.parties ? bars(m.parties.map(p => ({ label: p.name, v: p.v, nat: p.nat, color: p.color, txt: fmt(p.v, '%') })), { max: 60 }) : '';
  modal(`
    <div style="display:flex;gap:14px;align-items:center">
      <div style="width:56px;height:56px;border-radius:50%;background:${civ.color};border:3px solid ${civ.color2 || '#fff'};display:flex;align-items:center;justify-content:center;font:bold 24px Georgia;color:${civ.color2 || '#fff'}">${citySize(m.pop)}</div>
      <div><h1>${esc(m.name)}</h1><div class="sub">${esc(civ.name || m.canton)} · ${esc(m.district_name || '')} · ${esc(m.lang_label || '')} · ${fmt(m.pop)} Einwohner · ${fmt(m.area_km2, 'km²')}
      ${m.capital === 'federal' ? ' · ★ Bundesstadt' : m.capital ? ' · ✦ Kantonshauptort' : ''}</div></div>
    </div>
    <div class="yrow" style="margin-top:12px">${['food', 'prod', 'gold', 'sci', 'cult', 'faith'].map(k => `<span class="ychip" style="color:${YCOL[k]}" title="${esc(S.meta.yield_desc?.[k] || '')}">${ICON[k]} ${y[k] ?? 0}</span>`).join('')}
      <span class="ychip">💼 ${fmt(m.jobs)} Arbeitsplätze</span>${m.gdp_mchf ? `<span class="ychip">BIP ≈ ${fmt(m.gdp_mchf * 1e6)} CHF</span>` : ''}</div>
    ${highlights ? `<ul>${highlights}</ul>` : ''}
    <h2>Bezirke</h2><div class="sub" style="margin-bottom:6px">Ein Bezirk entsteht, wenn der Anteil der lokalen Arbeitsplätze in einer Branche weit über dem Schweizer Anteil liegt (Standortquotient) oder wenn hier eine reale Institution ansässig ist.</div>
    <div class="grid3">${dists}</div>
    <h2>Bürger</h2><div class="sub">Jedes Symbol steht für rund ${fmt(m.cit_per)} Beschäftigte, nach Branche der lokalen Arbeitsplätze (STATENT). Weisse Linie = Schweizer Anteil.</div>
    <div class="citizens">${citIcons}</div>${citBars}
    ${bld ? `<h2>Gebäude</h2><div class="grid3">${bld}</div>` : ''}
    ${wond ? `<h2>Weltwunder</h2><div class="grid3">${wond}</div>` : ''}
    ${party ? `<h2>Regierung</h2><div class="sub">Nationalrat 2023, Parteistärke hier im Vergleich zur Schweiz (weisse Linie)</div>${party}` : ''}
    ${m.votes?.length ? `<h3>Volksabstimmungen (Ja-Anteil in %)</h3>${bars(m.votes.map(v => ({ label: v.t, v: v.v, nat: v.nat, color: v.v >= 50 ? '#4caf50' : '#c0392b', txt: fmt(v.v, '%'), title: v.t })), { max: 100, cols: '260px 1fr 60px' })}` : ''}
    <h2>Statistiken</h2><div class="grid3">${statsHtml}</div>
    <p class="src">Alle Werte stammen aus der amtlichen Statistik; die vollständige Quellenliste unter «?». Die Erträge sind SwissCiv-Umrechnungen: ${esc(S.meta.yield_rule || '')}</p>`);
  $$('[data-w]').forEach(el => el.onclick = () => openWonder(S.wonders.find(w => w.name === el.dataset.w)));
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
      for (const v of A.vehicles) {
        const r = v.r; if (r.bb[2] < e0 || r.bb[0] > e1 || r.bb[3] < n0 || r.bb[1] > n1) continue;
        if (r.k === 'tram' && rad < 6) continue;
        const [E, N, tx, ty] = polyAt(r.p, r.cum, v.s); if (!onScreen(E, N)) continue;
        const [x, y] = w2s(E, N), lw = (r.k === 'tram' ? 0.5 : 1) * len / sc;
        const [xb, yb] = w2s(E - v.dir * tx * lw, N - v.dir * ty * lw);
        g.strokeStyle = 'rgba(0,0,0,.35)'; g.lineWidth = wid + 1.5; g.beginPath(); g.moveTo(xb, yb); g.lineTo(x, y); g.stroke();
        g.strokeStyle = VCOL[r.k]; g.lineWidth = wid; g.beginPath(); g.moveTo(xb, yb); g.lineTo(x, y); g.stroke();
        g.fillStyle = '#fff'; g.beginPath(); g.arc(x, y, wid * 0.42, 0, 7); g.fill();
        if (night > 0.3) { g.globalAlpha = night * 0.8; g.drawImage(GLOW, x - wid * 3, y - wid * 3, wid * 6, wid * 6); g.globalAlpha = 1; }
      }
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
    g.save(); g.globalAlpha = fadeA * 0.35; g.translate(x + alt * 14, y + alt * 18); g.rotate(-pl.hd + (pl.arr ? Math.PI : 0) + Math.PI / 4);
    g.font = `${s}px serif`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillStyle = '#000'; g.fillText('✈', 0, 0); g.restore();
    g.save(); g.globalAlpha = fadeA; g.translate(x, y); g.rotate(-pl.hd + (pl.arr ? Math.PI : 0) + Math.PI / 4);
    g.font = `${s}px serif`; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillStyle = '#fff'; g.fillText('✈', 0, 0); g.restore();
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
    if (S.dirty) { S.dirty = false; renderStatic(); }
    mainCtx.clearRect(0, 0, S.W, S.H);
    mainCtx.drawImage(baseCv, 0, 0, S.W, S.H);
    drawAnim();
    mainCtx.drawImage(topCv, 0, 0, S.W, S.H);
    ctx = mainCtx; drawHover(S.rad || 5); drawSelPulse();
    updateClock();
  }
  requestAnimationFrame(frame);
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
  for (const el of $$('#toggles input')) { S.tg[el.id.slice(3)] = el.checked; el.onchange = () => { S.tg[el.id.slice(3)] = el.checked; draw(); }; }
  $('#btn-advisors').onclick = () => openAdvisors();
  $('#btn-explorer').onclick = () => openExplorer();
  $('#btn-civs').onclick = () => openCivs();
  $('#btn-help').onclick = () => openHelp();
  $('#btn-tour').onclick = () => startTour();
  window.addEventListener('resize', resize);
  // fit Switzerland
  S.W = cv.clientWidth; S.H = cv.clientHeight;
  S.cam.scale = Math.min(S.W / 370000, S.H / 235000) * 0.95; S.cam.E = 2660000; S.cam.N = 1185000;
  const p = new URLSearchParams(location.search);
  setLens(S.allLenses.some(L => L.key === p.get('lens')) ? p.get('lens') : 'terrain');
  resize();
  requestAnimationFrame(frame);
  $('#loading').remove();
  if (p.get('city')) openCity(+p.get('city'));
}
boot();
