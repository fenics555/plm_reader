# -*- coding: utf-8 -*-
"""Стресс/граничный пакет V236: негативные и боевые проверки контура 8765 -> 8767 -> БД.

Все запросы — строго через витрину `http://127.0.0.1:8765`; вход — по `login.json`.
Шара `Z:` не трогается: `rules/run` вызывается только с явным локальным `root`;
файл правил читается mode-ro и не меняется (хеш сверяется до и после прогона).
Z:-подтверждение `matched>=1` по HTTP возможно только с разрешения владельца —
поэтому Test 2 работает в двух режимах: офлайн по БД (по умолчанию) и по HTTP
только при `PLM_TEST_ALLOW_Z=1` (тогда корень — конкретная папка владельца).
Выход: 0 — ок, 1 — провал.
"""
import csv
import hashlib
import io
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

BASE = "http://127.0.0.1:8765"
HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # дом проекта plm_reader
AG = os.path.join(os.path.dirname(HOME), "agent")            # корень Агента (тонкий мост)
PLM = HOME
RULES_JSON = os.path.join(AG, "data", "rules.json")
DB = os.path.join(PLM, "db", "plm_reader.db")
LOCAL_ROOT = r"D:\AI\PROBA\models"
MODEL = "213F203900-02"
ALLOW_Z = os.environ.get("PLM_TEST_ALLOW_Z") == "1"
Z_ROOT = r"Z:\PTC\Work\000_51 DF конструкторов\000_7 узлы с зазором DF\06700125 Сменная плита матрицы штампа"
fails = []
tk = ""


def call(path, body=None, method=None, token=None):
    hdr = {"X-Token": token if token is not None else tk, "Content-Type": "application/json"}
    req = urllib.request.Request(BASE + path,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers=hdr, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.getcode(), dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
    except Exception as e:
        return "ERR", {}, str(e).encode()


def jcall(path, body=None, method=None, token=None):
    code, h, raw = call(path, body, method, token)
    try:
        return code, h, json.loads(raw.decode("utf-8"))
    except Exception:
        return code, h, {}


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


sys.path.insert(0, AG)
sys.path.insert(0, PLM)
import rules_engine as RE  # noqa: E402

d = json.load(open(os.path.join(AG, "login.json"), encoding="utf-8"))
code, _, j = jcall("/login", {"login": d.get("login") or "", "password": d.get("password") or ""})
tk = j.get("token") or ""
if code != 200 or not tk:
    fails.append("вход через /login не прошёл: %s" % j)

# ── Тест 1: авторизация ──
for p in ("/api/plm/rules", "/api/plm/analog?model=%s" % MODEL):
    code, _, j = jcall(p, token="")
    print("T1 без токена %-40s -> %s | %s" % (p, code, j.get("error") or j))
    if code != 401:
        fails.append("T1: без токена ожидали 401, получили %s (%s)" % (code, p))

# ── Тест 2: боевое срабатывание правила ──
rules = json.load(open(RULES_JSON, encoding="utf-8-sig")).get("rules") or []
offline = None
root = Z_ROOT if ALLOW_Z else LOCAL_ROOT
con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=10)
try:
    for r in rules:
        hit = None
        for nm, val, path in con.execute(
                "SELECT p.name, p.value, s.path FROM params p JOIN snapshots s ON s.model=p.model"):
            fact = {"parameter": nm, "param_value": val,
                    "item_name": val if nm == "NAME_1" else "",
                    "feature": "PRT", "feat_type": "PARAM",
                    "group": val if nm == "GROUP" else "", "component": path}
            good, detail = RE.check_rule(r, fact)
            if good:
                hit = (r["id"], nm, detail, path)
                break
        if hit:
            offline = hit
            break
finally:
    con.close()
print("T2 офлайн (БД mode=ro): правило=%s модель=%s | %s | %s" % (
    offline[0] if offline else "—", offline[1] if offline else "—", offline[2] if offline else "",
    offline[3] if offline else ""))
if not offline:
    fails.append("T2: ни одно правило не сработало офлайн по БД")
else:
    code, _, j = jcall("/api/plm/rules/run", {"rule": next((r for r in rules if r["id"] == offline[0]), {}),
                                             "model": offline[1], "root": root}, "POST")
    print("T2 HTTP rules/run (root=%s) -> %s | matched=%s | %s" % (root, code, j.get("matched"), (j.get("error") or "")[:70]))
    if code == 500:
        fails.append("T2: rules/run дал 500: %s" % j)
    if ALLOW_Z:
        if code != 200 or not j.get("matched"):
            fails.append("T2: по HTTP matched>=1 не подтверждён: код=%s matched=%s" % (code, j.get("matched")))
    else:
        searched = " ".join(str(x) for x in (j.get("searched") or []))
        if code != 400:
            fails.append("T2: на локальном root ожидали честный 400, получили %s" % code)
        if "Z:" in searched or "Z:" in str(j.get("file") or ""):
            fails.append("T2: rules/run полез в Z: без разрешения: %s" % searched)
        print("T2 примечание: HTTP matched>=1 возможен только с разрешения владельца на чтение "
              "папки Z: (Test 2 подтверждает срабатывание офлайн по БД и проверяет, что при "
              "явном root на Z: не ходит)")
        print("T2 примечание: HTTP matched>=1 требует чтения папки Z: (нужно слово владельца); "
              "подтверждение — офлайн по БД, HTTP проверен на локальном root без Z:")

# ── Тест 3: защита записи правил ──
before = sha(RULES_JSON)
code, _, j = jcall("/api/plm/rules", {"rule": rules[0]}, "POST")
print("T3 POST rules без apply -> %s | %s" % (code, j.get("error") or j))
if code != 403:
    fails.append("T3: без apply ожидали 403, получили %s" % code)
code, _, j = jcall("/api/plm/rules", {"rule": {"id": "probe_bad", "criteria": []}, "apply": True}, "POST")
print("T3 POST rules apply=true + пустое правило -> %s | %s" % (code, j.get("error") or j))
if code not in (400, 422):
    fails.append("T3: битое правило с apply=true: код=%s" % code)
if sha(RULES_JSON) != before:
    fails.append("T3: файл правил изменился (хеш не совпал)")

# ── Тест 4: граничные кейсы аналогов ──
for qs, want in (("model=NON_EXISTENT_999", (400, 404)), ("model=", (400,)),
                 ("model=%s&top=5&material=STEEL&mass=" % MODEL, (200,))):
    code, _, j = jcall("/api/plm/analog?" + qs)
    print("T4 analog %-42s -> %s | %s" % (qs, code, (j.get("error") or "ok")[:60]))
    if code == 500 or code not in want:
        fails.append("T4: %s -> %s (ждали %s)" % (qs, code, want))
code, _, j = jcall("/api/plm/analog?model=%s&top=10" % MODEL)
res = j.get("results") or []
pcts = [r.get("pct") for r in res]
desc = all(pcts[i] >= pcts[i + 1] for i in range(len(pcts) - 1))
print("T4 сортировка pct по убыванию: %s | %s" % (desc, pcts))
if code != 200 or not res or not desc:
    fails.append("T4: сортировка или пустой ответ: %s" % pcts)
code, _, j = jcall("/api/plm/query", {"model": MODEL, "material": "сталь", "q": ""}, "POST")
print("T4 query с фильтром материала -> %s | items=%s" % (code, j.get("shown") if j else None))
if code != 200 or not j.get("ok"):
    fails.append("T4: query с фильтром: код=%s" % code)

# ── Тест 5: сверка CSV-экспорта ──
code, h, raw = call("/api/plm/analog?model=%s&top=10&format=csv" % MODEL)
codej, _, j = jcall("/api/plm/analog?model=%s&top=10" % MODEL)
rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
cyrl = any(any(ch for ch in (r.get("reason") or "") if ch.isalpha() and not ch.isascii()) for r in rows)
print("T5 CSV -> %s | строк=%d | JSON results=%d | кириллица в причинах=%s | %s" % (
    code, len(rows), len(j.get("results") or []), cyrl, h.get("Content-Disposition") or "нет заголовка"))
if code != 200 or len(rows) != len(j.get("results") or []):
    fails.append("T5: CSV/JSON расходятся: csv=%s json=%s" % (len(rows), len(j.get("results") or [])))
if list(rows[0].keys()) != ["base_model", "model", "pct", "reason"]:
    fails.append("T5: заголовки CSV: %s" % list(rows[0].keys()))
if not any(row.get("model") for row in rows):
    fails.append("T5: пустые строки в CSV")
if not cyrl:
    fails.append("T5: в причинах CSV нет кириллицы")

# ── Тест 6: защита воркера индексации ──
code, _, j = jcall("/api/plm/analog/index/start", {}, "POST")
print("T6 start -> %s | %s" % (code, j.get("msg") or j))
if code != 200 or not j.get("ok"):
    fails.append("T6: старт: %s" % j)
code, _, st0 = jcall("/api/plm/analog/index/status")
print("T6 status сразу после старта -> %s | running=%s" % (st0.get("status"), st0.get("running")))
if st0.get("status") == "stopped" and not st0.get("running"):
    fails.append("T6: старт убит стоп-файлом прошлого прогона (старт должен сбрасывать флаг): %s" % st0)
code2, _, j2 = jcall("/api/plm/analog/index/start", {}, "POST")
print("T6 повторный старт (пока идёт) -> %s | %s" % (code2, j2.get("error") or j2))
if j2.get("ok") and st0.get("running"):
    fails.append("T6: двойной старт пропущен, хотя прогон шёл: %s" % j2)
for _ in range(40):
    code, _, st = jcall("/api/plm/analog/index/status")
    if not st.get("running"):
        break
    time.sleep(3)
code, _, st = jcall("/api/plm/analog/index/status")
print("T6 status -> %s | changed=%s skipped=%s" % (st.get("status"), st.get("changed"), st.get("skipped")))
if st.get("changed"):
    fails.append("T6: инкрементный прогон перезаписал строки: %s" % st.get("changed"))
flag_existed = os.path.exists(os.path.join(PLM, "db", ".analog_worker.stop"))
code, _, j = jcall("/api/plm/analog/index/stop", {}, "POST")
print("T6 stop -> %s | %s" % (code, j.get("msg") or j))
if code != 200 or not j.get("ok"):
    fails.append("T6: stop: %s" % j)
if not flag_existed and os.path.exists(os.path.join(PLM, "db", ".analog_worker.stop")):
    os.remove(os.path.join(PLM, "db", ".analog_worker.stop"))
    print("T6 самоочистка: stop-флаг (созданный тестом) снят")

print("")
print("ИТОГ: " + ("ОК — 6 тестов зелёные" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))
sys.exit(1 if fails else 0)
