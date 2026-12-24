# -*- coding: utf-8 -*-
r"""test_blueprint_v268.py — песочный тест Blueprint-карты (V268, Этап 7).

Песочница задаётся ДО импорта модулей (conftest-паттерн): боевые settings.json и
журнал не пишутся. Боевая БД — только ro-COUNT. Z: не трогается (§4.2): узел 3 обязан
дать честный статус без check(), если settings содержит Z:-цель. Пути проверок — из
HERE/окружения, без литералов D:\.
"""
import io
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMP_ROOT = os.environ.get("TEMP") or tempfile.gettempdir()
SANDBOX = os.path.join(TEMP_ROOT, "kilo", "pytest_plm")
os.makedirs(SANDBOX, exist_ok=True)
settings_copy = os.path.join(SANDBOX, "settings.json")
original = os.path.join(HERE, "settings", "settings.json")
if os.path.isfile(original):
    import shutil
    shutil.copy2(original, settings_copy)
os.environ["PLM_SETTINGS"] = settings_copy
os.environ["PLM_LOG"] = SANDBOX

sys.path.insert(0, HERE)
import plm_web_api as api

FAILS = []
TOTAL = [0]


def check(name, cond, detail=""):
    TOTAL[0] += 1
    status = "OK" if cond else "FAIL"
    print("%-44s %s %s" % (name, status, detail))
    if not cond:
        FAILS.append(name)


class FakeHandler:
    def __init__(self):
        self.wfile = io.BytesIO()
        self.headers_out = []
        self.code = None

    def send_response(self, code):
        self.code = code

    def send_header(self, name, value):
        self.headers_out.append((name, value))

    def end_headers(self):
        pass

    def send_error(self, code, msg=""):
        self.wfile.write(("%s %s" % (code, msg)).encode("utf-8"))


# 1. blueprint_status(): контур 4 узлов и Z-guard
d = api.blueprint_status(force=True)
check("blueprint_status возвращает ok", bool(d.get("ok")))
nodes = d.get("nodes") or []
check("узлов ровно 4", len(nodes) == 4, "fakt=%d" % len(nodes))
names = [n.get("node") for n in nodes]
check("имена 4 узлов конвейера",
      names == ["Склад Creo", "Единая БД и связи", "Обновление на шару",
                "Выгрузка на сайт / Пакеты"], str(names))
n2 = nodes[1] if len(nodes) > 1 else {}
check("узел 2: счётчики по 4 таблицам", all(k in (n2.get("metrics") or {})
      for k in ("snapshots", "links", "media", "mesh_blobs")))
n3 = nodes[2] if len(nodes) > 2 else {}
tgt = str(((n3.get("metrics") or {}).get("update_target") or "")).upper()
check("узел 3: Z-target (shara) ne проверяется агентом",
      tgt.startswith("Z:") and "агент не проверяет" in str(n3.get("status") or "")
      and "check" not in (n3.get("metrics") or {}))
# 2. TTL-кэш (P3/P10): второй вызов = тот же объект, сбой не кэшируется
d2 = api.blueprint_status()
check("кэш 60с: второй вызов возвращает снимок", d2 is d)
orig_one = api._one


def _boom(sql, args=()):
    raise RuntimeError("sandbox-p10")


api._one = _boom
d3 = api.blueprint_status(force=True)
cache_after_fail = api._BP_CACHE.get("data")
api._one = orig_one
check("сбой-ответ не пишется в кэш (P10)", cache_after_fail is d
      and any("сбой" in str(n.get("status") or "") for n in d3.get("nodes") or []))
# 3. HTTP-ручка через handle_get
inst = FakeHandler()
ok = api.handle_get(inst, "/api/plm/blueprint", {})
body = inst.wfile.getvalue().decode("utf-8", "replace")
data = json.loads(body) if body else {}
check("ручка GET /api/plm/blueprint отвечает True+JSON", ok and data.get("ok")
      and len(data.get("nodes") or []) == 4, body[:60])
# 4. UI: 4 блока и кнопки (свежие маркеры plm.js/index.html/plm.css)
js = open(os.path.join(HERE, "ui", "plm", "plm.js"), encoding="utf-8").read()
html = open(os.path.join(HERE, "ui", "plm", "index.html"), encoding="utf-8").read()
css = open(os.path.join(HERE, "ui", "plm", "plm.css"), encoding="utf-8").read()
check("вкладка 'Карта работы' в шапке", 'data-mode="map"' in html)
check("UI: приёмник ручки + рендер", "loadMap" in js and "renderBp" in js
      and "api('/api/plm/blueprint')" in js)
check("UI: три блока карточки", all(s in js for s in ("Что здесь", "Что нажать",
      "Какой результат")))
check("UI: 4 кнопки-действия", all(s in js for s in ("Просканировать новые",
      "Открыть Топ-сборки", "Проверить / Обновить шару", "Пакеты обмена"))
      and "data-bp-act" in js)
check("UI: шпаргалка 3 шага", "как работать с карточкой детали" in js
      and "<ol>" in js)
check("UI: лампочка и стрелки потока", "bpLamp" in js and "bp-arrow" in css and ".bp-" in css)
# 5. Гейт JS-баланса без литералов D:\
tools_dir = os.path.dirname(HERE)
jb = os.path.join(tools_dir, "AUDIT_PROGRAMM", "check", "js_balance.py")
if os.path.isfile(jb):
    r = subprocess.run([sys.executable, jb, os.path.join(HERE, "ui", "plm", "plm.js")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=60)
    check("гейт js_balance.py (RC 0)", r.returncode == 0, (r.stdout or r.stderr or "").strip()[:80])
else:
    check("гейт js_balance.py доступен", False, "НЕТ ДАННЫХ: %s" % jb)

print("")
print("ИТОГ: %d/%d" % (TOTAL[0] - len(FAILS), TOTAL[0]))
sys.exit(0 if not FAILS else 1)
