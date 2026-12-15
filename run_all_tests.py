# -*- coding: utf-8 -*-
r"""run_all_tests.py — runner тестов PLM Reader (V242, Этап 2; приёмка плана).

Прогоняет каждый файл `tests\test_*.py` как отдельный чистый процесс (cwd = папка проекта),
считает зелёные/красные, печатает итог `ИТОГ: N/M` и выход 0 только если всё зелёное.
Z: не трогает. Инлайн `python -c` не использует.

Режимы: `--only <подстрока>` — выбрать тесты по имени; `--quiet` — только итоги.
"""
import os
import subprocess
import sys

CREATE = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(HERE, "tests")
QUIET = "--quiet" in sys.argv
only = ""
if "--only" in sys.argv:
    only = sys.argv[sys.argv.index("--only") + 1]

files = sorted(x for x in os.listdir(TESTS) if x.startswith("test_") and x.endswith(".py"))
if only:
    files = [x for x in files if only in x]

green = 0
fails = []
for name in files:
    path = os.path.join(TESTS, name)
    r = subprocess.run([sys.executable, "-X", "utf8", path], cwd=HERE,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=CREATE, timeout=600)
    ok = (r.returncode == 0)
    green += 1 if ok else 0
    if not ok:
        tail = ((r.stdout or "") + "\n" + (r.stderr or "")).strip().splitlines()
        fails.append((name, tail[-1] if tail else "нет вывода"))
    if not QUIET:
        print("%-34s %s" % (name, "OK" if ok else "FAIL"))

print("")
print("ИТОГ: %d/%d" % (green, len(files)))
for name, why in fails:
    print("  FAIL %s — %s" % (name, why))
sys.exit(0 if not fails else 1)
