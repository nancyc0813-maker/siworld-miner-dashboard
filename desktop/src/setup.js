/* Setup / launcher screen. Talks to the Rust side through Tauri IPC (bundled page only). */
(() => {
  'use strict';
  const T = window.__TAURI__;
  const invoke = T.core.invoke;
  const listen = T.event.listen;
  const $ = (s) => document.querySelector(s);

  // ---------- language ----------
  const LANGS = ['tw', 'cn', 'en'];
  const LABEL = { tw: '繁', cn: '简', en: 'EN' };
  let lang = (() => {
    try { const s = localStorage.getItem('siw.lang'); if (LANGS.includes(s)) return s; } catch (_) {}
    const n = (navigator.language || 'en').toLowerCase();
    if (/^zh-(cn|sg)|hans/.test(n)) return 'cn';
    if (n.startsWith('zh')) return 'tw';
    return 'en';
  })();
  const t = (k, v) => {
    let s = (I18N[lang] && I18N[lang][k]) || I18N.tw[k] || k;
    if (v) for (const [a, b] of Object.entries(v)) s = s.replace('{' + a + '}', b);
    return s;
  };
  function applyLang() {
    document.documentElement.lang = lang === 'en' ? 'en' : (lang === 'cn' ? 'zh-Hans' : 'zh-Hant');
    document.querySelectorAll('[data-t]').forEach((el) => { el.textContent = t(el.dataset.t); });
    document.querySelectorAll('[data-tp]').forEach((el) => { el.placeholder = t(el.dataset.tp); });
    $('#lang').textContent = LABEL[lang];
    drawSteps();
  }
  $('#lang').onclick = () => {
    lang = LANGS[(LANGS.indexOf(lang) + 1) % LANGS.length];
    try { localStorage.setItem('siw.lang', lang); } catch (_) {}
    applyLang();
  };

  // ---------- views ----------
  const VIEWS = ['vWelcome', 'vProgress', 'vReboot', 'vDone', 'vStarting', 'vError', 'vMac', 'vDiag'];
  function show(id) { VIEWS.forEach((v) => { $('#' + v).hidden = v !== id; }); }

  let info = null;
  let steps = [];
  const state = {};   // id -> {s: run|ok|fail, d: detail}
  function stepIds() {
    return info.platform === 'macos'
      ? ['check', 'distro', 'miner']
      : ['check', 'wallet', 'wsl', 'distro', 'prepare', 'miner', 'service'];
  }
  function stepTitle(id) {
    if (info && info.platform === 'macos' && (id === 'distro' || id === 'miner')) return t('mac_' + id);
    return t('st_' + id);
  }
  function drawSteps() {
    if (!info) return;
    steps = stepIds();
    const ol = $('#steps');
    ol.replaceChildren();
    for (const id of steps) {
      const s = state[id] || {};
      const li = document.createElement('li');
      li.className = s.s || '';
      const ic = document.createElement('span'); ic.className = 'ic';
      const box = document.createElement('div');
      const tt = document.createElement('div'); tt.className = 't'; tt.textContent = stepTitle(id);
      const dd = document.createElement('div'); dd.className = 'd'; dd.textContent = s.d || '';
      box.append(tt, dd); li.append(ic, box); ol.append(li);
    }
  }
  function setStep(id, s, d) {
    // a step that starts running marks every earlier step as done
    if (s === 'run') {
      const i = steps.indexOf(id);
      for (let j = 0; j < i; j++) if (!state[steps[j]] || state[steps[j]].s === 'run') state[steps[j]] = { s: 'ok', d: (state[steps[j]] || {}).d || '' };
    }
    state[id] = { s, d: d == null ? (state[id] || {}).d : d };
    if (s !== 'pct') $('#bar').hidden = true;
    drawSteps();
  }

  listen('progress', (e) => {
    const m = e.payload;
    if (m.state === 'pct') {
      const bar = $('#bar');
      bar.hidden = false;
      const p = m.total ? Math.min(100, Math.round((100 * m.done) / m.total)) : 0;
      bar.querySelector('i').style.width = p + '%';
      $('#barText').textContent = t('pct', { d: (m.done / 1048576).toFixed(0), t: m.total ? (m.total / 1048576).toFixed(0) : '?', p });
      return;
    }
    setStep(m.id, m.state, m.text);
  });

  listen('setup-done', (e) => {
    running = false;
    const m = e.payload;
    if (m.need_reboot) {
      show('vReboot');
      if (info.auto_reboot || info.resume) {   // started by an AI / script with --auto: restart by itself after a countdown (never for a plain double-click)
        let n = 30;
        const tick = () => {
          if (rebootCancelled) return;
          $('#rebootLater').textContent = t('r_auto', { n });
          if (n-- <= 0) invoke('reboot_now').catch((e) => fail(String(e)));
          else setTimeout(tick, 1000);
        };
        tick();
      }
      return;
    }
    if (!m.ok) { fail(m.error); return; }
    done();
  });
  listen('resume', () => { if ($('#vProgress').hidden) begin(); });

  function fail(msg) {
    const cur = steps.find((id) => state[id] && state[id].s === 'run');
    if (cur) setStep(cur, 'fail');
    $('#errText').textContent = msg || '?';
    show('vError');
  }

  // ---------- wallet (official engine, in a Web Worker, never leaves this PC) ----------
  function genPassword() {
    const abc = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789';
    const r = new Uint32Array(24); crypto.getRandomValues(r);
    let s = ''; for (const x of r) s += abc[x % abc.length];
    return s.slice(0, 6) + '-' + s.slice(6, 12) + '-' + s.slice(12, 18) + '-' + s.slice(18);
  }
  function b64(u8) { let s = ''; for (let i = 0; i < u8.length; i++) s += String.fromCharCode(u8[i]); return btoa(s); }

  async function createWallet() {
    setStep('wallet', 'run', t('wallet_making'));
    const src = await invoke('wallet_engine');
    const url = URL.createObjectURL(new Blob([src], { type: 'text/javascript' }));
    const w = new Worker(url);
    URL.revokeObjectURL(url);
    let seq = 0; const pend = new Map();
    w.onmessage = (e) => { const p = pend.get(e.data.id); if (!p) return; pend.delete(e.data.id); e.data.error ? p.rej(new Error(e.data.error)) : p.res(e.data.result); };
    w.onerror = () => { for (const p of pend.values()) p.rej(new Error('wallet engine failed')); pend.clear(); };
    const rpc = (action, payload) => new Promise((res, rej) => {
      const id = ++seq; pend.set(id, { res, rej });
      setTimeout(() => { if (pend.has(id)) { pend.delete(id); rej(new Error('wallet engine timed out')); } }, 60000);
      w.postMessage({ id, action, payload });
    });
    try {
      await rpc('health');
      const c = await rpc('create');
      const words = c.words.split(' ');
      // positions are 1-based word numbers chosen by the engine for the backup check
      await rpc('verify', { answers: c.positions.map((p) => words[p - 1]).join(' ') });
      const password = genPassword();
      const sealed = await rpc('seal', { password });
      const inf = await rpc('info');
      const dir = await invoke('save_wallet', { words: c.words, password, sealed: b64(new Uint8Array(sealed)), address: inf.full_address });
      c.words = ''; words.fill('');
      $('#backupDir').textContent = dir;
      createdWallet = true;
      setStep('wallet', 'ok', t('wallet_ok'));
    } finally {
      w.terminate();
    }
  }
  let createdWallet = false;

  // ---------- flow ----------
  let running = false;
  async function begin() {
    if (running) return;
    running = true;
    for (const k of Object.keys(state)) delete state[k];
    show('vProgress');
    drawSteps();
    try {
      if (info.platform === 'windows') {
        info = await invoke('info');
        if (!info.has_address) {
          await invoke('precheck');   // no wallet on a PC that cannot mine
          const need = await invoke('wallet_needed');
          if (need) await createWallet();
          else setStep('wallet', 'ok', t('wallet_skip'));
        } else {
          state.wallet = { s: 'ok', d: t('wallet_skip') };
        }
      }
      await invoke('start_setup');
    } catch (e) {
      running = false;
      fail(String(e && e.message || e));
    }
  }

  let timer = null;
  async function done() {
    for (const id of steps) if (!state[id] || state[id].s !== 'fail') state[id] = { s: 'ok', d: (state[id] || {}).d || '' };
    drawSteps();
    if (info.platform === 'macos') { show('vMac'); return; }
    $('#doneLead').textContent = t('d_lead_win');
    info = await invoke('info');
    const note = createdWallet || info.wallet_notice;
    $('#walletNote').hidden = !note;
    if (note && !$('#backupDir').textContent) $('#backupDir').textContent = info.backup_dir;
    if (note) invoke('ack_wallet');
    show('vDone');
    let n = note ? 25 : 4;
    const tick = () => { $('#autoEnter').textContent = t('auto_enter', { n }); if (n-- <= 0) enter(); else timer = setTimeout(tick, 1000); };
    tick();
  }
  async function enter() {
    clearTimeout(timer);
    show('vStarting');
    try { await invoke('open_dashboard'); } catch (e) { fail(String(e)); }
  }

  // ---------- self-diagnosis ----------
  async function showDiag() {
    show('vDiag');
    loadPool();
    $('#diagTitle').textContent = t('dg_checking'); $('#diagDetail').textContent = ''; $('#diagNums').textContent = '';
    $('#vDiag').classList.remove('bad');
    try {
      const d = await invoke('diagnose');   // creates the anonymous id on first use
      const [share, id] = await invoke('diag_info');
      $('#diagShare').checked = share;
      $('#diagId').textContent = t('dg_id', { id: id || '—' });
      $('#diagTitle').textContent = (d.ok ? '✅ ' : '⚠️ ') + d.title;
      $('#diagDetail').textContent = d.detail;
      if (!d.ok) $('#vDiag').classList.add('bad');
      const nums = [];
      if (d.ram != null) nums.push(t('dg_ram', { pc: Math.round(d.ram), linux: d.wsl_mem == null ? '—' : Math.round(d.wsl_mem) }));
      if (d.height != null) nums.push(t('dg_height', { h: d.height, n: d.net_height ?? '—' }));
      if (d.conns != null) nums.push(t('dg_conns', { n: d.conns }));
      if (d.hr != null) nums.push(Math.round(d.hr) + ' H/s');
      $('#diagNums').textContent = nums.join(' · ') + '  [' + d.code + ']';
    } catch (e) {
      $('#diagTitle').textContent = '⚠️ ' + t('dg_fail'); $('#diagDetail').textContent = String(e);
    }
  }
  // ---------- pool (optional; default solo) ----------
  async function loadPool() {
    try {
      const v = await invoke('pool_view');
      $('#poolMsg').textContent = v.message;
      $('#poolBal').textContent = v.balance_sip != null ? t('pl_bal', { b: v.balance_sip, p: v.pending_sip ?? '0' }) : '';
      $('#poolJoinBox').hidden = !v.can_join;
      $('#poolLeaveBox').hidden = !(v.enabled || v.needs_restore);
      $('#poolLeave').textContent = t(v.needs_restore ? 'pl_restore' : 'pl_leave');
      $('#poolPage').onclick = (e) => { e.preventDefault(); invoke('open_pool_page').catch(() => {}); };
      $('#poolExtras').hidden = !v.enabled;
      $('#poolTg').textContent = t(v.telegram_linked ? 'pl_tg_off' : 'pl_tg');
      $('#poolTg').dataset.linked = v.telegram_linked ? '1' : '';
    } catch (e) { $('#poolMsg').textContent = String(e); }
  }
  async function poolAct(cmd, args) {
    $('#poolJoin').disabled = $('#poolLeave').disabled = true;
    $('#poolMsg').textContent = t('pl_working');
    try { await invoke(cmd, args); } catch (e) { alert(String(e)); }
    $('#poolJoin').disabled = $('#poolLeave').disabled = false;
    loadPool();
  }
  $('#poolJoin').onclick = () => {
    const n = $('#poolName').value.trim() || 'pc';
    if (confirm(t('pl_confirm_join'))) poolAct('pool_join', { name: n });
  };
  $('#poolLeave').onclick = () => { if (confirm(t('pl_confirm_leave'))) poolAct('pool_leave'); };
  // member extras: Telegram offline alerts and a read-only share link (only while in the pool)
  async function memberLink(kind, off) {
    try {
      const url = await invoke('pool_member_link', { kind, off });
      if (kind === 'telegram') { $('#poolMsg').textContent = t(off ? 'pl_tg_done_off' : 'pl_tg_opened'); loadPool(); return; }
      const box = $('#poolShareUrl');
      if (off) { box.hidden = true; $('#poolMsg').textContent = t('pl_share_done_off'); return; }
      box.textContent = url; box.hidden = false;
      try { await navigator.clipboard.writeText(url); $('#poolMsg').textContent = t('pl_share_copied'); } catch (_) { $('#poolMsg').textContent = t('pl_share_made'); }
    } catch (e) { alert(String(e)); }
  }
  $('#poolTg').onclick = () => memberLink('telegram', !!$('#poolTg').dataset.linked);
  $('#poolShare').onclick = () => memberLink('share', false);
  $('#poolShareOff').onclick = () => { if (confirm(t('pl_share_confirm_off'))) memberLink('share', true); };

  $('#diagAgain').onclick = showDiag;
  $('#diagDash').onclick = () => enter();
  $('#diagShare').onchange = (e) => invoke('set_diag_reports', { enabled: e.target.checked });

  // ---------- buttons ----------
  $('#startBtn').onclick = begin;
  $('#retryBtn').onclick = begin;
  $('#fRepair').onclick = begin;
  $('#enterBtn').onclick = enter;
  $('#macOpen').onclick = () => invoke('open_dashboard').catch((e) => fail(String(e)));
  $('#rebootBtn').onclick = () => invoke('reboot_now').catch((e) => fail(String(e)));
  let rebootCancelled = false;
  $('#rebootLater').onclick = () => {
    rebootCancelled = true; $('#rebootLater').disabled = true; $('#rebootLater').textContent = t('r_later_msg'); };
  $('#openBackup').onclick = () => invoke('open_folder', { which: 'backup' });
  $('#fBackup').onclick = () => invoke('open_folder', { which: 'backup' });
  $('#logFolder').onclick = () => invoke('open_folder', { which: 'log' });
  const toggleLog = async () => {
    const box = $('#logBox');
    if (!box.hidden) { box.hidden = true; return; }
    box.textContent = await invoke('read_log');
    box.hidden = false; box.scrollTop = box.scrollHeight;
  };
  $('#logBtn').onclick = toggleLog;
  $('#fLog').onclick = toggleLog;

  function confirmDlg(title, text, yes, check) {
    return new Promise((res) => {
      const d = $('#dlg');
      $('#dlgTitle').textContent = title; $('#dlgText').textContent = text;
      $('#dlgYes').textContent = yes; $('#dlgNo').textContent = t('cancel');
      $('#dlgCheckWrap').hidden = !check; $('#dlgCheck').checked = false; $('#dlgCheckText').textContent = check || '';
      $('#dlgYes').onclick = () => { d.close(); res({ ok: true, check: $('#dlgCheck').checked }); };
      $('#dlgNo').onclick = () => { d.close(); res({ ok: false }); };
      d.showModal();
    });
  }
  $('#fRemove').onclick = async () => {
    const r = await confirmDlg(t('rm_title'), t('rm_text'), t('rm_yes'), info.platform === 'windows' ? t('rm_check') : '');
    if (!r.ok) return;
    const msg = await invoke('uninstall', { removeEverything: !!r.check });
    $('#errText').textContent = msg + '\n' + t('rm_done');
    $('#retryBtn').hidden = true;
    show('vError');
  };

  // ---------- updates ----------
  async function checkUpdate() {
    const u = await invoke('check_update');
    if (!u.available) return false;
    $('#updText').textContent = u.critical ? t('upd_crit', { v: u.latest }) : t('upd_avail', { v: u.latest });
    $('#updBar').classList.toggle('crit', !!u.critical);
    $('#updBar').hidden = false;
    $('#updBtn').onclick = async () => {
      $('#updBtn').disabled = true; $('#updText').textContent = t('updating');
      try { await invoke('do_update'); } catch (e) { $('#updBtn').disabled = false; $('#updText').textContent = String(e); }
    };
    return !!u.critical;
  }

  // ---------- start ----------
  (async () => {
    info = await invoke('info');
    $('#ver').textContent = 'v' + info.version;
    applyLang();
    let critical = false;
    try { critical = await checkUpdate(); } catch (_) {}
    if (critical) { show('vWelcome'); $('#startBtn').disabled = true; return; }
    if (/[?&]diag=1/.test(location.search)) { showDiag(); return; }
    if (info.resume || /[?&]repair=1/.test(location.search)) { begin(); return; }
    if (info.auto && !info.installed) { begin(); return; }
    if (info.installed && info.platform === 'windows') { enter(); return; }
    if (info.installed && info.platform === 'macos') { show('vMac'); return; }
    show('vWelcome');
  })();
})();
