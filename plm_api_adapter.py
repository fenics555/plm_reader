# -*- coding: utf-8 -*-
"""plm_api_adapter.py — АДАПТЕР API для PLM READER (боевой, переносимый).

Собирает API из каркаса `plm_api.py` и регистрирует команды PLM (группы A-E):
  A: status                        (ping/schema отдаёт сам каркас)
  B: settings_get/settings_spec + settings_set/settings_reset
  C: db_info/db_stats/db_tables/db_query/db_doctor + db_backup/db_repair
  D: log_list/log_tail/window_state
  E: op_where/op_tree/op_changes/op_check + scan_start/scan_status

ПРАВИЛА ДОМА (эстафета §3, паспорт класса Р):
  - настройки — только через plm_settings (реестр SETTINGS_SPEC), бэкап перед записью;
  - база — только через plm_database; запись в Z:/UNC запрещена;
  - файлы Creo читает ТОЛЬКО plm_scanner.py (API их не читает);
  - модули PLM — РЯДОМ (HERE), путей-дисков нет → переживает миграцию.

Запуск (внутри процесса окна):  api = build_api(); api.start()
"""
import importlib.util
import json
import os
import shutil
import sys
import threading
import time

from plm_api import AgentApi, CommandError
import plm_bridges as BR

HERE = os.path.dirname(os.path.abspath(__file__))   # папка PLM Reader
_SCAN_LOCK = threading.Lock()                        # гонка h_scan_start (аудит P0)

def _bridge_paths(cmd, api=None):
    p = BR.default_paths()
    if cmd and cmd.get("paths"):
        p.update(cmd.get("paths"))
    return p


def _load(name):
    """Загрузить модуль PLM (plm_settings/plm_database/engine) из папки программы.

    Папка PLM в sys.path: движок внутри делает `import plm_database` (грабля №13).
    """
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    path = os.path.join(HERE, name + '.py')
    spec = importlib.util.spec_from_file_location(name + '_api', path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name + '_api'] = mod
    spec.loader.exec_module(mod)
    return mod


def _mods(api):
    if not hasattr(api, '_mods'):
        api._mods = {}
    return api._mods


def _mod(api, name):
    """Модуль PLM по имени (ленивая загрузка + кэш)."""
    m = _mods(api)
    if name not in m:
        m[name] = _load(name)
    return m[name]


def _version():
    try:
        import plm_reader
        return str(getattr(plm_reader, 'APP_VERSION', '?'))
    except Exception:  # noqa: BLE001
        return '?'


def _spec_index(ps):
    idx = {}
    for item in ps.SETTINGS_SPEC:
        g, k, lab, t, lo, hi = item
        idx[k] = (g, lab, t, lo, hi)
    return idx


def _coerce(value, t, lo, hi, key):
    if t == 'bool':
        if isinstance(value, str):
            return value.strip().lower() in ('1', 'true', 'да', 'yes', 'on')
        return bool(value)
    if t == 'int':
        try:
            v = int(value)
        except (TypeError, ValueError):
            raise CommandError('значение «%s» не целое для %s' % (value, key))
        if isinstance(lo, int) and isinstance(hi, int) and not (lo <= v <= hi):
            raise CommandError('%s: %d вне границ [%d..%d]' % (key, v, lo, hi))
        return v
    if t == 'choice':
        if isinstance(lo, list) and value not in lo:
            raise CommandError('%s: «%s» не из %s' % (key, value, lo))
        return value
    if t == 'list':
        if isinstance(value, list):
            return value
        return [x.strip() for x in str(value).split(',') if x.strip()]
    return '' if value is None else str(value)


def _db_path(api):
    eng = _mod(api, 'engine')
    return eng.active_db()


def _is_writable(path):
    """Запись в Z:/сетевые/UNC запрещена. Локальный путь — можно."""
    if not path:
        return False
    p = os.path.abspath(path)
    if p.startswith('\\\\'):
        return False
    drive = os.path.splitdrive(p)[0].upper()
    return not drive.startswith('Z')


# ---------- A: жизнь/состояние ----------
def h_status(cmd, api):
    # D-1 (25.12.2026): IETF Health §4 — status pass|warn|fail + checks (ключ -> массив
    # объектов). Плоские поля сохранены: старые читатели не ломаются.
    ps = api._ps
    settings = ps.load_settings_file()
    db = settings.get('db_dir') or ''
    st_s = 'pass' if os.path.isfile(ps.SETTINGS_FILE) else 'warn'
    st_d = 'warn' if not db else ('pass' if os.path.isdir(db) else 'fail')
    checks = {
        'settings:count': [{'componentType': 'system', 'observedValue': len(settings),
                            'observedUnit': 'entries', 'status': st_s}],
        'db:presence': [{'componentType': 'datastore', 'status': st_d}],
    }
    if st_s != 'pass':
        checks['settings:count'][0]['output'] = 'settings file not found'
    if st_d != 'pass':
        checks['db:presence'][0]['output'] = 'db_dir not set' if st_d == 'warn' else db
    states = [c['status'] for arr in checks.values() for c in arr]
    overall = 'fail' if 'fail' in states else ('warn' if 'warn' in states else 'pass')
    return {'ok': True, 'status': overall, 'name': 'plm_reader', 'version': _version(),
            'settings_file': ps.SETTINGS_FILE,
            'settings_count': len(settings),
            'db_dir': db, 'folders': settings.get('folders', []), 'checks': checks}


# ---------- B: настройки ----------
def h_settings_get(cmd, api):
    ps = api._ps
    settings = ps.load_settings_file()
    key = cmd.get('key')
    if key:
        if key not in settings:
            raise CommandError('нет настройки: %s' % key, code='not_found')
        return {'ok': True, 'key': key, 'value': settings[key]}
    return {'ok': True, 'count': len(settings), 'settings': settings}


def h_settings_spec(cmd, api):
    ps = api._ps
    return {'ok': True, 'count': len(ps.SETTINGS_SPEC), 'spec': ps.settings_spec_json()}


def h_settings_set(cmd, api):
    ps = api._ps
    key = cmd.get('key')
    if not key:
        raise CommandError('нет key')
    idx = _spec_index(ps)
    if key not in idx:
        raise CommandError('ключ «%s» не в реестре SETTINGS_SPEC' % key, code='not_in_spec')
    g, lab, t, lo, hi = idx[key]
    if t == 'special':
        raise CommandError('«%s» — special (правится спец-секцией окна)' % key)
    new_val = _coerce(cmd.get('value'), t, lo, hi, key)
    settings = ps.load_settings_file()
    old_val = settings.get(key)
    backup = None
    try:
        if os.path.isfile(ps.SETTINGS_FILE):
            backup = ps.SETTINGS_FILE + '.pre_' + time.strftime('%Y%m%d_%H%M%S')
            shutil.copy2(ps.SETTINGS_FILE, backup)
    except OSError as exc:
        raise CommandError('бэкап не удался: %s' % exc, code='backup_failed')
    settings[key] = new_val
    if not ps.save_settings_file(settings):
        raise CommandError('save_settings_file вернул False', code='save_failed')
    return {'ok': True, 'key': key, 'old': old_val, 'new': new_val,
            'type': t, 'backup': backup, 'applied': True}


def h_settings_reset(cmd, api):
    ps = api._ps
    key = cmd.get('key')
    if not key:
        raise CommandError('нет key')
    if key not in ps.DEFAULT_SETTINGS:
        raise CommandError('нет умолчания для «%s»' % key, code='no_default')
    settings = ps.load_settings_file()
    old_val = settings.get(key)
    settings[key] = ps.DEFAULT_SETTINGS[key]
    if not ps.save_settings_file(settings):
        raise CommandError('save_settings_file вернул False', code='save_failed')
    return {'ok': True, 'key': key, 'old': old_val,
            'new': ps.DEFAULT_SETTINGS[key], 'applied': True}


# ---------- C: база данных ----------
def _tables(cur):
    return [r[0] for r in cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]


def h_db_info(cmd, api):
    d = _mod(api, 'plm_database')
    path = _db_path(api)
    if not path or not os.path.isfile(path):
        raise CommandError('боевая база не найдена: %s' % path, code='no_db')
    # П0.5: read-handler — строгий ro (connect_safe rw и пишет PRAGMA в заголовок).
    con = d._ro_connect(path)
    try:
        n = len(_tables(con.cursor()))
    finally:
        con.close()
    return {'ok': True, 'db': path, 'size_mb': round(os.path.getsize(path) / 1048576, 1),
            'tables': n, 'writable': _is_writable(path)}


def h_db_stats(cmd, api):
    d = _mod(api, 'plm_database')
    path = _db_path(api)
    con = d._ro_connect(path)
    counts = {}
    try:
        cur = con.cursor()
        for n in _tables(cur):
            try:
                counts[n] = cur.execute('SELECT COUNT(*) FROM [%s]' % n).fetchone()[0]
            except Exception:  # noqa: BLE001
                counts[n] = None
    finally:
        con.close()
    return {'ok': True, 'db': path, 'count': len(counts), 'tables': counts}


def h_db_tables(cmd, api):
    d = _mod(api, 'plm_database')
    path = _db_path(api)
    con = d._ro_connect(path)
    out = {}
    try:
        cur = con.cursor()
        names = _tables(cur)          # ВАЖНО: материализуем ДО вложенных PRAGMA
        for n in names:
            out[n] = [r[1] for r in cur.execute('PRAGMA table_info([%s])' % n).fetchall()]
    finally:
        con.close()
    return {'ok': True, 'count': len(out), 'tables': out}


def h_db_query(cmd, api):
    d = _mod(api, 'plm_database')
    q = (cmd.get('query') or '').strip()
    if not q:
        raise CommandError('нет query')
    low = q.lower().lstrip()
    if not low.startswith('select'):
        raise CommandError('разрешён только SELECT', code='not_select')
    limit = max(1, min(int(cmd.get('limit') or 100), 5000))
    con = d._ro_connect(_db_path(api))
    try:
        cur = con.cursor()
        cur.execute(q)
        cols = [c[0] for c in cur.description] if cur.description else []
        rows = cur.fetchmany(limit)
    finally:
        con.close()
    return {'ok': True, 'columns': cols, 'rows': [list(r) for r in rows],
            'returned': len(rows), 'limit': limit}


def h_db_doctor(cmd, api):
    d = _mod(api, 'plm_database')
    return {'ok': True, 'doctor': d.doctor(db_path=_db_path(api), as_json=True)}


def h_db_backup(cmd, api):
    d = _mod(api, 'plm_database')
    return {'ok': True, 'backup': str(d.backup())}


def h_db_repair(cmd, api):
    d = _mod(api, 'plm_database')
    dry = not bool(cmd.get('apply'))
    res = d.repair(db_path=_db_path(api), dry_run=dry, quiet=True)
    return {'ok': True, 'dry_run': dry, 'result': str(res)[:2000]}


def h_db_view(cmd, api):
    d = _mod(api, 'plm_database')
    con = d._ro_connect(_db_path(api))
    try:
        t = cmd.get('table')
        limit = max(1, min(int(cmd.get('limit') or 20), 200))
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        if t and t not in tables:
            raise CommandError('нет таблицы: %s' % t, code='no_table')
        out = {}
        for tb in ([t] if t else tables[:5]):
            cur = con.execute('SELECT * FROM "%s" LIMIT %d' % (tb, limit))
            cols = [c[0] for c in cur.description]
            out[tb] = [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        con.close()
    return {'ok': True, 'view': out}


def h_db_export(cmd, api):
    d = _mod(api, 'plm_database')
    con = d._ro_connect(_db_path(api))
    try:
        data = {}
        for (t,) in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
            cur = con.execute('SELECT * FROM "%s" LIMIT %d' % (t, max(1, min(int(cmd.get('limit') or 1000), 10000))))
            cols = [c[0] for c in cur.description]
            data[t] = [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        con.close()
    rep = os.path.join(HERE, 'reports')
    os.makedirs(rep, exist_ok=True)
    out = os.path.join(rep, 'db_export_%s.json' % time.strftime('%Y-%m-%d_%H%M%S'))
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    return {'ok': True, 'file': out, 'tables': len(data), 'applied': True}


# ---------- D: логи/окно ----------
def _log_dir():
    """Папка логов: дома — общий D:\\AI\\tmp\\log\\plm_reader, на чужой машине — рядом (как engine.py).

    Приём переносимости дома: если D:\\AI\\tmp\\log нет — пишем в <папка программы>\\log.
    """
    home = os.path.join('D:', os.sep, 'AI', 'log', 'plm_reader')
    if os.path.isdir(os.path.join('D:', os.sep, 'AI', 'log')):
        return home
    return os.path.join(HERE, 'log')


def h_log_list(cmd, api):
    out = []
    for d in (_log_dir(), HERE):
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.lower().endswith(('.log', '.txt')):
                    p = os.path.join(d, f)
                    out.append({'name': f, 'dir': d, 'size': os.path.getsize(p),
                                'mtime': os.path.getmtime(p)})
    out.sort(key=lambda x: x['mtime'], reverse=True)
    return {'ok': True, 'count': len(out), 'logs': out[:50]}


def h_log_tail(cmd, api):
    n = max(1, min(int(cmd.get('lines') or 50), 2000))
    name = cmd.get('name')
    if not name:
        r = h_log_list({}, api)
        if not r['logs']:
            raise CommandError('логов не найдено', code='no_logs')
        name, d = r['logs'][0]['name'], r['logs'][0]['dir']
    else:
        d = cmd.get('dir') or _log_dir()
    path = os.path.join(d, name)
    if not os.path.isfile(path):
        raise CommandError('лог не найден: %s' % path, code='no_log')
    with open(path, encoding='utf-8', errors='replace') as fh:
        lines = fh.readlines()
    return {'ok': True, 'file': path, 'total_lines': len(lines),
            'returned': min(n, len(lines)), 'lines': [x.rstrip('\n') for x in lines[-n:]]}


def h_window_state(cmd, api):
    """window_state — снимок состояния: настройки + база + идёт ли скан."""
    ps = api._ps
    settings = ps.load_settings_file()
    state = _mods(api).get('_scan', {'running': False})
    return {'ok': True, 'scan_running': state.get('running', False),
            'db': _db_path(api), 'folders': settings.get('folders', []),
            'recurse': settings.get('recurse'),
            'latest_only': settings.get('latest_only'),
            'show_limit': settings.get('show_limit'),
            'settings_count': len(settings)}


# ---------- E: операции через движок ----------
def _capture(fn, *args, **kwargs):
    """Вызвать функцию движка, перехватив её stdout (исполнитель = сам движок)."""
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            fn(*args, **kwargs)
        except SystemExit as ex:
            BR._log("capture_systemexit", ok=False, detail=str(ex), level="WARN")
            raise
        except Exception as exc:  # noqa: BLE001
            buf.write('\n[ошибка] %s: %s' % (type(exc).__name__, exc))
    return buf.getvalue()


def h_op_where(cmd, api):
    model = cmd.get('model')
    if not model:
        raise CommandError('нет model')
    return {'ok': True, 'model': model, 'out': _capture(_mod(api, 'engine').do_where, model)}


def h_op_tree(cmd, api):
    model = cmd.get('model')
    if not model:
        raise CommandError('нет model')
    depth = int(cmd.get('depth') or 4)
    return {'ok': True, 'model': model, 'depth': depth,
            'out': _capture(_mod(api, 'engine').do_tree, model, depth)}


def h_op_changes(cmd, api):
    n = int(cmd.get('n') or 40)
    return {'ok': True, 'n': n, 'out': _capture(_mod(api, 'engine').do_changes, n)}


def h_op_check(cmd, api):
    return {'ok': True, 'out': _capture(_mod(api, 'engine').do_check, None)}


def h_scan_start(cmd, api):
    """scan_start — запустить скан (write; фоном, не блокирует API)."""
    import threading
    eng = _mod(api, 'engine')
    settings = api._ps.load_settings_file()
    roots = cmd.get('roots') or settings.get('folders') or []
    max_mb = settings.get('max_size_mb', 8)
    state = _mods(api).setdefault('_scan', {'running': False, 'log': ''})

    def _run():
        state['running'] = True
        try:
            state['log'] = _capture(eng.scan_to_base, roots, max_mb, 0, None,
                                    full=bool(cmd.get('full')),
                                    exclude=settings.get('exclude') or [],
                                    recurse=settings.get('recurse', True),
                                    latest_only=settings.get('latest_only', True))
        finally:
            state['running'] = False

    with _SCAN_LOCK:
        if state['running']:
            return {'ok': False, 'cmd': 'scan_start', 'error': 'скан уже идёт'}
        state['running'] = True
    threading.Thread(target=_run, name='plm_scan', daemon=True).start()
    return {'ok': True, 'started': True, 'roots': roots, 'max_mb': max_mb}


def h_scan_status(cmd, api):
    state = _mods(api).get('_scan', {'running': False, 'log': ''})
    return {'ok': True, 'running': state.get('running', False),
            'tail': (state.get('log') or '')[-2000:]}


def h_purge_rollback(cmd, api):
    """З5: восстановление файлов из _purge_backup строго по плану (dry — план, apply — исполнение)."""
    eng = _mod(api, 'engine')
    pid = cmd.get('plan_id')
    if not pid:
        raise CommandError('нет plan_id')
    dry = bool(cmd.get('dry', True))
    if not dry and not cmd.get('apply'):
        raise CommandError('purge_rollback: исполнение требует apply=true (dry=true — только план)')
    try:
        rep = eng.rollback_purge(pid, dry=dry, root=cmd.get('root'), backup_dir=cmd.get('backup_dir'))
    except ValueError as exc:
        raise CommandError(str(exc), code='bad_plan_id')
    except FileNotFoundError as exc:
        raise CommandError(str(exc), code='no_plan')
    return {'ok': True, 'report': rep}


def h_backfill_media(cmd, api):
    d = _mod(api, 'plm_database')
    return {'ok': True, 'counters': d.backfill_media(db_path=_db_path(api))}


def _worker_phases(raw):
    if not raw or raw == 'all':
        return ('A1', 'A2', 'B')
    if isinstance(raw, (list, tuple)):
        items = [str(x).strip().upper() for x in raw]
    else:
        items = [x.strip().upper() for x in str(raw).split(',')]
    phases = tuple(x for x in items if x in ('A1', 'A2', 'B'))
    return phases or ('A1', 'A2', 'B')


def h_db_worker_diagnose(cmd, api):
    w = _mod(api, 'plm_db_worker')
    return {'ok': True, 'diagnose': w.diagnose(_db_path(api))}


def h_db_worker_run(cmd, api):
    w = _mod(api, 'plm_db_worker')
    apply = bool(cmd.get('apply'))
    phases = _worker_phases(cmd.get('phases'))
    batch = max(1, min(int(cmd.get('batch') or 300), 5000))
    res = w.run(_db_path(api), phases=phases, apply=apply, batch=batch,
                urn_root=(cmd.get('urn') or None))
    return {'ok': True, 'apply': apply, 'phases': list(phases),
            'batch': batch, 'result': res}


def h_analog_index_status(cmd, api):
    w = _mod(api, 'analog_index_worker')
    return w.status(_db_path(api))


def h_analog_index_run(cmd, api):
    w = _mod(api, 'analog_index_worker')
    apply = bool(cmd.get('apply'))
    batch = max(1, min(int(cmd.get('batch') or 400), 5000))
    if not apply:
        return {'ok': False, 'error': 'analog_index_run: нужен apply=true'}
    res = w.run(_db_path(api), batch=batch, rebuild=bool(cmd.get('rebuild')))
    return {'ok': True, 'apply': apply, 'batch': batch, 'result': res}


def h_geo_index_status(cmd, api):
    # V237 (A2): состояние blended-индекса (sim_geo) и FTS
    w = _mod(api, 'geo_similarity_worker')
    return w.status(_db_path(api))


def h_geo_index_run(cmd, api):
    w = _mod(api, 'geo_similarity_worker')
    apply = bool(cmd.get('apply'))
    batch = max(1, min(int(cmd.get('batch') or 400), 5000))
    if not apply:
        return {'ok': False, 'error': 'geo_index_run: нужен apply=true'}
    res = w.run(_db_path(api), batch=batch, rebuild=bool(cmd.get('rebuild')))
    return {'ok': True, 'apply': apply, 'batch': batch, 'result': res}


def h_geo_similar(cmd, api):
    w = _mod(api, 'geo_similarity_worker')
    return w.top_similar(cmd.get('model') or '', int(cmd.get('top') or 10), _db_path(api))


def _scheduler():
    parent = os.path.dirname(HERE)
    if parent not in sys.path:
        sys.path.insert(0, parent)
    import plm_scheduler
    return plm_scheduler


def h_schedule_list(cmd, api):
    return _scheduler().list_schedule()


def h_schedule_status(cmd, api):
    return _scheduler().state()


def h_schedule_set(cmd, api):
    partial = {k: cmd.get(k) for k in ("enabled", "time", "days", "mode",
                                       "recalc_indexes", "quiet_hours", "work_hours")
               if cmd.get(k) is not None}
    return _scheduler().set_schedule(partial)


def h_schedule_run(cmd, api):
    sid = str(cmd.get('id') or '')
    if not sid:
        return {'ok': False, 'error': 'нужен id задания'}
    if not cmd.get('apply'):
        return {'ok': False, 'error': 'schedule_run: нужен apply=true'}
    return _scheduler().run_now(sid)


def h_rules_list(cmd, api):
    return BR.rules_list(_bridge_paths(cmd, api), cmd.get("rules_doc"), cmd.get("stats"), cmd.get("engine"), cmd.get("errors"))

def h_rules_preview(cmd, api):
    return BR.rules_preview(cmd.get("rule") or {}, cmd.get("engine"), cmd.get("errors"))

def h_rules_check(cmd, api):
    return BR.rules_check(_bridge_paths(cmd, api), cmd.get("rules_doc"), cmd.get("engine"), cmd.get("validate"))

def h_analog_search(cmd, api):
    return BR.analog_search(cmd.get("model"), int(cmd.get("top") or 10), cmd.get("format") or "json", _bridge_paths(cmd, api), cmd.get("search"), cmd.get("csv"))

def h_analog_index(cmd, api):
    return BR.analog_index(cmd.get("action") or "status", _bridge_paths(cmd, api), int(cmd.get("batch") or 400), bool(cmd.get("rebuild")), bool(cmd.get("apply")), cmd.get("status_func"), cmd.get("run_func"), cmd.get("stop_func"))

def h_health(cmd, api):
    return BR.health(_bridge_paths(cmd, api), cmd.get("http_probe"), cmd.get("schema_version"), cmd.get("coverage"), cmd.get("geo_coverage"), cmd.get("stop_files"), cmd.get("rules_doc"), cmd.get("processes"), cmd.get("mapping_ok"))

def build_api(base_dir=None, log=None):
    """Собрать API PLM Reader (21 команда A-E)."""
    api = AgentApi(name='plm_reader', version=_version(), base_dir=base_dir, log=log)
    api._ps = _load('plm_settings')
    # A
    api.add('status', h_status, doc='состояние: версия, файл/число настроек, база')
    # B
    api.add('settings_get', h_settings_get, doc='настройки (key|все)', meta={'key': 'строка|пусто'})
    api.add('settings_spec', h_settings_spec, doc='реестр настроек (группы/типы)')
    api.add('settings_set', h_settings_set, doc='ЗАПИСАТЬ настройку (apply; бэкап)',
            read=False, meta={'key': 'строка', 'value': 'по типу', 'apply': 'true'})
    api.add('settings_reset', h_settings_reset, doc='настройка к умолчанию (apply)',
            read=False, meta={'key': 'строка', 'apply': 'true'})
    # C
    api.add('db_info', h_db_info, doc='путь/размер/таблицы/writable')
    api.add('db_stats', h_db_stats, doc='счётчики по таблицам')
    api.add('db_tables', h_db_tables, doc='таблицы с колонками')
    api.add('db_query', h_db_query, doc='ТОЛЬКО SELECT (limit)',
            meta={'query': 'SQL SELECT', 'limit': 'число'})
    api.add('db_view', h_db_view, doc='снимок строк таблиц (read)',
            meta={'table': 'имя|пусто', 'limit': 'число|20'})
    api.add('db_export', h_db_export, doc='JSON-дамп в reports/ (write, нужен apply)',
            read=False, meta={'apply': 'true', 'limit': 'число|1000'})
    api.add('db_doctor', h_db_doctor, doc='аудит базы (write, нужен apply)',
            read=False, meta={'apply': 'true'})
    api.add('db_backup', h_db_backup, doc='бэкап базы (write, нужен apply)',
            read=False, meta={'apply': 'true'})
    api.add('db_repair', h_db_repair, doc='починка (dry-run по умолчанию)', read=False,
            meta={'apply': 'true'})
    # D
    api.add('log_list', h_log_list, doc='какие логи есть')
    api.add('log_tail', h_log_tail, doc='последние N строк',
            meta={'name': 'файл|пусто', 'lines': 'число'})
    api.add('window_state', h_window_state, doc='снимок состояния')
    # E
    api.add('op_where', h_op_where, doc='где используется модель', meta={'model': 'имя'})
    api.add('op_tree', h_op_tree, doc='состав вниз', meta={'model': 'имя', 'depth': 'число'})
    api.add('op_changes', h_op_changes, doc='журнал изменений', meta={'n': 'число'})
    api.add('op_check', h_op_check, doc='актуально/нужен скан')
    api.add('scan_start', h_scan_start, doc='запустить скан (apply; фоном)', read=False,
            meta={'roots': 'список|из настроек', 'full': 'bool', 'apply': 'true'})
    api.add('scan_status', h_scan_status, doc='идёт ли скан')
    api.add('purge_rollback', h_purge_rollback,
            doc='З5: восстановление из _purge_backup строго по плану (dry — план, apply — исполнение)',
            read=False, meta={'plan_id': 'строка', 'dry': 'bool|true', 'apply': 'true',
                              'root': 'путь|пусто', 'backup_dir': 'путь|пусто'})
    api.add('backfill_media', h_backfill_media, doc='добор превью в таблицу media (write)',
            read=False, meta={'apply': 'true'})
    # F. ПРЕВЬЮ-РАБОТНИК (V227): тот же движок, что CLI/HTTP/UI — единый источник
    api.add('db_worker_diagnose', h_db_worker_diagnose,
            doc='превью: без превью/в кэше/сироты (read)')
    api.add('db_worker_run', h_db_worker_run,
            doc='превью-работник: A1/A2/B (apply=true для записи)', read=False,
            meta={'apply': 'true', 'phases': 'A1,A2,B|all', 'batch': 'число|300',
                  'urn': 'путь|пусто'})
    # G. ИНДЕКСАТОР ПОДПИСЕЙ (V235): тот же движок, что CLI/HTTP/UI — единый источник
    api.add('analog_index_status', h_analog_index_status,
            doc='индекс аналогов: состояние и счётчики (read)')
    api.add('analog_index_run', h_analog_index_run,
            doc='индекс аналогов: пересчёт подписей (apply=true для записи)', read=False,
            meta={'apply': 'true', 'batch': 'число|400', 'rebuild': 'bool'})
    # V237 (Этап A2): blended-индекс sim_geo + FTS — тот же движок, что CLI/HTTP/UI
    api.add('geo_index_status', h_geo_index_status,
            doc='A2: состояние blended-индекса (sim_geo) и FTS (read)')
    api.add('geo_index_run', h_geo_index_run,
            doc='A2: blended-отпечатки + наполнение FTS (apply=true для записи)', read=False,
            meta={'apply': 'true', 'batch': 'число|400', 'rebuild': 'bool'})
    api.add('geo_similar', h_geo_similar,
            doc='A2: blended-топ по готовым отпечаткам (read)',
            meta={'model': 'модель', 'top': 'число|10'})
    api.add('schedule_list', h_schedule_list, doc='суточное расписание PLM (read)')
    api.add('schedule_status', h_schedule_status, doc='V239: состояние расписания скана (read)', read=True)
    api.add('schedule_set', h_schedule_set, doc='V239: профиль расписания скана (apply)',
            read=False, meta={'enabled': 'bool', 'time': 'HH:MM', 'days': '1..7',
                              'mode': 'normal|full', 'apply': 'true'})
    api.add('schedule_run', h_schedule_run, doc='запустить задание расписания (apply)',
            read=False, meta={'id': 'sched-...', 'apply': 'true'})
    # V236 bridge commands: rules, analog search, analog-index, health — тот же движок.
    api.add('rules-list', h_rules_list, doc='список правил (read)')
    api.add('rules-preview', h_rules_preview, doc='текст правила (read)', meta={'rule': 'объект'})
    api.add('rules-check', h_rules_check, doc='валидность правил и schema (read)')
    api.add('analog-search', h_analog_search, doc='аналоги по модели, JSON/CSV (read)',
            meta={'model': 'имя', 'top': 'число|10', 'format': 'json|csv'})
    api.add('analog-index', h_analog_index, doc='индекс аналогов: start/status/stop/rebuild',
            read=False, meta={'action': 'start|status|stop|rebuild', 'apply': 'true',
                              'batch': 'число|400', 'rebuild': 'bool'})
    api.add('health', h_health, doc='самодиагностика PLM Reader (read)')
    return api


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:  # noqa: BLE001
        pass
    a = build_api()
    print('PLM API: команд →', len(a.schema()))
    for c in a.schema():
        print('  %-16s %s%s' % (c['cmd'], c['doc'], '  [WRITE]' if c['write'] else ''))



