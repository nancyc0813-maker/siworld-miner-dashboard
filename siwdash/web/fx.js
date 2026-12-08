/* SIWORLD dashboard FX engine: background, gauge, odometer, chain/peer visualisations, celebration, boot.
 * Design rules: one shared rAF loop, every task has its own fps cap, nothing runs while the tab is hidden or the
 * element is off-screen, and the "low" mode (also forced by prefers-reduced-motion) draws everything once and stops.
 * No network access, no dependencies. */
(function () {
  'use strict';
  const $ = s => document.querySelector(s), $$ = s => Array.from(document.querySelectorAll(s));
  const rm = matchMedia('(prefers-reduced-motion: reduce)');
  const root = document.documentElement;
  const FX = { listeners: [], tasks: [], raf: 0, vis: new WeakMap() };
  window.FX = FX;

  // ---------- mode ----------
  FX.pref = localStorage.getItem('siwdash.fx') || 'auto';           // user choice: auto (high + frame-rate governor) | high | low
  FX.autoLow = false;                                                // set by the governor when frames cannot be kept smooth
  FX.locked = rm.matches;                                            // reduced motion forces low
  FX.mode = () => (FX.locked || FX.pref === 'low' || (FX.pref === 'auto' && FX.autoLow)) ? 'low' : 'high';
  FX.high = () => FX.mode() === 'high' && !document.hidden;
  function applyMode() {
    root.dataset.fx = FX.mode();
    root.classList.toggle('fx-paused', document.hidden);
    FX.listeners.forEach(f => f(FX.mode()));
    schedule();
  }
  FX.set = v => { FX.pref = v; localStorage.setItem('siwdash.fx', v); applyMode(); };
  FX.toggle = () => { if (!FX.locked) FX.set(FX.mode() === 'high' ? 'low' : 'high'); };
  FX.onMode = f => FX.listeners.push(f);
  rm.addEventListener && rm.addEventListener('change', () => { FX.locked = rm.matches; applyMode(); });
  document.addEventListener('visibilitychange', applyMode);

  // ---------- shared loop ----------
  // task: {fn(t, dt), fps, el?, last}  fn returns false to go idle (re-armed with FX.wake(task)).
  FX.task = (fn, fps, el) => { const t = { fn, fps: fps || 30, el, last: 0, idle: false }; FX.tasks.push(t); schedule(); return t; };
  FX.wake = t => { t.idle = false; schedule(); };
  function onScreen(t) { if (!t.el) return true; const v = FX.vis.get(t.el); return v === undefined ? true : v; }
  const io = 'IntersectionObserver' in window ? new IntersectionObserver(es => es.forEach(e => { FX.vis.set(e.target, e.isIntersecting); if (e.isIntersecting) schedule(); }), { rootMargin: '80px' }) : null;
  FX.watch = el => { if (io && el) io.observe(el); };
  function schedule() { if (!FX.raf && FX.high() && FX.tasks.some(t => !t.idle)) FX.raf = requestAnimationFrame(frame); }
  function frame(now) {
    FX.raf = 0;
    if (!FX.high()) return;
    let any = false; const focused = document.hasFocus();
    for (const t of FX.tasks) {
      if (t.idle) continue;
      any = true;
      if (now - t.last < 1000 / (focused ? t.fps : Math.max(5, t.fps * .34)) - 1) continue;
      if (!onScreen(t)) continue;
      const dt = Math.min(0.1, (now - (t.last || now)) / 1000);
      t.last = now;
      if (t.fn(now / 1000, dt) === false) t.idle = true;
    }
    if (any) FX.raf = requestAnimationFrame(frame);
  }

  // ---------- frame-rate governor ----------
  // Software-rendered or very slow machines cannot composite the effects at 60 fps and would burn CPU. Measure the real
  // rAF rate for ~4 s after load; below 40 fps we drop to low mode by ourselves (user can force high with the ✦ button).
  FX.govern = function (onLow) {
    if (FX.pref !== 'auto' || FX.locked) return;
    let n = 0, t0 = 0, done = false;
    function tick(now) {
      if (done || FX.pref !== 'auto') return;
      if (document.hidden) { t0 = 0; n = 0; return setTimeout(() => requestAnimationFrame(tick), 1000); }
      if (!t0) { t0 = now; n = 0; return requestAnimationFrame(tick); }
      n++;
      if (now - t0 < 4000) return requestAnimationFrame(tick);
      done = true;
      const fps = n / ((now - t0) / 1000); FX.fps = Math.round(fps);
      if (fps < 40) { FX.autoLow = true; applyMode(); onLow && onLow(fps); }
    }
    setTimeout(() => requestAnimationFrame(tick), 2500);
  };

  // ---------- helpers ----------
  const DPR = () => Math.min(window.devicePixelRatio || 1, 2);
  // a throw-away surface for canvases that are not on screen (hidden tab): keeps the drawing math positive, shows nothing
  let _scratch = null;
  const SCRATCH = () => { if (!_scratch) { const c = document.createElement('canvas'); c.width = 300; c.height = 300; _scratch = c.getContext('2d'); } _scratch.setTransform(1, 0, 0, 1, 0, 0); return { ctx: _scratch, w: 300, h: 300 }; };
  function fit(canvas, dpr) {
    const r = canvas.getBoundingClientRect(), d = dpr || DPR();
    if (r.width < 4 || r.height < 4) return SCRATCH();  // canvas on a hidden tab: draw nowhere (redrawn by ResizeObserver when shown)
    const w = Math.max(1, Math.round(r.width * d)), h = Math.max(1, Math.round(r.height * d));
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    const ctx = canvas.getContext('2d'); ctx.setTransform(d, 0, 0, d, 0, 0);
    return { ctx, w: r.width, h: r.height };
  }
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const lerp = (a, b, k) => a + (b - a) * k;
  FX.fit = fit;

  // ---------- animated background: parallax stars + hex grid spotlight (+ CSS aurora/scan/noise) ----------
  FX.background = function (canvas) {
    const ctx = canvas.getContext('2d');
    let W = 0, H = 0, stars = [], hexTile = null, hexBright = null, px = 0, py = 0, tx = 0, ty = 0, sy = 0;
    const HEX = 46.2, HW = 80, HH = 69, K = .6; // background is drawn at 60% resolution (it is a soft backdrop; saves ~65% fill cost)
    function mkHex(alpha, color, lw) {
      const c = document.createElement('canvas'); c.width = Math.ceil(HW * 2); c.height = Math.ceil(HH * 2);
      const g = c.getContext('2d'); g.strokeStyle = color; g.globalAlpha = alpha; g.lineWidth = lw;
      const cell = (cx, cy) => { g.beginPath(); for (let i = 0; i < 6; i++) { const a = Math.PI / 3 * i + Math.PI / 6; g.lineTo(cx + HEX * Math.cos(a) * .96, cy + HEX * Math.sin(a) * .96); } g.closePath(); g.stroke(); };
      cell(0, 0); cell(HW, 0); cell(HW * 2, 0); cell(HW / 2, HH); cell(HW * 1.5, HH); cell(-HW / 2, HH); cell(0, HH * 2); cell(HW, HH * 2); cell(HW * 2, HH * 2);
      return c;
    }
    function build() {
      W = innerWidth; H = innerHeight; canvas.width = Math.ceil(W * K); canvas.height = Math.ceil(H * K);
      const n = Math.min(150, Math.floor(innerWidth * innerHeight / (innerWidth < 700 ? 16000 : 9500)));
      stars = Array.from({ length: n }, () => { const z = Math.random() < .55 ? 0 : Math.random() < .7 ? 1 : 2;
        return { x: Math.random() * W, y: Math.random() * H, z, s: .6 + z * .5 + Math.random() * .5, p: Math.random() * 6.28, c: ['#bfefff', '#9ad7ff', '#d9b8ff', '#ffffff'][Math.floor(Math.random() * 4)] }; });
      hexTile = mkHex(.07, '#5a86ff', 1); hexBright = mkHex(.55, '#22e5ff', 1.2);
    }
    function drawHex(g, img, ox, oy, x1, y1, x2, y2) {
      const tw = HW * 2, th = HH * 2; // tile covers 2x2 cells of the pattern
      const x0 = -(((ox % tw) + tw) % tw), y0 = -(((oy % th) + th) % th);
      for (let y = y0 + Math.floor((y1 - y0) / th) * th - th; y < y2; y += th) for (let x = x0 + Math.floor((x1 - x0) / tw) * tw - tw; x < x2; x += tw) g.drawImage(img, x, y);
    }
    const R = 170, spot = document.createElement('canvas'); spot.width = spot.height = R * 2; const sg = spot.getContext('2d');
    function paint(t) {
      ctx.setTransform(K, 0, 0, K, 0, 0); ctx.clearRect(0, 0, W, H);
      px = lerp(px, tx, .06); py = lerp(py, ty, .06);
      const ox = px * 14, oy = py * 10 - sy * .12;
      drawHex(ctx, hexTile, ox, oy, 0, 0, W, H);
      // spotlight: bright hexes follow the pointer, else orbit slowly (rendered on a small offscreen canvas)
      const hx = FX.pointer.on ? FX.pointer.x : W / 2 + Math.cos(t * .25) * W * .32, hy = FX.pointer.on ? FX.pointer.y : H / 2 + Math.sin(t * .31) * H * .3;
      sg.globalCompositeOperation = 'source-over'; sg.clearRect(0, 0, R * 2, R * 2);
      sg.save(); sg.translate(R - hx, R - hy); drawHex(sg, hexBright, ox, oy, hx - R, hy - R, hx + R, hy + R); sg.restore();
      const g = sg.createRadialGradient(R, R, 0, R, R, R); g.addColorStop(0, 'rgba(0,0,0,1)'); g.addColorStop(1, 'rgba(0,0,0,0)');
      sg.globalCompositeOperation = 'destination-in'; sg.fillStyle = g; sg.fillRect(0, 0, R * 2, R * 2);
      ctx.drawImage(spot, hx - R, hy - R);
      for (const s of stars) {
        const par = (s.z + 1) * .55;
        let x = (s.x + px * 26 * par + t * (2 + s.z * 3)) % W, y = (s.y + py * 18 * par - sy * (.04 + s.z * .05)) % H; if (x < 0) x += W; if (y < 0) y += H;
        const tw = .55 + .45 * Math.sin(t * (.8 + s.z * .6) + s.p);
        ctx.globalAlpha = (.25 + s.z * .22) * tw; ctx.fillStyle = s.c; const z = s.s * (s.z === 2 ? 1.8 : 1.2); ctx.fillRect(x, y, z, z);
      }
      ctx.globalAlpha = 1;
      // rare shooting star
      if (shoot) { shoot.x += shoot.vx; shoot.y += shoot.vy; shoot.l--; const a = clamp(shoot.l / 40, 0, 1);
        const gr = ctx.createLinearGradient(shoot.x, shoot.y, shoot.x - shoot.vx * 9, shoot.y - shoot.vy * 9); gr.addColorStop(0, 'rgba(180,240,255,' + a + ')'); gr.addColorStop(1, 'rgba(180,240,255,0)');
        ctx.strokeStyle = gr; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.moveTo(shoot.x, shoot.y); ctx.lineTo(shoot.x - shoot.vx * 9, shoot.y - shoot.vy * 9); ctx.stroke(); if (shoot.l <= 0) shoot = null; }
      else if (Math.random() < .004) shoot = { x: Math.random() * W * .7, y: Math.random() * H * .4, vx: 9 + Math.random() * 5, vy: 3 + Math.random() * 3, l: 60 };
    }
    let shoot = null;
    build();
    addEventListener('resize', () => { build(); paint(0); });
    addEventListener('scroll', () => { sy = scrollY; }, { passive: true });
    addEventListener('pointermove', e => { tx = (e.clientX / innerWidth - .5) * 2; ty = (e.clientY / innerHeight - .5) * 2; FX.pointer = { on: e.pointerType !== 'touch', x: e.clientX, y: e.clientY }; }, { passive: true });
    const task = FX.task(t => { paint(t); }, 15);
    FX.onMode(m => { if (m === 'low') { px = py = tx = ty = 0; FX.pointer.on = false; paint(0); } });
    paint(0);
  };
  FX.pointer = { on: false, x: 0, y: 0 };

  // static overlays: aurora, scanlines, noise (CSS-driven; created once)
  FX.overlays = function () {
    const mk = (cls, html) => { const d = document.createElement('div'); d.className = cls; d.setAttribute('aria-hidden', 'true'); d.innerHTML = html || ''; document.body.prepend(d); return d; };
    mk('fx-aurora', '<i></i><i></i><i></i>');
    const n = mk('fx-noise'); const c = document.createElement('canvas'); c.width = c.height = 96; const g = c.getContext('2d'); const im = g.createImageData(96, 96);
    for (let i = 0; i < im.data.length; i += 4) { const v = Math.random() * 255; im.data[i] = im.data[i + 1] = im.data[i + 2] = v; im.data[i + 3] = 26; }
    g.putImageData(im, 0, 0); n.style.backgroundImage = 'url(' + c.toDataURL() + ')';
    mk('fx-scan', '<b></b>');
  };

  // ---------- odometer (rolling digits) ----------
  const DIG = '0\n1\n2\n3\n4\n5\n6\n7\n8\n9';
  FX.odo = function (el, str, first) {
    str = String(str);
    if (el._v === str) return;
    const prev = el._parts, chars = Array.from(str);
    const same = prev && prev.length === chars.length && prev.every((p, i) => p.dig === /\d/.test(chars[i]));
    if (same) {
      chars.forEach((c, i) => { const p = prev[i]; if (p.dig) { if (p.c !== c) p.s.style.setProperty('--d', c); } else if (p.c !== c) p.n.textContent = c; p.c = c; });
    } else {
      el.textContent = ''; const wrap = document.createElement('od-w'); wrap.className = 'od'; el.appendChild(wrap);
      const parts = chars.map(c => {
        if (/\d/.test(c)) { const d = document.createElement('od-d'); d.className = 'od-d'; const s = document.createElement('od-s'); s.className = 'od-s'; s.textContent = DIG; s.style.setProperty('--d', first ? '0' : c); d.appendChild(s); wrap.appendChild(d); return { dig: true, c, s, n: d }; }
        const n = document.createElement('od-c'); n.className = 'od-c'; n.textContent = c; wrap.appendChild(n); return { dig: false, c, n };
      });
      el._parts = parts;
      if (first) requestAnimationFrame(() => requestAnimationFrame(() => parts.forEach(p => p.dig && p.s.style.setProperty('--d', p.c))));
    }
    el._v = str; el.setAttribute('aria-label', str); el.dataset.v = str;
  };
  FX.plain = function (el, str) { if (el._parts) { el._parts = null; el._v = null; } el.textContent = str; el.removeAttribute('aria-label'); };

  // ---------- hero hashrate gauge ----------
  FX.Gauge = class {
    constructor(canvas) {
      this.c = canvas; this.cur = 0; this.target = 0; this.mark = null; this.hr = null; this.max = 100; this.rot = 0; this.pulse = 0;
      this.task = FX.task((t, dt) => this.step(t, dt), 30, canvas); FX.watch(canvas);
      new ResizeObserver(() => this.draw(performance.now() / 1000)).observe(canvas);
      FX.onMode(() => { this.draw(performance.now() / 1000); FX.wake(this.task); });
    }
    set(hr, max, mark) {
      this.hr = hr; this.max = max; this.mark = mark;
      this.target = hr ? clamp(hr / max, 0, 1) : 0;
      if (!FX.high()) this.cur = this.target;
      this.draw(performance.now() / 1000); FX.wake(this.task);
    }
    step(t, dt) {
      this.cur = lerp(this.cur, this.target, 1 - Math.pow(.0009, dt));
      if (Math.abs(this.cur - this.target) < .0008) this.cur = this.target;
      this.draw(t);
      return this.hr ? true : (this.cur !== this.target);  // no hashrate: no pulse (honest idle), stop once settled
    }
    draw(t) {
      const { ctx, w, h } = fit(this.c); ctx.clearRect(0, 0, w, h);
      const cx = w / 2, cy = h / 2, R = Math.min(w, h) / 2 - 34, a0 = Math.PI * .75, sw = Math.PI * 1.5, v = this.cur;
      const lit = this.hr != null;
      // pulse tied to hashrate: faster the higher the share of the gauge maximum (idle when no hashrate)
      const f = lit ? .7 + 2.6 * clamp(this.hr / this.max, 0, 1) : 0, ph = lit && FX.high() ? (Math.sin(t * f * 6.283) + 1) / 2 : .4;
      // halo
      const halo = ctx.createRadialGradient(cx, cy, R * .55, cx, cy, R + 34); halo.addColorStop(0, 'rgba(34,229,255,0)'); halo.addColorStop(.8, 'rgba(34,229,255,' + (lit ? .05 + .07 * ph : .02) + ')'); halo.addColorStop(1, 'rgba(34,229,255,0)');
      ctx.fillStyle = halo; ctx.fillRect(0, 0, w, h);
      // outer rotating dashed ring
      if (FX.high()) { ctx.save(); ctx.translate(cx, cy); ctx.rotate(t * .12); ctx.setLineDash([2, 9]); ctx.strokeStyle = 'rgba(154,168,204,.25)'; ctx.lineWidth = 1.5; ctx.beginPath(); ctx.arc(0, 0, R + 24, 0, 7); ctx.stroke(); ctx.restore(); ctx.setLineDash([]); }
      // track
      ctx.lineCap = 'round'; ctx.lineWidth = 13; ctx.strokeStyle = 'rgba(255,255,255,.06)'; ctx.beginPath(); ctx.arc(cx, cy, R, a0, a0 + sw); ctx.stroke();
      // ticks: lit ticks glow with the gradient colour
      const N = 54, grad = [[34, 229, 255], [177, 77, 255], [255, 79, 216]];
      const colAt = k => { const p = k * 2, i = Math.min(1, Math.floor(p)), q = p - i, A = grad[i], B = grad[i + 1]; return [lerp(A[0], B[0], q), lerp(A[1], B[1], q), lerp(A[2], B[2], q)].map(Math.round); };
      for (let i = 0; i <= N; i++) {
        const k = i / N, a = a0 + sw * k, on = k <= v && v > 0, major = i % 6 === 0, r1 = R + 15, r2 = R + (major ? 27 : 21);
        const c = colAt(k);
        if (on) { ctx.strokeStyle = 'rgba(' + c + ',' + (.18 + .12 * ph) + ')'; ctx.lineWidth = 6; ctx.beginPath(); ctx.moveTo(cx + Math.cos(a) * r1, cy + Math.sin(a) * r1); ctx.lineTo(cx + Math.cos(a) * r2, cy + Math.sin(a) * r2); ctx.stroke(); }
        ctx.strokeStyle = on ? 'rgb(' + c + ')' : 'rgba(154,168,204,' + (major ? .4 : .22) + ')'; ctx.lineWidth = major ? 2.4 : 1.6;
        ctx.beginPath(); ctx.moveTo(cx + Math.cos(a) * r1, cy + Math.sin(a) * r1); ctx.lineTo(cx + Math.cos(a) * r2, cy + Math.sin(a) * r2); ctx.stroke();
      }
      // value arc (glow = wide faint stroke + crisp stroke)
      if (v > 0) {
        const g = ctx.createConicGradient ? ctx.createConicGradient(a0, cx, cy) : null;
        if (g) { g.addColorStop(0, '#22e5ff'); g.addColorStop(.38, '#b14dff'); g.addColorStop(.75, '#ff4fd8'); }
        const end = a0 + sw * v;
        ctx.strokeStyle = 'rgba(34,229,255,' + (.16 + .14 * ph) + ')'; ctx.lineWidth = 26; ctx.beginPath(); ctx.arc(cx, cy, R, a0, end); ctx.stroke();
        ctx.strokeStyle = g || '#22e5ff'; ctx.lineWidth = 13; ctx.beginPath(); ctx.arc(cx, cy, R, a0, end); ctx.stroke();
        const hx = cx + Math.cos(end) * R, hy = cy + Math.sin(end) * R, hg = ctx.createRadialGradient(hx, hy, 0, hx, hy, 16 + 8 * ph); hg.addColorStop(0, 'rgba(255,255,255,.95)'); hg.addColorStop(.35, 'rgba(120,230,255,.5)'); hg.addColorStop(1, 'rgba(34,229,255,0)');
        ctx.fillStyle = hg; ctx.beginPath(); ctx.arc(hx, hy, 24, 0, 7); ctx.fill();
      }
      if (this.mark != null && this.max) {
        const a = a0 + sw * clamp(this.mark / this.max, 0, 1); ctx.strokeStyle = '#ffd84d'; ctx.lineWidth = 3; ctx.beginPath(); ctx.moveTo(cx + Math.cos(a) * (R - 12), cy + Math.sin(a) * (R - 12)); ctx.lineTo(cx + Math.cos(a) * (R + 11), cy + Math.sin(a) * (R + 11)); ctx.stroke();
      }
    }
  };

  // animated ring (luck / throttle level): eases from the previous value
  FX.ring = function (canvas, frac, opts, drawFn) {
    const st = canvas._ring || (canvas._ring = { cur: 0, target: 0, task: null });
    st.target = frac; st.opts = opts;
    if (!FX.high()) { st.cur = frac; drawFn(canvas, frac, opts); return; }
    if (!st.task) { st.task = FX.task((t, dt) => { st.cur = lerp(st.cur, st.target, 1 - Math.pow(.002, dt)); if (Math.abs(st.cur - st.target) < .002) st.cur = st.target; drawFn(canvas, st.cur, st.opts); return st.cur !== st.target; }, 30, canvas); FX.watch(canvas); }
    FX.wake(st.task);
  };

  // ---------- 3-D chain of blocks ----------
  FX.Chain = class {
    constructor(el) { this.el = el; this.blocks = []; this.h0 = null; this.fmt = {}; this.last = null; this.lang = {}; setInterval(() => this.ages(), 5000); }
    ages() { this.el.querySelectorAll('.blk[data-ts]').forEach(b => { const a = b.querySelector('.age'); if (a) a.textContent = this.fmt.age(+b.dataset.ts); }); }
    set(list, mineSet, localH, fmt) {
      this.fmt = fmt; const N = innerWidth < 640 ? 5 : innerWidth < 1100 ? 7 : 9;
      const show = list.slice(-N), tipH = show.length ? show[show.length - 1].height : null;
      const el = this.el; let track = el.querySelector('.track');
      if (!track) { el.innerHTML = '<div class="track"></div>'; track = el.querySelector('.track'); }
      const have = new Map(Array.from(track.children).map(c => [c.dataset.h, c]));
      const newest = this.last;
      const want = new Set(show.map(b => String(b.height)));
      have.forEach((c, h) => { if (!want.has(h) && !c.classList.contains('leave')) { c.classList.add('leave'); setTimeout(() => c.remove(), 520); } });
      show.forEach((b, i) => {
        let c = have.get(String(b.height));
        const isNew = !c;
        if (isNew) {
          c = document.createElement('div'); c.className = 'blk'; c.dataset.h = b.height;
          c.innerHTML = '<div class="face"><span class="bh mono"></span><span class="bt mono"></span><span class="age"></span><span class="slots"></span><em class="badge"></em></div><div class="lnk"></div>';
          if (newest != null && b.height > newest && FX.high()) c.classList.add('enter');
          track.appendChild(c);
        }
        const mine = mineSet.has(b.height);
        c.classList.toggle('mine', mine); c.classList.toggle('holder', b.mode === 'holder'); c.classList.toggle('local', localH != null && b.height === localH);
        c.dataset.ts = b.ts || ''; c.style.setProperty('--k', show.length - 1 - i); c.style.order = i;
        c.querySelector('.bh').textContent = '#' + b.height.toLocaleString();
        c.querySelector('.bt').textContent = b.ts ? fmt.clock(b.ts) : '—';
        c.querySelector('.age').textContent = b.ts ? fmt.age(b.ts) : '';
        c.querySelector('.slots').style.setProperty('--n', Math.min(16, Math.max(1, Math.round((b.slots || 16) / 16))));
        const badge = c.querySelector('.badge'); badge.textContent = mine ? '⛏ ' + fmt.mine : (c.classList.contains('local') ? '▲ ' + fmt.local : (b.mode === 'holder' ? 'HOLDER' : ''));
        if (isNew) { setTimeout(() => c.classList.remove('enter'), 1400); }
      });
      if (tipH != null) this.last = tipH;
      el.classList.toggle('empty', !show.length);
    }
  };

  // ---------- peer / network map ----------
  FX.NetMap = class {
    constructor(canvas) {
      this.c = canvas; this.peers = []; this.boots = 3; this.running = false; this.label = {}; this.t0 = Math.random() * 100;
      this.task = FX.task((t, dt) => this.draw(t), 20, canvas); FX.watch(canvas);
      new ResizeObserver(() => this.draw(performance.now() / 1000)).observe(canvas);
      FX.onMode(() => { this.draw(performance.now() / 1000); FX.wake(this.task); });
    }
    set(o) { Object.assign(this, o); this.draw(performance.now() / 1000); FX.wake(this.task); }
    draw(t) {
      const { ctx, w, h } = fit(this.c); ctx.clearRect(0, 0, w, h);
      const cx = w / 2, cy = h * .58, Rx = Math.min(w * .34, 520), Ry = h * .34, on = this.running, anim = FX.high();
      const peers = this.peers.slice(0, 12), nb = Math.min(6, this.boots), mono = 'ui-monospace,Consolas,monospace';
      // concentric ellipses + radar sweep
      ctx.strokeStyle = 'rgba(120,160,255,.11)'; ctx.lineWidth = 1;
      for (const k of [.4, .72, 1.05]) { ctx.beginPath(); ctx.ellipse(cx, cy, Rx * k, Ry * k, 0, 0, 7); ctx.stroke(); }
      ctx.beginPath(); ctx.moveTo(cx - Rx * 1.2, cy); ctx.lineTo(cx + Rx * 1.2, cy); ctx.moveTo(cx, cy - Ry * 1.2); ctx.lineTo(cx, cy + Ry * 1.2); ctx.stroke();
      if (on && anim) { ctx.save(); ctx.translate(cx, cy); const g = ctx.createConicGradient ? ctx.createConicGradient(t * .9, 0, 0) : null;
        if (g) { g.addColorStop(0, 'rgba(34,229,255,0)'); g.addColorStop(.9, 'rgba(34,229,255,0)'); g.addColorStop(1, 'rgba(34,229,255,.18)'); ctx.fillStyle = g; ctx.beginPath(); ctx.arc(0, 0, Ry * 1.05, 0, 7); ctx.fill(); } ctx.restore(); }
      // bootstrap nodes along the top arc (introducers, not live traffic)
      const B = Array.from({ length: nb }, (_, i) => { const a = -Math.PI / 2 + (i - (nb - 1) / 2) * (nb > 1 ? Math.min(.62, 1.9 / (nb - 1)) : 0); return { x: cx + Math.cos(a) * Rx * 1.05, y: cy + Math.sin(a) * Ry * 1.05, i }; });
      for (const b of B) {
        ctx.setLineDash([3, 6]); ctx.lineDashOffset = on && anim ? -t * 14 : 0; ctx.strokeStyle = on ? 'rgba(255,216,77,.5)' : 'rgba(120,130,160,.28)'; ctx.lineWidth = 1.3;
        ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(b.x, b.y); ctx.stroke(); ctx.setLineDash([]);
        if (on && anim) { const k = ((t * .3 + b.i * .27) % 1), px = lerp(cx, b.x, k), py = lerp(cy, b.y, k); ctx.fillStyle = 'rgba(255,216,77,' + (1 - Math.abs(k - .5) * 1.4) + ')'; ctx.beginPath(); ctx.arc(px, py, 3, 0, 7); ctx.fill(); }
        ctx.save(); ctx.translate(b.x, b.y); ctx.rotate(Math.PI / 4); ctx.fillStyle = on ? '#ffd84d' : '#59627f'; ctx.shadowColor = on ? '#ffd84d' : 'transparent'; ctx.shadowBlur = on ? 14 : 0; ctx.fillRect(-7, -7, 14, 14); ctx.restore();
        ctx.fillStyle = '#b6c3e8'; ctx.font = '600 11px ' + mono; ctx.textAlign = 'center'; ctx.fillText('B' + (b.i + 1), b.x, b.y - 14);
      }
      // peers on inner ellipses (slow drift)
      peers.forEach((p, i) => {
        const a = (i / Math.max(1, peers.length)) * 6.283 + (anim ? t * .07 : 0) + this.t0, k = .46 + (i % 3) * .2, x = cx + Math.cos(a) * Rx * k, y = cy + Math.sin(a) * Ry * k;
        const ok = p.caught_up !== false; const col = on ? (ok ? '34,229,255' : '255,216,77') : '100,113,154';
        const g = ctx.createLinearGradient(cx, cy, x, y); g.addColorStop(0, 'rgba(' + col + ',.6)'); g.addColorStop(1, 'rgba(' + col + ',.18)'); ctx.strokeStyle = g; ctx.lineWidth = 1.6; ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(x, y); ctx.stroke();
        if (on && anim) for (let k2 = 0; k2 < 2; k2++) { const q = ((t * (.45 + (i % 4) * .08) + k2 * .5 + i * .13) % 1), px = p.initiator ? lerp(cx, x, q) : lerp(x, cx, q), py = p.initiator ? lerp(cy, y, q) : lerp(y, cy, q); ctx.fillStyle = 'rgba(' + col + ',' + (.95 - Math.abs(q - .5)) + ')'; ctx.beginPath(); ctx.arc(px, py, 2.8, 0, 7); ctx.fill(); }
        ctx.fillStyle = 'rgb(' + col + ')'; ctx.shadowColor = 'rgb(' + col + ')'; ctx.shadowBlur = on ? 14 : 0; ctx.beginPath(); ctx.arc(x, y, 7, 0, 7); ctx.fill(); ctx.shadowBlur = 0;
        ctx.fillStyle = '#8c9cc8'; ctx.font = '11px ' + mono; ctx.textAlign = 'center'; ctx.fillText('P' + (p.ordinal ?? i + 1), x, y + 22);
      });
      // you
      const pulse = on && anim ? (Math.sin(t * 2.4) + 1) / 2 : .3, col = on ? '34,229,255' : '255,77,106';
      const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, 44 + pulse * 14); g.addColorStop(0, 'rgba(' + col + ',.95)'); g.addColorStop(.35, 'rgba(' + col + ',.28)'); g.addColorStop(1, 'rgba(' + col + ',0)');
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, 60, 0, 7); ctx.fill();
      ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.arc(cx, cy, 8, 0, 7); ctx.fill();
      ctx.fillStyle = on ? '#d6f3ff' : '#ffb3c0'; ctx.font = '700 12px ' + mono; ctx.textAlign = 'center'; ctx.fillText(on ? (this.label.you || 'YOU') : (this.label.offline || 'OFFLINE'), cx, cy + 32);
    }
  };

  // ---------- CPU core grid ----------
  FX.cores = function (box, cores, label) {
    if (box.children.length !== cores.length) box.innerHTML = cores.map((_, i) => '<div class="cc"><em>' + i + '</em><b></b></div>').join('');
    cores.forEach((v, i) => { const c = box.children[i], x = v == null ? 0 : clamp(v / 100, 0, 1); c.style.setProperty('--v', x.toFixed(3)); c.style.setProperty('--h', Math.round(190 - x * 175)); c.querySelector('b').textContent = v == null ? '' : Math.round(v); c.classList.toggle('na', v == null); });
    if (label) box.setAttribute('aria-label', label);
  };

  // ---------- sliding segmented-control thumb ----------
  FX.seg = function () {
    const place = s => { const on = s.querySelector('button.on'), th = s.querySelector('.thumb'); if (!on || !th) { if (th) th.style.opacity = 0; return; } th.style.opacity = 1; th.style.width = on.offsetWidth + 'px'; th.style.height = on.offsetHeight + 'px'; th.style.transform = 'translate(' + on.offsetLeft + 'px,' + on.offsetTop + 'px)'; };
    $$('.seg').forEach(s => { if (s.querySelector('.thumb')) return; const th = document.createElement('i'); th.className = 'thumb'; s.prepend(th);
      new MutationObserver(() => place(s)).observe(s, { attributes: true, subtree: true, attributeFilter: ['class'] }); new ResizeObserver(() => place(s)).observe(s); requestAnimationFrame(() => place(s)); });
  };

  // ---------- card tilt + button ripple ----------
  FX.interactions = function () {
    let raf = 0, cur = null, ev = null;
    const fine = matchMedia('(hover:hover) and (pointer:fine)');
    function tilt() { raf = 0; if (!cur || !ev) return; const r = cur.getBoundingClientRect(), x = (ev.clientX - r.left) / r.width - .5, y = (ev.clientY - r.top) / r.height - .5; cur.style.setProperty('--rx', (-y * 5).toFixed(2) + 'deg'); cur.style.setProperty('--ry', (x * 6).toFixed(2) + 'deg'); }
    document.addEventListener('pointermove', e => {
      if (!FX.high() || !fine.matches) return;
      const c = e.target.closest && e.target.closest('.card.tilt');
      if (cur && c !== cur) { cur.style.setProperty('--rx', '0deg'); cur.style.setProperty('--ry', '0deg'); }
      cur = c; ev = e; if (c && !raf) raf = requestAnimationFrame(tilt);
    }, { passive: true });
    document.addEventListener('pointerleave', () => { if (cur) { cur.style.setProperty('--rx', '0deg'); cur.style.setProperty('--ry', '0deg'); cur = null; } });
    document.addEventListener('pointerdown', e => {
      const b = e.target.closest && e.target.closest('.btn,.seg button,.icon-btn,.lang'); if (!b || !FX.high()) return;
      const r = b.getBoundingClientRect(), s = document.createElement('span'); s.className = 'ripple'; s.style.left = (e.clientX - r.left) + 'px'; s.style.top = (e.clientY - r.top) + 'px'; b.appendChild(s); setTimeout(() => s.remove(), 650);
    }, { passive: true });
    $$('.hero .card,.three .card,#blocks .card,#chainCard,#mapCard').forEach(c => c.classList.add('tilt'));
  };

  // ---------- block-found celebration ----------
  FX.celebrate = function (info) {
    const box = $('#burst'); if (!box) return;
    box.querySelector('.b-h').textContent = info.height != null ? '#' + Number(info.height).toLocaleString() : '';
    box.querySelector('.b-t').textContent = info.title; box.querySelector('.b-s').textContent = info.sub || '';
    box.hidden = false; box.classList.remove('go'); void box.offsetWidth; box.classList.add('go');
    clearTimeout(box._t); box._t = setTimeout(() => { box.hidden = true; box.classList.remove('go'); }, FX.high() ? 5200 : 3200);
    box.onclick = () => { box.hidden = true; };
    if (!FX.high()) return;
    const cv = $('#confetti'), ctx = cv.getContext('2d'); cv.width = innerWidth; cv.height = innerHeight;
    const cols = ['#22e5ff', '#b14dff', '#ff4fd8', '#3dff9e', '#ffd84d', '#ffffff'];
    const cx = innerWidth / 2, cy = innerHeight * .38;
    const ps = Array.from({ length: Math.min(220, Math.floor(innerWidth / 5)) }, () => { const a = Math.random() * 6.283, s = 4 + Math.random() * 15; return { x: cx, y: cy, vx: Math.cos(a) * s, vy: Math.sin(a) * s - 4, r: Math.random() * 5 + 2, c: cols[Math.floor(Math.random() * cols.length)], a: Math.random() * 6, va: (Math.random() - .5) * .5, life: 1, sp: Math.random() < .35 }; });
    let f = 0; const rings = [0, 12, 24];
    (function step() {
      ctx.clearRect(0, 0, cv.width, cv.height); ctx.globalCompositeOperation = 'lighter';
      rings.forEach(d => { const k = (f - d) / 50; if (k > 0 && k < 1) { ctx.strokeStyle = 'rgba(34,229,255,' + (1 - k) * .7 + ')'; ctx.lineWidth = 3 + (1 - k) * 6; ctx.beginPath(); ctx.arc(cx, cy, k * Math.max(innerWidth, innerHeight) * .55, 0, 7); ctx.stroke(); } });
      for (const p of ps) {
        p.vy += .32; p.vx *= .985; p.x += p.vx; p.y += p.vy; p.a += p.va; p.life -= .006; if (p.life <= 0) continue;
        ctx.globalAlpha = Math.max(0, p.life); ctx.fillStyle = p.c;
        if (p.sp) { ctx.beginPath(); ctx.arc(p.x, p.y, p.r * .6, 0, 7); ctx.fill(); ctx.globalAlpha *= .3; ctx.fillRect(p.x - p.vx * 2, p.y - p.vy * 2, p.r * .5, p.r * .5); }
        else { ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.a); ctx.fillRect(-p.r, -p.r / 2, p.r * 2, p.r); ctx.restore(); }
      }
      ctx.globalAlpha = 1; ctx.globalCompositeOperation = 'source-over';
      if (++f < 200 && FX.high()) requestAnimationFrame(step); else ctx.clearRect(0, 0, cv.width, cv.height);
    })();
  };

  // ---------- boot sequence ----------
  FX.boot = (function () {
    const el = () => $('#bootfx'); let done = false, shown = false; const t0 = performance.now(), lines = new Set();
    function show() { return !(sessionStorage.getItem('siwdash.booted') === '1') && !FX.locked && FX.pref !== 'low' && !location.search.includes('noboot'); }
    return {
      init() { const e = el(); if (!e) return; if (!show()) { e.remove(); done = true; return; } shown = true; e.hidden = false; this.line('core', 'INIT // command center'); },
      line(id, text, ok) {
        const e = el(); if (!e || done || lines.has(id)) return; lines.add(id);
        const p = document.createElement('div'); p.className = 'bl' + (ok === false ? ' bad' : ''); p.innerHTML = '<span>▸</span> <em></em><b>' + (ok === false ? 'FAIL' : ok === true ? 'OK' : '') + '</b>';
        e.querySelector('.bl-list').appendChild(p); const em = p.querySelector('em'); let i = 0; (function ty() { em.textContent = text.slice(0, ++i); if (i < text.length) setTimeout(ty, 14); })();
      },
      finish() {
        const e = el(); if (!e || done) return; done = true; sessionStorage.setItem('siwdash.booted', '1');
        const wait = Math.max(0, 1100 - (performance.now() - t0)); setTimeout(() => { e.classList.add('out'); setTimeout(() => e.remove(), 650); }, wait);
      }
    };
  })();

  // ---------- init ----------
  FX.init = function () {
    root.dataset.fx = FX.mode(); FX.overlays(); FX.boot.init(); FX.interactions();
    FX.background($('#bg'));
    applyMode();
  };
})();
