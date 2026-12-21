# -*- coding: utf-8 -*-
r"""test_scheduler_v259.py — V259: планировщик и сетевые корни `Z:` (Вариант A).

Проверяется БЕЗ открытия Z: (закон §4.2): только классификация корней и гейт флага.
1) без гейта — scan берёт только D:-корни (прежнее поведение);
2) по параметру `allow_network_db` — Z:-корни допускаются и флаг
   `PLM_ALLOW_NETWORK_DB=1` выставлен ДО записи (дом флага — engine.network_blocked);
3) узел без дома Агента — фолбэк на `plm_web_api` (тот же контракт `scan_start`);
4) миграция старой схемы сетевой базы `7 -> 12` на песочной БД: после миграции
   есть колонка `health.regen_state` (симптом краха: `no such column: regen_state`).
Выход: 0 — ок, 1 — провал. Тест по одному (скриптовый sys.exit).
"""
import os
import sys
import tempfile
import types
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
PLM = os.path.dirname(HERE)

TEMP_ROOT = os.environ.get("TEMP") or tempfile.gettempdir()
SANDBOX = Path(TEMP_ROOT) / "kilo" / "sched_v259"
SANDBOX.mkdir(parents=True, exist_ok=True)

# Песочница задаётся ДО импортов (conftest-канон): боевые settings/журнал не пишутся.
os.environ["PLM_SETTINGS"] = str(SANDBOX / "s.json")
os.environ["PLM_LOG"] = str(SANDBOX)
os.environ.pop("PLM_ALLOW_NETWORK_DB", None)

sys.path.insert(0, PLM)
import engine                      # дом флага — engine.py из проекта, не пакет Агента
import plm_database as db
import plm_settings as s
import plm_scheduler as PS

FAILS = []
CAPTURED = []
PS.SCHED_FILE = SANDBOX / "plm_schedule.json"
settings_file = SANDBOX / "s.json"


def check(name, cond, note=""):
    if cond:
        print("OK " + name + ((" | " + note) if note else ""))
    else:
        FAILS.append("%s%s" % (name, (" (%s)" % note) if note else ""))
        print("FAIL " + name + ((" | " + note) if note else ""))


def fake_nav(name):
    mod = types.ModuleType(name)
    def scan_start(roots=None, full=False, max_mb=8):
        CAPTURED.append([str(r) for r in (roots or [])])
        return {"ok": True, "msg": "FAKE"}
    mod.scan_start = scan_start
    sys.modules[name] = mod
    return mod


agent_settings = types.ModuleType("settings")
agent_settings.get = lambda k, d=None: {"scan_roots": [r"D:\AI\PROBA\models"]}.get(k, d)
sys.modules["settings"] = agent_settings
fake_nav("plm_nav_api")

# ── 1) без гейта: только D:, флаг не выставляется ──
s.merge_settings({"allow_network_db": False, "folders": [r"Z:\PTC\Work"]}, path=str(settings_file), augment=True)
CAPTURED.clear()
PS._run_task_impl("scan")
check("без_гейта_корни_только_D", CAPTURED and all(str(x).upper().startswith("D:") for x in CAPTURED[0]), str(CAPTURED[:1]))
check("без_гейта_флаг_не_выставлен", os.environ.get("PLM_ALLOW_NETWORK_DB") != "1")

# ── 2) по параметру settings.json: Z: допускается, флаг выставлен до записи ──
s.merge_settings({"allow_network_db": True}, path=str(settings_file), augment=True)
CAPTURED.clear()
PS._run_task_impl("scan")
check("по_параметру_Z_допущена", CAPTURED and any(str(x).upper().startswith("Z:") for x in CAPTURED[0]), str(CAPTURED[:1]))
check("флаг_engine_до_записи", os.environ.get("PLM_ALLOW_NETWORK_DB") == "1")
check("корень_агента_сохранён", any(str(x).upper().startswith("D:") for x in CAPTURED[0]), str(CAPTURED[:1]))

# ── 3) узел без дома Агента: фолбэк на plm_web_api ──
sys.modules["plm_nav_api"] = None            # import plm_nav_api -> ImportError
fake_nav("plm_web_api")
CAPTURED.clear()
PS._run_task_impl("scan")
check("фолбэк_на_plm_web_api", CAPTURED and any(str(x).upper().startswith("Z:") for x in CAPTURED[0]), str(CAPTURED[:1]))

# ── 4) миграция старой схемы сетевой базы 7 -> 12 (песочная БД, Z: не трогается) ──
import sqlite3
sandbox_db = SANDBOX / "plm_reader.db"
con = sqlite3.connect(str(sandbox_db))
con.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
con.execute("CREATE TABLE IF NOT EXISTS health (path TEXT, model TEXT, regen INTEGER, "
            "reg_status TEXT, inactive INTEGER, geom_rev TEXT)")   # состояние v7: без regen_state
con.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', '7')")
con.commit()
con.close()
was, became = db.migrate(str(sandbox_db), quiet=True)
check("миграция_7_в_12", was == 7 and became == 12, "%s -> %s" % (was, became))
con = sqlite3.connect(str(sandbox_db))
col_names = [c[1] for c in con.execute("PRAGMA table_info(health)").fetchall()]
try:
    con.execute("SELECT regen_state FROM health LIMIT 1").fetchall()
    ok_q = True
except sqlite3.OperationalError as e:
    ok_q = False
    check("запрос_regen_state", False, str(e))
finally:
    con.close()
check("health.regen_state_после_миграции", "regen_state" in col_names, ",".join(col_names))
check("запрос_regen_state_работает", ok_q)

# ── 5) классификация гейта (дом правила — engine), Z: не открывается ──
NET_DB = r"Z:\PTC\CREO-START\plm_reader\db\plm_reader.db"
os.environ.pop("PLM_ALLOW_NETWORK_DB", None)
check("engine_блокирует_сетевую_базу_без_флага", engine.network_blocked(NET_DB))
os.environ["PLM_ALLOW_NETWORK_DB"] = "1"
check("engine_пропускает_по_флагу", not engine.network_blocked(NET_DB))

print("RESULT: " + ("ALL OK" if not FAILS else "FAILS=%d" % len(FAILS)))
sys.exit(1 if FAILS else 0)
