/* First-run setup wizard. Handles ONLY the public payout address: it never asks for, reads or stores recovery words,
 * passwords or keys. "Create wallet" opens the official wallet (served locally, offline) in a separate tab. */
(function () {
  'use strict';
  const { api, t, toast, S, $, $$, esc, onLang, onSnap } = window.SIW;
  const ADDR_RE = /^sivf1[a-z2-7]{2037}$/;
  const W = { open: false, step: 0, tab: 'paste', addr: '', profile: 'official', ck: [false, false, false], walletOpening: false, walletErr: '', applying: false, result: null };
  let host;

  function validate(a) {
    a = (a || '').trim();
    if (!a) return { ok: false, code: 'empty' };
    if (/\s/.test(a) && a.split(/\s+/).length >= 6) return { ok: false, code: 'words' };
    if (a !== a.toLowerCase() || /\s/.test(a)) return { ok: false, code: 'chars' };
    if (!a.startsWith('sivf1')) return { ok: false, code: 'prefix' };
    if (a.length !== 2042) return { ok: false, code: 'length', n: a.length };
    if (!ADDR_RE.test(a)) return { ok: false, code: 'chars' };
    return { ok: true, code: 'ok', n: a.length };
  }
  const vmsg = v => t('wz_v_' + v.code, { n: v.n });
  const short = a => a ? a.slice(0, 12) + '…' + a.slice(-8) : '';
  const setup = () => (S.snap && S.snap.setup) || {};

  function ensureHost() {
    if (host) return host;
    host = document.createElement('div'); host.className = 'modal wiz-modal'; host.id = 'wiz'; host.hidden = true;
    host.innerHTML = '<div class="modal-box wiz-box" role="dialog" aria-modal="true" aria-labelledby="wzTitle"></div>';
    document.body.appendChild(host);
    host.addEventListener('click', e => { if (e.target === host && !W.applying) close(); });
    return host;
  }

  function open(step) { ensureHost(); W.open = true; W.step = step == null ? 0 : step; W.result = null; host.hidden = false; draw(); }
  addEventListener('keydown', e => { if (e.key === 'Escape' && W.open) close(true); });
  function close(dismiss) { W.open = false; if (host) host.hidden = true; if (dismiss) { sessionStorage.setItem('siwdash.wzDismiss', '1'); } }

  function dots() { return '<div class="wz-dots">' + [0, 1, 2, 3].map(i => `<i class="${i === W.step ? 'on' : i < W.step ? 'done' : ''}"></i>`).join('') + '</div>'; }

  function hw() {
    const st = (S.snap && S.snap.status) || {}, h = st.hardware || {};
    const gib = x => x == null ? t('na') : (x / 1073741824).toFixed(1) + ' GiB';
    const avail = h.effective_available_memory_bytes ?? h.available_memory_bytes;
    let note = '', cls = 'good';
    if (avail != null) { const g = avail / 1073741824; if (g >= 12) note = t('wz_ram_ok'); else if (g >= 10) { note = t('wz_ram_light'); cls = 'warn'; } else { note = t('wz_ram_low'); cls = 'bad'; } }
    return `<div class="kv2 wz-hw"><div><span>${t('wz_cpu')}</span><b>${esc(h.cpu_model || t('na'))}</b></div><div><span>${t('wz_ram')}</span><b class="mono">${gib(avail)}</b></div>
      <div><span>${t('wz_mode')}</span><b class="mono">${esc((h.recommended_mode || t('na')).toUpperCase())}</b></div><div><span>${t('threads')}</span><b class="mono">${h.recommended_threads ?? t('na')} / ${h.maximum_threads ?? t('na')}</b></div></div>
      ${note ? `<div class="chip ${cls} wz-note">${esc(note)}</div>` : ''}`;
  }

  function s0() {
    const su = setup(), st = (S.snap && S.snap.status) || {};
    let warn = '';
    if (su.miner_installed === false) warn = `<div class="banner">${t('wz_noMiner')}</div>`;
    else if (su.service_installed === false) warn = `<div class="banner">${t('wz_noSvc')}</div>`;
    const cfgd = su.configured ? `<div class="banner info">${t('wz_configured', { a: esc(st.short_address || st.address_preview || '—') })}</div>` : '';
    return `<h3 id="wzTitle">${t('wz_s0_t')}</h3><p>${t('wz_s0_b')}</p>${warn}${cfgd}${hw()}`;
  }

  function s1() {
    const v = validate(W.addr), wl = (setup().wallet) || {};
    const paste = `<label class="wz-lbl" for="wzAddr">${t('wz_s1_t')}</label>
      <textarea id="wzAddr" class="mono wz-addr ${W.addr ? (v.ok ? 'ok' : 'bad') : ''}" rows="4" spellcheck="false" autocomplete="off" autocapitalize="off" placeholder="${esc(t('wz_addr_ph'))}">${esc(W.addr)}</textarea>
      <div class="wz-v ${W.addr ? (v.ok ? 'ok' : 'bad') : ''}" id="wzV">${esc(vmsg(v))}</div>
      <div class="hint small">${t('wz_official')} <a href="https://siworld.io/wallet.html" target="_blank" rel="noopener noreferrer">siworld.io/wallet.html</a></div>`;
    const ck = i => `<label class="switch wz-ck"><input type="checkbox" data-ck="${i}" ${W.ck[i] ? 'checked' : ''}><i></i><span>${t('wz_c_ck' + (i + 1))}</span></label>`;
    const create = `<h4>${t('wz_c_t')}</h4>
      <ul class="wz-list"><li>${t('wz_c_1')}</li><li>${t('wz_c_2')}</li><li>${t('wz_c_3')}</li><li>${t('wz_c_4')}</li></ul>
      <div class="hint small">${t('wz_c_note')}</div>
      ${W.walletErr ? `<div class="banner">${esc(W.walletErr)}</div>` : ''}
      <div class="wz-actions"><button class="btn primary" id="wzOpenWallet" ${W.walletOpening ? 'disabled' : ''}>${W.walletOpening ? t('wz_c_opening') : (wl.serving && W.walletOpened ? t('wz_c_reopen') : t('wz_c_open'))} ↗</button></div>
      <div class="wz-cks">${ck(0)}${ck(1)}${ck(2)}</div>
      <div class="wz-actions"><button class="btn" id="wzGoPaste" ${W.ck.every(Boolean) ? '' : 'disabled'}>${t('wz_c_go')} →</button></div>`;
    return `<h3 id="wzTitle">${t('wz_s1_t')}</h3><p>${t('wz_s1_b')}</p>
      <div class="seg wz-tabs"><button data-tab="paste" class="${W.tab === 'paste' ? 'on' : ''}">${t('wz_tab_paste')}</button><button data-tab="create" class="${W.tab === 'create' ? 'on' : ''}">${t('wz_tab_create')}</button></div>
      <div class="wz-pane">${W.tab === 'paste' ? paste : create}</div>`;
  }

  function s2() {
    const card = (k) => `<button class="wz-prof ${W.profile === k ? 'on' : ''}" data-prof="${k}"><b>${t('wz_p_' + k)}</b><span>${t('wz_p_' + k + '_d')}</span></button>`;
    return `<h3 id="wzTitle">${t('wz_s2_t')}</h3><p>${t('wz_s2_b')}</p><div class="wz-profs">${card('official')}${card('smart')}${card('eco')}${card('balanced')}</div>`;
  }

  function s3() {
    const r = W.result;
    let prog = '';
    if (r) {
      const j = r.job;
      prog = '<div class="job wz-job">' + (j ? j.steps.map(x => `<div class="st ${x.state}"><b>${{ pending: '○', running: '◌', ok: '✓', failed: '✗' }[x.state] || '?'}</b><span>${esc(x.name)}</span></div>${x.output ? `<pre>${esc(x.output)}</pre>` : ''}`).join('') : '') + '</div>';
      if (r.error) prog += `<div class="banner">${esc(t('wz_failed', { e: r.error }))}</div>`;
      if (r.done) prog += `<div class="banner info">${esc(r.started ? t('wz_done_start') : t('wz_done'))}</div>`;
    }
    const demo = S.snap && S.snap.static && S.snap.static.demo ? `<div class="hint small">${t('wz_demo')}</div>` : '';
    return `<h3 id="wzTitle">${t('wz_s3_t')}</h3><p>${t('wz_s3_b')}</p>
      <div class="kv1 wz-sum"><div><span>${t('wz_sum_addr')}</span><b class="mono">${esc(short(W.addr))}</b></div><div><span>${t('wz_sum_profile')}</span><b>${esc(t('wz_p_' + W.profile))}</b></div><div><span>${t('wz_sum_reward')}</span><b>Voyager</b></div></div>
      <div class="hint small">${t('wz_priv')}</div>${demo}${prog}`;
  }

  function canNext() {
    if (W.step === 0) return setup().miner_installed !== false && setup().service_installed !== false;
    if (W.step === 1) return validate(W.addr).ok;
    return true;
  }

  function draw() {
    if (!W.open) return;
    const box = host.querySelector('.wiz-box');
    const body = [s0, s1, s2, s3][W.step]();
    const last = W.step === 3, busy = W.applying;
    const done = W.result && W.result.done;
    box.innerHTML = `<div class="wz-head"><span class="tag">${t('wz_title')}</span><span class="hint">${t('wz_step', { n: W.step + 1, m: 4 })}</span>${dots()}<button class="icon-btn" id="wzX" aria-label="close">✕</button></div>
      <div class="wz-body">${body}</div>
      <div class="btns wz-foot">
        ${W.step > 0 && !done ? `<button class="btn ghost" id="wzBack" ${busy ? 'disabled' : ''}>← ${t('wz_back')}</button>` : '<span></span>'}
        ${done ? `<button class="btn primary" id="wzFin">${t('wz_close')}</button>` : last ? `<button class="btn" id="wzSave" ${busy ? 'disabled' : ''}>${t('wz_save')}</button><button class="btn primary go" id="wzStart" ${busy ? 'disabled' : ''}>▶ ${t('wz_save_start')}</button>`
          : `<button class="btn ghost" id="wzSkip">${t('wz_skip')}</button><button class="btn primary" id="wzNext" ${canNext() ? '' : 'disabled'}>${t('wz_next')} →</button>`}
      </div>`;
    bind(box);
  }

  function bind(box) {
    const q = s => box.querySelector(s);
    q('#wzX').onclick = () => close(W.step < 3);
    const back = q('#wzBack'); if (back) back.onclick = () => { W.step--; draw(); };
    const nx = q('#wzNext'); if (nx) nx.onclick = () => { if (canNext()) { W.step++; draw(); } };
    const sk = q('#wzSkip'); if (sk) sk.onclick = () => close(true);
    const fin = q('#wzFin'); if (fin) fin.onclick = () => close();
    $$('.wz-tabs button', box).forEach(b => b.onclick = () => { W.tab = b.dataset.tab; draw(); });
    const ta = q('#wzAddr');
    if (ta) {
      ta.oninput = () => {
        const val = ta.value.trim(), v = validate(val);
        if (v.code === 'words') { ta.value = ''; W.addr = ''; } else W.addr = val;
        const vv = validate(W.addr), el = q('#wzV');
        el.textContent = v.code === 'words' ? vmsg(v) : vmsg(vv); el.className = 'wz-v ' + (v.code === 'words' ? 'bad' : W.addr ? (vv.ok ? 'ok' : 'bad') : '');
        ta.className = 'mono wz-addr ' + (W.addr ? (vv.ok ? 'ok' : 'bad') : '');
        const n = q('#wzNext'); if (n) n.disabled = !vv.ok;
      };
      ta.onpaste = () => setTimeout(ta.oninput, 0);
    }
    $$('[data-ck]', box).forEach(c => c.onchange = () => { W.ck[+c.dataset.ck] = c.checked; q('#wzGoPaste').disabled = !W.ck.every(Boolean); });
    const gp = q('#wzGoPaste'); if (gp) gp.onclick = () => { W.tab = 'paste'; draw(); setTimeout(() => { const a = $('#wzAddr'); if (a) a.focus(); }, 30); };
    const ow = q('#wzOpenWallet'); if (ow) ow.onclick = openWallet;
    $$('[data-prof]', box).forEach(b => b.onclick = () => { W.profile = b.dataset.prof; $$('[data-prof]', box).forEach(x => x.classList.toggle('on', x === b)); });
    const sv = q('#wzSave'); if (sv) sv.onclick = () => apply(false);
    const st = q('#wzStart'); if (st) st.onclick = () => apply(true);
  }

  async function openWallet() {
    // open the tab synchronously (popup rules), then point it at the local wallet once it is ready
    const win = window.open('about:blank', '_blank'); W.walletOpening = true; W.walletErr = ''; draw();
    try {
      const r = await api('/api/wallet/open', {});
      W.walletOpened = true;
      if (win && r.wallet && r.wallet.url) { win.opener = null; win.location.href = r.wallet.url; } else if (r.wallet && r.wallet.url) window.open(r.wallet.url, '_blank', 'noopener');
    } catch (e) {
      if (win) win.location.href = 'https://siworld.io/wallet.html';
      W.walletErr = t('wz_c_fail', { e: e.message });
    }
    W.walletOpening = false; draw();
  }

  async function apply(start) {
    W.applying = true; W.result = { job: null }; draw();
    try {
      const r = await api('/api/setup/apply', { address: W.addr, profile: W.profile, start });
      W.result = { job: r.job, started: start };
      await waitJob();
    } catch (e) {
      W.result = { job: (S.snap && S.snap.job) || null, error: e.message };
    }
    W.applying = false; draw();
    if (W.result.done) { W.addr = ''; toast('✓ ' + (W.result.started ? t('wz_done_start') : t('wz_done')), 'success', 5000); sessionStorage.setItem('siwdash.wzDismiss', '1'); }
  }

  function waitJob() {
    return new Promise((res, rej) => {
      const t0 = Date.now();
      const iv = setInterval(async () => {
        try {
          const s = await api('/api/snapshot'); const j = s.job;
          W.result.job = j; draw();
          if (j && j.state !== 'running') { clearInterval(iv); W.result.done = j.state === 'ok'; if (j.state !== 'ok') W.result.error = (j.steps.find(x => x.state === 'failed') || {}).output || 'failed'; res(); }
          else if (Date.now() - t0 > 400000) { clearInterval(iv); rej(new Error('timeout')); }
        } catch (e) { clearInterval(iv); rej(e); }
      }, 1200);
    });
  }

  // entry points
  const btn = $('#setupBtn');
  btn.hidden = false;
  btn.onclick = () => open(0);
  onLang.push(() => { if (W.open) draw(); });
  onSnap.push(s => {
    const su = s.setup || {};
    if (W.open && !W.applying) { /* keep inputs intact while typing */ if (W.step === 0) draw(); }
    if (su.needs_setup && !W.open && !sessionStorage.getItem('siwdash.wzDismiss') && !W.autoOpened) { W.autoOpened = true; setTimeout(() => open(0), 1300); }
  });
  if (new URLSearchParams(location.search).has('wizard')) setTimeout(() => open(0), 1500);
  window.SIW.wizard = { open, W, validate };
})();
