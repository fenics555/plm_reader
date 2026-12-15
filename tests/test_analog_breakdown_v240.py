# -*- coding: utf-8 -*-
"""Регресс-тест V240 (Этап 3 плана PLAN_ANALOGS_GEOMETRY_V2): разложение сходства по факторам.

1) `_score_breakdown` отдаёт по фактору вес, сходство, долю вклада `share` и признак `used`;
2) сумма долей = процент до затухания (`pct / conf`), затухание ×0.5 только при 1 факторе;
3) API-ответ (Контур 1 по индексу и SQL-фолбэк) содержит `factors`/`used`/`live`/`conf`,
   `live` = 6 живых факторов, parity index=sql по долям;
4) UI-карточка: `plm.js` рисует доли и покрытие, `plm.css` имеет стили полос; фильтрация не тронута.
Работает в %TEMP%, шару Z: не трогает. Выход: 0 — ок, 1 — провал.
"""
import os
import shutil
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
import engine as E             # noqa: E402
import plm_web_api as W        # noqa: E402
import analog_index_worker as AI  # noqa: E402

fails = []
tmp = tempfile.mkdtemp(prefix="v240_breakdown_")
db = os.path.join(tmp, "plm_reader.db")


def shares_sum(d):
    return round(sum(p["share"] for p in d["parts"] if p["used"]), 1)


try:
    con = E.connect(db=db)
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    for m in ("AAA", "BBB", "CCC"):
        cur.execute("INSERT INTO snapshots(path,model) VALUES (?,?)", ("/f/%s.prt" % m, m))
    for m, val in (("AAA", 10.0), ("AAA", 20.0), ("BBB", 10.0), ("BBB", 22.0), ("CCC", 0.0)):
        cur.execute("INSERT INTO dim_all(path,model,nominal) VALUES (?,?,?)", ("/f/%s.prt" % m, m, val))
    for m in ("AAA", "BBB", "CCC"):
        cur.execute("INSERT INTO materials(path,model,name) VALUES (?,?,?)", ("/f/%s.prt" % m, m, "STEEL"))
    for m in ("AAA", "BBB"):
        cur.execute("INSERT INTO bodies(path,model,mass) VALUES (?,?,?)", ("/f/%s.prt" % m, m, 1.0))
    con.commit()

    r = AI.run(db, batch=5)
    if not r.get("ok"):
        fails.append("воркер: %s" % r.get("error"))

    sig = con.execute("SELECT * FROM plm_analog_sig WHERE model='AAA'").fetchone()
    sets = {m: W._sig_sets(con.execute("SELECT * FROM plm_analog_sig WHERE model=?", (m,)).fetchone())
            for m in ("AAA", "BBB", "CCC")}

    d = W._score_breakdown(sets["AAA"], sets["BBB"])
    if not d["parts"]:
        fails.append("пустое разложение AAA-BBB")
    else:
        names = [p["factor"] for p in d["parts"]]
        if len(names) != len(set(names)):
            fails.append("дубль фактора в разложении: %s" % names)
        for p in d["parts"]:
            if p["factor"] not in W._AW:
                fails.append("неизвестный фактор в разложении: %s" % p["factor"])
            if p["used"] and p["share"] <= 0:
                fails.append("фактор %s участвует, но доля 0" % p["factor"])
        if shares_sum(d) != round(d["pct"] / d["conf"], 1):
            fails.append("сумма долей %s != pct/conf %s" % (shares_sum(d), round(d["pct"] / d["conf"], 1)))
    if d["used"] != len([p for p in d["parts"] if p["used"]]) or d["live"] != len(W._LIVE):
        fails.append("покрытие AAA-BBB: used=%s live=%s" % (d["used"], d["live"]))

    c = W._score_breakdown(sets["AAA"], sets["CCC"])
    if c["used"] != 1 or c["conf"] != 0.5:
        fails.append("затухание для CCC: used=%s conf=%s, ждали 1 и 0.5" % (c["used"], c["conf"]))
    if c["pct"] != round(shares_sum(c) * 0.5, 1):
        fails.append("CCC pct=%s не равен доля×0.5 (%s)" % (c["pct"], round(shares_sum(c) * 0.5, 1)))
    if "1/6 факторам" not in c["reason"]:
        fails.append("reason CCC: %s" % c["reason"])
    if W._score_parts(sets["AAA"], sets["BBB"])[0] != d["pct"]:
        fails.append("_score_parts разошёлся с _score_breakdown")

    orig_con = W._con
    c2 = sqlite3.connect(db)
    c2.row_factory = sqlite3.Row
    W._con = lambda: c2
    res, code = W.analog_structural("aaa", 10)
    W._con = orig_con
    c2.close()
    if code != 200:
        fails.append("API code=%s" % code)
    if sorted(res.get("live") or []) != sorted(W._LIVE):
        fails.append("API не отдаёт живые факторы: %s" % res.get("live"))
    got = {x["model"]: x for x in res.get("results") or []}
    for m in ("BBB", "CCC"):
        if m not in got:
            fails.append("нет %s в выдаче API" % m)
            continue
        row = got[m]
        if not row.get("factors"):
            fails.append("API-строка %s без разложения: %s" % (m, row))
            continue
        if row.get("used") != len([p for p in row["factors"] if p["used"]]):
            fails.append("покрытие API-строки %s: %s" % (m, row.get("used")))
        if row.get("live") != len(W._LIVE):
            fails.append("live API-строки %s: %s" % (m, row.get("live")))
    if "CCC" in got and got["CCC"].get("conf") != 0.5:
        fails.append("API не помечает затухание для CCC: %s" % got["CCC"].get("conf"))
    by_index = W._analog_indexed(con, "AAA", sig, 10)
    by_sql = W._analog_sql(con, "AAA", 10)
    for x, y in zip(by_index["results"], by_sql["results"]):
        if x["pct"] != y["pct"] or x.get("used") != y.get("used"):
            fails.append("parity %s: pct %s/%s used %s/%s" % (x["model"], x["pct"], y["pct"],
                                                               x.get("used"), y.get("used")))
        if [p["factor"] for p in x.get("factors") or []] != [p["factor"] for p in y.get("factors") or []]:
            fails.append("parity разложения для %s: index vs sql" % x["model"])
    con.close()

    js = open(os.path.join(HERE, "ui", "plm", "plm.js"), encoding="utf-8").read()
    css = open(os.path.join(HERE, "ui", "plm", "plm.css"), encoding="utf-8").read()
    for marker in ("factorBars", "anagrid", "факторов", "затухание", ".fbar", ".ftrack"):
        if marker not in js + css:
            fails.append("UI-карточка не показывает разложение: нет маркера %s" % marker)
    for marker in ("f-depth", "f-hide_service", "channels()"):
        if marker not in js:
            fails.append("фильтрация повреждена: нет %s" % marker)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print("")
print("ИТОГ: " + ("ОК — разложение по факторам V240 (Этап 3) работает" if not fails else "ПРОВАЛЫ: " + "; ".join(fails)))
sys.exit(1 if fails else 0)
