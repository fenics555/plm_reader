# -*- coding: utf-8 -*-
"""Тест V236 (обновлён V242): витрина PLM раздаётся из ОДНОГО дома — ui/plm внутри проекта.

Проверяет:
  • plm_http читает статику из дома ui/plm, web_ui — только fallback, когда дома нет;
  • раздаваемый /plm/ не содержит старой шапки «Агент v16» и содержит вкладки rules/analogs;
  • тот же файл читается мокрым хэндлером (без живого порта).
Выход: 0 — ок, 1 — провал.
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import plm_home as PH  # noqa: E402
import plm_http as H  # noqa: E402

fails = []


def check(name, ok, val=""):
    if not ok:
        fails.append("%s — %s" % (name, val))
    else:
        print("OK   %s — %s" % (name, val))


home = os.path.join(HERE, "ui", "plm")
check("один дом витрины", H.ui_dir() == home, H.ui_dir())
check("дом существует", os.path.isdir(home), home)

orig_home = PH.UI_HOME
PH.UI_HOME = os.path.join(HERE, "_нет_такого_дома")
check("fallback на web_ui", H.ui_dir() == os.path.join(HERE, "web_ui"), H.ui_dir())
PH.UI_HOME = orig_home

inst = object.__new__(H.Handler)
inst.wfile = io.BytesIO()
inst.requestline = "GET /plm/ HTTP/1.1"
inst.request_version = "HTTP/1.1"
inst.close_connection = True
inst.log_message = lambda *a, **k: None
inst._static("index.html")
served = inst.wfile.getvalue().decode("utf-8", "replace")
check("шапка без Агент v16", "Агент v16" not in served, (served.splitlines()[5] if len(served.splitlines()) > 5 else ""))
check("вкладка Правила", 'data-mode="rules"' in served)
check("вкладка Аналоги", 'data-mode="analogs"' in served)
inst.wfile = io.BytesIO()
inst._static("plm.js")
check("plm.js из дома", b"fetch(" in inst.wfile.getvalue())

print("")
print("ИТОГ: " + ("OK" if not fails else "ПРОВАЛ"))
for f in fails:
    print("  " + f)
sys.exit(1 if fails else 0)
