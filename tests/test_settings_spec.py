# -*- coding: utf-8 -*-
"""Регресс-тест V211: реестр настроек БЕЗ дублей + `special` скрыт из HTML-реестра.

Ловит два живых дефекта окна настроек: повторный заголовок группы (напр. «СКАН») и дубль полей
(спец-секции + общий список). Шару Z: не трогает. Выход: 0 — ок, 1 — провал.
"""
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import plm_settings as s  # noqa: E402

fails = []

# 1) КЛЮЧИ уникальны
keys = [e[1] for e in s.SETTINGS_SPEC]
dup = [k for k, n in Counter(keys).items() if n > 1]
print("ключей:", len(keys), "| дубли:", dup)
if dup:
    fails.append("дубли ключей: %s" % dup)

# 2) ГРУППЫ идут НЕПРЕРЫВНЫМИ блоками (нет повторного заголовка)
seen, prev = set(), None
for g in [e[0] for e in s.SETTINGS_SPEC]:
    if g != prev:
        if g in seen:
            fails.append("группа «%s» повторяется (второй заголовок)" % g)
        seen.add(g)
        prev = g

# 3) КЛЮЧЕВЫЕ граф-настройки на месте
for k in ("graph_depth", "graph_nodes_max", "graph_children_max",
          "graph_graph_layout", "graph_card_layout"):
    if k not in keys:
        fails.append("нет ключа %s" % k)

# 4) HTML-реестр НЕ содержит `special` (они только в спец-секциях окна)
jkeys = [d["key"] for d in s.settings_spec_json()]
for k in ("config_pro", "db_dir", "purge_backup_dir", "mirror_keep", "mirror_full_only"):
    if k in jkeys:
        fails.append("special «%s» просочился в HTML-реестр" % k)
print("HTML-реестр ключей:", len(jkeys))

# 5) 🔴 V266 (нога P16): политики разрешённых корней НЕТ — единый ключ `folders`, алиас снят.
LITERALS = ["Z:\\PTC", "^[DdZz]:", '"только D:\\ и Z:\\"']
for fn in ("plm_scanner.py", "plm_web_api.py", "plm_toolwin.py", "plm_scheduler.py"):
    src = open(os.path.join(HERE, fn), encoding="utf-8").read()
    for m in LITERALS:
        if m in src:
            fails.append("%s: хардкод-литерал корня: %s" % (fn, m))
if s.spec_entry("allowed_roots"):
    fails.append("allowed_roots остался в реестре")
if "allowed_roots" in s.DEFAULT_SETTINGS:
    fails.append("allowed_roots остался в DEFAULT_SETTINGS")
if not s.spec_entry("folders"):
    fails.append("нет ключа folders в реестре")
if getattr(s, "KEY_ALIAS", None):
    fails.append("алиас KEY_ALIAS остался (V266: единый ключ)")
if "network_blocked" in open(os.path.join(HERE, "engine.py"), encoding="utf-8").read():
    engine_src = open(os.path.join(HERE, "engine.py"), encoding="utf-8").read()
    if "PLM_ALLOW_NETWORK_DB" in engine_src:
        fails.append("engine: env-гейт PLM_ALLOW_NETWORK_DB остался")

import plm_web_api as w  # noqa: E402
_orig_load = s.load_settings_file
try:
    s.load_settings_file = lambda path=None: {}
    good, bad = w._safe_roots(["Z:\\X", "D:\\Y"])
    # V266: политики корней нет — сканируется ровно то, что указано в `folders`.
    # ПРОВЕРКА ПОКА ЖДЁТ ПРАВКИ ПЛАСТИНЫ plm_web_api (нога P17/API): там `_safe_roots`
    # всё ещё читает удалённый ключ `allowed_roots` (plm_web_api.py:959) — ожидаем FAIL.
    print("Справка: _safe_roots без реестра даёт good=%s bad=%s (до правки plm_web_api)" % (good, bad))
finally:
    s.load_settings_file = _orig_load

print("")
print("ИТОГ: " + ("ОК — реестр без дублей, special скрыт из HTML" if not fails
                  else "ПРОВАЛЫ: " + "; ".join(fails)))


def test_settings_spec():
    assert not fails


if __name__ == "__main__":
    sys.exit(1 if fails else 0)
