/* SwissCiv art: procedurally painted sprites for the terrain view (mountains, forests, hills, fields, towns).
   Everything is drawn once into off-screen canvases at load time and then blitted per hex. */
'use strict';

const ART = (() => {
  const RS = 96;                        // hex radius in sprite pixels
  const SQ = Math.sqrt(3);
  function rng(seed) { let a = seed >>> 0; return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
  function canvas(w, h) { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; }
  // sprite with origin at the hex centre; ox/oy = centre position inside the canvas (fractions)
  function mk(w, h, fn, ox = 0.5, oy = 0.5) { const c = canvas(Math.ceil(w), Math.ceil(h)); const g = c.getContext('2d'); g.translate(w * ox, h * oy); fn(g); c.ox = ox; c.oy = oy; return c; }
  function hexPath(g, r) { g.beginPath(); for (let k = 0; k < 6; k++) { const a = Math.PI / 180 * (30 + 60 * k); g.lineTo(r * Math.cos(a), r * Math.sin(a)); } g.closePath(); }
  function inHex(x, y, r) { x = Math.abs(x); y = Math.abs(y); return y <= r * 0.5 + (r * SQ / 2 - x) * (1 / SQ) && x <= r * SQ / 2 && y <= r; }
  const lerp = (a, b, t) => a + (b - a) * t;
  function mix(c1, c2, t) { const p = s => [1, 3, 5].map(i => parseInt(s.slice(i, i + 2), 16)); const a = p(c1), b = p(c2); return `rgb(${a.map((v, k) => Math.round(lerp(v, b[k], t))).join(',')})`; }

  // ---------- mountains ----------
  function peak(g, r, cx, by, h, w, snow, tone) {
    const ax = cx + (r() - 0.5) * w * 0.25, ay = by - h;
    // jagged ridge from apex down the middle
    const ridge = [[ax, ay]]; let rx = ax, ry = ay; const steps = 5;
    for (let s = 1; s <= steps; s++) { ry = lerp(ay, by, s / steps); rx = lerp(ax, cx + w * 0.12, s / steps) + (r() - 0.5) * w * 0.18; ridge.push([rx, ry]); }
    const L = [cx - w, by], Rr = [cx + w, by];
    // base shadow
    g.fillStyle = 'rgba(40,30,20,.28)'; g.beginPath(); g.ellipse(cx + w * 0.15, by + 2, w * 1.05, w * 0.22, 0, 0, Math.PI * 2); g.fill();
    // lit (west) face
    const lit = g.createLinearGradient(cx - w, ay, cx, by); lit.addColorStop(0, tone.lit2); lit.addColorStop(1, tone.lit);
    g.fillStyle = lit; g.beginPath(); g.moveTo(L[0], L[1]); g.lineTo(ax, ay); ridge.forEach(p => g.lineTo(p[0], p[1])); g.closePath(); g.fill();
    // shaded (east) face
    const sh = g.createLinearGradient(cx, ay, cx + w, by); sh.addColorStop(0, tone.dark); sh.addColorStop(1, tone.dark2);
    g.fillStyle = sh; g.beginPath(); g.moveTo(ax, ay); g.lineTo(Rr[0], Rr[1]); for (let k = ridge.length - 1; k >= 0; k--) g.lineTo(ridge[k][0], ridge[k][1]); g.closePath(); g.fill();
    // strata strokes on the lit face
    g.strokeStyle = 'rgba(60,45,35,.28)'; g.lineWidth = 1.4;
    for (let k = 0; k < 4; k++) { const t = 0.35 + r() * 0.55, y = lerp(ay, by, t), x0 = lerp(ax, L[0], t) + w * 0.1, x1 = lerp(ax, ridge[Math.min(5, Math.round(t * 5))][0], 1) - w * 0.05; g.beginPath(); g.moveTo(x0, y); g.lineTo(lerp(x0, x1, 0.55 + r() * 0.3), y - h * 0.06); g.stroke(); }
    // snow cap
    if (snow > 0) {
      const t = snow; // fraction of height covered
      const yl = lerp(ay, by, t);
      const xl = lerp(ax, L[0], t), xr = lerp(ax, Rr[0], t);
      g.save(); g.beginPath(); g.moveTo(L[0], L[1]); g.lineTo(ax, ay); g.lineTo(Rr[0], Rr[1]); g.closePath(); g.clip();
      // jagged lower edge
      const pts = []; const n = 6; for (let k = 0; k <= n; k++) { const x = lerp(xl, xr, k / n); pts.push([x, yl + (k % 2 ? h * 0.1 : -h * 0.02) + (r() - 0.5) * h * 0.06]); }
      g.fillStyle = '#f6f8fa'; g.beginPath(); g.moveTo(ax, ay - 2); pts.forEach(p => g.lineTo(p[0], p[1])); g.closePath(); g.fill();
      g.fillStyle = 'rgba(120,150,185,.55)'; g.beginPath(); g.moveTo(ax, ay - 2); for (let k = ridge.length - 1; k >= 0; k--) if (ridge[k][1] <= yl + h * 0.08) g.lineTo(ridge[k][0], ridge[k][1]); g.lineTo(pts[n][0], pts[n][1]); g.lineTo(Rr[0], Rr[1]); g.lineTo(xr + w, ay); g.closePath(); g.fill();
      g.restore();
    }
    // outline
    g.strokeStyle = 'rgba(45,35,28,.75)'; g.lineWidth = 2; g.lineJoin = 'round';
    g.beginPath(); g.moveTo(L[0], L[1]); g.lineTo(ax, ay); g.lineTo(Rr[0], Rr[1]); g.stroke();
    g.strokeStyle = 'rgba(45,35,28,.35)'; g.lineWidth = 1.2; g.beginPath(); ridge.forEach((p, k) => k ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.stroke();
  }
  const ROCK = { lit: '#9b8f7e', lit2: '#b9ad99', dark: '#5f564b', dark2: '#4a433a' };
  const ROCKG = { lit: '#8b8b7a', lit2: '#aaa996', dark: '#565a50', dark2: '#454840' };
  function mountains(seed, snow, big) {
    const r = rng(seed);
    return mk(RS * 2.6, RS * 2.9, g => {
      const n = big ? 3 : 2 + (r() < 0.5 ? 1 : 0);
      const ps = [];
      for (let k = 0; k < n; k++) {
        const h = RS * (big ? 1.25 : 0.95) * (0.75 + r() * 0.45) * (k === 0 ? 1.12 : 0.92);
        ps.push({ cx: (k === 0 ? 0 : (k % 2 ? -1 : 1) * RS * (0.38 + r() * 0.2)), by: RS * (0.42 + (k ? 0.12 + r() * 0.12 : 0)), h, w: h * (0.55 + r() * 0.12) });
      }
      ps.sort((a, b) => a.by - b.by);
      for (const p of ps) peak(g, r, p.cx, p.by, p.h, p.w, snow ? (big ? 0.5 : 0.36) * (0.8 + r() * 0.4) : 0, r() < 0.5 ? ROCK : ROCKG);
    }, 0.5, 0.62);
  }

  // ---------- trees ----------
  function conifer(g, x, y, s, r) {
    g.fillStyle = 'rgba(20,35,15,.3)'; g.beginPath(); g.ellipse(x + s * 0.25, y + s * 0.1, s * 0.55, s * 0.18, 0, 0, 7); g.fill();
    g.fillStyle = '#4a3423'; g.fillRect(x - s * 0.07, y - s * 0.25, s * 0.14, s * 0.3);
    const tiers = 3; const dk = ['#1f4a2a', '#235230', '#1b4026'][Math.floor(r() * 3)];
    for (let t = 0; t < tiers; t++) {
      const ty = y - s * (0.2 + t * 0.42), tw = s * (0.62 - t * 0.14), th = s * 0.7;
      g.fillStyle = dk; g.beginPath(); g.moveTo(x, ty - th); g.lineTo(x + tw, ty); g.lineTo(x - tw, ty); g.closePath(); g.fill();
      g.fillStyle = 'rgba(150,200,110,.28)'; g.beginPath(); g.moveTo(x, ty - th); g.lineTo(x - tw, ty); g.lineTo(x - tw * 0.1, ty); g.closePath(); g.fill();
    }
    g.strokeStyle = 'rgba(10,25,10,.55)'; g.lineWidth = 1; g.beginPath(); g.moveTo(x, y - s * 1.75); g.lineTo(x + s * 0.62, y - s * 0.2); g.lineTo(x - s * 0.62, y - s * 0.2); g.closePath(); g.stroke();
  }
  function broadleaf(g, x, y, s, r) {
    g.fillStyle = 'rgba(20,35,15,.3)'; g.beginPath(); g.ellipse(x + s * 0.3, y + s * 0.05, s * 0.6, s * 0.2, 0, 0, 7); g.fill();
    g.fillStyle = '#4a3423'; g.fillRect(x - s * 0.07, y - s * 0.45, s * 0.14, s * 0.5);
    const base = ['#3f7a2e', '#4c8a34', '#5a8f2f'][Math.floor(r() * 3)];
    const blobs = [[0, -0.95, 0.5], [-0.32, -0.7, 0.38], [0.32, -0.72, 0.38]];
    for (const [dx, dy, rr] of blobs) { g.fillStyle = base; g.beginPath(); g.arc(x + dx * s, y + dy * s, rr * s, 0, 7); g.fill(); }
    g.fillStyle = 'rgba(200,240,140,.3)'; g.beginPath(); g.arc(x - s * 0.15, y - s * 1.08, s * 0.26, 0, 7); g.fill();
    g.strokeStyle = 'rgba(15,35,10,.5)'; g.lineWidth = 1; g.beginPath(); g.arc(x, y - s * 0.95, s * 0.5, Math.PI * 0.9, Math.PI * 2.1); g.stroke();
  }
  function forest(seed, kind) { // kind 0 conifer, 1 broadleaf, 2 mixed
    const r = rng(seed);
    return mk(RS * 2.2, RS * 2.4, g => {
      const pts = []; let tries = 0;
      const n = 9 + Math.floor(r() * 5);
      while (pts.length < n && tries++ < 400) { const x = (r() * 2 - 1) * RS * 0.72, y = (r() * 2 - 1) * RS * 0.62 + RS * 0.15; if (!inHex(x, y, RS * 0.86)) continue; if (pts.some(p => Math.hypot(p[0] - x, p[1] - y) < RS * 0.2)) continue; pts.push([x, y]); }
      pts.sort((a, b) => a[1] - b[1]);
      for (const [x, y] of pts) { const s = RS * (0.2 + r() * 0.07); (kind === 0 || (kind === 2 && r() < 0.5)) ? conifer(g, x, y, s, r) : broadleaf(g, x, y, s * 0.95, r); }
    }, 0.5, 0.55);
  }

  // ---------- hills, grass, shrubs ----------
  function hills(seed) {
    const r = rng(seed);
    return mk(RS * 2.2, RS * 2.2, g => {
      const n = 2 + Math.floor(r() * 2); const hs = [];
      for (let k = 0; k < n; k++) hs.push([(r() - 0.5) * RS * 0.9, (r() - 0.3) * RS * 0.7, RS * (0.36 + r() * 0.2)]);
      hs.sort((a, b) => a[1] - b[1]);
      for (const [x, y, w] of hs) {
        const h = w * 0.62;
        g.fillStyle = 'rgba(40,30,10,.25)'; g.beginPath(); g.ellipse(x + w * 0.15, y + 2, w * 1.05, h * 0.2, 0, 0, 7); g.fill();
        const gr = g.createLinearGradient(x - w, y - h, x + w, y); gr.addColorStop(0, 'rgba(255,248,200,.42)'); gr.addColorStop(0.5, 'rgba(160,140,70,.12)'); gr.addColorStop(1, 'rgba(50,38,15,.42)');
        g.fillStyle = gr; g.beginPath(); g.moveTo(x - w, y); g.bezierCurveTo(x - w * 0.6, y - h * 1.25, x + w * 0.5, y - h * 1.3, x + w, y); g.closePath(); g.fill();
        g.strokeStyle = 'rgba(60,45,20,.5)'; g.lineWidth = 1.6; g.beginPath(); g.moveTo(x - w, y); g.bezierCurveTo(x - w * 0.6, y - h * 1.25, x + w * 0.5, y - h * 1.3, x + w, y); g.stroke();
        g.strokeStyle = 'rgba(70,90,30,.35)'; g.lineWidth = 1; for (let k = 0; k < 3; k++) { const tx = x + (r() - 0.5) * w, ty = y - h * (0.2 + r() * 0.4); g.beginPath(); g.moveTo(tx - 3, ty); g.lineTo(tx, ty - 5); g.lineTo(tx + 3, ty); g.stroke(); }
      }
    });
  }
  function tufts(seed, col, n = 10) {
    const r = rng(seed);
    return mk(RS * 2, RS * 2, g => {
      g.strokeStyle = col; g.lineWidth = 1.6; g.lineCap = 'round';
      for (let k = 0; k < n; k++) { const x = (r() * 2 - 1) * RS * 0.75, y = (r() * 2 - 1) * RS * 0.7; if (!inHex(x, y, RS * 0.85)) continue; g.beginPath(); g.moveTo(x - 4, y); g.lineTo(x - 1, y - 7); g.moveTo(x, y); g.lineTo(x + 1, y - 9); g.moveTo(x + 4, y); g.lineTo(x + 3, y - 6); g.stroke(); }
    });
  }
  function shrubs(seed) {
    const r = rng(seed);
    return mk(RS * 2, RS * 2, g => {
      for (let k = 0; k < 9; k++) { const x = (r() * 2 - 1) * RS * 0.75, y = (r() * 2 - 1) * RS * 0.7; if (!inHex(x, y, RS * 0.85)) continue; const s = 4 + r() * 4;
        g.fillStyle = 'rgba(40,40,20,.25)'; g.beginPath(); g.ellipse(x + 2, y + 2, s * 1.2, s * 0.4, 0, 0, 7); g.fill();
        g.fillStyle = r() < 0.5 ? '#6f7a48' : '#7d7a50'; g.beginPath(); g.arc(x, y - s * 0.4, s, 0, 7); g.fill(); g.fillStyle = 'rgba(255,255,220,.25)'; g.beginPath(); g.arc(x - s * 0.3, y - s * 0.7, s * 0.45, 0, 7); g.fill(); }
    });
  }

  // ---------- hex-filling textures (fields, vineyards, glacier, water) ----------
  // ground textures fade out towards the hex edge so neighbouring fields blend instead of showing the grid
  function hexTex(seed, fn) { return mk(RS * 2, RS * 2, g => { g.save(); hexPath(g, RS + 0.5); g.clip(); fn(g, rng(seed)); g.restore();
    g.globalCompositeOperation = 'destination-in'; const m = g.createRadialGradient(0, 0, RS * 0.62, 0, 0, RS * 1.0);
    m.addColorStop(0, 'rgba(0,0,0,1)'); m.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = m; g.fillRect(-RS, -RS, RS * 2, RS * 2); g.globalCompositeOperation = 'source-over'; }); }
  const FIELD = ['#d8b85a', '#c9a547', '#a9b252', '#8fa84a', '#bf9152', '#e2cb76', '#7f9c45', '#b8b35e', '#cfae5e'];
  function farm(seed) {
    return hexTex(seed, (g, r) => {
      g.rotate((r() - 0.5) * 0.9);
      const cell = RS * (0.32 + r() * 0.12);
      for (let y = -RS * 1.3; y < RS * 1.3; y += cell * (0.7 + r() * 0.5)) {
        const hh = cell * (0.7 + r() * 0.5); let x = -RS * 1.4;
        while (x < RS * 1.4) { const ww = cell * (0.7 + r() * 1.1); g.fillStyle = FIELD[Math.floor(r() * FIELD.length)]; g.fillRect(x, y, ww, hh);
          if (r() < 0.6) { g.strokeStyle = 'rgba(90,70,30,.18)'; g.lineWidth = 1; for (let s = 3; s < ww; s += 4) { g.beginPath(); g.moveTo(x + s, y + 1); g.lineTo(x + s, y + hh - 1); g.stroke(); } }
          g.strokeStyle = 'rgba(80,62,30,.45)'; g.lineWidth = 1.5; g.strokeRect(x, y, ww, hh); x += ww; }
      }
      g.setTransform(1, 0, 0, 1, RS, RS);
      // hedgerow trees
      for (let k = 0; k < 4; k++) { const x = (r() - 0.5) * RS * 1.3, y = (r() - 0.5) * RS * 1.2; g.fillStyle = '#3f6e2c'; g.beginPath(); g.arc(x, y, 4 + r() * 3, 0, 7); g.fill(); }
      // farmhouse
      if (r() < 0.8) { const x = (r() - 0.5) * RS * 0.6, y = (r() - 0.5) * RS * 0.5; house(g, x, y, 9, '#e9dcc3', '#a8432c'); }
    });
  }
  function pasture(seed) {
    return hexTex(seed, (g, r) => {
      for (let k = 0; k < 6; k++) { g.fillStyle = r() < 0.5 ? 'rgba(170,200,90,.35)' : 'rgba(90,130,50,.25)'; g.beginPath(); g.ellipse((r() - 0.5) * RS * 1.4, (r() - 0.5) * RS * 1.4, RS * (0.25 + r() * 0.3), RS * (0.15 + r() * 0.2), r() * 3, 0, 7); g.fill(); }
      g.strokeStyle = 'rgba(110,80,45,.6)'; g.lineWidth = 1.4; g.setLineDash([5, 3]);
      for (let k = 0; k < 2; k++) { g.beginPath(); const y = (r() - 0.5) * RS; g.moveTo(-RS, y); g.lineTo(RS, y + (r() - 0.5) * RS * 0.6); g.stroke(); }
      g.setLineDash([]);
      for (let k = 0; k < 5; k++) cow(g, (r() - 0.5) * RS * 1.2, (r() - 0.5) * RS * 1.1);
    });
  }
  function cow(g, x, y) { g.fillStyle = 'rgba(30,20,10,.25)'; g.beginPath(); g.ellipse(x + 1, y + 3, 6, 2, 0, 0, 7); g.fill(); g.fillStyle = '#fbf7ee'; g.fillRect(x - 5, y - 3, 10, 5); g.fillStyle = '#6b4a2e'; g.fillRect(x - 2, y - 3, 4, 3); g.fillRect(x + 4, y - 4, 3, 3); }
  function vineyard(seed) {
    return hexTex(seed, (g, r) => {
      g.fillStyle = 'rgba(150,140,70,.35)'; g.fillRect(-RS, -RS, RS * 2, RS * 2);
      g.rotate(-0.35 + (r() - 0.5) * 0.3);
      for (let y = -RS * 1.3; y < RS * 1.3; y += 7) { g.strokeStyle = 'rgba(60,90,30,.9)'; g.lineWidth = 2.2; g.setLineDash([3, 2]); g.beginPath(); g.moveTo(-RS * 1.4, y); g.lineTo(RS * 1.4, y); g.stroke(); }
      g.setLineDash([]); g.setTransform(1, 0, 0, 1, RS, RS);
      for (let k = 0; k < 6; k++) { g.fillStyle = '#6b2a5c'; g.beginPath(); g.arc((r() - 0.5) * RS * 1.2, (r() - 0.5) * RS * 1.2, 2.5, 0, 7); g.fill(); }
    });
  }
  function orchard(seed) {
    return hexTex(seed, (g, r) => {
      const sp = 15;
      for (let y = -RS; y < RS; y += sp) for (let x = -RS + ((y / sp) % 2 ? sp / 2 : 0); x < RS; x += sp) {
        g.fillStyle = 'rgba(20,35,10,.25)'; g.beginPath(); g.ellipse(x + 2, y + 3, 5, 2, 0, 0, 7); g.fill();
        g.fillStyle = r() < 0.5 ? '#4f8a30' : '#5d9435'; g.beginPath(); g.arc(x, y, 4.5, 0, 7); g.fill();
        if (r() < 0.4) { g.fillStyle = '#d9472c'; g.beginPath(); g.arc(x + 1, y - 1, 1.3, 0, 7); g.fill(); }
      }
    });
  }
  function glacier(seed) {
    return hexTex(seed, (g, r) => {
      const gr = g.createLinearGradient(-RS, -RS, RS, RS); gr.addColorStop(0, '#f4fafd'); gr.addColorStop(1, '#bcd8e8'); g.fillStyle = gr; g.fillRect(-RS, -RS, RS * 2, RS * 2);
      g.strokeStyle = 'rgba(80,130,170,.55)'; g.lineWidth = 1.5;
      for (let k = 0; k < 9; k++) { const x = (r() - 0.5) * RS * 1.6, y = (r() - 0.5) * RS * 1.6, l = RS * (0.15 + r() * 0.2); g.beginPath(); g.moveTo(x - l, y); g.quadraticCurveTo(x, y + 4 * (r() - 0.5) * 2, x + l, y - 2); g.stroke(); }
      g.fillStyle = 'rgba(255,255,255,.5)'; for (let k = 0; k < 6; k++) { g.beginPath(); g.ellipse((r() - 0.5) * RS * 1.5, (r() - 0.5) * RS * 1.5, RS * 0.2, RS * 0.06, -0.3, 0, 7); g.fill(); }
    });
  }
  function snowfield(seed) {
    return hexTex(seed, (g, r) => {
      g.fillStyle = 'rgba(255,255,255,.35)'; for (let k = 0; k < 8; k++) { g.beginPath(); g.ellipse((r() - 0.5) * RS * 1.6, (r() - 0.5) * RS * 1.6, RS * (0.2 + r() * 0.2), RS * 0.07, -0.2, 0, 7); g.fill(); }
      g.fillStyle = 'rgba(110,130,150,.25)'; for (let k = 0; k < 5; k++) { g.beginPath(); g.arc((r() - 0.5) * RS * 1.4, (r() - 0.5) * RS * 1.4, 3 + r() * 4, 0, 7); g.fill(); }
    });
  }
  function waves(seed) {
    return mk(RS * 2, RS * 2, g => {
      const r = rng(seed); g.strokeStyle = 'rgba(220,240,255,.35)'; g.lineWidth = 1.6; g.lineCap = 'round';
      for (let k = 0; k < 6; k++) { const x = (r() - 0.5) * RS * 1.3, y = (r() - 0.5) * RS * 1.2; if (!inHex(x, y, RS * 0.8)) continue; g.beginPath(); g.moveTo(x - 9, y); g.quadraticCurveTo(x - 4.5, y - 5, x, y); g.quadraticCurveTo(x + 4.5, y - 5, x + 9, y); g.stroke(); }
    });
  }
  function marsh(seed) {
    return mk(RS * 2, RS * 2, g => {
      const r = rng(seed);
      for (let k = 0; k < 4; k++) { g.fillStyle = 'rgba(70,120,140,.45)'; g.beginPath(); g.ellipse((r() - 0.5) * RS, (r() - 0.5) * RS, RS * 0.2, RS * 0.08, 0, 0, 7); g.fill(); }
      g.strokeStyle = '#4d6b35'; g.lineWidth = 1.4; for (let k = 0; k < 14; k++) { const x = (r() - 0.5) * RS * 1.3, y = (r() - 0.5) * RS * 1.2; g.beginPath(); g.moveTo(x, y); g.lineTo(x + (r() - 0.5) * 4, y - 10); g.stroke(); }
    });
  }

  // ---------- buildings ----------
  function house(g, x, y, s, wall, roof) {
    g.fillStyle = 'rgba(20,15,10,.3)'; g.beginPath(); g.ellipse(x + s * 0.5, y + s * 0.15, s * 1.1, s * 0.3, 0, 0, 7); g.fill();
    g.fillStyle = wall; g.fillRect(x - s * 0.7, y - s * 0.7, s * 1.4, s * 0.8);
    g.fillStyle = 'rgba(0,0,0,.18)'; g.fillRect(x + s * 0.2, y - s * 0.7, s * 0.5, s * 0.8);
    g.fillStyle = roof; g.beginPath(); g.moveTo(x - s * 0.85, y - s * 0.65); g.lineTo(x - s * 0.1, y - s * 1.35); g.lineTo(x + s * 0.85, y - s * 1.2); g.lineTo(x + s * 0.85, y - s * 0.65); g.closePath(); g.fill();
    g.fillStyle = 'rgba(255,255,255,.18)'; g.beginPath(); g.moveTo(x - s * 0.85, y - s * 0.65); g.lineTo(x - s * 0.1, y - s * 1.35); g.lineTo(x - s * 0.1, y - s * 0.65); g.closePath(); g.fill();
    g.strokeStyle = 'rgba(30,20,15,.6)'; g.lineWidth = 0.8; g.strokeRect(x - s * 0.7, y - s * 0.7, s * 1.4, s * 0.8);
    g.fillStyle = 'rgba(40,50,60,.7)'; g.fillRect(x - s * 0.45, y - s * 0.45, s * 0.25, s * 0.22); g.fillRect(x + s * 0.05, y - s * 0.45, s * 0.25, s * 0.22);
  }
  function tower(g, x, y, w, h, col) {
    g.fillStyle = 'rgba(20,15,10,.3)'; g.beginPath(); g.ellipse(x + w * 0.6, y + 2, w * 1.1, w * 0.35, 0, 0, 7); g.fill();
    g.fillStyle = col; g.fillRect(x - w / 2, y - h, w, h);
    g.fillStyle = 'rgba(0,0,0,.25)'; g.fillRect(x + w * 0.1, y - h, w * 0.4, h);
    g.fillStyle = 'rgba(255,255,255,.25)'; g.fillRect(x - w / 2, y - h, w, 2.5);
    g.fillStyle = 'rgba(30,45,60,.55)'; for (let yy = y - h + 6; yy < y - 4; yy += 5) for (let xx = x - w / 2 + 2; xx < x + w / 2 - 2; xx += 4) g.fillRect(xx, yy, 2, 2.5);
    g.strokeStyle = 'rgba(20,20,25,.6)'; g.lineWidth = 0.8; g.strokeRect(x - w / 2, y - h, w, h);
  }
  function church(g, x, y, s) {
    house(g, x, y, s, '#efe6d3', '#7a4a32');
    g.fillStyle = '#efe6d3'; g.fillRect(x + s * 0.55, y - s * 2, s * 0.5, s * 2.05); g.fillStyle = 'rgba(0,0,0,.15)'; g.fillRect(x + s * 0.8, y - s * 2, s * 0.25, s * 2.05);
    g.fillStyle = '#3d5c58'; g.beginPath(); g.moveTo(x + s * 0.5, y - s * 2); g.lineTo(x + s * 0.8, y - s * 2.9); g.lineTo(x + s * 1.1, y - s * 2); g.closePath(); g.fill();
  }
  const WALLS = ['#eadfc9', '#e3d3b5', '#d9cdb8', '#f0e8d8', '#dccbb0'], ROOFS = ['#a8432c', '#b5532f', '#8e3b28', '#9a5a3a', '#7c3f30', '#5d5a5a'];
  function town(seed, level) { // 1..6: hamlet .. metropolis
    const r = rng(seed);
    return mk(RS * 2.2, RS * 2.6, g => {
      // paved ground
      const rad = RS * (0.35 + level * 0.09);
      g.fillStyle = 'rgba(150,140,125,.55)'; g.beginPath(); for (let k = 0; k < 10; k++) { const a = k / 10 * Math.PI * 2, rr = rad * (0.75 + r() * 0.35); g.lineTo(Math.cos(a) * rr, Math.sin(a) * rr * 0.8 + RS * 0.1); } g.closePath(); g.fill();
      g.strokeStyle = 'rgba(235,225,200,.5)'; g.lineWidth = 2; for (let k = 0; k < 3; k++) { const a = r() * Math.PI; g.beginPath(); g.moveTo(-Math.cos(a) * rad, -Math.sin(a) * rad * 0.8 + RS * 0.1); g.lineTo(Math.cos(a) * rad, Math.sin(a) * rad * 0.8 + RS * 0.1); g.stroke(); }
      const items = [];
      const nh = Math.round(5 + level * 5);
      for (let k = 0; k < nh; k++) { const a = r() * Math.PI * 2, d = Math.sqrt(r()) * rad * 0.92; items.push({ x: Math.cos(a) * d, y: Math.sin(a) * d * 0.8 + RS * 0.1, t: 'h', d }); }
      const nt = level >= 3 ? Math.round((level - 2) * 2.5) : 0;
      for (let k = 0; k < nt; k++) { const a = r() * Math.PI * 2, d = Math.sqrt(r()) * rad * 0.45; items.push({ x: Math.cos(a) * d, y: Math.sin(a) * d * 0.8 + RS * 0.1, t: 't', d }); }
      items.push({ x: (r() - 0.5) * rad * 0.4, y: RS * 0.1 + (r() - 0.5) * rad * 0.3, t: 'c' });
      items.sort((a, b) => a.y - b.y);
      for (const it of items) {
        if (it.t === 'h') house(g, it.x, it.y, RS * (0.085 + r() * 0.03) * (1 + level * 0.04), WALLS[Math.floor(r() * WALLS.length)], ROOFS[Math.floor(r() * ROOFS.length)]);
        else if (it.t === 't') tower(g, it.x, it.y, RS * (0.12 + r() * 0.06), RS * (0.35 + r() * 0.25) * (0.7 + level * 0.12), ['#9fb3c4', '#b8c2c8', '#8ea3b3', '#c9c1b0'][Math.floor(r() * 4)]);
        else church(g, it.x, it.y, RS * 0.12);
      }
    }, 0.5, 0.55);
  }
  function industry(seed) {
    const r = rng(seed);
    return mk(RS * 2.2, RS * 2.4, g => {
      g.fillStyle = 'rgba(120,115,110,.5)'; g.beginPath(); g.ellipse(0, RS * 0.15, RS * 0.62, RS * 0.42, 0, 0, 7); g.fill();
      const items = []; for (let k = 0; k < 6; k++) items.push([(r() - 0.5) * RS * 0.9, RS * 0.15 + (r() - 0.5) * RS * 0.55]);
      items.sort((a, b) => a[1] - b[1]);
      for (const [x, y] of items) {
        const w = RS * (0.22 + r() * 0.12), h = RS * 0.16;
        g.fillStyle = 'rgba(20,15,10,.3)'; g.beginPath(); g.ellipse(x + w * 0.3, y + 2, w * 0.7, h * 0.3, 0, 0, 7); g.fill();
        g.fillStyle = ['#a7a29a', '#8f8b85', '#b5aa98'][Math.floor(r() * 3)]; g.fillRect(x - w / 2, y - h, w, h);
        g.fillStyle = '#6c6760'; const teeth = 3; for (let t = 0; t < teeth; t++) { const tx = x - w / 2 + t * w / teeth; g.beginPath(); g.moveTo(tx, y - h); g.lineTo(tx + w / teeth, y - h - h * 0.5); g.lineTo(tx + w / teeth, y - h); g.closePath(); g.fill(); }
        g.strokeStyle = 'rgba(20,20,20,.5)'; g.lineWidth = 0.8; g.strokeRect(x - w / 2, y - h, w, h);
      }
      const cx = (r() - 0.5) * RS * 0.4, cy = RS * 0.1; g.fillStyle = '#7d5a48'; g.fillRect(cx - 3, cy - RS * 0.55, 6, RS * 0.55); g.fillStyle = '#e8e8e8'; g.fillRect(cx - 3, cy - RS * 0.5, 6, 3);
    }, 0.5, 0.55);
  }
  function alp(seed) {
    const r = rng(seed);
    return mk(RS * 2, RS * 2, g => {
      const x = (r() - 0.5) * RS * 0.5, y = (r() - 0.5) * RS * 0.4;
      house(g, x, y, RS * 0.13, '#8a5a35', '#5b4a3a');
      for (let k = 0; k < 4; k++) cow(g, x + (r() - 0.5) * RS * 0.9, y + (r() - 0.3) * RS * 0.7);
    });
  }
  function quarry(seed) {
    return mk(RS * 2, RS * 2, g => {
      for (let k = 0; k < 3; k++) { g.fillStyle = ['#b7ada0', '#a0968a', '#8a8075'][k]; g.beginPath(); g.ellipse(0, k * 3, RS * (0.42 - k * 0.11), RS * (0.26 - k * 0.07), 0, 0, 7); g.fill(); g.strokeStyle = 'rgba(60,50,40,.5)'; g.lineWidth = 1; g.stroke(); }
    });
  }

  // ---------- hex shading and paper texture ----------
  const VIGNETTE = mk(RS * 2, RS * 2, g => {
    hexPath(g, RS); g.save(); g.clip();
    const gr = g.createRadialGradient(-RS * 0.2, -RS * 0.25, RS * 0.2, 0, 0, RS * 1.05); gr.addColorStop(0, 'rgba(255,250,225,.10)'); gr.addColorStop(0.65, 'rgba(0,0,0,0)'); gr.addColorStop(1, 'rgba(40,28,12,.26)');
    g.fillStyle = gr; g.fillRect(-RS, -RS, RS * 2, RS * 2); g.restore();
  });
  function paper() {
    const c = canvas(256, 256), g = c.getContext('2d'), r = rng(7);
    const im = g.createImageData(256, 256);
    for (let k = 0; k < im.data.length; k += 4) { const v = 128 + (r() - 0.5) * 40; im.data[k] = im.data[k + 1] = im.data[k + 2] = v; im.data[k + 3] = 255; }
    g.putImageData(im, 0, 0);
    for (let k = 0; k < 40; k++) { g.fillStyle = r() < 0.5 ? 'rgba(255,255,255,.06)' : 'rgba(0,0,0,.06)'; g.beginPath(); g.arc(r() * 256, r() * 256, 10 + r() * 40, 0, 7); g.fill(); }
    return c;
  }

  // ---------- build all variants ----------
  const V = 4;
  const A = {
    RS, VIGNETTE, PAPER: paper(),
    mtn: [0, 1].map(snow => [0, 1].map(big => Array.from({ length: V }, (_, k) => mountains(100 + k * 7 + snow * 31 + big * 59, snow, big)))),
    forest: [0, 1, 2].map(kind => Array.from({ length: V }, (_, k) => forest(300 + k * 11 + kind * 41, kind))),
    hills: Array.from({ length: V }, (_, k) => hills(500 + k)),
    tufts: Array.from({ length: V }, (_, k) => tufts(600 + k, 'rgba(55,85,30,.45)')),
    dry: Array.from({ length: V }, (_, k) => tufts(650 + k, 'rgba(110,95,50,.45)', 8)),
    shrubs: Array.from({ length: V }, (_, k) => shrubs(700 + k)),
    farm: Array.from({ length: 6 }, (_, k) => farm(800 + k)),
    pasture: Array.from({ length: V }, (_, k) => pasture(900 + k)),
    vine: Array.from({ length: V }, (_, k) => vineyard(1000 + k)),
    orchard: Array.from({ length: V }, (_, k) => orchard(1100 + k)),
    glacier: Array.from({ length: V }, (_, k) => glacier(1200 + k)),
    snow: Array.from({ length: V }, (_, k) => snowfield(1250 + k)),
    waves: Array.from({ length: V }, (_, k) => waves(1300 + k)),
    marsh: Array.from({ length: 2 }, (_, k) => marsh(1400 + k)),
    town: [1, 2, 3, 4, 5, 6].map(l => Array.from({ length: 3 }, (_, k) => town(1500 + l * 13 + k, l))),
    industry: Array.from({ length: 3 }, (_, k) => industry(1700 + k)),
    alp: Array.from({ length: V }, (_, k) => alp(1800 + k)),
    quarry: [quarry(1900)],
  };
  // draw sprite s with its hex centre at (x,y) for on-screen hex radius rad
  // sprites are cached pre-scaled per zoom bucket (steps of ~12%), so a frame never downsamples big images
  const DPR = () => window.devicePixelRatio || 1;
  function scaled(s, k) {
    const kp = k * DPR(); if (kp >= 0.9) return null;
    const b = Math.round(Math.log(kp) / Math.log(1.12)); const c = (s._c ||= new Map());
    let o = c.get(b);
    if (!o) {
      const f = Math.pow(1.12, b); let src = s, sw = s.width, sh = s.height;
      while (sw * 0.5 > s.width * f) { const t = canvas(Math.max(1, Math.round(sw / 2)), Math.max(1, Math.round(sh / 2))); t.getContext('2d').drawImage(src, 0, 0, t.width, t.height); src = t; sw = t.width; sh = t.height; }
      o = canvas(Math.max(1, Math.round(s.width * f)), Math.max(1, Math.round(s.height * f))); const g = o.getContext('2d'); g.imageSmoothingQuality = 'high'; g.drawImage(src, 0, 0, o.width, o.height);
      if (c.size > 40) c.clear(); c.set(b, o);
    }
    return o;
  }
  A.blit = (ctx, s, x, y, rad, mul = 1) => { const k = rad / RS * mul, w = s.width * k, h = s.height * k; ctx.drawImage(scaled(s, k) || s, x - w * s.ox, y - h * s.oy, w, h); };
  return A;
})();
