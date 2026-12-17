/* SIWORLD Miner Dashboard front-end. */
(function () {
  'use strict';
  const $ = s => document.querySelector(s), $$ = s => Array.from(document.querySelectorAll(s));
  const LANGS = ['zh', 'zh-CN', 'en'];
  const LANG_LOCALE = { zh: 'zh-TW', 'zh-CN': 'zh-CN', en: 'en-US' };
  const LANG_HTML = { zh: 'zh-Hant', 'zh-CN': 'zh-Hans', en: 'en' };
  const LANG_BTN = { zh: '繁體', 'zh-CN': '简体', en: 'EN' };
  function detectLang() {
    const saved = localStorage.getItem('siwdash.lang');
    if (saved && I18N[saved]) return saved;
    const list = (navigator.languages && navigator.languages.length ? Array.from(navigator.languages) : []).concat(navigator.language || '');
    for (let i = 0; i < list.length; i++) {
      const l = String(list[i] || '').toLowerCase().replace(/_/g, '-');
      if (l === 'zh-cn' || l === 'zh-sg' || l === 'zh-hans' || l.indexOf('zh-hans-') === 0) return 'zh-CN';
      if (l === 'zh-tw' || l === 'zh-hk' || l === 'zh-mo' || l === 'zh-hant' || l.indexOf('zh-hant-') === 0) return 'zh';
    }
    return 'zh';
  }
  const S = { lang: detectLang(), csrf: null, cfg: null, snap: null, chain: null, logs: [], events: [],
    range: +(localStorage.getItem('siwdash.range') || 3600), follow: true, srcOff: new Set(), lvl: 'info', q: '', tl: 'all',
    sound: localStorage.getItem('siwdash.sound') === '1', thrDirty: false, rxSel: null, lastFound: null, connected: false };
  const LV = { debug: 0, info: 1, warn: 2, error: 3 };

  // ---------- i18n ----------
  const has = k => ((I18N[S.lang] || I18N.zh)[k] ?? I18N.zh[k]) != null;
  const tf = (k, f) => has(k) ? t(k) : f;   // translated label, or the fallback when there is no key
  const t = (k, v) => { let s = (I18N[S.lang] || I18N.zh)[k] ?? I18N.zh[k] ?? k; if (v) for (const [a, b] of Object.entries(v)) s = s.split('{' + a + '}').join(b); return s; };
  function applyLang() {
    document.documentElement.lang = LANG_HTML[S.lang] || 'en';
    if (S.wnView) setTimeout(renderWn, 0);
    $$('[data-i18n]').forEach(e => e.textContent = t(e.dataset.i18n));
    $$('[data-i18n-ph]').forEach(e => e.placeholder = t(e.dataset.i18nPh));
    $$('[data-i18n-title]').forEach(e => e.title = t(e.dataset.i18nTitle));
    $('#langBtn').textContent = LANG_BTN[S.lang] || 'EN'; $('#langBtn').setAttribute('aria-label', t('k_lang'));
    $('#wnLang').textContent = LANG_BTN[S.lang] || 'EN'; $('#wnLang').setAttribute('aria-label', t('k_lang'));
    renderRules(); fillThrottleForm(); if (S.snap) render(S.snap); renderTimeline(); renderLogs(true); if (S.chain) renderChain();
    updFx(); (window.SIW ? SIW.onLang : []).forEach(f => f()); moveInd(); if (S.advHint) S.advHint();
  }

  // ---------- formatting ----------
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const NA = () => t('na');
  const loc = () => LANG_LOCALE[S.lang] || 'en-US';
  const num = (v, d = 0) => v == null || !isFinite(v) ? NA() : Number(v).toLocaleString(loc(), { maximumFractionDigits: d, minimumFractionDigits: d });
  const hps = v => { if (v == null || !isFinite(v)) return NA(); const u = ['H/s', 'kH/s', 'MH/s', 'GH/s']; let i = 0; while (Math.abs(v) >= 1000 && i < 3) { v /= 1000; i++; } return num(v, i ? 2 : 0) + ' ' + u[i]; };
  const bytes = v => { if (v == null || !isFinite(v)) return NA(); const u = ['B', 'KiB', 'MiB', 'GiB', 'TiB']; let i = 0; while (v >= 1024 && i < 4) { v /= 1024; i++; } return num(v, i >= 3 ? 2 : 0) + ' ' + u[i]; };
  const dur = s => { if (s == null || !isFinite(s)) return NA(); s = Math.max(0, Math.round(s)); const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
    return d ? `${d}${t('d')} ${h}${t('hr')}` : h ? `${h}${t('hr')} ${m}${t('min')}` : m ? `${m}${t('min')} ${x}${t('sec')}` : `${x}${t('sec')}`; };
  const fmtTime = (ms, full) => { if (!ms) return '—'; const d = new Date(ms); return full ? d.toLocaleString(loc(), { hour12: false }) : d.toLocaleTimeString(loc(), { hour12: false }); };
  const fmtTs = ms => { const d = new Date(ms), p = n => String(n).padStart(2, '0'); return `${d.getMonth() + 1}/${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`; };
  let firstPaint = true;
  function setText(id, v) {
    const e = typeof id === 'string' ? $(id) : id; if (!e) return; const s = String(v);
    const rolling = FX.high() && e.classList.contains('mono') && /\d/.test(s) && s.length <= 14 && !/\s\S+\s/.test(s) && !e.dataset.noOdo;
    if (rolling) { FX.odo(e, s, firstPaint); return; }
    if (e._parts) FX.plain(e, s);
    if (e.textContent !== s) { e.textContent = s; if (FX.high()) { e.classList.remove('flash-num'); void e.offsetWidth; e.classList.add('flash-num'); } }
  }

  // ---------- API ----------
  async function api(path, body, retried) {
    const r = await fetch(path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF': S.csrf, 'X-Siwdash-Source': 'panel' }, body: JSON.stringify(body) } : {});
    const j = await r.json().catch(() => ({}));
    if (r.status === 403 && body && !retried && /csrf/i.test(j.error || '')) {
      // the dashboard restarted (update or reboot): take its new token and send the same request again
      await refreshToken();
      return api(path, body, true);
    }
    if (!r.ok) throw new Error(j.error || j.message || r.status);
    return j;
  }
  async function refreshToken() {
    try { const b = await (await fetch('/api/bootstrap', { cache: 'no-store' })).json(); if (b.csrf) S.csrf = b.csrf; return b; } catch (e) { return null; }
  }

  function toast(msg, kind = 'info', ms = 4500) {
    const d = document.createElement('div'); d.className = 'toast ' + kind; d.textContent = msg; $('#toasts').appendChild(d);
    setTimeout(() => { d.style.opacity = '0'; d.style.transition = 'opacity .4s'; setTimeout(() => d.remove(), 400); }, ms);
  }
  function beep() {
    if (!S.sound) return;
    try { const a = new (window.AudioContext || window.webkitAudioContext)(); [523, 659, 784, 1046].forEach((f, i) => { const o = a.createOscillator(), g = a.createGain(); o.frequency.value = f; o.type = 'triangle'; g.gain.setValueAtTime(.12, a.currentTime + i * .12); g.gain.exponentialRampToValueAtTime(.001, a.currentTime + i * .12 + .3); o.connect(g).connect(a.destination); o.start(a.currentTime + i * .12); o.stop(a.currentTime + i * .12 + .32); }); } catch (e) { /* ignore */ }
  }

  // ---------- charts ----------
  const C = Charts;
  const gauge = new FX.Gauge($('#gauge'));
  const chainViz = new FX.Chain($('#chainViz'));
  const netMap = new FX.NetMap($('#netMap'));
  const hrChart = new C.LineChart($('#hrChart'), {
    yFmt: (v, full) => full ? hps(v) : (v >= 1000 ? (v / 1000).toFixed(1) + 'k' : Math.round(v)), yMin: 0,
    xFmt: (ms, full) => full ? fmtTime(ms, true) : (S.range > 86400 ? new Date(ms).toLocaleDateString() : fmtTime(ms).slice(0, 5)),
    series: [{ k: 'hr10', c: '#b14dff', w: 1.5, n: () => t('hr_10') }, { k: 'hr1', c: '#22e5ff', w: 2.2, glow: true, fill: 'rgba(34,229,255,.25)', n: () => t('hr_1') }]
  });
  const hChart = new C.LineChart($('#hChart'), {
    yFmt: v => Math.round(v).toLocaleString(), step: true,
    xFmt: (ms, full) => full ? fmtTime(ms, true) : (S.range > 86400 ? new Date(ms).toLocaleDateString() : fmtTime(ms).slice(0, 5)),
    series: [{ k: 'tip', c: '#ff4fd8', w: 1.5, dash: [5, 4], n: () => t('network_tip') }, { k: 'height', c: '#3dff9e', w: 2.2, glow: true, n: () => t('local_height') }]
  });
  const btChart = new C.BarChart($('#btChart'), { ref: 300, refLabel: () => t('target') + ' 300s', yFmt: v => Math.round(v) + 's',
    tip: d => `#${d.label}<br>${Math.round(d.v)} s<br><span style="color:#9aa8cc">${esc(d.mode || '')}</span>` });
  $('#hrLegend').innerHTML = `<span><i style="background:#22e5ff"></i>1 min</span><span><i style="background:#b14dff"></i>10 min</span>`;

  async function loadHistory() {
    try {
      const h = await api('/api/history?range=' + S.range + '&points=360');
      const rows = h.rows.map(r => Object.assign(r, { t: r.ts }));
      hrChart.set(rows, null, t('na')); hChart.set(rows, null, t('na')); thChart.set(rows, null, t('na'));
    } catch (e) { /* ignore */ }
  }
  $$('#rangeSeg button').forEach(b => b.onclick = () => setRange(+b.dataset.r));
  function setRange(r) { S.range = r; localStorage.setItem('siwdash.range', r); $$('#rangeSeg button').forEach(x => x.classList.toggle('on', +x.dataset.r === r)); loadHistory(); }

  // ---------- render snapshot ----------
  function stateOf(s) {
    const r = stateOf0(s), nm = s.not_mining;
    // the header pill never says "mining" while the overview banner says why it is not (throttle pause, miner error)
    if (r[0] === 'ok' && nm) return nm.code === 'miner_failure' ? ['bad', 'st_failed'] : nm.by === 'throttle' ? ['sync', 'st_paused'] : ['sync', 'st_unknown'];
    return r;
  }
  function stateOf0(s) {
    const st = s.status, svc = s.service || {};
    if (!st) return svc.active_state === 'failed' ? ['bad', 'st_failed'] : ['bad', 'st_offline'];
    if (svc.active_state === 'failed') return ['bad', 'st_failed'];
    if (svc.active_state === 'activating') return ['sync', 'st_starting'];
    if (!st.running) return ['bad', 'st_stopped'];
    // 1.1.7 (owner: "why syncing again?"): a new block arrived and the official miner waits ~30-60 s for it to be
    // validated; the node calls that "not caught up" for a moment though it is at most one block behind. Not syncing.
    const tip = s.network_tip, h = st.local_height;
    // same rule as the desktop app (diag.rs BETWEEN_BLOCKS / behind): an unknown network height is not "behind"
    const behind = Number.isFinite(h) && Number.isFinite(tip) && tip > h + 1;
    const betweenBlocks = ['awaiting_validated_parent_state', 'preparing', 'refilling', 'networking', 'committing', 'waiting_for_padding'].includes(st.phase)
      && Number.isFinite(h) && h > 0 && !behind;
    if (st.sync_status && st.sync_status !== 'caught_up' && !betweenBlocks) return ['sync', 'st_syncing'];
    if (st.phase === 'mining') return ['ok', 'st_mining'];
    // caught up and running, but briefly between blocks (e.g. awaiting_validated_parent_state right after a new block):
    // still mining from the user's point of view, so no yellow "syncing" pill and no raw internal phase name.
    if ((st.sync_status === 'caught_up' || betweenBlocks) && st.phase && st.phase !== 'unconfigured') return ['ok', 'st_mining_wait'];
    return ['sync', st.phase ? null : 'st_unknown', st.phase];
  }

  // ---------- why this PC is not mining (overview banner) ----------
  // The cause comes from the dashboard (siwdash/why.py, the desktop app's diagnosis codes). Only plain wording is
  // shown: unknown codes fall back to "unknown", throttle reasons without a label are left out.
  const WHY_HOT = new Set(['cpu_hot', 'gpu_hot']);
  function whyView(nm) {
    if (!nm) return null;
    const v = { cls: 'info', title: '', body: '', start: nm.action === 'start' };
    switch (nm.code) {
      case 'miner_stopped':
        if (nm.by === 'user') { v.cls = 'warn'; v.title = t('why_t_user'); v.body = t('why_b_user'); }
        else if (nm.by === 'throttle') {
          const rs = (nm.reasons || []).filter(r => has('rs_' + r));
          const hot = rs.some(r => WHY_HOT.has(r));
          v.title = t(hot ? 'why_t_hot' : 'why_t_throttle');
          v.body = hot ? t('why_b_hot') : rs.length ? t('why_b_throttle', { r: rs.map(r => t('rs_' + r)).join(S.lang === 'en' ? ', ' : '、') }) : t('why_b_throttle0');
          if (nm.resume_in_s != null) v.body += ' ' + t('why_resume', { s: dur(nm.resume_in_s) });
        } else if (nm.by === 'restart') { v.title = t('why_t_restart'); v.body = t('why_b_restart'); }
        else { v.cls = 'bad'; v.title = t(nm.failed ? 'why_t_failed' : 'why_t_stopped'); v.body = t(nm.failed ? 'why_b_failed' : 'why_b_stopped'); }
        break;
      case 'syncing':
        if (nm.starting) { v.title = t('why_t_starting'); v.body = t('why_b_starting'); }
        else {
          v.title = t('why_t_syncing');
          v.body = nm.h != null && nm.tip != null ? t('why_b_syncing', { h: num(nm.h), tip: num(nm.tip), p: nm.pct != null ? num(nm.pct, 1) : '—' }) : t('why_b_syncing0');
        }
        break;
      case 'low_wsl_memory': v.cls = 'bad'; v.title = t('why_t_low_wsl_memory'); v.body = t('why_b_low_wsl_memory', { g: num(nm.gb, 1) }); break;
      case 'no_peers': v.title = t('why_t_no_peers'); v.body = t('why_b_no_peers'); break;
      case 'miner_failure': v.cls = 'bad'; v.title = t('why_t_miner_failure'); v.body = t('why_b_miner_failure'); break;
      case 'not_installed': v.cls = 'warn'; v.title = t('why_t_not_installed'); v.body = t('why_b_not_installed'); break;
      default: v.cls = 'bad'; v.title = t('why_t_unknown'); v.body = t('why_b_unknown');
    }
    return v;
  }
  function renderWhy(s) {
    const nm = s.not_mining || null, v = whyView(nm), box = $('#whyBox');
    box.hidden = !v;
    $('#mined').classList.toggle('idle', !!v); $('#minedIdle').hidden = !v;
    // reward estimate: no per-day number or reward split while nothing is mined (history stays below)
    $('#earnBig').hidden = $('#splitBar').hidden = $('#splitLegend').hidden = !!v; $('#earnEmpty').hidden = !v;
    if (!v) return;
    box.className = 'why ' + v.cls;
    $('#whyTitle').textContent = v.title; $('#whyBody').textContent = v.body;
    const busy = s.job && s.job.state === 'running', active = (s.service || {}).active_state;
    const sb = $('#whyStart'); sb.hidden = !v.start; sb.disabled = busy || active === 'active' || active === 'activating';
  }
  $('#whyStart').onclick = () => control('service', 'start', t('confirm_start'), t('confirm_start_b'));

  // "what have I mined": totals and per-day rows from the blocks this dashboard recorded
  function dayKey(ms) { const d = new Date(ms); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }
  function dismissed(k, v) {
  try { return localStorage.getItem('siwdash.keep.' + k) === String(v); } catch (e) { return false; }
}
function setDismissed(k, v) {
  try { localStorage.setItem('siwdash.keep.' + k, String(v)); } catch (e) { /* ignore */ }
}
function overCacheDismissed(oc) {
  try { return localStorage.getItem('siwdash.keepThreads') === oc.threads + '/' + oc.fit; } catch (e) { return false; }
}

function renderMined(blocks, eco) {
    const total = (eco.matured_sip || 0) + (eco.pending_sip || 0);
    const today = dayKey(Date.now());
    const byDay = new Map();
    for (const b of blocks) { if (!b.ts) continue; const k = dayKey(b.ts); const v = byDay.get(k) || { n: 0, sip: 0 }; v.n++; v.sip += b.available_sip || 0; byDay.set(k, v); }
    const td = byDay.get(today) || { n: 0, sip: 0 };
    setText('#minedSip', num(total, 2));
    setText('#minedToday', t('mined_today_v', { n: num(td.n), sip: num(td.sip, 2) }));
    setText('#minedBlocks', num(blocks.length));
    setText('#minedUsable', num(eco.matured_sip || 0, 2) + ' SIP');
    setText('#minedPending', num(eco.pending_sip || 0, 2) + ' SIP');
    const rows = [...byDay.entries()].sort((a, b) => a[0] < b[0] ? 1 : -1);
    const html = rows.length ? rows.map(([d, v]) => `<tr><td>${esc(d)}${d === today ? ' · ' + esc(t('mined_today')) : ''}</td><td>${num(v.n)}</td><td>${num(v.sip, 2)}</td></tr>`).join('')
      : `<tr><td colspan="3" class="dim">${esc(t('daily_empty'))}</td></tr>`;
    const tb = $('#dailyRows'); if (tb.innerHTML !== html) tb.innerHTML = html;
  }

  function render(s) {
    // the dashboard was updated underneath this page: load the new page (code and token) by itself
    const dv = (s.static || {}).dashboard_version;
    if (dv && S.pageVer && dv !== S.pageVer && !S.reloading) { S.reloading = true; setTimeout(() => location.reload(), 300); }
    if (dv && !S.pageVer) S.pageVer = dv;
    S.snap = s;
    const st = s.status || {}, hw = st.hardware || {}, hr = st.hashrate || {}, sys = s.system || {}, node = s.node || {}, net = s.network || {}, pub = s.public || {}, eco = s.economics || {}, stc = s.static || {};
    // header
    const [cls, key, raw] = stateOf(s);
    $('#statePill').className = 'pill ' + cls; $('#stateText').textContent = key ? t(key) : raw;
    $('#demoBadge').hidden = !stc.demo; $('#demoBlock').hidden = !stc.demo;
    $('#dashVer').textContent = stc.dashboard_version ? 'v' + stc.dashboard_version : '';
    renderTemp(s);
    renderRec(s);
    const ar = s.block_archive;
    $('#archInfo').textContent = !ar ? t('arch_wait') : t('arch_v', { n: ar.files, src: ar.src_files, mb: ar.mb,
      at: ar.last ? new Date(ar.last).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '—' });
    const ban = $('#banner');
    const hl = s.health || {}, jobBusy = s.job && s.job.state === 'running';
    if (s.status_error) { ban.hidden = false; ban.className = 'banner'; banHtml(ban, esc(t('status_err') + s.status_error)); }
    else if (hl.stuck_h0 && hl.stuck_h0.alert) {
      ban.hidden = false; ban.className = 'banner';
      banHtml(ban, `${esc(t('h0_stuck', { m: hl.stuck_h0.minutes, tip: hl.stuck_h0.tip }))} <button class="btn small" id="fixResync" ${jobBusy ? 'disabled' : ''}>${esc(t('h0_fix'))}</button>`);
      $('#fixResync').onclick = () => control('resync', null, t('h0_fix'), t('h0_fix_body'));
    } else if (hl.threads_low) {
      ban.hidden = false; ban.className = 'banner info';
      banHtml(ban, `${esc(t('thr_low', { n: hl.threads_low.threads, r: hl.threads_low.recommended }))} <button class="btn small" id="fixThreads" ${jobBusy ? 'disabled' : ''}>${esc(t('thr_fix', { r: hl.threads_low.recommended }))}</button>`);
      $('#fixThreads').onclick = () => control('threads', String(hl.threads_low.recommended), t('thr_fix', { r: hl.threads_low.recommended }), t('thr_fix_body'));
    } else if (hl.mem_low && !dismissed('memLow', hl.mem_low.mode)) {
      const ml = hl.mem_low;
      ban.hidden = false; ban.className = 'banner info';
      banHtml(ban, `${esc(t('mem_low', { g: ml.avail_gb }))} ${ml.mode === 'fast' ? `<button class="btn small" id="fixMem" ${jobBusy ? 'disabled' : ''}>${esc(t('mem_light'))}</button>` : ''} <button class="btn small ghost" id="skipMem">${esc(t('thr_keep'))}</button>`);
      if ($('#fixMem')) $('#fixMem').onclick = () => control('randomx', 'light', t('mem_light'), t('confirm_cfg_b'));
      $('#skipMem').onclick = () => { setDismissed('memLow', ml.mode); ban.hidden = true; };
    } else if (tempBanner(s.temp_component, ban, true)) {
      // shown by tempBanner(): an install / remove in progress
    } else if (hl.light_mode && !dismissed('lightMode', 'light')) {
      ban.hidden = false; ban.className = 'banner info';
      banHtml(ban, `${esc(t('light_hint', { g: hl.light_mode.linux_gb ?? '—' }))} <button class="btn small ghost" id="skipLight">${esc(t('wn_ok'))}</button>`);
      $('#skipLight').onclick = () => { setDismissed('lightMode', 'light'); ban.hidden = true; };
    } else if (hl.threads_over_cache && !overCacheDismissed(hl.threads_over_cache)) {
      const oc = hl.threads_over_cache;
      ban.hidden = false; ban.className = 'banner info';
      banHtml(ban, `${esc(t('thr_cache', { n: oc.threads, f: oc.fit, l3: oc.l3_mib }))} <button class="btn small" id="fixThreads" ${jobBusy ? 'disabled' : ''}>${esc(t('thr_fix', { r: oc.fit }))}</button> <button class="btn small ghost" id="skipThreads">${esc(t('thr_keep'))}</button>`);
      $('#fixThreads').onclick = () => control('threads', String(oc.fit), t('thr_fix', { r: oc.fit }), t('thr_fix_body'));
      $('#skipThreads').onclick = () => { try { localStorage.setItem('siwdash.keepThreads', oc.threads + '/' + oc.fit); } catch (e) { /* ignore */ } setDismissed('recThr', (s.recommend && s.recommend.threads || {}).value); ban.hidden = true; };
    } else if (tempBanner(s.temp_component, ban, false)) {
      // shown by tempBanner(): its outcome or the offer, after every other hint (1.1.7 review)
    } else { ban.hidden = true; ban.dataset.k = ''; ban.dataset.html = ''; }
    renderWhy(s);

    // gauge
    const cur = hr.current ?? hr.m1;
    const maxHr = Math.max(100, (hw.maximum_threads || st.threads || 8) * 140, (s.hr_avg_24h || 0) * 1.25, (cur || 0) * 1.1);
    gauge.set(cur || null, maxHr, s.hr_avg_1h || null);
    setText('#hrNow', cur == null ? '—' : num(cur));
    setText('#hr1', hps(hr.m1)); setText('#hr10', hps(hr.m10)); setText('#hr24', hps(s.hr_eff_24h ?? s.hr_eff_1h ?? s.hr_avg_24h));
    const dl = $('#hrDelta');
    if (cur != null && s.hr_avg_1h) { const p = (cur / s.hr_avg_1h - 1) * 100; dl.textContent = (p >= 0 ? '▲ ' : '▼ ') + Math.abs(p).toFixed(1) + '% vs ' + t('hr_avg'); dl.className = 'delta ' + (Math.abs(p) < 5 ? '' : p >= 0 ? 'up' : 'down'); } else { dl.textContent = st.running ? t('collecting') : ''; dl.className = 'delta'; }
    $('#hrSource').textContent = st.source === 'status-text' ? 'status (text)' : '';
    const so = s.stops_1h;
    $('#powAttempts').textContent = (st.pow_attempts != null ? 'PoW attempts ' + num(st.pow_attempts) : '')
      + (so && so.n ? ' · ' + t('stops_line', { n: so.n, sec: so.sec, nn: so.nob_n }) : '');

    // sync
    setText('#localH', st.local_height == null ? '—' : num(st.local_height)); setText('#tipH', net.tip == null ? '—' : num(net.tip));
    const prog = net.progress != null ? Math.min(1, net.progress) : (st.sync_status === 'caught_up' ? 1 : 0);
    $('#syncBar').style.width = (prog * 100).toFixed(2) + '%';
    $('#syncPct').textContent = net.progress != null ? (net.progress * 100).toFixed(2) + '%' : NA();
    $('#behind').textContent = net.behind != null ? (net.behind <= 0 ? t('synced') + ' ✓' : t('behind', { n: num(net.behind) })) : '';
    const tag = $('#syncTag'); tag.textContent = st.sync_status === 'caught_up' ? t('sync_caught_up') : (st.sync_status || NA()); tag.className = 'tag ' + (st.sync_status === 'caught_up' ? 'good' : st.sync_status ? 'warn' : '');
    setText('#peers', st.connections == null ? NA() : st.connections); drawPeers(st.connections || 0);
    setText('#ckpt', st.checkpoint_height == null ? NA() : num(st.checkpoint_height));
    setText('#avgBlock', pub.average_block_seconds ? num(pub.average_block_seconds, 0) + ' s' : NA());
    setText('#netHr', hps(pub.network_hashrate != null ? pub.network_hashrate : pub.network_hashrate_observed));  // same number as siworld.io (2^256 / target / 300 s)
    // siworld.io numbers older than 5 minutes (site down or slow): grey them and say how old they are
    const pubOld = s.public_age_s != null && s.public_age_s > 300;
    ['#netHr', '#avgBlock'].forEach(id => { const el = $(id); if (el) { el.classList.toggle('stale', pubOld); el.title = pubOld ? t('pub_stale', { m: Math.round(s.public_age_s / 60) }) : (s.public_source === 'local' ? t('pub_local', { n: s.local_window_blocks || '' }) : ''); } });

    // hunt
    const est = eco.estimate;
    const blocks = eco.blocks || [];
    const lastMs = st.last_mined_unix_ms || (blocks[0] && blocks[0].ts) || null;
    const since = lastMs ? Math.max(0, (Date.now() - lastMs) / 1000) : (s.uptime_ms ? s.uptime_ms / 1000 : null);
    setText('#eta', est ? dur(est.seconds_per_block) : NA()); setText('#perDay', est ? num(est.blocks_per_day, 2) : NA());
    setText('#sinceLast', since != null ? dur(since) + (lastMs ? '' : '*') : NA());
    setText('#foundTotal', num(blocks.length) + (st.session_mined_blocks != null ? ` (${t('this_run')} ${st.session_mined_blocks})` : ''));
    const prob = est && since != null ? 1 - Math.exp(-since / est.seconds_per_block) : null;
    FX.ring($('#luck'), prob || 0, { width: 10, pad: 10, colors: ['#3dff9e', '#ffd84d', '#ff4fd8'] }, C.ring);
    setText('#luckPct', prob == null ? '—' : Math.max(0, Math.min(100, Math.round(prob * 100))) + '%');
    $('#shareLine').textContent = (est && est.network_share != null ? t('share', { p: (est.network_share * 100).toFixed(2) }) : (s.public_enabled ? (s.public_error ? t('public_err') : '') : t('public_off')))
      + (pubOld ? ' · ' + t('pub_stale', { m: Math.round(s.public_age_s / 60) }) : '')
      + (s.public_source === 'local' ? ' · ' + t('pub_local', { n: s.local_window_blocks || '' }) : '');

    // earnings
    const b = eco.block || {};
    setText('#sipDay', est ? num(est.sip_per_day_available, 2) : '—');
    setText('#perBlock', b.available != null ? num(b.available, 4) + ' SIP' : NA());
    setText('#matured', num(eco.matured_sip || 0, 2) + ' SIP'); setText('#pending', num(eco.pending_sip || 0, 2) + ' SIP');
    renderMined(blocks, eco);
    const nc = eco.next_change; setText('#nextCut', nc ? t('blocks_later', { n: num(nc.blocks_left) }) : NA()); $('#nextCut').title = nc ? `#${nc.height} → ${(nc.subsidy / 1e8).toFixed(4)} SIP` : '';
    $('#modeTag').textContent = (st.reward_mode || 'n/a').toUpperCase();
    if (b.subsidy) {
      const parts = [[b.available, '#3dff9e', t('avail_short')], [b.voyager_to_pool, '#b14dff', t('to_pool')], [b.burn, '#ff4d6a', t('burn')], [b.dev_fund, '#64719a', t('dev_fund')], [b.holder_pool, '#ffd84d', t('pool3')]];
      $('#splitBar').innerHTML = parts.map(p => `<i style="width:${(p[0] / b.subsidy * 100).toFixed(2)}%;background:${p[1]}" title="${esc(p[2])}"></i>`).join('');
      $('#splitLegend').innerHTML = parts.map(p => `<span><i style="background:${p[1]}"></i>${esc(p[2])} ${num(p[0], 2)}</span>`).join('');
      $('#splitBar').title = t('voyager_note');
    }

    // cpu
    $('#cpuModel').textContent = hw.cpu_model ? `${hw.cpu_model} · ${hw.physical_cores ?? '?'}C/${hw.logical_cores ?? '?'}T` : '';
    const cores = sys.cores || [], box = $('#cores');
    if (box.children.length !== cores.length) box.innerHTML = cores.map((_, i) => `<div class="core"><em>${i}</em><i></i><span></span></div>`).join('');
    cores.forEach((v, i) => { const c = box.children[i]; c.querySelector('i').style.height = (v || 0) + '%'; c.querySelector('span').textContent = v == null ? '' : Math.round(v); c.classList.toggle('hot', v > 90); });
    // On Windows the numbers come from Windows itself (same source as the smart-yield panel), so both cards agree.
    // The per-core grid above stays the Linux (WSL) view.
    const wm = (s.throttle || {}).metrics || {}, win = wm.source === 'windows' && !wm.windows_error;
    const useWin = win && wm.cpu_total != null && wm.miner_cpu != null;  // both from Windows, or both from Linux
    const cpuT = useWin ? wm.cpu_total : sys.cpu_total;
    const cpuM = useWin ? wm.miner_cpu : (sys.proc ? sys.proc.cpu_pct : null);
    setText('#cpuTotal', cpuT == null ? NA() : cpuT.toFixed(0) + '%');
    setText('#minerCpu', cpuM == null ? NA() : cpuM.toFixed(0) + '%');
    setText('#coresNote', useWin ? t('cores_wsl') : '');
    setText('#load', sys.load ? sys.load.map(x => x.toFixed(2)).join(' ') : NA());

    // memory
    const rss = st.miner_rss_bytes || (sys.proc || {}).rss;
    const winMem = win && wm.mem_total_bytes != null && wm.mem_avail_bytes != null;
    const mem = winMem ? { total: wm.mem_total_bytes, available: wm.mem_avail_bytes } : (sys.mem || {});
    const used = mem.total && mem.available ? mem.total - mem.available : null;
    C.donut($('#memDonut'), [{ v: rss || 0, c: '#22e5ff', glow: true }, { v: Math.max(0, (used || 0) - (rss || 0)), c: '#b14dff' }, { v: mem.available || 0, c: 'rgba(255,255,255,.14)' }]);
    setText('#rss', bytes(rss)); setText('#memOther', used != null ? bytes(Math.max(0, used - (rss || 0))) : NA()); setText('#memAvail', bytes(mem.available));
    setText('#fastNeed', bytes(hw.fast_memory_bytes));
    setText('#hugeMem', (sys.proc || {}).huge_pages_bytes == null ? NA() : bytes(sys.proc.huge_pages_bytes));
    const rx = $('#rxTag'); rx.textContent = st.randomx_mode ? 'RandomX ' + st.randomx_mode.toUpperCase() + (st.randomx_preference ? ' · pref ' + st.randomx_preference : '') : NA(); rx.className = 'tag ' + (st.randomx_mode === 'fast' ? 'good' : st.randomx_mode ? 'warn' : '');
    // 2.0.5 steady speed: under a cap fewer threads run; her own setting stays what she chose
    const own = ownThreads(s);
    setText('#threads', st.threads == null ? NA() : (own !== st.threads ? t('thr_steady', { n: st.threads, f: own }) : st.threads + (hw.maximum_threads ? ' / ' + hw.maximum_threads : '')));
    setText('#uptime', dur(s.uptime_ms != null ? s.uptime_ms / 1000 : null));
    setText('#watchdog', st.watchdog_restarts == null ? NA() : st.watchdog_restarts);

    // controls
    $('#svcName').textContent = stc.service_name || '';
    const active = (s.service || {}).active_state;
    const busy = s.job && s.job.state === 'running';
    $$('.control .btns .btn').forEach(bt => {
      const a = bt.dataset.act; bt.disabled = busy || (a === 'start' && (active === 'active' || active === 'activating')) || (a === 'stop' && active !== 'active' && active !== 'activating') || (a === 'restart' && active !== 'active' && active !== 'failed');
    });
    const sl = $('#thrSlider');
    if (hw.maximum_threads) sl.max = hw.maximum_threads;
    if (!S.thrDirty) { sl.value = ownThreads(s) || hw.recommended_threads || 1; }
    updSlider();
    $('#thrHint').textContent = hw.recommended_threads ? t('recommended', { r: hw.recommended_threads, p: hw.physical_cores ?? '?', m: hw.maximum_threads }) : '';
    if (S.rxSel == null) S.rxSel = st.randomx_preference || 'auto';
    $$('#rxSeg button').forEach(x => x.classList.toggle('on', x.dataset.v === S.rxSel));
    $('#thrApply').disabled = $('#thrAuto').disabled = $('#rxApply').disabled = busy;
    renderJob(s.job);

    // blocks
    const tb = $('#blocksTbl tbody');
    tb.innerHTML = blocks.map(bk => {
      const done = bk.blocks_left === 0, frac = bk.blocks_left == null ? 0 : 1 - bk.blocks_left / (eco.maturity_blocks || 24);
      return `<tr><td>#${num(bk.height)}</td><td>${esc(fmtTs(bk.ts))}</td><td>${num(bk.available_sip, 4)}</td><td><div class="mat"><div class="bar"><i style="width:${(frac * 100).toFixed(0)}%"></i></div><span>${done ? '✓' : (bk.blocks_left == null ? NA() : bk.blocks_left)}</span></div></td></tr>`;
    }).join('');
    $('#blocksEmpty').hidden = blocks.length > 0;
    if (S.lastFound != null && blocks.length > S.lastFound) celebrate(blocks[0]);
    S.lastFound = blocks.length;

    // network
    setText('#mesh', node.mesh_neighbors ?? NA()); setText('#verAddr', node.verified_addresses ?? NA());
    setText('#inbound', node.inbound_reachable == null ? NA() : (node.inbound_reachable ? t('yes') : t('inbound_no')));
    setText('#reorg', node.reorganization_status || NA());
    $('#peerTbl tbody').innerHTML = (node.peers || []).map(p => `<tr><td>${esc(p.ordinal)}</td><td>${p.head_height == null ? NA() : num(p.head_height)}</td><td>${p.caught_up ? '✓' : '…'}</td><td>${p.initiator ? 'out' : 'in'}</td></tr>`).join('') || `<tr><td colspan="4">${NA()}</td></tr>`;
    renderStatic(stc, st);
    renderThrottle(s.throttle);
    updateMap(s, stc, st, node);
    renderChainViz();
    firstPaint = false;
    if (window.SIW) SIW.onSnap.forEach(f => f(s));
  }

  function updateMap(s, stc, st, node) {
    const boots = (((stc.package || {}).network || {}).bootstrap || []).length || 3;
    const conns = st.connections == null ? 0 : st.connections;
    let peers = (node.peers || []).map(p => ({ ordinal: p.ordinal, caught_up: p.caught_up, initiator: p.initiator }));
    if (!peers.length && conns > 0) peers = Array.from({ length: Math.min(conns, 12) }, (_, i) => ({ ordinal: i + 1, caught_up: true, initiator: true }));
    const running = !!st.running && conns > 0;
    netMap.set({ peers: running ? peers : [], boots, running, label: { you: t('map_you'), offline: st.running ? t('map_nopeers') : t('map_offline') } });
    $('#mapHint').textContent = st.running ? t('map_hint', { p: conns, b: boots }) : t('map_hint_off', { b: boots });
  }

  function renderChainViz() {
    const c = S.chain || {}, s = S.snap || {}, st = s.status || {}, eco = s.economics || {};
    let list = [], src = '';
    if (c.blocks && c.blocks.length) { src = t('public_src'); list = c.blocks.filter(b => b.height != null).map(b => ({ height: b.height, ts: b.ts, mode: b.mode, slots: b.slots })); }
    else if (c.local_blocks && c.local_blocks.length) { src = t('local_src'); list = c.local_blocks.filter(b => b.height != null).map(b => ({ height: b.height, ts: b.ts ? b.ts / 1000 : null })); }
    const mine = new Set((eco.blocks || []).map(b => b.height));
    const sp = S.lang === 'en' ? ' ' : '';
    const ago = ts => { const d = Math.max(0, Date.now() / 1000 - ts); return d < 60 ? Math.round(d) + t('sec') + sp + t('ago') : d < 3600 ? Math.round(d / 60) + t('min') + sp + t('ago') : dur(d) + sp + t('ago'); };
    chainViz.set(list, mine, st.local_height, { clock: ts => fmtTime(ts * 1000), age: ago, mine: t('lg_mine_short'), local: t('lg_local_short') });
    $('#chainSrc').textContent = src;
    const tag = $('#chainTag'); tag.textContent = list.length ? '#' + list[list.length - 1].height.toLocaleString() : NA(); tag.className = 'tag ' + (list.length ? 'good' : '');
    $('#chainViz').dataset.empty = list.length ? '' : t('chain_empty');
  }

  function renderStatic(stc, st) {
    const pkg = stc.package || {}, netj = pkg.network || {}, build = pkg.build || {}, ver = stc.version || {};
    $('#boot').innerHTML = (netj.bootstrap || []).map(b => `<li class="pinned"><b>${esc(b.endpoint)}</b><small>${esc(b.fingerprint)}</small></li>`).join('') || `<li>${NA()}</li>`;
    const vt = $('#verifyTag'); const vok = stc.verify_network && stc.verify_network.ok;
    vt.textContent = stc.verify_network ? (vok ? 'verify-network ✓' : 'verify-network ✗') : NA(); vt.className = 'tag ' + (vok ? 'good' : stc.verify_network ? 'bad' : '');
    const nid = st.network_id || netj.network_id;
    const idMatch = st.network_id && netj.network_id ? (st.network_id === netj.network_id ? ' ✓' : ' ✗') : '';
    $('#ids').innerHTML = `<div>${t('network_id')}: ${esc(nid || NA())}${idMatch}</div><div>${t('genesis')}: ${esc(netj.genesis_id || NA())}</div>`;
    const sha = ver.binary_sha256;
    const st2 = $('#shaTag'); st2.textContent = stc.binary_matches_build == null ? 'SHA ' + t('unknown') : (stc.binary_matches_build ? 'SHA ' + t('verified') + ' ✓' : 'SHA ' + t('mismatch') + ' ✗');
    st2.className = 'tag ' + (stc.binary_matches_build ? 'good' : stc.binary_matches_build === false ? 'bad' : '');
    const rows = [[t('version'), ver.version], [t('base_commit'), build.base_commit ? build.base_commit.slice(0, 12) : null], [t('build_status'), build.status],
      [t('bin_sha'), sha ? sha.slice(0, 16) + '…' + sha.slice(-8) : null], [t('pkg'), pkg.dir], ['ISA', build.required_instruction_set], ['Dashboard', stc.dashboard_version ? 'v' + stc.dashboard_version : null]];
    $('#integrity').innerHTML = rows.map(r => `<div><span>${esc(r[0])}</span><b>${esc(r[1] || NA())}</b></div>`).join('');
    const addr = stc.address_full || st.short_address || st.address_preview;
    $('#addr').textContent = addr || NA(); $('#addr').title = addr || '';
  }

  function drawPeers(n) {
    const { ctx, w, h } = C.setup($('#peerViz')); ctx.clearRect(0, 0, w, h);
    const cx = 14, cy = h / 2; const k = Math.min(n, 8); const tt = performance.now() / 1000;
    for (let i = 0; i < k; i++) { const x = 34 + i * ((w - 44) / Math.max(1, 7)), y = cy + Math.sin(tt * 2 + i) * 6;
      ctx.strokeStyle = 'rgba(34,229,255,.35)'; ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(x, y); ctx.stroke();
      ctx.fillStyle = '#b14dff'; ctx.beginPath(); ctx.arc(x, y, 3.5, 0, 7); ctx.fill(); }
    ctx.fillStyle = n ? '#22e5ff' : '#ff4d6a'; ctx.shadowColor = ctx.fillStyle; ctx.shadowBlur = 10; ctx.beginPath(); ctx.arc(cx, cy, 5, 0, 7); ctx.fill(); ctx.shadowBlur = 0;
  }
  FX.task(() => { if (S.snap) drawPeers((S.snap.status || {}).connections || 0); }, 10, $('#peerViz')); FX.watch($('#peerViz'));

  function renderChain() {
    const c = S.chain || {};
    let list = [], src = '';
    if (c.blocks && c.blocks.length > 2) {
      src = t('public_src');
      for (let i = 1; i < c.blocks.length; i++) { const a = c.blocks[i - 1], b = c.blocks[i]; if (a.ts && b.ts) list.push({ label: b.height, v: Math.max(0, b.ts - a.ts), mode: b.mode, c: b.mode === 'holder' ? '#ffd84d' : '#22e5ff' }); }
    } else if (c.local_blocks && c.local_blocks.length > 2) {
      src = t('local_src');
      const lb = c.local_blocks.filter(b => b.ts);
      for (let i = 1; i < lb.length; i++) if (lb[i].height === lb[i - 1].height + 1) list.push({ label: lb[i].height, v: Math.max(0, (lb[i].ts - lb[i - 1].ts) / 1000) });
    }
    list = list.slice(-60);
    renderChainViz();
    btChart.set(list, c.error ? t('public_err') : t('na'));
    $('#btSource').textContent = src;
    $('#btLegend').innerHTML = src === t('public_src') ? `<span><i style="background:#22e5ff"></i>Voyager</span><span><i style="background:#ffd84d"></i>Holder</span><span><i style="background:#ff4fd8"></i>${t('target_interval')}</span>` : '';
  }

  // ---------- job / controls ----------
  function renderJob(j) {
    const box = $('#job');
    if (!j) { box.hidden = true; return; }
    box.hidden = false;
    const icon = { pending: '○', running: '◌', ok: '✓', failed: '✗' };
    box.innerHTML = `<div class="row-between"><b>${esc(j.action)} ${esc(j.value ?? '')}</b><span class="tag ${j.state === 'ok' ? 'good' : j.state === 'failed' ? 'bad' : 'warn'}">${j.state === 'ok' ? t('job_ok') : j.state === 'failed' ? t('job_failed') : '…'}</span></div>` +
      j.steps.map(s => `<div class="st ${s.state}"><b>${icon[s.state] || '?'}</b><span>${esc(s.name)}</span></div>${s.output ? `<pre>${esc(s.output)}</pre>` : ''}`).join('');
    if (S.jobId !== j.id + j.state && j.state !== 'running' && S.jobId) toast((j.state === 'ok' ? '✓ ' : '✗ ') + (j.action === 'service' && j.value ? tf(j.value, j.value) : tf(j.action, j.action) + (j.value ? ' ' + j.value : '')) + (j.state === 'ok' ? '' : ' · ' + t('job_failed')), j.state === 'ok' ? 'success' : 'error');
    S.jobId = j.id + j.state;
  }

  function confirmBox(title, body) {
    return new Promise(res => {
      $('#modalTitle').textContent = title; $('#modalBody').textContent = body; $('#modal').hidden = false; $('#modalYes').focus();
      const done = v => { $('#modal').hidden = true; $('#modalYes').onclick = $('#modalNo').onclick = null; res(v); };
      $('#modalYes').onclick = () => done(true); $('#modalNo').onclick = () => done(false);
    });
  }
  // ---------- CPU temperature component (1.1.7) ----------
  function tempMsg(tc) {
    const j = (tc && tc.job) || {}, st = (tc && tc.setup) || {};
    if (j.state === 'running') return t(j.action === 'remove' ? 'temp_removing' : 'temp_running');
    if (j.state === 'declined') return t('temp_declined');
    if (j.state === 'failed' && j.code === 'reboot_needed') return t('temp_reboot');
    if (j.state === 'failed') return (j.code === 'blocked' || /BLOCKED/.test(j.error || '')) ? t('temp_blocked') : t('temp_failed', { e: (j.error || '').slice(0, 120) });
    return '';
  }
  // write the banner only when its content changed: rebuilding it on every snapshot (3 s) could swallow a click
  function banHtml(ban, html) { if (ban.dataset.html !== html) { ban.innerHTML = html; ban.dataset.html = html; } }
  function tempBanner(tc, ban, runningOnly) {
    if (!tc || !tc.available) return false;
    const j = tc.job || {};
    if (j.state === 'running') {
      ban.hidden = false; ban.className = 'banner info'; banHtml(ban, esc(tempMsg(tc)));
      return true;
    }
    if (runningOnly) return false;
    if ((j.state === 'failed' || j.state === 'declined') && !dismissed('tempOutcome', String(j.started))) {
      ban.hidden = false; ban.className = 'banner info';
      banHtml(ban, esc(tempMsg(tc)) + ` <button class="btn small ghost" id="skipTempD">${esc(t('wn_ok'))}</button>`);
      $('#skipTempD').onclick = () => { setDismissed('tempOutcome', String(j.started)); ban.hidden = true; };
      return true;
    }
    if (!tc.installed && !j.state && !dismissed('tempOffer', '1')) {
      ban.hidden = false; ban.className = 'banner info';
      banHtml(ban, `${esc(t('temp_offer'))} <button class="btn small" id="tempOnB">${esc(t('temp_on'))}</button> <button class="btn small ghost" id="skipTemp">${esc(t('temp_later'))}</button>`);
      $('#tempOnB').onclick = () => tempAction('install');
      $('#skipTemp').onclick = () => { setDismissed('tempOffer', '1'); ban.hidden = true; };
      return true;
    }
    return false;
  }
  async function tempAction(action) {
    if (!await confirmBox(t(action === 'install' ? 'temp_on' : 'temp_off'), t(action === 'install' ? 'temp_on_b' : 'temp_off_b'))) return;
    try { await api('/api/temp', { action }); toast(t(action === 'install' ? 'temp_running' : 'temp_removing')); } catch (e) { toast('✗ ' + e.message, 'error'); }
  }
  // ---------- suggestions next to settings (1.1.7, owner): shown only when the user's value differs from what this PC
  // should use; "Keep mine" hides it until the suggestion itself changes (other hardware, temperature component) ----------
  function recBox(el, key, sugg, cur, html, onApply, onKeep) {
    const show = sugg != null && cur != null && String(sugg) !== String(cur) && !dismissed(key, sugg);
    el.hidden = !show;
    if (!show) { el.dataset.html = ''; return; }
    const full = html + ` <button class="btn small" data-r="apply">${esc(t('rec_apply'))}</button> <button class="btn small ghost" data-r="keep">${esc(t('rec_keep'))}</button>`;
    if (el.dataset.html !== full) { el.innerHTML = full; el.dataset.html = full; }
    el.querySelector('[data-r=apply]').onclick = onApply;
    el.querySelector('[data-r=keep]').onclick = () => { setDismissed(key, sugg); if (onKeep) onKeep(); el.hidden = true; };
  }
  // the user's own thread setting (2.0.5: while steady speed runs fewer threads, hers is full_threads)
  function ownThreads(s) { const th = s.throttle || {}; return (th.steady_threads && th.full_threads) || (s.status || {}).threads; }
  function renderRec(s) {
    const r = s.recommend || {}, st = s.status || {}, jobBusy = s.job && s.job.state === 'running';
    const th = r.threads;
    const ownThr = ownThreads(s);
    recBox($('#thrRec'), 'recThr', th && th.value, ownThr,
      th ? esc(t('rec_threads', { v: th.value, why: th.why === 'cache' ? t('rec_threads_cache', { l3: th.l3_mib }) : t('rec_threads_official') })) : '',
      () => { if (!jobBusy) control('threads', String(th.value), t('thr_fix', { r: th.value }), t('thr_fix_body')); },
      // the cache banner says the same thing: keeping mine hides both
      () => { try { localStorage.setItem('siwdash.keepThreads', ownThr + '/' + (th.fit ?? th.value)); } catch (e) { /* ignore */ } });
    const rx = r.randomx;
    recBox($('#rxRec'), 'recRx', rx && rx.value, st.randomx_mode, rx ? esc(t('rec_rx', { v: String(rx.value).toUpperCase() })) : '',
      () => { if (!jobBusy) control('randomx', rx.value, t('confirm_rx', { v: rx.value }), t('confirm_cfg_b')); });
    const tp = r.max_temp_c, cur = S.cfg && S.cfg.throttle ? S.cfg.throttle.max_temp_c : null;
    recBox($('#tempRec'), 'recTemp', tp && tp.value, cur, tp ? esc(t('rec_temp', { v: tp.value, why: t('rec_temp_' + tp.why) })) : '',
      () => saveThrottle({ max_temp_c: tp.value }));
  }

  function renderTemp(s) {
    const tc = s.temp_component, m = ((s.throttle || {}).metrics) || {};
    // owner 2026-12-11: no temperature chip in the top bar; the 30 s average is shown in the Yield tab only
    $('#tempChip').hidden = true;
    const tAvg = (s.throttle || {}).cpu_temp_avg ?? m.cpu_temp;
    const box = $('#tempBox');
    box.hidden = !(tc && tc.available);
    if (box.hidden) return;
    const msg = tempMsg(tc);
    // a working component needs no extra line (the reading is already in the tile and the top chip): only the
    // remove button, and the line again for anything to tell (installing, failed, no reading, not installed)
    const quiet = !msg && tc.installed && tc.temp != null;
    $('#tempText').hidden = quiet;
    $('#tempText').textContent = msg || (tc.installed
      ? (tc.temp != null ? t('temp_ok', { c: (tAvg ?? tc.temp).toFixed(0), s: tc.sensor || '' }) : tc.age_s == null ? t('temp_partial') : t('temp_nosensor'))
      : t('temp_offer'));
    const busy = (tc.job || {}).state === 'running';
    $('#tempOn').hidden = tc.installed || busy; $('#tempOn').textContent = t('temp_on');
    $('#tempOff').hidden = !tc.installed || busy; $('#tempOff').textContent = t('temp_off');
  }
  $('#tempOn').onclick = () => tempAction('install');
  $('#tempOff').onclick = () => tempAction('remove');

  async function control(action, value, title, body) {
    if (!await confirmBox(title, body)) return;
    try { const r = await api('/api/control', { action, value }); renderJob(r.job); S.thrDirty = false; } catch (e) { toast('✗ ' + e.message, 'error'); }
  }
  $$('.control .btns .btn').forEach(b => b.onclick = () => { const a = b.dataset.act; control('service', a, t('confirm_' + a), t('confirm_' + a + '_b')); });
  function updSlider() { const sl = $('#thrSlider'); $('#thrVal').textContent = sl.value; sl.style.setProperty('--p', ((sl.value - sl.min) / ((sl.max - sl.min) || 1) * 100) + '%'); }
  $('#thrSlider').oninput = () => { S.thrDirty = true; updSlider(); };
  $('#thrApply').onclick = () => control('threads', $('#thrSlider').value, t('confirm_threads', { v: $('#thrSlider').value }), t('confirm_cfg_b'));
  $('#thrAuto').onclick = () => control('threads', 'auto', t('confirm_threads', { v: 'auto' }), t('confirm_cfg_b'));
  $$('#rxSeg button').forEach(b => b.onclick = () => { S.rxSel = b.dataset.v; $$('#rxSeg button').forEach(x => x.classList.toggle('on', x === b)); });
  $('#rxApply').onclick = () => control('randomx', S.rxSel, t('confirm_rx', { v: S.rxSel }), t('confirm_cfg_b'));
  $('#demoBlock').onclick = () => api('/api/demo/block', {}).catch(() => {});

  function celebrate(bk) {
    FX.celebrate({ title: t('block_found_title'), height: bk ? bk.height : null, sub: bk && bk.available_sip != null ? t('block_found_sub', { sip: num(bk.available_sip, 4) }) : '' }); beep();
    toast('⛏️ ' + t('ev_block_found', { height: bk ? bk.height : '' }), 'success', 8000);
  }

  // ---------- timeline ----------
  const ICON = { throttle: '⚖', block_found: '⛏', service: '⚙', watchdog_restart: '🐕', watchdog: '🐕', alert: '🔔', control: '🎛', phase: '↻', new_run: '▶', dashboard: '◆' };
  function evText(e) {
    const d = e.data || {};
    if (e.kind === 'alert') return (d.title || d.rule) + (d.body ? ' — ' + d.body : '');
    if (e.kind === 'throttle') return '⚖ ' + thEvText(d);
    const k = 'ev_' + e.kind;
    const v = Object.fromEntries(Object.entries(d).map(([a, b]) => [a, b ?? '']));
    v.source = d.source ? tf('src_' + d.source, d.source) : '';       // 1.1.7: who made a change (older events: none)
    const s = t(k, v).replace(/（）| \(\)/g, ''); return s === k ? e.kind + ' ' + JSON.stringify(d) : s;
  }
  function renderTimeline() {
    const f = S.tl;
    const list = S.events.filter(e => f === 'all' || (f === 'alert' ? (e.kind === 'alert' || e.severity !== 'info') : e.kind !== 'alert')).slice(0, 150);
    $('#timeline').innerHTML = list.map(e => `<li class="${esc(e.severity)}" data-icon="${ICON[e.kind] || '•'}"><div class="t">${esc(fmtTs(e.ts))}</div><div class="m">${esc(evText(e))}</div></li>`).join('') || `<li data-icon="•"><div class="m">—</div></li>`;
  }
  $$('#tlSeg button').forEach(b => b.onclick = () => { S.tl = b.dataset.f; $$('#tlSeg button').forEach(x => x.classList.toggle('on', x === b)); renderTimeline(); });

  // ---------- logs ----------
  function logVisible(l) { return !S.srcOff.has(l.src) && (LV[l.lvl] ?? 1) >= LV[S.lvl] && (!S.q || l.text.toLowerCase().includes(S.q)); }
  function logHtml(l, isNew) {
    let tx = esc(l.text);
    if (S.q) { const re = new RegExp(S.q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi'); tx = tx.replace(re, m => '<mark>' + m + '</mark>'); }
    return `<div class="l ${l.lvl}${isNew ? ' new' : ''}"><span class="ts">${l.ts ? esc(fmtTs(l.ts)) : '—'}</span><span class="src">${esc(l.src)}</span><span class="tx">${tx}</span></div>`;
  }
  function renderLogs(full) {
    const v = $('#logview');
    const vis = S.logs.filter(logVisible).slice(-1200);
    v.innerHTML = vis.map(l => logHtml(l)).join('');
    $('#logCount').textContent = `${vis.length} / ${S.logs.length}`;
    if (S.follow) v.scrollTop = v.scrollHeight;
  }
  function addLog(l) {
    S.logs.push(l); if (S.logs.length > 4000) S.logs.splice(0, 1000);
    if (!logVisible(l)) return;
    const v = $('#logview'); v.insertAdjacentHTML('beforeend', logHtml(l, true));
    while (v.children.length > 1200) v.firstChild.remove();
    $('#logCount').textContent = `${v.children.length} / ${S.logs.length}`;
    if (S.follow) v.scrollTop = v.scrollHeight;
  }
  $$('#srcSeg button').forEach(b => b.onclick = () => { b.classList.toggle('on'); b.classList.contains('on') ? S.srcOff.delete(b.dataset.s) : S.srcOff.add(b.dataset.s); renderLogs(); });
  $('#lvlSel').onchange = e => { S.lvl = e.target.value; renderLogs(); };
  let qT; $('#logSearch').oninput = e => { clearTimeout(qT); qT = setTimeout(() => { S.q = e.target.value.trim().toLowerCase(); renderLogs(); }, 120); };
  const setFollow = v => { S.follow = v; $('#followBtn').classList.toggle('on', v); if (v) $('#logview').scrollTop = 1e9; };
  $('#followBtn').onclick = () => setFollow(!S.follow);
  $('#logview').addEventListener('wheel', e => { if (e.deltaY < 0) setFollow(false); }, { passive: true });
  $('#dlBtn').onclick = () => { const blob = new Blob([S.logs.filter(logVisible).map(l => `${l.ts ? new Date(l.ts).toISOString() : '-'}\t${l.src}\t${l.lvl}\t${l.text}`).join('\n')], { type: 'text/plain' });
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'siworld-miner-logs.txt'; a.click(); };

  // ---------- alerts drawer ----------
  const RULES = [['block_found'], ['miner_stopped'], ['miner_crashed'], ['watchdog_restart'], ['sync_stuck', 'minutes'], ['no_block'], ['zero_peers', 'minutes'], ['hashrate_drop', 'percent', 'minutes']];
  function renderRules() {
    if (!S.cfg) return; const a = S.cfg.alerts;
    $('#rules').innerHTML = RULES.map(([k, ...f]) => { const r = a.rules[k] || {};
      return `<div class="rule" data-rule="${k}"><div class="row-between"><label class="switch"><input type="checkbox" ${r.enabled ? 'checked' : ''} data-k="enabled"><i></i><span>${esc(t('r_' + k))}</span></label></div>` +
        (f.length ? `<div class="row-between">${f.map(x => `<small>${x === 'percent' ? '<' : '≥'} <input type="number" data-k="${x}" value="${esc(r[x])}" min="${x === 'percent' ? 5 : 1}" max="${x === 'percent' ? 95 : 1440}"> ${esc(t(x))}</small>`).join('')}</div>` : '') + '</div>'; }).join('');
    $('#toastOn').checked = !!a.windows_toast; $('#tgOn').checked = !!a.telegram.enabled; $('#tgChat').value = a.telegram.chat_id || '';
    $('#tgToken').value = ''; $('#tgState').textContent = a.telegram.bot_token_set ? t('tg_set') : t('tg_unset'); $('#cooldown').value = a.cooldown_minutes;
    $('#repOn').checked = !S.cfg.report || S.cfg.report.enabled !== false;
  }
  const openDrawer = v => { $('#drawer').classList.toggle('open', v); $('#drawer').setAttribute('aria-hidden', !v); };
  $('#alertsBtn').onclick = () => openDrawer(true); $('#drawerClose').onclick = () => openDrawer(false);
  $('#saveAlerts').onclick = async () => {
    const rules = {}; $$('.rule').forEach(el => { const r = {}; el.querySelectorAll('[data-k]').forEach(i => r[i.dataset.k] = i.type === 'checkbox' ? i.checked : +i.value); rules[el.dataset.rule] = r; });
    try { const r = await api('/api/alerts/config', { rules, windows_toast: $('#toastOn').checked, cooldown_minutes: +$('#cooldown').value,
      telegram: { enabled: $('#tgOn').checked, chat_id: $('#tgChat').value, bot_token: $('#tgToken').value },
      report: { enabled: $('#repOn').checked } });
      S.cfg = r.config; renderRules(); toast('✓ ' + t('saved'), 'success'); } catch (e) { toast('✗ ' + e.message, 'error'); }
  };
  $$('[data-test]').forEach(b => b.onclick = async () => { $('#testResult').textContent = '…';
    try { const r = await api('/api/alerts/test', { channel: b.dataset.test, chat_id: $('#tgChat').value, bot_token: $('#tgToken').value }); $('#testResult').textContent = Object.entries(r.results).map(([k, v]) => `${k}: ${v.ok ? '✓' : '✗'} ${v.detail || ''}`).join('\n'); } catch (e) { $('#testResult').textContent = '✗ ' + e.message; } });

  // ---------- misc UI ----------
  $('#langBtn').onclick = () => { const i = Math.max(0, LANGS.indexOf(S.lang)); S.lang = LANGS[(i + 1) % LANGS.length]; localStorage.setItem('siwdash.lang', S.lang); applyLang(); loadHistory(); };
  const updSound = () => { $('#soundBtn').textContent = S.sound ? '🔊' : '🔈'; };
  $('#soundBtn').onclick = () => { S.sound = !S.sound; localStorage.setItem('siwdash.sound', S.sound ? '1' : '0'); updSound(); if (S.sound) beep(); };
  $('#copyAddr').onclick = async () => { const a = $('#addr').title; if (!a) return; try { await navigator.clipboard.writeText(a); } catch (e) { const r = document.createRange(); r.selectNodeContents($('#addr')); getSelection().removeAllRanges(); getSelection().addRange(r); document.execCommand('copy'); } toast('✓ ' + t('copied'), 'success', 1800); };
  $('#helpClose').onclick = () => $('#help').hidden = true;
  document.addEventListener('keydown', e => {
    if (e.target.matches('input,select,textarea')) { if (e.key === 'Escape') e.target.blur(); return; }
    if (e.key === 'Escape') { $('#help').hidden = true; $('#modal').hidden = true; openDrawer(false); closeWn(); }
    else if (e.key === '?') $('#help').hidden = false;
    else if (e.key === '/') { e.preventDefault(); showPage('logs'); $('#logSearch').focus(); }
    else if ('1234'.includes(e.key) && e.key.length === 1) setRange([3600, 21600, 86400, 604800][+e.key - 1]);
    else if (e.key.toLowerCase() === 'f') setFollow(!S.follow);
    else if (e.key.toLowerCase() === 'a') openDrawer(!$('#drawer').classList.contains('open'));
    else if (e.key.toLowerCase() === 'l') $('#langBtn').click();
  });
  document.addEventListener('pointermove', e => { const c = e.target.closest && e.target.closest('.card'); if (!c) return; const r = c.getBoundingClientRect(); c.style.setProperty('--mx', (e.clientX - r.left) + 'px'); c.style.setProperty('--my', (e.clientY - r.top) + 'px'); });
  // ---------- pages (top tabs): one screen per tab, remembered across visits ----------
  function moveInd() {
    const nav = $('#nav'), on = nav && nav.querySelector('button.on'), ind = nav && nav.querySelector('.nav-ind');
    if (!on || !ind) return;
    ind.style.left = on.offsetLeft + 'px'; ind.style.width = on.offsetWidth + 'px'; ind.style.top = on.offsetTop + 'px'; ind.style.height = on.offsetHeight + 'px'; ind.style.bottom = 'auto';
  }
  addEventListener('resize', moveInd);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(moveInd);
  const PAGES = ['overview', 'earn', 'mining', 'throttle', 'network', 'logs'];
  function showPage(p, save = true) {
    if (!PAGES.includes(p)) p = 'overview';
    $$('main section[data-page]').forEach(sec => { sec.hidden = sec.dataset.page !== p; });
    $$('#nav [data-page]').forEach(b => { const on = b.dataset.page === p; b.classList.toggle('on', on); b.setAttribute('aria-selected', on ? 'true' : 'false'); });
    moveInd();
    if (save) { try { localStorage.setItem('siwdash.page', p); } catch (e) { /* storage may be unavailable */ } }
    if (location.hash !== '#/' + p) history.replaceState(null, '', '#/' + p);
    if (p === 'logs') loadUpdates();
    scrollTo(0, 0);
  }
  $$('#nav [data-page]').forEach(b => b.addEventListener('click', () => showPage(b.dataset.page)));
  const hashPage = () => location.hash.replace(/^#\/?/, '');
  addEventListener('hashchange', () => showPage(hashPage()));
  let startPage = hashPage();
  if (!PAGES.includes(startPage)) { try { startPage = localStorage.getItem('siwdash.page') || 'overview'; } catch (e) { startPage = 'overview'; } }
  showPage(startPage, false);


  // ---------- smart throttle ----------
  const thChart = new C.LineChart($('#thChart'), {
    yFmt: v => Math.round(v) + '%', yMin: 0,
    xFmt: (ms, full) => full ? fmtTime(ms, true) : (S.range > 86400 ? new Date(ms).toLocaleDateString() : fmtTime(ms).slice(0, 5)),
    series: [{ k: 'sys_cpu', c: '#22e5ff', w: 1.6, fill: 'rgba(34,229,255,.12)', n: () => t('th_cpu_series') },
             { k: 'others', c: '#ff9b3d', w: 1.6, n: () => t('th_others_series') },
             { k: 'level', c: '#3dff9e', w: 2, step: true, dash: [6, 3], glow: true, n: () => t('th_level_series') }]
  });
  $('#thLegend').innerHTML = '<span><i style="background:#22e5ff"></i><b data-i18n="th_cpu_series"></b></span><span><i style="background:#ff9b3d"></i><b data-i18n="th_others_series"></b></span><span><i style="background:#3dff9e"></i><b data-i18n="th_level_series"></b></span>';
  const RS_BAD = new Set(['cpu_hot', 'gpu_hot', 'ram_low']);
  const RS_GOOD = new Set(['full_power', 'cap', 'steady', 'own_setting', 'idle_boost', 'user_active_share', 'light_use', 'user_busy']);
  const CFG_LBL = { custom_cap: 'f_custom_cap', smart_active_cap: 'f_smart_active', smart_idle_cap: 'f_smart_idle', smart_idle_s: 'f_smart_idle_s',
    huge_pages: 'f_huge', steady_threads: 'f_steady', boost_off_in_schedule: 'f_boost_off', enabled: 'enabled', profile: 'sched_profile', schedule: 'schedule' };
  function cfgVal(k, v) {
    if (v === true) return '✓'; if (v === false) return '✗'; if (v == null) return '—';
    if (k === 'profile') return tf('p_' + v, String(v).toUpperCase());
    if (k === 'schedule') return (v || []).filter(w => w.enabled).map(w => `${w.start}-${w.end} ${w.cap != null ? w.cap + '%' : tf('p_' + w.profile, w.profile)}`).join('、') || '—';
    return /cap$/.test(k) ? v + '%' : String(v);
  }
  function thEvText(d) {
    if (d.action === 'mismatch') return t('a_mismatch') + ' · ' + t('mm_text', { a: d.allowed_cpus, u: d.used_cpus });
    if (d.action === 'config' && Array.isArray(d.changes)) {
      const ch = d.changes.map(c => t('cfg_from', { k: tf(CFG_LBL[c.key] || ('f_' + c.key), c.key), from: cfgVal(c.key, c.from), to: cfgVal(c.key, c.to) }));
      return t('a_config') + (ch.length ? ' · ' + ch.join('；') : '') + ' · ' + t(d.source === 'panel' ? 'src_panel' : d.source === 'setup' ? 'src_setup' : 'src_api');
    }
    const a = tf('a_' + d.action, d.action);
    const r = (d.reason || '').split(',').filter(Boolean).map(x => tf('rs_' + x, x)).join(' · ');
    // 2.0.5: thread changes show counts (6 → 3), the boost switch shows on/off, not a %
    const lvl = d.action === 'threads' ? ' ' + d.from + ' → ' + d.to : d.action === 'boost' ? ' → ' + (d.to === 'off' ? '✗' : '✓')
      : d.to === undefined ? '' : (d.to === null ? ' → ' + t('unlimited') : ' → ' + d.to + '%');
    // 2.0.3 (audit): a failed step (stop, start, drop-in) is shown, not only kept in the raw event
    const bad = d.how && /fail|kept stopped/.test(d.how) ? ' · ⚠ ' + d.how : '';
    return a + lvl + (r ? ' · ' + r : '') + (d.text ? ' · ' + d.text : '') + bad;
  }
  function renderThrottle(th) {
    if (!th) return;
    const m = th.metrics || {};
    $('#thEnabled').checked = !!th.enabled;
    const st = $('#thStatus'); st.textContent = t('th_' + th.status);
    st.className = 'tag ' + ({ full: 'good', throttled: 'warn', paused: 'bad' }[th.status] || '');
    const lvl = th.status === 'paused' ? 0 : (th.level == null ? 100 : th.level);
    const active = th.status === 'full' || th.status === 'throttled' || th.status === 'paused';
    FX.ring($('#thRing'), active ? lvl / 100 : 0, { width: 12, pad: 12, colors: th.status === 'paused' ? ['#ff4d6a', '#ff9b3d'] : ['#3dff9e', '#22e5ff', '#b14dff'] }, C.ring);
    setText('#thLevel', !active ? '—' : (th.level == null && !th.paused ? '100%' : lvl + '%'));
    const cores = (S.snap && S.snap.system && S.snap.system.cores) || [];
    FX.cores($('#thCores'), cores, t('core_grid'));
    const known = cores.filter(v => v != null); $('#ccAvg').textContent = known.length ? Math.round(known.reduce((a, b) => a + b, 0) / known.length) + '%' : '';
    const ck = th.check || {};
    $('#thReasons').innerHTML = (ck.state === 'over_limit' ? `<span class="chip bad">${esc(t('chk_over', { a: ck.allowed_cpus, u: ck.used_cpus }))}</span>` : ck.state === 'ok' ? `<span class="chip good">${esc(t('chk_ok'))}</span>` : ck.state === 'under' ? `<span class="chip warn">${esc(t('chk_under', { a: ck.allowed_cpus, u: ck.used_cpus }))}</span>` : ck.state === 'no_limit' ? `<span class="chip bad">${esc(t('chk_nolimit'))}</span>` : '') +
      (th.resume_in_s != null ? `<span class="chip warn">${esc(t('th_resume_in', { n: th.resume_in_s }))}</span>` : '') +
      (th.reasons || []).map(r => `<span class="chip ${RS_BAD.has(r) ? 'bad' : RS_GOOD.has(r) ? 'good' : 'warn'}">${esc(tf('rs_' + r, r))}</span>`).join('');
    $$('#thProfile button').forEach(b => b.classList.toggle('on', b.dataset.p === th.configured_profile));
    const src = m.cpu_src === 'hyperv' ? t('src_hyperv') : m.source === 'windows' ? t('src_windows') : m.source === 'demo' ? t('src_demo') : t('src_linux');
    $('#thMeta').textContent = `${src} · ${t('mech')}: ${th.mechanism}${th.profile && th.profile !== th.configured_profile ? ' · ' + t('schedule') + ': ' + tf('p_' + th.profile, th.profile.toUpperCase()) : ''}${th.last_change ? ' · ' + t('last_change') + ' ' + fmtTime(th.last_change) : ''}${th.last_error ? ' · ⚠ ' + th.last_error : ''}${m.windows_error ? ' · ⚠ ' + m.windows_error : ''}`;
    const cfg = (S.cfg && S.cfg.throttle) || {};
    const pct = v => v == null ? NA() : Math.round(v) + '%';
    const tiles = [
      ['m_total', pct(m.cpu_total), m.cpu_total, false],
      ['m_others', pct(th.others_ema ?? m.others_cpu), th.others_ema ?? m.others_cpu, (th.reasons || []).includes('heavy_apps')],
      ['m_miner', pct(m.miner_cpu), m.miner_cpu, false],
      ...(m.vm_overhead_cpu != null ? [['m_vmover', pct(m.vm_overhead_cpu), m.vm_overhead_cpu, false]] : []),
      ['m_measured', (th.check && th.check.measured_pct != null) ? th.check.measured_pct + '%' : NA(), th.check ? th.check.measured_pct : null, !!(th.check && th.check.state === 'over_limit')],
      ['m_gpu', pct(m.gpu), m.gpu, (th.reasons || []).includes('gpu_busy')],
      m.cpu_temp != null
        ? ['m_ctemp', (th.cpu_temp_avg ?? m.cpu_temp).toFixed(0) + ' °C ' + t('temp_avg_short') + (m.cpu_temp_src ? ' · ' + tf('tsrc_' + m.cpu_temp_src, m.cpu_temp_src) : ''), (th.cpu_temp_avg ?? m.cpu_temp) / 1.1, (th.reasons || []).includes('cpu_hot')]
        : m.perf_limit != null
          ? ['m_cthrottle', m.perf_limit < 90 ? t('cthr_yes', { p: Math.round(m.perf_limit) }) : t('cthr_no'), 100 - m.perf_limit, m.perf_limit < 90]
          : ['m_ctemp', NA(), null, false],
      ['m_gtemp', m.gpu_temp == null ? NA() : m.gpu_temp.toFixed(0) + ' °C', m.gpu_temp == null ? null : m.gpu_temp / 1.1, (th.reasons || []).includes('gpu_hot')],
      ['m_ram', bytes(m.mem_avail_bytes), m.mem_avail_bytes && m.mem_total_bytes ? 100 * m.mem_avail_bytes / m.mem_total_bytes : null, (th.reasons || []).includes('ram_low')],
      ['m_idle', m.idle_s == null ? NA() : dur(m.idle_s), m.idle_s == null ? null : Math.min(100, m.idle_s / (th.profile === 'smart' ? (th.smart_need_idle_s || cfg.smart_idle_s || 60) : (cfg.idle_minutes || 5) * 60) * 100), (th.reasons || []).includes('user_active')],
    ];
    $('#thMetrics').innerHTML = tiles.map(([k, v, p, al]) => `<div class="mt${al ? ' alert' : ''}"><span>${esc(t(k))}</span><b>${esc(v)}</b><div class="bar"><i style="width:${p == null ? 0 : Math.max(0, Math.min(100, p)).toFixed(0)}%"></i></div></div>`).join('');
    const hist = S.events.filter(e => e.kind === 'throttle').slice(0, 30);
    $('#thHist').innerHTML = hist.map(e => `<li><b>${esc(fmtTs(e.ts))}</b>${esc(thEvText(e.data || {}))}</li>`).join('') || `<li>${esc(t('th_hist_empty'))}</li>`;
  }
  function fillThrottleForm() {
    const tc = S.cfg && S.cfg.throttle; if (!tc) return;
    S.thFormBase = JSON.parse(JSON.stringify(tc));   // 2.0.3: what the form showed, to send only what the user changed
    $$('#thForm [data-k]').forEach(i => { const v = tc[i.dataset.k]; if (i.type === 'checkbox') i.checked = !!v; else i.value = v ?? ''; });
    const days = t('days_lbl');
    const dayChar = i => days[i];
    $('#thSched').innerHTML = (tc.schedule || []).map((w, n) => `<div class="sched" data-n="${n}">
      <label class="switch"><input type="checkbox" data-s="enabled" ${w.enabled ? 'checked' : ''}><i></i></label>
      <input type="time" data-s="start" value="${esc(w.start)}"> → <input type="time" data-s="end" value="${esc(w.end)}">
      <select data-s="profile">${['smart', 'max', 'balanced', 'eco', 'custom', 'pause'].map(p => `<option value="${p}" ${w.profile === p ? 'selected' : ''}>${esc(tf('p_' + p, p.toUpperCase()))}</option>`).join('')}</select>
      <label class="sched-cap" ${w.profile === 'custom' ? '' : 'hidden'}><input type="number" data-s="cap" min="5" max="100" value="${esc(w.cap ?? '')}" placeholder="${esc(tc.custom_cap ?? '')}">%</label>
      <div class="days">${[0, 1, 2, 3, 4, 5, 6].map(d => `<button type="button" data-d="${d}" class="${(w.days || []).includes(d) ? 'on' : ''}">${esc(dayChar(d))}</button>`).join('')}</div></div>`).join('');
    $$('#thSched .days button').forEach(b => b.onclick = () => b.classList.toggle('on'));
    $$('#thSched [data-s=profile]').forEach(s => s.onchange = () => { s.parentNode.querySelector('.sched-cap').hidden = s.value !== 'custom'; });
  }
  async function saveThrottle(extra) {
    const body = Object.assign({}, extra || {});
    if (!extra) {
      // 2.0.3 (audit): send only the fields the user changed in this form, so a value the tool updated meanwhile
      // (e.g. the automatic temperature limit of a new PC) is never written back with the old number
      const base = S.thFormBase || {};
      const norm = v => (v === null || v === undefined || v === '') ? '' : String(v);
      $$('#thForm [data-k]').forEach(i => { const k = i.dataset.k; const v = i.type === 'checkbox' ? i.checked : (i.tagName === 'SELECT' ? i.value : +i.value);
        if (i.type === 'checkbox' ? v !== !!base[k] : norm(v) !== norm(base[k])) body[k] = v; });
      const sched = $$('#thSched .sched').map(r => ({ enabled: r.querySelector('[data-s=enabled]').checked, start: r.querySelector('[data-s=start]').value,
        end: r.querySelector('[data-s=end]').value, profile: r.querySelector('[data-s=profile]').value, cap: r.querySelector('[data-s=cap]').value || null, days: $$('#thSched .sched[data-n="' + r.dataset.n + '"] .days button.on').map(b => +b.dataset.d) }));
      const plain = w => JSON.stringify({ enabled: !!w.enabled, start: w.start, end: w.end, profile: w.profile, cap: (w.cap === null || w.cap === undefined || w.cap === '') ? null : +w.cap, days: (w.days || []).slice().sort() });
      if (JSON.stringify(sched.map(plain)) !== JSON.stringify((base.schedule || []).map(plain))) body.schedule = sched;
      if (!Object.keys(body).length) { toast('✓ ' + t('saved'), 'success', 2000); return; }
    }
    const hugeBefore = !!(S.cfg && S.cfg.throttle && S.cfg.throttle.huge_pages);
    const lowBefore = !!(S.cfg && S.cfg.throttle && S.cfg.throttle.low_priority);
    try { const r = await api('/api/throttle/config', body); S.cfg = r.config; fillThrottleForm(); if (body.profile) $$('#thProfile button').forEach(b => b.classList.toggle('on', b.dataset.p === body.profile)); toast('✓ ' + t('saved'), 'success', 2000);
      // huge pages apply on the miner's next start: offer the restart, never do it without asking
      if (r.warning) toast('✗ ' + r.warning, 'error');
      if (('huge_pages' in body && !!body.huge_pages !== hugeBefore) || ('low_priority' in body && lowBefore && !body.low_priority)) control('service', 'restart', t('huge_restart'), t('huge_restart_b')); }
    catch (e) { toast('✗ ' + e.message, 'error'); }
  }
  $('#thEnabled').onchange = e => saveThrottle({ enabled: e.target.checked });
  $$('#thProfile button').forEach(b => b.onclick = () => saveThrottle({ profile: b.dataset.p }));
  $('#thSave').onclick = () => saveThrottle();

  // ---------- live stream ----------
  function connect() {
    const es = new EventSource('/api/stream');
    es.onopen = () => { if (S.wasOffline) { S.wasOffline = false; refreshToken(); } S.connected = true; $('#live').classList.add('on'); $('#liveText').textContent = 'LIVE'; FX.boot.line('sse', 'open event stream /api/stream', true); FX.boot.finish(); };
    es.onerror = () => { S.wasOffline = true; S.connected = false; $('#live').classList.remove('on'); $('#liveText').textContent = 'OFFLINE'; FX.boot.line('sse', 'open event stream /api/stream', false); FX.boot.finish(); };
    es.addEventListener('snapshot', m => render(JSON.parse(m.data)));
    es.addEventListener('log', m => addLog(JSON.parse(m.data)));
    es.addEventListener('chain', m => { S.chain = JSON.parse(m.data); renderChain(); });
    es.addEventListener('event', m => { const e = JSON.parse(m.data); S.events.unshift(e); if (S.events.length > 500) S.events.length = 500; renderTimeline(); if (e.kind === 'alert') toast(evText(e), e.severity === 'success' ? 'success' : 'warning', 7000); });
    es.addEventListener('alert_delivery', m => { const d = JSON.parse(m.data); for (const [k, v] of Object.entries(d.results || {})) if (!v.ok) toast(`${k} ✗ ${v.detail}`, 'error'); });
  }

  // After an update: what changed and what the user has to do. Shown once per version ("Got it", Esc or a
  // "take me there" button all count as read); the footer link shows the whole history again at any time.
  function renderWn() {
    const v = S.wnView; if (!v) return;
    const pick = n => n[S.lang] || n.zh;
    $('#wnTitle').textContent = v.history ? t('wn_history') : t('wn_title', { v: v.list[v.list.length - 1].version });
    $('#wnBody').innerHTML = v.list.slice().reverse().map(e => { const n = pick(e.notes);
      return `<section class="wn"><h4>v${esc(e.version)}</h4><b>${esc(t('wn_changes'))}</b><ul>${(n.changes || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>` +
        `<b>${esc(t('wn_todo'))}</b><ul>${(n.todo || []).map(x => `<li>${esc(x)}</li>`).join('')}</ul>` +
        (e.notes.go ? `<button type="button" class="btn ghost wn-go" data-go="${esc(e.notes.go)}">${esc(t('wn_go'))}</button>` : '') + '</section>'; }).join('');
    $$('#wnBody [data-go]').forEach(b => b.onclick = () => { closeWn(); goTo(b.dataset.go); });
  }
  function openWn(list, history) {
    if (!list || !list.length) return;
    S.wnView = { list, history: !!history }; renderWn();
    $('#whatsnew').hidden = false; $('#wnOk').focus();
  }
  async function closeWn() {
    if ($('#whatsnew').hidden) return;
    $('#whatsnew').hidden = true;
    const v = S.wnView; S.wnView = null;
    if (v && !v.history) { try { await api('/api/whatsnew/seen', {}); } catch (e) { /* shown again next time */ } }
  }
  // advanced settings: open by default (new installs see them); a user who closes them keeps them closed
  (function advPanel() {
    const d = $('#thAdv'); if (!d) return;
    let saved = null; try { saved = localStorage.getItem('siwdash.advOpen'); } catch (e) { /* ignore */ }
    if (saved === '0') d.open = false;
    const hint = () => { $('#advHint').textContent = t(d.open ? 'adv_hint_close' : 'adv_hint_open'); };
    hint(); S.advHint = hint;
    d.addEventListener('toggle', () => { try { localStorage.setItem('siwdash.advOpen', d.open ? '1' : '0'); } catch (e) { /* ignore */ } hint(); });
  })();
  function goTo(where) {
    if (where === 'throttle') { showPage('throttle'); return; }
    if (where === 'huge_pages') {
      showPage('throttle');
      const d = $('.th-adv'); if (d) d.open = true;
      const sw = $('#thForm [data-k="huge_pages"]'); const lab = sw && sw.closest('label');
      if (lab) { lab.scrollIntoView({ block: 'center' }); lab.classList.add('flash'); setTimeout(() => lab.classList.remove('flash'), 4000); }
    }
  }
  $('#wnOk').onclick = closeWn;
  $('#wnLang').onclick = () => $('#langBtn').click();
  $('#whatsnew').addEventListener('click', e => { if (e.target.id === 'whatsnew') closeWn(); });
  $('#wnHistory').onclick = e => { e.preventDefault(); openWn(S.wnHistory, true); };
  $('#wnTop').onclick = () => openWn(S.wnHistory, true);   // always visible: past update notes stay one click away

  // Update log (Logs page): versions running here and every update attempt with its result
  async function loadUpdates() {
    let u; try { u = await (await fetch('/api/updates', { cache: 'no-store' })).json(); } catch (e) { return; }
    // plain text (setText animates numbers digit by digit, which garbles version strings)
    $('#updApp').textContent = u.app ? 'v' + u.app : NA(); $('#updDash').textContent = 'v' + u.dashboard; $('#updMiner').textContent = u.miner ? 'v' + String(u.miner).replace(/^v/, '') : NA();
    const ICON_SRC = { app: '🖥', dashboard: '◆' };
    $('#updList').innerHTML = (u.entries || []).slice(0, 80).map(e => `<li class="${e.ok ? 'ok' : 'bad'}"><b>${esc(fmtTs(e.ts))}</b><span>${ICON_SRC[e.source] || ''} ${e.ok ? '✓' : '✗'} ${esc(e.text)}</span></li>`).join('') || `<li>${esc(t('upd_empty'))}</li>`;
    $('#updHint').textContent = u.app_log_found ? '' : t('upd_no_applog');
    S.wnHistory = u.notes || S.wnHistory;
  }
  $('#updNotes').onclick = () => openWn(S.wnHistory, true);

  async function boot() {
    FX.init(); FX.seg(); updFx();
    updSound(); setFollow(true);
    try {
      const b = await api('/api/bootstrap');
      S.csrf = b.csrf; S.cfg = b.config; S.logs = b.logs || []; S.events = b.events || []; S.chain = b.chain;
      FX.boot.line('api', 'GET /api/bootstrap', true);
      applyLang(); fillThrottleForm();
      if (b.snapshot && b.snapshot.ts) render(b.snapshot);
      renderChain(); renderTimeline(); renderLogs(true);
      S.wnHistory = b.whatsnew_history || []; openWn(b.whatsnew);
      const vn = (b.snapshot && b.snapshot.static || {}).verify_network;
      if (vn) FX.boot.line('pins', 'verify genesis + bootstrap pins', !!vn.ok);
    } catch (e) { $('#banner').hidden = false; $('#banner').textContent = 'API: ' + e.message; applyLang(); FX.boot.line('api', 'GET /api/bootstrap', false); }
    setRange(S.range);
    setInterval(loadHistory, 30000);
    setInterval(() => { if (!$('#logs').hidden) loadUpdates(); }, 60000);
    connect();
  }
  // FX toggle
  function updFx() {
    const b = $('#fxBtn'); if (!b) return; const m = FX.mode();
    b.classList.toggle('off', m === 'low'); b.title = FX.locked ? t('fx_locked') : m === 'high' ? t('fx_high') : t('fx_low'); b.setAttribute('aria-pressed', m === 'high');
    b.disabled = FX.locked;
  }
  $('#fxBtn').onclick = () => { FX.toggle(); updFx(); toast(FX.mode() === 'high' ? t('fx_high') : t('fx_low'), 'info', 2200); if (S.snap) render(S.snap); loadHistory(); };
  FX.onMode(updFx);
  FX.govern(fps => toast(t('fx_auto', { f: Math.round(fps) }), 'info', 6000));

  window.SIW = { api, t, toast, S, $, $$, esc, num, dur, fmtTs, onLang: [], onSnap: [] };
  setTimeout(() => FX.boot.finish(), 3500);
  boot();
})();
