/* Tiny dependency-free canvas charts + effects. */
(function () {
  const DPR = () => Math.min(window.devicePixelRatio || 1, 2);

  // a throw-away surface for canvases that are not on screen (hidden tab): keeps the drawing math positive, shows nothing
  let _scratch = null;
  const SCRATCH = () => { if (!_scratch) { const c = document.createElement('canvas'); c.width = 300; c.height = 300; _scratch = c.getContext('2d'); } _scratch.setTransform(1, 0, 0, 1, 0, 0); return { ctx: _scratch, w: 300, h: 300 }; };
  function setup(canvas) {
    const r = canvas.getBoundingClientRect();
    if (r.width < 4 || r.height < 4) return SCRATCH();  // canvas on a hidden tab: draw nowhere (redrawn by ResizeObserver when shown)
    const d = DPR();
    const w = Math.max(1, Math.round(r.width * d)), h = Math.max(1, Math.round(r.height * d));
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    const ctx = canvas.getContext('2d');
    ctx.setTransform(d, 0, 0, d, 0, 0);
    return { ctx, w: r.width, h: r.height };
  }

  function niceTicks(min, max, n) {
    if (!isFinite(min) || !isFinite(max)) return [];
    if (min === max) { min -= 1; max += 1; }
    const span = max - min, step0 = span / n, mag = Math.pow(10, Math.floor(Math.log10(step0)));
    const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= step0) || step0;
    const out = [];
    for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) out.push(+v.toFixed(10));
    return out;
  }

  class LineChart {
    constructor(el, opts) {
      this.el = el; this.o = Object.assign({ yFmt: v => v, xFmt: t => new Date(t).toLocaleTimeString(), step: false, yMin: null }, opts);
      this.c = document.createElement('canvas'); el.appendChild(this.c);
      this.tip = document.createElement('div'); this.tip.className = 'tip'; el.appendChild(this.tip);
      this.nd = document.createElement('div'); this.nd.className = 'nodata'; this.nd.hidden = true; el.appendChild(this.nd);
      this.data = []; this.hover = null; this.anim = 0;
      new ResizeObserver(() => this.draw()).observe(el);
      this.c.addEventListener('mousemove', e => this.onMove(e));
      this.c.addEventListener('touchmove', e => { if (e.touches[0]) this.onMove(e.touches[0]); }, { passive: true });
      this.c.addEventListener('mouseleave', () => { this.hover = null; this.tip.classList.remove('on'); this.draw(); });
    }
    set(data, series, nodata) {
      this.data = data || []; if (series) this.o.series = series;
      this.nd.hidden = this.data.length > 1; this.nd.textContent = nodata || '—';
      const start = performance.now();
      const tick = now => { this.anim = Math.min(1, (now - start) / 600); this.draw(); if (this.anim < 1) requestAnimationFrame(tick); };
      if (!this._drawn) { this._drawn = true; requestAnimationFrame(tick); } else { this.anim = 1; this.draw(); }
    }
    geom() {
      const pad = { l: 52, r: 12, t: 10, b: 24 };
      const xs = this.data.map(d => d.t);
      let ys = [];
      for (const s of this.o.series) for (const d of this.data) if (d[s.k] != null && isFinite(d[s.k])) ys.push(d[s.k]);
      let y0 = ys.length ? Math.min(...ys) : 0, y1 = ys.length ? Math.max(...ys) : 1;
      if (this.o.yMin != null) y0 = Math.min(y0, this.o.yMin);
      const m = (y1 - y0) * 0.12 || Math.abs(y1) * 0.1 || 1; y0 -= m; y1 += m;
      if (this.o.yMin != null) y0 = Math.max(y0, this.o.yMin);
      return { pad, x0: Math.min(...xs), x1: Math.max(...xs), y0, y1 };
    }
    draw() {
      const { ctx, w, h } = setup(this.c);
      ctx.clearRect(0, 0, w, h);
      if (this.data.length < 2) return;
      const g = this.geom(), { pad } = g;
      const X = t => pad.l + (t - g.x0) / ((g.x1 - g.x0) || 1) * (w - pad.l - pad.r);
      const Y = v => pad.t + (1 - (v - g.y0) / ((g.y1 - g.y0) || 1)) * (h - pad.t - pad.b);
      this._g = { g, X, Y, w, h };
      ctx.font = '11px ' + getComputedStyle(document.body).getPropertyValue('--mono');
      ctx.fillStyle = '#64719a'; ctx.strokeStyle = 'rgba(120,160,255,.09)'; ctx.lineWidth = 1;
      for (const v of niceTicks(g.y0, g.y1, 4)) {
        const y = Math.round(Y(v)) + .5; ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
        ctx.textAlign = 'right'; ctx.fillText(this.o.yFmt(v), pad.l - 6, y + 4);
      }
      ctx.textAlign = 'center';
      const nx = Math.max(2, Math.floor((w - pad.l) / 110));
      for (let i = 0; i <= nx; i++) { const t = g.x0 + (g.x1 - g.x0) * i / nx; ctx.fillText(this.o.xFmt(t), Math.min(w - 30, Math.max(pad.l + 20, X(t))), h - 6); }
      const clipW = pad.l + (w - pad.l - pad.r) * this.anim;
      ctx.save(); ctx.beginPath(); ctx.rect(0, 0, clipW, h); ctx.clip();
      for (const s of this.o.series) {
        const pts = this.data.filter(d => d[s.k] != null && isFinite(d[s.k]));
        if (pts.length < 2) continue;
        ctx.beginPath(); let started = false, last = null;
        for (const d of this.data) {
          const v = d[s.k];
          if (v == null || !isFinite(v)) { started = false; continue; }
          const x = X(d.t), y = Y(v);
          if (!started) { ctx.moveTo(x, y); started = true; } else if (this.o.step) { ctx.lineTo(x, last); ctx.lineTo(x, y); } else ctx.lineTo(x, y);
          last = y;
        }
        ctx.strokeStyle = s.c; ctx.lineWidth = s.w || 2; ctx.shadowColor = s.c; ctx.shadowBlur = s.glow ? 12 : 0;
        if (s.dash) ctx.setLineDash(s.dash); ctx.stroke(); ctx.setLineDash([]); ctx.shadowBlur = 0;
        if (s.fill) {
          const grad = ctx.createLinearGradient(0, pad.t, 0, h - pad.b);
          grad.addColorStop(0, s.fill); grad.addColorStop(1, 'rgba(0,0,0,0)');
          ctx.beginPath(); let first = true, lx = 0;
          for (const d of pts) { const x = X(d.t), y = Y(d[s.k]); if (first) { ctx.moveTo(x, h - pad.b); ctx.lineTo(x, y); first = false; } else ctx.lineTo(x, y); lx = x; }
          ctx.lineTo(lx, h - pad.b); ctx.closePath(); ctx.fillStyle = grad; ctx.fill();
        }
      }
      ctx.restore();
      if (this.hover != null) {
        const d = this.data[this.hover], x = X(d.t);
        ctx.strokeStyle = 'rgba(34,229,255,.5)'; ctx.setLineDash([4, 4]); ctx.beginPath(); ctx.moveTo(x, pad.t); ctx.lineTo(x, h - pad.b); ctx.stroke(); ctx.setLineDash([]);
        for (const s of this.o.series) { const v = d[s.k]; if (v == null) continue; ctx.beginPath(); ctx.arc(x, Y(v), 4, 0, 7); ctx.fillStyle = s.c; ctx.shadowColor = s.c; ctx.shadowBlur = 12; ctx.fill(); ctx.shadowBlur = 0; }
      }
    }
    onMove(e) {
      if (!this._g || this.data.length < 2) return;
      const r = this.c.getBoundingClientRect(), mx = e.clientX - r.left;
      let best = 0, bd = 1e9;
      this.data.forEach((d, i) => { const dd = Math.abs(this._g.X(d.t) - mx); if (dd < bd) { bd = dd; best = i; } });
      this.hover = best; this.draw();
      const d = this.data[best];
      this.tip.innerHTML = '<div style="color:#9aa8cc">' + this.o.xFmt(d.t, true) + '</div>' + this.o.series.map(s =>
        '<div><span style="color:' + s.c + '">●</span> ' + s.n() + ': <b>' + (d[s.k] == null ? 'n/a' : this.o.yFmt(d[s.k], true)) + '</b></div>').join('');
      const x = this._g.X(d.t); this.tip.style.left = Math.min(r.width - 80, Math.max(80, x)) + 'px'; this.tip.style.top = '40px';
      this.tip.classList.add('on');
    }
  }

  class BarChart {
    constructor(el, opts) {
      this.el = el; this.o = opts; this.c = document.createElement('canvas'); el.appendChild(this.c);
      this.tip = document.createElement('div'); this.tip.className = 'tip'; el.appendChild(this.tip);
      this.nd = document.createElement('div'); this.nd.className = 'nodata'; el.appendChild(this.nd);
      this.data = []; this.hover = null;
      new ResizeObserver(() => this.draw()).observe(el);
      this.c.addEventListener('mousemove', e => this.onMove(e));
      this.c.addEventListener('mouseleave', () => { this.hover = null; this.tip.classList.remove('on'); this.draw(); });
    }
    set(data, nodata) { this.data = data || []; this.nd.hidden = this.data.length > 0; this.nd.textContent = nodata || '—'; this.draw(); }
    draw() {
      const { ctx, w, h } = setup(this.c); ctx.clearRect(0, 0, w, h);
      if (!this.data.length) return;
      const pad = { l: 44, r: 8, t: 10, b: 22 };
      const max = Math.max(this.o.ref * 2.2, ...this.data.map(d => d.v)) * 1.05;
      const bw = (w - pad.l - pad.r) / this.data.length;
      const Y = v => pad.t + (1 - v / max) * (h - pad.t - pad.b);
      ctx.font = '11px monospace'; ctx.fillStyle = '#64719a'; ctx.textAlign = 'right';
      for (const v of niceTicks(0, max, 4)) { const y = Math.round(Y(v)) + .5; ctx.strokeStyle = 'rgba(120,160,255,.09)'; ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke(); ctx.fillText(this.o.yFmt(v), pad.l - 6, y + 4); }
      this.data.forEach((d, i) => {
        const x = pad.l + i * bw, y = Y(d.v);
        const g = ctx.createLinearGradient(0, y, 0, h - pad.b);
        const c = d.c || '#22e5ff'; g.addColorStop(0, c); g.addColorStop(1, 'rgba(34,229,255,.05)');
        ctx.fillStyle = g; ctx.globalAlpha = this.hover == null || this.hover === i ? 1 : .45;
        ctx.fillRect(x + bw * .15, y, Math.max(1, bw * .7), h - pad.b - y); ctx.globalAlpha = 1;
      });
      const ry = Y(this.o.ref); ctx.strokeStyle = '#ff4fd8'; ctx.setLineDash([6, 4]); ctx.beginPath(); ctx.moveTo(pad.l, ry); ctx.lineTo(w - pad.r, ry); ctx.stroke(); ctx.setLineDash([]);
      ctx.fillStyle = '#ff4fd8'; ctx.textAlign = 'left'; ctx.fillText(this.o.refLabel(), pad.l + 4, ry - 4);
      ctx.fillStyle = '#64719a'; ctx.textAlign = 'center';
      const step = Math.ceil(this.data.length / Math.max(2, Math.floor(w / 70)));
      this.data.forEach((d, i) => { if (i % step === 0) ctx.fillText('#' + d.label, pad.l + i * bw + bw / 2, h - 6); });
      this._g = { pad, bw };
    }
    onMove(e) {
      if (!this._g) return; const r = this.c.getBoundingClientRect();
      const i = Math.floor((e.clientX - r.left - this._g.pad.l) / this._g.bw);
      if (i < 0 || i >= this.data.length) return;
      this.hover = i; this.draw(); const d = this.data[i];
      this.tip.innerHTML = this.o.tip(d); this.tip.style.left = Math.min(r.width - 70, Math.max(70, this._g.pad.l + i * this._g.bw)) + 'px'; this.tip.style.top = '40px'; this.tip.classList.add('on');
    }
  }

  function ring(canvas, frac, opts) {
    const { ctx, w, h } = setup(canvas); ctx.clearRect(0, 0, w, h);
    const cx = w / 2, cy = h / 2, r = Math.min(w, h) / 2 - (opts.pad || 14), a0 = opts.start || -Math.PI / 2, sweep = opts.sweep || Math.PI * 2;
    ctx.lineCap = 'round'; ctx.lineWidth = opts.width || 12;
    ctx.strokeStyle = 'rgba(255,255,255,.06)'; ctx.beginPath(); ctx.arc(cx, cy, r, a0, a0 + sweep); ctx.stroke();
    if (opts.ticks) {
      for (let i = 0; i <= opts.ticks; i++) { const a = a0 + sweep * i / opts.ticks; ctx.strokeStyle = 'rgba(154,168,204,.35)'; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.moveTo(cx + Math.cos(a) * (r + 14), cy + Math.sin(a) * (r + 14)); ctx.lineTo(cx + Math.cos(a) * (r + (i % 5 ? 18 : 22)), cy + Math.sin(a) * (r + (i % 5 ? 18 : 22))); ctx.stroke(); }
      ctx.lineWidth = opts.width || 12;
    }
    if (frac > 0) {
      const g = ctx.createConicGradient ? ctx.createConicGradient(a0, cx, cy) : null;
      if (g) { (opts.colors || ['#22e5ff', '#b14dff', '#ff4fd8']).forEach((c, i, arr) => g.addColorStop(i / (arr.length - 1) * (sweep / (Math.PI * 2)), c)); }
      ctx.strokeStyle = g || '#22e5ff'; ctx.shadowColor = '#22e5ff'; ctx.shadowBlur = 18;
      ctx.beginPath(); ctx.arc(cx, cy, r, a0, a0 + sweep * Math.min(1, frac)); ctx.stroke(); ctx.shadowBlur = 0;
      const a = a0 + sweep * Math.min(1, frac); ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(cx + Math.cos(a) * r, cy + Math.sin(a) * r, (opts.width || 12) / 2.6, 0, 7); ctx.fill();
    }
    if (opts.marker != null) {
      const a = a0 + sweep * Math.min(1, opts.marker); ctx.strokeStyle = '#ffd84d'; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.moveTo(cx + Math.cos(a) * (r - 10), cy + Math.sin(a) * (r - 10)); ctx.lineTo(cx + Math.cos(a) * (r + 10), cy + Math.sin(a) * (r + 10)); ctx.stroke();
    }
  }

  function donut(canvas, parts) {
    const { ctx, w, h } = setup(canvas); ctx.clearRect(0, 0, w, h);
    const cx = w / 2, cy = h / 2, r = Math.min(w, h) / 2 - 10; const tot = parts.reduce((a, p) => a + (p.v || 0), 0) || 1;
    let a = -Math.PI / 2; ctx.lineWidth = 14;
    for (const p of parts) { const s = (p.v || 0) / tot * Math.PI * 2; ctx.strokeStyle = p.c; ctx.shadowColor = p.c; ctx.shadowBlur = p.glow ? 12 : 0; ctx.beginPath(); ctx.arc(cx, cy, r, a + .02, a + s - .02); ctx.stroke(); a += s; }
    ctx.shadowBlur = 0;
  }

  function background(canvas) {
    const pts = []; let W, H;
    const resize = () => { W = canvas.width = innerWidth; H = canvas.height = innerHeight; };
    resize(); addEventListener('resize', resize);
    const N = Math.min(70, Math.floor(innerWidth * innerHeight / 22000));
    for (let i = 0; i < N; i++) pts.push({ x: Math.random() * W, y: Math.random() * H, vx: (Math.random() - .5) * .25, vy: (Math.random() - .5) * .25 });
    const ctx = canvas.getContext('2d'); let t = 0;
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    function frame() {
      t += .004; ctx.clearRect(0, 0, W, H);
      ctx.strokeStyle = 'rgba(80,120,255,.05)'; ctx.lineWidth = 1; const gs = 48, off = (t * 40) % gs;
      for (let x = -off; x < W; x += gs) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke(); }
      for (let y = -off; y < H; y += gs) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
      for (const p of pts) { p.x += p.vx; p.y += p.vy; if (p.x < 0 || p.x > W) p.vx *= -1; if (p.y < 0 || p.y > H) p.vy *= -1; }
      for (let i = 0; i < pts.length; i++) for (let j = i + 1; j < pts.length; j++) {
        const a = pts[i], b = pts[j], d = Math.hypot(a.x - b.x, a.y - b.y);
        if (d < 140) { ctx.strokeStyle = 'rgba(34,229,255,' + (0.12 * (1 - d / 140)) + ')'; ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke(); }
      }
      for (const p of pts) { ctx.fillStyle = 'rgba(120,200,255,.5)'; ctx.fillRect(p.x - 1, p.y - 1, 2, 2); }
      if (!reduce && !document.hidden) requestAnimationFrame(frame); else setTimeout(() => requestAnimationFrame(frame), 1000);
    }
    frame();
  }

  function confetti(canvas) {
    const ctx = canvas.getContext('2d'); canvas.width = innerWidth; canvas.height = innerHeight;
    const cols = ['#22e5ff', '#b14dff', '#ff4fd8', '#3dff9e', '#ffd84d'];
    const ps = Array.from({ length: 180 }, () => ({ x: innerWidth / 2, y: innerHeight / 3, vx: (Math.random() - .5) * 16, vy: Math.random() * -14 - 4, r: Math.random() * 6 + 3, c: cols[Math.floor(Math.random() * 5)], a: Math.random() * 6, va: (Math.random() - .5) * .4 }));
    let f = 0;
    (function step() {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      for (const p of ps) { p.vy += .35; p.vx *= .99; p.x += p.vx; p.y += p.vy; p.a += p.va; ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.a); ctx.fillStyle = p.c; ctx.fillRect(-p.r, -p.r / 2, p.r * 2, p.r); ctx.restore(); }
      if (++f < 200) requestAnimationFrame(step); else ctx.clearRect(0, 0, canvas.width, canvas.height);
    })();
  }

  window.Charts = { LineChart, BarChart, ring, donut, background, confetti, setup };
})();
