# -*- coding: utf-8 -*-
"""test_river_flower_ui.py (Этап 3, V242) — «Река времени» и «Цветок/Роза» витрины 8765.

Проверяет: статику UI (`agent/ui/river.html|flower.html` + `.js`), синтаксис JS
(`node --check`, если node есть), и ЖИВЫЕ ручки 8765 (`/api/river/events`,
`/api/river/stream?poll=1`, `/api/flower/graph`) с входом по `agent/login.json`.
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
UI = os.path.join(AG, "ui")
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


def jcall(path):
    code, raw = call(path)
    try:
        return code, json.loads(raw.decode("utf-8"))
    except Exception:
        return code, {}


def check(ok, label, info=""):
    print(("OK  " if ok else "FAIL ") + label + ((" | " + info) if info else ""))
    if not ok:
        fails.append(label)


# ── 1. Статика UI ──
for name in ("river.html", "flower.html", "river.js", "flower.js"):
    p = os.path.join(UI, name)
    check(os.path.isfile(p), "файл UI: " + name, "%d байт" % (os.path.getsize(p) if os.path.isfile(p) else 0))


def _read(name):
    try:
        with open(os.path.join(UI, name), encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


river_html, flower_html = _read("river.html"), _read("flower.html")
river_js, flower_js = _read("river.js"), _read("flower.js")
check("river.js" in river_html, "river.html подключает river.js")
check("flower.js" in flower_html, "flower.html подключает flower.js")
check("/api/river/events" in river_js and "/api/river/stream" in river_js,
      "river.js зовёт /api/river/events + /stream")
check("/api/flower/graph" in flower_js, "flower.js зовёт /api/flower/graph")
check("<svg" in river_html and "<svg" in flower_html, "обе страницы содержат SVG")

# ── 1.1 V250: встроенность в пульт, фильтр ext_poll, плавные русла ──
idx_html = _read("index.html")
app_js = _read("app.js")
river_py = ""
try:
    with open(os.path.join(AG, "web", "routes_river.py"), encoding="utf-8") as f:
        river_py = f.read()
except Exception:
    pass
check('data-tab="river"' not in idx_html and 'data-tab="flower"' not in idx_html,
      "слово владельца 17.12.2026: Река/Роза — вкладки окна PLM, в навигации пульта их нет")
check(idx_html.count('data-tab="') == 12,
      "вкладок пульта по разметке: 12 (счётчик по 'data-tab=\"', без Реки/Розы)")
check("ensureEmbed" in app_js and "ensureEmbed(tabId);" not in app_js,
      "17.12.2026: ensureEmbed не переписан; вызов из пульта снят (из PLM — свой loadEmbed)")
check("/ui/river.html" not in app_js and "/ui/flower.html" not in app_js,
      "17.12.2026: start_screen пульта не переадресует на standalone-страницы")
check("embedded" in river_html and "embedded" in flower_html,
      "V250: страницы распознают встроенность в пульт")
check("bedPath" in river_js and 'class="bed"' in river_js,
      "V250: в Реке — плавные SVG-русла (кривые) по времени")
check("ext_poll" in river_py and "/api/ext/poll" in river_py,
      "V250: фильтр спама поллинга Chrome-моста в routes_river.py")

# ── 1.2 Этап 4: Река/Цветок как iframe-вкладки окна PLM + проброс токена ──
PLMUI = os.path.join(HOME, "ui", "plm")


def _readplm(name):
    try:
        with open(os.path.join(PLMUI, name), encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


plm_html, plm_js = _readplm("index.html"), _readplm("plm.js")
check('data-mode="river"' in plm_html and 'data-mode="flower"' in plm_html,
      "Этап 4: вкладки Река/Цветок в навигации PLM (#modes)")
check("loadEmbed" in plm_js and "embed=1" in plm_js and
      "/ui/river.html" in plm_js and "/ui/flower.html" in plm_js,
      "Этап 4: setMode строит iframe embed=1 на standalone-страницы")
check("encodeURIComponent(TK)" in plm_js and "token=" in plm_js,
      "Этап 4: токен текущего окна PLM пробрасывается в URL iframe")
check("Токен не передан" in plm_js and ('href="/"' in plm_js or 'href="/"' in plm_html),
      "Этап 4: нет токена — понятное сообщение со ссылкой на вход/пульт (не «ошибка по токену»); V266: ссылка может быть в topbar index.html")
check("журнал по подслоям и инструментам" in plm_js,
      "17.12.2026: UI-строка-пояснение Реки в iframe-режиме окна PLM")

# ── 2. Синтаксис JS (node --check) ──
node = shutil.which("node")
if node:
    r = subprocess.run([node, "--check", os.path.join(PLMUI, "plm.js")], capture_output=True, text=True)
    check(r.returncode == 0, "node --check plm.js", (r.stderr or "").strip()[:120])
    for js in ("river.js", "flower.js"):
        p = os.path.join(UI, js)
        r = subprocess.run([node, "--check", p], capture_output=True, text=True)
        check(r.returncode == 0, "node --check " + js, (r.stderr or "").strip()[:120])
else:
    print("SKIP node --check (node не найден)")

# ── 3. Живые ручки 8765 ──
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
    code, j = jcall("/api/river/events?limit=5")
    evs = j.get("events") if isinstance(j, dict) else None
    check(code == 200 and j.get("ok") is True and isinstance(evs, list),
          "GET /api/river/events", "code=%s count=%s" % (code, j.get("count") if isinstance(j, dict) else "?"))
    check(isinstance(j, dict) and "color" in (evs[0] if evs else {}),
          "у событий есть цвет/тип", "types=%s" % (list(j.get("counts") or {}) if isinstance(j, dict) else []))
    check(isinstance(evs, list) and not any("ext_poll" in (e.get("title") or "") or
          "/api/ext/poll" in (e.get("title") or "") for e in evs),
          "V250: в живом потоке нет ext_poll-спама", "count=%s" % (j.get("count") if isinstance(j, dict) else "?"))

    code, j = jcall("/api/river/stream?poll=1&limit=5")
    check(code == 200 and j.get("ok") is True, "GET /api/river/stream?poll=1",
          "code=%s" % code)

    code, j = jcall("/api/flower/graph")
    nodes = j.get("nodes") if isinstance(j, dict) else None
    check(code == 200 and j.get("ok") is True and isinstance(nodes, list) and len(nodes) > 0,
          "GET /api/flower/graph", "code=%s nodes=%s links=%s" % (
              code, len(nodes) if isinstance(nodes, list) else "?", j.get("links") if isinstance(j, dict) else "?"))
    check(isinstance(nodes[0], dict) and all(k in nodes[0] for k in ("id", "weight", "color", "angle0", "angle1")),
          "у лепестков есть вес/цвет/углы")

print("\nИТОГ: " + ("ОК — Рекa/Цветок готовы" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))
def test_river_flower_ui():
    assert not fails


if __name__ == "__main__":
    sys.exit(0 if not fails else 1)
