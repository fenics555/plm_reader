# -*- coding: utf-8 -*-
"""test_scheduler_v239.py — планировщик скана V239: расчёт next_run_at, защита от повтора
в те же сутки, отказ в рабочие часы, API расписания. Реальный обход Z: НЕ выполняется:
Z: только имитируется (roots/guard), задачи пайплайна — заглушки."""
import datetime
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
PLM = os.path.dirname(HERE)
AGENT = os.path.dirname(PLM)
for _p in (PLM, AGENT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import plm_scheduler as PS
import plm_settings as s

SANDBOX = Path(tempfile.mkdtemp(prefix="plm_sched_v239_"))
PS.SCHED_FILE = SANDBOX / "plm_schedule.json"
s.SETTINGS_FILE = str(SANDBOX / "s.json")

FAILS = []
RUNS = []


def check(name, cond, note=""):
    if cond:
        print("OK " + name + ((" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL " + name + ((" | " + note) if note else ""))


def prof(**kw):
    p = {"enabled": True, "time": "02:00", "days": [1, 2, 3, 4, 5], "mode": "normal",
         "recalc": True, "quiet_hours": False, "work_hours": "09:00-18:00"}
    p.update(kw)
    return p


# ── 1) расчёт следующего запуска ──
p = prof()
n1 = PS.next_run_at(p, datetime.datetime(2026, 12, 16, 3, 30))   # чт, 02:00 прошло -> пт
check("next_run_after_time", n1 == "2026-12-17 02:00:00", n1)
n2 = PS.next_run_at(p, datetime.datetime(2026, 12, 16, 1, 30))   # чт, 02:00 не наступило
check("next_run_same_day", n2 == "2026-12-16 02:00:00", n2)
n3 = PS.next_run_at(p, datetime.datetime(2026, 12, 19, 3, 0))    # сб не в днях -> пн
check("next_run_skip_weekend", n3 == "2026-12-21 02:00:00", n3)
n4 = PS.next_run_at(prof(days=[6]), datetime.datetime(2026, 12, 16, 1, 0))  # только сб
check("next_run_only_saturday", n4 == "2026-12-19 02:00:00", n4)

# ── 2) guards: настройки из песочницы, задачи — заглушки, Z: имитация ──
PS._run_task = lambda t: RUNS.append(t) or "FAKE"
PS.busy = lambda: False
PS.z_available = lambda: True
PS.z_roots = lambda st=None: []


def clear_state():
    d = PS._read()
    d["state"] = {}
    PS._write(d)


def put_state(last_run_at):
    d = PS._read()
    d["state"] = {"last_run_at": last_run_at, "last_result": "FAKE"}
    PS._write(d)


PS.set_schedule({"enabled": True, "time": "02:00", "days": [1, 2, 3, 4, 5], "quiet_hours": False})
put_state("2026-12-16 02:00:05")
RUNS.clear()
r = PS.tick_once(datetime.datetime(2026, 12, 16, 2, 0))
check("double_run_guard", r == "skip: уже запускалось в эти сутки" and not RUNS, str(r))

clear_state()
PS.set_schedule({"quiet_hours": True, "work_hours": "01:00-03:00"})
RUNS.clear()
r = PS.tick_once(datetime.datetime(2026, 12, 16, 2, 0))
check("quiet_hours_refuse", r == "skip: рабочие часы (защита часов)" and not RUNS, str(r))

clear_state()
PS.set_schedule({"quiet_hours": False})
RUNS.clear()
r = PS.tick_once(datetime.datetime(2026, 12, 16, 2, 0))
check("quiet_off_runs", RUNS == ["scan", "build_links", "graph_build", "analog_index", "fts"], str(r))

clear_state()
PS.busy = lambda: True
RUNS.clear()
r = PS.tick_once(datetime.datetime(2026, 12, 16, 2, 0))
check("busy_guard", r == "skip: другой воркер работает" and not RUNS, str(r))
PS.busy = lambda: False

PS.z_roots = lambda st=None: ["Z:\\PTC\\Work"]
PS.z_available = lambda: False
RUNS.clear()
r = PS.tick_once(datetime.datetime(2026, 12, 16, 2, 0))
check("z_guard", r == "skip: Z: недоступна" and not RUNS, str(r))
PS.z_available = lambda: True
RUNS.clear()
r = PS.tick_once(datetime.datetime(2026, 12, 16, 2, 0))
check("z_ok_runs", bool(RUNS) and not str(r).startswith("skip"), str(r))
PS.z_roots = lambda st=None: []

# ── 3) API расписания (set_schedule) — песочница, без Z: ──
r = PS.set_schedule({"enabled": True, "time": "03:15", "days": "1-5", "mode": "full",
                     "quiet_hours": True})
check("set_schedule_ok", r.get("ok") and r.get("schedule", {}).get("schedule_time") == "03:15"
      and r["schedule"].get("days") == [1, 2, 3, 4, 5] and r["schedule"].get("mode") == "full",
      str(r.get("changed")))
check("set_schedule_bad_time", not PS.set_schedule({"time": "24:00"}).get("ok"))
check("set_schedule_bad_days", not PS.set_schedule({"days": [8]}).get("ok"))
st = PS.state()
check("state_shape", all(k in st for k in ("enabled", "schedule_time", "days", "mode",
                                           "recalc_indexes", "quiet_hours_protection",
                                           "work_hours", "last_run_at", "last_result",
                                           "next_run_at")), ",".join(sorted(st)))

# migration v3 -> v4 на песочном файле
p3 = SANDBOX / "s_v3.json"
with open(p3, "w", encoding="utf-8") as f:
    json.dump({"settings_version": 3, "max_size_mb": 24}, f)
cfg = s.load_settings_file(str(p3))
check("migration_v3_to_v4", cfg.get("settings_version") == s.CURRENT_SETTINGS_VERSION  # V266: цепочка доходит до v6
      and cfg.get("schedule_time") == s.DEFAULT_SETTINGS["schedule_time"]
      and cfg.get("schedule_days") == s.DEFAULT_SETTINGS["schedule_days"],
      str(cfg.get("settings_version")))

# run_schedule — пайплайн без реального обхода Z:
clear_state()
RUNS.clear()
r = PS.run_schedule()
check("run_pipeline_order", RUNS == ["scan", "build_links", "graph_build", "analog_index", "fts"], str(r))
st = PS.state()
check("run_updates_state", bool(st.get("last_result")) and bool(st.get("last_run_at")), str(st.get("last_result")))

print("RESULT: " + ("ALL OK" if not FAILS else "FAILS=%d" % len(FAILS)))
sys.exit(1 if FAILS else 0)
