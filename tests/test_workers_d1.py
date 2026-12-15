# -*- coding: utf-8 -*-
"""test_workers_d1.py — D1: вкладка «Воркеры»: workers_status + зоны по bands key_rule.json.

Только чтение (state-файлы, реестр сторожа). Зоны — дом шкалы key_rule.json, здесь — применение."""
import io
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import plm_web_api as API

fails = []


def t(name, cond, ev=""):
    print("%s %s %s" % ("OK " if cond else "FAIL", name, ev))
    if not cond:
        fails.append(name)


B = {"ge_262144": {"green_max": 45, "downshift": 85, "stop": 92},
     "le_131072": {"green_max": 45, "downshift": 70, "stop": 80}}
t("zone green", API._zone_of(B, 262144, 44.8) == "ЗЕЛЁНАЯ", API._zone_of(B, 262144, 44.8))
t("zone yellow", API._zone_of(B, 262144, 60) == "ЖЁЛТАЯ", API._zone_of(B, 262144, 60))
t("zone orange", API._zone_of(B, 262144, 86) == "ОРАНЖЕВАЯ", API._zone_of(B, 262144, 86))
t("zone red", API._zone_of(B, 262144, 93) == "КРАСНАЯ", API._zone_of(B, 262144, 93))
t("zone le131", API._zone_of(B, 131072, 71) == "ОРАНЖЕВАЯ", API._zone_of(B, 131072, 71))

res = API.workers_status()
t("workers_status ok", res.get("ok") is True, res.get("bands_error", "") + res.get("sessions_error", ""))
names = {w.get("name") for w in res.get("workers") or []}
t("workers set", {"analog_index", "scan_process", "geo", "db_worker", "features"} <= names, str(sorted(names)))
t("bands loaded", bool(res.get("bands")), str(res.get("bands")))
zs = [s.get("zone") for s in res.get("sessions") or []]
t("zones computed", any(z in ("ЗЕЛЁНАЯ", "ЖЁЛТАЯ", "ОРАНЖЕВАЯ", "КРАСНАЯ") for z in zs), str(zs[:5]))

print("TEST D1 " + ("OK" if not fails else "FAIL: " + ", ".join(fails)))
sys.exit(0 if not fails else 1)
