# -*- coding: utf-8 -*-
"""test_ui_settings_and_logs_v242.py (Этап 4) — настройки витрины 8765 + просмотрщик логов /plm/.

Проверяет:
  * статику: agent/ui/index.html + ui_settings.js (форма настроек), app.js (стартовый экран),
    plm_reader/ui/plm (вкладка «Логи», фильтр «Только ошибки»);
  * node --check для ui_settings.js и plm.js (если есть node);
  * ЖИВЫЕ ручки 8765: GET/POST /api/ui/settings (roundtrip), GET /api/plm/logs?errors_only=1.
Выход: 0 — ок, 1 — провал.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

BASE = "http://127.0.0.1:8765"
HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # plm_reader
AG = os.path.join(os.path.dirname(HOME), "agent")
AG_UI = os.path.join(AG, "ui")
PLM_UI = os.path.join(HOME, "ui", "plm")
fails = []
tk = ""


def call(path, body=None, method=None, token=None):
    hdr = {"X-Token": token if token is not None else tk, "Content-Type": "application/json"}
    req = urllib.request.Request(BASE + path,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers=hdr, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.getcode(), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return "ERR", str(e).encode()


def jcall(path, body=None, method=None):
    code, raw = call(path, body, method)
    try:
        return code, json.loads(raw.decode("utf-8"))
    except Exception:
        return code, {}


def check(ok, label, info=""):
    print(("OK  " if ok else "FAIL ") + label + ((" | " + info) if info else ""))
    if not ok:
        fails.append(label)


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


# ── 1. Статика: форма настроек витрины ──
idx = _read(os.path.join(AG_UI, "index.html"))
uiset = _read(os.path.join(AG_UI, "ui_settings.js"))
appjs = _read(os.path.join(AG_UI, "app.js"))
check(os.path.isfile(os.path.join(AG_UI, "ui_settings.js")), "есть agent/ui/ui_settings.js")
check("/api/ui/settings" in uiset, "ui_settings.js зовёт /api/ui/settings")
check(all(('id="uiset-' + x + '"') in idx for x in
          ("start", "hours", "limit", "refresh", "stream", "retention", "save")),
      "index.html: поля формы uiset-* (старт/глубина/частота/поток/retention)")
# V251 (слово владельца 17.12.2026): Река/Роза — вкладки окна PLM, стартовый экран пульта —
# обзор (устаревшее сохранённое значение river -> overview). Проверки сверены с фактом.
check('value="overview"' in idx and "Река времени" in idx,
      "стартовый экран по умолчанию — Обзор (Река — вкладка PLM)")
check('data-tab="settings"' in idx, "есть вкладка Настройки")
check("maybeStartScreen" in appjs and "/api/ui/settings" in appjs and "'overview'" in appjs,
      "app.js: авто-открытие стартового экрана по настройкам (fallback — Обзор)")

# ── 2. Статика: вкладка «Логи» в /plm/ ──
plm_idx = _read(os.path.join(PLM_UI, "index.html"))
plm_js = _read(os.path.join(PLM_UI, "plm.js"))
check('data-mode="logs"' in plm_idx, "plm index.html: вкладка Логи")
check("loadLogs" in plm_js and "/api/plm/logs" in plm_js, "plm.js: loadLogs → /api/plm/logs")
check("errors_only" in plm_js and "log-errors" in plm_js, "plm.js: фильтр «Только ошибки»")
check("log-ret" in plm_js and "глубина хранения" in plm_js, "plm.js: показ глубины хранения")

# ── 3. node --check ──
node = shutil.which("node")
if node:
    for p, lbl in ((os.path.join(AG_UI, "ui_settings.js"), "ui_settings.js"),
                   (os.path.join(PLM_UI, "plm.js"), "plm.js")):
        r = subprocess.run([node, "--check", p], capture_output=True, text=True)
        check(r.returncode == 0, "node --check " + lbl, (r.stderr or "").strip()[:120])
else:
    print("SKIP node --check (node не найден)")

# ── 4. Живые ручки 8765 ──
try:
    d = json.load(open(os.path.join(AG, "login.json"), encoding="utf-8"))
    code, raw = call("/login", {"login": d.get("login") or "", "password": d.get("password") or ""})
    tk = json.loads(raw.decode("utf-8")).get("token") or ""
except Exception as e:
    tk = ""
    print("вход: %s" % e)

if not tk:
    check(False, "вход по agent/login.json", "нет токена (витрина 8765 не поднята?)")
else:
    code, j = jcall("/api/ui/settings")
    st = j.get("settings") if isinstance(j, dict) else None
    check(code == 200 and j.get("ok") is True and isinstance(st, dict),
          "GET /api/ui/settings", "code=%s" % code)
    check(isinstance(st, dict) and st.get("start_screen") in ("river", "flower", "overview"),
          "start_screen — допустимое значение", str(st.get("start_screen") if isinstance(st, dict) else ""))
    check(isinstance(j, dict) and isinstance(j.get("retention_days"), int),
          "retention_days приходит числом", str(j.get("retention_days") if isinstance(j, dict) else ""))

    # roundtrip: временно ставим overview + 48ч, затем возвращаем как было
    orig_screen = (st or {}).get("start_screen") or "river"
    orig_hours = (st or {}).get("river_hours")
    code, j2 = jcall("/api/ui/settings", {"start_screen": "overview", "river_hours": 48}, "POST")
    st2 = j2.get("settings") if isinstance(j2, dict) else {}
    check(code == 200 and j2.get("ok") and st2.get("start_screen") == "overview" and int(st2.get("river_hours")) == 48,
          "POST /api/ui/settings применяет start_screen/river_hours",
          "code=%s screen=%s hours=%s" % (code, st2.get("start_screen"), st2.get("river_hours")))
    jcall("/api/ui/settings", {"start_screen": orig_screen, "river_hours": orig_hours}, "POST")
    code, j3 = jcall("/api/ui/settings")
    check(j3.get("settings", {}).get("start_screen") == orig_screen,
          "roundtrip восстановил start_screen", str(j3.get("settings", {}).get("start_screen")))

    code, jl = jcall("/api/plm/logs?errors_only=1&limit=20")
    rows = jl.get("rows") if isinstance(jl, dict) else None
    check(code == 200 and jl.get("ok") is True and isinstance(rows, list),
          "GET /api/plm/logs?errors_only=1", "code=%s count=%s" % (code, jl.get("count") if isinstance(jl, dict) else "?"))
    check(isinstance(jl, dict) and isinstance(jl.get("retention_days"), int),
          "логи: retention_days числом", str(jl.get("retention_days") if isinstance(jl, dict) else ""))
    bad = [r for r in (rows or []) if not ((r.get("ok") is False) or r.get("level") == "ERROR")]
    check(isinstance(rows, list) and len(bad) == 0, "errors_only: только ошибочные записи",
          "не-ошибок=%d" % len(bad))

print("\nИТОГ: " + ("ОК — настройки витрины и логи готовы" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))
sys.exit(0 if not fails else 1)
