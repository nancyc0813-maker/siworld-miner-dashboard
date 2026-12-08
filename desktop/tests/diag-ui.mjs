// Opens the setup page in diag mode (?diag=1) with a mocked Tauri bridge and checks the status screen
// for a healthy PC and for a 16 GB PC whose Linux only got 7.8 GB. Saves screenshots.
import { chromium } from 'playwright';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
const root = path.resolve(new URL('../src', import.meta.url).pathname);
const srv = http.createServer((q, r) => {
  const f = path.join(root, decodeURIComponent(q.url.split('?')[0]).replace(/^\/$/, '/index.html'));
  if (!f.startsWith(root) || !fs.existsSync(f)) { r.writeHead(404); return r.end(); }
  r.writeHead(200, { 'content-type': f.endsWith('.js') ? 'text/javascript' : f.endsWith('.css') ? 'text/css' : 'text/html' });
  r.end(fs.readFileSync(f));
}).listen(8766);
const cases = {
  mining: { code: 'mining', ok: true, title: '正常挖礦中', detail: '已跟上官方區塊鏈（高度 489），十分鐘平均 226 H/s。', ram: 63.9, wsl_mem: 31.3, height: 489, net_height: 489, conns: 1, hr: 226.4 },
  low: { code: 'low_wsl_memory', ok: false, title: '分給 Linux 的記憶體不足', detail: 'Linux 目前只分到 8 GB 記憶體，官方礦工要 10 GB 以上才會啟動。打開工具會自動調高並重新啟動 Linux 一次。', ram: 15.7, wsl_mem: 7.8, height: null, conns: null, hr: null },
};
const b = await chromium.launch();
const results = [];
for (const [name, d] of Object.entries(cases)) {
  const pg = await b.newPage({ viewport: { width: 900, height: 640 }, locale: 'zh-TW' });
  const errs = []; pg.on('pageerror', (e) => errs.push(String(e)));
  const calls = [];
  await pg.exposeFunction('__note', (c, a) => calls.push([c, a]));
  await pg.addInitScript((d) => {
    window.__TAURI__ = { event: { listen: () => Promise.resolve(() => {}) }, core: { invoke: async (c, a) => { window.__note(c, a);
      switch (c) {
        case 'info': return { platform: 'windows', version: '2.1.0', installed: true, port: 8787, has_address: true, resume: false, auto: false };
        case 'check_update': return { available: false };
        case 'diag_info': return [true, 'a1b2c3d4'];
        case 'diagnose': return d;
        case 'set_diag_reports': return a.enabled;
        case 'pool_view': return window.__pool;
        case 'pool_join': window.__pool = { ...window.__pool, enabled: true, can_join: false, message: '已加入礦池（礦機名稱：' + a.name + '），每 10 分鐘自動回報算力。' }; return window.__pool;
        case 'pool_leave': window.__pool = { ...window.__pool, enabled: false, message: '目前自己挖（solo）。' }; return window.__pool;
        default: return null;
      } } } };
    window.__pool = d.code === 'mining'
      ? { enabled: false, pool_ready: true, can_join: true, needs_restore: false, message: '目前自己挖（solo）。加入礦池後，大家一起挖、按算力平分（PPLNS，抽成 1%），收入比較穩定。', balance_sip: '0.00000000', pending_sip: '0.00000000', page: 'x' }
      : { enabled: false, pool_ready: false, can_join: false, needs_restore: false, message: '礦池尚未開放（還沒設定礦池收款地址）。目前自己挖（solo），挖到的直接進你的地址。', page: 'x' };
    window.confirm = () => true;
  }, d);
  await pg.goto('http://127.0.0.1:8766/index.html?diag=1');
  await pg.waitForTimeout(1200);
  const title = await pg.textContent('#diagTitle');
  const nums = await pg.textContent('#diagNums');
  await pg.screenshot({ path: `/tmp/diag-${name}.png` });
  const joinVisible = await pg.isVisible('#poolJoin');
  let joined = null;
  if (joinVisible) { await pg.fill('#poolName', 'home-pc'); await pg.click('#poolJoin'); await pg.waitForTimeout(400); joined = await pg.textContent('#poolMsg'); await pg.screenshot({ path: `/tmp/pool-joined.png` }); }
  await pg.click('#diagShare');
  await pg.waitForTimeout(200);
  results.push({ name, title, nums, visible: await pg.isVisible('#vDiag'), toggled: calls.some(([c, a]) => c === 'set_diag_reports' && a.enabled === false), errs, joinVisible, joined, poolMsg: await pg.textContent('#poolMsg'), leaveVisible: await pg.isVisible('#poolLeave') });
}
await b.close(); srv.close();
console.log(JSON.stringify(results, null, 1));
const poolOk = results[0].joinVisible && /home-pc/.test(results[0].joined || '') && results[0].leaveVisible && !results[1].joinVisible && /尚未開放/.test(results[1].poolMsg);
console.log('pool UI', poolOk ? 'OK' : 'FAIL');
const pass = poolOk && results.every((r) => r.visible && r.toggled && !r.errs.length) && results[0].title.includes('正常挖礦中') && results[1].title.includes('記憶體不足') && results[1].nums.includes('16') && results[1].nums.includes('8');
console.log(pass ? 'PASS' : 'FAIL'); process.exit(pass ? 0 : 1);
