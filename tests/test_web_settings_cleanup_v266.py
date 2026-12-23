# -*- coding: utf-8 -*-
r"""Тест V266 (нога P18): чистка настроек — единый ключ `folders`, `allowed_roots` удалён.

Проверяет (писатели — только песочница `D:\AI\tmp`; боевые settings/settings.json и БД не трогаются):
  • `allowed_roots` отсутствует в DEFAULT_SETTINGS, SETTINGS_SPEC, _LIST_KEYS, PATH_KEYS;
  • миграция v5→v6 убирает `allowed_roots` из копии json, переносит `scan_roots` → `folders`
    без потери значений, `settings_version` = 6;
  • единый ключ: `KEY_ALIAS` отсутствует, реестр ПУТИ использует `folders`;
  • labels в SETTINGS_SPEC — русские, без имён ключей и без «умолч./факт.»;
  • plm.js: нет рендера «умолч.:»/«факт.:», делегат `.st-del` на контейнере (click + closest),
    аккордеон `📁 ГРУППА (N)` / `📂`, все 10 групп, взаимное сворачивание при раскрытии;
  • `engine.network_blocked` возвращает False, скан идёт по `folders`, `exclude` пропускается.
Выход: 0 — ок, 1 — провал.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)

PESOK = os.path.join(r"D:\AI\tmp", "plm_reader", "test_v266_%d" % os.getpid())
os.makedirs(PESOK, exist_ok=True)
os.environ["PLM_SETTINGS"] = os.path.join(PESOK, "settings_sandbox.json")
os.environ["PLM_LOG"] = PESOK
os.environ["PLM_SANDBOX"] = "1"

import plm_settings as s   # noqa: E402
import engine as E         # noqa: E402

fails = []
DEFAULT_PROD = os.path.join(HERE, "settings", "settings.json")
PROD_BEFORE = os.path.getsize(DEFAULT_PROD)


def check(name, ok, val=""):
    print("%-4s %s — %s" % ("OK" if ok else "FAIL", name, val))
    if not ok:
        fails.append(name)


# 1) allowed_roots — ни в одном реестре
check("DEFAULT_SETTINGS без allowed_roots", "allowed_roots" not in s.DEFAULT_SETTINGS)
check("SETTINGS_SPEC без allowed_roots", not any(e[1] == "allowed_roots" for e in s.SETTINGS_SPEC))
check("_LIST_KEYS без allowed_roots", "allowed_roots" not in s._LIST_KEYS)
check("PATH_KEYS без allowed_roots", "allowed_roots" not in s.PATH_KEYS)
check("spec_entry allowed_roots — пусто", not s.spec_entry("allowed_roots"))

# 2) миграция v5→v6 на копии json в песочнице
src5 = {
    "settings_version": 5,
    "folders": ["d:/ai/keep"],
    "scan_roots": ["d:/ai/repo", "d:/test"],
    "allowed_roots": ["d:"],
    "exclude": ["tmp"],
}
p5 = os.path.join(PESOK, "settings_v5.json")
with open(p5, "w", encoding="utf-8") as f:
    json.dump(src5, f)
out = s.load_settings_file(path=p5)
check("путь настроек — песочница (боевой файл не затронут)",
      os.path.abspath(s.SETTINGS_FILE) == os.path.abspath(os.environ["PLM_SETTINGS"])
      and os.path.getsize(DEFAULT_PROD) == PROD_BEFORE, s.SETTINGS_FILE)
check("миграция убрала allowed_roots", "allowed_roots" not in out)
check("scan_roots перенесён в folders без потерь",
      all(x in (out.get("folders") or []) for x in src5["scan_roots"])
      and "d:/ai/keep" in (out.get("folders") or []), out.get("folders"))
check("settings_version = 6", out.get("settings_version") == 6, out.get("settings_version"))

# 3) единый ключ: KEY_ALIAS нет, цитаты ключа — только в миграции
check("KEY_ALIAS отсутствует", getattr(s, "KEY_ALIAS", None) in (None, {}, set(), ""))
check("ключ folders — в группе ПУТИ", any(e[0] == "ПУТИ" and e[1] == "folders" for e in s.SETTINGS_SPEC))
lines = open(os.path.join(HERE, "plm_settings.py"), encoding="utf-8").read().splitlines()
i0 = next(i for i, l in enumerate(lines) if l.strip().startswith("def v5_to_v6"))
i1 = next(i for i, l in enumerate(lines) if l.strip().startswith("return {2:"))
bad = [i + 1 for i, l in enumerate(lines)
       if ('"scan_roots"' in l or '"allowed_roots"' in l) and not (i0 <= i < i1)]
check("цитаты ключов только в миграции v5-v6", not bad, bad)
check("scan_roots_of читает folders", s.scan_roots_of({"folders": ["d:/x"]}) == [s.norm_path("d:/x")],
      s.scan_roots_of({"folders": ["d:/x"]}))
check("scan_roots_of не знает legacy-ключ", not s.scan_roots_of({"scan_roots": ["d:/y"]}))

# 4) labels — русские, без дописок
bad_lab = []
for e in s.SETTINGS_SPEC:
    lab = e[2]
    if not re.search(r"[а-яё]", lab):
        bad_lab.append("%s: нет кириллицы" % e[1])
    elif e[1] in lab or "умолч." in lab or "факт." in lab or "default" in lab.lower():
        bad_lab.append("%s: дописка" % e[1])
check("labels — только русские, без дописок", not bad_lab, "; ".join(bad_lab))

# 5) plm.js — подписи и делегат
js = open(os.path.join(HERE, "ui", "plm", "plm.js"), encoding="utf-8").read()
check("plm.js: нет рендера «умолч.:»/«факт.:»", "умолч.:" not in js and "факт.:" not in js)
check("plm.js: подпись строки — только label", "st-lab\">' + esc(e.label)" in js
      and not re.search(r"st-lab\">'\s*\+\s*esc\(e\.key\)", js))
check("plm.js: делегат .st-del на контейнере", "$('content').addEventListener('click'" in js
      and "closest('.st-del')" in js)
check("plm.js: заголовок аккордеона (папочка) с числом N", "function stHead" in js and "📂 " in js and "📁 " in js)
check("plm.js: взаимное сворачивание при раскрытии",
      "function stToggle" in js and "s !== sec" in js and "classList.remove('open')" in js)

# 6) группы аккордеона — все 10
GROUPS = {"ПУТИ", "СКАН", "РАСПИСАНИЕ", "ПОКАЗ", "СБОРКА", "ПРЕВЬЮ", "ПАРАМЕТРЫ", "СТОЛБЦЫ", "БАЗА", "ЛОГ"}
got = {e[0] for e in s.SETTINGS_SPEC}
check("все 10 групп в реестре", got == GROUPS, sorted(got))

# 7) гейт дисков снят: network_blocked = False, скан по folders, exclude пропускается
check("network_blocked(s) = False", E.network_blocked("\\\\server\\share") is False)
check("network_blocked(чужая буква диска) = False", E.network_blocked("E:\\x") is False)
check("network_blocked(локальный путь) = False", E.network_blocked("D:\\AI") is False)
eng_src = open(os.path.join(HERE, "engine.py"), encoding="utf-8").read()
check("engine без гейта PLM_ALLOW_NETWORK_DB", "PLM_ALLOW_NETWORK_DB" not in eng_src)
check("engine без политики allowed_roots", "allowed_roots" not in eng_src)
roots = s.scan_roots_of({"folders": ["d:\\keep", "d:\\skipme"]})
check("корни скана = ровно folders", roots == [s.norm_path("d:\\keep"), s.norm_path("d:\\skipme")], roots)
excl = [s.norm_path("d:\\skipme")]
check("exclude пропускается при скане",
      E.excluded(s.norm_path("d:\\skipme"), excl) and not E.excluded(s.norm_path("d:\\keep"), excl))

print("")
print("ИТОГ: " + ("ОК — чистка V266 подтверждена" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))


def test_web_settings_cleanup_v266():
    assert not fails


if __name__ == "__main__":
    sys.exit(1 if fails else 0)
