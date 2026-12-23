# -*- coding: utf-8 -*-
"""plm_scheduler.py — суточное расписание PLM-действий. V259: Z:-корни и запись в сетевую
базу узла — только по явному гейту `allow_network_db` (settings) / `PLM_ALLOW_NETWORK_DB=1`
(дом флага — engine); без гейта — локальная база, как раньше.

Хранение: data/plm_schedule.json. Тикер Агента/витрины plm_http запускает задания в HH:MM
один раз в сутки (V239: проверка раз в минуту; защита от повтора в те же сутки, отказ в
рабочие часы при защите часов, мягкий пропуск при недоступном Z: или занятом воркере).
V239: профиль расписания — из настроек PLM Reader (plm_settings), состояние state
(last_run_at/last_result/next_run_at/enabled/schedule_time) — в plm_schedule.json.
Задания: scan, build_links, graph_build, db_worker, auto_maintain, doctor; пайплайн V239:
scan -> links -> graph -> analog_index -> FTS.
"""
import argparse
import datetime
import json
import os
import sys
import threading
import time
from pathlib import Path

HOME = Path(__file__).resolve().parent            # V242 (Этап 2): проект самостоятельный
AGENT = Path(os.environ.get("AGENT_DIR") or (HOME.parent / "agent"))   # дом Агента — только для мостов
SCHED_FILE = HOME / "data" / "plm_schedule.json"
PLM = HOME
import plm_logger as _LOG                          # V242: журнал по подслоям (подслой scheduler)
import engine as _ENG                              # спека 2.0 (ЧАСТЬ V, п.2): активная база — один дом
DB = Path(_ENG.active_db())                        # было: локальный литерал `PLM / "db" / "plm_reader.db"`
TASKS = ("scan", "build_links", "graph_build", "db_worker", "auto_maintain", "doctor")
_LOCK = threading.Lock()
_TICK = {"thread": None, "last": ""}


def _env():
    e = dict(os.environ)
    # спека 2.0 (ЧАСТЬ V, п.2): `DB` = `engine.active_db()`, поэтому `PLM_DATA_DIR` ведёт
    # к той же активной базе; принудительного `PLM_DB` (был локальный литерал) больше нет.
    e["PLM_DATA_DIR"] = str(DB.parent)
    return e


def _read():
    try:
        d = json.loads(SCHED_FILE.read_text(encoding="utf-8-sig"))
        items = d.get("items") if isinstance(d, dict) else []
        state = d.get("state") if isinstance(d, dict) else {}
        return {"items": [x for x in (items or []) if isinstance(x, dict)],
                "state": state if isinstance(state, dict) else {}}
    except Exception:
        return {"items": [], "state": {}}


def _write(d):
    SCHED_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SCHED_FILE.with_suffix(".tmp")
    payload = {"items": d.get("items") or [], "state": d.get("state") or {}}
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    os.replace(str(tmp), str(SCHED_FILE))


def _new_id():
    return "sched-" + datetime.datetime.now().strftime("%H%M%S") + "-" + os.urandom(2).hex()


def _lock_path():
    return SCHED_FILE.parent / ".plm_schedule.lock"


def _claim():
    """Файловый lock (O_EXCL) — снимает кратный запуск при двух процессах.
    Осиротевший lock старше окна считается снятым."""
    lock = _lock_path()
    try:
        SCHED_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return lock
    except FileExistsError:
        try:
            if time.time() - os.path.getmtime(str(lock)) > 3600:
                os.remove(str(lock))
                fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return lock
        except OSError:
            return None
        return None
    except OSError:
        return None


def _release(lock):
    try:
        if lock:
            os.remove(str(lock))
    except OSError:
        pass


def list_schedule():
    d = _read()
    return {"ok": True, "items": d["items"], "tasks": list(TASKS),
            "file": str(SCHED_FILE)}


def add_schedule(hhmm, tasks):
    try:
        datetime.datetime.strptime(hhmm, "%H:%M")
    except Exception:
        return {"ok": False, "error": "время HH:MM"}
    tasks = [t for t in (tasks or []) if t in TASKS]
    if not tasks:
        return {"ok": False, "error": "выберите задачи: " + ",".join(TASKS)}
    with _LOCK:
        d = _read()
        item = {"id": _new_id(), "time": hhmm, "enabled": True, "tasks": tasks,
                "last_run": "", "last_status": "—"}
        d["items"].append(item)
        _write(d)
    return {"ok": True, "item": item, "items": d["items"]}


def remove_schedule(sid):
    with _LOCK:
        d = _read()
        old = len(d["items"])
        d["items"] = [x for x in d["items"] if x.get("id") != sid]
        _write(d)
    return {"ok": len(d["items"]) != old, "removed": sid, "items": d["items"]}


def _run_task(task):
    """Одна задача расписания + запись в журнал подслоя scheduler (V242)."""
    t0 = time.time()
    res = _run_task_impl(task)
    ok = not str(res).startswith(("FAIL", "rc="))
    _LOG.emit("scheduler", "ACTION" if ok else "ERROR", task,
              int((time.time() - t0) * 1000), ok, str(res)[:120])
    return res


def _run_task_impl(task):
    if str(AGENT) not in sys.path:
        sys.path.insert(0, str(AGENT))   # мягкий мост к дому Агента (settings, plm_nav_api)
    try:
        if task == "scan":
            st = None
            try:
                st = _plm_mod("plm_settings").load_settings_file() or {}
            except Exception:
                pass
            allow_net = os.environ.get("PLM_ALLOW_NETWORK_DB") == "1" or bool((st or {}).get("allow_network_db"))
            if allow_net and os.environ.get("PLM_ALLOW_NETWORK_DB") != "1":
                os.environ["PLM_ALLOW_NETWORK_DB"] = "1"   # дом флага — engine.network_blocked; выставить ДО записи
            roots = []
            try:
                import settings
                roots = [r for r in (settings.get("scan_roots") or []) if str(r).upper().startswith("D:")]
            except Exception:
                pass
            if allow_net:
                try:
                    roots += [r for r in (_plm_mod("plm_settings").scan_roots_of(st) or [])
                              if str(r).upper().startswith("Z:")]
                except Exception:
                    pass
            if not roots:
                roots = [r"D:\AI\PROBA\models"]
            try:
                import plm_nav_api as nav
            except Exception:
                nav = _plm_mod("plm_web_api")   # узел без дома Агента: тот же контракт скана по дому
            r = nav.scan_start(roots, full=(profile().get("mode") == "full"), max_mb=64)
            return str(r.get("msg") or r.get("error") or r)
        if task in ("build_links", "graph_build", "auto_maintain", "doctor"):
            import subprocess
            script = {"build_links": "plm_build_links.py", "graph_build": "plm_graph_build.py",
                      "auto_maintain": "plm_database.py", "doctor": "plm_database.py"}[task]
            args = [sys.executable, "-X", "utf8", str(PLM / script)]
            if task == "auto_maintain":
                args += ["migrate", "--db", str(DB)]
            elif task == "doctor":
                args += ["doctor", "--db", str(DB)]
            r = subprocess.run(args, cwd=str(PLM), env=_env(), capture_output=True,
                               text=True, timeout=900,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
            return "OK" if r.returncode == 0 else ("rc=%s %s" % (r.returncode, (tail[-1] if tail else "")))
        if task == "db_worker":
            import plm_nav_api as nav
            r = nav.worker_run(True)
            return str(r.get("msg") or r.get("error") or r)
        if task in ("analog_index", "fts"):
            import subprocess
            script = "analog_index_worker.py" if task == "analog_index" else "geo_similarity_worker.py"
            args = [sys.executable, "-X", "utf8", str(PLM / script)]
            args += (["run", "--db", str(DB)] if task == "analog_index" else ["--run", "--db", str(DB)])
            r = subprocess.run(args, cwd=str(PLM), env=_env(), capture_output=True,
                               text=True, timeout=1800,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
            return "OK" if r.returncode == 0 else ("rc=%s %s" % (r.returncode, (tail[-1] if tail else "")))
    except Exception as e:
        return "FAIL: %s" % e
    return "—"


def run_now(sid):
    d = _read()
    item = next((x for x in d["items"] if x.get("id") == sid), None)
    if not item:
        return {"ok": False, "error": "задание не найдено"}
    results = []
    for t in item.get("tasks") or []:
        results.append("%s=%s" % (t, _run_task(t)))
    status = "; ".join(results)
    with _LOCK:
        d = _read()
        for x in d["items"]:
            if x.get("id") == sid:
                x["last_run"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                x["last_status"] = status[:500]
        _write(d)
    return {"ok": True, "id": sid, "status": status}


# ── V239: профиль расписания из настроек PLM Reader + состояние state ──
PIPELINE = ("scan", "build_links", "graph_build", "analog_index", "fts")
DEFAULTS = {"enabled": False, "time": "02:00", "days": [1, 2, 3, 4, 5],
            "mode": "normal", "recalc": True, "quiet_hours": False,
            "work_hours": "09:00-18:00"}
SET_KEYS = {"enabled": "schedule_enabled", "time": "schedule_time",
            "days": "schedule_days", "mode": "schedule_scan_mode",
            "recalc_indexes": "schedule_recalc_indexes",
            "quiet_hours": "schedule_quiet_hours", "work_hours": "schedule_work_hours"}


def _plm_mod(name):
    p = str(PLM)
    if p not in sys.path:
        sys.path.insert(0, p)
    return __import__(name)


def _hhmm(s):
    try:
        h, m = str(s).split(":")
        i, j = int(h), int(m)
        if 0 <= i <= 23 and 0 <= j <= 59:
            return (i, j)
    except Exception:
        pass
    return None


def _norm_days(raw):
    # «1,2,3» или «1-5» (диапазон) -> [1,2,3,4,5]; вне 1..7 — отбрасываем.
    out = []
    if isinstance(raw, str):
        for tok in raw.split(","):
            tok = tok.strip()
            if "-" in tok:
                a, _, b = tok.partition("-")
                if a.isdigit() and b.isdigit():
                    out.extend(range(int(a), int(b) + 1))
            elif tok.isdigit():
                out.append(int(tok))
    elif isinstance(raw, list):
        for x in raw:
            if str(x).strip().isdigit():
                out.append(int(float(x)))
    return sorted({d for d in out if 1 <= d <= 7})


def profile(s=None):
    try:
        s = s if s is not None else (_plm_mod("plm_settings").load_settings_file() or {})
    except Exception:
        s = {}
    time_s = str(s.get("schedule_time") or DEFAULTS["time"]).strip()
    if not _hhmm(time_s):
        time_s = DEFAULTS["time"]
    days = _norm_days(s.get("schedule_days")) or list(DEFAULTS["days"])
    return {"enabled": bool(s.get("schedule_enabled")), "time": time_s, "days": days,
            "mode": s.get("schedule_scan_mode") if s.get("schedule_scan_mode") in ("normal", "full") else "normal",
            "recalc": bool(s.get("schedule_recalc_indexes", True)),
            "quiet_hours": bool(s.get("schedule_quiet_hours")),
            "work_hours": str(s.get("schedule_work_hours") or DEFAULTS["work_hours"])}


def z_roots(s=None):
    try:
        s = s if s is not None else (_plm_mod("plm_settings").load_settings_file() or {})
    except Exception:
        s = {}
    return [str(r) for r in (s.get("folders") or []) if str(r).upper().startswith("Z:")]


def z_available():
    """Доступность диска Z: — только проверка корня (содержимое не читается)."""
    try:
        return os.path.isdir("Z:\\")
    except Exception:
        return False


def in_work_hours(prof, now=None):
    s = str(prof.get("work_hours", ""))
    if "-" not in s:
        return False
    a, b = (_hhmm(x.strip()) for x in s.split("-", 1))
    if not a or not b:
        return False
    now = now or datetime.datetime.now()
    cur = now.hour * 60 + now.minute
    return (a[0] * 60 + a[1]) <= cur < (b[0] * 60 + b[1])


def busy():
    try:
        W = _plm_mod("plm_web_api")
        return str((W.process_status() or {}).get("status")) == "running"
    except Exception:
        return False


def next_run_at(prof=None, now=None):
    prof = prof or profile()
    now = now or datetime.datetime.now()
    hm = _hhmm(prof["time"])
    if not hm:
        return ""
    for i in range(8):
        day = now + datetime.timedelta(days=i)
        if day.isoweekday() not in prof["days"]:
            continue
        cand = day.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
        if cand > now:
            return cand.strftime("%Y-%m-%d %H:%M:%S")
    return ""


def state(s=None, now=None):
    prof = profile(s)
    st = _read().get("state") or {}
    return {"enabled": prof["enabled"], "schedule_time": prof["time"], "days": prof["days"],
            "mode": prof["mode"], "recalc_indexes": prof["recalc"],
            "quiet_hours_protection": prof["quiet_hours"], "work_hours": prof["work_hours"],
            "last_run_at": st.get("last_run_at") or "", "last_result": st.get("last_result") or "",
            "next_run_at": next_run_at(prof, now)}


def set_schedule(partial, path=None):
    """POST-настройки расписания: enabled/time/days/mode/recalc_indexes/quiet_hours/work_hours."""
    if not isinstance(partial, dict):
        return {"ok": False, "error": "ожидался dict"}
    clean = {}
    for k, v in partial.items():
        key = SET_KEYS.get(k)
        if not key:
            continue
        if k == "time":
            if not _hhmm(str(v).strip()):
                return {"ok": False, "error": "время HH:MM"}
            clean[key] = str(v).strip()
        elif k == "days":
            days = _norm_days(v)
            if not days:
                return {"ok": False, "error": "дни — список 1..7"}
            clean[key] = days
        elif k == "mode":
            if str(v) not in ("normal", "full"):
                return {"ok": False, "error": "режим: normal или full"}
            clean[key] = str(v)
        elif k == "work_hours":
            s = str(v).strip()
            if "-" not in s or not all(_hhmm(x.strip()) for x in s.split("-", 1)):
                return {"ok": False, "error": "рабочие часы HH:MM-HH:MM"}
            clean[key] = s
        else:
            clean[key] = bool(v)
    if not clean:
        return {"ok": False, "error": "нечего применять"}
    r = _plm_mod("plm_settings").merge_settings(clean, path=path, augment=False)
    if not r.get("ok"):
        return r
    return {"ok": True, "changed": r.get("changed"), "path": r.get("path"), "schedule": state()}


def _run_pipeline(now=None):
    lock = _claim()
    if lock is None:
        return "skip: кратный запуск (другой процесс держит lock)"
    try:
        prof = profile()
        tasks = list(PIPELINE[:3])
        if prof["recalc"]:
            tasks += ["analog_index", "fts"]
        results = ["%s=%s" % (t, _run_task(t)) for t in tasks]
        status = "; ".join(results)
        with _LOCK:
            d = _read()
            d["state"] = d.get("state") or {}
            d["state"]["last_run_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            d["state"]["last_result"] = status[:500]
            _write(d)
        return status
    finally:
        _release(lock)


def run_schedule(now=None):
    """Ручной «запустить по расписанию сейчас»: guards занятого воркера и недоступного Z:."""
    if busy():
        return {"ok": False, "error": "другой воркер работает — пропуск"}
    if z_roots() and not z_available():
        return {"ok": False, "error": "Z: недоступна — пропуск"}
    status = _run_pipeline(now)
    return {"ok": True, "result": status, "schedule": state(now=now)}


def tick_once(now=None):
    prof = profile()
    if not prof["enabled"]:
        return None
    now = now or datetime.datetime.now()
    if now.isoweekday() not in prof["days"]:
        return None
    if now.strftime("%H:%M") != prof["time"]:
        return None
    st = _read().get("state") or {}
    if str(st.get("last_run_at", "")).startswith(now.strftime("%Y-%m-%d")):
        return "skip: уже запускалось в эти сутки"
    if prof["quiet_hours"] and in_work_hours(prof, now):
        return "skip: рабочие часы (защита часов)"
    if busy():
        return "skip: другой воркер работает"
    if z_roots() and not z_available():
        return "skip: Z: недоступна"
    return _run_pipeline(now)


def _tick_once():
    now = datetime.datetime.now()
    hhmm = now.strftime("%H:%M")
    today = now.strftime("%Y-%m-%d")
    d = _read()
    changed = False
    for it in d["items"]:
        if not it.get("enabled", True) or it.get("time") != hhmm:
            continue
        if str(it.get("last_run", "")).startswith(today + " " + hhmm):
            continue
        sid = it.get("id")
        res = run_now(sid)
        changed = True
    return changed


def start_ticker():
    if _TICK["thread"] and _TICK["thread"].is_alive():
        return
    if os.environ.get("PLM_SCHED_TICK", "1") != "1":
        return

    def loop():
        while True:
            try:
                _tick_once()
                tick_once()
            except Exception:
                pass
            time.sleep(60)

    t = threading.Thread(target=loop, name="plm_scheduler", daemon=True)
    _TICK["thread"] = t
    t.start()


def main():
    ap = argparse.ArgumentParser(description="PLM scheduler")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--add", nargs=2, metavar=("HH:MM", "tasks"))
    ap.add_argument("--remove")
    ap.add_argument("--run-now")
    a = ap.parse_args()
    if a.list:
        print(json.dumps(list_schedule(), ensure_ascii=False, indent=2))
        return 0
    if a.add:
        print(json.dumps(add_schedule(a.add[0], a.add[1].split(",")), ensure_ascii=False, indent=2))
        return 0
    if a.remove:
        print(json.dumps(remove_schedule(a.remove), ensure_ascii=False, indent=2))
        return 0
    if a.run_now:
        print(json.dumps(run_now(a.run_now), ensure_ascii=False, indent=2))
        return 0
    print("--list | --add HH:MM task1,task2 | --remove ID | --run-now ID")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
