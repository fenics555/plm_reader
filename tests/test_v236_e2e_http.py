# -*- coding: utf-8 -*-
"""E2E V236: сквозной боевой прогон веб-контура через витрину 8765 (витрина -> plm_http 8767 -> БД).

Запросы — ТОЛЬКО через витрину `http://127.0.0.1:8765`; вход — по `login.json`.
Шара Z: не трогается; БД — mode=ro, кроме инкрементного прогона индексатора
(второй прогон по `sig_hash` ничего не перезаписывает). Выход: 0 — ок, 1 — провал.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8765"
LOGIN_JSON = r"D:\AI\tools\agent\login.json"
MODEL = "213F203900-02"
fails = []
tk = ""


def call(path, body=None, method=None):
    req = urllib.request.Request(BASE + path,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"X-Token": tk, "Content-Type": "application/json"},
                                 method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.getcode(), dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
    except Exception as e:
        return "ERR", {}, str(e).encode()


def jcall(path, body=None, method=None):
    code, h, raw = call(path, body, method)
    try:
        return code, h, json.loads(raw.decode("utf-8"))
    except Exception:
        return code, h, {}


d = json.load(open(LOGIN_JSON, encoding="utf-8"))
code, _, j = jcall("/login", {"login": d.get("login") or "", "password": d.get("password") or ""})
tk = j.get("token") or ""
if code != 200 or not tk:
    fails.append("вход через /login не прошёл: %s" % j)

code, h, raw = call("/plm/")
if code != 200:
    fails.append("/plm/ -> %s" % code)
page = raw.decode("utf-8", "replace")
for tab in ('data-mode="rules"', 'data-mode="analogs"'):
    if tab not in page:
        fails.append("в разметке /plm/ нет вкладки %s" % tab)
print("GET /plm/ -> %s | вкладки rules/analogs на месте" % code)

code, h, j = jcall("/api/plm/analog/index/status")
c = j.get("counts") or {}
print("GET /api/plm/analog/index/status -> %s | sig_rows=%s mass_rows=%s" % (code, c.get("sig_rows"), c.get("mass_rows")))
if code != 200 or not c.get("sig_rows") or not c.get("mass_rows"):
    fails.append("индекс-статус пустой (нужны counts.sig_rows/counts.mass_rows > 0): %s" % j)

code, h, j = jcall("/api/plm/rules")
rules = j.get("rules") or []
print("GET /api/plm/rules -> %s | правил=%s" % (code, len(rules)))
if code != 200 or not rules:
    fails.append("список правил: код=%s число=%s" % (code, len(rules)))
rule = rules[0] if rules else {}

code, h, j = jcall("/api/plm/rules/preview", {"rule": rule}, "POST")
txt = j.get("text") or ""
print("POST /api/plm/rules/preview -> %s | %s" % (code, txt.splitlines()[0] if txt else "пусто"))
if code != 200 or not all(k in txt for k in ("IF", "THEN", "END_IF")):
    fails.append("предпросмотр правила: код=%s текст=%s" % (code, txt))

code, h, j = jcall("/api/plm/rules/run", {"rule": rule, "model": MODEL}, "POST")
print("POST /api/plm/rules/run (%s) -> %s | matched=%s" % (MODEL, code, j.get("matched")))
if code != 200 or not j.get("ok"):
    fails.append("прогон правила на модели: код=%s ответ=%s" % (code, j))

code, h, j = jcall("/api/plm/rules", {"rule": rule}, "POST")
print("POST /api/plm/rules без apply -> %s | %s" % (code, j.get("error") or j))
if code != 403:
    fails.append("read-only витрина: без apply ожидали 403, получили %s" % code)

code, h, j = jcall("/api/plm/analog?model=%s&top=10" % MODEL)
res = j.get("results") or []
print("GET /api/plm/analog -> %s | source=%s первых: %s" % (
    code, j.get("source"), "; ".join("%s %s%%" % (r.get("model"), r.get("pct")) for r in res[:3])))
if code != 200 or not res:
    fails.append("аналог-поиск: код=%s результатов=%s" % (code, len(res)))
else:
    top = res[0]
    if not isinstance(top.get("pct"), (int, float)) or not top.get("reason"):
        fails.append("у топ-аналога нет % или причины: %s" % top)
    if not any(w in (res[0].get("reason") or "") for w in ("масса", "материал", "размер", "features", "links")):
        fails.append("причина без массово-материально-размерной части: %s" % res[0].get("reason"))

code, h, raw = call("/api/plm/analog?model=%s&top=10&format=csv" % MODEL)
csvtxt = raw.decode("utf-8-sig")
lines = [x for x in csvtxt.splitlines() if x]
dispo = h.get("Content-Disposition") or ""
print("GET format=csv через витрину -> %s | %s | строк=%d" % (code, dispo, len(lines)))
if code != 200 or "text/csv" not in (h.get("Content-Type") or ""):
    fails.append("CSV через витрину: код=%s тип=%s" % (code, h.get("Content-Type")))
elif not dispo:
    fails.append("CSV: Content-Disposition не прошёл через прокси")
elif lines[0] != "base_model,model,pct,reason" or len(lines) < 2:
    fails.append("CSV заголовки/строки: %s" % lines[:2])

code, h, j = jcall("/api/plm/analog/index/start", {}, "POST")
print("POST /api/plm/analog/index/start -> %s | %s" % (code, j.get("msg") or j))
if code != 200 or not j.get("ok"):
    fails.append("старт индексатора: код=%s ответ=%s" % (code, j))
else:
    st = {}
    for _ in range(40):
        code, _, st = jcall("/api/plm/analog/index/status")
        if st.get("status") != "running" and not st.get("running"):
            break
        time.sleep(3)
    print("индексатор после прогона: status=%s changed=%s skipped=%s" % (
        st.get("status"), st.get("changed"), st.get("skipped")))
    if st.get("status") != "done":
        fails.append("индексатор не завершился: %s" % st)
    if st.get("changed"):
        fails.append("инкрементный прогон перезаписал строки: changed=%s" % st.get("changed"))

print("")
print("ИТОГ: " + ("ОК — сквозной контур 8765 -> 8767 -> БД проходит" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))
sys.exit(1 if fails else 0)
