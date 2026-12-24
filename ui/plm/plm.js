/* PLM Navigator P0 — vanilla JS, no external libraries. */
(function () {
  'use strict';
  var q = new URLSearchParams(location.search);          // V243: ?token= — автоподстановка токена
  if (q.get('token')) localStorage.setItem('agent_token', q.get('token'));
  var TK = localStorage.getItem('agent_token') || '';
  var STANDALONE = location.port !== '8765';   // V261: свой сервер :8767 пускает напрямую
  var pultLink = function () { return location.protocol + '//' + location.hostname + ':8765/'; };
  var $ = function (id) { return document.getElementById(id); };
  var S = { mode: 'tops', selected: null, roots: [], items: [], filters: {}, topsOff: 0 };

  // Единый дом цветов и штрихов: отсюда берут и легенда, и рёбра (фактические
  // имена каналов и статусов — из фильтра UI и _edge_rows API).
  var CHANNEL_COLORS = {
    db: '#4da3ff', inherit: '#a78bfa', dwg: '#d29922',
    mfg: '#f0883e', family: '#3fb950', mentions: '#6e7681'
  };
  var OTHER_COLOR = '#6e7681';
  var STATUS_STYLE = {
    sync: { line: 'solid', dash: '' },
    desync: { line: 'dashed', dash: '6 3' },
    broken: { line: 'dashed', dash: '2 2', wide: 1 },
    built: { line: 'dotted', dash: '1 4' },
    unverified: { line: 'dashed', dash: '4 4' }
  };

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c];
    });
  }
  function toast(t) {
    var el = $('toast'); el.textContent = t; el.classList.add('show');
    setTimeout(function () { el.classList.remove('show'); }, 2600);
  }
  function authneeded() {
    var a = document.querySelector('#authmsg .btn');
    if (a) a.href = STANDALONE ? pultLink() : '/';   // V261: пульт — правильный порт :8765
    $('authmsg').classList.remove('hidden');
  }
  function api(path, opts) {
    opts = opts || {};
    var h = { 'X-Token': TK };
    var init = { method: opts.method || 'GET', headers: h };
    if (opts.body !== undefined) {
      h['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    return fetch(path, init).then(function (r) {
      if (r.status === 401) { authneeded(); throw new Error('нужен вход'); }
      return r.json().then(function (d) {
        if (!r.ok || (d && d.ok === false)) throw new Error((d && d.error) || ('HTTP ' + r.status));
        return d;
      });
    });
  }

  function channels() {
    return Array.prototype.slice.call(document.querySelectorAll('.ch:checked')).map(function (x) { return x.value; });
  }
  function kinds() {
    return Array.prototype.slice.call(document.querySelectorAll('.kd:checked')).map(function (x) { return x.value; });
  }
  function filters(extra) {
    var f = {
      depth: parseInt($('f-depth').value || '3', 10),
      sort: $('f-sort').value,
      hide_service: $('f-hide_service').checked ? 1 : 0,
      hide_mentions: $('f-hide_mentions').checked ? 1 : 0,
      hide_built: $('f-hide_built').checked ? 1 : 0,
      hide_fasteners: $('f-hide_fasteners').checked ? 1 : 0,
      hide_singles: $('f-hide_singles').checked ? 1 : 0,
      hide_duplicates: $('f-hide_duplicates').checked ? 1 : 0,
      regen: $('f-regen') && $('f-regen').checked ? 'dirty' : '',
      channels: channels().join(','),
      kinds: kinds().join(','),
      statuses: Array.prototype.slice.call(document.querySelectorAll('.st:checked')).map(function (x) { return x.value; }).join(',')
    };
    if (extra) Object.keys(extra).forEach(function (k) { f[k] = extra[k]; });
    S.filters = f;
    return f;
  }
  function qs(obj) {
    return Object.keys(obj).filter(function (k) { return obj[k] !== '' && obj[k] != null; })
      .map(function (k) { return encodeURIComponent(k) + '=' + encodeURIComponent(obj[k]); }).join('&');
  }
  function crumb(t) { $('crumb').textContent = t; }
  function setState(t) { $('state').innerHTML = t; }

  function preview(model, img) {
    if (!img || img.dataset.loaded || !model) return;
    img.dataset.loaded = '1';
    fetch('/api/plm/preview/' + encodeURIComponent(model), { headers: { 'X-Token': TK } })
      .then(function (r) { if (!r.ok) throw new Error('404'); return r.blob(); })
      .then(function (b) { img.src = URL.createObjectURL(b); img.onload = function () { URL.revokeObjectURL(img.src); }; })
      .catch(function () { img.replaceWith(Object.assign(document.createElement('span'), { textContent: 'превью нет' })); });
  }
  function observePreviews(root) {
    var imgs = root.querySelectorAll('img[data-model]');
    if (!window.IntersectionObserver) { imgs.forEach(function (i) { preview(i.dataset.model, i); }); return; }
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) { preview(e.target.dataset.model, e.target); io.unobserve(e.target); } });
    }, { rootMargin: '120px' });
    imgs.forEach(function (i) { io.observe(i); });
  }

  // 🔴 V248: бейдж статуса регенерации (канон БД — clean / dirty / archive_797)
  var REGEN_LABELS = { clean: 'Регенерирована', dirty: 'Требует регенерации', archive_797: 'Архив 797' };
  var REGEN_CLASS = { clean: 'clean', dirty: 'dirty', archive_797: 'archive' };
  function regenBadge(i) {
    var s = (i && i.regen_state) || '';
    return '<span class="badge regen ' + (REGEN_CLASS[s] || '') + '">' +
      esc(REGEN_LABELS[s] || '—') + '</span>';
  }

  function cardItem(i) {
    var m = i.model || '';
    return '<div class="tcard" data-model="' + esc(m) + '">' +
      '<div class="thumb">' + (i.has_media ? '<img data-model="' + esc(m) + '" alt="превью ' + esc(m) + '">' : '<span>превью нет</span>') + '</div>' +
      '<div class="des">' + esc(i.designation || m) + '</div>' +
      '<div class="nm" title="' + esc(i.name) + '">' + esc(i.name || m) + ' ' + regenBadge(i) + '</div>' +
      '<div class="meta"><span class="badge">' + esc(i.kind || '—') + '</span>' +
      '<span class="badge">детей ' + (i.n_down || 0) + '</span>' +
      (i.rev ? '<span class="badge">рев ' + esc(i.rev) + '</span>' : '') +
      (i.has_drawing ? '<span class="badge ok">чертёж</span>' : '<span class="badge warn">нет чертежа</span>') +
      '</div></div>';
  }
  function wireCards(root) {
    root.querySelectorAll('.tcard').forEach(function (el) {
      el.addEventListener('click', function () { select(el.dataset.model); });
      el.addEventListener('dblclick', function () { select(el.dataset.model); setMode('tree'); });
    });
    observePreviews(root);
  }
  function showCards(items, note) {
    var c = $('content');
    if (!items || !items.length) { c.innerHTML = '<div class="empty">' + esc(note || 'Ничего не найдено') + '</div>'; return; }
    c.innerHTML = '<div class="cards">' + items.map(cardItem).join('') + '</div>';
    wireCards(c);
  }

  function select(model) {
    S.selected = model;
    api('/api/plm/node/' + encodeURIComponent(model)).then(function (d) {
      renderCard(d.item || {});
    }).catch(function (e) { toast('карточка: ' + e.message); });
    if (S.mode === 'tree') loadTree();
    if (S.mode === 'graph') loadGraph();
    if (S.mode === 'where') loadWhere();
    if (S.mode === 'bom') loadBom();
  }

  function renderCard(i) {
    var c = $('card'); c.classList.remove('empty');
    var m = i.model || '';
    c.innerHTML = '<h2>' + esc(i.designation || m) + ' ' + regenBadge(i) + '</h2>' +
      '<div class="sub mono">' + esc(m) + '</div>' +
      '<div class="preview" id="card-preview">' + (i.has_media ? '<img data-model="' + esc(m) + '" alt="превью">' : 'превью нет') + '</div>' +
      '<div class="viewer3d hidden" id="c-3d"><canvas id="c-3d-canvas" width="360" height="240"></canvas>' +
      '<div class="v3d-ctrl"><button class="mini" id="c-3d-fill">заливка</button>' +
      '<button class="mini" id="c-3d-wire">сетка</button></div>' +
      '<div class="v3d-hint" id="c-3d-hint"></div></div>' +
      '<div class="cardtabs" id="cardtabs">' +
      '<button data-ct="passport" class="active">Паспорт</button>' +
      '<button data-ct="variants">Исполнения</button>' +
      '<button data-ct="occurrences">Вхождения</button>' +
      '<button data-ct="summary">Сводка</button>' +
      '<button data-ct="revisions">История ревизий</button></div>' +
      '<div id="ct-body"></div>' +
      '<div class="btnrow"><button class="btn primary" id="c-tree">Дерево вниз</button>' +
      '<button class="btn" id="c-where">Где применяется</button>' +
      '<button class="btn" id="c-bom">Сводный BOM</button>' +
      '<button class="btn" id="c-docx">Отчёт .docx</button>' +
      '<select id="c-export-fmt" style="background:var(--bg3);color:var(--fg);border:1px solid var(--line);border-radius:7px;padding:5px;font-size:12px">' +
      '<option value="canonical_json">Canonical JSON</option><option value="canonical_xml">Canonical XML</option>' +
      '<option value="canonical_csv">BOM CSV</option><option value="3dxml">3DXML</option></select>' +
      '<button class="btn" id="c-export">Экспорт пакета</button>' +
      '<button class="btn" id="c-3d-btn">Покрутить в 3D</button>' +
      '<button class="btn" id="c-s3d">Выгрузить .s3d</button>' +
      '<button class="btn" id="c-widget">Виджет для сайта</button>' +
      '<button class="btn" id="c-chat">В чат Агенту</button></div>';
    observePreviews(c);
    function passport() {
      return '<dl class="kv">' +
        '<dt>Наименование</dt><dd>' + esc(i.name || '—') + '</dd>' +
        '<dt>Тип / роль</dt><dd>' + esc(i.kind || '—') + ' · ' + esc(i.role || '—') + '</dd>' +
        '<dt>Ревизия</dt><dd>' + esc(i.rev || '—') + '</dd>' +
        '<dt>Материал</dt><dd>' + esc(i.material || '—') + '</dd>' +
        '<dt>Объём</dt><dd>' + esc(i.volume || 0) + '</dd>' +
        '<dt>Чертёж</dt><dd>' + (i.has_drawing ? esc(i.sheet_size || 'есть') : 'нет') + '</dd>' +
        '<dt>Регенерация</dt><dd>' + regenBadge(i) + '</dd>' +
        '<dt>Папка</dt><dd class="mono" style="font-size:11px;word-break:break-all">' + esc(i.folder || i.path || '—') + '</dd></dl>' +
        '<div class="rel"><div class="relbox"><b>' + (i.n_down || 0) + '</b><span>детей вниз</span></div>' +
        '<div class="relbox"><b>' + (i.n_up || 0) + '</b><span>родителей вверх</span></div></div>';
    }
    function table(head, rows) {
      return '<div class="tablewrap" style="max-height:220px"><table><thead><tr>' +
        head.map(function (h) { return '<th>' + esc(h) + '</th>'; }).join('') + '</tr></thead><tbody>' +
        (rows.length ? rows.map(function (r) { return '<tr>' + r.map(function (v) { return '<td>' + esc(v == null ? '—' : v) + '</td>'; }).join('') + '</tr>'; }).join('') :
          '<tr><td colspan="' + head.length + '" class="empty">данных нет — честное «—»</td></tr>') + '</tbody></table></div>';
    }
    function showTab(which) {
      var body = $('ct-body');
      document.querySelectorAll('#cardtabs button').forEach(function (b) { b.classList.toggle('active', b.dataset.ct === which); });
      if (which === 'passport') { body.innerHTML = passport(); return; }
      body.innerHTML = '<div class="empty">Читаю…</div>';
      if (which === 'variants') {
        api('/api/plm/variants?model=' + encodeURIComponent(m)).then(function (d) {
          body.innerHTML = table(['Generic', 'Instance', 'Параметры', 'Источник'], (d.items || []).map(function (x) {
            return [x.generic, x.instance, x.params, x.source || x.via];
          }));
        }).catch(function (e) { body.innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
      } else if (which === 'occurrences') {
        api('/api/plm/occurrences?model=' + encodeURIComponent(m)).then(function (d) {
          body.innerHTML = table(['Родитель', 'Ребёнок', 'Instance path', 'RefSet', 'Load state', 'Qty'], (d.items || []).map(function (x) {
            return [x.parent, x.child, x.instance_path, x.refset, x.load_state, x.qty];
          }));
        }).catch(function (e) { body.innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
      } else if (which === 'summary') {
        var enc = encodeURIComponent(m);
        Promise.all([api('/api/plm/summary?model=' + enc), api('/api/plm/where_used?model=' + enc)])
          .then(function (rs) {
            var s = rs[0] || {}, w = rs[1] || {};
            body.innerHTML = '<div class="rel">' +
              '<div class="relbox"><b>' + (s.total || 0) + '</b><span>компонентов</span></div>' +
              '<div class="relbox"><b>' + (w.total || 0) + '</b><span>куда входит</span></div></div>' +
              table(['Обозначение', 'Наименование', 'Материал', 'Кол-во на изделие', 'Путей'],
                (s.items || []).map(function (x) {
                  return [x.designation, x.name, x.material, x.qty_total, x.paths];
                })) +
              table(['Верховое изделие', 'Глубина', 'qty_total', 'Путей'],
                (w.items || []).slice(0, 20).map(function (x) {
                  return [x.model, x.depth, x.qty_total, x.paths];
                }));
          }).catch(function (e) { body.innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
      } else if (which === 'revisions') {
        api('/api/plm/revisions?model=' + encodeURIComponent(m)).then(function (d) {
          body.innerHTML = table(['Дата', 'Тип', 'Кто', 'Ревизия', 'Что'], (d.items || []).map(function (x) {
            return [x.date, x.kind, x.who, x.rev, x.detail];
          }));
        }).catch(function (e) { body.innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
      }
    }
    $('cardtabs').querySelectorAll('button').forEach(function (b) {
      b.onclick = function () { showTab(b.dataset.ct); };
    });
    showTab('passport');
    $('c-tree').onclick = function () { setMode('tree'); };
    $('c-where').onclick = function () { setMode('where'); };
    $('c-bom').onclick = function () { setMode('bom'); };
    $('c-docx').onclick = function () {
      fetch('/api/plm/export?model=' + encodeURIComponent(m) + '&format=docx', { headers: { 'X-Token': TK } })
        .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.blob(); })
        .then(function (b) {
          var a = document.createElement('a'); a.href = URL.createObjectURL(b);
          a.download = 'PLM_' + m + '.docx'; document.body.appendChild(a); a.click(); a.remove();
          setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
          toast('отчёт .docx готов');
        }).catch(function (e) { toast('docx: ' + e.message); });
    };
    $('c-export').onclick = function () { downloadPackage(m, $('c-export-fmt').value); };
    var v3d = null, wireMode = false;
    $('c-3d-btn').onclick = function () {
      var v = $('c-3d'); v.classList.remove('hidden');
      api('/api/plm/mesh/' + encodeURIComponent(m)).then(function (d) {
        if (!d.ok) { $('c-3d-hint').textContent = d.error || '3D-ячейки нет'; return; }
        v3d = window.MESH3D.render($('c-3d-canvas'), d, { wire: wireMode });
        $('c-3d-hint').textContent = 'источник: ' + (d.source || '—') + ' · вершин ' + (d.verts ? d.verts.length : 0) +
          ' · граней ' + (d.faces ? d.faces.length : 0) + ' · ' + (d.size || 0) + ' Б';
      }).catch(function (e) { $('c-3d-hint').textContent = '3D: ' + e.message; });
    };
    $('c-3d-fill').onclick = function () { wireMode = false; if (v3d) v3d.setWire(false); };
    $('c-3d-wire').onclick = function () { wireMode = true; if (v3d) v3d.setWire(true); };
    $('c-s3d').onclick = function () {
      fetch('/api/plm/mesh/' + encodeURIComponent(m) + '/raw', { headers: { 'X-Token': TK } })
        .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.blob(); })
        .then(function (b) {
          var a = document.createElement('a'); a.href = URL.createObjectURL(b);
          a.download = (m || 'model') + '.s3d'; document.body.appendChild(a); a.click(); a.remove();
          setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
          toast('.s3d выгружен');
        }).catch(function (e) { toast('s3d: ' + e.message); });
    };
    $('c-widget').onclick = function () {
      fetch('/api/plm/mesh/' + encodeURIComponent(m) + '/widget', { headers: { 'X-Token': TK } })
        .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.text(); })
        .then(function (t) {
          var a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([t], { type: 'text/html' }));
          a.download = (m || 'model') + '_widget.html'; document.body.appendChild(a); a.click(); a.remove();
          setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
          toast('самодостаточный HTML-виджет сохранён — вставляется в карточку товара WordPress');
        }).catch(function (e) { toast('widget: ' + e.message); });
    };
    $('c-chat').onclick = function () {
      var ctx = { type: 'plm', model: m, designation: i.designation || '', name: i.name || '',
        rev: i.rev || '', material: i.material || '', kind: i.kind || '', n_down: i.n_down || 0,
        n_up: i.n_up || 0, path: i.path || '' };
      try { localStorage.setItem('plm_chat_context', JSON.stringify(ctx)); } catch (e) {}
      toast('структурированный контекст передан в Агент');
      window.open('/?plm_context=1', '_blank');
    };
  }

  function loadTops(more) {
    crumb('Топ-сборки · локальная база PLM');
    var f = filters({ limit: 60 });
    S.topsOff = more ? S.topsOff + f.limit : 0;
    f.offset = S.topsOff;
    api('/api/plm/tops?' + qs(f)).then(function (d) {
      if (more) S.roots = S.roots.concat(d.items || []); else S.roots = d.items || [];
      showCards(S.roots, 'Верхних сборок нет: локальная база пуста или фильтры слишком строгие');
      var total = d.total || 0;
      var mb = total > S.roots.length ? ' <button class="mini" id="more-tops" title="Следующие 60 из ' + total + '">Показать ещё</button>' : '';
      setState('топов: <b>' + total + '</b> · показано ' + S.roots.length + ' из ' + total + mb);
      var b = $('more-tops');
      if (b) b.onclick = function () { loadTops(true); };
    }).catch(function (e) { $('content').innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
  }

  function loadSearch(q) {
    if (!q) return;
    crumb('Поиск: ' + q);
    api('/api/plm/search?q=' + encodeURIComponent(q) + '&limit=60').then(function (d) {
      showCards(d.items, 'Ничего не найдено');
      setState('найдено: <b>' + (d.total || 0) + '</b>');
    }).catch(function (e) { $('content').innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
  }

  function loadTree() {
    var model = S.selected || (S.roots[0] && S.roots[0].model);
    if (!model) { $('content').innerHTML = '<div class="empty">Сначала выберите верхнюю сборку</div>'; return; }
    S.selected = model;
    crumb('Дерево · ' + model);
    var f = filters({ model: model, direction: 'down' });
    api('/api/plm/children?' + qs(f)).then(function (d) {
      renderTree(d, model);
    }).catch(function (e) { $('content').innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
  }
  function renderTree(d, rootModel) {
    var nodes = {}; (d.items || []).forEach(function (n) { nodes[n.model.toUpperCase()] = n; });
    var adj = {};
    (d.edges || []).forEach(function (e) {
      var a = (e.from || '').toUpperCase(), b = (e.to || '').toUpperCase();
      if (!a || !b) return;
      (adj[a] = adj[a] || []).push({ key: b, e: e });
    });
    var html = [];
    function walk(key, level, seen) {
      if (level > 6 || seen.indexOf(key) >= 0) return;
      seen = seen.concat([key]);
      var n = nodes[key] || { model: key, designation: '', name: '', kind: '', n_down: 0, n_up: 0 };
      var kids = (adj[key] || []).filter(function (x) { return !seen.includes(x.key); });
      html.push('<div class="tnode' + (key === rootModel.toUpperCase() ? ' sel' : '') + '" data-model="' + esc(n.model) + '" style="margin-left:' + (level * 18) + 'px">' +
        '<span class="tw">' + (kids.length ? '▸' : '·') + '</span>' +
        '<span class="tv">' + esc(n.designation || n.model) + '</span>' +
        '<span class="tm">' + esc((n.name || '').slice(0, 60)) + '</span>' +
        '<span class="badge">' + esc(n.kind || '') + '</span>' +
        '<span class="badge">×' + (kids.length || 0) + '</span></div>');
      kids.forEach(function (x) { walk(x.key, level + 1, seen); });
    }
    walk(rootModel.toUpperCase(), 0, []);
    var c = $('content');
    c.innerHTML = '<div class="tree">' + (html.join('') || '<div class="empty">Состав пуст</div>') + '</div>';
    c.querySelectorAll('.tnode').forEach(function (el) {
      el.onclick = function () { select(el.dataset.model); };
    });
  }

  function loadWhere() {
    var model = S.selected || (S.roots[0] && S.roots[0].model);
    if (!model) { $('content').innerHTML = '<div class="empty">Выберите объект</div>'; return; }
    crumb('Где применяется · ' + model);
    var f = filters({ model: model, direction: 'up' });
    api('/api/plm/parents?' + qs(f)).then(function (d) {
      var items = d.items || [];
      if (!items.length) { $('content').innerHTML = '<div class="empty">Вверх связей нет</div>'; return; }
      $('content').innerHTML = '<div class="tree">' + items.map(function (n) {
        return '<div class="tnode" data-model="' + esc(n.model) + '"><span class="tw">↑</span>' +
          '<span class="tv">' + esc(n.designation || n.model) + '</span>' +
          '<span class="tm">' + esc(n.name || '') + '</span><span class="badge">' + esc(n.kind || '') + '</span></div>';
      }).join('') + '</div>';
      $('content').querySelectorAll('.tnode').forEach(function (el) { el.onclick = function () { select(el.dataset.model); }; });
      setState('родителей: <b>' + items.length + '</b>');
    }).catch(function (e) { $('content').innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
  }

  function loadBom() {
    var model = S.selected || (S.roots[0] && S.roots[0].model);
    if (!model) { $('content').innerHTML = '<div class="empty">Выберите верхнюю сборку</div>'; return; }
    S.selected = model;
    crumb('Сводный BOM · ' + model);
    var f = filters({ model: model, depth: parseInt($('f-depth').value, 10) });
    api('/api/plm/bom/consolidated?' + qs(f)).then(function (d) {
      if (!d.items || !d.items.length) { $('content').innerHTML = '<div class="empty">Состав пуст</div>'; return; }
      var rows = d.items.map(function (i) {
        return '<tr><td>' + esc(i.designation || i.model) + '</td><td>' + esc(i.name || '') + '</td>' +
          '<td>' + esc(i.rev || '') + '</td><td>' + esc(i.material || '') + '</td>' +
          '<td>' + (i.qty || 0) + '</td><td>' + (i.lvl || 0) + '</td><td>' + esc(i.kind || '') + '</td></tr>';
      }).join('');
      $('content').innerHTML = '<div class="btnrow" style="margin:0 0 10px"><button class="btn primary" id="bom-csv">Экспорт CSV</button>' +
        '<button class="btn" id="bom-html">Экспорт HTML</button>' +
        '<select id="bom-export-fmt" style="background:var(--bg3);color:var(--fg);border:1px solid var(--line);border-radius:7px;padding:5px;font-size:12px">' +
        '<option value="canonical_json">Canonical JSON</option><option value="canonical_xml">Canonical XML</option>' +
        '<option value="canonical_csv">BOM CSV</option><option value="3dxml">3DXML</option></select>' +
        '<button class="btn" id="bom-export">Экспорт пакета</button>' +
        '<span class="badge">позиций ' + d.total + ' · qty ' + d.qty_sum + '</span></div>' +
        '<div class="tablewrap"><table><thead><tr><th>Обозначение</th><th>Наименование</th><th>Рев</th><th>Материал</th><th>Кол-во</th><th>Ур.</th><th>Тип</th></tr></thead><tbody>' + rows + '</tbody></table></div>';
      $('bom-csv').onclick = function () { downloadBom(model, 'csv'); };
      $('bom-html').onclick = function () { downloadBom(model, 'html'); };
      $('bom-export').onclick = function () { downloadPackage(model, $('bom-export-fmt').value); };
      setState('BOM: <b>' + d.total + '</b> позиций');
    }).catch(function (e) { $('content').innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
  }
  function downloadBom(model, fmt) {
    var f = filters({ model: model, depth: parseInt($('f-depth').value, 10), format: fmt });
    fetch('/api/plm/bom/consolidated?' + qs(f), { headers: { 'X-Token': TK } })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.blob(); })
      .then(function (b) {
        var a = document.createElement('a');
        a.href = URL.createObjectURL(b);
        a.download = 'bom_' + model + '.' + (fmt === 'csv' ? 'csv' : 'html');
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
      }).catch(function (e) { toast('экспорт: ' + e.message); });
  }

  function downloadPackage(model, fmt) {
    var url = '/api/plm/exchange/export?model=' + encodeURIComponent(model) + '&format=' + encodeURIComponent(fmt);
    fetch(url, { headers: { 'X-Token': TK } })
      .then(function (r) {
        if (!r.ok) return r.text().then(function (t) { throw new Error(t || ('HTTP ' + r.status)); });
        var cd = r.headers.get('Content-Disposition') || '';
        var m = /filename="([^"]+)"/.exec(cd);
        return r.blob().then(function (b) { return { b: b, name: m ? m[1] : ('PLM_' + model + '_' + fmt) }; });
      })
      .then(function (x) {
        var a = document.createElement('a');
        a.href = URL.createObjectURL(x.b); a.download = x.name;
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
        toast('пакет ' + fmt + ' скачан');
      }).catch(function (e) { toast('экспорт пакета: ' + e.message); });
  }

  function legendHtml() {
    var h = '<span>цвет = канал · штрих = статус</span>';
    Object.keys(CHANNEL_COLORS).forEach(function (k) {
      h += '<span data-ch="' + k + '"><i style="border-color:' + CHANNEL_COLORS[k] + '"></i>' + k + '</span>';
    });
    h += '<span data-ch="other"><i style="border-color:' + OTHER_COLOR + '"></i>прочее</span>';
    Object.keys(STATUS_STYLE).forEach(function (s) {
      var st = STATUS_STYLE[s];
      h += '<span data-st="' + s + '"><i style="border-color:#8b98a9;border-top-style:' + st.line +
        ';border-top-width:' + (st.wide ? '5px' : '3px') + '"></i>' + s + '</span>';
    });
    return h;
  }
  function loadGraph() {
    var model = S.selected || (S.roots[0] && S.roots[0].model);
    if (!model) { $('content').innerHTML = '<div class="empty">Выберите верхнюю сборку</div>'; return; }
    S.selected = model;
    crumb('Граф · ' + model);
    $('legend').classList.remove('hidden');
    $('legend').innerHTML = legendHtml();
    var f = filters({ model: model, direction: 'down' });
    api('/api/plm/children?' + qs(f)).then(function (d) {
      renderGraph(d, model);
    }).catch(function (e) { $('content').innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
  }
  function renderGraph(d, rootModel) {
    var nodes = {}; (d.items || []).forEach(function (n) { nodes[n.model.toUpperCase()] = n; });
    var rk = rootModel.toUpperCase();
    if (!nodes[rk]) nodes[rk] = { model: rootModel, designation: rootModel, name: '', kind: 'ASM', n_down: (d.edges || []).length, n_up: 0, has_media: false };
    var edges = d.edges || [];
    var levels = {}; levels[rootModel.toUpperCase()] = 0;
    var adj = {};
    edges.forEach(function (e) {
      var a = (e.from || '').toUpperCase(), b = (e.to || '').toUpperCase();
      if (!a || !b) return;
      (adj[a] = adj[a] || []).push({ b: b, e: e });
    });
    var q = [rootModel.toUpperCase()], seen = {};
    while (q.length) {
      var cur = q.shift(); if (seen[cur]) continue; seen[cur] = 1;
      (adj[cur] || []).forEach(function (x) { if (!(x.b in levels)) levels[x.b] = (levels[cur] || 0) + 1; q.push(x.b); });
    }
    var byLevel = {};
    Object.keys(nodes).forEach(function (k) { var l = levels[k] || 0; (byLevel[l] = byLevel[l] || []).push(k); });
    var W = 1200, H = Math.max(460, (Object.keys(nodes).length > 12 ? 700 : 500));
    var pos = {};
    Object.keys(byLevel).forEach(function (l) {
      byLevel[l].forEach(function (k, i) {
        pos[k] = { x: 90 + (+l * 210), y: 60 + i * 54 };
      });
    });
    var mkIds = {};
    Object.keys(CHANNEL_COLORS).forEach(function (k) { mkIds[k] = CHANNEL_COLORS[k]; });
    mkIds.other = OTHER_COLOR;
    var defs = '';
    Object.keys(mkIds).forEach(function (k) {
      defs += '<marker id="ar-' + k + '" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="' + mkIds[k] + '"/></marker>';
    });
    var svg = '<svg class="graph" viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="xMidYMin meet"><defs>' + defs + '</defs>';
    edges.forEach(function (e) {
      var a = pos[(e.from || '').toUpperCase()], b = pos[(e.to || '').toUpperCase()];
      if (!a || !b) return;
      var ch = CHANNEL_COLORS[e.channel] ? e.channel : 'other';
      var st = STATUS_STYLE[e.status] || STATUS_STYLE.unverified;
      var x1 = a.x + 96, y1 = a.y, x2 = b.x - 80, y2 = b.y;
      var dx = Math.min(34, Math.max(12, Math.abs(x2 - x1) / 2));
      var d = x2 > x1 ?
        'M' + x1 + ',' + y1 + ' C' + (x1 + dx) + ',' + y1 + ' ' + (x2 - dx) + ',' + y2 + ' ' + x2 + ',' + y2 :
        'M' + x1 + ',' + y1 + ' C' + (x1 + dx) + ',' + (Math.min(y1, y2) - 45) + ' ' + (x2 - dx) + ',' + (Math.min(y1, y2) - 45) + ' ' + x2 + ',' + y2;
      svg += '<path class="edge" data-channel="' + esc(ch) + '" data-status="' + esc(e.status || 'unverified') + '" d="' + d + '" fill="none" stroke="' + mkIds[ch] + '" stroke-width="' + (Math.min(4, 1 + Math.log((e.qty || 1) + 1)) + (st.wide || 0)).toFixed(2) + '"' + (st.dash ? ' stroke-dasharray="' + st.dash + '"' : '') + ' marker-end="url(#ar-' + ch + ')" opacity=".85"><title>' + esc((e.channel || 'прочее') + ' · ' + (e.status || 'unverified') + ' · qty ' + (e.qty || 1)) + '</title></path>';
    });
    Object.keys(nodes).forEach(function (k) {
      var n = nodes[k], p = pos[k] || { x: 80, y: 60 };
      svg += '<g><rect x="' + (p.x - 80) + '" y="' + (p.y - 18) + '" width="176" height="36" rx="7" fill="#1b2430" stroke="' + (k === rootModel.toUpperCase() ? '#4da3ff' : '#263041') + '"/>' +
        '<text x="' + (p.x - 72) + '" y="' + (p.y - 3) + '" fill="#e6edf3" font-size="11">' + esc((n.designation || n.model || '').slice(0, 26)) + '</text>' +
        '<text x="' + (p.x - 72) + '" y="' + (p.y + 10) + '" fill="#8b98a9" font-size="9.5">' + esc((n.kind || '') + ' · детей ' + (n.n_down || 0)) + '</text></g>';
    });
    svg += '</svg>';
    $('content').innerHTML = svg;
    $('content').querySelectorAll('text').forEach(function () { });
  }

  function loadAdmin() {
    crumb('Админ · локальная база PLM');
    api('/api/plm/scan/status').then(function (d) {
      var c = d.counts || {};
      $('content').innerHTML = '<div class="admin"><div class="panel"><h3>Состояние базы</h3>' +
        '<dl class="kv"><dt>База</dt><dd class="mono" style="font-size:11px">' + esc(d.db) + '</dd>' +
        '<dt>Файл</dt><dd>' + (d.db_exists ? 'есть' : 'нет') + ' · ' + (d.db_size || 0) + ' Б</dd>' +
        '<dt>Скан</dt><dd>' + (d.scan_running ? 'идёт' : 'свободен') + '</dd>' +
        '<dt>Worker</dt><dd>' + (d.worker_running ? 'идёт' : 'свободен') + '</dd>' +
        '<dt>Snapshots</dt><dd>' + (c.snapshots || 0) + '</dd>' +
        '<dt>Узлы / рёбра</dt><dd>' + (c.graph_nodes || 0) + ' / ' + (c.graph_edges || 0) + '</dd>' +
        '<dt>Media BLOB</dt><dd>' + (c.media_blob || 0) + '</dd></dl>' +
        '<div class="btnrow"><button class="btn" id="adm-diag">Диагностика worker</button>' +
        '<button class="btn" id="adm-worker">Worker (A1/A2/B, apply)</button></div>' +
        // Этап 2: поле с сохранёнными корнями вместо промпта с дефолтом; корни — из scan_status.root_folders.
        '<input id="adm-roots" class="mono" style="width:100%;font-size:11px" value="' +
        esc((d.root_folders || []).join('; ')) + '" placeholder="папки из настроек, через ;">' +
        '<div class="btnrow"><button class="btn" id="adm-scan">Скан по сохранённым папкам (apply)</button></div>' +
        '<pre id="adm-out">—</pre></div>' +
        '<div class="panel"><h3>Правила безопасности</h3>' +
        // Этап 2: формулировка сверена с _safe_roots (V266: гейтов дисков нет, UNC — отбраковывается).
        '<p class="badge warn">Чтение Z:\\ — только с разрешения владельца · запись — только в локальную базу · UNC запрещён</p>' +
         '<p style="color:var(--muted);font-size:12px">Сканируется ровно то, что в «Папках сканирования», пропускается только исключение; UNC отбраковывается. Чтение — mode=ro. Запись — worker/scan с apply=true, в локальную базу.</p>' +
         '<pre>' + esc(JSON.stringify(d.scan || {}, null, 2)) + '</pre></div>' +
         // V252: блок «Обновление системы» — сверка версии и sha256 по version.json,
         // автобэкап перед заменой, пост-проверка с автооткатом (plm_updater).
         '<div class="panel"><h3>Обновление системы</h3>' +
         '<dl class="kv"><dt>Версия узла</dt><dd id="upd-ver">—</dd>' +
         '<dt>Манифест источника</dt><dd id="upd-src">—</dd></dl>' +
         '<div class="btnrow"><button class="btn" id="adm-upd-check">Проверить (sha256)</button>' +
         '<button class="btn primary" id="adm-upd-apply">Обновить (apply)</button></div>' +
         '<pre id="upd-out">—</pre></div></div>';
      $('adm-diag').onclick = function () {
        api('/api/plm/worker/diagnose').then(function (x) { $('adm-out').textContent = JSON.stringify(x.data, null, 2); })
          .catch(function (e) { $('adm-out').textContent = 'ошибка: ' + e.message; });
      };
      $('adm-worker').onclick = function () {
        if (!confirm('Запустить db_worker с apply=true на локальной базе?')) return;
        api('/api/plm/worker/run', { method: 'POST', body: { apply: true } })
          .then(function (x) { $('adm-out').textContent = x.msg || 'запущено'; })
          .catch(function (e) { $('adm-out').textContent = 'ошибка: ' + e.message; });
      };
      $('adm-scan').onclick = function () {
        var roots = ($('adm-roots').value || '').split(';').map(function (s) { return s.trim(); }).filter(Boolean);
        if (!roots.length) { $('adm-out').textContent = 'нет папок — заполните поле «Папки сканирования»'; return; }
        api('/api/plm/scan/start', { method: 'POST', body: { apply: true, roots: roots } })
          .then(function (x) { $('adm-out').textContent = x.msg || 'запущено'; })
          .catch(function (e) { $('adm-out').textContent = 'ошибка: ' + e.message; });
      };
      function updStatus(note) {
        api('/api/plm/system/update/status').then(function (u) {
          if (!u.ok) { $('upd-out').textContent = 'ошибка: ' + u.error; return; }
          $('upd-ver').textContent = (u.target_version || '?') + ' · цель: ' + (u.target || '');
          $('upd-src').textContent = u.source_version + ' · изменено ' + (u.changed || []).length +
            ' / ' + u.total + ' · к удалению ' + (u.remove || []).length;
          $('upd-out').textContent = (u.changed || []).map(function (e) {
            return e.action + ' ' + e.file;
          }).join('\n') || 'файлы совпадают';
          if (note) toast(note);
        }).catch(function (e) { $('upd-out').textContent = 'ошибка: ' + e.message; });
      }
      updStatus('');
      $('adm-upd-check').onclick = function () { updStatus('проверено'); };
      $('adm-upd-apply').onclick = function () {
        if (!confirm('Обновить узел по манифесту (apply=true, автобэкап перед заменой)?')) return;
        api('/api/plm/system/update', { method: 'POST', body: { apply: true, note: 'UI' } })
          .then(function (x) { $('upd-out').textContent = (x.steps || []).join('\n') || '—'; toast(x.ok ? 'обновлено' : 'ошибка: ' + x.error); })
          .catch(function (e) { $('upd-out').textContent = 'ошибка: ' + e.message; });
      };
    }).catch(function (e) { $('content').innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
  }

  function loadPackages() {
    crumb('Пакеты обмена · exchange.db (L0–L1)');
    api('/api/plm/exchange/packages').then(function (d) {
      var rows = (d.items || []).map(function (p) {
        return '<tr data-pkg="' + p.id + '" style="cursor:pointer"><td>' + p.id + '</td><td>' + esc(p.format) + '</td>' +
          '<td class="mono" style="font-size:11px;max-width:280px;overflow:hidden;text-overflow:ellipsis">' + esc(p.file) + '</td>' +
          '<td>' + p.item_count + '</td><td>' + esc(p.sha_status) + '</td><td>' + esc(p.status) + '</td><td>' + esc(p.created) + '</td></tr>';
      }).join('');
      $('content').innerHTML = '<div class="panel" style="margin-bottom:12px"><h3>Импорт пакета</h3>' +
        '<div class="cmp-controls"><input id="pkg-file" placeholder="D:\\...\\PLM_00080-00_canonical_json.json" style="flex:1;min-width:360px">' +
        '<select id="pkg-format"><option value="auto">auto</option><option value="canonical_json">canonical_json</option>' +
        '<option value="canonical_xml">canonical_xml</option><option value="3dxml">3dxml</option></select>' +
        '<button class="btn" id="pkg-dry">Пробный импорт</button>' +
        '<button class="btn primary" id="pkg-apply">Импорт (apply)</button></div>' +
        '<div id="pkg-report" class="empty" style="text-align:left">Отчёт появится здесь</div></div>' +
        '<h3>Пакеты в exchange.db (' + (d.total || 0) + ')</h3>' +
        '<div class="tablewrap"><table><thead><tr><th>ID</th><th>Формат</th><th>Файл</th><th>Позиций</th><th>SHA</th><th>Статус</th><th>Создан</th></tr></thead>' +
        '<tbody>' + (rows || '<tr><td colspan="7" class="empty">пакетов нет</td></tr>') + '</tbody></table></div>';
      $('pkg-dry').onclick = function () { pkgImport(false); };
      $('pkg-apply').onclick = function () {
        if (!confirm('Записать пакет в exchange.db (ядро plm_reader не меняется)?')) return;
        pkgImport(true);
      };
      document.querySelectorAll('[data-pkg]').forEach(function (tr) {
        tr.onclick = function () { pkgShow(tr.dataset.pkg); };
      });
    }).catch(function (e) { $('content').innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
  }
  function pkgImport(apply) {
    var body = { file: $('pkg-file').value.trim(), format: $('pkg-format').value, apply: apply };
    if (!body.file) { toast('укажите путь к файлу'); return; }
    $('pkg-report').textContent = 'импорт…';
    api('/api/plm/exchange/import', { method: 'POST', body: body }).then(function (d) {
      $('pkg-report').innerHTML = '<pre style="white-space:pre-wrap;font-size:11.5px">' + esc(JSON.stringify(d, null, 2)) + '</pre>';
      if (apply) loadPackages();
      else toast('dry-run готов: matched ' + d.matched + ' / ' + d.items);
    }).catch(function (e) { $('pkg-report').textContent = 'ошибка: ' + e.message; });
  }
  function pkgShow(id) {
    api('/api/plm/exchange/package/' + id).then(function (d) {
      var items = (d.items || []).map(function (i) {
        return '<tr><td>' + esc(i.external_id) + '</td><td>' + esc(i.designation) + '</td><td>' + (i.qty || 0) + '</td><td>' + (i.level || 0) + '</td></tr>';
      }).join('');
      var maps = (d.map || []).map(function (m) {
        return '<tr><td>' + esc(m.external_id) + '</td><td>' + esc(m.core_model || '—') + '</td><td>' + esc(m.confidence) + '</td></tr>';
      }).join('');
      $('content').innerHTML = '<div class="panel"><h3>Пакет #' + id + ' · ' + esc(d.package.format) + '</h3>' +
        '<p class="mono" style="font-size:11px">' + esc(d.package.file) + '</p>' +
        '<p>items ' + (d.items || []).length + ' · occurrences ' + (d.occurrences || []).length + ' · ' + esc(d.package.status) + '</p>' +
        '<div class="tablewrap"><table><thead><tr><th>External</th><th>Designation</th><th>Qty</th><th>Lvl</th></tr></thead><tbody>' + items + '</tbody></table></div>' +
        '<h3 style="margin-top:10px">Маппинг</h3><div class="tablewrap"><table><thead><tr><th>External</th><th>Core model</th><th>Confidence</th></tr></thead><tbody>' + maps + '</tbody></table></div></div>';
    }).catch(function (e) { toast('пакет: ' + e.message); });
  }

  function loadSchedule() {
    crumb('Планировщик PLM · суточное расписание');
    api('/api/plm/schedule').then(function (d) {
      var tasks = d.tasks || [];
      var checks = tasks.map(function (t) {
        return '<label style="display:inline-flex;gap:4px;margin-right:10px;font-size:12px"><input type="checkbox" class="sch-task" value="' + esc(t) + '">' + esc(t) + '</label>';
      }).join('');
      var rows = (d.items || []).map(function (it) {
        return '<tr><td>' + esc(it.id) + '</td><td>' + esc(it.time) + '</td><td>' + esc((it.tasks || []).join(', ')) + '</td>' +
          '<td>' + esc(it.last_run || '—') + '</td><td>' + esc(it.last_status || '—') + '</td>' +
          '<td><button class="btn sm" data-sch-run="' + esc(it.id) + '">Запустить</button> ' +
          '<button class="btn sm ghost" data-sch-del="' + esc(it.id) + '">Удалить</button></td></tr>';
      }).join('');
      $('content').innerHTML = '<div class="panel" style="margin-bottom:12px"><h3>Добавить действие</h3>' +
        '<div class="cmp-controls"><input id="sch-time" type="time" value="03:00">' + checks +
        '<button class="btn primary" id="sch-save">Сохранить</button></div>' +
        '<div class="sub">Только локальная БД; Z:/UNC не адресуется. Задания выполняются один раз в сутки.</div></div>' +
        '<h3>Расписание на сутки (' + (d.items || []).length + ')</h3>' +
        '<div class="tablewrap"><table><thead><tr><th>ID</th><th>Время</th><th>Задачи</th><th>Последний запуск</th><th>Статус</th><th></th></tr></thead>' +
        '<tbody>' + (rows || '<tr><td colspan="6" class="empty">расписание пусто</td></tr>') + '</tbody></table></div>';
      $('sch-save').onclick = function () {
        var ts = Array.prototype.slice.call(document.querySelectorAll('.sch-task:checked')).map(function (x) { return x.value; });
        if (!ts.length) { toast('выберите задачи'); return; }
        api('/api/plm/schedule', { method: 'POST', body: { time: $('sch-time').value, tasks: ts } })
          .then(function () { loadSchedule(); toast('действие добавлено'); })
          .catch(function (e) { toast('расписание: ' + e.message); });
      };
      document.querySelectorAll('[data-sch-run]').forEach(function (b) {
        b.onclick = function () {
          if (!confirm('Запустить задание ' + b.dataset.schRun + ' сейчас?')) return;
          api('/api/plm/schedule/' + encodeURIComponent(b.dataset.schRun) + '/run',
            { method: 'POST', body: { apply: true } })
            .then(function (x) { toast('запущено: ' + (x.status || '')); loadSchedule(); })
            .catch(function (e) { toast('запуск: ' + e.message); });
        };
      });
      document.querySelectorAll('[data-sch-del]').forEach(function (b) {
        b.onclick = function () {
          api('/api/plm/schedule/' + encodeURIComponent(b.dataset.schDel), { method: 'DELETE' })
            .then(function () { loadSchedule(); toast('удалено'); })
            .catch(function (e) { toast('удаление: ' + e.message); });
        };
      });
    }).catch(function (e) { $('content').innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
  }

  function loadRules() {
    crumb('Конструктор правил IF…THEN · движок rules_engine');
    api('/api/plm/rules').then(function (d) {
      var opOpt = (d.ops || []).map(function (o) { return '<option>' + esc(o) + '</option>'; }).join('');
      var ctOpt = (d.criteria_types || []).map(function (t) { return '<option>' + esc(t) + '</option>'; }).join('');
      var rows = (d.rules || []).map(function (r, i) {
        return '<tr><td>' + (i + 1) + '</td><td>' + esc(r.id) + '</td><td>' + esc(r.label || '—') + '</td>' +
          '<td>' + esc(r.logic || 'and') + '</td><td>' + ((r.criteria || []).length) + '</td>' +
          '<td>' + esc(((r.action || {}).value) || '—') + '</td>' +
          '<td>' + (r.enabled === false ? 'выкл' : 'вкл') + '</td>' +
          '<td><button class="btn sm" data-rule-up="' + esc(r.id) + '">↑</button> ' +
          '<button class="btn sm" data-rule-down="' + esc(r.id) + '">↓</button></td></tr>';
      }).join('');
      var CR = [];
      function curRule() {
        return { id: $('r-id').value.trim(), label: $('r-label').value.trim(),
          logic: $('r-logic').value, target: { kind: $('r-tkind').value, name: $('r-tname').value.trim() },
          criteria: CR, action: { type: 'report', value: $('r-action').value.trim() },
          enabled: true, notes: $('r-notes').value.trim() };
      }
      function criteriaList() {
        return CR.map(function (c, i) {
          return '<span class="chip">' + esc(c.type) + ' ' + esc(c.op) + ' "' + esc(c.value) + '"' +
            ' <button class="mini" data-cd="' + i + '">✕</button></span>';
        }).join(' ') || '<span class="hint">критериев пока нет</span>';
      }
      $('content').innerHTML = '<div class="panel"><h3>Новое правило</h3>' +
        '<div class="cmp-controls"><input id="r-id" placeholder="id (лат.)" style="width:140px">' +
        '<input id="r-label" placeholder="название" style="width:220px"></div>' +
        '<div class="cmp-controls"><select id="r-logic"><option>and</option><option>or</option></select>' +
        '<select id="r-tkind">' + ctOpt + '</select><input id="r-tname" placeholder="цель (имя, * = любой)" style="width:160px">' +
        '<input id="r-action" placeholder="THEN: что применить" style="width:220px">' +
        '<input id="r-notes" placeholder="заметка" style="width:160px"></div>' +
        '<div class="cmp-controls"><select id="r-ct">' + ctOpt + '</select><select id="r-op">' + opOpt + '</select>' +
        '<input id="r-val" placeholder="значение критерия" style="width:220px">' +
        '<button class="btn" id="r-addcrit">добавить критерий</button></div>' +
        '<div id="r-crits" style="margin:8px 0">' + criteriaList() + '</div>' +
        '<pre id="r-preview" class="mono">IF … THEN … END_IF</pre>' +
        '<div class="cmp-controls"><input id="r-model" placeholder="модель для прогона (код изделия)" style="width:220px">' +
        '<button class="btn" id="r-run">Прогон на модели (facts.collect)</button>' +
        '<button class="btn primary" id="r-save">Сохранить (apply)</button></div>' +
        '<div class="sub">Сохранение — только по apply=true; файл: ' + esc(d.file || '') + '</div></div>' +
        '<h3>Правила (' + (d.rules || []).length + ', включено ' + ((d.stats || {}).enabled || 0) + ')</h3>' +
        '<div class="tablewrap"><table><thead><tr><th>#</th><th>ID</th><th>Название</th><th>Логика</th><th>Крит.</th><th>THEN</th><th>Сост.</th><th></th></tr></thead>' +
        '<tbody>' + (rows || '<tr><td colspan="8" class="empty">правил нет</td></tr>') + '</tbody></table></div>';
      function preview() {
        api('/api/plm/rules/preview', { method: 'POST', body: { rule: curRule() } })
          .then(function (x) {
            $('r-preview').textContent = x.text || '';
            if ((x.errors || []).length) toast('валидация: ' + x.errors.join('; '));
          })
          .catch(function (e) { toast('предпросмотр: ' + e.message); });
      }
      ['r-id', 'r-label', 'r-logic', 'r-tkind', 'r-tname', 'r-action', 'r-notes'].forEach(function (id) {
        $(id).addEventListener('change', preview);
      });
      $('r-addcrit').onclick = function () {
        if (! $('r-val').value.trim()) { toast('нужно значение критерия'); return; }
        CR.push({ type: $('r-ct').value, op: $('r-op').value, value: $('r-val').value.trim() });
        $('r-crits').innerHTML = criteriaList(); wireCrits(); preview();
      };
      function wireCrits() {
        document.querySelectorAll('[data-cd]').forEach(function (b) {
          b.onclick = function () { CR.splice(parseInt(b.dataset.cd, 10), 1); $('r-crits').innerHTML = criteriaList(); preview(); };
        });
      }
      wireCrits(); preview();
      $('r-save').onclick = function () {
        var r = curRule();
        if (!r.id || !r.label) { toast('нужны id и label'); return; }
        if (!CR.length) { toast('нужен хотя бы 1 критерий'); return; }
        if (!confirm('Сохранить правило «' + r.id + '» в файл правил (apply=true)?')) return;
        api('/api/plm/rules', { method: 'POST', body: { rule: r, apply: true } })
          .then(function (x) { toast('сохранено: ' + x.saved); loadRules(); })
          .catch(function (e) { toast('сохранение: ' + e.message); });
      };
      $('r-run').onclick = function () {
        var r = curRule();
        if (!CR.length) { toast('нужен хотя бы 1 критерий'); return; }
        api('/api/plm/rules/run', { method: 'POST', body: { rule: r, model: $('r-model').value.trim() } })
          .then(function (x) {
            var h = (x.hits || []).map(function (hit) {
              return '<tr><td>' + esc(hit.object) + '</td><td>' + esc(hit.detail.join('; ')) + '</td></tr>';
            }).join('');
            $('content').insertAdjacentHTML('beforeend', '<div class="panel"><h3>Прогон: совпадений ' + x.matched + ' из фактов ' + ((x.facts || {}).facts || 0) + '</h3>' +
              '<div class="tablewrap"><table><thead><tr><th>Объект</th><th>Причина</th></tr></thead><tbody>' +
              (h || '<tr><td colspan="2" class="empty">совпадений нет</td></tr>') + '</tbody></table></div></div>');
          })
          .catch(function (e) { toast('прогон: ' + e.message); });
      };
      document.querySelectorAll('[data-rule-up],[data-rule-down]').forEach(function (b) {
        b.onclick = function () {
          var delta = b.dataset.ruleUp ? -1 : 1;
          api('/api/plm/rules/move', { method: 'POST', body: { id: b.dataset.ruleUp || b.dataset.ruleDown, delta: delta, apply: true } })
            .then(function () { loadRules(); })
            .catch(function (e) { toast('сортировка: ' + e.message); });
        };
      });
    }).catch(function (e) { $('content').innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
  }

  function loadAnalogs() {
    crumb('Поисковик конструктивных аналогов · контур 1 структурный + контур 2 семантический');
    $('content').innerHTML = '<div class="panel"><h3>Аналог по структуре (features · dim_all · mass_props · materials · snapshots · links)</h3>' +
      '<div class="cmp-controls"><input id="an-model" value="' + esc(S.selected || '') + '" placeholder="модель (код изделия)" style="width:220px">' +
      '<input id="an-top" type="number" value="10" min="1" max="50" style="width:70px">' +
      '<button class="btn primary" id="an-go">Найти</button>' +
      '<a class="btn" id="an-csv" href="#">Экспорт CSV</a></div>' +
      '<div class="sub">Контур 1 — признаки из БД (read-only); CSV — скачивание результата. ' +
      'Процент = Σ(вес·сходство)/Σ(вес) по 6 живым факторам; карточка показывает вклад каждого ' +
      'фактора и сколько факторов участвовало (при 1 факторе — затухание ×0.5).</div></div>' +
      '<div class="panel"><h3>Контур 2 — семантика (similar_tools.find_similar)</h3>' +
      '<div class="cmp-controls"><input id="an-q" placeholder="запрос для эмбеддинга" style="width:300px">' +
      '<button class="btn" id="an-sem">Похожие по смыслу</button></div></div>' +
      '<div id="an-out"></div>';
    $('content').insertAdjacentHTML('beforeend', '<div class="panel"><h3>Индекс структурных подписей (V235)</h3>' +
      '<div class="cmp-controls"><button class="btn primary" id="an-idx">Пересчитать индекс</button>' +
      '<button class="btn" id="an-idxstop">Стоп</button>' +
      '<span id="an-idxstatus">—</span></div>' +
      '<div class="sub">Воркер считает подписи по базе порциями; Контур 1 читает готовый индекс, без индекса — прямой SQL.</div></div>');
    var idxTimer = null;
    function idxPoll() {
      if (!$('an-idxstatus')) { return; }   // витрина перерисована — осиротевший таймер снимается
      if (idxTimer) { clearTimeout(idxTimer); idxTimer = null; }
      api('/api/plm/analog/index/status').then(function (d) {
        var badge = { running: 'идёт', stopping: 'остановка', done: 'готово',
                      stopped: 'остановлено', error: 'ошибка', idle: 'свободно' }[d.status] || d.status;
        var cnt = d.counts || {};
        var pr = (d.progress ? ' · ' + esc(d.progress) : '') +
                 ' · подписей ' + (cnt.sig_rows == null ? '—' : cnt.sig_rows) +
                 ' из ' + (cnt.models_total == null ? '—' : cnt.models_total) +
                 ' · масса ' + (cnt.mass_rows == null ? '—' : cnt.mass_rows);
        if (d.status === 'error' && d.error) {
          $('an-idxstatus').innerHTML = '<b style="color:var(--warn)">ошибка: ' + esc(d.error) + '</b>';
        } else {
          $('an-idxstatus').innerHTML = '<b>' + esc(badge) + '</b>' + pr;
        }
        if (d.running || d.status === 'running' || d.status === 'stopping') {
          idxTimer = setTimeout(idxPoll, 1200);
        }
      }).catch(function (e) {
        $('an-idxstatus').innerHTML = '<b style="color:var(--warn)">' + esc(e.message || 'статус недоступен') + '</b>';
      });
    }
    $('an-idx').onclick = function () {
      api('/api/plm/analog/index/start', { method: 'POST', body: { apply: true } })
        .then(function (d) {
          toast(d.ok ? 'индекс запущен' : (d.error || 'не удалось'));
          idxPoll();
        })
        .catch(function (e) { toast('индекс: ' + e.message); });
    };
    $('an-idxstop').onclick = function () {
      api('/api/plm/analog/index/stop', { method: 'POST', body: {} })
        .then(function () { toast('остановка запрошена'); idxPoll(); })
        .catch(function (e) { toast(e.message); });
    };
    idxPoll();
    function ppath() {
      return '/api/plm/analog?model=' + encodeURIComponent($('an-model').value.trim()) + '&top=' + encodeURIComponent($('an-top').value || '10');
    }
    var FNAME = {features: 'признаки', dims: 'габариты', geo: 'форма', topo: 'топология',
                 mass: 'масса', materials: 'материал', links: 'связи'};
    function factorBars(r) {
      return '<div class="fbars">' + (r.factors || []).map(function (p) {
        var w = p.used ? Math.max(2, Math.min(100, Math.round(p.share))) : 0;
        return '<div class="fbar' + (p.used ? '' : ' off') + '">' +
          '<span class="fname">' + esc(FNAME[p.factor] || p.factor) + '</span>' +
          '<span class="ftrack"><span class="ffill" style="width:' + w + '%"></span></span>' +
          '<span class="fval">' + (p.used ? p.share + '%' : '0 %') + '</span>' +
          '<span class="fwhy">' + esc(p.reason || 'нет данных у обеих сторон') + '</span>' +
          '</div>';
      }).join('') + '</div>';
    }
    function renderStruct(d) {
      var live = (d.live && d.live.length) || 6;
      var cards = (d.results || []).map(function (r) {
        var warn = r.conf === 0.5 ? '<span class="badge warn">затухание ×0.5</span>' : '';
        return '<div class="tcard acard" data-model="' + esc(r.model) + '">' +
          '<div class="hd"><span class="nm" title="' + esc(r.model) + '">' + esc(r.model) + '</span>' +
          '<span class="pct">' + r.pct + '%</span></div>' +
          '<div class="meta"><span class="badge">факторов ' + (r.used || 0) + '/' + (r.live || live) + '</span>' +
          warn + '</div>' + factorBars(r) +
          '<div class="sub">' + esc(r.reason) + '</div></div>';
      }).join('');
      $('an-out').innerHTML = '<h3>Совпадения по базе · база ' + esc(d.model || '') +
        ' · разложение по факторам</h3>' +
        '<div class="cards anagrid">' + (cards || '<div class="empty">аналогов нет</div>') + '</div>';
      wireCards($('an-out'));
    }
    $('an-go').onclick = function () {
      api(ppath()).then(function (d) { renderStruct(d); $('an-csv').href = ppath() + '&format=csv'; })
        .catch(function (e) { toast('аналоги: ' + e.message); });
    };
    $('an-sem').onclick = function () {
      var u = '/api/plm/analog/semantic?model=' + encodeURIComponent($('an-model').value.trim()) +
        '&q=' + encodeURIComponent($('an-q').value.trim()) + '&top=' + encodeURIComponent($('an-top').value || '10');
      api(u).then(function (d) {
        var rows = (d.rows || []).map(function (r) {
          return '<tr><td>' + esc(r.name || '—') + '</td><td>' + esc(r.score == null ? '—' : r.score) + '</td><td>' + esc(r.path || '') + '</td></tr>';
        }).join('');
        $('an-out').insertAdjacentHTML('beforeend', '<h3>Семантика</h3><div class="tablewrap"><table><thead><tr><th>Модель</th><th>Сходство %</th><th>Путь</th></tr></thead>' +
          '<tbody>' + (rows || '<tr><td colspan="3" class="empty">нет данных</td></tr>') + '</tbody></table></div>');
      }).catch(function (e) { toast('семантика: ' + e.message); });
    };
  }

  function fetchLogs() {
    var layer = $('log-layer') ? $('log-layer').value : '';
    var errs = $('log-errors') ? $('log-errors').checked : false;
    var lim = ($('log-limit') && $('log-limit').value) || 300;
    var url = '/api/plm/logs?limit=' + encodeURIComponent(lim) +
      (layer ? '&layer=' + encodeURIComponent(layer) : '') + (errs ? '&errors_only=1' : '');
    api(url).then(function (d) {
      if ($('log-ret')) { $('log-ret').textContent = 'глубина хранения: ' + (d.retention_days || 7) + ' дн.'; }
      if ($('log-count')) { $('log-count').textContent = 'событий: ' + (d.count || 0) + (errs ? ' (только ошибки)' : ''); }
      var rows = d.rows || [];
      var wrap = $('log-table-wrap');
      if (!wrap) { return; }
      if (!rows.length) { wrap.innerHTML = '<div class="empty">журнал пуст по фильтру</div>'; return; }
      var head = '<tr><th>Время</th><th>Слой</th><th>Уровень</th><th>op</th><th>ms</th><th>ok</th><th>err_kind</th><th>detail</th><th>run_id</th></tr>';
      var body = rows.map(function (r) {
        var bad = (r.ok === false) || r.level === 'ERROR';
        return '<tr class="' + (bad ? 'err' : '') + '"><td class="mono">' + esc(r.ts || '') + '</td><td>' +
          esc(r.sublayer || r.layer || '') + '</td><td>' + esc(r.level || '') + '</td><td>' + esc(r.op || '') +
          '</td><td class="mono">' + esc(r.ms == null ? '' : r.ms) + '</td><td>' + (bad ? '✗' : '✓') + '</td><td>' +
          esc(r.err_kind || '') + '</td><td>' + esc(String(r.detail || '').slice(0, 160)) + '</td><td class="mono">' +
          esc(r.run_id || '') + '</td></tr>';
      }).join('');
      wrap.innerHTML = '<div style="overflow:auto;max-height:70vh"><table class="logtbl" style="width:100%;border-collapse:collapse">' +
        head + body + '</table></div>';
    }).catch(function (e) {
      var wrap = $('log-table-wrap');
      if (wrap) { wrap.innerHTML = '<div class="empty">ошибка: ' + esc(e.message) + '</div>'; }
    });
  }

  function loadLogs() {
    var layers = [['', 'все'], ['db', 'db'], ['scanner', 'scanner'], ['worker', 'worker'],
      ['bridge_api', 'bridge_api'], ['bridge_cli', 'bridge_cli'], ['bridge_http', 'bridge_http'],
      ['ui', 'ui'], ['scheduler', 'scheduler']];
    var opts = layers.map(function (p) { return '<option value="' + p[0] + '">' + p[1] + '</option>'; }).join('');
    $('content').innerHTML =
      '<div class="logs-panel">' +
      '<div class="logs-bar" style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:8px">' +
      '<label>Слой <select id="log-layer">' + opts + '</select></label>' +
      '<label><input type="checkbox" id="log-errors"> Только ошибки</label>' +
      '<label>Лимит <input id="log-limit" type="number" min="20" max="2000" value="300" style="width:84px"></label>' +
      '<button class="mini" id="log-refresh">Обновить</button>' +
      '<span class="sub" id="log-ret">глубина хранения: —</span>' +
      '<span class="spacer" style="flex:1"></span>' +
      '<span class="sub" id="log-count">—</span>' +
      '</div>' +
      '<div id="log-table-wrap" class="sub">загрузка журнала…</div></div>';
    $('log-refresh').onclick = fetchLogs;
    $('log-layer').onchange = fetchLogs;
    $('log-errors').onchange = fetchLogs;
    fetchLogs();
  }

  // V251: списки путей — ключи реестра, которые рисуются многострочным полем в блоке
  // «ПУТИ / СПЕЦИАЛЬНЫЕ» (одиночные пути — обычное поле с фактическим значением).
  // V266 (нога P17): единый ключ `folders` (политика `allowed_roots` снята бэкендом); подписи — только русский label.
  var ST_PATH_KEYS = ['folders', 'exclude', 'db_mirror', 'template_folders', 'service_models'];
  // Слово владельца 17.12.2026: редактируемые списки — заголовки блоков; сами значения только из реестра (d.entries).
  var ST_LIST_SECS = [
    ['folders', 'data-sec="ПАПКИ СКАНИРОВАНИЯ"', 'Папки сканирования'],
    ['exclude', 'data-sec="ПАПКИ ИСКЛЮЧЕНИЯ"', 'Папки исключения'],
    ['db_mirror', 'data-sec="ЗЕРКАЛО БАЗЫ"', 'Зеркало базы'],
    ['template_folders', 'data-sec="ПАПКИ ШАБЛОНОВ"', 'Папки шаблонов'],
    ['service_models', 'data-sec="СЛУЖЕБНЫЕ СТВОЛЫ"', 'Служебные стволы'],
  ];
  var ST_ORDER = ['ПУТИ', 'СКАН', 'РАСПИСАНИЕ', 'ПОКАЗ', 'СБОРКА', 'ПРЕВЬЮ', 'ПАРАМЕТРЫ', 'СТОЛБЦЫ', 'БАЗА', 'ЛОГ'];
  var ST_LIST_KEYS = ST_LIST_SECS.map(function (p) { return p[0]; });
  function stVal(v) {
    if (Array.isArray(v)) return v.join(', ');
    if (typeof v === 'boolean') return v ? 'да' : 'нет';
    return String(v == null ? '' : v);
  }
  function stField(e) {
    var cur = e.value;
    if (e.type === 'bool') {
      return '<input class="st-in st-check" type="checkbox"' + (cur ? ' checked' : '') + '>';
    }
    if (e.type === 'int') {
      return '<input class="st-in st-num" type="number" min="' + esc(e.lo) + '" max="' + esc(e.hi) +
        '" value="' + esc(cur) + '">';
    }
    if (e.type === 'choice') {
      var opts = (Array.isArray(e.lo) ? e.lo : []).map(function (o) {
        return '<option' + (o === cur ? ' selected' : '') + '>' + esc(o) + '</option>';
      }).join('');
      return '<select class="st-in">' + opts + '</select>';
    }
    var cls = ' st-wide' + (e.type === 'special' ? ' st-spec' : '');
    // V251: пути показываем ЦЕЛИКОМ (без троеточия): список папок — многострочное поле,
    // одиночный путь — поле с фактическим значением (effective_value), если в файле пусто.
    if (ST_PATH_KEYS.indexOf(e.key) >= 0) {
      var v = (Array.isArray(cur) && cur.length) ? cur.join('\n') : (e.effective_value || '');
      return '<textarea class="st-in st-path" rows="3" spellcheck="false">' + esc(v) + '</textarea>';
    }
    var show = (e.effective_value && e.effective_value !== stVal(cur)) ? e.effective_value : stVal(cur);
    return '<input class="st-in' + cls + '" type="text" value="' + esc(show) + '" title="' + esc(show) + '">';
  }
  function stInputValue(row) {
    var inp = row.querySelector('.st-in');
    var t = row.dataset.type;
    if (t === 'bool') return inp.checked;
    if (t === 'int') return parseInt(inp.value || '0', 10);
    if (t === 'list') {
      var items = row.querySelector('.st-items');
      if (items) return Array.prototype.map.call(items.querySelectorAll('.st-in'), function (i) { return String(i.value || '').trim(); }).filter(Boolean);
      return inp ? String(inp.value || '').split(/[,\n]/).map(function (x) { return x.trim(); }).filter(Boolean) : [];
    }
    return String(inp.value || '');
  }
  function filterSt() {
    var q = ($('st-search').value || '').trim().toLowerCase();
    var n = 0;
    document.querySelectorAll('.st-row').forEach(function (row) {
      var hit = !q || row.dataset.key.toLowerCase().indexOf(q) >= 0 ||
        row.querySelector('.st-lab').textContent.toLowerCase().indexOf(q) >= 0;
      row.classList.toggle('hidden', !hit);
      if (hit) n++;
    });
    document.querySelectorAll('.st-sec').forEach(function (sec) {
      sec.classList.toggle('hidden', !sec.querySelector('.st-row:not(.hidden)'));
      // V266 (нога P17): поиск не ломает аккордеон — секция с совпадениями раскрывается
      if (q && !sec.classList.contains('hidden')) { sec.classList.add('open'); stHideBody(sec, true); }
    });
    if ($('st-count')) $('st-count').textContent = 'строк: ' + n;
  }
  // V266 (нога P17): «папочка» — заголовок 📁/📂 с числом N; открыта ровно одна (родитель списка остаётся открытым).
  function stHead(name, n) {
    return '<h4 class="st-head" data-name="' + esc(name) + '">📁 ' + esc(name) + ' (' + n + ')</h4>';
  }
  function stHeadNum(sec) {
    if (!sec || !sec.dataset.name) return;
    var n = sec.querySelector(':scope > .st-body > .st-list') ? sec.querySelectorAll('.st-item').length
      : sec.querySelectorAll('.st-row').length;
    sec.dataset.n = n;
    var h = sec.querySelector('.st-head');
    if (h) h.textContent = (sec.classList.contains('open') ? '📂 ' : '📁 ') + sec.dataset.name + ' (' + n + ')';
  }
  function stHideBody(sec, open) {
    var b = sec.querySelector(':scope > .st-body');
    if (b) b.hidden = !open;
  }
  function stToggle(sec) {
    if (!sec) return;
    if (sec.classList.contains('open')) { sec.classList.remove('open'); stHeadNum(sec); stHideBody(sec, false); return; }
    var anc = [], p = sec.parentElement;
    while (p) { if (p.classList && p.classList.contains('st-sec')) anc.push(p); p = p.parentElement; }
    document.querySelectorAll('.st-sec.open').forEach(function (s) {
      if (s !== sec && anc.indexOf(s) < 0) { s.classList.remove('open'); stHeadNum(s); stHideBody(s, false); }
    });
    sec.classList.add('open');
    stHeadNum(sec);
    stHideBody(sec, true);
  }
  // Этап 2: папки для скана — тот же источник, что и блок ПУТИ (реестр `folders`).
  function savedScanRoots(d) {
    var saved = (d.entries || []).filter(function (e) { return e.key === 'folders'; })[0] || {};
    return Array.isArray(saved.value) ? saved.value.filter(function (x) { return String(x || '').trim(); }) : [];
  }
  // Строка списка (элемент значения ключа-массива) и блок-секция редактируемого списка.
  function stItem(x) {
    return '<div class="st-item"><input class="st-in st-path" type="text" value="' + esc(x) +
      '" title="' + esc(x) + '"><button class="mini st-del" type="button">удалить</button></div>';
  }
  function stListBlock(e, secAttr, secName) {
    var cur = Array.isArray(e.value) ? e.value : [];
     var html = '<div class="st-sec st-acc st-list-sec" ' + secAttr + ' data-name="' + esc(secName) +
      '" data-n="' + cur.length + '"><h4 class="st-head" data-name="' + esc(secName) + '">📁 ' + esc(secName) + ' (' + cur.length + ')</h4>' +
      '<div class="st-body"><div class="st-row st-list" data-key="' + esc(e.key) + '" data-type="list" data-sec="' + esc(secName) + '">' +
      '<div class="st-lab">' + esc(e.label) + '</div><div class="st-items">' + cur.map(stItem).join('') +
      '</div><button class="mini st-add" type="button">добавить</button></div></div></div>';
    return html;
  }
  function pathsBlock(d) {
    var a = d.scan_roots_actual || {};
    var roots = a.roots || [];
    var top = a.top_roots || [];
    var saved = (d.entries || []).filter(function (e) { return e.key === 'folders'; })[0] || {};
    var savedStr = Array.isArray(saved.value) ? saved.value.join(' · ') : stVal(saved.value);
    var n = 4 + roots.length + top.length;
    var html = '<div class="st-sec st-acc st-actual" data-sec="Фактические пути сканирования" data-name="Фактические пути сканирования" data-n="' + n + '">' +
      stHead('Фактические пути сканирования', n) + '<div class="st-body">';
    html += '<div class="st-row st-static" data-key="folders"><div class="st-lab">Папки сканирования — сохранённые: ' +
      esc(savedStr || stVal(saved.effective_value)) + '</div></div>';
    html += '<div class="st-row st-static" data-key="folders"><div class="st-lab">' +
      '<button class="mini" id="st-scan">СКАНИРОВАТЬ</button>' +
      '<span class="sub" id="st-scan-state">по папкам из настроек · apply=true · запись в локальную базу · UNC запрещён · Z: — только с разрешения владельца</span>' +
      '</div></div>';
    if (a.ok) {
      html += '<div class="st-row st-static" data-key="folders"><div class="st-lab">' +
        'путей в базе — <span class="st-eff">' + (a.rows || 0) + '</span> · дерево папок — <span class="st-eff">' + (a.folders_rows || 0) + '</span></div></div>';
      roots.forEach(function (r) {
        html += '<div class="st-row st-static" data-key="folders"><div class="st-lab">' +
          esc(r.root) + ' — <span class="st-eff">' + (r.rows || 0) + '</span></div></div>';
      });
      html += '<div class="st-row st-static" data-key="folders"><div class="st-lab">' +
        'по последнему скану — что реально лежит в базе ' +
        '<span class="st-def">(цифры меняются только после скана)</span></div></div>';
      top.forEach(function (t) {
        html += '<div class="st-row st-static" data-key="folders"><div class="st-lab">' +
          esc(t.root) + ' — <span class="st-eff">' + t.rows + '</span></div></div>';
      });
    } else {
      html += '<div class="st-row st-static" data-key="folders"><div class="st-lab">база: ' +
        esc(a.error || 'нет данных') + '</div></div>';
    }
    html += '</div></div>';
    return html;
  }
  // V267 (нога P25): блок «Обновление программы» — памятка, поле update_target,
  // отчёт. Сохранение поля — тем же POST /api/plm/settings (apply=true).
  function upBlock(d) {
    var e = (d.entries || []).filter(function (x) { return x.key === 'update_target'; })[0] || {};
    var v = String(e.value || '');
    return '<div class="st-sec st-acc up-sec" data-sec="ОБНОВЛЕНИЕ" data-name="Обновление программы (раскатка на шару)" data-n="1">' +
      '<h4 class="st-head">🔄 Обновление программы (раскатка на шару)</h4><div class="st-body">' +
      '<div class="st-row st-static up-memo" data-key="up-memo" data-type="text" data-sec="ОБНОВЛЕНИЕ"><div class="st-lab">' +
      'Что делает: сверяет файлы по SHA-256, сохраняет резервную копию старого кода, атомарно ' +
      'обновляет программу на шаре и подтягивает схему базы данных. Что останется нетронутым: ' +
      'ваши settings.json, база данных, история и превью</div></div>' +
      '<div class="st-row" data-key="update_target" data-type="text" data-sec="ОБНОВЛЕНИЕ"><div class="st-lab">Папка PLM на шаре (update_target)</div>' +
      '<input class="st-in st-path" type="text" value="' + esc(v) + '" title="' + esc(v) + '"></div>' +
      '<div class="st-row st-static up-actions" data-key="up-actions" data-type="text" data-sec="ОБНОВЛЕНИЕ"><div class="st-lab">' +
      '<button class="mini" id="up-save" type="button">сохранить в настройках</button> ' +
      '<button class="mini" id="up-check" type="button">Проверить версию</button> ' +
      '<button class="mini" id="up-apply" type="button">Обновить на шаре</button></div></div>' +
      '<div class="up-report st-note" id="up-report">отчёт — проверьте, затем подтвердите</div></div></div>';
  }
  function upWire() {
    var rep = $('up-report');
    if (!rep) return;
    function upTarget() {
      var inp = document.querySelector('.up-sec .st-row[data-key="update_target"] .st-in');
      return inp ? String(inp.value || '').trim() : '';
    }
    function upLine(s) { return '<div class="up-line">' + s + '</div>'; }
    function upRender(d) {
      var h = '';
      if (d && d.ok === false) h += upLine('<span class="up-err">ошибка: ' + esc(d.error || '—') + '</span>');
      if (!d) { rep.innerHTML = h || 'нет данных'; return; }
      h += upLine('режим: ' + esc(d.mode || 'local') + ' · источник: ' + esc(d.source_version || '—') +
        ' · узел: ' + esc(d.target_version || d.version || '—') +
        (d.status ? ' · статус: ' + esc(d.status) : ''));
      if (d.changed) h += upLine('файлов к изменению: ' + d.changed.length +
        (d.remove ? ' · к переносу в obsolete: ' + d.remove.length : ''));
      if (d.applied !== undefined) h += upLine('обновлено: ' + d.applied + ' · снято: ' + (d.removed || 0) +
        ' · в obsolete: ' + ((d.obsolete || []).length));
      if (d.backup) h += upLine('резервная копия: ' + esc(d.backup));
      if (d.migrated !== undefined) h += upLine('схема БД: ' + esc(d.migrated ? JSON.stringify(d.migrated) : 'база узла не найдена'));
      if (d.protected_skipped && d.protected_skipped.length) h += upLine('нетронутое: ' + esc(d.protected_skipped.join(', ')));
      if (d.notes) h += upLine('заметки: ' + esc(d.notes));
      if (d.steps && d.steps.length) h += upLine('шаги: ' + esc(d.steps.join(' · ')));
      rep.innerHTML = h || 'нет данных';
    }
    $('up-save').onclick = function () {
      var v = upTarget();
      api('/api/plm/settings', { method: 'POST', body: { values: { update_target: v }, apply: true } })
        .then(function (d) {
          toast('update_target: сохранено · ' + ((d.changed || []).length));
          loadSettings();
        })
        .catch(function (e) { toast('update_target: ' + e.message); });
    };
    $('up-check').onclick = function () {
      var t = upTarget();
      rep.innerHTML = 'проверяю…';
      api('/api/plm/update/status' + (t ? ('?target=' + encodeURIComponent(t)) : ''))
        .then(upRender)
        .catch(function (e) { rep.innerHTML = '<span class="up-err">проверка: ' + esc(e.message) + '</span>'; });
    };
    $('up-apply').onclick = function () {
      var t = upTarget();
      if (!t) { toast('обновление на шаре: заполните update_target'); return; }
      if (!confirm('Подтвердите: обновить программу на шаре?\ntarget: ' + t + '\napply=true')) return;
      rep.innerHTML = 'применяю…';
      api('/api/plm/update/apply', { method: 'POST', body: { apply: true, target: t, note: 'UI V267' } })
        .then(function (d) { upRender(d); toast('на шаре обновлено файлов: ' + d.applied); })
        .catch(function (e) { rep.innerHTML = '<span class="up-err">apply: ' + esc(e.message) + '</span>'; });
    };
  }
  function loadSettings() {
    api('/api/plm/settings').then(function (d) {
    var entries = d.entries || [];
    var groups = {}, order = [];
    entries.forEach(function (e) {
      var g = e.group || 'ПРОЧЕЕ';
      if (!groups[g]) { groups[g] = []; order.push(g); }
      groups[g].push(e);
    });
    var orderFinal = ST_ORDER.filter(function (g) { return groups[g]; });
    order.forEach(function (g) { if (orderFinal.indexOf(g) < 0) orderFinal.push(g); });
    var byKey = {};
    entries.forEach(function (e) { byKey[e.key] = e; });
    var html = '<div class="st-panel"><div class="st-bar">' +
      '<input id="st-search" type="search" placeholder="поиск по описанию или ключу…">' +
      '<button class="mini" id="st-save">Сохранить</button>' +
      '<button class="mini" id="st-resetall">Сбросить к умолчанию</button>' +
      '<span class="sub" id="st-count">—</span></div>';
    orderFinal.forEach(function (g) {
      html += '<div class="st-sec st-acc" data-sec="' + esc(g) + '" data-name="' + esc(g) + '" data-n="' + groups[g].length + '">' +
        stHead(g, groups[g].length) + '<div class="st-body">';
      groups[g].forEach(function (e) {
        var p = ST_LIST_SECS.filter(function (x) { return x[0] === e.key; })[0];
        if (p) { html += stListBlock(e, p[1], p[2]); return; }
        // V266 (нога P17): в строке — только русский label и значение (без имён ключей, без «умолч./факт.»)
        html += '<div class="st-row" data-key="' + esc(e.key) + '" data-type="' + esc(e.type) +
          '" data-sec="' + esc(g) + '"><div class="st-lab">' + esc(e.label) + '</div>' + stField(e) + '</div>';
      });
      html += '</div></div>';
    });
    html += pathsBlock(d);
    html += upBlock(d);
    html += '<div class="st-note">Запись — POST /api/plm/settings: валидация по реестру, ' +
      'бэкап settings.json.pre_*, сброс к умолчанию. Текущие значения — из settings.json.</div></div>';
    $('content').innerHTML = html;
    // V266: скрытие корпуса папочки через атрибут hidden — работает даже на старом кэше CSS
    document.querySelectorAll('.st-sec').forEach(function (s) { stHideBody(s, s.classList.contains('open')); });
    // V266 (нога P17): делегирование на контейнере — устойчиво к перерисовке после loadSettings;
    // «добавить»/«удалить» меняют значение ключа (массив) и помечают строку mod;
    // отдельного API нет — сохранение идёт тем же POST /api/plm/settings (apply=true).
    if (!window.__stDeleg) {
      window.__stDeleg = true;
      $('content').addEventListener('change', function (e) {
        var row = e.target.closest('.st-row');
        if (row) row.classList.add('mod');
      });
      $('content').addEventListener('click', function (e) {
        var head = e.target.closest('.st-head');
        if (head) { stToggle(head.closest('.st-sec')); return; }
        var del = e.target.closest('.st-del');
        if (del) {
          var row = del.closest('.st-row');
          del.closest('.st-item').remove();
          row.classList.add('mod');
          stHeadNum(row.closest('.st-sec'));
          return;
        }
        var add = e.target.closest('.st-add');
        if (add) {
          var r = add.closest('.st-row');
          var wrap = r.querySelector('.st-items');
          wrap.insertAdjacentHTML('beforeend', stItem(''));
          r.classList.add('mod');
          stHeadNum(r.closest('.st-sec'));
          var inp = wrap.lastElementChild.querySelector('.st-in');
          if (inp) inp.focus();
        }
      });
    }
    $('st-search').addEventListener('input', filterSt);
    // V266 (слово владельца 23.12.2026): аккордеон стартует полностью закрытым —
    // сама раскрытая папочка одна, ничего не раскрывается автоматически.
      $('st-save').onclick = function () {
        var rows = Array.prototype.slice.call(document.querySelectorAll('.st-row.mod'));
        if (!rows.length) { toast('нет изменённых настроек'); return; }
        var values = {};
        rows.forEach(function (row) { values[row.dataset.key] = stInputValue(row); });
        api('/api/plm/settings', { method: 'POST', body: { values: values, apply: true } })
          .then(function (d) {
            toast('сохранено: ' + ((d.changed || []).length) + ' · бэкап: ' + (d.backup ? 'есть' : 'не потребовался'));
            loadSettings();
          })
          .catch(function (e) { toast('сохранение: ' + e.message); });
      };
      $('st-resetall').onclick = function () {
        var keys = Array.prototype.slice.call(document.querySelectorAll('.st-row')).map(function (r) { return r.dataset.key; });
        if (!keys.length) { toast('настроек нет'); return; }
        if (!confirm('Сбросить ВСЕ настройки к умолчанию?')) { return; }
        api('/api/plm/settings', { method: 'POST', body: { reset: keys, apply: true } })
          .then(function (d) {
            toast('сброшено к умолчанию: ' + ((d.changed || []).length));
            loadSettings();
          })
          .catch(function (e) { toast('сброс: ' + e.message); });
      };
      // Этап 2: «Стоп» здесь нет — роутки /api/plm/scan/stop не существует (есть только
      // /api/plm/process/stop для конвейера). Старый механизм — требует правки.
      var scanRoots = savedScanRoots(d);
      $('st-scan').onclick = function () {
        if (!scanRoots.length) { toast('журнал: нет папок — заполните «Папки сканирования»'); return; }
        if (!confirm('Сканировать папки из настроек?\n' + scanRoots.join('\n') +
          '\napply=true · запись в локальную базу')) return;
        api('/api/plm/scan/start', { method: 'POST', body: { apply: true, roots: scanRoots } })
          .then(function (x) {
            toast('журнал: скан — ' + (x.msg || 'запущено') + ' · ' + scanRoots.join('; '));
            pollScan(scanRoots);
          })
          .catch(function (e) { toast('журнал: скан — ' + e.message); });
      };
      function pollScan(roots) {
        var n = 0;
        var timer = setInterval(function () {
          n += 1;
          if (n > 300) { clearInterval(timer); toast('журнал: скан — опрос статуса прерван'); return; }
          api('/api/plm/scan/status').then(function (s) {
            if (s.scan_running) { setState('скан: идёт · ' + (n * 2) + ' с'); return; }
            clearInterval(timer);
            var c = s.counts || {};
            toast('журнал: скан завершён · ' + roots.join('; ') + ' · узлы ' + (c.graph_nodes || 0) +
              ' · рёбра ' + (c.graph_edges || 0));
            loadSettings();
          }).catch(function (e) {
            clearInterval(timer);
            toast('журнал: скан — статус: ' + e.message);
          });
        }, 2000);
      }
      upWire();
      filterSt();
    }).catch(function (e) {
      $('content').innerHTML = '<div class="empty">настройки: ' + esc(e.message) + '</div>';
    });
  }

  // Этап 4: Река/Цветок — iframe-вкладки внутри окна PLM. Токен берётся из
  // текущего окна PLM (URL/localStorage, тот же источник, что выше) и пробросится
  // через ?token= — это обходит разные origin localStorage. Standalone-страницы не троганы.
  function loadEmbed(m) {
    var label = m === 'river' ? 'Река времени' : 'Цветок / Роза';
    if (!TK) {
      $('content').innerHTML = '<div class="embed-msg"><h3>' + esc(label) + ' — Токен не передан</h3>' +
        '<p>Токен этого окна PLM берётся из <code>?token=</code> или localStorage. Здесь его нет: ' +
        'войдите в пульт Агента и откройте PLM из него — пульт передаёт токен через <code>?token=</code>.</p>' +
        '<a class="btn" href="' + pultLink() + '">Перейти ко входу (пульт)</a></div>';
      return;
    }
    var page = m === 'river' ? '/ui/river.html' : '/ui/flower.html';
    var src = page + '?embed=1&v=V251&token=' + encodeURIComponent(TK);
    $('content').innerHTML = '<div class="embed-wrap">' +
      (m === 'river' ? '<div class="hint">Река времени: журнал по подслоям и инструментам · период (часы) · счётчик событий</div>' : '') +
      '<iframe id="embed-' + m + '" data-embed="1" ' +
      'src="' + src + '" title="' + esc(label) + '"></iframe></div>';
  }

  // V268 (нога B2): вкладка «🗺 Карта работы» — Blueprint-схема конвейера из 4 узлов.
  // Цифры — существующий GET /api/plm/blueprint (нога B1); кнопки вызывают только
  // существующие штатные действия/вкладки: скан (тот же механизм, что st-scan / adm-scan),
  // Топ-сборки, админ-апдейтер, Пакеты обмена. Новых endpoints нет.
  var BP_STEPS = [
    { n: 1, title: 'Файлы Creo', act: 'scan', actLabel: 'Просканировать новые',
      here: 'Файлы Creo в папках из «Папок сканирования» (Настройки). Карта показывает: заданы ли папки и когда был последний скан.',
      press: 'Кнопка повторяет штатный скан (тот же вызов, что «СКАНИРОВАТЬ» в Настройках): apply=true, запись только в локальную базу, UNC отбраковывается.',
      seen: 'Новые и изменённые обозначения появляются в «Топ-сборках» и «Дереве», у файлов — бейдж «Требует регенерации».' },
    { n: 2, title: 'Единая БД и граф', act: 'tops', actLabel: 'Открыть Топ-сборки',
      here: 'Единая локальная база PLM: узлы, рёбра связей, media, версия схемы. Видно, совпадает ли версия кода с версией базы.',
      press: 'Переход на существующую вкладку «Топ-сборки»; связи с легендой каналов — вкладка «Граф».',
      seen: 'Список верхних сборок по children/дате; клик по детали открывает карточку справа.' },
    { n: 3, title: 'Обновление на шару', act: 'admin', actLabel: 'Проверить / Обновить шару',
      here: 'Узел и источник релиза (version.json, sha256). Шара — только по процедуре релиза и только владельцем; UI-апдейтер работает с рабочей версией узла.',
      press: 'Здесь — проверка по тому же штатному status-endpoint; кнопка «Обновить (apply)» живёт на вкладке «Админ БД», блок «Обновление системы» (автобэкап + автооткат).',
      seen: 'Отчёт: что отличается и сколько файлов; после apply версия узла растёт, запись видна в «Логах».' },
    { n: 4, title: 'Выгрузка на сайт', act: 'packages', actLabel: 'Пакеты обмена',
      here: 'Пакеты обмена в exchange.db — экспорт и импорт для сайта и других узлов.',
      press: 'Переход на существующую вкладку «Пакеты обмена» — список пакетов, импорт, просмотр.',
      seen: 'Список пакетов с датами; экспорт по модели — файл, который передаётся сайту или другому узлу.' }
  ];

  function bpLamp(n) {
    return '<span class="bp-lamp ' + (n.ok ? 'ok' : 'warn') + '" title="' +
      (n.ok ? 'готово' : 'нужно действие') + '"></span>';
  }
  function bpMetrics(m) {
    var keys = Object.keys(m || {});
    if (!keys.length) return '';
    return '<div class="bp-num">' + keys.map(function (k) {
      var v = m[k];
      if (v && typeof v === 'object') v = JSON.stringify(v);
      return '<span class="bp-chip"><b>' + esc(k) + '</b>' + esc(String(v == null ? '—' : v)) + '</span>';
    }).join('') + '</div>';
  }
  function bpCardHtml(st, n) {
    return '<div class="bp-card">' +
      '<div class="bp-top">' + bpLamp(n) + '<span class="bp-step">' + st.n + '</span><b>' + esc(n.node || st.title) + '</b></div>' +
      bpMetrics(n.metrics) +
      (n.status ? '<div class="bp-status">' + esc(n.status) + '</div>' : '') +
      '<div class="bp-block"><h5>Что здесь</h5><p>' + esc(st.here) + '</p></div>' +
      '<div class="bp-block"><h5>Что нажать</h5><p>' + esc(st.press) + '</p>' +
      '<div class="btnrow"><button class="btn" data-bp-act="' + st.act + '">' + esc(st.actLabel) + '</button></div></div>' +
      '<div class="bp-block"><h5>Какой результат увидишь</h5><p>' + esc(st.seen) + '</p></div>' +
      (n.action_needed ? '<div class="badge warn">нужно: ' + esc(n.action_needed) + '</div>' : '') +
      '</div>';
  }
  function bpHelp() {
    return '<div class="panel bp-help"><h3>Шпаргалка: как работать с карточкой детали</h3><ol>' +
      '<li>Поиск или фильтр слева — список объектов.</li>' +
      '<li>Клик по детали — карточка справа.</li>' +
      '<li>Справа: 3D, параметры и «Где применяется».</li></ol></div>';
  }
  function bpOut(t) {
    var el = $('bp-out');
    if (el) el.textContent = t;
  }
  function bpScan() {
    api('/api/plm/scan/status').then(function (d) {
      var roots = (d.root_folders || []).filter(Boolean);
      if (!roots.length) { bpOut('скан: нет папок — заполните «Папки сканирования» в Настройках'); return; }
      if (!confirm('Сканировать папки из настроек?\n' + roots.join('\n') + '\napply=true · запись только в локальную базу')) return;
      api('/api/plm/scan/start', { method: 'POST', body: { apply: true, roots: roots } })
        .then(function (x) { bpOut('скан: ' + (x.msg || 'запущено')); })
        .catch(function (e) { bpOut('скан: ошибка ' + e.message); });
    }).catch(function (e) { bpOut('скан: ошибка ' + e.message); });
  }
  function bpCheck() {
    api('/api/plm/system/update/status').then(function (u) {
      if (!u.ok) { bpOut('апдейтер: ' + u.error); return; }
      bpOut('апдейтер: цель ' + (u.target || '—') + ' · ' + (u.target_version || '?') +
        ' · изменено ' + ((u.changed || []).length) + ' / ' + (u.total || 0) + ' · ' + (u.source_version || '?'));
    }).catch(function (e) { bpOut('апдейтер: ошибка ' + e.message); });
  }
  function renderBp(d) {
    var nodes = d.nodes || [];
    var html = '<h3 class="bp-title">🗺 Карта работы · 4 узла (данные — /api/plm/blueprint)</h3><div class="bp-flow">';
    BP_STEPS.forEach(function (st, i) {
      var n = nodes[i] || { node: st.title, ok: null, status: '', action_needed: 'нет данных', metrics: {} };
      html += bpCardHtml(st, n);
      if (i < BP_STEPS.length - 1) html += '<div class="bp-arrow">↓</div>';
    });
    html += '</div><pre id="bp-out" class="bp-out">—</pre>' + bpHelp();
    $('content').innerHTML = html;
    document.querySelectorAll('[data-bp-act]').forEach(function (b) {
      b.onclick = function () {
        var act = b.dataset.bpAct;
        if (act === 'scan') bpScan();
        else if (act === 'admin') { bpCheck(); setMode('admin'); }
        else setMode(act);
      };
    });
  }
  function loadMap() {
    crumb('Карта работы · конвейер PLM Reader');
    $('content').innerHTML = '<h3 class="bp-title">🗺 Карта работы</h3><div class="panel"><pre>цифры: загрузка…</pre></div>';
    api('/api/plm/blueprint').then(function (d) { renderBp(d); })
      .catch(function (e) { $('content').innerHTML = '<div class="empty">карта: ' + esc(e.message) + '</div>'; });
  }

  function setMode(m) {
    S.mode = m;
    document.querySelectorAll('.mode').forEach(function (b) { b.classList.toggle('active', b.dataset.mode === m); });
    $('legend').classList.add('hidden');
    if (m === 'tops') loadTops();
    else if (m === 'tree') loadTree();
    else if (m === 'graph') loadGraph();
    else if (m === 'bom') loadBom();
    else if (m === 'compare') loadCompare();
    else if (m === 'where') loadWhere();
    else if (m === 'admin') loadAdmin();
    else if (m === 'packages') loadPackages();
    else if (m === 'schedule') loadSchedule();
    else if (m === 'rules') loadRules();
    else if (m === 'analogs') loadAnalogs();
    else if (m === 'logs') loadLogs();
    else if (m === 'settings') loadSettings();
    else if (m === 'map') loadMap();
    else if (m === 'river' || m === 'flower') loadEmbed(m);
  }

  function preset(name) {
    if (name === 'composition') {
      setChecks({ db: true, inherit: false, mfg: false, dwg: false, family: false, mentions: false });
      setNoise({ service: true, mentions: true, built: true, fasteners: false, singles: false });
      $('f-depth').value = 3; setMode('tree');
    } else if (name === 'technology') {
      setChecks({ db: true, inherit: true, mfg: true, dwg: false, family: false, mentions: false });
      setNoise({ service: true, mentions: true, built: true, fasteners: false, singles: false });
      $('f-depth').value = 5; setMode('tree');
    } else if (name === 'where') {
      setChecks({ db: true, inherit: false, mfg: false, dwg: false, family: false, mentions: false });
      setNoise({ service: true, mentions: true, built: true, fasteners: false, singles: false });
      $('f-depth').value = 4; setMode('where');
    } else if (name === 'bom') {
      setChecks({ db: true, inherit: false, mfg: false, dwg: false, family: false, mentions: false });
      setNoise({ service: true, mentions: true, built: true, fasteners: false, singles: false });
      $('f-depth').value = 8; setMode('bom');
    } else if (name === 'changes') {
      setNoise({ service: true, mentions: true, built: true, fasteners: false, singles: false });
      setMode('compare');
      toast('Изменения: выберите две структуры и сравните ADD/DEL/MOD');
    } else if (name === 'noise') {
      setNoise({ service: true, mentions: true, built: true, fasteners: true, singles: true });
      $('f-hide_duplicates').checked = true;
      setMode(S.mode === 'admin' ? 'tops' : S.mode);
    }
    updateDepth();
  }
  function setChecks(map) {
    document.querySelectorAll('.ch').forEach(function (c) { c.checked = !!map[c.value]; });
    document.querySelectorAll('.kd').forEach(function (c) { c.checked = !!map[c.value]; });
    if (!document.querySelector('.kd:checked')) document.querySelectorAll('.kd').forEach(function (c) { c.checked = true; });
  }
  function setNoise(o) {
    $('f-hide_service').checked = !!o.service; $('f-hide_mentions').checked = !!o.mentions;
    $('f-hide_built').checked = !!o.built; $('f-hide_fasteners').checked = !!o.fasteners;
    $('f-hide_singles').checked = !!o.singles;
  }
  function updateDepth() { $('f-depth-v').textContent = $('f-depth').value; }

  function loadFacets() {
    api('/api/plm/facets?' + qs(filters())).then(function (d) {
      document.querySelectorAll('[data-f]').forEach(function (el) {
        var k = el.dataset.f, group = k.split(':')[0], val = k.slice(group.length + 1);
        var n = 0;
        if (group === 'ch') n = (d.channels || {})[val] || 0;
        else if (group === 'kd') n = (d.kinds || {})[val] || 0;
        else if (group === 'st') n = (d.statuses || {})[val] || 0;
        el.textContent = n ? String(n) : '';
      });
    }).catch(function () {});
  }

  function loadViews() {
    api('/api/plm/views').then(function (d) {
      var box = $('views-list'); if (!box) return;
      var vs = d.views || [];
      box.innerHTML = vs.length ? vs.map(function (v) {
        return '<div style="display:flex;gap:4px"><button data-view="' + esc(v.name) + '" title="загрузить срез" style="flex:1">' + esc(v.name) + '</button>' +
          '<button data-delview="' + esc(v.name) + '" title="удалить срез" style="width:24px">×</button></div>';
      }).join('') : '<span style="color:var(--muted);font-size:11px">срезов нет</span>';
      box.querySelectorAll('[data-view]').forEach(function (b) {
        b.onclick = function () {
          var v = vs.filter(function (x) { return x.name === b.dataset.view; })[0];
          applyFilters((v && v.filters) || {});
          toast('срез: ' + b.dataset.view);
        };
      });
      box.querySelectorAll('[data-delview]').forEach(function (b) {
        b.onclick = function () {
          api('/api/plm/views', { method: 'DELETE', body: { name: b.dataset.delview } })
            .then(function () { loadViews(); toast('срез удалён'); })
            .catch(function (e) { toast('срез: ' + e.message); });
        };
      });
    }).catch(function () {});
  }

  function applyFilters(f) {
    if (!f) return;
    if (f.hide_service !== undefined) $('f-hide_service').checked = !!+f.hide_service || f.hide_service === true;
    if (f.hide_mentions !== undefined) $('f-hide_mentions').checked = !!+f.hide_mentions || f.hide_mentions === true;
    if (f.hide_built !== undefined) $('f-hide_built').checked = !!+f.hide_built || f.hide_built === true;
    if (f.hide_fasteners !== undefined) $('f-hide_fasteners').checked = !!+f.hide_fasteners || f.hide_fasteners === true;
    if (f.hide_singles !== undefined) $('f-hide_singles').checked = !!+f.hide_singles || f.hide_singles === true;
    if (f.hide_duplicates !== undefined) $('f-hide_duplicates').checked = !!+f.hide_duplicates || f.hide_duplicates === true;
    if ($('f-regen')) $('f-regen').checked = (f.regen === 'dirty' || f.regen === 1 || f.regen === '1');
    if (f.depth) { $('f-depth').value = f.depth; updateDepth(); }
    if (f.sort) $('f-sort').value = f.sort;
    var ch = String(f.channels || '').split(',');
    document.querySelectorAll('.ch').forEach(function (x) { x.checked = ch.indexOf(x.value) >= 0; });
    var kd = String(f.kinds || '').split(',');
    document.querySelectorAll('.kd').forEach(function (x) { x.checked = kd.indexOf(x.value) >= 0; });
    var st = String(f.statuses || '').split(',');
    document.querySelectorAll('.st').forEach(function (x) { x.checked = st.indexOf(x.value) >= 0; });
    setMode(S.mode === 'admin' ? 'tops' : S.mode);
  }

  function loadCompare() {
    crumb('Аудит КД и Сравнение · ADD / DEL / MOD');
    api('/api/plm/tops?limit=200').then(function (d) {
      S.roots = d.items || [];
      return api('/api/plm/query', { method: 'POST', body: { filters: { limit: 300 } } });
    }).then(function (q) {
      var by = {};
      (S.roots || []).concat((q && q.items) || []).forEach(function (x) { if (x && x.model) by[x.model] = x; });
      S.compareItems = Object.keys(by).map(function (k) { return by[k]; });
      renderCompare();
      loadAudit();
    }).catch(function (e) { $('content').innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
  }
  function loadAudit() {
    var q = { limit: 50 };
    if (S.filters && S.filters.regen) q.regen = 'dirty';
    api('/api/plm/audit/duplicates?' + qs(q)).then(function (d) {
      var el = $('audit-out');
      if (!el) { return; }        // вкладка уже перерисована — гонка, не ошибка
      var c1 = d.class1 || {}, c2 = d.class2 || {};
      var bar = '<div class="btnrow" style="margin:0 0 8px">' +
        '<label><input type="checkbox" id="audit-regen" ' + (S.filters && S.filters.regen ? 'checked' : '') +
        '> фильтр: только «Требует регенерации»</label>' +
        '<span class="hint">' + (d.lazy_filled ? ('дочитано файлов: ' + d.lazy_filled) : 'бейджи из `health`') +
        '</span></div>';
      function bcell(s) {
        return '<span class="badge regen ' + (REGEN_CLASS[s] || '') + '">' + esc(REGEN_LABELS[s] || '—') + '</span>';
      }
      var r1 = (c1.rows || []).map(function (r) {
        var m = r.entries && r.entries[0] ? r.entries[0][0] : '';
        var reg = (r.entries || []).map(function (e) { return bcell(e[5] || ''); }).join(' ');
        return '<tr data-model="' + esc(m) + '"><td>' + esc(r.designation) +
          '</td><td>' + r.paths + '</td><td>' + r.geometries + '</td><td>' + r.masses +
          '</td><td>' + reg + '</td><td class="mono">' +
          esc((r.entries[0] || []).slice(1, 5).join(' · ')) + '</td></tr>';
      }).join('');
      var r2 = (c2.rows || []).map(function (r) {
        var reg = (r.sample || []).map(function (s) { return bcell(s[2] || ''); }).join(' ');
        return '<tr data-model="' + esc(r.model || '') + '"><td class="mono">' + esc(r.signature) +
          '</td><td>' + r.designations + '</td><td>' + r.models + '</td><td>' +
          (r.strict ? 'строгая' : 'суффиксы') + '</td><td>' + (r.standard ? 'стандарт' : 'изделие') +
          '</td><td>' + reg + '</td><td>' + esc((r.sample || []).map(function (s) {
            return s[0] + ' [' + s[1] + ']';
          }).join(', ')) + '</td></tr>';
      }).join('');
      el.innerHTML = bar +
        '<h3>Класс 1 · одно обозначение — разная геометрия/масса (групп: ' +
        (c1.groups || 0) + ')</h3><div class="tablewrap"><table><thead><tr><th>Обозначение</th><th>Путей</th>' +
        '<th>Геометрий</th><th>Масс</th><th>Регенерация</th><th>Пример пути (V·A·M)</th></tr></thead><tbody>' +
        (r1 || '<tr><td colspan="6" class="empty">данных нет — честное «—»</td></tr>') + '</tbody></table></div>' +
        '<h3>Класс 2 · разные обозначения — геометрические близнецы (групп: ' + (c2.groups || 0) +
        ' · строгих: ' + (c2.strict_groups || 0) + ' · стандартных: ' + (c2.standard_groups || 0) +
        ')</h3><div class="tablewrap"><table><thead><tr><th>Отпечаток (V|A|M)</th><th>Обозн.</th><th>Моделей</th>' +
        '<th>Строгость</th><th>Тип</th><th>Регенерация</th><th>Примеры</th></tr></thead><tbody>' +
        (r2 || '<tr><td colspan="7" class="empty">данных нет — честное «—»</td></tr>') + '</tbody></table></div>';
      var chk = $('audit-regen');
      if (chk) chk.onchange = function () {
        S.filters.regen = chk.checked ? 'dirty' : '';
        loadAudit();
      };
      document.querySelectorAll('#audit-out tr[data-model]').forEach(function (tr) {
        tr.classList.add('clickrow');
        tr.addEventListener('click', function () { select(tr.dataset.model); });
      });
    }).catch(function (e) {
      var el = $('audit-out');
      if (!el) { return; }        // вкладка уже перерисована — гонка, не ошибка
      el.innerHTML = '<div class="empty">аудит: ' + esc(e.message) + '</div>';
    });
  }
  function renderCompare() {
    var items = S.compareItems || S.roots;
    var opts = items.map(function (r) {
      return '<option value="' + esc(r.model) + '">' + esc((r.designation || r.model) + ' — ' + (r.name || '')) + '</option>';
    }).join('');
    var left = S.selected || (S.roots[0] && S.roots[0].model) || '';
    var right = (S.roots[1] && S.roots[1].model) || left;
    $('content').innerHTML = '<div id="audit-out"><div class="empty">аудит: загрузка…</div></div>' +
      '<div class="cmp-controls">' +
      '<b>Левая:</b><select id="cmp-left">' + opts + '</select>' +
      '<b>Правая:</b><select id="cmp-right">' + opts + '</select>' +
      '<select id="cmp-basis"><option value="designation">Match: обозначение</option>' +
      '<option value="designation_rev">обозначение + ревизия</option><option value="model">модель</option></select>' +
      '<select id="cmp-format"><option value="structured">Structured</option><option value="consolidated">Consolidated</option></select>' +
      '<input id="cmp-depth" type="number" value="6" min="1" max="10" style="width:60px">' +
      '<button class="btn primary" id="cmp-run">Сравнить</button></div>' +
      '<div id="cmp-out"><div class="empty">Выберите две структуры и нажмите «Сравнить»</div></div>';
    if (left) $('cmp-left').value = left;
    if (right) $('cmp-right').value = right;
    $('cmp-run').onclick = runCompare;
  }
  function runCompare() {
    var body = { left: $('cmp-left').value, right: $('cmp-right').value,
      basis: $('cmp-basis').value, format: $('cmp-format').value,
      depth: parseInt($('cmp-depth').value || '6', 10) };
    api('/api/plm/compare', { method: 'POST', body: body }).then(renderCompareResult)
      .catch(function (e) { $('cmp-out').innerHTML = '<div class="empty">' + esc(e.message) + '</div>'; });
  }
  function renderCompareResult(d) {
    var c = d.counts || {};
    var tabs = [['differences', 'Differences Only'], ['complete', 'Complete Summary'],
      ['common', 'Common'], ['unique_left', 'Unique Left'], ['unique_right', 'Unique Right']];
    var out = '<div class="cmp-summary"><span class="op-ADD">ADD ' + (c.ADD || 0) + '</span>' +
      '<span class="op-DEL">DEL ' + (c.DEL || 0) + '</span><span class="op-MOD">MOD ' + (c.MOD || 0) + '</span>' +
      '<span class="op-SAME">SAME ' + (c.SAME || 0) + '</span>' +
      '<span>' + esc(d.basis) + ' · ' + esc(d.format) + '</span></div>' +
      '<div class="btnrow" style="margin-bottom:8px"><button class="btn" id="cmp-csv">Экспорт различий CSV</button></div>' +
      '<div class="tabs" id="cmp-tabs">' + tabs.map(function (t, i) {
        return '<button data-sec="' + t[0] + '"' + (i === 0 ? ' class="active"' : '') + '>' + t[1] + '</button>';
      }).join('') + '</div><div id="cmp-section"></div>';
    $('cmp-out').innerHTML = out;
    $('cmp-csv').onclick = function () {
      var rows = [['op', 'key', 'left_model', 'left_qty', 'right_model', 'right_qty', 'fields']];
      (d.sections.differences || []).forEach(function (r) {
        rows.push([r.op, r.key, r.left ? r.left.model : '', r.left ? r.left.qty : '',
          r.right ? r.right.model : '', r.right ? r.right.qty : '', (r.fields || []).join('|')]);
      });
      var csv = rows.map(function (x) { return x.map(function (v) { return '"' + String(v == null ? '' : v).replace(/"/g, '""') + '"'; }).join(','); }).join('\r\n');
      var a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob(['\ufeff' + csv], { type: 'text/csv' }));
      a.download = 'compare_' + d.left + '_' + d.right + '.csv'; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
    };
    function show(sec) {
      var rows = (d.sections || {})[sec] || [];
      $('cmp-section').innerHTML = '<div class="tablewrap"><table><thead><tr><th>Операция</th><th>Ключ</th><th>Левая: имя / qty</th><th>Правая: имя / qty</th></tr></thead><tbody>' +
        (rows.length ? rows.map(function (r) {
          return '<tr class="row-' + r.op + '"><td class="op-' + r.op + '">' + r.op + '</td><td>' + esc(r.key) + '</td>' +
            '<td>' + (r.left ? esc((r.left.name || r.left.model) + ' / ' + r.left.qty) : '—') + '</td>' +
            '<td>' + (r.right ? esc((r.right.name || r.right.model) + ' / ' + r.right.qty) : '—') + '</td></tr>';
        }).join('') : '<tr><td colspan="4" class="empty">нет строк</td></tr>') + '</tbody></table></div>';
    }
    $('cmp-tabs').querySelectorAll('button').forEach(function (b) {
      b.onclick = function () {
        $('cmp-tabs').querySelectorAll('button').forEach(function (x) { x.classList.remove('active'); });
        b.classList.add('active'); show(b.dataset.sec);
      };
    });
    show('differences');
  }

  function resetFilters() {
    setNoise({ service: true, mentions: true, built: true, fasteners: false, singles: false });
    $('f-hide_duplicates').checked = false;
    if ($('f-regen')) $('f-regen').checked = false;
    setChecks({ db: true, inherit: false, mfg: false, dwg: false, family: false, mentions: false });
    document.querySelectorAll('.kd').forEach(function (c) { c.checked = true; });
    $('f-depth').value = 3; updateDepth(); setMode(S.mode === 'admin' ? 'tops' : S.mode); loadFacets();
  }

  document.addEventListener('DOMContentLoaded', function () {
    if (!TK && !STANDALONE) { authneeded(); return; }   // V261: свой сервер :8767 — вход напрямую
    document.querySelectorAll('.mode').forEach(function (b) {
      b.onclick = function () { setMode(b.dataset.mode); };
    });
    document.querySelectorAll('[data-preset]').forEach(function (b) {
      b.onclick = function () { preset(b.dataset.preset); };
    });
    $('filters-reset').onclick = resetFilters;
    $('f-depth').oninput = updateDepth;
    document.querySelectorAll('#filters input[type=checkbox], #f-sort').forEach(function (el) {
      el.addEventListener('change', function () {
        loadFacets();
        if (el.id === 'f-sort' && S.mode === 'tops') loadTops();
      });
    });
    var timer = null;
    $('search').addEventListener('input', function () {
      clearTimeout(timer);
      var q = this.value.trim();
      $('search-hint').style.display = q ? 'block' : 'none';
      $('search-hint').textContent = q ? 'ищу…' : '';
      timer = setTimeout(function () {
        if (q.length >= 2) loadSearch(q); else if (S.mode === 'tops') loadTops();
      }, 200);
    });
    updateDepth();
    $('view-save').onclick = function () {
      var name = ($('view-name').value || '').trim();
      if (!name) { toast('введите имя среза'); return; }
      api('/api/plm/views', { method: 'POST', body: { name: name, filters: filters() } })
        .then(function () { $('view-name').value = ''; loadViews(); toast('срез сохранён'); })
        .catch(function (e) { toast('срез: ' + e.message); });
    };
    loadFacets();
    loadViews();
    api('/api/plm/scan/status').then(function (d) {
      setState('БД: <b>' + (d.db_exists ? 'локальная' : 'нет') + '</b> · узлов ' + ((d.counts || {}).graph_nodes || 0) +
        ' · media ' + ((d.counts || {}).media_blob || 0));
    }).catch(function () { setState('БД: проверка не удалась'); });
    setMode('tops');
  });
})();
