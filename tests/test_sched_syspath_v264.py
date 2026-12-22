# -*- coding: utf-8 -*-
"""Регресс V264 (22.12.2026, слово владельца): прокси `/plm/*` обязан добавлять
дом проекта PLM Reader в sys.path ПЕРЕД импортом plm_scheduler (иначе
`No module named 'plm_scheduler'` на вкладке «Планировщик»).

Тест читает только файлы и память: `Z:` не адресуется, живой Агент не трогается.
Выход: 0 — ок, 1 — провал.
"""
import re
import sys

AGENT = r"D:\AI\tools\agent"
sys.path.insert(0, AGENT)

import plm_nav_api as nav

FAILS = []


def check(name, cond, note=""):
    if cond:
        print("OK " + name + ((" | " + note) if note else ""))
    else:
        FAILS.append(name)
        print("FAIL " + name + ((" | " + note) if note else ""))


# 1) репро исходной ошибки: без дома проекта в sys.path импорт падает
save = list(sys.path)
sys.path[:] = [p for p in sys.path if "plm_reader" not in p]
try:
    import plm_scheduler  # noqa
    check("репро: без plm_reader в sys.path должен быть ImportError", False, "импорт прошёл unexpected")
except ImportError as e:
    check("репро исходной ошибки", "No module named" in str(e), str(e))
sys.path[:] = save

# 2) хелпер добавляет дом перед импортом и резолвит модуль
ps = nav._sched()
check("_sched() резолвит plm_scheduler из дома проекта",
      str(getattr(ps, "__file__", "")).replace("\\", "/").endswith("plm_reader/plm_scheduler.py"),
      str(getattr(ps, "__file__", "?")))
check("_sched() добавил PLM_DIR в sys.path", str(nav.PLM_DIR) in sys.path, str(nav.PLM_DIR))

# 3) статическое правило: прямой `import plm_scheduler` — только внутри _sched(),
#    все ручки /api/plm/schedule* идут через _sched()
src = open(AGENT + r"\plm_nav_api.py", encoding="utf-8").read()
check("прямых импортов plm_scheduler вне _sched() нет", src.count("import plm_scheduler") == 1)
check("вставки sys.path в _sched() перед импортом",
      src.find("def _sched()") != -1
      and src.find("sys.path.insert(0, str(PLM_DIR))") > src.find("def _sched()")
      and src.find("sys.path.insert(0, str(PLM_DIR))") < src.find("import plm_scheduler"))
n_handles = len(re.findall(r"PS = _sched\(\)", src))
check("ручки /api/plm/schedule* используют _sched()", n_handles == 4, "handles=%d" % n_handles)

# 4) read-only: schedule читается без записей и без Z:
try:
    res = ps.list_schedule()
    check("list_schedule — dict (read-only)", isinstance(res, dict), "записей=%s" % len(res))
except Exception as e:
    check("list_schedule — dict (read-only)", False, str(e))

print("RESULT: " + ("ALL OK" if not FAILS else "FAILS=%d" % len(FAILS)))
sys.exit(1 if FAILS else 0)
