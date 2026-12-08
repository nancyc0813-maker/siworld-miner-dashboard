// Clicks every visible button / link / toggle in the dashboard and reports console errors and failed requests.
import { chromium } from 'playwright';
const url = process.argv[2]; const shot = process.argv[3];
const b = await chromium.launch({ executablePath: '/usr/bin/google-chrome', args: ['--no-sandbox', '--no-proxy-server'] });
const errs = [], bad = [];
try {
  for (const vp of [[1920, 1080], [1280, 800], [1024, 768]]) {
    const ctx = await b.newContext({ viewport: { width: vp[0], height: vp[1] }, locale: 'zh-TW' });
    const p = await ctx.newPage();
    p.on('console', m => { if (m.type() === 'error') errs.push(vp[0] + ': ' + m.text()); });
    p.on('pageerror', e => errs.push(vp[0] + ' pageerror: ' + e));
    p.on('response', r => { if (r.status() >= 400 && !r.url().includes('favicon')) bad.push(vp[0] + ' ' + r.status() + ' ' + r.url()); });
    p.on('popup', pp => pp.close().catch(() => {}));
    await p.goto(url); await p.waitForTimeout(4000);
    const later = p.getByText('稍後再說'); if (await later.isVisible().catch(() => false)) await later.click();
    await p.waitForTimeout(500);
    const n = await p.evaluate(() => {
      const els = [...document.querySelectorAll('button, a[href], [role=button], input[type=checkbox], select, [data-act], [data-action]')];
      els.forEach((e, i) => e.setAttribute('data-clk', i)); return els.length;
    });
    let clicked = 0, dead = [];
    for (let i = 0; i < n; i++) {
      const el = p.locator(`[data-clk="${i}"]`);
      if (!(await el.isVisible().catch(() => false))) continue;
      const label = (await el.evaluate(e => (e.getAttribute('aria-label') || e.title || e.textContent || e.id || e.className).trim().slice(0, 40)).catch(() => '?'));
      if (/移除|uninstall|停止挖礦|stop mining|重新啟動|restart/i.test(label)) continue; // no destructive actions in the audit
      const before = await p.evaluate(() => document.body.innerHTML.length + '|' + location.hash + '|' + document.querySelectorAll('[open],.open,.on,.active').length);
      try { await el.click({ timeout: 2000 }); clicked++; } catch (e) { dead.push(label + ' (not clickable)'); continue; }
      await p.waitForTimeout(350);
      const after = await p.evaluate(() => document.body.innerHTML.length + '|' + location.hash + '|' + document.querySelectorAll('[open],.open,.on,.active').length);
      if (before === after) dead.push(label);
      await p.keyboard.press('Escape').catch(() => {});
      for (const sel of ['dialog[open] .close, dialog[open] [data-close], dialog[open] button[aria-label=close]', '.drawer.open .close']) { const c = p.locator(sel).first(); if (await c.isVisible().catch(() => false)) await c.click().catch(() => {}); }
    }
    if (shot && vp[0] === 1920) await p.screenshot({ path: shot, fullPage: false });
    console.log(JSON.stringify({ viewport: vp.join('x'), elements: n, clicked, no_visible_change: dead }));
    await ctx.close();
  }
} finally { await b.close(); }
console.log(JSON.stringify({ console_errors: errs.slice(0, 30), failed_requests: bad.slice(0, 30) }));
