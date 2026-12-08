// UI test harness: serves desktop/src with the app's CSP and a mock Tauri bridge, runs the real
// official wallet engine in Chromium, and records a short video. Nothing here ships in the app.
import http from 'node:http'; import fs from 'node:fs'; import path from 'node:path';
import { chromium } from 'playwright';
const SRC = path.resolve(process.argv[2]); const ENGINE = fs.readFileSync(process.argv[3], 'utf8'); const OUT = process.argv[4];
const conf = JSON.parse(fs.readFileSync(path.join(SRC, '../src-tauri/tauri.conf.json'), 'utf8'));
const csp = conf.app.security.csp.replace(/ ipc: http:\/\/ipc\.localhost/g, '');
const MOCK = `
window.__saved=null;window.__calls=[];const L={};
window.__TAURI__={event:{listen:(n,f)=>{(L[n]=L[n]||[]).push(f);return Promise.resolve(()=>{})}},core:{invoke:async(c,a)=>{__calls.push(c);
 const emit=(n,p)=>(L[n]||[]).forEach(f=>f({payload:p}));
 switch(c){
  case 'info':return {platform:'windows',version:'2.0.0',installed:false,port:8787,has_address:!!__saved,wallet_notice:!!__saved,resume:false,backup_dir:'C:\\\\Users\\\\demo\\\\Documents\\\\SIWORLD 錢包備份',log_path:'x'};
  case 'check_update':return {available:false};
  case 'wallet_needed':return true;
  case 'wallet_engine':return (await fetch('/engine.js')).text();
  case 'save_wallet':__saved=a;return 'C:\\\\Users\\\\demo\\\\Documents\\\\SIWORLD 錢包備份';
  case 'ack_wallet':return null;
  case 'start_setup':(async()=>{const s=[['check','記憶體 32 GB、硬碟剩 200 GB'],['wsl','Linux 子系統可以用了'],['distro','Ubuntu 已安裝'],['prepare','Ubuntu 設定完成'],['miner','官方礦工已安裝並開始挖礦'],['service','開機後會自動在背景挖礦']];
     for(const [id,d] of s){emit('progress',{id,state:'run',text:'…',done:0,total:0});await new Promise(r=>setTimeout(r,500));
       if(id==='distro'){for(let i=1;i<=5;i++){emit('progress',{id,state:'pct',text:'',done:i*80*1048576,total:400*1048576});await new Promise(r=>setTimeout(r,250));}}
       emit('progress',{id,state:'ok',text:d,done:0,total:0});}
     emit('setup-done',{ok:true,need_reboot:false,port:8787,error:''});})();return null;
  case 'open_dashboard':document.body.innerHTML='<h1 style="color:#fff;padding:40px">→ dashboard (http://127.0.0.1:8787/)</h1>';return null;
  default:return null;}}}};`;
const srv = http.createServer((q, r) => {
  let u = decodeURIComponent(q.url.split('?')[0]); if (u === '/') u = '/index.html';
  if (u === '/engine.js') { r.writeHead(200, { 'content-type': 'text/javascript' }); return r.end(ENGINE); }
  if (u === '/mock.js') { r.writeHead(200, { 'content-type': 'text/javascript' }); return r.end(MOCK); }
  const f = path.join(SRC, u); if (!f.startsWith(SRC) || !fs.existsSync(f)) { r.writeHead(404); return r.end(); }
  let body = fs.readFileSync(f);
  if (u === '/index.html') body = body.toString().replace('<script src="i18n.js">', '<script src="mock.js"></script><script src="i18n.js">');
  const ct = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml' }[path.extname(f)] || 'application/octet-stream';
  r.writeHead(200, { 'content-type': ct, 'content-security-policy': csp.replace("script-src 'self'", "script-src 'self'") }); r.end(body);
}).listen(0, '127.0.0.1');
await new Promise(r => srv.once('listening', r));
const url = `http://127.0.0.1:${srv.address().port}/`;
const b = await chromium.launch({ executablePath: '/usr/bin/google-chrome', args: ['--no-sandbox'] });
try {
  const ctx = await b.newContext({ viewport: { width: 1100, height: 760 }, locale: 'zh-TW', recordVideo: OUT ? { dir: OUT, size: { width: 1100, height: 760 } } : undefined });
  const p = await ctx.newPage(); const errs = [];
  p.on('console', m => { if (m.type() === 'error') errs.push(m.text()); }); p.on('pageerror', e => errs.push(String(e)));
  await p.goto(url); await p.waitForSelector('#vWelcome:not([hidden])'); await p.waitForTimeout(1500);
  if (OUT) await p.screenshot({ path: OUT + '/1-welcome.png' });
  await p.click('#startBtn');
  await p.waitForSelector('#vDone:not([hidden])', { timeout: 90000 });
  await p.waitForTimeout(1200);
  if (OUT) await p.screenshot({ path: OUT + '/2-done.png' });
  const saved = await p.evaluate(() => __saved && { n: __saved.words.split(' ').length, pwLen: __saved.password.length, sealedLen: __saved.sealed.length, addrOk: /^sivf1[a-z2-7]{2037}$/.test(__saved.address), note: !document.querySelector('#walletNote').hidden });
  await p.click('#enterBtn'); await p.waitForTimeout(800);
  console.log(JSON.stringify({ saved, calls: await p.evaluate(() => __calls), errors: errs }));
  await ctx.close();
} finally { await b.close(); srv.close(); }
