# -*- coding: utf-8 -*-
r"""plm_logger.py — V242: сквозной структурированный лог PLM Reader по подслоям.

ЗАКОН (владелец 15.12.2026): каждая операция инструмента пишется одной строкой JSONL
по подслоям: db, scanner, worker, bridge_api, bridge_cli, bridge_http, ui, scheduler.
Поля строки: ts, layer, level, op, ms, ok, detail (+ program, sublayer, err_kind, run_id, pid, host).

Хранение: `D:\AI\tmp\log\plm_reader\layers\<sublayer>.jsonl` (по файлу на подслой),
ротация — ежедневная (перенос строки в `<sublayer>.jsonl.<YYYY-MM-DD>`),
глубина — `log_retention_days` (по умолчанию 7, `settings/settings.json`), автоматическая
очистка записей старше порога при записи и при вызове `cleanup()`.

Двойная запись: строка уходит и в общий журнал дома (`home_log`, слой PLM) с полем
`sublayer`, если модуль дома доступен; на чужой машине — только локальный JSONL.

Выход: `emit()` ничего не печатает; при сбое записи — ОДНОКРАТНЫЙ фолбэк по счётчику
`_STATE`: строка в stderr и, если мост доступен, в общий журнал дома через `_home`
(под `pythonw` stderr не виден, поэтому дом — второй обязательный канал).
`read()` — список строк; `stats()` — счётчики.
"""
import atexit
import json
import os
import socket
import sys
import time

_SELF_DIR = os.path.dirname(os.path.abspath(__file__))
if _SELF_DIR not in sys.path:
    sys.path.insert(0, _SELF_DIR)

import plm_home as _H

HERE = _H.HOME
TOOLS_DIR = _H.TOOLS_DIR
AGENT_DIR = _H.AGENT_DIR

SUBLAYERS = ("db", "scanner", "worker", "bridge_api", "bridge_cli",
             "bridge_http", "ui", "scheduler", "updater")
LEVELS = ("ERROR", "WARN", "ACTION", "INFO")
DEFAULT_RETENTION_DAYS = 7
PROGRAM = "plm_reader"

LOG_DIR = _H.LOG_DIR
LAYER_DIR = os.path.join(LOG_DIR, "layers")
LOCK_FILE = os.path.join(LAYER_DIR, ".write.lock")

_STATE = {"emits": 0, "last_clean": 0.0}

LOCK_TIMEOUT = 2.0        # окно ожидания межпроцессного lock при записи
LOCK_STALE = 30.0         # осиротевший lock старше этого порога считается снятым


def _claim(stale=LOCK_STALE):
    """Межпроцессный файловый lock (O_EXCL) — аналог plm_scheduler._claim().
    Одна запись/ротация JSONL в момент времени: 8765, 8767 и CLI-воркеры пишут в один
    подслой, без lock строки перемешиваются, а ротация перезаписывает чужие строки."""
    try:
        os.makedirs(LAYER_DIR, exist_ok=True)
        fd = os.open(LOCK_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return LOCK_FILE
    except FileExistsError:
        try:
            if time.time() - os.path.getmtime(LOCK_FILE) > stale:
                os.remove(LOCK_FILE)
                fd = os.open(LOCK_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return LOCK_FILE
        except OSError as exc:                     # журнал сам себя писать не может — фолбэк (stderr + дом), первый случай
            _STATE["lock_stale_err"] = _STATE.get("lock_stale_err", 0) + 1
            if _STATE["lock_stale_err"] == 1:
                try:
                    sys.stderr.write("plm_logger WARN lock_stale: %s\n" % exc)
                except Exception:                  # noqa: BLE001
                    pass
                try:                               # V276: stderr под pythonw не виден — дом; _home→home_log, рекурсии нет
                    _home("db", "WARN", "lock_stale", str(exc), "", "")
                except Exception:                  # noqa: BLE001
                    pass
            return None
        return None
    except OSError as exc:
        _STATE["lock_create_err"] = _STATE.get("lock_create_err", 0) + 1
        if _STATE["lock_create_err"] == 1:
            try:
                sys.stderr.write("plm_logger ERROR lock_create: %s\n" % exc)
            except Exception:                      # noqa: BLE001
                pass
            try:                                   # V276: stderr под pythonw не виден — дом (без рекурсии)
                _home("db", "ERROR", "lock_create", str(exc), "", "")
            except Exception:                      # noqa: BLE001
                pass
        return None


def _acquire(timeout=LOCK_TIMEOUT, stale=LOCK_STALE):
    t0 = time.time()
    while True:
        lock = _claim(stale)
        if lock:
            return lock
        if time.time() - t0 >= timeout:
            return None
        time.sleep(0.05)


def _release(lock):
    try:
        if lock:
            os.remove(lock)
    except OSError:
        pass

_ERR_KINDS = (
    ("NET_TIMEOUT", ("timeout", "таймаут", "connect", "нет ответа")),
    ("DB_SQL", ("sqlite", "sql", "база", "database", "locked")),
    ("AUTH_PERM", ("403", "401", "прав", "permission", "token")),
    ("CONTRACT", ("контракт", "contract", "schema", "нет хендл")),
    ("PARSE_IO", ("parse", "парсинг", "read", "чтени", "файл")),
    ("RUNTIME", ("упал", "exception", "крах", "ошиб")),
)


def err_kind(text, ok=True):
    """Единая классификация сбоя (CORE\\SKILL_core_home_log_and_diag.md §1)."""
    if ok:
        return "OK"
    s = (text or "").lower()
    for kind, marks in _ERR_KINDS:
        if any(m in s for m in marks):
            return kind
    return "RUNTIME"


def retention_days():
    try:
        import plm_settings
        v = int(plm_settings.load_settings_file().get("log_retention_days")
                or DEFAULT_RETENTION_DAYS)
        return max(1, min(365, v))
    except Exception:                                      # noqa: BLE001
        return DEFAULT_RETENTION_DAYS


def active_layers():
    try:
        import plm_settings
        raw = plm_settings.load_settings_file().get("log_layers") or []
        got = [x for x in (SUBLAYERS if not raw else [str(x).strip() for x in raw]) if x in SUBLAYERS]
        return got or list(SUBLAYERS)
    except Exception:                                      # noqa: BLE001
        return list(SUBLAYERS)


def _home(sublayer, level, op, detail, err_kind, run_id):
    """Мягкий мост в общий журнал дома; молча, если модуля нет."""
    try:
        if AGENT_DIR not in sys.path:
            sys.path.insert(0, AGENT_DIR)
        import home_log as h
        h.emit("PLM", level, PROGRAM, "plm.%s" % sublayer, detail,
               sublayer=sublayer, op=op, err_kind=err_kind, run_id=run_id)
    except Exception:                                      # noqa: BLE001
        pass


def _run_id():
    try:
        if AGENT_DIR not in sys.path:
            sys.path.insert(0, AGENT_DIR)
        import home_log as h
        return h.get_run_id() or ""
    except Exception:                                      # noqa: BLE001
        return ""


def _row(sublayer, level, op, ms, ok, detail):
    return {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "layer": "PLM",
        "sublayer": sublayer if sublayer in SUBLAYERS else "db",
        "level": level if level in LEVELS else "INFO",
        "op": str(op or "")[:120],
        "ms": int(ms or 0),
        "ok": bool(ok),
        "detail": str(detail or "")[:300],
        "program": PROGRAM,
        "err_kind": err_kind(detail, ok),
        "run_id": _run_id(),
        "pid": os.getpid(),
        "host": socket.gethostname(),
    }


def emit(sublayer, level, op, ms=0, ok=True, detail=""):
    """Одна строка журнала подслоя. Никогда не бросает (лог не роняет операцию)."""
    try:
        row = _row(sublayer, level, op, ms, ok, detail)
        os.makedirs(LAYER_DIR, exist_ok=True)
        path = os.path.join(LAYER_DIR, "%s.jsonl" % row["sublayer"])
        line = json.dumps(row, ensure_ascii=False)
        _append(path, line)
        _STATE["emits"] += 1
        _home(row["sublayer"], row["level"], row["op"], row["detail"],
             row["err_kind"], row["run_id"])
        if _STATE["emits"] % 200 == 1:
            cleanup()
        return row
    except Exception:                                      # noqa: BLE001
        return None


def _append(path, line):
    lock = _acquire()
    try:
        with open(path, "a", encoding="utf-8") as f:
            try:
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except Exception:                              # noqa: BLE001
                pass                                       # локальный lock — только страховка
            f.write(line + "\n")
    except Exception as exc:                               # noqa: BLE001 — emit отсюда невозможен (рекурсия), фолбэк: stderr + дом
        _STATE["append_err"] = _STATE.get("append_err", 0) + 1
        if _STATE["append_err"] == 1:
            try:
                sys.stderr.write("plm_logger ERROR append: %s\n" % exc)
            except Exception:                              # noqa: BLE001
                pass
            try:                                           # V276: под pythonw stderr не виден; _home → home_log.emit, не emit/_append — рекурсии нет
                sl = os.path.basename(path)[:-6]
                _home(sl if sl in SUBLAYERS else "db", "ERROR", "append", str(exc), "", "")
            except Exception:                              # noqa: BLE001
                pass
    finally:
        _release(lock)


def _rotate_if_needed(days):
    """Ежедневная ротация: строки старше `days` уходят из живого файла в архив, архивы
    старше порога удаляются. Возвращает (archived, deleted)."""
    archived = deleted = 0
    cutoff = time.time() - days * 86400
    for name in sorted(os.listdir(LAYER_DIR)) if os.path.isdir(LAYER_DIR) else []:
        if not name.endswith(".jsonl"):
            continue
        path = os.path.join(LAYER_DIR, name)
        base = name[:-6]
        rows, keep = [], []
        try:
            with open(path, encoding="utf-8") as f:
                rows = [x for x in f if x.strip()]
        except Exception:                                  # noqa: BLE001
            continue
        fresh, stale = [], []
        for line in rows:
            try:
                row = json.loads(line)
                stamp = time.mktime(time.strptime(str(row.get("ts"))[:19], "%Y-%m-%dT%H:%M:%S"))
            except Exception:                              # noqa: BLE001
                stale.append(line)
                continue
            (stale if stamp < cutoff else fresh).append(line)
        if stale:
            arch = os.path.join(LAYER_DIR, "%s.jsonl.%s" % (base, time.strftime("%Y-%m-%d")))
            with open(arch, "a", encoding="utf-8") as f:
                f.writelines(stale)
            with open(path, "w", encoding="utf-8") as f:
                f.writelines(fresh)
            archived += len(stale)
    for name in sorted(os.listdir(LAYER_DIR)) if os.path.isdir(LAYER_DIR) else []:
        if ".jsonl." not in name:
            continue
        fp = os.path.join(LAYER_DIR, name)
        try:
            if os.path.getmtime(fp) < cutoff:
                os.remove(fp)
                deleted += 1
        except Exception:                                  # noqa: BLE001
            pass
    return archived, deleted


def cleanup(days=None):
    """Ротация + очистка записей старше `log_retention_days` (по умолчанию 7).
    Под межпроцессным lock: без него перезапись живого файла съедает строки другой ноги."""
    d = int(days or retention_days())
    _STATE["last_clean"] = time.time()
    lock = _acquire(timeout=LOCK_TIMEOUT)
    if not lock:
        return (0, 0)                          # другой процесс уже ротирует — не спорим
    try:
        return _rotate_if_needed(d)
    except Exception:                                      # noqa: BLE001
        return (0, 0)
    finally:
        _release(lock)


def read(sublayer=None, level=None, errors_only=False, limit=200, since=None):
    """Чтение журнала по подслою/уровню. `errors_only` — только ok=false (или ERROR)."""
    if time.time() - _STATE["last_clean"] > 86400:
        cleanup()                          # retention работает и при отсутствии writes (раз в сутки)
    if not os.path.isdir(LAYER_DIR):
        return []
    layers = [sublayer] if sublayer in SUBLAYERS else list(SUBLAYERS)
    out = []
    for name in sorted(os.listdir(LAYER_DIR)):
        if not name.endswith(".jsonl"):
            continue
        base = name[:-6]
        if sublayer and base != sublayer:
            continue
        try:
            with open(os.path.join(LAYER_DIR, name), encoding="utf-8") as f:
                lines = [x for x in f if x.strip()]
        except Exception:                                  # noqa: BLE001
            continue
        rows = []
        for line in lines:
            try:
                row = json.loads(line)
            except Exception:                              # noqa: BLE001
                continue
            if errors_only and row.get("ok") and row.get("level") != "ERROR":
                continue
            if level and row.get("level") != level:
                continue
            if since and str(row.get("ts", ""))[:10] < since:
                continue
            rows.append(row)
        out.extend(rows[-limit:])
    out.sort(key=lambda r: str(r.get("ts", "")))
    return out[-limit:] if limit else out


def stats():
    layers = {}
    for name in sorted(os.listdir(LAYER_DIR)) if os.path.isdir(LAYER_DIR) else []:
        if not name.endswith(".jsonl"):
            continue
        try:
            with open(os.path.join(LAYER_DIR, name), encoding="utf-8") as f:
                lines = [x for x in f if x.strip()]
        except Exception:                                  # noqa: BLE001
            continue
        errs = sum(1 for x in lines if '"ok": false' in x or '"ok":false' in x)
        layers[name[:-6]] = {"rows": len(lines), "errors": errs}
    return {"dir": LAYER_DIR, "retention_days": retention_days(),
            "layers": active_layers(), "counts": layers}


def flush():
    try:
        cleanup()
    except Exception:                                      # noqa: BLE001
        pass


atexit.register(flush)
