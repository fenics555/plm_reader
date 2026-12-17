# -*- coding: utf-8 -*-
"""E2E V236: сквозной боевой прогон веб-контура через витрину 8765 (витрина -> plm_http 8767 -> БД).

Запросы — ТОЛЬКО через витрину `http://127.0.0.1:8765`; вход — по `login.json`.
Шара Z: не трогается; БД — mode=ro, кроме инкрементного прогона индексатора
(второй прогон по `sig_hash` ничего не перезаписывает). Выход: 0 — ок, 1 — провал.
Этап 2 плана PLAN_PLM_UI_SETTINGS_SCAN_TABS: статика кнопки «СКАНИРОВАТЬ» + контракт payload
+ apply-гейт + отбраковка UNC — скан НЕ запускается (проверки только гейта/валидации).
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

# ── Этап 2 плана PLAN_PLM_UI_SETTINGS_SCAN_TABS: кнопка СКАНИРОВАТЬ, контракт payload, гейт, UNC ──
# Скан НЕ запускается: только статика разметки и проверки гейта/валидации на временных данных
# (UNC-корень отбраковывается до запуска; Z: и боевые папки не трогаются).
PLM_UI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ui", "plm")
try:
    js_src = open(os.path.join(PLM_UI, "plm.js"), encoding="utf-8").read()
except Exception as e:
    js_src = ""
    fails.append("plm.js не читается: %s" % e)
if js_src:
    if 'id="st-scan"' in js_src:
        print('OK plm.js: кнопка «СКАНИРОВАТЬ» в блоке ПУТИ | id="st-scan"')
    else:
        fails.append('plm.js: нет кнопки «СКАНИРОВАТЬ» (id="st-scan")')
    if "savedScanRoots" in js_src and "apply: true, roots:" in js_src and \
            "/api/plm/scan/status" in js_src and ", 2000)" in js_src:
        print("OK plm.js: payload {apply:true, roots:<сохранённые scan_roots>} + опрос статуса каждые 2 с")
    else:
        fails.append("plm.js: контракт payload/корни из реестра или интервал опроса 2 с не найдены")
    if "prompt(" not in js_src:
        print("OK plm.js: prompt() с дефолтом заменён полем со сохранёнными корнями")
    else:
        fails.append("plm.js: остался prompt() с дефолтом")
    if "разрешения владельца" in js_src and "локальную базу" in js_src and "UNC запрещён" in js_src and \
            "Z:\\\\ и UNC запрещены" not in js_src:
        print("OK plm.js: текст безопасности согласован с _safe_roots")
    else:
        fails.append("plm.js: текст безопасности не согласован с _safe_roots")

code, h, j = jcall("/api/plm/scan/status")
if j.get("scan_running"):
    fails.append("скан уже идёт — тест не должен запускать скан: %s" % j)
else:
    code, h, j = jcall("/api/plm/scan/start", {"roots": ["D:\\AI\\tmp_gate_check"]}, "POST")
    print("POST /api/plm/scan/start без apply -> %s | %s" % (code, j.get("error") or j))
    if code != 403:
        fails.append("apply-гейт scan/start: ожидали 403, получили %s" % code)
    code, h, j = jcall("/api/plm/scan/start", {"apply": True, "roots": ["\\\\srv\\kilo_gate_unc"]}, "POST")
    print("POST scan/start с UNC-корнем -> %s | %s | bad=%s" % (code, j.get("error") or j, j.get("bad")))
    if code != 200 or j.get("ok") is not False or "\\\\srv\\kilo_gate_unc" not in (j.get("bad") or []):
        fails.append("UNC-корень не отбракован по _safe_roots: код=%s ответ=%s" % (code, j))
    code, h, j2 = jcall("/api/plm/scan/status")
    if j2.get("scan_running"):
        fails.append("скан запустился после отклонённого UNC-корня")
    else:
        print("OK скан не запущен: гейт и отбраковка UNC работают на временных данных")

print("")
print("ИТОГ: " + ("ОК — сквозной контур 8765 -> 8767 -> БД проходит" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))


def test_v236_e2e_http():
    """pytest-сбор: итоги модульных проверок (включая Этап 2 — гейт/валидация без скана)."""
    assert not fails, "; ".join(fails)


if __name__ == "__main__":
    sys.exit(1 if fails else 0)
