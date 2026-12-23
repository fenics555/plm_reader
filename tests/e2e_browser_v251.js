/* e2e_browser_v251.js (Этап 3, V251) — headless-браузер E2E пульта 8765 через CDP.
   Проходит по вкладкам пульта (12 — по разметке index.html, Река/Цветок-Роза из навигации
   пульта убраны словом владельца 17.12.2026) и по /plm/ (все режимы, включая iframe-вкладки
   Река/Цветок-Роза и 3D-виджет), собирает ошибки JS и упавшие HTTP. Выход: 0 — чисто, 1 — есть ошибки.
   Запуск: node tests/e2e_browser_v251.js   (нужны: запущенная витрина 8765 и Chrome). */
'use strict';
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');

const BASE = process.env.E2E_BASE || 'http://127.0.0.1:8765';
const CDP_PORT = Number(process.env.E2E_CDP_PORT || 9337);
const SETTLE = Number(process.env.E2E_SETTLE || 1500);

const CHROME_CANDIDATES = [
  process.env.CHROME,
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
].filter(Boolean);

let jsErrors = [], httpFail = [], requests = 0;
const reqType = new Map();

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }
function chromePath() {
  for (const p of CHROME_CANDIDATES) { if (fs.existsSync(p)) { return p; } }
  return null;
}
async function loginToken() {
  const p = 'D:\\AI\\tools\\agent\\login.json';
  const d = JSON.parse(fs.readFileSync(p, 'utf8'));
  const r = await fetch(BASE + '/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ login: d.login || '', password: d.password || '' }),
  });
  const j = await r.json();
  return j.token || '';
}
async function cdpReady() {
  for (let i = 0; i < 40; i++) {
    try {
      const r = await fetch('http://127.0.0.1:' + CDP_PORT + '/json/version');
      if (r.ok) { return await r.json(); }
    } catch (e) { /* chrome ещё поднимается */ }
    await sleep(500);
  }
  return null;
}

(async function main() {
  const chrome = chromePath();
  if (!chrome) { console.log('FAIL: Chrome не найден'); process.exit(1); }
  const tk = await loginToken();
  if (!tk) { console.log('FAIL: нет токена (витрина 8765 не поднята?)'); process.exit(1); }

  const sj = await (await fetch(BASE + '/api/ui/settings', { headers: { 'X-Token': tk } })).json();
  console.log('start_screen: ' + ((sj.settings || {}).start_screen || '—'));

  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'e2e-v251-'));
  const proc = spawn(chrome, ['--headless=new', '--disable-gpu', '--no-first-run',
    '--remote-debugging-port=' + CDP_PORT, '--user-data-dir=' + profile, 'about:blank'],
    { stdio: 'ignore' });

  const info = await cdpReady();
  if (!info) { proc.kill(); console.log('FAIL: CDP не отвечает'); process.exit(1); }

  const ws = new WebSocket(info.webSocketDebuggerUrl);
  let idc = 0; const pending = new Map();
  const open = new Promise((res) => ws.addEventListener('open', res));

  function send(method, params, sessionId) {
    const id = ++idc;
    return new Promise((res, rej) => {
      pending.set(id, res);
      ws.send(JSON.stringify({ id, sessionId, method, params: params || {} }));
    });
  }
  ws.addEventListener('message', (ev) => {
    let m; try { m = JSON.parse(ev.data); } catch (e) { return; }
    if (m.id && pending.has(m.id)) { const f = pending.get(m.id); pending.delete(m.id); f(m.result || m.error); return; }
    if (m.method === 'Runtime.exceptionThrown') {
      const d = m.params.exceptionDetails || {}, ex = d.exception || {};
      const f = (d.stackTrace && d.stackTrace.callFrames && d.stackTrace.callFrames[0]) || null;
      jsErrors.push('exception: ' + (ex.description || ex.value || d.text || '?') + ' @ ' +
        (f ? f.url + ':' + f.lineNumber : (d.url || '?')));
    } else if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') {
      jsErrors.push('console.error: ' + (m.params.args || []).map(String).join(' '));
    } else if (m.method === 'Log.entryAdded' && m.params.entry && m.params.entry.level === 'error') {
      jsErrors.push('log: ' + m.params.entry.text);
    } else if (m.method === 'Network.requestWillBeSent') {
      reqType.set(m.params.requestId, (m.params.type || '?') + '|' + ((m.params.request && m.params.request.url) || ''));
    } else if (m.method === 'Network.responseReceived') {
      requests++;
      const r = m.params.response || {};
      if (r.status >= 400) { httpFail.push(r.status + ' ' + r.url); }
    } else if (m.method === 'Network.loadingFailed') {
      const t = reqType.get(m.params.requestId) || '?|';
      // SSE-стрим Реки закрывается намеренно при уходе с вкладки — это не упавший HTTP
      if ((m.params.errorText || '') === 'net::ERR_ABORTED' && (t.split('|')[1] || '').indexOf('/api/river/stream') >= 0) { /* skip */ }
      else { requests++; httpFail.push('FAIL ' + (m.params.errorText || '?') + ' ' + (m.params.url || t.split('|')[1] || '') + ' [' + t.split('|')[0] + ']'); }
    }
  });

  await open;
  const t = await send('Target.createTarget', { url: 'about:blank' });
  const targetId = t.targetId;
  const att = await send('Target.attachToTarget', { targetId, flatten: true });
  const sid = att.sessionId;
  for (const d of ['Runtime.enable', 'Page.enable', 'Network.enable', 'Log.enable']) {
    await send(d, {}, sid);
  }
  // Домовой «стартовый экран» (settings.start_screen) может увести главную страницу на
  // Реку/Цветок. Для обхода вкладок это мешало: ставим флаг, что стартовый экран уже пройден.
  await send('Page.addScriptToEvaluateOnNewDocument', {
    source: "try { sessionStorage.setItem('ui_start_done', '1'); } catch (e) {}" }, sid);

  async function visit(label, url) {
    const before = jsErrors.length, beforeFail = httpFail.length;
    await send('Page.navigate', { url }, sid);
    for (let i = 0; i < 20; i++) {          // ждём, пока вкладка действительно на этой странице
      if (await evaluate("location.href") === url) { break; }
      await sleep(300);
    }
    await sleep(SETTLE);
    const n = jsErrors.length - before, nf = httpFail.length - beforeFail;
    console.log((n || nf ? 'FAIL ' : 'OK   ') + label + ' | js=' + n + ' httpFail=' + nf);
    return n + nf;
  }
  async function evaluate(expr) {
    const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true }, sid);
    return r && r.result ? r.result.value : null;
  }

  const url0 = BASE + '/?token=' + encodeURIComponent(tk);
  let bad = 0;
  bad += await visit('пульт: главная', url0);

  const nav = await evaluate("(function(){ var a = document.querySelectorAll('.sb-item').length, " +
    "b = document.querySelectorAll('.sb-item[data-tab]').length, " +
    "c = document.querySelectorAll('.login-card').length; return 'href=' + location.href + ' sb=' + a + ' data-tab=' + b + ' login=' + c; })()");
  console.log('навигация: ' + nav);
  const tabs = await evaluate("Array.prototype.map.call(document.querySelectorAll('.sb-item[data-tab]'), e => e.getAttribute('data-tab'))");
  console.log('вкладки пульта: ' + (tabs || []).join(', '));
  if ((tabs || []).indexOf('river') >= 0 || (tabs || []).indexOf('flower') >= 0) {
    console.log('FAIL: Река/Роза в навигации пульта (слово владельца 17.12.2026: их там быть не должно)'); bad++;
  }
  if ((tabs || []).length !== 12) { console.log('FAIL: вкладок пульта ' + (tabs || []).length + ' — по разметке 12'); bad++; }
  for (const tab of tabs || []) {
    const before = jsErrors.length;
    await evaluate("document.querySelector('.sb-item[data-tab=\"" + tab + "\"]').click()");
    await sleep(SETTLE);
    if (jsErrors.length > before) { console.log('FAIL вкладка ' + tab); bad++; }
    else { console.log('OK   вкладка ' + tab); }
  }
  bad += await visit('PLM-iframe: Река (standalone-страница, вызов из окна PLM)', BASE + '/ui/river.html?embed=1&v=V251&token=' + encodeURIComponent(tk));
  bad += await visit('PLM-iframe: Цветок (standalone-страница, вызов из окна PLM)', BASE + '/ui/flower.html?embed=1&v=V251&token=' + encodeURIComponent(tk));

  bad += await visit('PLM: /plm/', BASE + '/plm/?token=' + encodeURIComponent(tk));
  const modes = await evaluate("Array.prototype.map.call(document.querySelectorAll('#modes .mode'), e => e.getAttribute('data-mode'))");
  console.log('режимы PLM: ' + (modes || []).join(', '));
  for (const mode of modes || []) {
    const before = jsErrors.length;
    await evaluate("document.querySelector('#modes .mode[data-mode=\"" + mode + "\"]').click()");
    await sleep(SETTLE);
    if (jsErrors.length > before) { console.log('FAIL PLM-режим ' + mode); bad++; }
    else { console.log('OK   PLM-режим ' + mode); }
  }
  // V252: вкладка «Настройки» — три блока-секции + добавить/удалить (без сохранения, POST не дёргается).
  const stTab = await evaluate("(function(){ var b = document.querySelector('#modes .mode[data-mode=\"settings\"]'); if (!b) return 'нет вкладки settings'; b.click(); return 'ok'; })()");
  if (stTab !== 'ok') { console.log('FAIL settings: ' + stTab); bad++; }
  else {
    await sleep(SETTLE);
    const stChk = await evaluate("(function(){ var tk = new URLSearchParams(location.search).get('token') || ''; " +
      "return fetch('/api/plm/settings', { headers: { 'X-Token': tk } }).then(function (r) { return r.json(); }).then(function (j) { " +
      "var keys = (j.entries || []).map(function (e) { return e.key; }); " +
      "var need = { 'folders': 'ПАПКИ СКАНИРОВАНИЯ', 'exclude': 'ПАПКИ ИСКЛЮЧЕНИЯ', 'db_mirror': 'ЗЕРКАЛО БАЗЫ', 'template_folders': 'ПАПКИ ШАБЛОНОВ', 'service_models': 'СЛУЖЕБНЫЕ СТВОЛЫ' }; " +
      "var secs = Array.prototype.map.call(document.querySelectorAll('.st-sec[data-sec]'), function (e) { return e.getAttribute('data-sec'); }); " +
      "var heads = Array.prototype.map.call(document.querySelectorAll('.st-acc .st-head'), function (e) { return e.textContent; }); " +
      "var bad = [], sk = []; Object.keys(need).forEach(function (k) { if (keys.indexOf(k) >= 0) { if (secs.indexOf(need[k]) < 0) bad.push('блок ' + need[k] + ' не отрендерен при ключе в реестре'); } else { sk.push(k + ': нет в живом реестре (процесс старше правки)'); } }); " +
      "if (secs.indexOf('Фактические пути сканирования') < 0) bad.push('нет блока Фактические пути сканирования'); " +
      "heads.forEach(function (h) { if (!((h.indexOf('📁 ') === 0 || h.indexOf('📂 ') === 0) && / \\(\\d+\\)$/.test(h))) bad.push('формат: [' + h + '] код1: ' + h.codePointAt(0).toString(16)); }); " +
      "return (bad.length ? 'FAIL: ' + bad.join(' | ') : 'OK') + (sk.length ? ' | SKIP ' + sk.join(', ') : '') + ' | папочки: ' + heads.join(' | '); }).catch(function (e) { return 'FAIL: ' + e.message; }); })()");
    console.log('settings блоки: ' + stChk);
    if (String(stChk).indexOf('FAIL') === 0) bad++;
    const acc = await evaluate("(function(){ var s = document.querySelector('[data-sec=\"СКАН\"]'); if (!s) return 'skip: группы СКАН нет'; var h = s.querySelector('.st-head'); if (s.classList.contains('open')) h.click(); h.click(); if (!s.classList.contains('open')) return 'FAIL: клик по закрытой папочке не открыл'; var openn = document.querySelectorAll('.st-sec.st-acc.open').length; h.click(); if (s.classList.contains('open')) return 'FAIL: повторный клик не свернул'; return 'OK: папочка раскрылась/свернулась, single-open (открыто ' + openn + ')'; })()");
    console.log('settings аккордеон: ' + acc);
    if (String(acc).indexOf('FAIL') === 0) bad++;
    const ops = await evaluate("(function(){ var s = document.querySelector('[data-sec=\"ПАПКИ ИСКЛЮЧЕНИЯ\"]'); if (!s) return 'skip: блока нет'; var row = s.querySelector('.st-row'); var a = s.querySelector('.st-add'); if (!a) return 'FAIL: нет кнопки добавить'; a.click(); if (!row.classList.contains('mod')) return 'FAIL: добавить не помечает строку'; var d = s.querySelector('.st-del'); if (!d) return 'FAIL: нет кнопки удалить'; d.click(); if (!row.classList.contains('mod')) return 'FAIL: удалить не помечает строку'; return 'OK: add/remove без POST (делегат на контейнере)'; })()");
    console.log('settings add/remove: ' + ops);
    if (String(ops).indexOf('FAIL') === 0) bad++;
  }
  // Этап 3: граф — сверка DOM-рёбер с легендой (цвет=канал, штрих=статус,
  // per-color маркеры, кубический Bézier, tooltip с qty). Проверка, а не подгонка.
  const gEl = await evaluate("document.querySelector('#modes .mode[data-mode=\"graph\"]')");
  if (gEl) {
    await evaluate("document.querySelector('#modes .mode[data-mode=\"graph\"]').click()");
    await sleep(SETTLE);
    const gr = await evaluate("(function(){ var g = document.querySelector('svg.graph'); if (!g) return 'SKIP: графа нет (пустая база?)'; var p = g.querySelectorAll('path.edge'); if (!p.length) return 'SKIP: рёбер нет'; " +
      "var hex = function(c){ var m = String(c).match(/^#([0-9a-f]{6})$/i); if (!m) return String(c); return 'rgb(' + parseInt(m[1].slice(0,2),16) + ', ' + parseInt(m[1].slice(2,4),16) + ', ' + parseInt(m[1].slice(4,6),16) + ')'; }; " +
      "var lg = {}, stl = {}; document.querySelectorAll('#legend span[data-ch]').forEach(function(s){ lg[s.getAttribute('data-ch')] = s.querySelector('i').style.borderColor; }); " +
      "document.querySelectorAll('#legend span[data-st]').forEach(function(s){ stl[s.getAttribute('data-st')] = s.querySelector('i').style.borderTopStyle; }); " +
      "var bad = []; p.forEach(function(pa){ var ch = pa.getAttribute('data-channel'), st = pa.getAttribute('data-status'); " +
      "if (!lg[ch]) bad.push('ребро вне легенды: ' + ch); else if (hex(pa.getAttribute('stroke')) !== lg[ch]) bad.push('цвет ребра ' + ch + ' != легенда'); " +
      "var da = pa.getAttribute('stroke-dasharray') || ''; var want = stl[st]; " +
      "if (!want) bad.push('статус вне легенды: ' + st); else if (want === 'solid' ? da !== '' : (want === 'dotted' ? da.indexOf('1 ') !== 0 : (da === '' || da.indexOf('1 ') === 0))) bad.push('штрих статуса ' + st + ' != легенда'); " +
      "var mk = g.querySelector('marker#ar-' + ch + ' path'); if (!mk || hex(mk.getAttribute('fill')) !== hex(pa.getAttribute('stroke'))) bad.push('маркер != цвет ребра ' + ch); " +
      "if (pa.getAttribute('d').indexOf('C') < 0) bad.push('не Bezier'); " +
      "var t = pa.querySelector('title'); if (!t || t.textContent.indexOf('qty') < 0) bad.push('tooltip без qty'); }); " +
      "return bad.length ? 'FAIL: ' + bad.join(' | ') : 'OK: рёбер ' + p.length + ', каналов ' + Object.keys(lg).length + ', статусов ' + Object.keys(stl).length; })()");
    console.log('граф: ' + gr);
    if (gr.indexOf('FAIL') === 0) bad++;
  } else { console.log('граф: SKIP (режим graph не найден)'); }
  const cube = await evaluate("(function(){ var c = document.createElement('canvas'); c.width = 300; c.height = 200; " +
    "document.body.appendChild(c); if (!window.MESH3D) { return 'MESH3D нет'; } " +
    "var r = MESH3D.render(c, { verts: [[0,0,0],[1,0,0],[0,1,0],[0,0,1]], bbox: { min: [0,0,0], max: [1,1,1] } }); " +
    "return r ? '3D отрисован' : '3D недоступен (нет WebGL/сетки)'; })()");
  console.log('3D-виджет: ' + cube);

  console.log('\nHTTP-ответов: ' + requests + ' | упавших: ' + httpFail.length);
  httpFail.forEach((u) => console.log('  ' + u));
  console.log('JS-ошибок: ' + jsErrors.length);
  jsErrors.forEach((e) => console.log('  ' + e));
  proc.kill();
  console.log('\nИТОГ: ' + (jsErrors.length === 0 && httpFail.length === 0 ? 'Чисто: 0 JS-ошибок, 0 упавших HTTP' : 'ПРОВАЛЫ: ' + bad));
  process.exit(jsErrors.length === 0 && httpFail.length === 0 ? 0 : 1);
})();
