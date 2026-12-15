# -*- coding: utf-8 -*-
"""Регресс-тест V209 (P1), обновлён V242: каждый модуль импортируется АВТОНОМНО (чистый процесс).

РАНЬШЕ список был списком из 23 модулей и устарел (в корне 35+). Теперь список строится
СЧЁТЧИКОМ с диска по факту папки проекта, тест не может «отстать» от состава.
Путь — от файла теста, а не от старого дома Агента. Шару Z: не трогает (только импорт).
Выход: 0 — ок, 1 — провал.
"""
import os
import subprocess
import sys

CREATE = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Python\SKILL_python_hidden_run.md §3
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MODULES = sorted(x[:-3] for x in os.listdir(HERE)
                 if x.endswith(".py") and x != "__init__.py" and x != "run_all_tests.py")

fails = []
for m in MODULES:
    try:
        r = subprocess.run([sys.executable, "-c", "import " + m], cwd=HERE,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", creationflags=CREATE, timeout=120)
    except subprocess.TimeoutExpired:
        print("%-26s FAIL (таймаут 120 с)" % m)
        fails.append("%s: таймаут" % m)
        continue
    ok = (r.returncode == 0)
    print("%-26s %s" % (m, "OK" if ok else "FAIL"))
    if not ok:
        tail = (r.stderr or "").strip().splitlines()
        fails.append("%s: %s" % (m, tail[-1] if tail else "?"))

print("")
print("ИТОГ: " + ("ВСЁ ОК — все %d модулей автономны" % len(MODULES)
                  if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))
sys.exit(1 if fails else 0)
