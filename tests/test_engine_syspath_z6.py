# -*- coding: utf-8 -*-
r"""Z-6 (27.12.2026): `import engine` обязан резолвиться в `plm_reader\engine.py`,
а не в одноимённый пакет Агента `tools\agent\engine` (collision — plm_scanner.py:36-38).

Метод — СВОЙ subprocess: в родительском процессе `engine` мог уже быть в sys.modules
(другие тесты/conftest), поэтому in-process резолв недостоверен; subprocess даёт чистый
процесс с контролируемым порядком sys.path (agent→plm_reader, как в живом процессе).
Файлы читает, память моделирует; БД/Creo/Z: не трогает; песочница PLM_SANDBOX=1.
Выход: 0 — ок, 1 — провал.
"""
import importlib.util
import os
import re
import subprocess
import sys

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
PLM = os.path.dirname(TESTS_DIR)
AGENT = r"D:\AI\tools\agent"
ENGINE_PLM = os.path.normcase(os.path.join(PLM, "engine.py"))

if len(sys.argv) > 2 and sys.argv[1] == "--z6-child":
    # Чистый процесс: порядок agent→plm_reader (как в живом).
    sys.path[:] = [p for p in sys.path if os.path.normcase(p) not in (os.path.normcase(PLM), os.path.normcase(TESTS_DIR))]
    sys.path.insert(0, AGENT)
    sys.path.append(PLM)
    mode = sys.argv[2]
    if mode == "control":  # без гарантии — контроль конфликта: имя уходит в пакет Агента
        spec = importlib.util.find_spec("engine")
        print("RESOLVED=" + os.path.normcase(getattr(spec, "origin", "") or ""))
    else:
        try:
            importlib.import_module(mode)  # точка входа: её канонический insert(0) и есть гарантия
        except Exception as e:
            print("ENTRY_IMPORT_FAIL=" + mode + " | " + repr(e))
            sys.exit(3)
        print("PATH0=" + os.path.normcase(sys.path[0]))
        eng = importlib.import_module("engine")
        print("RESOLVED=" + os.path.normcase(getattr(eng, "__file__", "") or ""))
    sys.exit(0)

os.environ["PLM_SANDBOX"] = "1"
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
FAILS = []

def check(name, cond, note=""):
    if cond:
        print("OK " + name + ((" | " + note) if note else ""))
    else:
        FAILS.append(name)
        print("FAIL " + name + ((" | " + note) if note else ""))

def run_child(mode):
    r = subprocess.run([sys.executable, "-X", "utf8", os.path.abspath(__file__), "--z6-child", mode],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=os.environ.copy(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=120)
    out = {}
    for line in (r.stdout or "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return r.returncode, out

# 1) Контроль конфликта: в живом порядке (agent первым) имя `engine` уходит в пакет Агента.
rc, out = run_child("control")
check("контроль: без гарантии `engine` резолвится в пакет Агента",
      rc == 0 and out.get("RESOLVED", "").startswith(os.path.normcase(AGENT)),
      out.get("RESOLVED", "?"))

# 2) Точки входа: после их импорта чистый процесс резолвит `engine` в plm_reader\engine.py.
existing = []
for name in ("plm_http.py", "plm_reader.py", "plm_web_api.py", "plm_cli.py", "plm_gui.py", "plm_scanner.py"):
    path = os.path.join(PLM, name)
    if not os.path.exists(path):
        print("FACT " + name + ": файл отсутствует — зафиксировано, не тестируется")
        continue
    existing.append(name)
    src = open(path, encoding="utf-8").read()
    ins_m = re.search(r"^\s*sys\.path\.insert\(0, (?:HERE|str\(PLM_DIR\))\)", src, re.M)
    check(name + ": каноническая вставка sys.path на уровне модуля", ins_m is not None,
          "insert@%d" % (ins_m.start() if ins_m else -1))
    if name == "plm_scanner.py":
        # plm_scanner не делает поимённого `import engine`: движок грузится по пути файла
        # под своим именем (plm_scanner.py:38-50, Z-3B) — ветка статическая, по порядку строк.
        eng_name_m = re.search(r'_ENGINE_NAME = "plm_reader_engine"', src)
        load_m = re.search(r'spec_from_file_location\((?:"plm_reader_engine"|_ENGINE_NAME), ENGINE_FILE\)', src)
        check(name + ": движок грузится по пути файла под именем plm_reader_engine",
              eng_name_m is not None and load_m is not None,
              "load@%d" % (load_m.start() if load_m else -1))
        if ins_m is not None and load_m is not None:
            check(name + ": вставка стоит до загрузки движка по пути файла",
                  ins_m.start() < load_m.start(),
                  "insert@%d engine_load@%d" % (ins_m.start(), load_m.start()))
        continue
    m_engine = re.search(r"^\s*import engine\b", src, re.M)
    if ins_m is not None and m_engine is not None:
        check(name + ": вставка стоит до поимённого `import engine`", ins_m.start() < m_engine.start(),
              "insert@%d engine_import@%d" % (ins_m.start(), m_engine.start()))
    rc, out = run_child(name[:-3])
    check(name + ": чистый процесс — импорт точки входа", rc == 0, out.get("ENTRY_IMPORT_FAIL", ""))
    check(name + ": чистый процесс — `engine` = plm_reader\\engine.py",
          out.get("RESOLVED", "") == ENGINE_PLM, out.get("RESOLVED", "?"))
    if out.get("PATH0"):
        check(name + ": точка входа подняла plm_reader на позицию 0",
              out["PATH0"] == os.path.normcase(PLM), out["PATH0"])

if FAILS:
    sys.exit(1)
print("ИТОГ: зелёный")
